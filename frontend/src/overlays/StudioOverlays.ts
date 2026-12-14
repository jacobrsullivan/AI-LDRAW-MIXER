/**
 * Non-Intrusive Studio 3D Viewport Overlays (`StudioOverlays.ts`).
 *
 * Mounts sibling `THREE.Group` layers into `SceneManager.scene` (outside `LDraw Model`) for:
 *   1. **Core-Filler Cutaway X-Ray:** Renders `EXTERIOR_SKIN` bricks at `15%` opacity (`transparent = true`)
 *      while keeping buried off-color `OCCLUDED_CORE` bricks `100%` opaque + emerald outline!
 *   2. **Joint Stress Heatmap:** Tints brick materials smoothly from cool emerald (`eta = 0`) to amber (`0.7`)
 *      to crimson (`eta >= 0.95`) using `utilizationByInstanceId`.
 *   3. **Hero-Locked (`Gold`) & `+Added` (`Cyan`) 3D Bounding Highlights** for Submodel Co-Building.
 */

import * as THREE from 'three';
import { SceneManager } from '../core-viewer/three/SceneManager';

export interface StudioOverlayProps {
  xrayCoreCutawayEnabled: boolean;
  stressHeatmapEnabled: boolean;
  coreSkinExposureMap: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
  utilizationByInstanceId: Record<string, number>;
  lockedInstanceIds: string[];
  addedDiffIds: string[];
  diagnosticHighlightByInstanceId?: Record<string, string>;
  diagnosticGhostUnhighlighted?: boolean;
}

export class StudioOverlayManager {
  private highlightGroup: THREE.Group;

  constructor(private sceneManager: SceneManager) {
    this.highlightGroup = new THREE.Group();
    this.highlightGroup.name = 'StudioOverlayHighlights';
    this.sceneManager.scene.add(this.highlightGroup);
  }

  public applyOverlays(props: StudioOverlayProps): void {
    this.clearHighlightBoxes();

    const pieces = this.sceneManager.getPieces();
    const lockedSet = new Set(props.lockedInstanceIds);
    const addedSet = new Set(props.addedDiffIds);
    const diagMap = props.diagnosticHighlightByInstanceId ?? {};
    const diagActive = Boolean(props.diagnosticGhostUnhighlighted) || Object.keys(diagMap).length > 0;

    for (const [pieceId, obj] of pieces.entries()) {
      const role = props.coreSkinExposureMap[pieceId] ?? 'EXTERIOR_SKIN';
      const util = props.utilizationByInstanceId[pieceId] ?? 0.08;
      const diagColorHex = diagMap[pieceId] ?? null;

      obj.traverse((child) => {
        if (!(child instanceof THREE.Mesh)) return;
        const mats = Array.isArray(child.material) ? child.material : [child.material];
        for (const mat of mats) {
          if (!mat) continue;
          // Save original material state on first touch
          if (mat.userData.__origOpacity === undefined) {
            mat.userData.__origOpacity = mat.opacity;
            mat.userData.__origTransparent = mat.transparent;
            if ('color' in mat && mat.color instanceof THREE.Color) {
              mat.userData.__origColorHex = mat.color.getHex();
            }
          }

          if (diagActive) {
            if (diagColorHex) {
              mat.transparent = false;
              mat.opacity = 1.0;
              mat.depthWrite = true;
              if ('color' in mat && mat.color instanceof THREE.Color) {
                mat.color.set(diagColorHex);
              }
            } else {
              mat.transparent = true;
              mat.opacity = 0.22;
              mat.depthWrite = false;
              if ('color' in mat && mat.color instanceof THREE.Color) {
                mat.color.setHex(0x94a3b8);
              }
            }
            mat.needsUpdate = true;
            continue;
          }

          // 1. Core-Filler Cutaway X-Ray
          if (props.xrayCoreCutawayEnabled) {
            if (role === 'OCCLUDED_CORE') {
              mat.transparent = false;
              mat.opacity = 1.0;
              mat.depthWrite = true;
            } else {
              mat.transparent = true;
              mat.opacity = 0.15;
              mat.depthWrite = false;
            }
          } else {
            mat.transparent = Boolean(mat.userData.__origTransparent);
            mat.opacity = Number(mat.userData.__origOpacity ?? 1.0);
            mat.depthWrite = !mat.transparent;
          }

          // 2. Joint Stress Heatmap
          if ('color' in mat && mat.color instanceof THREE.Color) {
            if (props.stressHeatmapEnabled) {
              const t = Math.max(0, Math.min(1, util));
              const heatColor = new THREE.Color().setHSL((1.0 - t) * 0.34, 0.88, 0.50);
              mat.color.copy(heatColor);
            } else if (mat.userData.__origColorHex !== undefined) {
              mat.color.setHex(mat.userData.__origColorHex);
            }
          }
          mat.needsUpdate = true;
        }
      });

      // 3. Bounding wireframe badges for Diagnostic Faults, Hero-Locked (Gold), +Added Diff (Cyan), or Core-Filler (Magenta)
      if (diagActive && diagColorHex) {
        this.addBoxHelper(obj, new THREE.Color(diagColorHex).getHex());
      } else if (lockedSet.has(pieceId)) {
        this.addBoxHelper(obj, 0xf59e0b);
      } else if (addedSet.has(pieceId)) {
        this.addBoxHelper(obj, 0x06b6d4);
      } else if (props.xrayCoreCutawayEnabled && role === 'OCCLUDED_CORE') {
        this.addBoxHelper(obj, 0xec4899);
      }
    }
  }

  private addBoxHelper(target: THREE.Object3D, hexColor: number): void {
    const box = new THREE.Box3().setFromObject(target);
    if (box.isEmpty()) return;
    const helper = new THREE.Box3Helper(box, new THREE.Color(hexColor));
    this.highlightGroup.add(helper);
  }

  private clearHighlightBoxes(): void {
    while (this.highlightGroup.children.length > 0) {
      const ch = this.highlightGroup.children[0];
      this.highlightGroup.remove(ch);
    }
  }

  public dispose(): void {
    this.clearHighlightBoxes();
    this.sceneManager.scene.remove(this.highlightGroup);
  }
}
