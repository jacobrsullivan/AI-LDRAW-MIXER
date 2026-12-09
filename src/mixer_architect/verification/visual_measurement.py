"""
Explicit Visual Measurement Availability & Per-Family Provenance (`verification/visual_measurement.py`, `Phase Y2`).

Eliminates synthetic `0.85` fallback scores on rendering/measurement exceptions (`ARCH-02` & `Appendix A Y2`):
  - Separates 3D target-mesh overlap (`procedural_csg_5x5x6` / `conditioned_mesh_5x5x6`),
    2D target-mesh unlit reprojection (`mode2_dat_mesh` / `mode2_box_fallback`),
    2D source-photo reprojection (`camera_registered_split_view`), and advisory VLM critique.
  - Distinguishes `MEASURED` `0.0` (a real zero overlap observation) from `UNAVAILABLE` (`None` with
    exact `target_reprojection_failure_reason`) and `NOT_APPLICABLE` (`None`).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Tuple
import numpy as np

from mixer_architect.contracts import (
    MeasurementAvailability,
    VlmCritiqueStatus,
    VisualCritiqueScores,
)
from mixer_architect.verification.dual_renderer import (
    evaluate_measurement_reprojection,
    get_assembly_geometry_provenance,
    render_mesh_measurement_view,
)


def measure_route_a_candidate_visuals(
    *,
    assembly: Any,
    v_shifted: np.ndarray,
    faces: np.ndarray,
    vertex_srgb: np.ndarray,
    target_volumetric_iou: Optional[float],
    exterior_crust_iou: Optional[float],
    kernel_mean_delta_e00: Optional[float],
    render_fn: Callable[..., Tuple[np.ndarray, np.ndarray, Tuple[Any, ...]]] = render_mesh_measurement_view,
    eval_fn: Callable[..., Any] = evaluate_measurement_reprojection,
) -> VisualCritiqueScores:
    """
    Measure `Route A` 3D overlap and Mode 2 2D target reprojection without synthetic `0.85` defaults.
    If `render_fn` or `eval_fn` raises an exception, sets `target_reprojection_status = UNAVAILABLE`
    and leaves `silhouette_iou_2d = None` so failed measurements never gain a ranking advantage!
    """
    has_3d = target_volumetric_iou is not None or exterior_crust_iou is not None
    vol_val = round(float(target_volumetric_iou), 4) if target_volumetric_iou is not None else None
    crust_val = round(float(exterior_crust_iou), 4) if exterior_crust_iou is not None else None

    try:
        geom_prov = get_assembly_geometry_provenance(assembly)
        src_tag = (
            "mode2_dat_mesh_reprojection"
            if float(geom_prov.get("dat_coverage_ratio", 0.0)) >= 0.999
            else "mode2_partial_or_box_reprojection"
        )
        ref_rgb, ref_msk, framing = render_fn(
            v_shifted, faces, vertex_srgb, 180.0, 15.0, width=160, height=160
        )
        m2_res = eval_fn(
            assembly, ref_rgb, ref_msk, azimuth_deg=180.0, elevation_deg=15.0, framing=framing
        )
        sil_iou = round(float(m2_res.silhouette_iou_2d), 4)
        sil_prec = round(float(m2_res.silhouette_precision_2d), 4)
        sil_rec = round(float(m2_res.silhouette_recall_2d), 4)
        de00 = (
            round(float(kernel_mean_delta_e00), 4)
            if (kernel_mean_delta_e00 is not None and float(kernel_mean_delta_e00) > 0.0)
            else round(float(m2_res.visible_pixel_mean_delta_e00), 4)
        )
        return VisualCritiqueScores(
            mesh_overlap_status=MeasurementAvailability.MEASURED if has_3d else MeasurementAvailability.UNAVAILABLE,
            mesh_overlap_source="procedural_csg_5x5x6" if has_3d else None,
            target_volumetric_iou=vol_val,
            exterior_crust_iou=crust_val,
            target_reprojection_status=MeasurementAvailability.MEASURED,
            target_reprojection_source=src_tag,
            target_reprojection_failure_reason=None,
            silhouette_iou_2d=sil_iou,
            silhouette_precision_2d=sil_prec,
            silhouette_recall_2d=sil_rec,
            visible_pixel_mean_delta_e00=de00,
            source_photo_status=MeasurementAvailability.NOT_APPLICABLE,
            vlm_status=VlmCritiqueStatus.NOT_RUN,
            vlm_evaluated=False,
            vqa_advisory_score=None,
        )
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        de_fallback = (
            round(float(kernel_mean_delta_e00), 4)
            if (kernel_mean_delta_e00 is not None and float(kernel_mean_delta_e00) > 0.0)
            else None
        )
        return VisualCritiqueScores(
            mesh_overlap_status=MeasurementAvailability.MEASURED if has_3d else MeasurementAvailability.UNAVAILABLE,
            mesh_overlap_source="procedural_csg_5x5x6" if has_3d else None,
            target_volumetric_iou=vol_val,
            exterior_crust_iou=crust_val,
            target_reprojection_status=MeasurementAvailability.UNAVAILABLE,
            target_reprojection_source=None,
            target_reprojection_failure_reason=err_msg,
            silhouette_iou_2d=None,
            silhouette_precision_2d=None,
            silhouette_recall_2d=None,
            visible_pixel_mean_delta_e00=de_fallback,
            source_photo_status=MeasurementAvailability.NOT_APPLICABLE,
            vlm_status=VlmCritiqueStatus.NOT_RUN,
            vlm_evaluated=False,
            vqa_advisory_score=None,
        )
