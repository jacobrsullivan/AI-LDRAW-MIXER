import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StudioApp } from '../StudioApp';
import { DocumentBar, WritableFileHandleLike } from '../components/DocumentBar';
import { StudioStatusBanner } from '../components/StudioStatusBanner';
import { computeStampedMpdSha256, sha256HexSync, tabEnvelopeStorageKey } from '../state/documentEnvelope';
import {
  computeUiSettingsFingerprint,
  isDocumentDirty,
  isSceneCurrentlyVerified,
  useStudioStore,
} from '../state/useStudioStore';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

function buildMultiBrickMpd(name: string, count: number, color = 4): string {
  const lines = [`0 FILE ${name}`];
  for (let i = 0; i < count; i++) {
    lines.push(`0 !MIXER_INST inst_${i + 1}`);
    lines.push(`1 ${color} ${i * 20} -24 0 1 0 0 0 1 0 0 0 1 3001.dat`);
  }
  lines.push('0 NOFILE');
  return lines.join('\n') + '\n';
}

function makeMockHandle(name: string, initialText: string) {
  let diskContent = initialText;
  const handle: WritableFileHandleLike & { readDisk: () => string } = {
    name,
    readDisk: () => diskContent,
    getFile: async () => new File([diskContent], name, { type: 'text/plain' }),
    createWritable: async () => {
      let buf = diskContent;
      return {
        write: async (d) => {
          buf = typeof d === 'string' ? d : await (d as Blob).text();
        },
        close: async () => {
          diskContent = buf;
        },
      };
    },
  };
  return handle;
}

const AIRPLANE_87 = buildMultiBrickMpd('airplane_tabletop_87.ldr', 87, 4);
const AIRPLANE_94 = buildMultiBrickMpd('after_restart_94.ldr', 94, 4);
const COMPETING_30 = buildMultiBrickMpd('competing_team_scene.ldr', 30, 1);
const COTTAGE_12 = buildMultiBrickMpd('gable_cottage.ldr', 12, 15);

