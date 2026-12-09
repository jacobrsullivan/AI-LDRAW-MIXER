import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DocumentBar, WritableFileHandleLike } from '../components/DocumentBar';
import { StudioStatusBanner } from '../components/StudioStatusBanner';
import { isDocumentDirty, isSceneCurrentlyVerified, useStudioStore } from '../state/useStudioStore';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const SAMPLE_MPD_A = `0 FILE alpha.ldr\n0 !MIXER_INST b1\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`;
const SAMPLE_MPD_B = `0 FILE beta.ldr\n0 !MIXER_INST b1\n1 15 20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`;

function createMockFileHandle(name: string, initialContent: string) {
  let content = initialContent;
  let writeDelayPromise: Promise<void> | null = null;
  let shouldFailWrite = false;

  const handle: WritableFileHandleLike & {
    readDiskContent: () => string;
    setWriteDelay: (p: Promise<void> | null) => void;
    setShouldFail: (fail: boolean) => void;
  } = {
    name,
    readDiskContent: () => content,
    setWriteDelay: (p) => {
      writeDelayPromise = p;
    },
    setShouldFail: (fail) => {
      shouldFailWrite = fail;
    },
    getFile: async () => new File([content], name, { type: 'text/plain' }),
    createWritable: async () => {
      let pendingBuf = content;
      return {
        write: async (data) => {
          if (writeDelayPromise) {
            await writeDelayPromise;
          }
          if (shouldFailWrite) {
            throw new Error('Simulated disk full / permission denied');
          }
          pendingBuf = typeof data === 'string' ? data : await (data as Blob).text();
        },
        close: async () => {
          if (shouldFailWrite) {
            throw new Error('Simulated close failure');
          }
          content = pendingBuf;
        },
      };
    },
  };
  return handle;
}

