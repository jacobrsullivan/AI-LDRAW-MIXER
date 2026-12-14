/**
 * Dual-Mode Construction Filmstrip & Locked-Frustum Binary Prefix Mask Capture
 * (`frontend/src/core-viewer/three/stepFilmstripCapture.ts`, `Issue #18b`, `Rev 2`).
 *
 * Supports two deterministic slicing modes without modifying delivered `.mpd` bytes:
 *   1. `LEAF_PLACEMENT_PREFIX` (`totalBuildSteps <= 1`, flat generated builds):
 *      Slices `PieceManager` visibility directly over leaf-placement prefixes
 *      `k_j in {ceil(0.25*N), ceil(0.50*N), ceil(0.75*N), N}` inside an offscreen
 *      `WebGLRenderTarget` (`0` React state churn, `0` auto-fit triggers) and exports
 *      the browser's parsed/rendered leaf sequence for `1:1` parity verification against
 *      the certified `execution_operations` trace.
 *   2. `EXPLICIT_0_STEP` (`totalBuildSteps > 1`, imported/hand-authored/edited multi-step `.mpd`s):
 *      Steps through `0 .. totalBuildSteps - 1` (all steps when `<= 12`, else quartiles union
 *      any caller-requested `explicitStepIndices`), awaiting async `.dat` reconciliation and
 *      post-render `LOADED_COMPLETE` confirmation before capturing each keyframe against the
 *      locked `100%`-model bounding-box frustum.
 */

import * as THREE from 'three';
import type { FlattenedWorldBrick } from '../../ldraw-mpd/mpdParser';
import type { SceneManager } from './SceneManager';

export type FilmstripSlicingMode = 'LEAF_PLACEMENT_PREFIX' | 'EXPLICIT_0_STEP';

export interface FilmstripRenderedLeafRecord {
  leafOrderIndex: number;
  brickInstanceId: string;
  partId: string;
  resolvedColorId: number;
  worldPosTopoZUp: [number, number, number];
  globalStepIndex: number;
  isLoadedDatPiece: boolean;
}

export interface FilmstripKeyframeMetadata {
  columnIndex: number;
  slicingMode: FilmstripSlicingMode;
  stepIndex: number | null;
  leafPrefixCount: number;
  visibleDrawableCount: number;
  shadedFrontRectPx: [number, number, number, number];
  shadedIsoRectPx: [number, number, number, number];
  maskFrontRectPx: [number, number, number, number];
  orthoHalfSpanLdu: number;
  lduPerPx: number;
  minResolvableGapLdu: number;
}

export interface ConstructionFilmstripCaptureResult {
  slicingMode: FilmstripSlicingMode;
  totalBuildSteps: number;
  totalLeaves: number;
  tileSizePx: number;
  shadedWidthPx: number;
  shadedHeightPx: number;
  maskWidthPx: number;
  maskHeightPx: number;
  shadedDataUrl: string;
  frontMasksDataUrl: string;
  fullModelBoundsMin3js: [number, number, number];
  fullModelBoundsMax3js: [number, number, number];
  keyframes: FilmstripKeyframeMetadata[];
  renderedLeafOrder: FilmstripRenderedLeafRecord[];
}

export interface ConstructionFilmstripOptions {
  tileSizePx?: number;
  shadedSupersample?: 1 | 2;
  orthoMargin?: number;
  perspectiveMargin?: number;
  explicitStepIndices?: number[];
  leafPrefixCounts?: number[];
}

export interface ConstructionFilmstripDriver {
  sm: SceneManager;
  getLeavesAndSteps: () => {
    leaves: FlattenedWorldBrick[];
    totalBuildSteps: number;
    currentBuildStep: number;
  };
  stepAndAwaitSettled?: (stepIndex: number) => Promise<void>;
}

const BG_SRGB: readonly [number, number, number] = [15, 23, 42]; // #0f172a

function linearChannelToSrgbFloat(lin01: number): number {
  const c = Math.max(0.0, Math.min(1.0, lin01));
  return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1.0 / 2.4) - 0.055;
}

