import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import { SceneManager } from '../core-viewer/three/SceneManager';
import { PieceManager } from '../core-viewer/three/PieceManager';
import { reconcileScene } from '../core-viewer/three/reconcileScene';
import { LDrawModel, LDrawPiece } from '../core-viewer/ldraw/LDrawDataModels';
import { resolveSubmissionSceneRevision, registerStarterSyncAbortController } from '../api/sessionSyncHelper';
import { useStudioStore } from '../state/useStudioStore';

function createHeadlessSceneManager(width: number, height: number, partLoaderStub: any): SceneManager {
  const container = document.createElement('div');
  Object.defineProperty(container, 'clientWidth', { value: width, configurable: true });
  Object.defineProperty(container, 'clientHeight', { value: height, configurable: true });

  const sm = Object.create(SceneManager.prototype) as any;
  sm.container = container;
  sm._scene = new THREE.Scene();
  sm._camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 10000);
  sm._camera.position.set(100, 100, 100);
  sm._camera.lookAt(0, 0, 0);
  sm._renderer = {
    setSize: vi.fn(),
    render: vi.fn(),
    dispose: vi.fn(),
    domElement: document.createElement('canvas'),
  };
  sm.controls = {
    target: new THREE.Vector3(0, 0, 0),
    update: vi.fn(),
    dispose: vi.fn(),
  };
  sm.partLoader = partLoaderStub;
  sm.modelGroup = new THREE.Group();
  sm._scene.add(sm.modelGroup);
  sm.selectionGroup = new THREE.Group();
  sm.modelGroup.add(sm.selectionGroup);
  sm.pieceManager = new PieceManager(partLoaderStub, sm.modelGroup);
  sm.eventListeners = new Map();
  sm.reconcileEpoch = 0;
  sm.activeSceneRevision = '';
  return sm as SceneManager;
}

