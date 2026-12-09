"""
Target Fidelity Recording, `5x5x6 LDU` Voxel Digest Encoding & Offline Replay Verifier
(`src/mixer_architect/verification/target_fidelity.py`, `Phase Y3` / `ARCH-03B` / `Appendix A Y3.2`).

Maintains strict separation between physical self-consistency (`VersionedCertificateArtifact` `1.1.1`)
and target-shape correspondence (`TargetFidelityRecord` on `PersistedArtifactBundleV3_1`):
  - `REPLAYABLE_PROCEDURAL_DSL` (`Route A`): persists the caller's unscaled target spec, the winning
    candidate's transformation (`AS_REQUESTED`, `USER_ACCEPTED_PRESET`, `AUTOMATIC_ENVELOPE_DOWNSCALE`,
    `AUTOMATIC_HOLLOW_SHELL_FALLBACK`), exact `LDU` realization/export axes + `(origin_shift_xy_ldu,
    ground_plane_z_ldu)`, canonical SHA-256 of rounded `1e-3 LDU` vertices + faces + packed little-endian
    `5x5x6 LDU` occupancy bitmask, and `replay_recipe_dsl_json` for deterministic offline replay in
    `verify_persisted_artifact_bundle()`.
  - `RECORDED_MEDIA_CONDITIONED` (`Route B`): binds `delivered_mpd_sha256` and build-time conditioned
    field digests while explicitly disclosing `"Recorded at build time (source media not bundled)"`.
  - `NOT_APPLICABLE` (`CERT_IMPORTED_EDIT_STATIC` without a procedural CSG target): binds
    `delivered_mpd_sha256` with `fidelity_mode == NOT_APPLICABLE`.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from mixer_architect.contracts import (
    ArchitectRequest,
    CandidatePlan,
    CertificationProfile,
    IntentInterpretation,
    IntentMatchStatus,
    TargetFidelityMode,
    TargetFidelityRecord,
    TransformationSource,
    VisualCritiqueScores,
)
from mixer_architect.dsl.csg_compiler import (
    CompiledSceneArtifacts,
    build_exact_ldu_adaptive_target,
    compile_brick_scene_dsl,
)
from mixer_architect.dsl.schema import BrickSceneDSL


def _canonical_mesh_only_sha256(verts_ldu: np.ndarray, faces: np.ndarray) -> str:
    payload = {
        "verts_ldu_rounded_1e3": [
            [round(float(v[0]), 3), round(float(v[1]), 3), round(float(v[2]), 3)]
            for v in np.asarray(verts_ldu, dtype=np.float64)
        ],
        "faces": [[int(f[0]), int(f[1]), int(f[2])] for f in np.asarray(faces, dtype=np.int32)],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_target_mesh_and_voxel_sha256(
    verts_ldu: np.ndarray,
    faces: np.ndarray,
    occ_5x5x6: np.ndarray,
) -> str:
    """
    Canonical UTF-8 JSON SHA-256 of rounded `1e-3 LDU` vertices, triangle indices, and packed
    little-endian `5x5x6 LDU` voxel bitmask (`Phase Y3.2`).
    """
    occ_bool = np.ascontiguousarray(np.asarray(occ_5x5x6, dtype=bool), dtype=np.uint8)
    packed_b64 = base64.b64encode(np.packbits(occ_bool.ravel(), bitorder="little").tobytes()).decode("ascii")
    payload = {
        "faces": [[int(f[0]), int(f[1]), int(f[2])] for f in np.asarray(faces, dtype=np.int32)],
        "occ_5x5x6_packed_le_b64": packed_b64,
        "occ_5x5x6_shape": [int(x) for x in occ_bool.shape],
        "verts_ldu_rounded_1e3": [
            [round(float(v[0]), 3), round(float(v[1]), 3), round(float(v[2]), 3)]
            for v in np.asarray(verts_ldu, dtype=np.float64)
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_voxel_5x5x6_volumetric_iou(
    assembly: Any,
    occ_5x5x6: np.ndarray,
    *,
    extra_shift_xy_ldu: Tuple[int, int] = (0, 0),
    ground_plane_z_ldu: int = 0,
) -> float:
    """
    Deterministic `5x5x6 LDU` volumetric IoU between `assembly` placed brick `world_boxes` and
    `occ_5x5x6` on an unclipped grid covering both target and placed bricks (`Phase Y3.2`).
    """
    occ_t = np.asarray(occ_5x5x6, dtype=bool)
    gx_t, gy_t, gz_t = (int(occ_t.shape[0]), int(occ_t.shape[1]), int(occ_t.shape[2]))
    boxes = [b for p in assembly.placed_parts.values() for b in p.world_boxes]
    if not boxes and not np.any(occ_t):
        return 1.0
    if not boxes:
        return 0.0

    dx, dy = int(extra_shift_xy_ldu[0]), int(extra_shift_xy_ldu[1])
    dz = int(ground_plane_z_ldu)

    min_x = min(0, min((int(b.xmin) - dx) // 5 for b in boxes))
    min_y = min(0, min((int(b.ymin) - dy) // 5 for b in boxes))
    min_z = min(0, min((int(b.zmin) - dz) // 6 for b in boxes))
    max_x = max(gx_t, max((int(b.xmax) - dx + 4) // 5 for b in boxes))
    max_y = max(gy_t, max((int(b.ymax) - dy + 4) // 5 for b in boxes))
    max_z = max(gz_t, max((int(b.zmax) - dz + 5) // 6 for b in boxes))

    nx = max(1, max_x - min_x)
    ny = max(1, max_y - min_y)
    nz = max(1, max_z - min_z)

    tgt_full = np.zeros((nx, ny, nz), dtype=bool)
    tgt_full[-min_x : -min_x + gx_t, -min_y : -min_y + gy_t, -min_z : -min_z + gz_t] = occ_t

    built_full = np.zeros((nx, ny, nz), dtype=bool)
    for b in boxes:
        ix0 = max(0, (int(b.xmin) - dx) // 5 - min_x)
        ix1 = min(nx, (int(b.xmax) - dx + 4) // 5 - min_x)
        iy0 = max(0, (int(b.ymin) - dy) // 5 - min_y)
        iy1 = min(ny, (int(b.ymax) - dy + 4) // 5 - min_y)
        iz0 = max(0, (int(b.zmin) - dz) // 6 - min_z)
        iz1 = min(nz, (int(b.zmax) - dz + 5) // 6 - min_z)
        if ix1 > ix0 and iy1 > iy0 and iz1 > iz0:
            built_full[ix0:ix1, iy0:iy1, iz0:iz1] = True

    inter = int(np.count_nonzero(tgt_full & built_full))
    union = int(np.count_nonzero(tgt_full | built_full))
    if union <= 0:
        return 1.0
    return round(float(inter) / float(union), 4)


def make_ldu_coordinate_convention(
    origin_shift_xy_ldu: Tuple[int, int] = (0, 0),
    ground_plane_z_ldu: int = 0,
) -> Dict[str, Any]:
    return {
        "ground_plane_z_ldu": int(ground_plane_z_ldu),
        "ldraw_export_axes": "+X_right_-Y_up_+Z_depth",
        "origin_shift_xy_ldu": [int(origin_shift_xy_ldu[0]), int(origin_shift_xy_ldu[1])],
        "realization_axes": "+X_right_+Y_depth_+Z_up",
        "units": "LDU",
        "voxel_grid_ldu": [5, 5, 6],
    }


def classify_candidate_transformation_source(
    request: ArchitectRequest,
    plan: CandidatePlan,
    requested_dims_studs_plates: Optional[Tuple[int, int, int]],
) -> TransformationSource:
    if (
        requested_dims_studs_plates is not None
        and tuple(plan.quantized_dims_studs_plates) != tuple(requested_dims_studs_plates)
    ):
        return TransformationSource.AUTOMATIC_ENVELOPE_DOWNSCALE
    if plan.hollow_shell_enabled and not plan.is_pre_hollowed and plan.hypothesis_tag != "H0_CALIBRATED":
        return TransformationSource.AUTOMATIC_HOLLOW_SHELL_FALLBACK
    if request.scale_preset != "AUTO":
        return TransformationSource.USER_ACCEPTED_PRESET
    return TransformationSource.AS_REQUESTED


def build_route_a_target_fidelity_record(
    *,
    request: ArchitectRequest,
    base_dsl: BrickSceneDSL,
    plan: CandidatePlan,
    compiled_winner: CompiledSceneArtifacts,
    v_shifted: np.ndarray,
    occ_5x5x6: np.ndarray,
    shift_xy: Tuple[int, int],
    ground_plane_z_ldu: int = 0,
    requested_dims_studs_plates: Optional[Tuple[int, int, int]],
    delivered_mpd_text: str,
    visual_scores: VisualCritiqueScores,
    target_identifier: str = "",
) -> TargetFidelityRecord:
    caller_comp = (
        compiled_winner
        if (abs(plan.scale_xy - 1.0) < 1e-3 and abs(plan.scale_z - 1.0) < 1e-3)
        else compile_brick_scene_dsl(base_dsl)
    )
    b0 = caller_comp.target_bundle.bounds_ldu
    caller_sha = _canonical_mesh_only_sha256(caller_comp.merged_verts_ldu, caller_comp.merged_faces)
    trans_src = classify_candidate_transformation_source(request, plan, requested_dims_studs_plates)
    transformed_sha = compute_target_mesh_and_voxel_sha256(v_shifted, compiled_winner.merged_faces, occ_5x5x6)
    mpd_sha = hashlib.sha256(delivered_mpd_text.encode("utf-8")).hexdigest()

    return TargetFidelityRecord(
        fidelity_mode=TargetFidelityMode.REPLAYABLE_PROCEDURAL_DSL,
        delivered_mpd_sha256=mpd_sha,
        target_identifier=target_identifier or base_dsl.title,
        coordinate_convention=make_ldu_coordinate_convention(shift_xy, ground_plane_z_ldu),
        caller_target_spec={
            "caller_target_sha256": caller_sha,
            "initial_unscaled_bounds_ldu": [b0.xmin, b0.ymin, b0.zmin, b0.xmax, b0.ymax, b0.zmax],
            "requested_dims_studs_plates": (
                [int(x) for x in requested_dims_studs_plates]
                if requested_dims_studs_plates is not None
                else None
            ),
            "requested_scale_preset": str(request.scale_preset),
        },
        winning_candidate_transformation={
            "achieved_dims_studs_plates": [int(x) for x in plan.quantized_dims_studs_plates],
            "hollow_shell_enabled": bool(plan.hollow_shell_enabled),
            "hypothesis_tag": str(plan.hypothesis_tag),
            "is_pre_hollowed": bool(plan.is_pre_hollowed),
            "scale_xy": round(float(plan.scale_xy), 6),
            "scale_z": round(float(plan.scale_z), 6),
            "transformation_source": trans_src.value,
            "transformed_target_sha256": transformed_sha,
            "wall_thickness_studs": int(plan.wall_thickness_studs),
        },
        replay_recipe_dsl_json=base_dsl.model_dump_json(),
        overlap_threshold_policy={"replay_volumetric_iou_tolerance": 0.005},
        visual_scores=visual_scores,
    )


def build_route_b_target_fidelity_record(
    *,
    request: ArchitectRequest,
    provider_id: str,
    target_identifier: str,
    unscaled_bounds_ldu: Tuple[int, int, int, int, int, int],
    scale_applied: float,
    hollow_shell_enabled: bool,
    v_shifted: np.ndarray,
    faces: np.ndarray,
    occ_5x5x6: np.ndarray,
    shift_xy: Tuple[int, int],
    delivered_mpd_text: str,
    visual_scores: VisualCritiqueScores,
) -> TargetFidelityRecord:
    mpd_sha = hashlib.sha256(delivered_mpd_text.encode("utf-8")).hexdigest()
    transformed_sha = compute_target_mesh_and_voxel_sha256(v_shifted, faces, occ_5x5x6)
    if abs(scale_applied - 1.0) > 1e-3:
        t_src = (
            TransformationSource.USER_ACCEPTED_PRESET
            if request.scale_preset != "AUTO"
            else TransformationSource.AUTOMATIC_ENVELOPE_DOWNSCALE
        )
    elif hollow_shell_enabled:
        t_src = TransformationSource.AUTOMATIC_HOLLOW_SHELL_FALLBACK
    else:
        t_src = TransformationSource.AS_REQUESTED

    return TargetFidelityRecord(
        fidelity_mode=TargetFidelityMode.RECORDED_MEDIA_CONDITIONED,
        delivered_mpd_sha256=mpd_sha,
        target_identifier=target_identifier,
        coordinate_convention=make_ldu_coordinate_convention(shift_xy, 0),
        caller_target_spec={
            "evidence_disclosure": "Recorded at build time (source media not bundled)",
            "initial_unscaled_bounds_ldu": [int(x) for x in unscaled_bounds_ldu],
            "provider_id": provider_id,
            "requested_scale_preset": str(request.scale_preset),
            "source_media_bundled": False,
        },
        winning_candidate_transformation={
            "hollow_shell_enabled": bool(hollow_shell_enabled),
            "scale_xy": round(float(scale_applied), 6),
            "scale_z": round(float(scale_applied), 6),
            "transformation_source": t_src.value,
            "transformed_target_sha256": transformed_sha,
        },
        replay_recipe_dsl_json=None,
        overlap_threshold_policy={},
        visual_scores=visual_scores,
    )


def build_not_applicable_target_fidelity_record(
    *,
    edit_kind_label: str,
    delivered_mpd_text: str,
    visual_scores: VisualCritiqueScores,
) -> TargetFidelityRecord:
    mpd_sha = hashlib.sha256(delivered_mpd_text.encode("utf-8")).hexdigest()
    return TargetFidelityRecord(
        fidelity_mode=TargetFidelityMode.NOT_APPLICABLE,
        delivered_mpd_sha256=mpd_sha,
        target_identifier=f"imported_edit:{edit_kind_label}",
        coordinate_convention=make_ldu_coordinate_convention((0, 0), 0),
        caller_target_spec={"reason": "Transactional imported LDraw scene edit without standalone target mesh."},
        winning_candidate_transformation={"transformation_source": TransformationSource.NOT_APPLICABLE.value},
        replay_recipe_dsl_json=None,
        overlap_threshold_policy={},
        visual_scores=visual_scores,
    )


def finalize_target_fidelity_record_for_mpd(
    record: Optional[TargetFidelityRecord],
    *,
    delivered_mpd_text: str,
    visual_scores: VisualCritiqueScores,
    target_identifier: Optional[str] = None,
) -> Optional[TargetFidelityRecord]:
    if record is None:
        return None
    upd: Dict[str, Any] = {
        "delivered_mpd_sha256": hashlib.sha256(delivered_mpd_text.encode("utf-8")).hexdigest(),
        "visual_scores": visual_scores,
    }
    if target_identifier:
        upd["target_identifier"] = target_identifier
    return record.model_copy(update=upd)


def verify_target_fidelity_record_replay(
    *,
    record: TargetFidelityRecord,
    mpd_text: str,
    assembly: Any,
    cert_profile: CertificationProfile,
    intent_interpretation: Optional[IntentInterpretation] = None,
) -> List[str]:
    """
    Independently verify `record` against `mpd_text` and reconstructed `assembly` (`Phase Y3.1–Y3.2`):
      1. Cryptographically verifies `record.delivered_mpd_sha256 == sha256(mpd_text)`.
      2. Enforces route-specific required `fidelity_mode`.
      3. When `fidelity_mode == REPLAYABLE_PROCEDURAL_DSL`, recompiles `replay_recipe_dsl_json` under
         `(scale_xy, scale_z)`, verifies `origin_shift_xy_ldu`, `ground_plane_z_ldu`, and
         `transformed_target_sha256`, and recomputes `5x5x6 LDU` volumetric IoU (`<= 0.005` tolerance).
    """
    reasons: List[str] = []
    actual_mpd_sha = hashlib.sha256(mpd_text.encode("utf-8")).hexdigest()
    if record.delivered_mpd_sha256 != actual_mpd_sha:
        reasons.append(
            f"TARGET_FIDELITY_MPD_SHA256_MISMATCH: expected={record.delivered_mpd_sha256} actual={actual_mpd_sha}"
        )

    if intent_interpretation is not None:
        ms = intent_interpretation.match_status
        if ms in (
            IntentMatchStatus.EXACT_ARCHETYPE_MATCH,
            IntentMatchStatus.SYNONYM_ARCHETYPE_MATCH,
            IntentMatchStatus.EXPLICIT_ARCHETYPE_OVERRIDE,
        ) and cert_profile != CertificationProfile.CERT_IMPORTED_EDIT_STATIC:
            if record.fidelity_mode != TargetFidelityMode.REPLAYABLE_PROCEDURAL_DSL:
                reasons.append(
                    f"TARGET_FIDELITY_MODE_MISMATCH: Route A build requires REPLAYABLE_PROCEDURAL_DSL, got {record.fidelity_mode.value}"
                )
        elif ms in (IntentMatchStatus.CONDITIONED_MEDIA_INPUT, IntentMatchStatus.ORGANIC_CONCEPT_ANCHOR):
            if record.fidelity_mode != TargetFidelityMode.RECORDED_MEDIA_CONDITIONED:
                reasons.append(
                    f"TARGET_FIDELITY_MODE_MISMATCH: Route B build requires RECORDED_MEDIA_CONDITIONED, got {record.fidelity_mode.value}"
                )

    if cert_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC:
        if record.fidelity_mode not in (
            TargetFidelityMode.NOT_APPLICABLE,
            TargetFidelityMode.REPLAYABLE_PROCEDURAL_DSL,
        ):
            reasons.append(
                f"TARGET_FIDELITY_MODE_MISMATCH: CERT_IMPORTED_EDIT_STATIC requires NOT_APPLICABLE or REPLAYABLE_PROCEDURAL_DSL, got {record.fidelity_mode.value}"
            )

    if record.fidelity_mode == TargetFidelityMode.RECORDED_MEDIA_CONDITIONED:
        tx_sha = str(record.winning_candidate_transformation.get("transformed_target_sha256") or "")
        if len(tx_sha) != 64:
            reasons.append("TARGET_FIDELITY_MISSING_DIGEST: RECORDED_MEDIA_CONDITIONED missing transformed_target_sha256")
        return reasons

    if record.fidelity_mode == TargetFidelityMode.NOT_APPLICABLE:
        return reasons

    # REPLAYABLE_PROCEDURAL_DSL offline replay
    if not record.replay_recipe_dsl_json:
        reasons.append("TARGET_FIDELITY_MISSING_RECIPE: REPLAYABLE_PROCEDURAL_DSL requires replay_recipe_dsl_json")
        return reasons

    try:
        base_dsl = BrickSceneDSL.model_validate_json(record.replay_recipe_dsl_json)
        tx = record.winning_candidate_transformation
        scale_xy = float(tx["scale_xy"])
        scale_z = float(tx["scale_z"])
        scaled_dsl = (
            base_dsl
            if (abs(scale_xy - 1.0) < 1e-3 and abs(scale_z - 1.0) < 1e-3)
            else base_dsl.rescale_quantized(scale_xy, scale_z)
        )
        comp = compile_brick_scene_dsl(scaled_dsl)
        adap_rep, _, v_shifted_rep, _, shift_rep = build_exact_ldu_adaptive_target(
            comp.merged_verts_ldu,
            comp.merged_faces,
            clearance_boxes=comp.target_bundle.clearance_exclusions_ldu,
        )
    except Exception as exc:
        reasons.append(f"TARGET_FIDELITY_REPLAY_COMPILE_ERROR: {type(exc).__name__}: {exc}")
        return reasons

    cc = record.coordinate_convention
    rec_shift = cc.get("origin_shift_xy_ldu")
    if (
        not isinstance(rec_shift, list)
        or len(rec_shift) != 2
        or [int(rec_shift[0]), int(rec_shift[1])] != [int(shift_rep[0]), int(shift_rep[1])]
    ):
        reasons.append(
            f"TARGET_FIDELITY_ORIGIN_SHIFT_MISMATCH: recorded={rec_shift!r} != replayed={[int(shift_rep[0]), int(shift_rep[1])]}"
        )

    rec_gz = cc.get("ground_plane_z_ldu")
    if rec_gz is None or int(rec_gz) != 0:
        reasons.append(f"TARGET_FIDELITY_GROUND_DATUM_MISMATCH: expected ground_plane_z_ldu=0, got {rec_gz!r}")

    if cc.get("units") != "LDU" or cc.get("voxel_grid_ldu") != [5, 5, 6]:
        reasons.append(f"TARGET_FIDELITY_COORDINATE_CONVENTION_INVALID: {cc!r}")

    replayed_sha = compute_target_mesh_and_voxel_sha256(v_shifted_rep, comp.merged_faces, adap_rep.occ_5x5x6)
    expected_tx_sha = str(record.winning_candidate_transformation.get("transformed_target_sha256") or "")
    if replayed_sha != expected_tx_sha:
        reasons.append(
            f"TARGET_FIDELITY_DIGEST_MISMATCH: expected={expected_tx_sha} replayed={replayed_sha}"
        )

    extra_dx = int(rec_shift[0]) - int(shift_rep[0]) if (isinstance(rec_shift, list) and len(rec_shift) == 2) else 0
    extra_dy = int(rec_shift[1]) - int(shift_rep[1]) if (isinstance(rec_shift, list) and len(rec_shift) == 2) else 0
    replayed_vol_iou = compute_voxel_5x5x6_volumetric_iou(
        assembly,
        adap_rep.occ_5x5x6,
        extra_shift_xy_ldu=(extra_dx, extra_dy),
        ground_plane_z_ldu=int(rec_gz) if isinstance(rec_gz, int) else 0,
    )
    reported_vol_iou = record.visual_scores.target_volumetric_iou
    tol = float(record.overlap_threshold_policy.get("replay_volumetric_iou_tolerance", 0.005))
    if reported_vol_iou is None:
        reasons.append("TARGET_FIDELITY_MISSING_VOLUMETRIC_IOU: target_volumetric_iou is None on REPLAYABLE_PROCEDURAL_DSL")
    elif abs(float(replayed_vol_iou) - float(reported_vol_iou)) > tol:
        reasons.append(
            f"TARGET_FIDELITY_VOLUMETRIC_IOU_DISCREPANCY: reported={reported_vol_iou:.4f} "
            f"replayed={replayed_vol_iou:.4f} (tolerance={tol:.4f})"
        )

    return reasons