function encodeLinearRgbaToSrgbOverBg(
  rLinU8: number,
  gLinU8: number,
  bLinU8: number,
  aU8: number
): [number, number, number] {
  if (aU8 <= 0) {
    return [BG_SRGB[0], BG_SRGB[1], BG_SRGB[2]];
  }
  const alpha = aU8 / 255.0;
  const rSrgb = linearChannelToSrgbFloat(rLinU8 / 255.0) * 255.0;
  const gSrgb = linearChannelToSrgbFloat(gLinU8 / 255.0) * 255.0;
  const bSrgb = linearChannelToSrgbFloat(bLinU8 / 255.0) * 255.0;
  if (aU8 >= 254) {
    return [Math.round(rSrgb), Math.round(gSrgb), Math.round(bSrgb)];
  }
  return [
    Math.round(rSrgb * alpha + BG_SRGB[0] * (1.0 - alpha)),
    Math.round(gSrgb * alpha + BG_SRGB[1] * (1.0 - alpha)),
    Math.round(bSrgb * alpha + BG_SRGB[2] * (1.0 - alpha)),
  ];
}

function blitTileFlippedY(
  srcPixels: Uint8Array,
  srcSize: number,
  dstImageData: ImageData,
  dstWidth: number,
  tileX: number,
  tileY: number,
  tileSize: number,
  supersample: 1 | 2,
  encodeLinearToSrgb: boolean
): void {
  const dst = dstImageData.data;
  if (supersample === 1) {
    for (let y = 0; y < tileSize; y++) {
      const srcY = tileSize - 1 - y;
      const srcRowOff = srcY * tileSize * 4;
      const dstRowOff = ((tileY + y) * dstWidth + tileX) * 4;
      for (let x = 0; x < tileSize; x++) {
        const si = srcRowOff + x * 4;
        const di = dstRowOff + x * 4;
        if (encodeLinearToSrgb) {
          const [sr, sg, sb] = encodeLinearRgbaToSrgbOverBg(
            srcPixels[si],
            srcPixels[si + 1],
            srcPixels[si + 2],
            srcPixels[si + 3]
          );
          dst[di] = sr;
          dst[di + 1] = sg;
          dst[di + 2] = sb;
        } else {
          dst[di] = srcPixels[si];
          dst[di + 1] = srcPixels[si + 1];
          dst[di + 2] = srcPixels[si + 2];
        }
        dst[di + 3] = 255;
      }
    }
    return;
  }

  for (let y = 0; y < tileSize; y++) {
    const syTop = srcSize - 1 - y * 2;
    const syBot = syTop - 1;
    const dstRowOff = ((tileY + y) * dstWidth + tileX) * 4;
    for (let x = 0; x < tileSize; x++) {
      const sx0 = x * 2;
      const sx1 = sx0 + 1;
      const idx4 = [
        (syTop * srcSize + sx0) * 4,
        (syTop * srcSize + sx1) * 4,
        (syBot * srcSize + sx0) * 4,
        (syBot * srcSize + sx1) * 4,
      ];
      const di = dstRowOff + x * 4;
      if (encodeLinearToSrgb) {
        let sumR = 0;
        let sumG = 0;
        let sumB = 0;
        for (const k of idx4) {
          const [sr, sg, sb] = encodeLinearRgbaToSrgbOverBg(
            srcPixels[k],
            srcPixels[k + 1],
            srcPixels[k + 2],
            srcPixels[k + 3]
          );
          sumR += sr;
          sumG += sg;
          sumB += sb;
        }
        dst[di] = (sumR + 2) >> 2;
        dst[di + 1] = (sumG + 2) >> 2;
        dst[di + 2] = (sumB + 2) >> 2;
      } else {
        dst[di] = (srcPixels[idx4[0]] + srcPixels[idx4[1]] + srcPixels[idx4[2]] + srcPixels[idx4[3]] + 2) >> 2;
        dst[di + 1] =
          (srcPixels[idx4[0] + 1] + srcPixels[idx4[1] + 1] + srcPixels[idx4[2] + 1] + srcPixels[idx4[3] + 1] + 2) >> 2;
        dst[di + 2] =
          (srcPixels[idx4[0] + 2] + srcPixels[idx4[1] + 2] + srcPixels[idx4[2] + 2] + srcPixels[idx4[3] + 2] + 2) >> 2;
      }
      dst[di + 3] = 255;
    }
  }
}

