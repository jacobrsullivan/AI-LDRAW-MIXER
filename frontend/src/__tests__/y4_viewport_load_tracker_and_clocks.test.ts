import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import { SceneManager } from '../core-viewer/three/SceneManager';
import { PieceManager } from '../core-viewer/three/PieceManager';
import { reconcileScene } from '../core-viewer/three/reconcileScene';
import {
  ViewportEpochTracker,
  deriveFourClockSnapshot,
} from '../core-viewer/three/viewportLoadTracker';
import { LDrawModel } from '../core-viewer/ldraw/LDrawDataModels';

function createHeadlessSceneManager(partLoaderStub: any): SceneManager {
  const container = document.createElement('div');
  Object.defineProperty(container, 'clientWidth', { value: 1280, configurable: true });
  Object.defineProperty(container, 'clientHeight', { value: 800, configurable: true });

  const sm = Object.create(SceneManager.prototype) as any;
  sm.container = container;
  sm._scene = new THREE.Scene();
  sm._camera = new THREE.PerspectiveCamera(45, 1280 / 800, 0.1, 10000);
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

describe('Gate Y4 Unit — Instance-Exact Drawable Accounting, Post-Render Frame Gate & Four-Clock Separation', () => {
  it('separates reused instances, shared +2 delayed mold, deduplicated 404 molds, and real renderFrame confirmation', async () => {
    let resolveSharedSlope!: (gd: any) => void;
    const sharedSlopePromise = new Promise<any>((res) => {
      resolveSharedSlope = res;
    });

    const loaderStub = {
      loadPartGeometry: vi.fn((partId: string) => {
        const low = partId.toLowerCase();
        if (low === '3039.dat') {
          return sharedSlopePromise;
        }
        if (low === '999999z.dat') {
          return Promise.reject(new Error('HTTP 404 Not Found'));
        }
        const grp = new THREE.Group();
        grp.add(new THREE.Mesh(new THREE.BoxGeometry(20, 24, 20)));
        return Promise.resolve({ group: grp, materials: new Map() });
      }),
      createColoredPartInstance: vi.fn((gd: any) => gd.group.clone()),
      clearCache: vi.fn(),
    };

    const sm = createHeadlessSceneManager(loaderStub);

    // Step 1: Seed 2 initial drawable bricks
    const baseModel: LDrawModel = {
      name: 'base.ldr',
      pieces: [
        {
          id: 'reuse_1',
          partId: '3001.dat',
          colorCode: 4,
          position: new THREE.Vector3(-20, -24, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'reuse_2',
          partId: '3003.dat',
          colorCode: 14,
          position: new THREE.Vector3(20, -24, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
      ],
    };
    const baseStats = await reconcileScene(sm, baseModel, { sceneRevision: 'rev-base' });
    expect(baseStats.loadedPieces).toBe(2);

    // Step 2: Reconcile Y=7 scene: 2 reused + 1 fast new + 2 shared delayed 3039.dat + 2 missing 999999z.dat
    const mixedModel: LDrawModel = {
      name: 'mixed.ldr',
      pieces: [
        ...baseModel.pieces,
        {
          id: 'fast_new_1',
          partId: '3002.dat',
          colorCode: 15,
          position: new THREE.Vector3(0, -48, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'held_slope_1',
          partId: '3039.dat',
          colorCode: 4,
          position: new THREE.Vector3(-40, -48, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'held_slope_2',
          partId: '3039.dat',
          colorCode: 4,
          position: new THREE.Vector3(40, -48, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'missing_a',
          partId: '999999z.dat',
          colorCode: 1,
          position: new THREE.Vector3(0, -72, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'missing_b',
          partId: '999999Z.DAT',
          colorCode: 1,
          position: new THREE.Vector3(20, -72, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
      ],
    };

    let tracker!: ViewportEpochTracker;
    const recPromise = reconcileScene(sm, mixedModel, {
      sceneRevision: 'rev-mixed',
      onEpochStarted: ({ epoch, sceneRevision, expectedInstances, reusedDrawableInstances, inFlightEntries }) => {
        tracker = new ViewportEpochTracker({
          sceneRevision,
          reconcileEpoch: epoch,
          expectedInstances,
          isEpochCurrent: () => sm.isReconcileEpochCurrent(epoch, sceneRevision),
        });
        sm.registerEpochPostRenderHook(epoch, sceneRevision, () => {
          tracker.notifyFrameRendered();
        });
        tracker.beginInventoryPass(reusedDrawableInstances, inFlightEntries);
      },
      onInstanceSettled: ({ instanceKey, partId, superseded, isLoadedDatPiece }) => {
        tracker.recordInstanceSettled(instanceKey, partId, { superseded, isLoadedDatPiece });
      },
    });

    // Flush microtasks for fast_new_1 and the 2 missing 999999z.dat instances (while 3039.dat remains held!)
    await new Promise((r) => setTimeout(r, 10));

    // BEFORE renderFrame() executes: loader callbacks alone NEVER claim "First pieces visible"!
    const snapBeforeRender = tracker.getSnapshot();
    expect(snapBeforeRender.reusedDrawableInstances).toBe(2);
    expect(snapBeforeRender.newlyDrawableInstances).toBe(1);
    expect(snapBeforeRender.drawableInstances).toBe(3);
    expect(snapBeforeRender.failedInstances).toBe(2);
    expect(snapBeforeRender.missingPartIds).toEqual(['999999z.dat']);
    expect(snapBeforeRender.inFlightInstances).toBe(2);
    expect(snapBeforeRender.inFlightPartIds).toEqual(['3039.dat']);
    expect(snapBeforeRender.firstDrawableFrameRendered).toBe(false);
    expect(snapBeforeRender.firstDrawableFrameMs).toBeNull();
    expect(snapBeforeRender.statusPillText).toBe('Loading parts (0 of 7)');

    // Execute real WebGL renderFrame() -> post-render hook fires after renderer.render()!
    sm.renderFrame();
    const snapAfterRender = tracker.getSnapshot();
    expect(snapAfterRender.firstDrawableFrameRendered).toBe(true);
    expect(snapAfterRender.firstDrawableFrameMs).not.toBeNull();
    expect(snapAfterRender.statusPhase).toBe('FIRST_PIECES_VISIBLE');
    expect(snapAfterRender.statusPillText).toBe('First pieces visible — loaded 3 of 7');

    // Release the single shared 3039.dat promise -> newlyDrawableInstances steps by +2!
    const slopeGrp = new THREE.Group();
    slopeGrp.add(new THREE.Mesh(new THREE.BoxGeometry(20, 24, 40)));
    resolveSharedSlope({ group: slopeGrp, materials: new Map() });

    const finalStats = await recPromise;
    expect(finalStats.superseded).toBe(false);
    expect(finalStats.reusedDrawableInstances).toBe(2);
    expect(finalStats.newlyDrawableInstances).toBe(3);
    expect(finalStats.failedInstances).toBe(2);
    expect(finalStats.missingPartIds).toEqual(['999999z.dat']);
    expect(finalStats.loadedPieces).toBe(5);

    const snapFinal = tracker.getSnapshot();
    expect(snapFinal.drawableInstances).toBe(5);
    expect(snapFinal.inFlightInstances).toBe(0);
    expect(snapFinal.statusPhase).toBe('LOADED_PARTIAL');
    expect(snapFinal.statusPillText).toBe('Loaded 5 of 7');
    tracker.dispose();
  });

  it('cancels stall timers on superseded epoch and keeps all four clocks orthogonal', () => {
    vi.useFakeTimers();
    try {
      let activeEpoch = 1;
      const changes: any[] = [];
      const tracker1 = new ViewportEpochTracker({
        sceneRevision: 'rev-1',
        reconcileEpoch: 1,
        expectedInstances: 2,
        isEpochCurrent: () => activeEpoch === 1,
        onChange: (snap) => changes.push(snap),
        stallThresholdMs: 1500,
      });
      tracker1.beginInventoryPass(1, [{ key: 'slow#1', partId: '3039.dat' }]);

      // Supersede epoch BEFORE 1500ms timer fires
      activeEpoch = 2;
      tracker1.dispose();
      const countAtSupersede = changes.length;

      vi.advanceTimersByTime(3000);
      expect(changes.length).toBe(countAtSupersede);

      // Verify 4-clock orthogonality: poll disconnect never turns workerBuildClock into WALL_CLOCK_TIMEOUT
      const clocks = deriveFourClockSnapshot({
        activeJobId: null,
        statusDisconnectedJobId: 'job-running-123',
        lastTerminalJob: null,
        sessionSyncState: 'DELAYED',
        viewportDiagnostics: {
          ...tracker1.getSnapshot(),
          statusPhase: 'LOADED_PARTIAL',
        },
      });
      expect(clocks).toEqual({
        workerBuildClock: 'RUNNING',
        jobStatusPollClock: 'DISCONNECTED',
        sessionSyncClock: 'DELAYED',
        viewportAssetClock: 'LOADED_PARTIAL',
      });
    } finally {
      vi.useRealTimers();
    }
  });
});
