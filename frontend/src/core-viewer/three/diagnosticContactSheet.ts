/**
 * Grid-Off 6-View Offscreen `WebGLRenderTarget` Contact Sheet & Binary Ortho Silhouette Mask Helper
 * (`frontend/src/core-viewer/three/diagnosticContactSheet.ts`, `Issue #17`, `Rev 2`).
 *
 * Renders:
 *   1. `shadedDataUrl` (`1920 x 1280`, `3 x 2` grid of `640 x 640` 2x-SSAA sRGB tiles over `#0f172a`)
 *      across `FRONT`, `RIGHT_SIDE`, `TOP_PLANFORM`, `BOTTOM_UNDERCARRIAGE`, `FRONT_ISO_3_4`, `REAR_ISO_3_4`.
 *   2. `orthoMasksDataUrl` (`1280 x 1280`, `2 x 2` grid of `640 x 640` single-sample unlit white-on-black
 *      `THREE.MeshBasicMaterial(0xffffff)` binary silhouette masks for `FRONT`, `RIGHT_SIDE`, `TOP_PLANFORM`,
 *      and `BOTTOM_UNDERCARRIAGE` with LDraw `Line`/`LineSegments` hidden).
 *
 * Never resizes the live DOM `<canvas>`, never mutates `SceneManager.camera` or `tracker.cameraTouchedByUser`,
 * hides floor grid / axes / selection / gizmo / overlay helpers during offscreen rendering, and restores all
 * renderer and scene state inside `finally`.
 */

import * as THREE from 'three';
import type { SceneManager } from './SceneManager';

export type DiagnosticViewId =
  | 'FRONT'
  | 'RIGHT_SIDE'
  | 'TOP_PLANFORM'
  | 'BOTTOM_UNDERCARRIAGE'
  | 'FRONT_ISO_3_4'
  | 'REAR_ISO_3_4';

export interface DiagnosticTileMetadata {
  viewId: DiagnosticViewId;
  projection: 'ORTHOGRAPHIC' | 'PERSPECTIVE';
  shadedCol: number;
  shadedRow: number;
  shadedRectPx: [number, number, number, number];
  maskRectPx: [number, number, number, number] | null;
  orthoHalfSpanLdu: number | null;
  lduPerPx: number | null;
  minResolvableGapLdu: number | null;
}

export interface DiagnosticSixViewCaptureResult {
  tileSizePx: number;
  shadedWidthPx: number;
  shadedHeightPx: number;
  maskWidthPx: number;
  maskHeightPx: number;
  shadedDataUrl: string;
  orthoMasksDataUrl: string;
  modelBoundsMin3js: [number, number, number];
  modelBoundsMax3js: [number, number, number];
  loadedBrickCount: number;
  tiles: DiagnosticTileMetadata[];
}

export interface DiagnosticSixViewOptions {
  tileSizePx?: number;
  shadedSupersample?: 1 | 2;
  orthoMargin?: number;
  perspectiveMargin?: number;
}

interface ViewSpec {
  viewId: DiagnosticViewId;
  projection: 'ORTHOGRAPHIC' | 'PERSPECTIVE';
  shadedCol: number;
  shadedRow: number;
  maskCol: number | null;
  maskRow: number | null;
  dirVec?: [number, number, number];
  upVec: [number, number, number];
  azimuthDeg?: number;
  elevationDeg?: number;
}