function compositeToPngDataUrl(width: number, height: number, paint: (imgData: ImageData) => void): string {
  if (typeof document === 'undefined') {
    return 'data:image/png;base64,';
  }
  const cv = document.createElement('canvas');
  cv.width = width;
  cv.height = height;
  const ctx = cv.getContext('2d');
  if (!ctx) {
    return 'data:image/png;base64,';
  }
  const imgData = ctx.createImageData(width, height);
  paint(imgData);
  ctx.putImageData(imgData, 0, 0);
  return typeof cv.toDataURL === 'function' ? cv.toDataURL('image/png') : 'data:image/png;base64,';
}

function buildLockedCamerasForBounds(
  effectiveBox: THREE.Box3,
  tileSize: number,
  orthoMargin: number,
  perspMargin: number
): {
  frontOrthoCam: THREE.OrthographicCamera;
  isoPerspCam: THREE.PerspectiveCamera;
  orthoHalfSpanLdu: number;
  lduPerPx: number;
  minResolvableGapLdu: number;
} {
  const target = effectiveBox.getCenter(new THREE.Vector3());
  const xs = [effectiveBox.min.x, effectiveBox.max.x];
  const ys = [effectiveBox.min.y, effectiveBox.max.y];
  const zs = [effectiveBox.min.z, effectiveBox.max.z];
  const rel = new THREE.Vector3();

  // 1. Locked FRONT orthographic camera (+Z looking toward -Z, +Y up)
  const fDir = new THREE.Vector3(0, 0, 1);
  const fUp = new THREE.Vector3(0, 1, 0);
  const fForward = fDir.clone().negate();
  const fRight = new THREE.Vector3().crossVectors(fForward, fUp).normalize();
  const fUpOrtho = new THREE.Vector3().crossVectors(fRight, fForward).normalize();

  let maxU = 0;
  let maxV = 0;
  let maxW = 0;
  for (const cx of xs) {
    for (const cy of ys) {
      for (const cz of zs) {
        rel.set(cx - target.x, cy - target.y, cz - target.z);
        maxU = Math.max(maxU, Math.abs(rel.dot(fRight)));
        maxV = Math.max(maxV, Math.abs(rel.dot(fUpOrtho)));
        maxW = Math.max(maxW, Math.abs(rel.dot(fDir)));
      }
    }
  }
  const orthoHalfSpanLdu = Math.max(20.0, Math.max(maxU, maxV) * orthoMargin);
  const lduPerPx = Number(((2.0 * orthoHalfSpanLdu) / tileSize).toFixed(6));
  const minResolvableGapLdu = Number((3.0 * lduPerPx).toFixed(4));
  const orthoDist = Math.max(600.0, maxW + 300.0);

  const frontOrthoCam = new THREE.OrthographicCamera(
    -orthoHalfSpanLdu,
    orthoHalfSpanLdu,
    orthoHalfSpanLdu,
    -orthoHalfSpanLdu,
    0.5,
    Math.max(6000.0, (orthoDist + maxW) * 4.0)
  );
  frontOrthoCam.up.copy(fUp);
  frontOrthoCam.position.copy(target).addScaledVector(fDir, orthoDist);
  frontOrthoCam.lookAt(target);
  frontOrthoCam.updateProjectionMatrix();
  frontOrthoCam.updateMatrixWorld(true);

  // 2. Locked FRONT_ISO_3_4 perspective camera (azimuth 215 deg, elevation 28 deg)
  const az = THREE.MathUtils.degToRad(215);
  const el = THREE.MathUtils.degToRad(28);
  const pDir = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).normalize();
  const pForward = pDir.clone().negate();
  const pRight = new THREE.Vector3().crossVectors(pForward, fUp).normalize();
  const pUpCam = new THREE.Vector3().crossVectors(pRight, pForward).normalize();

  const fov = 45.0;
  const maxAllowedNdc = Math.min(0.84, 1.0 / perspMargin);
  const tanHalf = Math.tan(THREE.MathUtils.degToRad(fov * 0.5));
  let requiredDist = 40.0;
  let maxPerspW = 0.0;
  for (const cx of xs) {
    for (const cy of ys) {
      for (const cz of zs) {
        rel.set(cx - target.x, cy - target.y, cz - target.z);
        const u = Math.abs(rel.dot(pRight));
        const v = Math.abs(rel.dot(pUpCam));
        const w = rel.dot(pDir);
        maxPerspW = Math.max(maxPerspW, Math.abs(w));
        requiredDist = Math.max(
          requiredDist,
          w + u / Math.max(1e-4, maxAllowedNdc * tanHalf),
          w + v / Math.max(1e-4, maxAllowedNdc * tanHalf)
        );
      }
    }
  }

  const isoPerspCam = new THREE.PerspectiveCamera(
    fov,
    1.0,
    Math.max(0.5, (requiredDist - maxPerspW) * 0.08),
    Math.max(10000.0, (requiredDist + maxPerspW) * 8.0)
  );
  isoPerspCam.up.copy(fUp);
  isoPerspCam.position.copy(target).addScaledVector(pDir, requiredDist);
  isoPerspCam.lookAt(target);
  isoPerspCam.updateProjectionMatrix();
  isoPerspCam.updateMatrixWorld(true);

  return {
    frontOrthoCam,
    isoPerspCam,
    orthoHalfSpanLdu,
    lduPerPx,
    minResolvableGapLdu,
  };
}