describe('Gate X4 — DocumentBar Persistence Matrix, .mixer.zip Verification, 3-Tab Continuity & Recovery', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    delete (window as unknown as Record<string, unknown>).showSaveFilePicker;
    delete (window as unknown as Record<string, unknown>).showOpenFilePicker;
    delete (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__;
    useStudioStore.setState({
      documentFilename: 'courtyard_keep.ldr',
      mutationSeq: 0,
      lastSavedMutationSeq: 0,
      hasWritableFileHandle: false,
      activeWorkspaceTab: 'build',
      activeJobId: null,
      activeJobStage: '',
      activeJobStartedAtMs: null,
      statusDisconnectedJobId: null,
      sessionSyncErrorMsg: null,
      fileErrorMsg: null,
      lastErrorFocusTarget: null,
      lastTerminalJob: null,
      staleResultNotice: null,
      displayMode: 'WEBGL_OK',
      loadedBrickCount: 5,
      expectedBrickCount: 5,
    });
  });

  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).showSaveFilePicker;
    delete (window as unknown as Record<string, unknown>).showOpenFilePicker;
    delete (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__;
  });

  it('Save As leaves original file untouched, ordinary Save updates active handle, and edit-during-save keeps isDirty=true', async () => {
    const origHandle = createMockFileHandle('original.mpd', SAMPLE_MPD_A);
    const saveAsHandle = createMockFileHandle('copy-v2.mpd', '');

    (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__ = true;
    const openPickerSpy = vi.fn(async () => [origHandle]);
    const savePickerSpy = vi.fn(async () => saveAsHandle);
    (window as unknown as Record<string, unknown>).showOpenFilePicker = openPickerSpy;
    (window as unknown as Record<string, unknown>).showSaveFilePicker = savePickerSpy;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify({ examples: [] }), { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />);
    });

    // 1. Untouched starter scene has isDirty === false (`0` false dirty markers!)
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
    expect(host.querySelector('[data-testid="doc-dirty-indicator"]')).toBeNull();

    // 2. Open `original.mpd` via native handle -> clean (`isDirty === false`)
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
    });
    expect(useStudioStore.getState().documentFilename).toBe('original.mpd');
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);

    // 3. Edit scene -> becomes dirty (`*`)
    await act(async () => {
      useStudioStore.getState().loadMPDScene(SAMPLE_MPD_B, { label: 'Edit brick color' });
    });
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);
    expect(host.querySelector('[data-testid="doc-dirty-indicator"]')).not.toBeNull();

    // 4. Save As -> writes to `copy-v2.mpd` AND leaves `original.mpd` byte-for-byte untouched!
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-as-model"]') as HTMLButtonElement).click();
    });
    expect(savePickerSpy).toHaveBeenCalledTimes(1);
    expect(origHandle.readDiskContent()).toBe(SAMPLE_MPD_A);
    expect(saveAsHandle.readDiskContent()).toContain('1 15 20 -24 0');
    expect(useStudioStore.getState().documentFilename).toBe('copy-v2.mpd');
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);

    // 5. Ordinary Save with concurrent edit-during-save (`mutationSeq > seqAtSaveStart`)!
    let releaseSlowWrite!: () => void;
    const slowGate = new Promise<void>((resolve) => {
      releaseSlowWrite = resolve;
    });
    saveAsHandle.setWriteDelay(slowGate);

    const editedDuringSaveMpd = `0 FILE gamma.ldr\n0 !MIXER_INST b1\n1 14 40 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`;
    await act(async () => {
      useStudioStore.getState().loadMPDScene( SAMPLE_MPD_A, { label: 'Edit 1 before save' });
    });
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);

    // Start ordinary Save (does NOT call showSaveFilePicker a second time!)
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(savePickerSpy).toHaveBeenCalledTimes(1);

    // Mutate scene WHILE `writable.write` is still awaiting!
    await act(async () => {
      useStudioStore.getState().loadMPDScene(editedDuringSaveMpd, { label: 'Concurrent edit mid-save' });
    });

    // Finish slow write -> `lastSavedMutationSeq` catches up ONLY to `Edit 1`, so `Concurrent edit` stays DIRTY!
    await act(async () => {
      releaseSlowWrite();
      await slowGate;
    });
    saveAsHandle.setWriteDelay(null);
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);
    expect(host.querySelector('[data-testid="doc-dirty-indicator"]')).not.toBeNull();

    // Complete final Save -> now clean and disk has `editedDuringSaveMpd`!
    await act(async () => {
      (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
    });
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
    expect(saveAsHandle.readDiskContent()).toContain('1 14 40 -24 0');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('failed or cancelled Save aborts pending Open/Example replacement and preserves unsaved edits; tests Download MPD fallback', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(
        JSON.stringify({
          examples: [
            {
              id: 'twin_wing_biplane',
              title: 'Biplane',
              filename: 'twin_wing_biplane.mpd',
              description: 'Test example',
              mpd_text: SAMPLE_MPD_B,
            },
          ],
        }),
        { status: 200 }
      );
    });

    // Configure `showSaveFilePicker` to fail with a write error first
    const failingHandle = createMockFileHandle('fail.mpd', '');
    failingHandle.setShouldFail(true);
    (window as unknown as Record<string, unknown>).showSaveFilePicker = vi.fn(async () => failingHandle);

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

    // Make unsaved user edit
    const preciousEdit = `0 FILE precious.ldr\n0 !MIXER_INST p99\n1 1 60 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`;
    await act(async () => {
      useStudioStore.getState().loadMPDScene(preciousEdit, { label: 'Precious user work' });
    });
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);

    // Attempt to open built-in example -> triggers unsaved-changes guard
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-examples"]') as HTMLButtonElement).click();
    });
    await act(async () => {
      (host.querySelector('[data-testid="example-item-twin_wing_biplane"]') as HTMLButtonElement).click();
    });
    expect(host.querySelector('[data-testid="unsaved-changes-guard"]')).not.toBeNull();

    // Click "Save & Continue" while save fails -> replacement MUST abort and precious edits remain intact!
    await act(async () => {
      (host.querySelector('[data-testid="btn-guard-save-and-continue"]') as HTMLButtonElement).click();
    });
    expect(useStudioStore.getState().mpdText).toContain('precious.ldr');
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);
    expect(useStudioStore.getState().fileErrorMsg).toContain('Could not save');

    // Dismiss error -> keyboard focus deterministically returns to `#studio-btn-save-model`!
    await act(async () => {
      (host.querySelector('[data-testid="btn-dismiss-error"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 10));
    });
    expect(document.activeElement?.id).toBe('studio-btn-save-model');

    // Remove `showSaveFilePicker` and re-render -> primary button cleanly switches to "Download MPD" fallback!
    delete (window as unknown as Record<string, unknown>).showSaveFilePicker;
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
    const saveBtn = host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement;
    expect(saveBtn.textContent).toBe('Download MPD');

    const createObjSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-mpd');
    const revokeSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    await act(async () => {
      saveBtn.click();
    });
    expect(createObjSpy).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
    revokeSpy.mockRestore();

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('rejects lone .bundle.json missing companions, accepts verified .mixer.zip, revokes Verified on edit, and preserves running job across tabs', async () => {
    const fakeArtifactSha = 'a'.repeat(64);
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.endsWith('/api/architect/examples')) {
        return new Response(JSON.stringify({ examples: [] }), { status: 200 });
      }
      if (url.endsWith('/api/architect/verify-bundle')) {
        const body = JSON.parse(String(init?.body || '{}'));
        if (body.bundle_json_text && !body.mpd_text) {
          return new Response(
            JSON.stringify({
              passed: false,
              reasons: ['MISSING_COMPANION_FILES: plane.mpd, plane.cert.json, plane.sidecar.json missing'],
              missing_companions: ['plane.mpd', 'plane.cert.json', 'plane.sidecar.json'],
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({
            passed: true,
            verification_level: 'COMPLETE_V3_BUNDLE',
            reasons: [],
            filename: 'biplane.mpd',
            mpd_text: SAMPLE_MPD_A,
            artifact_context_sha256: fakeArtifactSha,
            constraint_context: {
              foundation_policy: 'TABLE_FRICTION_ONLY',
              catalog_license_policy: 'ATTRIBUTION_ONLY_CATALOG',
              inventory_input_snapshot: {
                mode: 'OPEN_CATALOG',
                allow_hidden_color_substitution: true,
                allow_same_footprint_split: true,
              },
            },
            inventory_ledger: {
              mode: 'OPEN_CATALOG',
              supplied: {},
              usable_under_policy: {},
              reserved: {},
              used: { '3001:4': 1 },
              remaining: {},
            },
            dat_alignment_status: 'VERIFIED_OFFICIAL_DAT_AND_JOINTS',
          }),
          { status: 200 }
        );
      }
      return new Response('{}', { status: 200 });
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

    const inputEl = host.querySelector('[data-testid="input-open-model-files"]') as HTMLInputElement;

    // 1. Opening lone `.bundle.json` fails closed and prompts for missing companions
    const loneManifest = new File(['{"bundle_version":"3.0"}'], 'plane.bundle.json', { type: 'application/json' });
    await act(async () => {
      Object.defineProperty(inputEl, 'files', { value: [loneManifest], configurable: true });
      inputEl.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(useStudioStore.getState().fileErrorMsg).toContain('MISSING_COMPANION_FILES');
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);

    // Dismiss error -> returns focus to `#studio-btn-open-model`!
    await act(async () => {
      (host.querySelector('[data-testid="btn-dismiss-error"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 10));
    });
    expect(document.activeElement?.id).toBe('studio-btn-open-model');

    // 2. Opening valid `.mixer.zip` marks scene `Verified` (`COMPLETE_V3_BUNDLE`)
    const zipFile = new File(['PK-mock-zip'], 'biplane.mixer.zip', { type: 'application/zip' });
    await act(async () => {
      Object.defineProperty(inputEl, 'files', { value: [zipFile], configurable: true });
      inputEl.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 25));
    });
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(true);
    expect(host.querySelector('[data-testid="doc-verified-pill"]')?.textContent).toBe('Verified');

    // 3. Editing a single brick immediately revokes `Verified` -> `Unverified`!
    await act(async () => {
      useStudioStore.getState().loadMPDScene(SAMPLE_MPD_B, { label: 'Post-verify user edit' });
    });
    expect(isSceneCurrentlyVerified(useStudioStore.getState())).toBe(false);
    expect(host.querySelector('[data-testid="doc-verified-pill"]')?.textContent).toBe('Unverified');

    // 4. Tab switching during active job preserves `jobId`, `promptText`, and live status banner;
    //    `WALL_CLOCK_TIMEOUT` vs `CANDIDATE_BUDGET_EXHAUSTED` show distinct accurate wording!
    await act(async () => {
      useStudioStore.getState().setPromptText('swept wing airliner');
      useStudioStore.getState().setActiveJobProgress('job-live-777', '[PORTFOLIO_REALIZING] Solving...', Date.now() - 4000);
    });

    for (const tab of ['settings', 'inspect', 'build'] as const) {
      await act(async () => {
        (host.querySelector(`[data-testid="workspace-tab-${tab}"]`) as HTMLButtonElement).click();
      });
      expect(useStudioStore.getState().activeWorkspaceTab).toBe(tab);
      expect(useStudioStore.getState().activeJobId).toBe('job-live-777');
      expect(useStudioStore.getState().promptText).toBe('swept wing airliner');
      expect(host.querySelector('[data-testid="banner-active-job-id"]')?.textContent).toBe('job-live-777');
    }

    // Verify `CANDIDATE_BUDGET_EXHAUSTED` does NOT claim "exceeded the 90-second build limit"
    await act(async () => {
      useStudioStore.getState().setActiveJobProgress(null, '');
      useStudioStore.getState().setLastTerminalJob({
        jobId: 'job-cand-ex',
        terminalStatus: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
        stoppingReason: 'Exhausted 3 realizations',
        budgetExhaustionKind: 'CANDIDATE_BUDGET_EXHAUSTED',
        requestedDims: [28, 26, 24],
        achievedDims: null,
        detachedArtifactAvailable: false,
        datAlignmentStatus: 'UNCHECKED',
        physicalValidationStatus: 'UNKNOWN',
        landmarkNotes: [],
        quarantinedMoldsSkipped: [],
        providerSelectionDiagnostics: {},
        vlmEvaluated: false,
      });
    });
    const candMsg = host.querySelector('[data-testid="banner-budget-message"]')?.textContent || '';
    expect(candMsg).toContain('CANDIDATE_BUDGET_EXHAUSTED');
    expect(candMsg).not.toContain('90-second');

    // Verify `WALL_CLOCK_TIMEOUT` DOES display the 90-second limit wording
    await act(async () => {
      useStudioStore.getState().setLastTerminalJob({
        ...useStudioStore.getState().lastTerminalJob!,
        budgetExhaustionKind: 'WALL_CLOCK_TIMEOUT',
      });
    });
    expect(host.querySelector('[data-testid="banner-budget-message"]')?.textContent).toContain(
      'exceeded the 90-second build limit'
    );

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });
});
