import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import {
  mpdDocumentToViewerModel,
  parseMPDDocument,
} from '../ldraw-mpd/mpdParser';
import {
  serializeMPDDocument,
  updateBrickInMPDText,
} from '../ldraw-mpd/mpdSerializer';
import {
  getColorEntry,
  getColorOpacity,
  isColorTranslucent,
  parseLDConfigText,
} from '../ldraw-mpd/ldconfigColors';
import { LDrawColorManager } from '../core-viewer/ldraw/ColorManager';
import {
  applyLDrawTransformToObject,
  getLDrawTransformFromObject,
} from '../core-viewer/three/LDrawTransforms';
import { useStudioStore } from '../state/useStudioStore';

const NESTED_CASTLE_MPD = `0 FILE castle_root.ldr
0 !MIXER_INST sub_gate_0
1 71 80 0 -40 0 0 1 0 1 0 -1 0 0 gatehouse.ldr
0 STEP
0 !MIXER_INST inst_root_flag
1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3062b.dat
0 NOFILE

0 FILE gatehouse.ldr
0 !MIXER_INST inst_wall_a
1 16 -20 -24 10 1 0 0 0 1 0 0 0 1 3001.dat
0 STEP
0 !MIXER_INST sub_turret_0
1 72 20 -48 0 -1 0 0 0 1 0 0 0 -1 turret_cap.ldr
0 NOFILE

0 FILE turret_cap.ldr
0 !MIXER_INST inst_cone_top
1 16 0 -24 10 1 0 0 0 1 0 0 0 1 3039.dat
0 NOFILE
`;