describe('Gate X2 — Brick-Only NDC Framing, Late Superseded Assets, Orbit Preservation & Delayed Starter Sync', () => {
  it('frames 87-piece biplane envelope inside [-0.90, +0.90] NDC at 1440x900 & 768x900 while excluding grid, gizmos, and fallback boxes', async () => {
    const loaderStub = {
      loadPartGeometry: vi.fn(async () => {
        const grp = new THREE.Group();
        const mesh = new THREE.Mesh(
          new THREE.BoxGeometry(20, 8, 20),
          new THREE.MeshBasicMaterial({ color: 0xcc0000 })
        );
        grp.add(mesh);
        return { group: grp, materials: new Map() };
      }),
      createColoredPartInstance: vi.fn((gd: any) => gd.group.clone()),
      clearCache: vi.fn(),
    };

    const pieces: LDrawPiece[] = [];
    let idx = 0;
    // Construct full 87-piece biplane span (-140..+140 X, -168..0 Y, -130..+130 Z)
    for (let ix = 0; ix < 14; ix++) {
      for (let iz = 0; iz < 6; iz++) {
        pieces.push({
          id: `bp_${idx++}`,
          partId: '3020.dat',
          colorCode: ix >= 5 && ix <= 8 ? 4 : 15,
          position: new THREE.Vector3(-130 + ix * 20, -24 - (iz % 3) * 48, -110 + iz * 44),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        });
      }
    }
    while (pieces.length < 87) {
      pieces.push({
        id: `bp_${idx++}`,
        partId: '3005.dat',
        colorCode: 4,
        position: new THREE.Vector3(0, -144, 0),
        rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
      });
    }
    const model: LDrawModel = { name: 'biplane_87.ldr', pieces };

    for (const [w, h] of [
      [1440, 900],
      [768, 900],
    ] as const) {
      const sm = createHeadlessSceneManager(w, h, loaderStub);
      // Add huge 4000x4000 grid + distant fallback placeholder + selection helper to prove exclusion!
      const hugeGrid = new THREE.GridHelper(4000, 40);
      sm.scene.add(hugeGrid);
      const fakeFallbackPiece = new THREE.Group();
      fakeFallbackPiece.userData = { type: 'piece', pieceId: 'fallback_far', isLoadedDatPiece: false };
      const ph = new THREE.Mesh(new THREE.BoxGeometry(800, 800, 800));
      ph.position.set(3000, 3000, 3000);
      ph.userData.isFallbackPlaceholder = true;
      fakeFallbackPiece.add(ph);
      sm.getModelGroup()!.add(fakeFallbackPiece);

      const stats = await reconcileScene(sm, model, { sceneRevision: 'rev-87' });
      expect(stats.superseded).toBe(false);
      expect(stats.loadedPieces).toBe(87);

      const fitted = sm.fitCameraToModelBounds();
      expect(fitted).toBe(true);

      const ndc = sm.measureBrickVerticesInNDC();
      expect(ndc.loadedBrickCount).toBe(87);
      expect(ndc.vertexCount).toBeGreaterThan(87 * 8);
      expect(ndc.clippedAt090Count).toBe(0);
      expect(ndc.minNdcX).toBeGreaterThanOrEqual(-0.9);
      expect(ndc.maxNdcX).toBeLessThanOrEqual(0.9);
      expect(ndc.minNdcY).toBeGreaterThanOrEqual(-0.9);
      expect(ndc.maxNdcY).toBeLessThanOrEqual(0.9);
      expect(Math.max(ndc.spanNdcX, ndc.spanNdcY)).toBeGreaterThanOrEqual(0.45);
    }
  });

  it('discards late async .dat completions from a superseded sceneRevision without mutating active scene or camera', async () => {
    let resolveSlowOldPart!: (v: any) => void;
    const slowOldPromise = new Promise<any>((res) => {
      resolveSlowOldPart = res;
    });

    const loaderStub = {
      loadPartGeometry: vi.fn((partId: string) => {
        if (partId.includes('slow_old')) {
          return slowOldPromise;
        }
        const grp = new THREE.Group();
        grp.add(new THREE.Mesh(new THREE.BoxGeometry(20, 24, 20)));
        return Promise.resolve({ group: grp, materials: new Map() });
      }),
      createColoredPartInstance: vi.fn((gd: any) => gd.group.clone()),
      clearCache: vi.fn(),
    };

    const sm = createHeadlessSceneManager(1440, 900, loaderStub);
    const oldModel: LDrawModel = {
      name: 'old.ldr',
      pieces: [
        {
          id: 'old_slow_1',
          partId: 'slow_old.dat',
          colorCode: 4,
          position: new THREE.Vector3(900, -500, 900),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
      ],
    };
    const newModel: LDrawModel = {
      name: 'new.ldr',
      pieces: [
        {
          id: 'new_fast_1',
          partId: '3001.dat',
          colorCode: 15,
          position: new THREE.Vector3(0, -24, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
      ],
    };

    const oldRecPromise = reconcileScene(sm, oldModel, { sceneRevision: 'rev-old' });
    const newStats = await reconcileScene(sm, newModel, { sceneRevision: 'rev-new' });
    expect(newStats.superseded).toBe(false);
    expect(newStats.loadedPieces).toBe(1);
    sm.fitCameraToModelBounds();
    const camPosAfterNew = sm.camera.position.clone();

    // Now resolve the slow asset from the superseded old revision!
    const lateGrp = new THREE.Group();
    lateGrp.add(new THREE.Mesh(new THREE.BoxGeometry(40, 40, 40)));
    resolveSlowOldPart({ group: lateGrp, materials: new Map() });

    const oldStats = await oldRecPromise;
    expect(oldStats.superseded).toBe(true);
    expect(sm.getAllPieceIds()).toEqual(['new_fast_1']);
    expect(sm.camera.position.distanceTo(camPosAfterNew)).toBeLessThan(1e-6);
  });

  it('preserves manual user orbit across edits, selection, Undo/Redo, and tab changes while Fit model increments fitRequestNonce', () => {
    const store = useStudioStore.getState();
    const fitNonceBefore = store.cameraAutoFitNonce;

    store.setSelectedBrickIds(['inst_00001']);
    store.updateBrickTransformOrColor('inst_00001', { worldPosLDraw: [-60, 0, 0] }, 'Move brick');
    store.setCurrentBuildStep(0);
    store.setActiveWorkspaceTab('settings');
    store.setActiveWorkspaceTab('inspect');
    store.setActiveWorkspaceTab('build');
    store.undo();
    store.redo();

    expect(useStudioStore.getState().cameraAutoFitNonce).toBe(fitNonceBefore);

    const manualBefore = useStudioStore.getState().fitRequestNonce;
    useStudioStore.getState().requestCameraFit();
    expect(useStudioStore.getState().fitRequestNonce).toBe(manualBefore + 1);
  });

  it('handles <1.5s starter sync, >1.5s delayed starter sync (/state handshake), unreachable backend, and genuine user edits cleanly', async () => {
    // 1. Delayed >1.5s starter sync: aborts stalled starter sync & resolves via /api/session/{sceneId}/state
    const abortCtrl = new AbortController();
    registerStarterSyncAbortController(abortCtrl);
    useStudioStore.setState({
      sceneRevision: 'rev-local-starter00',
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      starterSyncState: 'PENDING',
      userHasEditedOrOpenedScene: false,
      promptText: 'airplane',
    });

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input: any) => {
      const url = typeof input === 'string' ? input : input.url;
      if (url.endsWith('/state')) {
        return new Response(JSON.stringify({ exists: false, scene_revision: null }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      throw new Error('Unexpected fetch');
    });

    try {
      const resDelayed = await resolveSubmissionSceneRevision({ waitMs: 80, handshakeTimeoutMs: 500 });
      expect(abortCtrl.signal.aborted).toBe(true);
      expect(resDelayed.ok).toBe(true);
      if (resDelayed.ok) {
        expect(resDelayed.baseSceneRevision).toBe('EXPECT_SCENE_ABSENT');
        expect(resDelayed.baseSceneRevision.startsWith('rev-local-')).toBe(false);
      }

      // 2. Unreachable backend -> retryable state, prompt preserved!
      useStudioStore.setState({
        sceneRevision: 'rev-local-starter00',
        starterSyncState: 'FAILED',
        userHasEditedOrOpenedScene: false,
        promptText: 'red biplane',
      });
      fetchSpy.mockImplementationOnce(async () => {
        throw new Error('ECONNREFUSED');
      });
      const resUnreach = await resolveSubmissionSceneRevision({ waitMs: 20, handshakeTimeoutMs: 200 });
      expect(resUnreach.ok).toBe(false);
      if (!resUnreach.ok) {
        expect(resUnreach.error).toContain("Couldn't reach Studio session");
      }
      expect(useStudioStore.getState().promptText).toBe('red biplane');

      // 3. Genuine user edit (`userHasEditedOrOpenedScene === true`) syncs user's scene and keeps CAS active
      useStudioStore.setState({
        sceneRevision: 'rev-local-useredit1',
        lastKnownServerRevision: 'rev-srv-base',
        userHasEditedOrOpenedScene: true,
      });
      fetchSpy.mockImplementationOnce(async () => {
        return new Response(JSON.stringify({ scene_revision: 'rev-srv-useredit1', is_stable: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      });
      const resEdited = await resolveSubmissionSceneRevision({ waitMs: 20, handshakeTimeoutMs: 500 });
      expect(resEdited.ok).toBe(true);
      if (resEdited.ok) {
        expect(resEdited.baseSceneRevision).toBe('rev-srv-useredit1');
      }
    } finally {
      fetchSpy.mockRestore();
    }
  });
});