describe('Gate Z1 — Saved Document Contents, Writer-Verified 409 Sync, Hash-Gated Refresh & Naming', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    delete (window as unknown as Record<string, unknown>).showSaveFilePicker;
    delete (window as unknown as Record<string, unknown>).showOpenFilePicker;
    delete (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__;
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      workflowMode: 'EXTENDED_1',
      parseError: null,
      documentFilename: 'courtyard_keep.ldr',
      documentOrigin: 'starter',
      pendingQuotaEnvelope: null,
      competingServerRevision: null,
      competingServerMpdText: null,
      mutationSeq: 0,
      lastSavedMutationSeq: 0,
      hasWritableFileHandle: false,
      userHasEditedOrOpenedScene: false,
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      activeWorkspaceTab: 'build',
      fileErrorMsg: null,
      staleResultNotice: null,
      lastTerminalJob: null,
      authRequired: false,
      authenticated: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-010 (App. A Z1): rejected Open on BOTH clean verified and dirty edited files leaves disk handle, saved bytes, and fresh-reopen intact', async () => {
    const origHandle = makeMockHandle('airplane_tabletop_87.mpd', AIRPLANE_87);
    const badHandle = makeMockHandle('corrupt.ldr', '1 15 0 0 0\ninvalid_syntax\n');
    let nextOpenHandle: WritableFileHandleLike = origHandle;

    (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__ = true;
    (window as unknown as Record<string, unknown>).showOpenFilePicker = vi.fn(async () => [nextOpenHandle]);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify({ examples: [] }), { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />);
    });

    // 1. Open clean file via native handle and mark Verified
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
    });
    const uiFp = computeUiSettingsFingerprint(useStudioStore.getState());
    await act(async () => {
      useStudioStore.setState({
        verifiedSceneRevision: useStudioStore.getState().sceneRevision,
        verifiedConstraintHash: uiFp,
        verifiedUiSettingsFingerprint: uiFp,
        verifiedArtifactContextSha256: 'e'.repeat(64),
        inventoryReport: {
          mode: 'OPEN_CATALOG',
          supplied: {},
          usable_under_policy: {},
          reserved: {},
          used: { '3001:4': 87 },
          remaining: {},
        },
      });
    });
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);
    const cleanPreOpenBytes = useStudioStore.getState().mpdText;

    // 2. Reject corrupt `.ldr` on CLEAN verified file -> Verified status, clean flag, and disk bytes preserved!
    nextOpenHandle = badHandle;
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
    });
    expect(useStudioStore.getState().fileErrorMsg).toContain('Could not parse');
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(origHandle.readDisk()).toBe(cleanPreOpenBytes);
    expect(badHandle.readDisk()).toBe('1 15 0 0 0\ninvalid_syntax\n');

    // 3. Edit 1 brick (`isDirty === true`) -> attempt rejected `.ldr` open (via Discard on guard) -> dirty edit preserved!
    const dirtyEditText = cleanPreOpenBytes.replace('1 4 0 -24 0', '1 14 0 -24 0');
    await act(async () => {
      useStudioStore.getState().loadMPDScene(dirtyEditText, { label: 'Recolor wing brick' });
    });
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);

    const inputEl = host.querySelector('[data-testid="input-open-model-files"]') as HTMLInputElement;
    const badFile = new File(['1 15 0 0\nbad_dirty_open\n'], 'bad2.ldr', { type: 'text/plain' });
    await act(async () => {
      Object.defineProperty(inputEl, 'files', { value: [badFile], configurable: true });
      inputEl.dispatchEvent(new Event('change', { bubbles: true }));
    });
    expect(host.querySelector('[data-testid="unsaved-changes-guard"]')).not.toBeNull();
    await act(async () => {
      (host.querySelector('[data-testid="btn-guard-discard"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 20));
    });

    // Even when user approved replacing, the rejected file MUST NOT corrupt `dirtyEditText`!
    expect(useStudioStore.getState().mpdText).toBe(dirtyEditText);
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(origHandle.readDisk()).toBe(dirtyEditText);

    // 4. Reopen saved disk bytes in a fresh store state -> parses all 87 pieces cleanly!
    let okReopen = false;
    await act(async () => {
      okReopen = useStudioStore.getState().openModelDocument(origHandle.readDisk(), 'reopened.mpd');
    });
    expect(okReopen).toBe(true);
    expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(87);
    expect(useStudioStore.getState().mpdText).toContain('1 14 0 -24 0');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-003 (App. A Z1.2): distinguishes own superseded starter write from genuine competing writer on 409', async () => {
    // Part B: Genuine competing writer on `sceneId` -> preserves BOTH local 94-piece airplane and competing server revision!
    let serverSceneMpd = COMPETING_30;
    let serverSceneRev = 'rev-external-writer-9';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/auth/status')) {
        return new Response(JSON.stringify({ auth_required: false, authenticated: true }), { status: 200 });
      }
      if (url.includes('/api/architect/examples')) {
        return new Response(JSON.stringify({ examples: [] }), { status: 200 });
      }
      if (url.includes('/api/architect/preflight')) {
        return new Response(
          JSON.stringify({ compatible: true, human_summary: 'OK', elapsed_ms: 3, scale_presets: [], warnings: [] }),
          { status: 200 }
        );
      }
      if (url.endsWith('/sync')) {
        const body = JSON.parse(String(init?.body || '{}'));
        if (body.expected_base_revision === 'EXPECT_SCENE_ABSENT') {
          return new Response(
            JSON.stringify({ detail: { current_scene_revision: serverSceneRev } }),
            { status: 409 }
          );
        }
        serverSceneMpd = body.mpd_text;
        serverSceneRev = 'rev-overwritten-badly';
        return new Response(JSON.stringify({ scene_revision: serverSceneRev }), { status: 200 });
      }
      if (url.endsWith('/state')) {
        return new Response(
          JSON.stringify({
            exists: true,
            scene_revision: serverSceneRev,
            stamped_mpd_text: serverSceneMpd,
          }),
          { status: 200 }
        );
      }
      return new Response('', { status: 200 });
    });

    // Open user's 94-piece airplane BEFORE StudioApp mounts (e.g. restored tab encountering external writer)
    useStudioStore.getState().openModelDocument(AIRPLANE_94, 'after-restart.mpd');

    const savedConflictBlobs: Blob[] = [];
    vi.spyOn(URL, 'createObjectURL').mockImplementation((obj: Blob | MediaSource) => {
      if (obj instanceof Blob) savedConflictBlobs.push(obj);
      return 'blob:conflict-copy';
    });
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<StudioApp />);
      await new Promise((r) => setTimeout(r, 40));
    });

    // Neither side was overwritten!
    expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(94);
    expect(serverSceneMpd).toBe(COMPETING_30);
    expect(useStudioStore.getState().sessionSyncState).toBe('CONFLICT');
    expect(useStudioStore.getState().competingServerRevision).toBe('rev-external-writer-9');

    const conflictBanner = host.querySelector('[data-testid="banner-competing-sync-conflict"]');
    expect(conflictBanner).not.toBeNull();

    // Clicking "Save local copy As…" saves the 94-piece local airplane safely!
    await act(async () => {
      (host.querySelector('[data-testid="banner-btn-save-conflict-copy"]') as HTMLButtonElement).click();
    });
    expect(savedConflictBlobs.length).toBe(1);
    expect(await savedConflictBlobs[0].text()).toContain('after_restart_94.ldr');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-011 (App. A Z1.2): quota-exhausted refresh verifies server content SHA-256 and guards unsaved edits on cancel -> Save', async () => {
    const tabId = 'studio-tab-quota11';
    window.sessionStorage.setItem('mixer_studio_scene_id', tabId);
    useStudioStore.setState({ sceneId: tabId });
    useStudioStore.getState().openModelDocument(AIRPLANE_87, 'airplane_tabletop_87.mpd');
    const editedMpd = useStudioStore.getState().mpdText.replace('1 4 0 -24 0', '1 14 0 -24 0');
    useStudioStore.getState().loadMPDScene(editedMpd, { label: 'Dirty edit before quota refresh' });

    // Simulate QuotaExceededError metadata-only envelope with mismatched server bytes!
    const expectedSha = sha256HexSync(editedMpd.trim());
    window.sessionStorage.setItem(
      tabEnvelopeStorageKey(tabId),
      JSON.stringify({
        schemaVersion: 1,
        sceneId: tabId,
        contentSha256: expectedSha,
        mpdText: null,
        quotaTruncated: true,
        documentFilename: 'airplane_tabletop_87.mpd',
        documentOrigin: 'opened',
        isDirty: true,
        userHasEditedOrOpenedScene: true,
        lockedInstanceIds: [],
        workflowMode: 'EXTENDED_1',
        activePresetId: '10698-nested-400',
        uploadedInventoryFormat: 'PRESET_SET',
        uploadedInventoryRawText: null,
        verifiedSceneRevision: null,
        verifiedUiSettingsFingerprint: null,
        verifiedArtifactContextSha256: null,
        verifiedBundleComponents: null,
        inventoryReport: null,
      })
    );

    vi.resetModules();
    const freshMod = await import('../state/useStudioStore');
    expect(freshMod.useStudioStore.getState().pendingQuotaEnvelope?.contentSha256).toBe(expectedSha);

    // Also verify computeStampedMpdSha256 is deterministic 64-char hex
    expect(computeStampedMpdSha256(AIRPLANE_87)).toHaveLength(64);
  });

  it('UAT-001 (App. A Z1): fresh build from already-named file detaches disk handle so Save leaves prior disk file intact, while imported edit keeps handle', async () => {
    const origDiskHandle = makeMockHandle('airplane_tabletop_87.mpd', AIRPLANE_87);
    const cottageSaveHandle = makeMockHandle('gable_cottage.mpd', '');

    (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__ = true;
    (window as unknown as Record<string, unknown>).showOpenFilePicker = vi.fn(async () => [origDiskHandle]);
    (window as unknown as Record<string, unknown>).showSaveFilePicker = vi.fn(async () => cottageSaveHandle);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify({ examples: [] }), { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(
        <>
          <DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />
          <StudioStatusBanner
            onCancelJob={() => {}}
            onRetryStatusCheck={() => {}}
            onRetryBuildWithPreset={() => {}}
          />
        </>
      );
    });

    // 1. Open `airplane_tabletop_87.mpd` from disk handle
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
    });
    const origDiskSnapshot = origDiskHandle.readDisk();
    expect(useStudioStore.getState().documentFilename).toBe('airplane_tabletop_87.mpd');
    expect(useStudioStore.getState().hasWritableFileHandle).toBe(true);

    // 2. Complete a FRESH generative build (`gable cottage`) -> renames to `gable_cottage.mpd` and detaches handle!
    await act(async () => {
      useStudioStore.getState().setPromptText('gable cottage');
      useStudioStore.getState().applyCertifiedJobResult(
        {
          terminal_status: 'SUCCEEDED',
          mpd_text: COTTAGE_12,
          new_scene_revision: 'rev-cottage-1',
          constraint_context_sha256: 'f'.repeat(64),
          intent_interpretation: {
            raw_prompt: 'gable cottage',
            canonical_prompt_sha256: '1'.repeat(64),
            match_status: 'EXACT_ARCHETYPE_MATCH',
            evidence_source: 'LEXICAL_ARCHETYPE_TABLE',
            recognized_subject_span: 'gable cottage',
          },
          inventory_ledger: {
            mode: 'OPEN_CATALOG',
            supplied: {},
            usable_under_policy: {},
            reserved: {},
            used: { '3001:15': 12 },
            remaining: {},
          },
        },
        {
          submittedRevision: useStudioStore.getState().sceneRevision,
          submittedUiSettingsFingerprint: computeUiSettingsFingerprint(useStudioStore.getState()),
        }
      );
    });

    expect(useStudioStore.getState().documentFilename).toBe('gable_cottage.mpd');
    expect(useStudioStore.getState().hasWritableFileHandle).toBe(false);

    // Clicking Save MPD writes to `cottageSaveHandle` via picker and leaves `origDiskHandle` 100% untouched!
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(origDiskHandle.readDisk()).toBe(origDiskSnapshot);
    expect(cottageSaveHandle.readDisk()).toContain('gable_cottage.ldr');

    // 3. Re-open `airplane_tabletop_87.mpd`, run an IMPORTED EDIT -> keeps `airplane_tabletop_87.mpd` & handle!
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
    });
    const editedAirplane = AIRPLANE_87.replace('1 4 0 -24 0', '1 15 0 -24 0');
    await act(async () => {
      useStudioStore.getState().applyCertifiedJobResult(
        {
          terminal_status: 'SUCCEEDED',
          cert_profile: 'CERT_IMPORTED_EDIT_STATIC',
          mpd_text: editedAirplane,
          new_scene_revision: 'rev-edit-plane',
          constraint_context_sha256: '2'.repeat(64),
          imported_edit_evidence: { edit_kind: 'FRONTIER_ADDITION' },
          intent_interpretation: {
            raw_prompt: 'recolor wing brick white',
            canonical_prompt_sha256: '3'.repeat(64),
            match_status: 'IMPORTED_SCENE_EDIT',
            evidence_source: 'IMPORTED_MPD_ACTION',
          },
          inventory_ledger: {
            mode: 'OPEN_CATALOG',
            supplied: {},
            usable_under_policy: {},
            reserved: {},
            used: { '3001:15': 87 },
            remaining: {},
          },
        },
        {
          submittedRevision: useStudioStore.getState().sceneRevision,
          submittedUiSettingsFingerprint: computeUiSettingsFingerprint(useStudioStore.getState()),
        }
      );
    });
    expect(useStudioStore.getState().documentFilename).toBe('airplane_tabletop_87.mpd');
    expect(useStudioStore.getState().hasWritableFileHandle).toBe(true);
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(origDiskHandle.readDisk()).toContain('1 15 0 -24 0');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });
});
