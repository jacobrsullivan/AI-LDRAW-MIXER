import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import { SceneManager } from '../core-viewer/three/SceneManager';
import { PieceManager } from '../core-viewer/three/PieceManager';
import { reconcileScene } from '../core-viewer/three/reconcileScene';
import { addAxes, addGrid } from '../core-viewer/three/utils';
import { ViewportEpochTracker } from '../core-viewer/three/viewportLoadTracker';

function createDiagnosticTestSceneManager(width: number, height: number, partLoaderStub: any) {
  const container = document.createElement('div');
  Object.defineProperty(container, 'clientWidth', { value: width, configurable: true });
  Object.defineProperty(container, 'clientHeight', { value: height, configurable: true });

  const renderLog: Array<{
    targetWidth: number | null;
    overrideIsBasicWhite: boolean;
    gridVisible: boolean;
    axesVisible: boolean;
    linesVisibleCount: number;
  }> = [];

  const sm = Object.create(SceneManager.prototype) as any;
  sm.container = container;
  sm._scene = new THREE.Scene();
  sm._camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 10000);
  sm._camera.position.set(145, 92, 185);
  sm._camera.lookAt(10, 24, -5);

  const grid = addGrid(sm._scene);
  const axes = addAxes(sm._scene);

  let activeTarget: THREE.WebGLRenderTarget | null = null;
  let clearHex = 0xf0f0f0;
  let clearAlpha = 1.0;

  sm._renderer = {
    setSize: vi.fn(),
    getRenderTarget: vi.fn(() => activeTarget),
    setRenderTarget: vi.fn((rt: THREE.WebGLRenderTarget | null) => {
      activeTarget = rt;
    }),
    getClearColor: vi.fn((out: THREE.Color) => out.setHex(clearHex)),
    getClearAlpha: vi.fn(() => clearAlpha),
    setClearColor: vi.fn((c: THREE.ColorRepresentation, a?: number) => {
      clearHex = new THREE.Color(c).getHex();
      if (typeof a === 'number') clearAlpha = a;
    }),
    clear: vi.fn(),
    readRenderTargetPixels: vi.fn(
      (_rt: THREE.WebGLRenderTarget, _x: number, _y: number, w: number, h: number, buf: Uint8Array) => {
        const val = activeTarget && activeTarget.texture.colorSpace === THREE.NoColorSpace ? 255 : 180;
        buf.fill(val, 0, w * h * 4);
      }
    ),
    render: vi.fn((sc: THREE.Scene) => {
      let linesVisibleCount = 0;
      sc.traverse((o) => {
        if ((o instanceof THREE.Line || o instanceof THREE.LineSegments) && o.visible && o !== grid && o !== axes) {
          linesVisibleCount += 1;
        }
      });
      renderLog.push({
        targetWidth: activeTarget ? activeTarget.width : null,
        overrideIsBasicWhite:
          sc.overrideMaterial instanceof THREE.MeshBasicMaterial &&
          sc.overrideMaterial.color.getHex() === 0xffffff,
        gridVisible: grid.visible,
        axesVisible: axes.visible,
        linesVisibleCount,
      });
    }),
    dispose: vi.fn(),
    domElement: document.createElement('canvas'),
  };
  sm.controls = {
    target: new THREE.Vector3(10, 24, -5),
    update: vi.fn(),
    dispose: vi.fn(),
  };
  sm.getOrbitControls = () => sm.controls;
  sm.renderFrame = vi.fn(() => {
    sm._renderer.render(sm._scene, sm._camera);
  });
  sm.partLoader = partLoaderStub;
  sm.modelGroup = new THREE.Group();
  sm.modelGroup.name = 'LDraw Model';
  sm._scene.add(sm.modelGroup);
  sm.selectionGroup = new THREE.Group();
  sm.selectionGroup.name = 'SelectionGroup';
  sm.modelGroup.add(sm.selectionGroup);
  sm.pieceManager = new PieceManager(partLoaderStub, sm.modelGroup);
  sm.eventListeners = new Map();
  sm.reconcileEpoch = 0;
  sm.activeSceneRevision = 'rev-c1';

  return { sm: sm as SceneManager, grid, axes, renderLog };
}

