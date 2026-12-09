import { describe, expect, it } from 'vitest';
import {
  captureJobSubmissionContext,
  computeConstraintContextHash,
  computeUiSettingsFingerprint,
  isSceneCurrentlyVerified,
  useStudioStore,
} from '../state/useStudioStore';

const BASE_MPD = `0 FILE base.ldr
0 !MIXER_INST b_0
1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
`;

const BUILT_MPD = `0 FILE built.ldr
0 !MIXER_INST b_0
1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 !MIXER_INST b_1
1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
`;

const FINITE_LEDGER = {
  mode: 'FINITE_COLORED',
  is_total_stock: true,
  supplied: { '3001:4': 4 },
  usable_under_policy: { '3001:4': 4 },
  reserved: {},
  used: { '3001:4': 2 },
  remaining: { '3001:4': 2 },
};

describe('Gate W2 — Async Submission Context Binding & Mandatory Server Artifact Digest (A04, R03)', () => {
  it('reproduces §8 A04 probe: loadMPDScene with only expectedCurrentRevision after kit switch never acquires new kit hash or verified badge', () => {
    const store = useStudioStore.getState();
    store.setWorkflowMode('EXTENDED_1');
    store.setActiveInventorySource('PRESET_SET', '10698-nested-150', null);
    store.setFoundationPolicy('TABLE_FRICTION_ONLY');
    store.setCatalogLicensePolicy('FULL_COMPILED_CATALOG');
    store.loadMPDScene(BASE_MPD, { recordHistory: false });

    const oldHash = computeConstraintContextHash(useStudioStore.getState());
    const oldRev = useStudioStore.getState().sceneRevision;

    // User switches active preset while job is running (`10698-nested-150` -> `10698-nested-400`)
    useStudioStore.getState().setActiveInventorySource('PRESET_SET', '10698-nested-400', null);
    const newHash = computeConstraintContextHash(useStudioStore.getState());
    expect(newHash).not.toBe(oldHash);

    // Calling loadMPDScene with only expectedCurrentRevision & verifiedSceneRevision (old panel bug)
    const accepted = useStudioStore.getState().loadMPDScene(BUILT_MPD, {
      sceneRevision: 'rev-server-built-01',
      verifiedSceneRevision: 'rev-server-built-01',
      expectedCurrentRevision: oldRev,
      inventoryReport: FINITE_LEDGER,
    });
    expect(accepted).toBe(true);
    const after = useStudioStore.getState();
    expect(after.verifiedConstraintHash).not.toBe(newHash);
    expect(after.verifiedUiSettingsFingerprint).toBeNull();
    expect(isSceneCurrentlyVerified(after)).toBe(false);
  });

  it('preserves submittedUiSettingsFingerprint via applyCertifiedJobResult: verified when unchanged, unverified when kit/policy/locks drift mid-job', () => {
    const store = useStudioStore.getState();
    store.setWorkflowMode('EXTENDED_1');
    store.setActiveInventorySource('PRESET_SET', '10698-nested-150', null);
    store.setFoundationPolicy('TABLE_FRICTION_ONLY');
    store.setCatalogLicensePolicy('FULL_COMPILED_CATALOG');
    store.setAllowHiddenFiller(true);
    store.setAllowFootprintSplits(true);
    store.setSelectedBrickIds([]);
    store.loadMPDScene(BASE_MPD, { recordHistory: false });

    // 1. Unchanged settings between submission and completion -> Verified!
    const subOk = captureJobSubmissionContext(useStudioStore.getState());
    const appliedOk = useStudioStore.getState().applyCertifiedJobResult(
      {
        terminal_status: 'SUCCEEDED',
        mpd_text: BUILT_MPD,
        new_scene_revision: 'rev-server-ok-1',
        constraint_context_sha256: '1'.repeat(64),
        inventory_ledger: FINITE_LEDGER,
      },
      subOk,
      { label: 'Unchanged settings build' }
    );
    expect(appliedOk).toBe(true);
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);
    expect(useStudioStore.getState().verifiedUiSettingsFingerprint).toBe(subOk.submittedUiSettingsFingerprint);
    expect(useStudioStore.getState().verifiedArtifactContextSha256).toBe('1'.repeat(64));
    expect(useStudioStore.getState().lastKnownServerRevision).toBe('rev-server-ok-1');

    // 2. Kit changed mid-job -> result loads with submission fingerprint, NOT new kit fingerprint, and badge is Unverified!
    const subDrift = captureJobSubmissionContext(useStudioStore.getState());
    useStudioStore.getState().setActiveInventorySource('PRESET_SET', 'adversarial-monochrome', null);
    const liveNewKitFp = computeUiSettingsFingerprint(useStudioStore.getState());
    expect(liveNewKitFp).not.toBe(subDrift.submittedUiSettingsFingerprint);

    const appliedDrift = useStudioStore.getState().applyCertifiedJobResult(
      {
        terminal_status: 'SUCCEEDED',
        mpd_text: BUILT_MPD,
        new_scene_revision: 'rev-server-drift-2',
        constraint_context_sha256: '2'.repeat(64),
        inventory_ledger: FINITE_LEDGER,
      },
      subDrift,
      { label: 'Drifted kit build' }
    );
    expect(appliedDrift).toBe(true);
    const driftedState = useStudioStore.getState();
    expect(driftedState.verifiedUiSettingsFingerprint).toBe(subDrift.submittedUiSettingsFingerprint);
    expect(driftedState.verifiedUiSettingsFingerprint).not.toBe(liveNewKitFp);
    expect(isSceneCurrentlyVerified(driftedState)).toBe(false);
    expect(driftedState.staleResultNotice).toMatch(/Settings changed while job ran/i);

    // 3. Lock set changed mid-job also prevents verified badge under drifted lock context
    useStudioStore.getState().setActiveInventorySource('PRESET_SET', '10698-nested-150', null);
    const subLockDrift = captureJobSubmissionContext(useStudioStore.getState());
    useStudioStore.getState().toggleLockBricks(['b_0']);
    useStudioStore.getState().applyCertifiedJobResult(
      {
        terminal_status: 'SUCCEEDED',
        mpd_text: BUILT_MPD,
        new_scene_revision: 'rev-server-lock-3',
        constraint_context_sha256: '3'.repeat(64),
        inventory_ledger: FINITE_LEDGER,
      },
      subLockDrift
    );
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);
    useStudioStore.getState().toggleLockBricks(['b_0']); // unlock back to []

    // 4. R03: Certified SUCCEEDED payload missing `constraint_context_sha256` is rejected hard!
    const subMissingSha = captureJobSubmissionContext(useStudioStore.getState());
    expect(() =>
      useStudioStore.getState().applyCertifiedJobResult(
        {
          terminal_status: 'SUCCEEDED',
          mpd_text: BUILT_MPD,
          new_scene_revision: 'rev-server-no-sha',
          inventory_ledger: FINITE_LEDGER,
        },
        subMissingSha
      )
    ).toThrow(/constraint_context_sha256/i);
  });
});