const SIX_VIEW_SPECS: readonly ViewSpec[] = [
  {
    viewId: 'FRONT',
    projection: 'ORTHOGRAPHIC',
    shadedCol: 0,
    shadedRow: 0,
    maskCol: 0,
    maskRow: 0,
    dirVec: [0, 0, 1],
    upVec: [0, 1, 0],
  },
  {
    viewId: 'RIGHT_SIDE',
    projection: 'ORTHOGRAPHIC',
    shadedCol: 1,
    shadedRow: 0,
    maskCol: 1,
    maskRow: 0,
    dirVec: [1, 0, 0],
    upVec: [0, 1, 0],
  },
  {
    viewId: 'TOP_PLANFORM',
    projection: 'ORTHOGRAPHIC',
    shadedCol: 2,
    shadedRow: 0,
    maskCol: 0,
    maskRow: 1,
    dirVec: [0, 1, 0],
    upVec: [0, 0, -1],
  },
  {
    viewId: 'BOTTOM_UNDERCARRIAGE',
    projection: 'ORTHOGRAPHIC',
    shadedCol: 0,
    shadedRow: 1,
    maskCol: 1,
    maskRow: 1,
    dirVec: [0, -1, 0],
    upVec: [0, 0, 1],
  },
  {
    viewId: 'FRONT_ISO_3_4',
    projection: 'PERSPECTIVE',
    shadedCol: 1,
    shadedRow: 1,
    maskCol: null,
    maskRow: null,
    upVec: [0, 1, 0],
    azimuthDeg: 215,
    elevationDeg: 28,
  },
  {
    viewId: 'REAR_ISO_3_4',
    projection: 'PERSPECTIVE',
    shadedCol: 2,
    shadedRow: 1,
    maskCol: null,
    maskRow: null,
    upVec: [0, 1, 0],
    azimuthDeg: 35,
    elevationDeg: 28,
  },
];

const BG_SRGB: readonly [number, number, number] = [15, 23, 42]; // #0f172a

function linearChannelToSrgbFloat(lin01: number): number {
  const c = Math.max(0.0, Math.min(1.0, lin01));
  return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1.0 / 2.4) - 0.055;
}

