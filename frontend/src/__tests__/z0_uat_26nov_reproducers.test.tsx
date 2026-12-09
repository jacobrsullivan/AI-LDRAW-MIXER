import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StudioApp } from '../StudioApp';
import { DocumentBar } from '../components/DocumentBar';
import { StudioStatusBanner } from '../components/StudioStatusBanner';
import { LDrawLoaderFactory } from '../core-viewer/three/LDrawLoaderModule';
import { PartGeometryLoader } from '../core-viewer/three/PartGeometryLoader';
import { GenerativeArchitectPanel } from '../panels/GenerativeArchitectPanel';
import { isDocumentDirty, useStudioStore } from '../state/useStudioStore';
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

const AIRPLANE_87_MPD = buildMultiBrickMpd('airplane_tabletop_87.ldr', 87, 4);
const AIRPLANE_94_MPD = buildMultiBrickMpd('after_restart_94.ldr', 94, 4);
const STARTER_5_MPD = buildMultiBrickMpd('courtyard_keep.ldr', 5, 71);

const MINIMAL_LDCONFIG = `0 LDraw.org Configuration File
0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333
0 !COLOUR White CODE 15 VALUE #F2F3F2 EDGE #333333
0 !COLOUR Light_Bluish_Grey CODE 71 VALUE #A0A5A9 EDGE #333333
`;

const MINIMAL_3001_DAT = `0 Brick 2 x 4
0 Name: 3001.dat
4 16 -40 0 -20 40 0 -20 40 0 20 -40 0 20
4 16 -40 24 -20 -40 24 20 40 24 20 40 24 -20
2 24 -40 0 -20 40 0 -20
`;