export function selectDefaultStepKeyframes(totalBuildSteps: number, explicit?: number[]): number[] {
  const sMax = Math.max(1, Math.floor(totalBuildSteps));
  const raw =
    explicit && explicit.length > 0
      ? explicit
      : sMax <= 12
        ? Array.from({ length: sMax }, (_, i) => i)
        : [
            0,
            Math.floor(0.25 * (sMax - 1)),
            Math.floor(0.5 * (sMax - 1)),
            Math.floor(0.75 * (sMax - 1)),
            sMax - 1,
          ];
  const uniq = new Set<number>();
  for (const v of raw) {
    const clamped = Math.max(0, Math.min(sMax - 1, Math.floor(v)));
    uniq.add(clamped);
  }
  uniq.add(sMax - 1);
  return Array.from(uniq).sort((a, b) => a - b);
}

export function selectDefaultLeafPrefixCounts(totalLeaves: number, explicit?: number[]): number[] {
  if (totalLeaves <= 0) return [0];
  const raw =
    explicit && explicit.length > 0
      ? explicit
      : [
          Math.max(1, Math.ceil(0.25 * totalLeaves)),
          Math.max(1, Math.ceil(0.5 * totalLeaves)),
          Math.max(1, Math.ceil(0.75 * totalLeaves)),
          totalLeaves,
        ];
  const uniq = new Set<number>();
  for (const v of raw) {
    const clamped = Math.max(1, Math.min(totalLeaves, Math.floor(v)));
    uniq.add(clamped);
  }
  uniq.add(totalLeaves);
  return Array.from(uniq).sort((a, b) => a - b);
}

