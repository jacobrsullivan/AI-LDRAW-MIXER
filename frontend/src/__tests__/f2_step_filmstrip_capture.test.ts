import { describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import {
  captureConstructionFilmstrip,
  selectDefaultLeafPrefixCounts,
  selectDefaultStepKeyframes,
} from '../core-viewer/three/stepFilmstripCapture';
import type { FlattenedWorldBrick } from '../ldraw-mpd/mpdParser';
import type { SceneManager } from '../core-viewer/three/SceneManager';

function makeMockSceneManager(pieceIds: string[]): {
  sm: SceneManager;
  pieces: Map<string, THREE.Object3D>;
} {
  const scene = new THREE.Scene();
  const modelGroup = new THREE.Group();
  modelGroup.name = 'LDraw Model';
  scene.add(modelGroup);

  const pieces = new Map<string, THREE.Object3D>();
  pieceIds.forEach((id, idx) => {
    const mesh = new THREE.Mesh(
      new THREE.BoxGeometry(20, 24, 20),
      new THREE.MeshStandardMaterial({ color: 0xcc2222 })
    );
    mesh.position.set(idx * 20, 12, 0);
    mesh.userData = { isLoadedDatPiece: true };
    modelGroup.add(mesh);
    pieces.set(id, mesh);
  });

  const grid = new THREE.GridHelper(400, 20);
  grid.userData = { isSceneHelper: true };
  scene.add(grid);

  const renderer = {
    getRenderTarget: vi.fn(() => null),
    setRenderTarget: vi.fn(),
    getClearColor: vi.fn((c: THREE.Color) => c.setHex(0x0f172a)),
    getClearAlpha: vi.fn(() => 1.0),
    setClearColor: vi.fn(),
    clear: vi.fn(),
    render: vi.fn(),
    readRenderTargetPixels: vi.fn(
      (_rt: unknown, _x: number, _y: number, w: number, h: number, buf: Uint8Array) => {
        for (let i = 0; i < w * h * 4; i += 4) {
          buf[i] = 180;
          buf[i + 1] = 40;
          buf[i + 2] = 40;
          buf[i + 3] = 255;
        }
      }
    ),
  };

  const sm = {
    scene,
    renderer,
    getModelGroup: () => modelGroup,
    getPieces: () => pieces,
    computeBrickOnlyBounds: () => new THREE.Box3(new THREE.Vector3(-20, 0, -20), new THREE.Vector3(160, 48, 20)),
    renderFrame: vi.fn(),
  } as unknown as SceneManager;

  return { sm, pieces };
}

function makeMockLeaves(count: number, totalSteps: number): FlattenedWorldBrick[] {
  return Array.from({ length: count }, (_, idx) => ({
    brickInstanceId: `inst_${idx + 1}`,
    explicitTag: `inst_${idx + 1}`,
    submodelInstancePath: ['root'],
    ownerSubmodelInstanceId: null,
    definitionBlock: 'root.ldr',
    lineIndexInBlock: idx + 1,
    partId: '3001',
    rawPartRef: '3001.dat',
    resolvedColorId: 4,
    resolvedEdgeColorId: 24,
    worldPosLDraw: [idx * 20, -24, 0],
    worldRotLDraw: [1, 0, 0, 0, 1, 0, 0, 0, 1],
    worldPosTopoZUp: [idx * 20, 0, 0],
    worldRotTopoZUp: [1, 0, 0, 0, 1, 0, 0, 0, 1],
    globalStepIndex: Math.min(totalSteps - 1, Math.floor((idx * totalSteps) / count)),
    localStepIndex: 0,
  }));
}

describe('Issue #18b dual-mode construction filmstrip capture', () => {
  it('selects deterministic quartile prefixes and step keyframes', () => {
    expect(selectDefaultLeafPrefixCounts(8)).toEqual([2, 4, 6, 8]);
    expect(selectDefaultStepKeyframes(4)).toEqual([0, 1, 2, 3]);
    expect(selectDefaultStepKeyframes(20)).toEqual([0, 4, 9, 14, 19]);
  });

  it('slices piece visibility directly in LEAF_PLACEMENT_PREFIX mode and restores visibility', async () => {
    const leaves = makeMockLeaves(8, 1);
    const { sm, pieces } = makeMockSceneManager(leaves.map((l) => l.brickInstanceId));
    const stepSpy = vi.fn(async () => {});

    const res = await captureConstructionFilmstrip(
      {
        sm,
        getLeavesAndSteps: () => ({ leaves, totalBuildSteps: 1, currentBuildStep: 0 }),
        stepAndAwaitSettled: stepSpy,
      },
      { tileSizePx: 128, shadedSupersample: 2 }
    );

    expect(res.slicingMode).toBe('LEAF_PLACEMENT_PREFIX');
    expect(stepSpy).not.toHaveBeenCalled();
    expect(res.keyframes.map((k) => k.leafPrefixCount)).toEqual([2, 4, 6, 8]);
    expect(res.keyframes.map((k) => k.visibleDrawableCount)).toEqual([2, 4, 6, 8]);
    expect(res.renderedLeafOrder).toHaveLength(8);
    for (const obj of pieces.values()) {
      expect(obj.visible).toBe(true);
    }
  });

  it('awaits async step reconciliation and restores final step in EXPLICIT_0_STEP mode', async () => {
    const leaves = makeMockLeaves(6, 3);
    const { sm } = makeMockSceneManager(leaves.map((l) => l.brickInstanceId));
    const visitedSteps: number[] = [];

    const res = await captureConstructionFilmstrip(
      {
        sm,
        getLeavesAndSteps: () => ({ leaves, totalBuildSteps: 3, currentBuildStep: 2 }),
        stepAndAwaitSettled: async (sIdx: number) => {
          visitedSteps.push(sIdx);
        },
      },
      { tileSizePx: 128, shadedSupersample: 1 }
    );

    expect(res.slicingMode).toBe('EXPLICIT_0_STEP');
    expect(res.keyframes.map((k) => k.stepIndex)).toEqual([0, 1, 2]);
    // Must restore `prevBuildStep == 2` inside `finally`
    expect(visitedSteps).toEqual([0, 1, 2, 2]);
  });
});