describe('Phase Z0 -> Z5 Behavioral UAT Reproducers (UAT-001 through UAT-012)', () => {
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
      mutationSeq: 0,
      lastSavedMutationSeq: 0,
      hasWritableFileHandle: false,
      userHasEditedOrOpenedScene: false,
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      activeWorkspaceTab: 'build',
      scalePreset: 'CALIBRATED',
      foundationPolicy: 'TABLE_FRICTION_ONLY',
      uploadedPhotoDataUrl: null,
      activeJobId: null,
      statusDisconnectedJobId: null,
      sessionSyncErrorMsg: null,
      fileErrorMsg: null,
      lastTerminalJob: null,
      staleResultNotice: null,
      authRequired: false,
      authenticated: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-010: rejected Open leaves active saved MPD bytes, dirty flag, and locks completely untouched', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify({ examples: [] }), { status: 200 });
    });

    const savedBlobs: Blob[] = [];
    vi.spyOn(URL, 'createObjectURL').mockImplementation((obj: Blob | MediaSource) => {
      if (obj instanceof Blob) savedBlobs.push(obj);
      return 'blob:uat010-save';
    });
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />);
    });

    let okOpen = false;
    await act(async () => {
      okOpen = useStudioStore.getState().openModelDocument(AIRPLANE_87_MPD, 'airplane_tabletop_87.mpd', {
        lockedInstanceIds: ['inst_1'],
      });
    });
    expect(okOpen).toBe(true);
    const preOpenMpdText = useStudioStore.getState().mpdText;
    expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(87);
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);

    // Attempt to open malformed `.ldr` text via the real file input handler
    const inputEl = host.querySelector('[data-testid="input-open-model-files"]') as HTMLInputElement;
    const malformedLdr = new File(['1 15 0 0 0 1 0\nmalformed_line\n'], 'broken.ldr', {
      type: 'text/plain',
    });
    await act(async () => {
      Object.defineProperty(inputEl, 'files', { value: [malformedLdr], configurable: true });
      inputEl.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 20));
    });

    expect(useStudioStore.getState().fileErrorMsg).toBeTruthy();
    expect(useStudioStore.getState().documentFilename).toBe('airplane_tabletop_87.mpd');
    expect(isDocumentDirty(useStudioStore.getState())).toBe(false);
    expect(useStudioStore.getState().lockedInstanceIds).toEqual(['inst_1']);

    // Click Save / Download MPD and verify exact saved bytes match pre-Open 87-piece airplane!
    const saveBtn = host.querySelector('[data-testid="btn-save-model"]') as HTMLButtonElement;
    await act(async () => {
      saveBtn.click();
    });
    expect(savedBlobs.length).toBe(1);
    const savedText = await savedBlobs[0].text();
    expect(savedText).toBe(preOpenMpdText);

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-003: opening 94-piece airplane while initial starter sync is in flight is NOT overwritten by 5-piece starter on 409', async () => {
    let resolveStarterSync!: (resp: Response) => void;
    let syncCallCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/auth/status')) {
        return new Response(JSON.stringify({ auth_required: false, authenticated: true }), { status: 200 });
      }
      if (url.includes('/api/architect/examples')) {
        return new Response(JSON.stringify({ examples: [] }), { status: 200 });
      }
      if (url.includes('/api/architect/preflight')) {
        return new Response(
          JSON.stringify({
            compatible: true,
            human_summary: 'Ready',
            elapsed_ms: 5,
            scale_presets: [],
            warnings: [],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith('/sync')) {
        syncCallCount += 1;
        if (syncCallCount === 1) {
          return new Promise<Response>((res) => {
            resolveStarterSync = res;
          });
        }
        if (syncCallCount === 2) {
          return new Response(
            JSON.stringify({ detail: { current_scene_revision: 'rev-starter-1' } }),
            { status: 409 }
          );
        }
        return new Response(
          JSON.stringify({ scene_revision: 'rev-airplane-2', authoritative_scene_revision: 'rev-airplane-2' }),
          { status: 200 }
        );
      }
      if (url.endsWith('/state')) {
        return new Response(
          JSON.stringify({
            exists: true,
            scene_revision: 'rev-starter-1',
            stamped_mpd_text: STARTER_5_MPD,
          }),
          { status: 200 }
        );
      }
      return new Response(MINIMAL_LDCONFIG, { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<StudioApp />);
      await new Promise((r) => setTimeout(r, 15));
    });

    // User opens 94-piece `after-restart.mpd` before initial starter sync settles
    await act(async () => {
      useStudioStore.getState().openModelDocument(AIRPLANE_94_MPD, 'after-restart.mpd');
      if (resolveStarterSync) {
        resolveStarterSync(
          new Response(JSON.stringify({ scene_revision: 'rev-starter-1' }), { status: 200 })
        );
      }
      await new Promise((r) => setTimeout(r, 40));
    });

    expect(useStudioStore.getState().documentFilename).toBe('after-restart.mpd');
    expect(useStudioStore.getState().parsedDoc.leaves.length).toBe(94);

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-011: browser F5 refresh (re-created store in same sessionStorage tab) preserves filename and dirty flag', async () => {
    window.sessionStorage.setItem('mixer_studio_scene_id', 'studio-tab-refresh11');
    useStudioStore.setState({ sceneId: 'studio-tab-refresh11' });

    useStudioStore.getState().openModelDocument(AIRPLANE_87_MPD, 'airplane_tabletop_87.mpd');
    const edited87 = AIRPLANE_87_MPD.replace('1 4 0 -24 0', '1 14 0 -24 0');
    useStudioStore.getState().loadMPDScene(edited87, { label: 'Move/recolor brick' });
    expect(useStudioStore.getState().documentFilename).toBe('airplane_tabletop_87.mpd');
    expect(isDocumentDirty(useStudioStore.getState())).toBe(true);

    // Simulate F5 refresh by resetting modules and re-importing a brand-new Zustand store instance
    vi.resetModules();
    const freshMod = await import('../state/useStudioStore');
    const freshState = freshMod.useStudioStore.getState();

    expect(freshState.documentFilename).toBe('airplane_tabletop_87.mpd');
    expect(freshMod.isDocumentDirty(freshState)).toBe(true);
  });

  it('UAT-001: fresh generative build updates documentFilename from courtyard_keep.ldr to subject slug', () => {
    const ok = useStudioStore.getState().applyCertifiedJobResult(
      {
        terminal_status: 'SUCCEEDED',
        mpd_text: AIRPLANE_87_MPD,
        new_scene_revision: 'rev-gen-plane',
        constraint_context_sha256: 'b'.repeat(64),
        intent_interpretation: {
          raw_prompt: 'airplane',
          canonical_prompt_sha256: 'c'.repeat(64),
          match_status: 'SYNONYM_ARCHETYPE_MATCH',
          evidence_source: 'LEXICAL_ARCHETYPE_TABLE',
          recognized_subject_span: 'airplane',
          accepted_archetype_id: 'biplane_aircraft',
          executed_target_id: 'biplane_aircraft',
          assumed_interpretation_summary: 'Matched airplane to biplane_aircraft',
          requested_motion: 'NONE',
          accepted_static_interpretation: false,
          checked_requirements: ['wings'],
          unchecked_modifiers: [],
          proposed_alternatives: [],
        },
        inventory_ledger: {
          mode: 'OPEN_CATALOG',
          is_total_stock: true,
          supplied: {},
          usable_under_policy: {},
          reserved: {},
          used: { '3001:4': 87 },
          remaining: {},
        },
      },
      {
        submittedRevision: useStudioStore.getState().sceneRevision,
        submittedUiSettingsFingerprint: 'fp1',
      },
      { label: 'Generated airplane' }
    );

    expect(ok).toBe(true);
    expect(useStudioStore.getState().documentFilename).toBe('airplane.mpd');
  });

  it('UAT-004: preserves EXTENDED_1 default and keeps OPEN_CATALOG when uploading a reference photo', async () => {
    expect(useStudioStore.getState().workflowMode).toBe('EXTENDED_1');
    expect(useStudioStore.getState().buildActiveInventorySnapshot().mode).toBe('FINITE_COLORED');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(
        JSON.stringify({ compatible: true, human_summary: 'OK', elapsed_ms: 4, scale_presets: [], warnings: [] }),
        { status: 200 }
      );
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<GenerativeArchitectPanel onSuggestedAdditionsChange={() => {}} />);
    });

    // User explicitly selects "All parts"
    await act(async () => {
      (host.querySelector('[data-testid="mode-tab-EXTENDED_2"]') as HTMLButtonElement).click();
    });
    expect(useStudioStore.getState().buildActiveInventorySnapshot().mode).toBe('OPEN_CATALOG');

    // Open reference drawer and upload a photo
    await act(async () => {
      (host.querySelector('[data-testid="btn-toggle-reference"]') as HTMLButtonElement).click();
    });
    const photoInput = host.querySelector('[data-testid="input-upload-photo"]') as HTMLInputElement;
    const photoFile = new File(['fake-jpeg-bytes'], 'marc4c_01_teapot.jpg', { type: 'image/jpeg' });
    await act(async () => {
      Object.defineProperty(photoInput, 'files', { value: [photoFile], configurable: true });
      photoInput.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 30));
    });

    // UAT-004: Explicit "All parts" selection MUST remain OPEN_CATALOG after photo upload!
    expect(useStudioStore.getState().buildActiveInventorySnapshot().mode).toBe('OPEN_CATALOG');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-008: uploaded 3D mesh filename remains visible after Build -> Settings -> Build tab switch', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/architect/upload-mesh')) {
        return new Response(JSON.stringify({ upload_id: 'mesh-up-123', filename: 'sloped_cabin.glb' }), {
          status: 200,
        });
      }
      return new Response(
        JSON.stringify({ compatible: true, human_summary: 'OK', elapsed_ms: 4, scale_presets: [], warnings: [] }),
        { status: 200 }
      );
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<GenerativeArchitectPanel onSuggestedAdditionsChange={() => {}} />);
    });

    await act(async () => {
      (host.querySelector('[data-testid="btn-toggle-reference"]') as HTMLButtonElement).click();
    });
    await act(async () => {
      (host.querySelector('[data-testid="mode-tab-UPLOADED_MESH"]') as HTMLButtonElement).click();
    });
    const meshInput = host.querySelector('[data-testid="input-upload-mesh"]') as HTMLInputElement;
    const meshFile = new File(['glb-bytes'], 'sloped_cabin.glb', { type: 'model/gltf-binary' });
    await act(async () => {
      Object.defineProperty(meshInput, 'files', { value: [meshFile], configurable: true });
      meshInput.dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => setTimeout(r, 30));
    });

    await act(async () => {
      useStudioStore.getState().setActiveWorkspaceTab('settings');
    });
    await act(async () => {
      useStudioStore.getState().setActiveWorkspaceTab('build');
    });

    expect(host.textContent).toContain('sloped_cabin.glb');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-012 & UAT-006: PartGeometryLoader self-heals after initial 401/offline ldconfig failure once clearCache() runs', async () => {
    let allowAuthorizedResponses = false;
    const origCreate = LDrawLoaderFactory.createLoader.bind(LDrawLoaderFactory);
    vi.spyOn(LDrawLoaderFactory, 'createLoader').mockImplementation(async (opts) => {
      if (!allowAuthorizedResponses) {
        throw new Error('HTTP 401 Unauthorized on /api/parts/ldconfig');
      }
      return origCreate(opts);
    });
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (!allowAuthorizedResponses) {
        return new Response(JSON.stringify({ detail: 'Unauthorized' }), { status: 401 });
      }
      if (url.includes('ldconfig')) {
        return new Response(MINIMAL_LDCONFIG, { status: 200, headers: { 'Content-Type': 'text/plain' } });
      }
      return new Response(MINIMAL_3001_DAT, { status: 200, headers: { 'Content-Type': 'text/plain' } });
    });

    const loader = new PartGeometryLoader({ partsLibraryPath: '/api/parts/' });
    await expect(loader.loadPartGeometry('3001.dat')).rejects.toThrow();

    // User logs in (or network recovers) and triggers cache clear / retry display
    allowAuthorizedResponses = true;
    loader.clearCache();

    const geom = await loader.loadPartGeometry('3001.dat');
    expect(geom.group).toBeDefined();
  });

  it('UAT-002 (UI): budget exhaustion at Standard (CALIBRATED) never retries the identical CALIBRATED setting', async () => {
    useStudioStore.setState({
      scalePreset: 'CALIBRATED',
      foundationPolicy: 'TABLE_FRICTION_ONLY',
      promptText: 'castle',
      lastTerminalJob: {
        jobId: 'job-castle-1',
        terminalStatus: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
        stoppingReason: 'Exhausted realizations',
        budgetExhaustionKind: 'CANDIDATE_BUDGET_EXHAUSTED',
        requestedDims: [16, 16, 51],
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

    let retriedPreset: string | undefined;
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(
        <StudioStatusBanner
          onCancelJob={() => {}}
          onRetryStatusCheck={() => {}}
          onRetryBuildWithPreset={(preset) => {
            retriedPreset = preset ?? useStudioStore.getState().scalePreset;
          }}
        />
      );
    });

    const banner = host.querySelector('[data-testid="banner-budget-exhausted"]') as HTMLElement;
    expect(banner).not.toBeNull();
    const primaryRetryBtn = banner.querySelector('button.hud-btn.active') as HTMLButtonElement;
    await act(async () => {
      primaryRetryBtn.click();
    });

    expect(retriedPreset).toBeDefined();
    expect(retriedPreset).not.toBe('CALIBRATED');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });
});
