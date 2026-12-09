import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DocumentBar, WritableFileHandleLike } from '../components/DocumentBar';
import { StudioStatusBanner } from '../components/StudioStatusBanner';
import { useStudioStore } from '../state/useStudioStore';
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

const AIRPLANE_87 = buildMultiBrickMpd('airplane_87.ldr', 87, 4);
const RESTART_94 = buildMultiBrickMpd('restart_94.ldr', 94, 15);

describe('Phase R0 -> R4 Behavioral UAT RC2 Reproducers (UAT-013 & UAT-002 Ladder)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    delete (window as unknown as Record<string, unknown>).showSaveFilePicker;
    delete (window as unknown as Record<string, unknown>).showOpenFilePicker;
    delete (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__;
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      authBootChecked: true,
      authRequired: false,
      authenticated: true,
      starterSyncState: 'SYNCED',
      workflowMode: 'EXTENDED_1',
      inventoryScope: 'FINITE_KIT',
      referenceMode: 'NONE',
      parseError: null,
      documentEpoch: 1,
      documentFilename: 'courtyard_keep.ldr',
      documentOrigin: 'starter',
      mutationSeq: 0,
      lastSavedMutationSeq: 0,
      hasWritableFileHandle: false,
      userHasEditedOrOpenedScene: false,
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      activeWorkspaceTab: 'build',
      fileErrorMsg: null,
      lastTerminalJob: null,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-013: completing a delayed Save MPD As for document A after opening document B must NOT attach A handle to B or overwrite A on Save', async () => {
    let diskAContents = '';
    let diskBContents = '';
    let resolveCloseA!: () => void;

    const handleACopy: WritableFileHandleLike = {
      name: 'original-copy.mpd',
      createWritable: async () => {
        let buf = '';
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            await new Promise<void>((res) => {
              resolveCloseA = res;
            });
            diskAContents = buf;
          },
        };
      },
    };

    const handleBSave: WritableFileHandleLike = {
      name: 'restart-original-saved.mpd',
      createWritable: async () => {
        let buf = '';
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            diskBContents = buf;
          },
        };
      },
    };

    let pickerCall = 0;
    (window as unknown as Record<string, unknown>).showSaveFilePicker = vi.fn(async () => {
      pickerCall += 1;
      return pickerCall === 1 ? handleACopy : handleBSave;
    });
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify({ examples: [] }), { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(<DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />);
      });

      // 1. Open 87-piece Document A
      await act(async () => {
        useStudioStore.getState().openModelDocument(AIRPLANE_87, 'airplane_tabletop_87.mpd');
      });
      expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(87);

      // 2. Start Save MPD As... on Document A (`handleACopy.close()` stays open)
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-as-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(typeof resolveCloseA).toBe('function');

      // 3. Before Document A's close() completes, user opens 94-piece Document B!
      await act(async () => {
        useStudioStore.getState().openModelDocument(RESTART_94, 'restart-original.mpd');
      });
      expect(useStudioStore.getState().documentFilename).toBe('restart-original.mpd');
      expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(94);

      // 4. Allow Document A's earlier Save As stream to finish closing
      await act(async () => {
        resolveCloseA();
        await new Promise((r) => setTimeout(r, 15));
      });

      // Document B's active name MUST remain `restart-original.mpd` (not hijacked to `original-copy.mpd`),
      // while `diskAContents` holds Document A's 87 pieces!
      expect(diskAContents).toContain('airplane_87.ldr');
      expect(useStudioStore.getState().documentFilename).toBe('restart-original.mpd');

      // 5. Click ordinary Save MPD on Document B -> MUST write to B's own destination (`handleBSave`),
      // leaving `diskAContents` (Document A's 87 pieces) 100% intact!
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });

      expect(diskAContents).toContain('airplane_87.ldr');
      expect(diskAContents).not.toContain('restart_94.ldr');
      expect(diskBContents).toContain('restart_94.ldr');
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });

  it('UAT-002: bottom-rung budget exhaustion (MINI + CLUTCHED_BASEPLATE + OPEN_CATALOG) terminates cleanly instead of cycling back to CALIBRATED', async () => {
    useStudioStore.setState({
      scalePreset: 'MINI',
      foundationPolicy: 'CLUTCHED_BASEPLATE',
      inventoryScope: 'OPEN_CATALOG',
      promptText: 'castle',
      lastTerminalJob: {
        jobId: 'job-bottom-rung',
        terminalStatus: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
        stoppingReason: 'Candidate budget exhausted at MINI + baseplate + All parts.',
        budgetExhaustionKind: 'CANDIDATE_BUDGET_EXHAUSTED',
        failedRequestSnapshot: {
          scalePreset: 'MINI',
          foundationPolicy: 'CLUTCHED_BASEPLATE',
          inventoryScope: 'OPEN_CATALOG',
          inventoryMode: 'OPEN_CATALOG',
        },
        requestedDims: [8, 8, 24],
        achievedDims: null,
        detachedArtifactAvailable: false,
        datAlignmentStatus: 'UNCHECKED',
        physicalValidationStatus: 'UNKNOWN',
        landmarkNotes: [],
        quarantinedMoldsSkipped: [],
        providerSelectionDiagnostics: {},
        vlmEvaluated: false,
      },
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(
          <StudioStatusBanner
            onCancelJob={() => {}}
            onRetryStatusCheck={() => {}}
            onRetryBuildWithPreset={() => {}}
          />
        );
      });

      // At the bottom rung of the automatic ladder, Studio MUST NOT re-offer `CALIBRATED` in a cycle!
      const cyclingRetryBtn = host.querySelector('[data-testid="banner-btn-retry-standard-size"]');
      expect(cyclingRetryBtn).toBeNull();
      expect(host.textContent?.toLowerCase()).toContain('simplify');
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });
});