describe('Gate C1 (Issue #17) — Offscreen WebGLRenderTarget 6-View Contact Sheet & Binary Ortho Mask Pass', () => {
  it('captures 6 shaded views + 4 binary ortho masks with 0 DOM canvas resize events, hidden helpers/lines, exact camera/tracker preservation, and lduPerPx reporting', async () => {
    const loaderStub = {
      loadPartGeometry: vi.fn(async () => {
        const grp = new THREE.Group();
        const mesh = new THREE.Mesh(
          new THREE.BoxGeometry(80, 24, 40),
          new THREE.MeshStandardMaterial({ color: 0x1b2a34 })
        );
        const edgeGeom = new THREE.EdgesGeometry(new THREE.BoxGeometry(80, 24, 40));
        const edgeLines = new THREE.LineSegments(edgeGeom, new THREE.LineBasicMaterial({ color: 0x000000 }));
        grp.add(mesh);
        grp.add(edgeLines);
        return { group: grp, materials: new Map() };
      }),
      createColoredPartInstance: vi.fn((gd: any) => gd.group.clone()),
      clearCache: vi.fn(),
    };

    const { sm, grid, axes, renderLog } = createDiagnosticTestSceneManager(1440, 900, loaderStub);
    await reconcileScene(sm, {
      name: 'dark_aircraft_probe.ldr',
      pieces: [
        {
          id: 'inst_dark_0',
          partId: '3001.dat',
          colorCode: 0,
          position: new THREE.Vector3(-60, -24, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
        {
          id: 'inst_dark_1',
          partId: '3001.dat',
          colorCode: 272,
          position: new THREE.Vector3(60, -24, 0),
          rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1],
        },
      ],
    });

    const tracker = new ViewportEpochTracker({
      sceneRevision: 'rev-c1',
      reconcileEpoch: 1,
      expectedInstances: 2,
      isEpochCurrent: () => true,
      onChange: () => {},
    });
    expect(tracker.cameraTouchedByUser).toBe(false);

    const camPosBefore = sm.camera.position.clone();
    const camQuatBefore = sm.camera.quaternion.clone();
    const targetBefore = sm.getOrbitControls().target.clone();

    renderLog.length = 0;
    const res = sm.captureSixViewContactSheet({ tileSizePx: 128, shadedSupersample: 2 });

    // 1. Zero live DOM canvas resize events
    expect((sm.renderer.setSize as any).mock.calls.length).toBe(0);

    // 2. Tracker camera ownership untouched
    expect(tracker.cameraTouchedByUser).toBe(false);

    // 3. Camera, OrbitControls target, renderTarget, grid, and axes restored identically
    expect(sm.camera.position.distanceTo(camPosBefore)).toBeLessThan(1e-6);
    expect(sm.camera.quaternion.angleTo(camQuatBefore)).toBeLessThan(1e-6);
    expect(sm.getOrbitControls().target.distanceTo(targetBefore)).toBeLessThan(1e-6);
    expect(sm.renderer.getRenderTarget()).toBeNull();
    expect(sm.scene.overrideMaterial).toBeNull();
    expect(grid.visible).toBe(true);
    expect(axes.visible).toBe(true);

    // 4. 6 shaded renders (256x256 2x-SSAA) + 4 ortho mask renders (128x128 unlit white, 0 visible LineSegments) + 1 final screen restore render
    const offscreenRenders = renderLog.filter((r) => r.targetWidth !== null);
    expect(offscreenRenders.length).toBe(10);
    for (const r of offscreenRenders) {
      expect(r.gridVisible).toBe(false);
      expect(r.axesVisible).toBe(false);
    }
    const maskRenders = offscreenRenders.filter((r) => r.overrideIsBasicWhite);
    expect(maskRenders.length).toBe(4);
    for (const mr of maskRenders) {
      expect(mr.targetWidth).toBe(128);
      expect(mr.linesVisibleCount).toBe(0);
    }

    // 5. Tile dimensions and lduPerPx / minResolvableGapLdu metadata
    expect(res.shadedWidthPx).toBe(384);
    expect(res.shadedHeightPx).toBe(256);
    expect(res.maskWidthPx).toBe(256);
    expect(res.maskHeightPx).toBe(256);
    expect(res.loadedBrickCount).toBe(2);
    expect(res.tiles.map((t) => t.viewId)).toEqual([
      'FRONT',
      'RIGHT_SIDE',
      'TOP_PLANFORM',
      'BOTTOM_UNDERCARRIAGE',
      'FRONT_ISO_3_4',
      'REAR_ISO_3_4',
    ]);
    for (const t of res.tiles.slice(0, 4)) {
      expect(t.projection).toBe('ORTHOGRAPHIC');
      expect(t.lduPerPx).toBeGreaterThan(0);
      expect(t.minResolvableGapLdu).toBeCloseTo(3.0 * (t.lduPerPx ?? 0), 3);
      expect(t.maskRectPx).not.toBeNull();
    }
    for (const t of res.tiles.slice(4)) {
      expect(t.projection).toBe('PERSPECTIVE');
      expect(t.maskRectPx).toBeNull();
    }
    tracker.dispose();
  });
});
