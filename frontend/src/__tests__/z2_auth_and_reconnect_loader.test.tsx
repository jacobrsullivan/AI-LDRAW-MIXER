import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import * as THREE from 'three';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StudioApp } from '../StudioApp';
import { LDrawLoaderFactory, ThreeLDrawLoader } from '../core-viewer/three/LDrawLoaderModule';
import { PartGeometryLoader } from '../core-viewer/three/PartGeometryLoader';
import { monitorArchitectJobUntilTerminal } from '../panels/JobMonitorController';
import { useStudioStore } from '../state/useStudioStore';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

describe('Gate Z2 — Pre-Auth Protected Request Gate, Epoch-Isolated Loader & Reconnect Recovery', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      authBootChecked: false,
      authRequired: true,
      authenticated: false,
      statusDisconnectedJobId: null,
      activeJobId: null,
      retryDisplayNonce: 0,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-012 (App. A Z2): fires ZERO protected /api/parts, /api/session, or /api/architect requests while auth is unresolved or locked', async () => {
    const requestedUrls: string[] = [];
    let resolveAuthStatus!: (resp: Response) => void;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      requestedUrls.push(url);
      if (url.includes('/api/auth/status')) {
        return new Promise<Response>((res) => {
          resolveAuthStatus = res;
        });
      }
      if (url.includes('/api/auth/session')) {
        return new Response(JSON.stringify({ authenticated: true }), { status: 200 });
      }
      return new Response(JSON.stringify({ examples: [], exists: false }), { status: 200 });
    });

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(<StudioApp />);
      await new Promise((r) => setTimeout(r, 25));
    });

    // 1. While `/api/auth/status` is unresolved (`authBootChecked === false`), ONLY `/api/auth/status` may fire!
    expect(requestedUrls.filter((u) => !u.includes('/api/auth/status'))).toEqual([]);

    // 2. `/api/auth/status` resolves with `{ auth_required: true, authenticated: false }` -> unlock modal visible, STILL 0 protected requests!
    await act(async () => {
      resolveAuthStatus(
        new Response(JSON.stringify({ auth_required: true, authenticated: false }), { status: 200 })
      );
      await new Promise((r) => setTimeout(r, 40));
    });
    expect(host.querySelector('[data-testid="studio-auth-modal"]')).not.toBeNull();
    expect(requestedUrls.filter((u) => !u.includes('/api/auth/status'))).toEqual([]);

    // 3. Submit token -> unlocks Studio and ONLY NOW starts session/preflight/part requests!
    const tokInput = host.querySelector('[data-testid="input-studio-auth-token"]') as HTMLInputElement;
    const formEl = host.querySelector('[data-testid="studio-auth-modal"] form') as HTMLFormElement;
    await act(async () => {
      const nativeValueSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
      nativeValueSetter?.call(tokInput, 'secret-token');
      tokInput.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => {
      formEl.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      await new Promise((r) => setTimeout(r, 40));
    });

    expect(useStudioStore.getState().authenticated).toBe(true);
    expect(host.querySelector('[data-testid="studio-auth-modal"]')).toBeNull();
    expect(requestedUrls.some((u) => u.includes('/api/session/'))).toBe(true);

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-006 & UAT-012 (App. A Z2): a late failure from a superseded old loader epoch leaves the replacement loader usable', async () => {
    let rejectStaleEpoch!: (err: Error) => void;
    let createCall = 0;

    const mockHealthyLoader: ThreeLDrawLoader = {
      smoothNormals: false,
      loadAsync: async () => new THREE.Group(),
      load: (_url, onLoad) => onLoad(new THREE.Group()),
      setConditionalLineMaterial: () => {},
    };

    vi.spyOn(LDrawLoaderFactory, 'createLoader').mockImplementation(async () => {
      createCall += 1;
      if (createCall === 1) {
        return new Promise<ThreeLDrawLoader>((_res, rej) => {
          rejectStaleEpoch = rej;
        });
      }
      return mockHealthyLoader;
    });

    const loader = new PartGeometryLoader({ partsLibraryPath: '/ldraw/' });

    // Start load in epoch 0 (hangs during offline drop)
    const stalePromise = loader.loadPartGeometry('3001.dat');

    // Reconnect / Retry display clears cache -> advances to epoch 1!
    loader.clearCache();

    // Replacement epoch 1 initializes and loads 3001.dat cleanly
    const replacementGeom = await loader.loadPartGeometry('3001.dat');
    expect(replacementGeom.group).toBeInstanceOf(THREE.Group);

    // NOW the old epoch 0 request finally rejects late!
    rejectStaleEpoch(new Error('Late network timeout from offline window'));
    await expect(stalePromise).rejects.toThrow();

    // Replacement loader in epoch 1 MUST remain 100% usable (warm + cold parts)!
    const cachedAgain = await loader.loadPartGeometry('3001.dat');
    const coldSecondPart = await loader.loadPartGeometry('3003.dat');
    expect(cachedAgain.group).toBeInstanceOf(THREE.Group);
    expect(coldSecondPart.group).toBeInstanceOf(THREE.Group);
  });

  it('UAT-006 (App. A Z2): reconnect polling retains exact original job_id, bumps retryDisplayNonce, and loads job MPD', async () => {
    useStudioStore.setState({
      authBootChecked: true,
      authRequired: false,
      authenticated: true,
      statusDisconnectedJobId: 'job-airplane-orig-94',
      retryDisplayNonce: 0,
    });

    const deliveredMpd = `0 FILE airplane.ldr\n0 !MIXER_INST a1\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      expect(url).toContain('/api/architect/jobs/job-airplane-orig-94');
      return new Response(
        JSON.stringify({
          job_id: 'job-airplane-orig-94',
          state: 'TERMINAL',
          result: {
            job_id: 'job-airplane-orig-94',
            terminal_status: 'SUCCEEDED',
            stopping_reason: 'Certified build verified.',
            mpd_text: deliveredMpd,
            new_scene_revision: 'rev-air-94',
            constraint_context_sha256: 'a'.repeat(64),
            intent_interpretation: {
              raw_prompt: 'airplane',
              canonical_prompt_sha256: 'b'.repeat(64),
              match_status: 'SYNONYM_ARCHETYPE_MATCH',
              evidence_source: 'LEXICAL_ARCHETYPE_TABLE',
              recognized_subject_span: 'airplane',
            },
            inventory_ledger: {
              mode: 'OPEN_CATALOG',
              supplied: {},
              usable_under_policy: {},
              reserved: {},
              used: { '3001:4': 1 },
              remaining: {},
            },
          },
        }),
        { status: 200 }
      );
    });

    await monitorArchitectJobUntilTerminal(
      'job-airplane-orig-94',
      {
        submittedRevision: useStudioStore.getState().sceneRevision,
        submittedUiSettingsFingerprint: 'uifp-1',
      },
      {
        setJobStageMsg: () => {},
        setJobStatusBadge: () => {},
        onSuggestedAdditionsChange: () => {},
      },
      { isReconnectRetry: true }
    );

    expect(useStudioStore.getState().lastTerminalJob?.jobId).toBe('job-airplane-orig-94');
    expect(useStudioStore.getState().certifiedBundleJobId).toBe('job-airplane-orig-94');
    expect(useStudioStore.getState().retryDisplayNonce).toBe(1);
    expect(useStudioStore.getState().mpdText).toContain('airplane.ldr');
  });
});
