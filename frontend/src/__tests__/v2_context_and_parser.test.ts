import { describe, expect, it } from 'vitest';
import { MPDParseError, parseMPDDocument } from '../ldraw-mpd/mpdParser';
import {
  computeUiSettingsFingerprint,
  isSceneCurrentlyVerified,
  useStudioStore,
} from '../state/useStudioStore';

const VALID_CERTIFIED_MPD = `0 FILE tower.ldr
0 !MIXER_INST b_base
1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 !MIXER_INST b_top
1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
`;

describe('Gate V2 — Constraint-Bound Verification Badges & Strict MPD Parser Parity (N05)', () => {
  it('invalidates verification badges on policy/kit switches, across Undo after kit change, and on failed parse', () => {
    const store = useStudioStore.getState();
    store.setWorkflowMode('EXTENDED_1');
    store.setActiveInventorySource('PRESET_SET', '10698-nested-400', null);
    store.setCatalogLicensePolicy('FULL_COMPILED_CATALOG');
    store.setFoundationPolicy('TABLE_FRICTION_ONLY');
    store.setAllowHiddenFiller(true);
    store.setAllowFootprintSplits(true);

    const ledger = {
      mode: 'FINITE_COLORED',
      is_total_stock: true,
      supplied: { '3001:71': 4 },
      usable_under_policy: { '3001:71': 4 },
      reserved: {},
      used: { '3001:71': 2 },
      remaining: { '3001:71': 2 },
    };

    expect(store.loadMPDScene(VALID_CERTIFIED_MPD, { recordHistory: false })).toBe(true);
    const certRev = useStudioStore.getState().sceneRevision;
    expect(
      useStudioStore.getState().loadMPDScene(VALID_CERTIFIED_MPD, {
        recordHistory: false,
        inventoryReport: ledger,
        verifiedSceneRevision: certRev,
        verifiedUiSettingsFingerprint: computeUiSettingsFingerprint(useStudioStore.getState()),
        verifiedArtifactContextSha256: 'b'.repeat(64),
      })
    ).toBe(true);
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);

    // 1. Changing catalog license policy or foundation policy immediately invalidates verification (`N05`)
    useStudioStore.getState().setCatalogLicensePolicy('ATTRIBUTION_ONLY_CATALOG');
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);
    expect(useStudioStore.getState().verifiedSceneRevision).toBeNull();

    // Re-certify under ATTRIBUTION_ONLY_CATALOG + 10698-nested-400
    useStudioStore.getState().loadMPDScene(VALID_CERTIFIED_MPD, {
      recordHistory: false,
      inventoryReport: ledger,
      verifiedSceneRevision: certRev,
      verifiedUiSettingsFingerprint: computeUiSettingsFingerprint(useStudioStore.getState()),
      verifiedArtifactContextSha256: 'c'.repeat(64),
    });
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);

    // 2. Edit scene -> switch active kit to `adversarial-monochrome` -> press Undo():
    //    Undo restores the previous MPD geometry, MUST NOT restore a green badge for the old kit (`N05`)!
    const movedMpd = VALID_CERTIFIED_MPD.replace('1 71 0 -24 0', '1 71 20 -24 0');
    expect(useStudioStore.getState().loadMPDScene(movedMpd, { label: 'Move top brick' })).toBe(true);
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);

    useStudioStore.getState().setActiveInventorySource('PRESET_SET', 'adversarial-monochrome', null);
    expect(useStudioStore.getState().undo()).toBe(true);
    expect(useStudioStore.getState().sceneRevision).toBe(certRev);
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);
    expect(useStudioStore.getState().verifiedSceneRevision).toBeNull();

    // 3. Re-certify, then enter malformed `1 BAD LINE` in Monaco: parse fails AND clears verifiedSceneRevision!
    useStudioStore.getState().loadMPDScene(VALID_CERTIFIED_MPD, {
      recordHistory: false,
      inventoryReport: ledger,
      verifiedSceneRevision: certRev,
      verifiedUiSettingsFingerprint: computeUiSettingsFingerprint(useStudioStore.getState()),
      verifiedArtifactContextSha256: 'd'.repeat(64),
    });
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);

    const badMpd = VALID_CERTIFIED_MPD.replace('0 NOFILE', '1 BAD LINE\n0 NOFILE');
    expect(useStudioStore.getState().loadMPDScene(badMpd, { label: 'Corrupt Type-1' })).toBe(false);
    expect(useStudioStore.getState().parseError).toMatch(/Malformed Type-1/i);
    expect(useStudioStore.getState().verifiedSceneRevision).toBeNull();
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);

    // Trailing non-Type-0 line after `0 NOFILE` also fails closed!
    const trailingBad = VALID_CERTIFIED_MPD + '1 BAD LINE\n';
    expect(useStudioStore.getState().loadMPDScene(trailingBad, { label: 'Trailing corrupt' })).toBe(false);
    expect(useStudioStore.getState().parseError).toMatch(/outside 0 FILE/i);
    expect(useStudioStore.getState().verifiedSceneRevision).toBeNull();
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);
  });

  it('rejects malformed Type-1 records, inline Type-2..5 primitives, embedded .dat blocks, and global duplicate 0 !MIXER_INST tags', () => {
    // Malformed Type-1 (< 15 tokens)
    expect(() => parseMPDDocument('0 FILE main.ldr\n1 BAD LINE\n0 NOFILE\n')).toThrow(MPDParseError);

    // Non-integer color code
    expect(() =>
      parseMPDDocument('0 FILE main.ldr\n1 4.5 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n')
    ).toThrow(MPDParseError);

    // Inline Type-3 triangle primitive
    expect(() =>
      parseMPDDocument(
        '0 FILE main.ldr\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n3 4 0 0 0 10 0 0 0 10 0\n0 NOFILE\n'
      )
    ).toThrow(MPDParseError);

    // Embedded .dat part block
    expect(() =>
      parseMPDDocument(
        '0 FILE main.ldr\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 custom.dat\n0 NOFILE\n0 FILE custom.dat\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n'
      )
    ).toThrow(MPDParseError);

    // Duplicate `0 !MIXER_INST` within the same block
    expect(() =>
      parseMPDDocument(
        '0 FILE main.ldr\n0 !MIXER_INST dup_tag\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 !MIXER_INST dup_tag\n1 71 40 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n'
      )
    ).toThrow(MPDParseError);

    // Malformed Type-1 inside block (not just trailing after 0 NOFILE)
    expect(() =>
      parseMPDDocument('0 FILE main.ldr\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n1 BAD LINE\n0 NOFILE\n')
    ).toThrow(MPDParseError);
  });
});
