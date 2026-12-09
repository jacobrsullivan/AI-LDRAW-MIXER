import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DocumentBar, WritableFileHandleLike } from '../components/DocumentBar';
import { computeStampedMpdSha256, sha256HexSync } from '../state/documentEnvelope';
import {
  captureJobSubmissionContext,
  isDocumentDirty,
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

const DOC_A_87 = buildMultiBrickMpd('airplane_tabletop_87.ldr', 87, 4);
const DOC_B_94 = buildMultiBrickMpd('restart_original_94.ldr', 94, 15);
const FRESH_BUILD_24 = buildMultiBrickMpd('gable_cottage_24.ldr', 24, 1);
const IMPORTED_EDIT_88 = buildMultiBrickMpd('airplane_tabletop_87.ldr', 88, 4);

describe('Gate R1 — Document-Epoch Save Ownership & Edit-During-Save Control (UAT-013)', () => {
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

  it('Subcase A (Open replacement during Save As): delayed Save As for A writes 87-pc SHA to A and never attaches handle or filename to B', async () => {
    let diskACopy = '';
    let diskBSaved = '';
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
            await new Promise<void>((r) => {
              resolveCloseA = r;
            });
            diskACopy = buf;
          },
        };
      },
    };

    const handleBSaved: WritableFileHandleLike = {
      name: 'doc-b-saved.mpd',
      createWritable: async () => {
        let buf = '';
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            diskBSaved = buf;
          },
        };
      },
    };

    let savePickerCalls = 0;
    (window as unknown as Record<string, unknown>).showSaveFilePicker = vi.fn(async () => {
      savePickerCalls += 1;
      return savePickerCalls === 1 ? handleACopy : handleBSaved;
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

      await act(async () => {
        useStudioStore.getState().openModelDocument(DOC_A_87, 'original.mpd');
      });
      const epochA = useStudioStore.getState().documentEpoch;

      // Start Save MPD As... on A (`original-copy.mpd`, holding close() open)
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-as-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(savePickerCalls).toBe(1);

      // Open 94-piece Document B while A's Save As close() is still pending
      await act(async () => {
        useStudioStore.getState().openModelDocument(DOC_B_94, 'restart-original.mpd');
      });
      expect(useStudioStore.getState().documentEpoch).toBe(epochA + 1);
      expect(useStudioStore.getState().documentFilename).toBe('restart-original.mpd');
      expect(isDocumentDirty(useStudioStore.getState())).toBe(false);

      // Even while A's save is still pending, Document B's Save button is NOT blocked by A's savingEpoch
      expect((host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).disabled).toBe(false);

      // Release A's Save As stream
      await act(async () => {
        resolveCloseA();
        await new Promise((r) => setTimeout(r, 15));
      });

      expect(sha256HexSync(diskACopy.trim())).toBe(computeStampedMpdSha256(DOC_A_87));
      expect(useStudioStore.getState().documentFilename).toBe('restart-original.mpd');
      expect(useStudioStore.getState().hasWritableFileHandle).toBe(false);
      expect(isDocumentDirty(useStudioStore.getState())).toBe(false);

      // Ordinary Save on B opens picker for B (`doc-b-saved.mpd`) and preserves A's 87-pc file intact
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(savePickerCalls).toBe(2);
      expect(sha256HexSync(diskACopy.trim())).toBe(computeStampedMpdSha256(DOC_A_87));
      expect(sha256HexSync(diskBSaved.trim())).toBe(computeStampedMpdSha256(DOC_B_94));
      expect(useStudioStore.getState().documentFilename).toBe('doc-b-saved.mpd');
      expect(useStudioStore.getState().hasWritableFileHandle).toBe(true);
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });

  it('Subcase B (Fresh generative Build replacement vs Imported Edit continuity): fresh Build increments documentEpoch while CERT_IMPORTED_EDIT_STATIC preserves handle ownership', async () => {
    let diskACopy = '';
    let diskGenerated = '';
    let resolveCloseA!: () => void;

    const handleACopy: WritableFileHandleLike = {
      name: 'airplane-copy.mpd',
      createWritable: async () => {
        let buf = '';
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            await new Promise<void>((r) => {
              resolveCloseA = r;
            });
            diskACopy = buf;
          },
        };
      },
    };
    const handleGen: WritableFileHandleLike = {
      name: 'gable_cottage.mpd',
      createWritable: async () => {
        let buf = '';
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            diskGenerated = buf;
          },
        };
      },
    };

    let pickerCall = 0;
    (window as unknown as Record<string, unknown>).showSaveFilePicker = vi.fn(async () => {
      pickerCall += 1;
      return pickerCall === 1 ? handleACopy : handleGen;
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

      await act(async () => {
        useStudioStore.getState().openModelDocument(DOC_A_87, 'airplane_87.mpd');
      });
      const epochA = useStudioStore.getState().documentEpoch;

      // Start Save MPD As on A
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-as-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });

      // Fresh generative build finishes while A's Save As is still closing
      await act(async () => {
        useStudioStore.getState().setPromptText('gable cottage');
        const subCtx = captureJobSubmissionContext(useStudioStore.getState());
        useStudioStore.getState().applyCertifiedJobResult(
          {
            terminal_status: 'SUCCEEDED',
            mpd_text: FRESH_BUILD_24,
            new_scene_revision: 'rev-gen-cottage',
            constraint_context_sha256: 'c'.repeat(64),
            intent_interpretation: {
              raw_prompt: 'gable cottage',
              canonical_prompt_sha256: 'd'.repeat(64),
              match_status: 'SUPPORTED_PROCEDURAL',
              evidence_source: 'DETERMINISTIC_PARSER',
              recognized_subject_span: 'gable cottage',
            },
          },
          subCtx
        );
      });
      expect(useStudioStore.getState().documentEpoch).toBe(epochA + 1);
      expect(useStudioStore.getState().documentFilename).toBe('gable_cottage.mpd');

      // Release A's Save As -> must NOT hijack gable_cottage.mpd!
      await act(async () => {
        resolveCloseA();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(useStudioStore.getState().documentFilename).toBe('gable_cottage.mpd');
      expect(useStudioStore.getState().hasWritableFileHandle).toBe(false);

      // Save gable_cottage.mpd -> writes to handleGen, leaving diskACopy at 87 pcs
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(pickerCall).toBe(2);
      expect(sha256HexSync(diskACopy.trim())).toBe(computeStampedMpdSha256(DOC_A_87));
      expect(sha256HexSync(diskGenerated.trim())).toBe(computeStampedMpdSha256(FRESH_BUILD_24));

      // Verify CERT_IMPORTED_EDIT_STATIC keeps the SAME documentEpoch and writable handle!
      const epochGen = useStudioStore.getState().documentEpoch;
      await act(async () => {
        const subCtx2 = captureJobSubmissionContext(useStudioStore.getState());
        useStudioStore.getState().applyCertifiedJobResult(
          {
            terminal_status: 'SUCCEEDED',
            cert_profile: 'CERT_IMPORTED_EDIT_STATIC',
            imported_edit_evidence: { edit_kind: 'FRONTIER_ADDITION' },
            mpd_text: IMPORTED_EDIT_88,
            new_scene_revision: 'rev-edit-88',
            constraint_context_sha256: 'e'.repeat(64),
          },
          subCtx2
        );
      });
      expect(useStudioStore.getState().documentEpoch).toBe(epochGen);
      expect(useStudioStore.getState().hasWritableFileHandle).toBe(true);
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });

  it('Subcase C (Same-document edit-during-save): concurrent edit while Save is flushing keeps * dirty indicator until second Save', async () => {
    let diskSaved = '';
    let resolveFirstClose: (() => void) | null = null;
    let writeCount = 0;

    const handleA: WritableFileHandleLike = {
      name: 'airplane_87.mpd',
      createWritable: async () => {
        let buf = '';
        writeCount += 1;
        const myWrite = writeCount;
        return {
          write: async (d) => {
            buf = typeof d === 'string' ? d : await (d as Blob).text();
          },
          close: async () => {
            if (myWrite === 1) {
              await new Promise<void>((r) => {
                resolveFirstClose = r;
              });
            }
            diskSaved = buf;
          },
        };
      },
    };

    const pickerSpy = vi.fn(async () => handleA);
    (window as unknown as Record<string, unknown>).showSaveFilePicker = pickerSpy;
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

      await act(async () => {
        useStudioStore.getState().openModelDocument(DOC_A_87, 'airplane_87.mpd');
      });

      // Start first Save MPD (holds close() pending)
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(pickerSpy).toHaveBeenCalledTimes(1);

      // Edit 1 brick on the SAME document while first Save is still flushing!
      const editedText = useStudioStore.getState().mpdText.replace('1 4 0 -24 0', '1 14 0 -24 0');
      await act(async () => {
        useStudioStore.getState().loadMPDScene(editedText, { label: 'Recolor brick during save' });
      });
      expect(isDocumentDirty(useStudioStore.getState())).toBe(true);

      // Finish first Save -> disk has pre-edit 87-pc bytes, handle IS attached, AND * dirty indicator remains true!
      await act(async () => {
        resolveFirstClose?.();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(sha256HexSync(diskSaved.trim())).toBe(computeStampedMpdSha256(DOC_A_87));
      expect(useStudioStore.getState().hasWritableFileHandle).toBe(true);
      expect(isDocumentDirty(useStudioStore.getState())).toBe(true);
      expect(host.querySelector('[data-testid="doc-dirty-indicator"]')).not.toBeNull();

      // Second Save MPD writes directly to handleA (no second picker!) and clears * dirty indicator
      await act(async () => {
        (host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 15));
      });
      expect(pickerSpy).toHaveBeenCalledTimes(1);
      expect(sha256HexSync(diskSaved.trim())).toBe(sha256HexSync(editedText.trim()));
      expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
      expect(host.querySelector('[data-testid="doc-dirty-indicator"]')).toBeNull();
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });
});
