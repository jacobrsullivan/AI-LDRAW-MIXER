import { describe, expect, it } from 'vitest';
import { parseMPDDocument } from '../ldraw-mpd/mpdParser';
import {
  serializeMPDDocument,
  stampMissingMixerInstanceTags,
  updateBrickInMPDText,
} from '../ldraw-mpd/mpdSerializer';
import { computeUiSettingsFingerprint, useStudioStore } from '../state/useStudioStore';

const SHARED_SUBMODEL_MPD = `0 !LDRAW_ORG Multipart_Model
0 // Preamble comment preserved across round-trip
0 FILE main.ldr
0 !MIXER_INST sub_left
1 16 0 0 0 1 0 0 0 1 0 0 0 1 child.ldr
0 !MIXER_INST sub_right
1 16 100 0 0 1 0 0 0 1 0 0 0 1 child.ldr
0 NOFILE

0 FILE child.ldr
0 !MIXER_INST brick_a
1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
`;

describe('Gate M1 — Copy-on-Write Submodel Unsharing, Collision-Free Stamping & Revision CAS', () => {
  it('F06: copy-on-write clones shared .ldr blocks when editing one instance while keeping locked siblings immutable', () => {
    const docBefore = parseMPDDocument(SHARED_SUBMODEL_MPD);
    expect(docBefore.leaves).toHaveLength(2);
    expect(docBefore.leaves[0].brickInstanceId).toBe('root/sub_left::brick_a');
    expect(docBefore.leaves[1].brickInstanceId).toBe('root/sub_right::brick_a');

    // Lock the right sibling (`X = 100`) and move the left sibling (`X = 0 -> X = 20`)
    const lockedIds = ['root/sub_right::brick_a'];
    const updatedMpd = updateBrickInMPDText(
      SHARED_SUBMODEL_MPD,
      'root/sub_left::brick_a',
      { worldPosLDraw: [20, 0, 0] },
      { scope: 'INSTANCE_ONLY', lockedInstanceIds: lockedIds }
    );

    expect(updatedMpd).toContain('0 FILE child__cow_1.ldr');
    const docAfter = parseMPDDocument(updatedMpd);
    expect(docAfter.leaves).toHaveLength(2);

    // Persistent IDs are preserved with 0 collisions!
    expect(docAfter.leaves.map((l) => l.brickInstanceId)).toEqual([
      'root/sub_left::brick_a',
      'root/sub_right::brick_a',
    ]);

    // Instance 1 moved to X = 20; locked sibling 2 stayed at exact X = 100!
    expect(docAfter.leaves[0].worldPosLDraw[0]).toBeCloseTo(20.0, 4);
    expect(docAfter.leaves[1].worldPosLDraw[0]).toBeCloseTo(100.0, 4);

    // Explicitly requesting SHARED_DEFINITION mutation while sibling 2 is locked MUST fail closed (returning unchanged MPD)!
    const blockedShared = updateBrickInMPDText(
      SHARED_SUBMODEL_MPD,
      'root/sub_left::brick_a',
      { worldPosLDraw: [40, 0, 0] },
      { scope: 'SHARED_DEFINITION', lockedInstanceIds: lockedIds }
    );
    expect(blockedShared).toBe(SHARED_SUBMODEL_MPD);
  });

  it('F07 & §9: pre-scans existing 0 !MIXER_INST IDs without collision and preserves pre-0 FILE preamble lines', () => {
    const mixedTaggedMpd = `0 !LDRAW_ORG Unofficial_Model
0 Author: Studio Test
0 FILE mixed.ldr
0 !MIXER_INST inst_00000
1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
1 14 40 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
`;

    const stamped = stampMissingMixerInstanceTags(mixedTaggedMpd, 'inst');
    // Must assign inst_00001 (never duplicate inst_00000!)
    const tagMatches = [...stamped.matchAll(/^0\s+!MIXER_INST\s+(\S+)/gm)].map((m) => m[1]);
    expect(tagMatches).toEqual(['inst_00000', 'inst_00001']);

    // Preamble lines before first `0 FILE` are preserved across parse + serialize
    const parsed = parseMPDDocument(stamped);
    expect(parsed.preambleLines).toHaveLength(2);
    const reserialized = serializeMPDDocument(parsed);
    expect(reserialized.startsWith('0 !LDRAW_ORG Unofficial_Model\n0 Author: Studio Test\n')).toBe(true);
  });

  it('F04 & F05: enforces client revision CAS, centralizes ConstraintContext, invalidates badge on edit, and restores derived state on Undo', () => {
    const store = useStudioStore.getState();

    // Configure finite kit + attribution-only constraint context
    store.setWorkflowMode('EXTENDED_1');
    store.setActiveInventorySource('PRESET_SET', '10698-nested-150', null);
    store.setCatalogLicensePolicy('ATTRIBUTION_ONLY_CATALOG');
    store.setFoundationPolicy('TABLE_FRICTION_ONLY');

    const snap = useStudioStore.getState().buildActiveInventorySnapshot();
    expect(snap.mode).toBe('FINITE_COLORED');
    expect(snap.is_total_stock).toBe(true);
    expect(snap.preset_id).toBe('10698-nested-150');

    // Load a certified scene with an inventory report
    const ledgerReport = {
      mode: 'FINITE_COLORED',
      is_total_stock: true,
      supplied: { '3001:4': 4 },
      usable_under_policy: { '3001:4': 4 },
      reserved: {},
      used: { '3001:4': 2 },
      remaining: { '3001:4': 2 },
    };
    const appliedInitial = store.loadMPDScene(SHARED_SUBMODEL_MPD, {
      label: 'Certified Build',
      recordHistory: false,
      inventoryReport: ledgerReport,
      verifiedSceneRevision: 'AUTO_BIND',
    });
    expect(appliedInitial).toBe(true);
    const certifiedRev = useStudioStore.getState().sceneRevision;
    // Bind verifiedSceneRevision + submission UI fingerprint + server artifact digest (`W2.2`)
    const submittedFp = computeUiSettingsFingerprint(useStudioStore.getState());
    store.loadMPDScene(SHARED_SUBMODEL_MPD, {
      label: 'Certified Build Bound',
      recordHistory: false,
      inventoryReport: ledgerReport,
      verifiedSceneRevision: certifiedRev,
      verifiedUiSettingsFingerprint: submittedFp,
      verifiedArtifactContextSha256: 'a'.repeat(64),
    });
    expect(useStudioStore.getState().verifiedSceneRevision).toBe(certifiedRev);

    // User manually edits MPD in Monaco -> invalidates verifiedSceneRevision!
    const userEditedMpd = SHARED_SUBMODEL_MPD.replace('100 0 0', '120 0 0');
    useStudioStore.getState().loadMPDScene(userEditedMpd, {
      label: 'Manual MPD edit',
      verifiedSceneRevision: null,
    });
    const editedRev = useStudioStore.getState().sceneRevision;
    expect(editedRev).not.toBe(certifiedRev);
    expect(useStudioStore.getState().verifiedSceneRevision).toBeNull();

    // Stale async job finishing against `certifiedRev` MUST be rejected (`F04`)!
    const staleApplied = useStudioStore.getState().loadMPDScene(
      SHARED_SUBMODEL_MPD.replace('100 0 0', '200 0 0'),
      {
        label: 'Stale Job Completion',
        expectedCurrentRevision: certifiedRev,
      }
    );
    expect(staleApplied).toBe(false);
    expect(useStudioStore.getState().sceneRevision).toBe(editedRev);
    expect(useStudioStore.getState().staleResultNotice).toMatch(/Scene changed while job ran/i);

    // Undo restores both exact original MPD AND verifiedSceneRevision + inventoryReport (`F05`)!
    expect(useStudioStore.getState().undo()).toBe(true);
    expect(useStudioStore.getState().sceneRevision).toBe(certifiedRev);
    expect(useStudioStore.getState().verifiedSceneRevision).toBe(certifiedRev);
    expect(useStudioStore.getState().inventoryReport).toEqual(ledgerReport);
  });
});