function encodeLinearRgbaSampleToSrgbOverBg(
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

function blitPixelsFlippedYToImageData(
  srcPixels: Uint8Array,
  srcSize: number,
  dstImageData: ImageData,
  dstWidth: number,
  tileX: number,
  tileY: number,
  tileSize: number,
  supersample: 1 | 2,
  encodeLinearToSrgbOverBg: boolean = false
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
        if (encodeLinearToSrgbOverBg) {
          const [sr, sg, sb] = encodeLinearRgbaSampleToSrgbOverBg(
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

  // 2x2 box-filter downsample from `(2 * tileSize)` single-sample FBO (`0` WebGL2 MSAA readPixels hazards)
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
      if (encodeLinearToSrgbOverBg) {
        let sumR = 0;
        let sumG = 0;
        let sumB = 0;
        for (const k of idx4) {
          const [sr, sg, sb] = encodeLinearRgbaSampleToSrgbOverBg(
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

function buildCompositeCanvasDataUrl(width: number, height: number, fillAndBlit: (imgData: ImageData) => void): string {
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
  fillAndBlit(imgData);
  ctx.putImageData(imgData, 0, 0);
  return typeof cv.toDataURL === 'function' ? cv.toDataURL('image/png') : 'data:image/png;base64,';
}

export function captureDiagnosticSixViewContactSheet(
  sm: SceneManager,
  opts?: DiagnosticSixViewOptions
): DiagnosticSixViewCaptureResult {
  const tileSize = Math.max(64, Math.floor(opts?.tileSizePx ?? 640));
  const ss: 1 | 2 = opts?.shadedSupersample ?? 2;
  const orthoMargin = Math.max(1.08, opts?.orthoMargin ?? 1.18);
  const perspMargin = Math.max(1.12, opts?.perspectiveMargin ?? 1.22);

  const shadedWidth = tileSize * 3;
  const shadedHeight = tileSize * 2;
  const maskWidth = tileSize * 2;
  const maskHeight = tileSize * 2;

  const bbox = sm.computeBrickOnlyBounds();
  const isEmpty = bbox.isEmpty();
  const effectiveBox = isEmpty
    ? new THREE.Box3(new THREE.Vector3(-40, 0, -40), new THREE.Vector3(40, 48, 40))
    : bbox;
  const target = effectiveBox.getCenter(new THREE.Vector3());

  let loadedBrickCount = 0;
  for (const pieceRoot of sm.getPieces().values()) {
    if (pieceRoot.visible && pieceRoot.userData?.isLoadedDatPiece === true) {
      loadedBrickCount += 1;
    }
  }

  const renderer = sm.renderer;
  const scene = sm.scene;

  // Snapshot renderer & scene state for strict restoration
  const prevRenderTarget = typeof renderer.getRenderTarget === 'function' ? renderer.getRenderTarget() : null;
  const prevClearColor = new THREE.Color();
  if (typeof renderer.getClearColor === 'function') {
    renderer.getClearColor(prevClearColor);
  }
  const prevClearAlpha = typeof renderer.getClearAlpha === 'function' ? renderer.getClearAlpha() : 1.0;
  const prevOverrideMaterial = scene.overrideMaterial;
  const prevCamPos = sm.camera.position.clone();
  const prevCamQuat = sm.camera.quaternion.clone();
  const prevCamUp = sm.camera.up.clone();
  const prevCamAspect = sm.camera.aspect;
  const controls = sm.getOrbitControls();
  const prevControlsTarget = controls ? controls.target.clone() : new THREE.Vector3();

  // Hide non-brick scene helpers (floor grid, axes, selection group, overlay highlights, gizmos)
  const modelGrp = typeof sm.getModelGroup === 'function' ? sm.getModelGroup() : null;
  const savedVisibility: Array<{ obj: THREE.Object3D; visible: boolean }> = [];
  for (const child of scene.children) {
    if (child instanceof THREE.Light) continue;
    if (child === modelGrp || child.name === 'LDraw Model') continue;
    savedVisibility.push({ obj: child, visible: child.visible });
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
      savedVisibility.push({ obj, visible: obj.visible });
      obj.visible = false;
    }
  });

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

  const shadedTilePixels: Array<{ col: number; row: number; pixels: Uint8Array }> = [];
  const maskTilePixels: Array<{ col: number; row: number; pixels: Uint8Array }> = [];
  const tilesMeta: DiagnosticTileMetadata[] = [];

  const xs = [effectiveBox.min.x, effectiveBox.max.x];
  const ys = [effectiveBox.min.y, effectiveBox.max.y];
  const zs = [effectiveBox.min.z, effectiveBox.max.z];
  const rel = new THREE.Vector3();

  try {
    for (const spec of SIX_VIEW_SPECS) {
      let tileCam: THREE.Camera;
      let orthoHalfSpanLdu: number | null = null;
      let lduPerPx: number | null = null;
      let minResolvableGapLdu: number | null = null;

      if (spec.projection === 'ORTHOGRAPHIC') {
        const dir = new THREE.Vector3(...(spec.dirVec ?? [0, 0, 1])).normalize();
        const forward = dir.clone().negate();
        const upVec = new THREE.Vector3(...spec.upVec).normalize();
        const right = new THREE.Vector3().crossVectors(forward, upVec).normalize();
        const upOrtho = new THREE.Vector3().crossVectors(right, forward).normalize();

        let maxU = 0;
        let maxV = 0;
        let maxW = 0;
        for (const cx of xs) {
          for (const cy of ys) {
            for (const cz of zs) {
              rel.set(cx - target.x, cy - target.y, cz - target.z);
              maxU = Math.max(maxU, Math.abs(rel.dot(right)));
              maxV = Math.max(maxV, Math.abs(rel.dot(upOrtho)));
              maxW = Math.max(maxW, Math.abs(rel.dot(dir)));
            }
          }
        }

        orthoHalfSpanLdu = Math.max(20.0, Math.max(maxU, maxV) * orthoMargin);
        lduPerPx = Number(((2.0 * orthoHalfSpanLdu) / tileSize).toFixed(6));
        minResolvableGapLdu = Number((3.0 * lduPerPx).toFixed(4));

        const dist = Math.max(600.0, maxW + 300.0);
        const orthoCam = new THREE.OrthographicCamera(
          -orthoHalfSpanLdu,
          orthoHalfSpanLdu,
          orthoHalfSpanLdu,
          -orthoHalfSpanLdu,
          0.5,
          Math.max(6000.0, (dist + maxW) * 4.0)
        );
        orthoCam.up.copy(upVec);
        orthoCam.position.copy(target).addScaledVector(dir, dist);
        orthoCam.lookAt(target);
        orthoCam.updateProjectionMatrix();
        orthoCam.updateMatrixWorld(true);
        tileCam = orthoCam;
      } else {
        const az = THREE.MathUtils.degToRad(spec.azimuthDeg ?? 215);
        const el = THREE.MathUtils.degToRad(spec.elevationDeg ?? 28);
        const dir = new THREE.Vector3(
          Math.sin(az) * Math.cos(el),
          Math.sin(el),
          Math.cos(az) * Math.cos(el)
        ).normalize();
        const forward = dir.clone().negate();
        const upVec = new THREE.Vector3(...spec.upVec).normalize();
        const right = new THREE.Vector3().crossVectors(forward, upVec).normalize();
        const upCam = new THREE.Vector3().crossVectors(right, forward).normalize();

        const fov = 45.0;
        const maxAllowedNdc = Math.min(0.84, 1.0 / perspMargin);
        const tanHalf = Math.tan(THREE.MathUtils.degToRad(fov * 0.5));

        let requiredDist = 40.0;
        let maxW = 0.0;
        for (const cx of xs) {
          for (const cy of ys) {
            for (const cz of zs) {
              rel.set(cx - target.x, cy - target.y, cz - target.z);
              const u = Math.abs(rel.dot(right));
              const v = Math.abs(rel.dot(upCam));
              const w = rel.dot(dir);
              maxW = Math.max(maxW, Math.abs(w));
              const dH = w + u / Math.max(1e-4, maxAllowedNdc * tanHalf);
              const dV = w + v / Math.max(1e-4, maxAllowedNdc * tanHalf);
              requiredDist = Math.max(requiredDist, dH, dV);
            }
          }
        }

        const perspCam = new THREE.PerspectiveCamera(
          fov,
          1.0,
          Math.max(0.5, (requiredDist - maxW) * 0.08),
          Math.max(10000.0, (requiredDist + maxW) * 8.0)
        );
        perspCam.up.copy(upVec);
        perspCam.position.copy(target).addScaledVector(dir, requiredDist);
        perspCam.lookAt(target);
        perspCam.updateProjectionMatrix();
        perspCam.updateMatrixWorld(true);
        tileCam = perspCam;
      }

      // Pass 1: Shaded linear FBO tile cleared to transparent -> exact IEC 61966-2-1 sRGB composite over #0f172a
      scene.overrideMaterial = null;
      if (typeof renderer.setRenderTarget === 'function') {
        renderer.setRenderTarget(shadedTarget);
      }
      renderer.setClearColor(0x000000, 0.0);
      if (typeof renderer.clear === 'function') {
        renderer.clear(true, true, true);
      }
      renderer.render(scene, tileCam);
      shadedBuf.fill(0);
      if (typeof renderer.readRenderTargetPixels === 'function') {
        renderer.readRenderTargetPixels(shadedTarget, 0, 0, shadedRenderSize, shadedRenderSize, shadedBuf);
      }
      shadedTilePixels.push({
        col: spec.shadedCol,
        row: spec.shadedRow,
        pixels: new Uint8Array(shadedBuf),
      });

      // Pass 2 (Orthographic tiles only): Single-sample unlit white-on-black binary silhouette mask
      let maskRectPx: [number, number, number, number] | null = null;
      if (spec.maskCol !== null && spec.maskRow !== null) {
        maskRectPx = [spec.maskCol * tileSize, spec.maskRow * tileSize, tileSize, tileSize];
        const hiddenLines: Array<{ obj: THREE.Object3D; visible: boolean }> = [];
        scene.traverse((obj) => {
          if ((obj instanceof THREE.Line || obj instanceof THREE.LineSegments) && obj.visible) {
            hiddenLines.push({ obj, visible: obj.visible });
            obj.visible = false;
          }
        });
        try {
          scene.overrideMaterial = maskMaterial;
          if (typeof renderer.setRenderTarget === 'function') {
            renderer.setRenderTarget(maskTarget);
          }
          renderer.setClearColor(0x000000, 1.0);
          if (typeof renderer.clear === 'function') {
            renderer.clear(true, true, true);
          }
          renderer.render(scene, tileCam);
          maskBuf.fill(0);
          if (typeof renderer.readRenderTargetPixels === 'function') {
            renderer.readRenderTargetPixels(maskTarget, 0, 0, tileSize, tileSize, maskBuf);
          }
          maskTilePixels.push({
            col: spec.maskCol,
            row: spec.maskRow,
            pixels: new Uint8Array(maskBuf),
          });
        } finally {
          scene.overrideMaterial = null;
          for (let i = hiddenLines.length - 1; i >= 0; i--) {
            hiddenLines[i].obj.visible = hiddenLines[i].visible;
          }
        }
      }

      tilesMeta.push({
        viewId: spec.viewId,
        projection: spec.projection,
        shadedCol: spec.shadedCol,
        shadedRow: spec.shadedRow,
        shadedRectPx: [spec.shadedCol * tileSize, spec.shadedRow * tileSize, tileSize, tileSize],
        maskRectPx,
        orthoHalfSpanLdu,
        lduPerPx,
        minResolvableGapLdu,
      });
    }
  } finally {
    scene.overrideMaterial = prevOverrideMaterial;
    for (let i = savedVisibility.length - 1; i >= 0; i--) {
      savedVisibility[i].obj.visible = savedVisibility[i].visible;
    }
    sm.camera.position.copy(prevCamPos);
    sm.camera.quaternion.copy(prevCamQuat);
    sm.camera.up.copy(prevCamUp);
    sm.camera.aspect = prevCamAspect;
    sm.camera.updateProjectionMatrix();
    sm.camera.updateMatrixWorld(true);
    if (controls) {
      controls.target.copy(prevControlsTarget);
    }
    if (typeof renderer.setRenderTarget === 'function') {
      renderer.setRenderTarget(prevRenderTarget);
    }
    renderer.setClearColor(prevClearColor, prevClearAlpha);
    shadedTarget.dispose();
    maskTarget.dispose();
    maskMaterial.dispose();
    sm.renderFrame();
  }

  const shadedDataUrl = buildCompositeCanvasDataUrl(shadedWidth, shadedHeight, (imgData) => {
    for (let i = 0; i < imgData.data.length; i += 4) {
      imgData.data[i] = 15;
      imgData.data[i + 1] = 23;
      imgData.data[i + 2] = 42;
      imgData.data[i + 3] = 255;
    }
    for (const tile of shadedTilePixels) {
      blitPixelsFlippedYToImageData(
        tile.pixels,
        shadedRenderSize,
        imgData,
        shadedWidth,
        tile.col * tileSize,
        tile.row * tileSize,
        tileSize,
        ss,
        true
      );
    }
  });

  const orthoMasksDataUrl = buildCompositeCanvasDataUrl(maskWidth, maskHeight, (imgData) => {
    for (let i = 0; i < imgData.data.length; i += 4) {
      imgData.data[i] = 0;
      imgData.data[i + 1] = 0;
      imgData.data[i + 2] = 0;
      imgData.data[i + 3] = 255;
    }
    for (const tile of maskTilePixels) {
      blitPixelsFlippedYToImageData(
        tile.pixels,
        tileSize,
        imgData,
        maskWidth,
        tile.col * tileSize,
        tile.row * tileSize,
        tileSize,
        1
      );
    }
  });

  return {
    tileSizePx: tileSize,
    shadedWidthPx: shadedWidth,
    shadedHeightPx: shadedHeight,
    maskWidthPx: maskWidth,
    maskHeightPx: maskHeight,
    shadedDataUrl,
    orthoMasksDataUrl,
    modelBoundsMin3js: [
      Number(effectiveBox.min.x.toFixed(3)),
      Number(effectiveBox.min.y.toFixed(3)),
      Number(effectiveBox.min.z.toFixed(3)),
    ],
    modelBoundsMax3js: [
      Number(effectiveBox.max.x.toFixed(3)),
      Number(effectiveBox.max.y.toFixed(3)),
      Number(effectiveBox.max.z.toFixed(3)),
    ],
    loadedBrickCount,
    tiles: tilesMeta,
  };
}