describe('Gate E4 — LDRAW-CORE-VIEWER Studio Adapter (.mpd, 0 STEP, LDConfig & Undo/Redo)', () => {
  it('matches Python flatten_omr_mpd_to_se3 and parse_mpd_world_instances to < 1e-4 LDU across 2-level rotated submodels', () => {
    const doc = parseMPDDocument(NESTED_CASTLE_MPD);
    expect(doc.leaves).toHaveLength(3);
    expect(doc.submodelInstances).toHaveLength(2);

    // Reference vectors verified directly from Python `flatten_omr_mpd_to_se3` & `parse_mpd_world_instances`
    const expected = [
      {
        id: 'root/sub_gate_0::inst_wall_a',
        partId: '3001',
        colorId: 71, // inherited via color 16 from sub_gate_0
        ldrawPos: [90.0, -24.0, -20.0],
        ldrawRot: [0, 0, 1, 0, 1, 0, -1, 0, 0],
      },
      {
        id: 'root/sub_gate_0/sub_turret_0::inst_cone_top',
        partId: '3039',
        colorId: 72, // inherited via color 16 from sub_turret_0
        ldrawPos: [70.0, -72.0, -60.0],
        ldrawRot: [0, 0, -1, 0, 1, 0, 1, 0, 0],
      },
      {
        id: 'inst_root_flag',
        partId: '3062b',
        colorId: 4,
        ldrawPos: [0.0, -48.0, 0.0],
        ldrawRot: [1, 0, 0, 0, 1, 0, 0, 0, 1],
      },
    ];

    for (let i = 0; i < expected.length; i++) {
      const exp = expected[i];
      const leaf = doc.leaves[i];
      expect(leaf.brickInstanceId).toBe(exp.id);
      expect(leaf.partId).toBe(exp.partId);
      expect(leaf.resolvedColorId).toBe(exp.colorId);

      for (let k = 0; k < 3; k++) {
        expect(Math.abs(leaf.worldPosLDraw[k] - exp.ldrawPos[k])).toBeLessThan(1e-4);
      }
      for (let k = 0; k < 9; k++) {
        expect(Math.abs(leaf.worldRotLDraw[k] - exp.ldrawRot[k])).toBeLessThan(1e-4);
      }

      // Verify Three.js LDrawTransforms round-trip (`S = diag(1, -1, 1)`) within < 1e-4 LDU
      const obj = new THREE.Group();
      applyLDrawTransformToObject(
        obj,
        new THREE.Vector3(leaf.worldPosLDraw[0], leaf.worldPosLDraw[1], leaf.worldPosLDraw[2]),
        leaf.worldRotLDraw
      );
      const extracted = getLDrawTransformFromObject(obj);
      expect(Math.abs(extracted.position.x - exp.ldrawPos[0])).toBeLessThan(1e-4);
      expect(Math.abs(extracted.position.y - exp.ldrawPos[1])).toBeLessThan(1e-4);
      expect(Math.abs(extracted.position.z - exp.ldrawPos[2])).toBeLessThan(1e-4);
      for (let k = 0; k < 9; k++) {
        expect(Math.abs(extracted.rotationMatrix[k] - exp.ldrawRot[k])).toBeLessThan(1e-4);
      }
    }
  });

  it('preserves 0 !MIXER_INST persistent IDs with 0 UUID churn across serialization and nested submodel edits', () => {
    const doc1 = parseMPDDocument(NESTED_CASTLE_MPD);
    const idsBefore = doc1.leaves.map((l) => l.brickInstanceId);

    const serialized = serializeMPDDocument(doc1);
    expect(serialized).toContain('0 FILE castle_root.ldr');
    expect(serialized).toContain('0 FILE gatehouse.ldr');
    expect(serialized).toContain('0 STEP');
    expect(serialized).toContain('0 !MIXER_INST inst_cone_top');

    const doc2 = parseMPDDocument(serialized);
    expect(doc2.leaves.map((l) => l.brickInstanceId)).toEqual(idsBefore);

    // Move the deeply nested turret cone in world LDraw coordinates (+40 X, -24 Y)
    const editedMpd = updateBrickInMPDText(
      serialized,
      'root/sub_gate_0/sub_turret_0::inst_cone_top',
      { worldPosLDraw: [110.0, -96.0, -60.0], colorId: 191 }
    );
    const doc3 = parseMPDDocument(editedMpd);
    expect(doc3.leaves.map((l) => l.brickInstanceId)).toEqual(idsBefore);

    const updatedCone = doc3.leaves.find(
      (l) => l.brickInstanceId === 'root/sub_gate_0/sub_turret_0::inst_cone_top'
    )!;
    expect(Math.abs(updatedCone.worldPosLDraw[0] - 110.0)).toBeLessThan(1e-4);
    expect(Math.abs(updatedCone.worldPosLDraw[1] - -96.0)).toBeLessThan(1e-4);
    expect(Math.abs(updatedCone.worldPosLDraw[2] - -60.0)).toBeLessThan(1e-4);
    expect(updatedCone.resolvedColorId).toBe(191);
  });

  it('resolves all modern CIEDE2000 LDConfig.ldr colors (28, 70, 71, 72, 85, 191, 320) and ALPHA translucency', () => {
    const requiredModernCodes = [28, 70, 71, 72, 85, 191, 320];
    for (const code of requiredModernCodes) {
      const entry = getColorEntry(code);
      expect(entry.name).not.toBe(`Color_${code}`);
      expect(LDrawColorManager.getLDrawColorValue(code)).not.toBe(0x7f7f7f);
      expect(LDrawColorManager.getLDrawColorValue(code)).not.toBe(0x8a00a8);
      expect(isColorTranslucent(code)).toBe(false);
      expect(getColorOpacity(code)).toBeCloseTo(1.0, 5);
    }

    // Translucent colors (36 = Trans_Red, 47 = Trans_Clear)
    expect(isColorTranslucent(36)).toBe(true);
    expect(LDrawColorManager.isTranslucentColor(47)).toBe(true);
    expect(LDrawColorManager.getColorOpacity(47)).toBeLessThan(0.9);

    // Live 0 !COLOUR parser
    const customCount = parseLDConfigText(
      '0 !COLOUR Studio_Test_Teal CODE 999 VALUE #12AB89 EDGE #08332B ALPHA 128\n'
    );
    expect(customCount).toBe(1);
    expect(LDrawColorManager.getLDrawColorValue(999)).toBe(0x12ab89);
    expect(LDrawColorManager.getComplementColor(999)).toBe(0x08332b);
    expect(LDrawColorManager.getColorOpacity(999)).toBeCloseTo(128 / 255, 3);
  });

  it('filters 0 STEP build timeline accurately and executes atomic Undo/Redo + Hero-Lock guards', () => {
    const store = useStudioStore.getState();
    store.loadMPDScene(NESTED_CASTLE_MPD, { label: 'Load castle', recordHistory: false });

    const doc = useStudioStore.getState().parsedDoc;
    expect(doc.totalBuildSteps).toBe(3);

    // Step 0 shows only the first brick before the first `0 STEP`
    const step0Model = mpdDocumentToViewerModel(doc, 0);
    expect(step0Model.pieces).toHaveLength(1);
    expect(step0Model.pieces[0].id).toBe('root/sub_gate_0::inst_wall_a');

    // Step 1 adds the turret cone after the first `0 STEP`
    const step1Model = mpdDocumentToViewerModel(doc, 1);
    expect(step1Model.pieces).toHaveLength(2);

    // Final step shows all 3 bricks
    const step2Model = mpdDocumentToViewerModel(doc, 2);
    expect(step2Model.pieces).toHaveLength(3);

    // Atomic Undo / Redo
    const revInitial = useStudioStore.getState().sceneRevision;
    useStudioStore.getState().updateBrickTransformOrColor(
      'inst_root_flag',
      { worldPosLDraw: [20, -48, 0] },
      'Nudge flag +20 X'
    );
    const revAfterEdit = useStudioStore.getState().sceneRevision;
    expect(revAfterEdit).not.toBe(revInitial);

    const didUndo = useStudioStore.getState().undo();
    expect(didUndo).toBe(true);
    expect(useStudioStore.getState().sceneRevision).toBe(revInitial);

    const didRedo = useStudioStore.getState().redo();
    expect(didRedo).toBe(true);
    expect(useStudioStore.getState().sceneRevision).toBe(revAfterEdit);

    // Lock `sub_gate_0` and verify locked leaf bricks ignore mutation
    useStudioStore.getState().toggleLockSubmodel('sub_gate_0');
    expect(useStudioStore.getState().lockedInstanceIds).toContain('root/sub_gate_0::inst_wall_a');
    const revLocked = useStudioStore.getState().sceneRevision;
    useStudioStore.getState().updateBrickTransformOrColor(
      'root/sub_gate_0::inst_wall_a',
      { colorId: 4 },
      'Attempt edit on locked brick'
    );
    expect(useStudioStore.getState().sceneRevision).toBe(revLocked);
  });
});