export async function captureConstructionFilmstrip(
  driver: ConstructionFilmstripDriver,
  opts?: ConstructionFilmstripOptions
): Promise<ConstructionFilmstripCaptureResult> {
  const sm = driver.sm;
  const tileSize = Math.max(64, Math.floor(opts?.tileSizePx ?? 384));
  const ss: 1 | 2 = opts?.shadedSupersample ?? 2;
  const orthoMargin = Math.max(1.08, opts?.orthoMargin ?? 1.18);
  const perspMargin = Math.max(1.12, opts?.perspectiveMargin ?? 1.22);

  const initialSnap = driver.getLeavesAndSteps();
  const leaves = initialSnap.leaves;
  const totalBuildSteps = Math.max(1, initialSnap.totalBuildSteps);
  const prevBuildStep = initialSnap.currentBuildStep;
  const slicingMode: FilmstripSlicingMode =
    totalBuildSteps > 1 && typeof driver.stepAndAwaitSettled === 'function'
      ? 'EXPLICIT_0_STEP'
      : 'LEAF_PLACEMENT_PREFIX';

  // Ensure full model (`totalBuildSteps - 1`) is loaded first so we lock a single 100%-model frustum
  if (slicingMode === 'EXPLICIT_0_STEP' && prevBuildStep !== totalBuildSteps - 1 && driver.stepAndAwaitSettled) {
    await driver.stepAndAwaitSettled(totalBuildSteps - 1);
  }

  const piecesMap = sm.getPieces();
  const renderedLeafOrder: FilmstripRenderedLeafRecord[] = leaves.map((lf, idx) => {
    const obj = piecesMap.get(lf.brickInstanceId);
    return {
      leafOrderIndex: idx,
      brickInstanceId: lf.brickInstanceId,
      partId: lf.partId,
      resolvedColorId: lf.resolvedColorId,
      worldPosTopoZUp: [
        Number(lf.worldPosTopoZUp[0].toFixed(3)),
        Number(lf.worldPosTopoZUp[1].toFixed(3)),
        Number(lf.worldPosTopoZUp[2].toFixed(3)),
      ],
      globalStepIndex: lf.globalStepIndex,
      isLoadedDatPiece: Boolean(obj?.userData?.isLoadedDatPiece === true),
    };
  });

  const rawFullBox = sm.computeBrickOnlyBounds();
  const effectiveBox = rawFullBox.isEmpty()
    ? new THREE.Box3(new THREE.Vector3(-40, 0, -40), new THREE.Vector3(40, 48, 40))
    : rawFullBox;

  const {
    frontOrthoCam,
    isoPerspCam,
    orthoHalfSpanLdu,
    lduPerPx,
    minResolvableGapLdu,
  } = buildLockedCamerasForBounds(effectiveBox, tileSize, orthoMargin, perspMargin);

  const renderer = sm.renderer;
  const scene = sm.scene;
  const shadedRenderSize = tileSize * ss;
  const shadedTarget = new THREE.WebGLRenderTarget(shadedRenderSize, shadedRenderSize, {
    samples: 0,
    format: THREE.RGBAFormat,
    type: THREE.UnsignedByteType,
    depthBuffer: true,
  });
  shadedTarget.texture.colorSpace = THREE.SRGBColorSpace;

  const maskTarget = new THREE.WebGLRenderTarget(tileSize, tileSize, {
    samples: 0,
    format: THREE.RGBAFormat,
    type: THREE.UnsignedByteType,
    depthBuffer: true,
  });
  maskTarget.texture.colorSpace = THREE.NoColorSpace;

  const maskMaterial = new THREE.MeshBasicMaterial({
    color: 0xffffff,
    side: THREE.DoubleSide,
    transparent: false,
    opacity: 1.0,
  });

  const shadedBuf = new Uint8Array(shadedRenderSize * shadedRenderSize * 4);
  const maskBuf = new Uint8Array(tileSize * tileSize * 4);

  const prevRenderTarget = typeof renderer.getRenderTarget === 'function' ? renderer.getRenderTarget() : null;
  const prevClearColor = new THREE.Color();
  if (typeof renderer.getClearColor === 'function') {
    renderer.getClearColor(prevClearColor);
  }
  const prevClearAlpha = typeof renderer.getClearAlpha === 'function' ? renderer.getClearAlpha() : 1.0;
  const prevOverrideMaterial = scene.overrideMaterial;

  const capturedColumns: Array<{
    frontShaded: Uint8Array;
    isoShaded: Uint8Array;
    frontMask: Uint8Array;
    meta: FilmstripKeyframeMetadata;
  }> = [];

  const renderCurrentSceneColumn = (
    columnIndex: number,
    stepIndex: number | null,
    leafPrefixCount: number
  ) => {
    const modelGrp = typeof sm.getModelGroup === 'function' ? sm.getModelGroup() : null;
    const savedHelpers: Array<{ obj: THREE.Object3D; visible: boolean }> = [];
    for (const child of scene.children) {
      if (child instanceof THREE.Light) continue;
      if (child === modelGrp || child.name === 'LDraw Model') continue;
      savedHelpers.push({ obj: child, visible: child.visible });
      child.visible = false;
    }
    scene.traverse((obj) => {
      if (
        obj.name === 'SelectionGroup' ||
        obj.userData?.isSceneHelper === true ||
        obj.userData?.isSelectionHelper === true ||
        obj.userData?.isOverlayHelper === true ||
        obj.userData?.isFallbackPlaceholder === true
      ) {
        savedHelpers.push({ obj, visible: obj.visible });
        obj.visible = false;
      }
    });

    let visibleDrawableCount = 0;
    for (const pieceRoot of sm.getPieces().values()) {
      if (pieceRoot.visible && pieceRoot.userData?.isLoadedDatPiece === true) {
        visibleDrawableCount += 1;
      }
    }

    try {
      // 1. FRONT ortho shaded
      scene.overrideMaterial = null;
      if (typeof renderer.setRenderTarget === 'function') renderer.setRenderTarget(shadedTarget);
      renderer.setClearColor(0x000000, 0.0);
      if (typeof renderer.clear === 'function') renderer.clear(true, true, true);
      renderer.render(scene, frontOrthoCam);
      shadedBuf.fill(0);
      if (typeof renderer.readRenderTargetPixels === 'function') {
        renderer.readRenderTargetPixels(shadedTarget, 0, 0, shadedRenderSize, shadedRenderSize, shadedBuf);
      }
      const frontShaded = new Uint8Array(shadedBuf);

      // 2. FRONT_ISO_3_4 perspective shaded
      if (typeof renderer.clear === 'function') renderer.clear(true, true, true);
      renderer.render(scene, isoPerspCam);
      shadedBuf.fill(0);
      if (typeof renderer.readRenderTargetPixels === 'function') {
        renderer.readRenderTargetPixels(shadedTarget, 0, 0, shadedRenderSize, shadedRenderSize, shadedBuf);
      }
      const isoShaded = new Uint8Array(shadedBuf);

      // 3. FRONT binary silhouette mask (LDraw edge lines hidden)
      const hiddenLines: Array<{ obj: THREE.Object3D; visible: boolean }> = [];
      scene.traverse((obj) => {
        if ((obj instanceof THREE.Line || obj instanceof THREE.LineSegments) && obj.visible) {
          hiddenLines.push({ obj, visible: obj.visible });
          obj.visible = false;
        }
      });
      let frontMask: Uint8Array;
      try {
        scene.overrideMaterial = maskMaterial;
        if (typeof renderer.setRenderTarget === 'function') renderer.setRenderTarget(maskTarget);
        renderer.setClearColor(0x000000, 1.0);
        if (typeof renderer.clear === 'function') renderer.clear(true, true, true);
        renderer.render(scene, frontOrthoCam);
        maskBuf.fill(0);
        if (typeof renderer.readRenderTargetPixels === 'function') {
          renderer.readRenderTargetPixels(maskTarget, 0, 0, tileSize, tileSize, maskBuf);
        }
        frontMask = new Uint8Array(maskBuf);
      } finally {
        scene.overrideMaterial = null;
        for (let i = hiddenLines.length - 1; i >= 0; i--) {
          hiddenLines[i].obj.visible = hiddenLines[i].visible;
        }
      }

      capturedColumns.push({
        frontShaded,
        isoShaded,
        frontMask,
        meta: {
          columnIndex,
          slicingMode,
          stepIndex,
          leafPrefixCount,
          visibleDrawableCount,
          shadedFrontRectPx: [columnIndex * tileSize, 0, tileSize, tileSize],
          shadedIsoRectPx: [columnIndex * tileSize, tileSize, tileSize, tileSize],
          maskFrontRectPx: [columnIndex * tileSize, 0, tileSize, tileSize],
          orthoHalfSpanLdu,
          lduPerPx,
          minResolvableGapLdu,
        },
      });
    } finally {
      for (let i = savedHelpers.length - 1; i >= 0; i--) {
        savedHelpers[i].obj.visible = savedHelpers[i].visible;
      }
    }
  };

  try {
    if (slicingMode === 'LEAF_PLACEMENT_PREFIX') {
      const prefixCounts = selectDefaultLeafPrefixCounts(leaves.length, opts?.leafPrefixCounts);
      const curPieces = sm.getPieces();
      const origPieceVis = new Map<string, boolean>();
      for (const [pid, obj] of curPieces.entries()) {
        origPieceVis.set(pid, obj.visible);
      }
      try {
        for (let colIdx = 0; colIdx < prefixCounts.length; colIdx++) {
          const kCount = prefixCounts[colIdx];
          const allowedIds = new Set<string>();
          for (let i = 0; i < Math.min(kCount, leaves.length); i++) {
            allowedIds.add(leaves[i].brickInstanceId);
          }
          for (const [pid, obj] of curPieces.entries()) {
            obj.visible = allowedIds.has(pid);
          }
          renderCurrentSceneColumn(colIdx, null, kCount);
        }
      } finally {
        for (const [pid, vis] of origPieceVis.entries()) {
          const obj = curPieces.get(pid);
          if (obj) obj.visible = vis;
        }
      }
    } else {
      const stepIndices = selectDefaultStepKeyframes(totalBuildSteps, opts?.explicitStepIndices);
      for (let colIdx = 0; colIdx < stepIndices.length; colIdx++) {
        const sIdx = stepIndices[colIdx];
        if (driver.stepAndAwaitSettled) {
          await driver.stepAndAwaitSettled(sIdx);
        }
        const prefixLeaves = leaves.filter((lf) => lf.globalStepIndex <= sIdx).length;
        renderCurrentSceneColumn(colIdx, sIdx, prefixLeaves);
      }
    }
  } finally {
    scene.overrideMaterial = prevOverrideMaterial;
    if (typeof renderer.setRenderTarget === 'function') {
      renderer.setRenderTarget(prevRenderTarget);
    }
    renderer.setClearColor(prevClearColor, prevClearAlpha);
    shadedTarget.dispose();
    maskTarget.dispose();
    maskMaterial.dispose();

    if (slicingMode === 'EXPLICIT_0_STEP' && driver.stepAndAwaitSettled) {
      await driver.stepAndAwaitSettled(prevBuildStep);
    }
    sm.renderFrame();
  }

  const numCols = Math.max(1, capturedColumns.length);
  const shadedWidth = numCols * tileSize;
  const shadedHeight = 2 * tileSize;
  const maskWidth = numCols * tileSize;
  const maskHeight = tileSize;

  const shadedDataUrl = compositeToPngDataUrl(shadedWidth, shadedHeight, (imgData) => {
    for (let i = 0; i < imgData.data.length; i += 4) {
      imgData.data[i] = BG_SRGB[0];
      imgData.data[i + 1] = BG_SRGB[1];
      imgData.data[i + 2] = BG_SRGB[2];
      imgData.data[i + 3] = 255;
    }
    for (const col of capturedColumns) {
      const cIdx = col.meta.columnIndex;
      blitTileFlippedY(col.frontShaded, shadedRenderSize, imgData, shadedWidth, cIdx * tileSize, 0, tileSize, ss, true);
      blitTileFlippedY(
        col.isoShaded,
        shadedRenderSize,
        imgData,
        shadedWidth,
        cIdx * tileSize,
        tileSize,
        tileSize,
        ss,
        true
      );
    }
  });

  const frontMasksDataUrl = compositeToPngDataUrl(maskWidth, maskHeight, (imgData) => {
    for (let i = 0; i < imgData.data.length; i += 4) {
      imgData.data[i] = 0;
      imgData.data[i + 1] = 0;
      imgData.data[i + 2] = 0;
      imgData.data[i + 3] = 255;
    }
    for (const col of capturedColumns) {
      blitTileFlippedY(
        col.frontMask,
        tileSize,
        imgData,
        maskWidth,
        col.meta.columnIndex * tileSize,
        0,
        tileSize,
        1,
        false
      );
    }
  });

  return {
    slicingMode,
    totalBuildSteps,
    totalLeaves: leaves.length,
    tileSizePx: tileSize,
    shadedWidthPx: shadedWidth,
    shadedHeightPx: shadedHeight,
    maskWidthPx: maskWidth,
    maskHeightPx: maskHeight,
    shadedDataUrl,
    frontMasksDataUrl,
    fullModelBoundsMin3js: [
      Number(effectiveBox.min.x.toFixed(3)),
      Number(effectiveBox.min.y.toFixed(3)),
      Number(effectiveBox.min.z.toFixed(3)),
    ],
    fullModelBoundsMax3js: [
      Number(effectiveBox.max.x.toFixed(3)),
      Number(effectiveBox.max.y.toFixed(3)),
      Number(effectiveBox.max.z.toFixed(3)),
    ],
    keyframes: capturedColumns.map((c) => c.meta),
    renderedLeafOrder,
  };
}
