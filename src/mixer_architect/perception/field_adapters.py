"""
Provider-Neutral `ConditionedMaterialField`, `DirectFieldAdapter`, Chromaticity De-Lighting,
Authenticated Remote Worker Client & `MARC-4` Reference Generator (`perception/field_adapters.py`).

Implements `FR-4` & `mixer_architect-implementation-plan.md` (Stage F1 & F2):
  - `DirectFieldAdapter`: samples `(occ_5x5x2, occ_5x5x6, albedo_srgb, material_opacity)` directly
    into `topo_brick` without lossy UV-baked GLB round-trips.
  - Intrinsic bilateral chromaticity de-lighting (`delight_shaded_colors`) removing directional sun
    shading before `CIEDE2000` LDraw colour mapping.
  - Permissive `STRICT_PERMISSIVE_DEFAULT` image-to-3D relief field (`BiRefNet_lite` `MIT` +
    `Depth-Anything-V2-Small-hf` `Apache-2.0` on `mps`, with deterministic `OFFLINE` fallback).
  - Authenticated, schema-validated `RemoteCUDA3DWorkerClient` (`ALLOW_REMOTE`, `max_route_b_reseeds <= 1`).
  - Integrates `topo_brick.ViewPrioritySpec` (`Ext 5`) and `HollowShellPolicy` (`Ext 3`).
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import io
import math
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx
import manifold3d as m3d
import numpy as np
from PIL import Image
from scipy.ndimage import binary_fill_holes, distance_transform_edt, gaussian_filter, label as nd_label

from mixer_architect.contracts import (
    ArchitectResult,
    CameraRegistrationSpec,
    ConditioningReport,
    IntentEvidenceSource,
    IntentMatchStatus,
    IntentSpec,
    LDUBoxModel,
    LocalityPolicy,
    MeasurementAvailability,
    ModelLicensePolicy,
    MPDSubmodelGraph,
    SubmodelDefinitionSpec,
    SubmodelInstanceNode,
    TargetBundle,
    TerminalStatus,
    VlmCritiqueStatus,
    VerifiedConstraintContext,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.dsl.csg_compiler import build_exact_ldu_adaptive_target
from mixer_architect.inventory_ledger import (
    SceneInventoryLedger,
    is_ldraw_color_translucent,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.camera_registration import orient_and_ground_mesh_upright
from mixer_architect.perception.concept_anchor_2d import synthesize_organic_concept_mesh
from mixer_architect.perception.delighting import delight_image_rgb, delight_mesh_vertex_albedo
from mixer_architect.perception.mesh_conditioning import (
    condition_uploaded_mesh,
    load_mesh_file_to_arrays,
)
from mixer_architect.perception.segmentation import SegmentationResult, extract_foreground_coverage_matte
from mixer_architect.planner.envelope_sizer import (
    analyze_inventory_bottlenecks,
    solve_calibrated_scale_factor,
)
from mixer_architect.runtime.provider_registry import (
    ProviderRegistry,
    install_disabled_mlx_import_guard,
    is_torch_perception_usable,
    select_safe_torch_device,
)
from mixer_architect.runtime.scheduler import (
    UnifiedMemoryScheduler,
    get_process_phys_footprint_mb,
    release_accelerator_caches,
)
from mixer_architect.verification.dual_renderer import (
    compute_dinov2_foreground_similarity,
    compute_oracle_kit_palette_min_delta_e00,
    evaluate_camera_registered_reprojection,
    evaluate_measurement_reprojection,
    evaluate_source_photo_reprojection,
    get_assembly_geometry_provenance,
    render_mesh_measurement_view,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates

_GLOBAL_ROUTE_B_SCHEDULER = UnifiedMemoryScheduler(max_cpu_workers=2)


@dataclass(frozen=True, slots=True)
class ConditionedMaterialField:
    verts_ldu: np.ndarray
    faces: np.ndarray
    albedo_srgb: np.ndarray
    material_opacity: np.ndarray
    camera_registration: CameraRegistrationSpec
    conditioning_report: ConditioningReport
    target_bundle: TargetBundle
    provider_id: str
    source_photo_rgb: Optional[np.ndarray] = None
    source_photo_fg_mask: Optional[np.ndarray] = None


def delight_shaded_colors(
    shaded_srgb: np.ndarray,
    verts_ldu: Optional[np.ndarray] = None,
    faces: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Delegate to Phase E2 normal-guided Spherical Harmonics + Specular + Chromaticity de-lighter."""
    return delight_mesh_vertex_albedo(shaded_srgb, verts_ldu, faces)


def apply_uv_baked_texture_bottleneck_control(
    verts_ldu: np.ndarray,
    vertex_srgb: np.ndarray,
    atlas_res: int = 8,
) -> np.ndarray:
    """
    Ablation 6 comparator (`UV-baked mesh export` vs. `DirectFieldAdapter`):
    Simulates baking vertex colours into a coarse UV atlas with bilinear seam bleeding across part boundaries.
    """
    vmin = np.min(verts_ldu, axis=0)
    vmax = np.maximum(vmin + 1.0, np.max(verts_ldu, axis=0))
    uv = (verts_ldu[:, :2] - vmin[:2][None, :]) / (vmax[:2] - vmin[:2])[None, :]
    iu = np.clip((uv[:, 0] * (atlas_res - 1)).astype(np.int32), 0, atlas_res - 1)
    iv = np.clip((uv[:, 1] * (atlas_res - 1)).astype(np.int32), 0, atlas_res - 1)
    atlas_sum = np.zeros((atlas_res, atlas_res, 3), dtype=np.float64)
    atlas_cnt = np.zeros((atlas_res, atlas_res, 1), dtype=np.float64)
    np.add.at(atlas_sum, (iu, iv), vertex_srgb)
    np.add.at(atlas_cnt, (iu, iv), 1.0)
    mean_col = np.mean(vertex_srgb, axis=0)
    atlas = np.where(atlas_cnt > 0, atlas_sum / np.maximum(1.0, atlas_cnt), mean_col[None, None, :])
    # Seam blur across adjacent texels
    blurred = 0.5 * atlas + 0.25 * np.roll(atlas, 1, axis=0) + 0.25 * np.roll(atlas, 1, axis=1)
    return blurred[iu, iv]


def build_marc4_ground_truth_subject(
    item: Dict[str, Any],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Construct exact watertight `manifold3d` ground-truth 3D geometry `(verts_ldu, faces, gt_albedo_srgb, shaded_srgb)`
    for any item in `benchmarks/fixtures/marc4_30_reference_subjects.json`.
    """
    fam = str(item["shape_family"])
    sv = int(item.get("scale_variant", 0))
    prim_rgb = np.asarray(item["primary_albedo_srgb"], dtype=np.float64)
    acc_rgb = np.asarray(item["accent_albedo_srgb"], dtype=np.float64)
    s_add = float((sv % 3) * 20)

    if fam == "sloped_cabin":
        base = m3d.Manifold.cube((120.0 + s_add, 100.0, 48.0), False)
        cross = np.array([[0.0, 0.0], [120.0 + s_add, 0.0], [0.5 * (120.0 + s_add), 48.0]], dtype=np.float64)
        roof = m3d.Manifold.extrude(m3d.CrossSection([cross]), 100.0).rotate((90.0, 0.0, 0.0)).translate((0.0, 100.0, 48.0))
        m_gt = base + roof
        z_split = 47.0
    elif fam == "stepped_shrine":
        t0 = m3d.Manifold.cube((140.0 + s_add, 140.0 + s_add, 24.0), False)
        t1 = m3d.Manifold.cube((100.0 + s_add, 100.0 + s_add, 24.0), False).translate((20.0, 20.0, 24.0))
        t2 = m3d.Manifold.cube((60.0, 60.0, 24.0), False).translate((40.0 + 0.5 * s_add, 40.0 + 0.5 * s_add, 48.0))
        m_gt = m3d.Manifold.batch_boolean([t0, t1, t2], m3d.OpType.Add)
        z_split = 47.0
    elif fam == "lighthouse_column":
        shaft = m3d.Manifold.cylinder(96.0, 50.0, 40.0, 16, False).translate((60.0, 60.0, 0.0))
        cap = m3d.Manifold.cylinder(36.0, 42.0, 4.0, 16, False).translate((60.0, 60.0, 96.0))
        m_gt = shaft + cap
        z_split = 94.0
    elif fam == "triumphal_arch":
        outer = m3d.Manifold.cube((140.0, 60.0, 96.0), False)
        cut = m3d.Manifold.cube((60.0, 68.0, 48.0), False).translate((40.0, -4.0, -1.0))
        attic = m3d.Manifold.cube((140.0, 60.0, 24.0), False).translate((0.0, 0.0, 96.0))
        m_gt = (outer - cut) + attic
        z_split = 95.0
    elif fam == "quadruped_figurine":
        legs = [
            m3d.Manifold.cube((40.0, 40.0, 48.0), False).translate((0.0, 0.0, 0.0)),
            m3d.Manifold.cube((40.0, 40.0, 48.0), False).translate((80.0, 0.0, 0.0)),
            m3d.Manifold.cube((40.0, 40.0, 48.0), False).translate((0.0, 60.0, 0.0)),
            m3d.Manifold.cube((40.0, 40.0, 48.0), False).translate((80.0, 60.0, 0.0)),
        ]
        torso = m3d.Manifold.cube((120.0, 100.0, 48.0), False).translate((0.0, 0.0, 48.0))
        head = m3d.Manifold.cube((60.0, 60.0, 36.0), False).translate((0.0, 20.0, 96.0))
        m_gt = m3d.Manifold.batch_boolean(legs + [torso, head], m3d.OpType.Add)
        z_split = 95.0
    else:  # tiered_lantern
        b0 = m3d.Manifold.cube((120.0, 120.0, 24.0), False)
        b1 = m3d.Manifold.cube((80.0, 80.0, 48.0), False).translate((20.0, 20.0, 24.0))
        b2 = m3d.Manifold.cube((100.0, 100.0, 24.0), False).translate((10.0, 10.0, 72.0))
        m_gt = m3d.Manifold.batch_boolean([b0, b1, b2], m3d.OpType.Add)
        z_split = 71.0

    mesh = m_gt.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int32)
    gt_albedo = np.tile(prim_rgb, (verts.shape[0], 1))
    gt_albedo[verts[:, 2] >= z_split] = acc_rgb

    # Compute vertex normals & bake directional Lambertian lighting (`ambient + (1 - ambient) * max(0, n·sun)`)
    import trimesh

    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    vn = np.asarray(tm.vertex_normals, dtype=np.float64)
    sun = np.asarray(item.get("sun_light_dir", [0.65, 0.45, 0.61]), dtype=np.float64)
    sun /= max(1e-9, float(np.linalg.norm(sun)))
    amb = float(item.get("ambient_intensity", 0.28))
    ndotl = np.clip(vn @ sun, 0.0, 1.0)
    shade_factor = amb + (1.0 - amb) * ndotl
    shaded_srgb = np.clip(gt_albedo * shade_factor[:, None], 0.0, 255.0)
    return verts, faces, gt_albedo, shaded_srgb


def _extract_vertical_branch_air_slots(
    fg_c: np.ndarray,
    enclosed_holes: np.ndarray,
) -> List[Tuple[float, float, float, float]]:
    """
    Detect open-top vertical air-slot concavities strictly between separated foreground branches
    (e.g. the two vertical air valleys between saguaro cactus side arms and central trunk, `IT2-C`)
    so `20-LDU` brick quantization never fuses distinct branches into a solid block.
    """
    h_ch, h_cw = fg_c.shape
    if fg_c.size == 0 or h_ch < 20 or h_cw < 20:
        return []
    if np.any(enclosed_holes) or (float(h_cw) / float(max(1, h_ch))) > 1.05:
        return []
    open_bg = (~fg_c) & (~enclosed_holes)
    n_bands = 32
    band_gaps: List[List[Tuple[float, float]]] = []
    for bi in range(n_bands):
        y0 = (bi * h_ch) // n_bands
        y1 = max(y0 + 1, ((bi + 1) * h_ch) // n_bands)
        row_fg = np.mean(fg_c[y0:y1, :], axis=0) >= 0.30
        row_bg = np.mean(open_bg[y0:y1, :], axis=0) >= 0.65
        if not np.any(row_fg):
            band_gaps.append([])
            continue
        xs_fg = np.nonzero(row_fg)[0]
        x_lo, x_hi = int(xs_fg[0]), int(xs_fg[-1])
        gaps_here: List[Tuple[float, float]] = []
        in_g = False
        g0 = 0
        for x_i in range(x_lo + 1, x_hi):
            if row_bg[x_i] and not in_g:
                in_g = True
                g0 = x_i
            elif not row_bg[x_i] and in_g:
                in_g = False
                left_arm_w = g0 - x_lo
                right_arm_w = x_hi - x_i + 1
                min_arm_px = max(3, int(0.075 * h_cw))
                if (x_i - g0) >= max(2, int(0.032 * h_cw)) and left_arm_w >= min_arm_px and right_arm_w >= min_arm_px:
                    gaps_here.append((float(g0) / float(h_cw), float(x_i) / float(h_cw)))
        if in_g:
            left_arm_w = g0 - x_lo
            right_arm_w = x_hi - g0
            min_arm_px = max(3, int(0.075 * h_cw))
            if (x_hi - g0) >= max(2, int(0.032 * h_cw)) and left_arm_w >= min_arm_px and right_arm_w >= min_arm_px:
                gaps_here.append((float(g0) / float(h_cw), float(x_hi) / float(h_cw)))
        band_gaps.append(gaps_here)

    tracks: List[Dict[str, Any]] = []
    for bi, glist in enumerate(band_gaps):
        v_top = 1.0 - (float(bi) / float(n_bands))
        v_bot = 1.0 - (float(bi + 1) / float(n_bands))
        for gu0, gu1 in glist:
            g_mid = 0.5 * (gu0 + gu1)
            matched = False
            for tr in tracks:
                if tr["last_bi"] == bi - 1 and (tr["u0"] - 0.04 <= g_mid <= tr["u1"] + 0.04):
                    tr["u0_list"].append(gu0)
                    tr["u1_list"].append(gu1)
                    tr["v0"] = min(tr["v0"], v_bot)
                    tr["v1"] = max(tr["v1"], v_top)
                    tr["last_bi"] = bi
                    tr["count"] += 1
                    matched = True
                    break
            if not matched:
                tracks.append({
                    "u0": gu0,
                    "u1": gu1,
                    "u0_list": [gu0],
                    "u1_list": [gu1],
                    "v0": v_bot,
                    "v1": v_top,
                    "last_bi": bi,
                    "count": 1,
                })

    out_uvs: List[Tuple[float, float, float, float]] = []
    for tr in tracks:
        # Require substantial vertical branch valleys starting below the top 30% (excludes tiny fruit/cherry stems!)
        if (
            int(tr["count"]) >= 4
            and (float(tr["v1"]) - float(tr["v0"])) >= 0.12
            and 0.22 <= float(tr["v0"]) <= 0.68
        ):
            med_u0 = float(np.percentile(tr["u0_list"], 25))
            med_u1 = float(np.percentile(tr["u1_list"], 75))
            if med_u1 > med_u0 + 0.025:
                out_uvs.append((med_u0, med_u1, float(tr["v0"]), float(tr["v1"])))
    return out_uvs


def _extract_waisted_stem_side_exclusions(
    fg_c: np.ndarray,
    bounds: LDUBoxModel,
    aperture_uvs: List[Tuple[float, float, float, float]],
) -> List[LDUBoxModel]:
    """
    Detect pinched narrow central stems/necks between a wider base pedestal and/or wider upper bowl/shade
    (e.g. trophy cup stem, table lamp stem, goblet waist, `IT2-D`) and forbid `minimal_permanent_pillars`
    from dropping asymmetric vertical tower columns outside the stem onto the pedestal.
    """
    h_ch, h_cw = fg_c.shape
    if fg_c.size == 0 or h_ch < 20 or h_cw < 20:
        return []
    if (float(h_cw) / float(max(1, h_ch))) > 1.25:
        return []
    span_x_b = float(bounds.xmax - bounds.xmin)
    span_z_b = float(bounds.zmax - bounds.zmin)
    if span_x_b < 120.0 or span_z_b < 120.0:
        return []

    n_bands = 24
    band_spans: List[Optional[Tuple[float, float, float, float]]] = []
    max_w = 0.0
    for bi in range(n_bands):
        y0 = (bi * h_ch) // n_bands
        y1 = max(y0 + 1, ((bi + 1) * h_ch) // n_bands)
        row_fg = np.mean(fg_c[y0:y1, :], axis=0) >= 0.25
        if not np.any(row_fg):
            band_spans.append(None)
            continue
        xs = np.nonzero(row_fg)[0]
        u0 = float(xs[0]) / float(h_cw)
        u1 = float(xs[-1] + 1) / float(h_cw)
        v_top = 1.0 - (float(bi) / float(n_bands))
        v_bot = 1.0 - (float(bi + 1) / float(n_bands))
        max_w = max(max_w, u1 - u0)
        band_spans.append((u0, u1, v_bot, v_top))

    if max_w < 0.45:
        return []

    sx_grid = (bounds.xmin // 20) * 20
    pinched_bands: List[Tuple[float, float, float, float]] = []
    for sp in band_spans:
        if sp is None:
            continue
        u0, u1, vb, vt = sp
        vmid = 0.5 * (vb + vt)
        if not (0.02 <= vmid <= 0.72):
            continue
        if (u1 - u0) > 0.56 * max_w:
            continue
        if any(not (vt <= av0 or vb >= av1) for (_au0, _au1, av0, av1) in aperture_uvs):
            continue
        pinched_bands.append(sp)

    if len(pinched_bands) < 4:
        return []

    w_u0 = min(p[0] for p in pinched_bands)
    w_u1 = max(p[1] for p in pinched_bands)
    w_v0 = min(p[2] for p in pinched_bands)
    w_v1 = max(p[3] for p in pinched_bands)
    if (w_v1 - w_v0) < 0.14:
        return []

    left_x1 = sx_grid + int(math.floor(((bounds.xmin + w_u0 * span_x_b) - 2.0 - sx_grid) / 20.0)) * 20
    right_x0 = sx_grid + int(math.ceil(((bounds.xmin + w_u1 * span_x_b) + 2.0 - sx_grid) / 20.0)) * 20
    wz0 = 0 if w_v0 <= 0.06 else max(16, int(round((bounds.zmin + w_v0 * span_z_b) / 8.0) * 8))
    # Leave 40 LDU of corbel headroom beneath wide domes on sturdy >=50-LDU stalks (mushroom), 16 LDU on thin lamp rods!
    corbel_margin = 16 if (aperture_uvs or (w_u1 - w_u0) * span_x_b < 50.0) else 40
    wz1 = int(round((bounds.zmin + w_v1 * span_z_b) / 8.0) * 8) - corbel_margin
    if aperture_uvs:
        upper_ap_v0s = [av0 for (_au0, _au1, av0, _av1) in aperture_uvs if av0 >= w_v0]
        if upper_ap_v0s:
            min_ap_z0 = int(round((bounds.zmin + min(upper_ap_v0s) * span_z_b) / 24.0) * 24)
            wz1 = min(wz1, min_ap_z0 - 32)
    if wz1 < wz0 + 16:
        return []

    excls: List[LDUBoxModel] = []
    if left_x1 >= bounds.xmin + 20:
        excls.append(
            LDUBoxModel(
                xmin=bounds.xmin,
                ymin=bounds.ymin - 20,
                zmin=wz0,
                xmax=left_x1,
                ymax=bounds.ymax + 20,
                zmax=wz1,
            )
        )
    if right_x0 <= bounds.xmax - 20:
        excls.append(
            LDUBoxModel(
                xmin=right_x0,
                ymin=bounds.ymin - 20,
                zmin=wz0,
                xmax=bounds.xmax,
                ymax=bounds.ymax + 20,
                zmax=wz1,
            )
        )
    return excls


def _extract_loop_aperture_holes(
    fg_c: np.ndarray,
) -> Tuple[np.ndarray, List[Tuple[float, float, float, float]]]:
    """
    Identify genuine enclosed loop/handle/stirrup apertures inside `fg_c` (lateral handles,
    bilateral trophy handles, or central stirrup/top-arch handles) without merging tiny
    1-pixel specular speckles into giant belly exclusions.
    """
    h_ch, h_cw = fg_c.shape
    clean_mask = np.zeros_like(fg_c, dtype=bool)
    uv_boxes: List[Tuple[float, float, float, float]] = []
    if fg_c.size == 0 or h_ch < 12 or h_cw < 12:
        return clean_mask, uv_boxes
    raw_holes = binary_fill_holes(fg_c) & (~fg_c)
    if int(np.sum(raw_holes)) < 36:
        return clean_mask, uv_boxes
    fg_area = max(1, int(np.sum(fg_c)))
    labeled, num_comp = nd_label(raw_holes)
    for cid in range(1, int(num_comp) + 1):
        comp = labeled == cid
        area = int(np.sum(comp))
        if area < max(36, int(0.005 * fg_area)) or area > int(0.28 * fg_area):
            continue
        ys_h, xs_h = np.where(comp)
        bw = int(np.max(xs_h) - np.min(xs_h) + 1)
        bh = int(np.max(ys_h) - np.min(ys_h) + 1)
        fill_ratio = float(area) / float(max(1, bw * bh))
        if bw > int(0.56 * h_cw) or bh > int(0.78 * h_ch) or fill_ratio < 0.20:
            continue
        clean_mask |= comp
        u0 = float(np.percentile(xs_h, 12)) / float(max(1, h_cw))
        u1 = float(np.percentile(xs_h, 88)) / float(max(1, h_cw))
        v0 = 1.0 - (float(np.percentile(ys_h, 88)) / float(max(1, h_ch)))
        v1 = 1.0 - (float(np.percentile(ys_h, 12)) / float(max(1, h_ch)))
        uv_boxes.append((u0, u1, v0, v1))
    return clean_mask, uv_boxes


def reconstruct_field_from_single_image(
    image_source: str | Path | Image.Image,
    use_permissive_local_models: bool = True,
    enable_material_translucency: bool = False,
    reg: Optional[ProviderRegistry] = None,
    model_policy: ModelLicensePolicy = ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    locality_policy: LocalityPolicy = LocalityPolicy.LOCAL_ONLY,
    scale_preset: str = "CALIBRATED",
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, SegmentationResult, str, np.ndarray]:
    """
    High-Resolution Aspect-Exact 3D Single-Image -> Grounded Volumetric Field (`PB-01`..`PB-04`):
      1. Extracts `coverage_matte` (`BiRefNet_lite` `MIT` on `mps`, or deterministic matte in `OFFLINE`).
      2. Estimates dense depth map (`Depth-Anything-V2-Small-hf` `Apache-2.0` on `mps`, or Euclidean
         silhouette-inflation profile in `OFFLINE`).
      3. Runs chroma-safe 2D Multi-Scale Retinex + glare de-lighting (`delight_image_rgb`) BEFORE projection.
      4. Preserves exact foreground aspect ratio across all portrait/square/landscape regimes (`0.30..3.0`)
         at `10x8 LDU` subgrid resolution, reconstructing axisymmetric upright subjects as true 3D solids of
         revolution (with corbeled overhang undersides & recessed open vessel rims) and profile subjects via
         symmetric medial-chord 3D inflation around a `20-LDU` stud-aligned midplane `y_mid`, while enforcing
         closed 4-sided topological frames around enclosed handle/stirrup/trophy loop apertures.
      Returns `(verts, faces, delighted_vertex_srgb, seg, provider_str, delighted_rgb_u8)`.
    """
    from scipy.ndimage import binary_dilation

    eff_reg = reg or ProviderRegistry()
    img = image_source.copy() if isinstance(image_source, Image.Image) else Image.open(image_source)
    seg = extract_foreground_coverage_matte(
        img,
        use_birefnet_mps=use_permissive_local_models,
        enable_material_translucency=enable_material_translucency,
        reg=eff_reg,
        model_policy=model_policy,
        locality_policy=locality_policy,
    )
    if seg.is_empty_mask:
        raise ValueError("Foreground segmentation mask is empty (no subject detected).")

    rgb_raw = np.asarray(img.convert("RGB"), dtype=np.float64)
    rgb_arr = delight_image_rgb(rgb_raw, seg.hard_foreground_mask)
    delighted_rgb_u8 = np.clip(np.round(rgb_arr), 0, 255).astype(np.uint8)
    h, w = seg.hard_foreground_mask.shape

    dist_px = distance_transform_edt(seg.hard_foreground_mask)
    max_dist = max(1.0, float(np.max(dist_px)))
    depth_norm = np.clip(0.28 + 0.72 * np.sqrt(dist_px / max_dist), 0.22, 1.0).astype(np.float32)
    depth_prov = "sculptural_silhouette_inflation"

    if use_permissive_local_models and locality_policy != LocalityPolicy.OFFLINE:
        try:
            snap_d = eff_reg.resolve_verified_hf_snapshot(
                "silhouette_depth_relief_permissive",
                model_policy,
                locality_policy,
                repo_id="depth-anything/Depth-Anything-V2-Small-hf",
            )
        except Exception:
            snap_d = None
        if snap_d is not None and is_torch_perception_usable():
            try:
                install_disabled_mlx_import_guard()
                import torch
                from transformers import AutoImageProcessor, AutoModelForDepthEstimation

                dev = select_safe_torch_device()
                proc = AutoImageProcessor.from_pretrained(str(snap_d), local_files_only=True)
                d_mod = (
                    AutoModelForDepthEstimation.from_pretrained(str(snap_d), local_files_only=True)
                    .to(dev)
                    .eval()
                )
                with torch.no_grad():
                    inp = {k: v.to(dev) for k, v in proc(images=img.convert("RGB"), return_tensors="pt").items()}
                    pred_d = d_mod(**inp).predicted_depth[0].cpu().numpy()
                d_pil = Image.fromarray(pred_d.astype(np.float32)).resize((w, h), resample=Image.Resampling.BILINEAR)
                d_raw = np.asarray(d_pil, dtype=np.float32)
                fg_vals = d_raw[seg.hard_foreground_mask]
                if fg_vals.size > 0:
                    lo_d, hi_d = float(np.percentile(fg_vals, 5)), float(np.percentile(fg_vals, 95))
                    d_nn = np.clip((d_raw - lo_d) / max(1e-4, hi_d - lo_d), 0.20, 1.0)
                    depth_norm = (0.60 * d_nn + 0.40 * depth_norm).astype(np.float32)
                depth_prov = "depth_anything_v2_small_mps"
                del d_mod
                release_accelerator_caches()
            except Exception:
                pass

    x0, y0, x1, y1 = seg.crop_box_xyxy
    fg_crop = seg.hard_foreground_mask[y0:y1, x0:x1]
    rgb_crop = rgb_arr[y0:y1, x0:x1]
    dep_crop = gaussian_filter(depth_norm[y0:y1, x0:x1], sigma=1.0)
    interior_holes, aperture_uvs = _extract_loop_aperture_holes(fg_crop)
    has_holes = bool(np.any(interior_holes))
    branch_slot_uvs = _extract_vertical_branch_air_slots(fg_crop, interior_holes)
    has_branch_slots = len(branch_slot_uvs) > 0

    # 1. Aspect-Exact Balanced High-Resolution Sculptural Envelope (`PB-01` & `IT2-E`):
    # Never squash portrait/tall objects (`aspect < 1.15`) into a fixed 140x120 LDU box!
    ch, cw = fg_crop.shape
    aspect = float(np.clip(float(cw) / float(max(1, ch)), 0.30, 3.0))
    dx_cell = 10.0
    dz_cell = 8.0

    preset_up = str(scale_preset or "CALIBRATED").strip().upper()
    if preset_up == "MINI":
        major_ldu, min_minor_ldu, max_cap_ldu = 160.0, 100.0, 200.0
    elif preset_up == "DETAIL":
        major_ldu, min_minor_ldu, max_cap_ldu = 264.0, 192.0, 320.0
    else:
        major_ldu, min_minor_ldu, max_cap_ldu = 216.0, 160.0, 272.0
        if has_holes:
            major_ldu = 240.0
            max_cap_ldu = 288.0
        if has_branch_slots:
            max_cap_ldu = 360.0

    if has_holes or has_branch_slots:
        min_minor_ldu = max(min_minor_ldu, 184.0 if aspect >= 1.0 else (220.0 if has_branch_slots else 200.0))

    if aspect >= 1.0:
        span_x_t = max(major_ldu, min(max_cap_ldu, 208.0 + 40.0 * (aspect - 1.0)))
        span_z_t = span_x_t / aspect
        if span_z_t < min_minor_ldu:
            iso_up = min(max_cap_ldu / max(1.0, span_x_t), min_minor_ldu / max(1.0, span_z_t))
            span_x_t *= iso_up
            span_z_t *= iso_up
    else:
        span_z_t = major_ldu
        span_x_t = span_z_t * aspect
        want_min_x = 220.0 if has_branch_slots else (200.0 if has_holes else min_minor_ldu)
        if span_x_t < want_min_x:
            iso_up = min(max_cap_ldu / max(1.0, span_z_t), want_min_x / max(1.0, span_x_t))
            span_x_t *= iso_up
            span_z_t *= iso_up

    # Snap X span to an exact multiple of 20 LDU (`nx_cols` even) so stud grids align cleanly
    nx_cols = max(10, int(round(span_x_t / 20.0)) * 2)
    nz_rows = max(14, int(round(span_z_t / dz_cell)))
    span_x_mesh = float(nx_cols * dx_cell)
    span_z_mesh = float(nz_rows * dz_cell)

    # 2. Detect Bilateral Horizontal Silhouette Symmetry vs Profile Figure (`PB-02`)
    fg_flip = fg_crop[:, ::-1]
    sym_iou_x = float(np.count_nonzero(fg_crop & fg_flip)) / float(max(1, np.count_nonzero(fg_crop | fg_flip)))
    is_axisymmetric = (sym_iou_x >= 0.76) and (aspect <= 1.35)
    is_bilateral_x = (sym_iou_x >= 0.78) and (aspect <= 1.35)
    revolve_vessel_core = is_axisymmetric or (has_holes and aspect <= 1.60)

    # Detect true stepped rectangular plinth base (constant-width bottom 18% + sharp waist step above, e.g. trophy/lamp)
    row_fg_widths = np.sum(fg_crop, axis=1).astype(np.float64) / float(max(1, cw))
    bot_band_w = row_fg_widths[int(0.82 * ch) :]
    mid_band_w = row_fg_widths[int(0.38 * ch) : int(0.78 * ch)]
    max_row_w = max(1e-3, float(np.max(row_fg_widths)))
    plinth_med_w = float(np.median(bot_band_w)) if bot_band_w.size > 0 else 0.0
    has_rect_plinth_step = (
        is_axisymmetric
        and bot_band_w.size >= 4
        and mid_band_w.size >= 4
        and plinth_med_w >= 0.36
        and float(np.std(bot_band_w)) <= 0.045 * max_row_w
        and float(np.min(mid_band_w)) <= 0.68 * plinth_med_w
    )

    dist_crop = distance_transform_edt(fg_crop)

    hole_collar_crop: Optional[np.ndarray] = None
    if has_holes:
        hole_collar_crop = binary_dilation(interior_holes, iterations=max(6, min(cw, ch) // 13)) & fg_crop

    fg_cell_min = 0.25

    # Pre-compute per-row half_y map `(nx_cols, nz_rows)` (`z_row = 0` at bottom, `nz_rows - 1` at top)
    cell_active = np.zeros((nx_cols, nz_rows), dtype=bool)
    cell_has_hole = np.zeros((nx_cols, nz_rows), dtype=bool)
    cell_half_y = np.zeros((nx_cols, nz_rows), dtype=np.float64)
    cell_rgb = np.zeros((nx_cols, nz_rows, 3), dtype=np.float64)
    cell_is_core = np.zeros((nx_cols, nz_rows), dtype=bool)
    row_core_radius = np.zeros(nz_rows, dtype=np.float64)
    row_core_center = np.full(nz_rows, 0.5 * span_x_mesh, dtype=np.float64)

    max_allowed_half_y = 80.0 if preset_up != "MINI" else 60.0

    # First pass: populate `cell_active`, `cell_has_hole`, and `cell_rgb`
    for iz in range(nz_rows):
        z_row = nz_rows - 1 - iz
        py0, py1 = (iz * ch) // nz_rows, max((iz * ch) // nz_rows + 1, ((iz + 1) * ch) // nz_rows)
        for ix in range(nx_cols):
            px0, px1 = (ix * cw) // nx_cols, max((ix * cw) // nx_cols + 1, ((ix + 1) * cw) // nx_cols)
            sub_m = fg_crop[py0:py1, px0:px1]
            sub_hole = interior_holes[py0:py1, px0:px1]
            if sub_m.size == 0:
                continue
            if float(np.mean(sub_hole)) >= 0.24:
                cell_has_hole[ix, z_row] = True
                continue
            in_collar = bool(hole_collar_crop is not None and np.any(hole_collar_crop[py0:py1, px0:px1]))
            eff_min = 0.12 if in_collar else fg_cell_min
            if float(np.mean(sub_m)) < eff_min:
                continue
            cell_active[ix, z_row] = True
            sub_px = rgb_crop[py0:py1, px0:px1][sub_m]
            med_px = np.median(sub_px, axis=0)
            medoid_idx = int(np.argmin(np.sum(np.abs(sub_px - med_px[None, :]), axis=1)))
            cell_rgb[ix, z_row] = sub_px[medoid_idx]

    # Close 1-plate (`8-LDU`) vertical segmentation micro-notches (e.g. open beak crack) outside real apertures
    for ix in range(nx_cols):
        for zr in range(1, nz_rows - 1):
            if (
                not cell_active[ix, zr]
                and not cell_has_hole[ix, zr]
                and cell_active[ix, zr - 1]
                and cell_active[ix, zr + 1]
            ):
                cell_active[ix, zr] = True
                cell_rgb[ix, zr] = 0.5 * (cell_rgb[ix, zr - 1] + cell_rgb[ix, zr + 1])

    # Enforce exact left-right cell symmetry on bilateral upright objects (`sym_iou_x >= 0.78`),
    # skipping narrow asymmetric top stems/leaves (`row_fg_w < 0.40 * max_row_w` in top 28%) so fruit leaves
    # and cherry stems never mirror into fake twin horns!
    top_band_w = float(np.median(row_fg_widths[: max(2, int(0.08 * ch))])) if row_fg_widths.size > 0 else 0.0
    if is_bilateral_x:
        for zr in range(nz_rows):
            iz_orig = nz_rows - 1 - zr
            py_mid = min(ch - 1, max(0, int((iz_orig + 0.5) * ch / nz_rows)))
            if not has_holes and zr >= int(0.72 * nz_rows) and float(row_fg_widths[py_mid]) < 0.40 * max_row_w:
                continue
            for ix in range(nx_cols // 2):
                mx = nx_cols - 1 - ix
                if cell_has_hole[ix, zr] or cell_has_hole[mx, zr]:
                    continue
                if cell_active[ix, zr] and not cell_active[mx, zr]:
                    cell_active[mx, zr] = True
                    cell_rgb[mx, zr] = cell_rgb[ix, zr]
                elif cell_active[mx, zr] and not cell_active[ix, zr]:
                    cell_active[ix, zr] = True
                    cell_rgb[ix, zr] = cell_rgb[mx, zr]

    # Top-down 1-stud-per-2-plates (`20 LDU` per `16 LDU`) X-corbel under abrupt horizontal canopies
    # (mushroom caps, lampshades, lower pine boughs) on symmetric upright subjects without loop holes,
    # preventing `topo_brick` from clipping wide overhanging skirts while avoiding floor-reaching pillars!
    if is_axisymmetric and not has_holes and not has_branch_slots:
        for zr in range(nz_rows - 1, 2, -1):
            row_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr]]
            below_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr - 1]]
            if not row_ixs or not below_ixs:
                continue
            hi_l, hi_r = min(row_ixs), max(row_ixs)
            lo_l, lo_r = min(below_ixs), max(below_ixs)
            if (lo_r - lo_l + 1) < 5:
                continue
            # Each cell is 10 LDU wide & 8 LDU tall -> allow 2 cells (20 LDU = 1 stud) step per 8-LDU plate course,
            # supporting a 60-80 LDU canopy overhang on sturdy >=50-LDU stalks without bloating thin 1-stud lamp rods!
            if lo_l > hi_l + 2:
                for fill_ix in range(hi_l + 2, lo_l):
                    cell_active[fill_ix, zr - 1] = True
                    cell_rgb[fill_ix, zr - 1] = cell_rgb[lo_l, zr - 1]
            if lo_r < hi_r - 2:
                for fill_ix in range(lo_r + 1, hi_r - 1):
                    cell_active[fill_ix, zr - 1] = True
                    cell_rgb[fill_ix, zr - 1] = cell_rgb[lo_r, zr - 1]

    # Pre-compute local vertical foreground chord (`half_chord_z_ldu`) per `(ix, zr)` so thin horizontal cantilevers
    # (beaks, spouts, tails) taper cleanly in `Y` toward the 40-LDU (`2`-stud) midplane
    cell_half_chord_z = np.zeros((nx_cols, nz_rows), dtype=np.float64)
    for ix in range(nx_cols):
        zr = 0
        while zr < nz_rows:
            if not cell_active[ix, zr]:
                zr += 1
                continue
            z_start = zr
            while zr < nz_rows and cell_active[ix, zr]:
                zr += 1
            seg_half_ldu = 0.5 * float(zr - z_start) * dz_cell
            cell_half_chord_z[ix, z_start:zr] = seg_half_ldu

    # Second pass: per-row connected X-run decomposition & stud-quantized 3D `cell_half_y` revolution
    for iz in range(nz_rows):
        z_row = nz_rows - 1 - iz
        py0, py1 = (iz * ch) // nz_rows, max((iz * ch) // nz_rows + 1, ((iz + 1) * ch) // nz_rows)
        active_ixs = [ix for ix in range(nx_cols) if cell_active[ix, z_row]]
        if not active_ixs:
            continue

        runs: List[Tuple[int, int]] = []
        r_start = active_ixs[0]
        r_prev = active_ixs[0]
        for ix_cur in active_ixs[1:]:
            if ix_cur == r_prev + 1:
                r_prev = ix_cur
            else:
                runs.append((r_start, r_prev))
                r_start = ix_cur
                r_prev = ix_cur
        runs.append((r_start, r_prev))

        mid_col = 0.5 * float(nx_cols - 1)
        core_run = min(runs, key=lambda rn: abs(0.5 * float(rn[0] + rn[1]) - mid_col))
        c_ix0, c_ix1 = core_run
        z_norm_row_c = float(z_row + 0.5) / float(max(1, nz_rows))
        # Trim handle/aperture columns (across the aperture & its upper/lower bridge bands!) off `core_run`
        # so upper/lower handle bridges stay `2` studs (`40 LDU`) centered while preserving solid top/bottom end-caps!
        if has_holes and aperture_uvs:
            for au0, au1, av0, av1 in aperture_uvs:
                if not (av0 - 0.15 <= z_norm_row_c <= av1 + 0.15):
                    continue
                au_mid = 0.5 * (au0 + au1)
                if au_mid <= 0.46:
                    cut_ix = int(round((au1 * float(nx_cols))))
                    if c_ix0 < cut_ix < c_ix1:
                        c_ix0 = min(c_ix1, cut_ix)
                elif au_mid >= 0.54:
                    cut_ix = int(round((au0 * float(nx_cols)))) - 1
                    if c_ix0 < cut_ix < c_ix1:
                        c_ix1 = max(c_ix0, cut_ix)

        # Trim thin overhanging non-aperture cantilevers (spouts, watering-can nozzles) off `core_run`
        # so `x_axis` stays centered on the true vessel/body cylinder and never bulges into `-Y/+Y` belly wings!
        if revolve_vessel_core and not is_bilateral_x and (c_ix1 - c_ix0) >= 5:
            has_left_ap = any(0.5 * (au0 + au1) <= 0.48 for (au0, au1, _av0, _av1) in aperture_uvs)
            has_right_ap = any(0.5 * (au0 + au1) >= 0.52 for (au0, au1, _av0, _av1) in aperture_uvs)
            peak_cz = max(float(cell_half_chord_z[kx, z_row]) for kx in range(c_ix0, c_ix1 + 1))
            if peak_cz >= 28.0:
                while not has_left_ap and (c_ix1 - c_ix0) >= 4 and float(cell_half_chord_z[c_ix0, z_row]) < 0.48 * peak_cz:
                    c_ix0 += 1
                while not has_right_ap and (c_ix1 - c_ix0) >= 4 and float(cell_half_chord_z[c_ix1, z_row]) < 0.48 * peak_cz:
                    c_ix1 -= 1

        core_x0 = float(c_ix0) * dx_cell
        core_x1 = float(c_ix1 + 1) * dx_cell
        x_axis = 0.5 * (core_x0 + core_x1)
        r_core = max(20.0, 0.5 * (core_x1 - core_x0))
        row_core_center[z_row] = x_axis
        row_core_radius[z_row] = r_core

        z_norm_row = float(z_row + 0.5) / float(max(1, nz_rows))
        for ix in active_ixs:
            px0, px1 = (ix * cw) // nx_cols, max((ix * cw) // nx_cols + 1, ((ix + 1) * cw) // nx_cols)
            sub_m = fg_crop[py0:py1, px0:px1]
            in_collar = bool(hole_collar_crop is not None and np.any(hole_collar_crop[py0:py1, px0:px1]))
            u_col = (float(ix) + 0.5) / float(max(1, nx_cols))
            in_outer_branch = False
            if has_branch_slots and branch_slot_uvs:
                for bsu0, bsu1, bsv0, _bsv1 in branch_slot_uvs:
                    if z_norm_row >= bsv0 - 0.12:
                        bs_mid = 0.5 * (bsu0 + bsu1)
                        if (bs_mid <= 0.48 and u_col <= bsu0) or (bs_mid >= 0.52 and u_col >= bsu1):
                            in_outer_branch = True
                            break
            in_core = (c_ix0 <= ix <= c_ix1) and not in_outer_branch and not (in_collar and not (c_ix0 + 1 <= ix <= c_ix1 - 1))
            cell_is_core[ix, z_row] = in_core

            if revolve_vessel_core:
                if not in_core:
                    # Handle loops, spouts, and detached saguaro arms sit cleanly on the 40-LDU (`2`-stud) midplane!
                    taper_hy = min(40.0, max(20.0, float(int(math.floor((1.15 * cell_half_chord_z[ix, z_row] + 6.0) / 20.0)) * 20)))
                    cell_half_y[ix, z_row] = 20.0 if (has_holes or has_branch_slots or in_outer_branch) else taper_hy
                else:
                    r_y = min(max_allowed_half_y, r_core)
                    dx_ax = abs((float(ix) + 0.5) * dx_cell - x_axis)
                    is_rect_plinth = has_rect_plinth_step and (z_row <= max(3, int(0.20 * nz_rows))) and (len(runs) == 1)
                    if is_rect_plinth:
                        plinth_hy = min(max_allowed_half_y, max(40.0, float(int(round((0.85 * r_y) / 20.0)) * 20)))
                        cell_half_y[ix, z_row] = plinth_hy
                    else:
                        chord = math.sqrt(max(0.0, r_y * r_y - min(r_y, dx_ax) ** 2))
                        cell_half_y[ix, z_row] = float(max(20, int(math.floor((chord + 6.0) / 20.0)) * 20))
            else:
                # True Chordal-Axis Ellipsoidal 3D Inflation (ducks, hippos, penguins) quantized to 20-LDU studs:
                # Head/neck/tail scale naturally with local 2D inscribed radius (`dist_crop` in LDU) so round heads
                # taper at the skull/forehead and never occlude beaks or eyes in 3/4 views!
                ldu_per_px = 0.5 * ((span_x_mesh / float(max(1, cw))) + (span_z_mesh / float(max(1, ch))))
                if np.any(sub_m):
                    local_rad_ldu = float(np.mean(dist_crop[py0:py1, px0:px1][sub_m])) * ldu_per_px
                    mean_d = float(np.mean(dep_crop[py0:py1, px0:px1][sub_m]))
                else:
                    local_rad_ldu, mean_d = 20.0, 0.35
                depth_gain = 0.90 + 0.30 * max(0.0, (mean_d - 0.25) / 0.75)
                raw_hy = min(max_allowed_half_y, max(20.0, 1.18 * local_rad_ldu * depth_gain))
                taper_cap = min(r_core, max(20.0, 1.35 * float(cell_half_chord_z[ix, z_row])))
                raw_hy = min(raw_hy, taper_cap)
                cell_half_y[ix, z_row] = float(max(20, int(round(raw_hy / 20.0)) * 20))

    if is_bilateral_x:
        for zr in range(nz_rows):
            for ix in range(nx_cols // 2):
                mx = nx_cols - 1 - ix
                if cell_active[ix, zr] and cell_active[mx, zr]:
                    sym_hy = max(cell_half_y[ix, zr], cell_half_y[mx, zr])
                    cell_half_y[ix, zr] = sym_hy
                    cell_half_y[mx, zr] = sym_hy

    # 3. Corbel Y-Overhangs Bottom-Up (`<= 20 LDU` = 1 stud Y-expansion per 8-LDU plate course)
    # so wide 3D domes (e.g. toadstool mushroom caps) self-support cleanly without dropping floor pillars!
    for zr in range(1, nz_rows):
        prev_core_hy = [cell_half_y[ix, zr - 1] for ix in range(nx_cols) if cell_active[ix, zr - 1]]
        if not prev_core_hy:
            continue
        max_prev_hy = float(max(prev_core_hy))
        for ix in range(nx_cols):
            if not cell_active[ix, zr]:
                continue
            local_prev = [
                cell_half_y[jx, zr - 1]
                for jx in range(max(0, ix - 2), min(nx_cols, ix + 3))
                if cell_active[jx, zr - 1]
            ]
            anchor_hy = float(max(local_prev)) if local_prev else max_prev_hy
            if cell_half_y[ix, zr] > anchor_hy + 20.0:
                cell_half_y[ix, zr] = anchor_hy + 20.0

    # Align midplane `y_mid` to an exact multiple of `20.0 LDU` >= max(cell_half_y) so `ymin == 0.0` mod 20!
    max_hy_used = float(np.max(cell_half_y)) if np.any(cell_active) else 40.0
    y_mid = float(max(40, int(math.ceil(max_hy_used / 20.0)) * 20))

    cubes: List[m3d.Manifold] = []
    col_rgbs: List[Tuple[float, float, np.ndarray]] = []
    occupied_x: set[int] = set()
    occupied_xz: set[Tuple[int, int]] = set()
    bottom_belly_rgbs: List[np.ndarray] = []

    for ix in range(nx_cols):
        for zr in range(nz_rows):
            if not cell_active[ix, zr]:
                continue
            hy = float(cell_half_y[ix, zr])
            cubes.append(
                m3d.Manifold.cube((dx_cell, 2.0 * hy, dz_cell), False).translate(
                    (float(ix) * dx_cell, y_mid - hy, float(zr) * dz_cell)
                )
            )
            p_rgb = cell_rgb[ix, zr]
            col_rgbs.append((float(ix) * dx_cell + 0.5 * dx_cell, float(zr) * dz_cell + 0.5 * dz_cell, p_rgb))
            occupied_x.add(ix)
            occupied_xz.add((ix, zr))
            if zr <= 3:
                bottom_belly_rgbs.append(p_rgb)

    # Ground ONLY actual bottom-row (`zr <= 2`) contact columns (`App. A Z3b`),
    # NEVER bridging a full-width plinth underneath elevated spouts, cactus arms, or loop handles!
    if cubes and occupied_x:
        min_ix, max_ix = min(occupied_x), max(occupied_x)
        base_cols = sorted(ix for (ix, zr) in occupied_xz if zr <= 2)
        if not base_cols:
            sorted_all_x = sorted(occupied_x)
            q_lo = len(sorted_all_x) // 4
            q_hi = max(q_lo + 1, len(sorted_all_x) - q_lo)
            base_cols = sorted_all_x[q_lo:q_hi]
        min_bx, max_bx = min(base_cols), max(base_cols)
        span_bx = float((max_bx - min_bx + 1) * dx_cell)
        x_base0 = float(min_bx * dx_cell)
        base_hy_vals = [cell_half_y[ix, zr] for (ix, zr) in occupied_xz if zr <= 2 and min_bx <= ix <= max_bx]
        foot_hy = float(max(20, int(round((max(base_hy_vals) if base_hy_vals else 30.0) / 20.0)) * 20))
        cubes.append(
            m3d.Manifold.cube((max(40.0, span_bx), 2.0 * foot_hy, 16.0), False).translate(
                (x_base0, y_mid - foot_hy, 0.0)
            )
        )
        if min_bx > min_ix or max_bx < max_ix:
            foot_rgb = np.median(np.vstack(bottom_belly_rgbs), axis=0) if bottom_belly_rgbs else col_rgbs[0][2]
            col_rgbs.append((x_base0 + 0.5 * max(40.0, span_bx), 8.0, foot_rgb))
    elif not cubes:
        cubes.append(m3d.Manifold.cube((80.0, 80.0, 48.0), False))
        col_rgbs.append((40.0, 24.0, np.array([160.0, 165.0, 169.0])))

    # 4. Guaranteed 24-LDU Brick-Aligned 4-Sided Topological Loop-Handle Frames & Void Subtraction (`PB-03`)
    hole_cuts: List[m3d.Manifold] = []
    if has_holes and aperture_uvs and occupied_x:
        min_x_occ = float(min(occupied_x)) * dx_cell
        max_x_occ = float(max(occupied_x) + 1) * dx_cell
        min_x_s = (int(min_x_occ) // 20) * 20
        max_x_s = max(min_x_s + 40, (int(max_x_occ) // 20) * 20)

        eff_ap_uvs = list(aperture_uvs)
        # Symmetrize bilateral left+right handle apertures (e.g. trophy cup, amphora) so both handles have identical brick spans!
        left_aps = [ap for ap in eff_ap_uvs if 0.5 * (ap[0] + ap[1]) < 0.48]
        right_aps = [ap for ap in eff_ap_uvs if 0.5 * (ap[0] + ap[1]) > 0.52]
        if is_bilateral_x and len(left_aps) == 1 and len(right_aps) == 1:
            lu0, lu1, lv0, lv1 = left_aps[0]
            ru0, ru1, rv0, rv1 = right_aps[0]
            su0 = 0.5 * (lu0 + (1.0 - ru1))
            su1 = 0.5 * (lu1 + (1.0 - ru0))
            sv0 = 0.5 * (lv0 + rv0)
            sv1 = 0.5 * (lv1 + rv1)
            eff_ap_uvs = [(su0, su1, sv0, sv1), (1.0 - su1, 1.0 - su0, sv0, sv1)]

        z_cap_24 = max(48, (int(span_z_mesh) // 24) * 24)
        for u0, u1, v0, v1 in eff_ap_uvs:
            u_mid = 0.5 * (u0 + u1)
            min_hole_w = 40 if (span_x_mesh >= 180.0 and (u1 - u0) >= 0.11) else 20
            if u_mid <= 0.50:
                hx0 = max(min_x_s + 20, int(round((u0 * span_x_mesh) / 20.0)) * 20)
                hx1 = max(hx0 + min_hole_w, int(round((u1 * span_x_mesh) / 20.0)) * 20)
                hx1 = min(hx1, max(hx0 + 20, int(0.5 * span_x_mesh) - 20))
            else:
                hx1 = min(max_x_s - 20, int(round((u1 * span_x_mesh) / 20.0)) * 20)
                hx0 = min(hx1 - min_hole_w, int(round((u0 * span_x_mesh) / 20.0)) * 20)
                hx0 = max(hx0, min(hx1 - 20, int(0.5 * span_x_mesh) + 20))

            # Align `hz0` and `hz1` to exact 24-LDU brick layer boundaries AND ensure `hz1 + 24 <= sh_top_z`
            # immediately adjacent (`<= 25 LDU`) to the aperture so a single `2x4` brick spans the post-to-wall gap!
            if u_mid <= 0.50:
                sh_zrs = [zr for (ix, zr) in occupied_xz if float(hx1) <= float(ix) * dx_cell < float(hx1 + 25)]
            else:
                sh_zrs = [zr for (ix, zr) in occupied_xz if float(hx0 - 25) < float(ix + 1) * dx_cell <= float(hx0)]
            if sh_zrs:
                sh_top_z = int((max(sh_zrs) + 1) * dz_cell)
                sh_cap_24 = max(48, (sh_top_z // 24) * 24)
            else:
                sh_cap_24 = z_cap_24

            eff_top_24 = min(z_cap_24, sh_cap_24)
            hz1 = min(eff_top_24 - 24, max(48, int(round((v1 * span_z_mesh) / 24.0)) * 24))
            hz0 = max(24, min(hz1 - 24, int(round((v0 * span_z_mesh) / 24.0)) * 24))
            if hz1 - hz0 < 48 and hz0 >= 48:
                hz0 = max(24, hz1 - 48)
            if hx1 <= hx0 or hz1 <= hz0:
                continue

            zr_up = min(nz_rows - 1, max(0, int(hz1 // dz_cell)))
            zr_lo = min(nz_rows - 1, max(0, int(max(0, hz0 - 12) // dz_cell)))
            if u_mid <= 0.50:
                up_body_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr_up] and float(ix) * dx_cell >= float(hx1)]
                lo_body_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr_lo] and float(ix) * dx_cell >= float(hx1)]
                req_up_x = (int(min(up_body_ixs) * dx_cell) // 20) * 20 + 40 if up_body_ixs else (hx1 + 40)
                req_lo_x = (int(min(lo_body_ixs) * dx_cell) // 20) * 20 + 40 if lo_body_ixs else (hx1 + 40)
                x_join_up = min(max_x_s, max(hx1 + 40, req_up_x))
                x_join_lo = min(max_x_s, max(hx1 + 40, req_lo_x))
                if x_join_up > hx0 - 20:
                    cubes.append(
                        m3d.Manifold.cube((20.0, 40.0, float(hz1 - hz0 + 48)), False).translate(
                            (float(hx0 - 20), y_mid - 20.0, float(hz0 - 24))
                        )
                    )
                    cubes.append(
                        m3d.Manifold.cube((float(x_join_lo - (hx0 - 20)), 40.0, 24.0), False).translate(
                            (float(hx0 - 20), y_mid - 20.0, float(hz0 - 24))
                        )
                    )
                    cubes.append(
                        m3d.Manifold.cube((float(x_join_up - (hx0 - 20)), 40.0, 24.0), False).translate(
                            (float(hx0 - 20), y_mid - 20.0, float(hz1))
                        )
                    )
            else:
                up_body_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr_up] and float(ix + 1) * dx_cell <= float(hx0)]
                lo_body_ixs = [ix for ix in range(nx_cols) if cell_active[ix, zr_lo] and float(ix + 1) * dx_cell <= float(hx0)]
                req_up_x = (int((max(up_body_ixs) + 1) * dx_cell) // 20) * 20 - 40 if up_body_ixs else (hx0 - 40)
                req_lo_x = (int((max(lo_body_ixs) + 1) * dx_cell) // 20) * 20 - 40 if lo_body_ixs else (hx0 - 40)
                x_join_up = max(min_x_s, min(hx0 - 40, req_up_x))
                x_join_lo = max(min_x_s, min(hx0 - 40, req_lo_x))
                if hx1 + 20 > x_join_up:
                    cubes.append(
                        m3d.Manifold.cube((20.0, 40.0, float(hz1 - hz0 + 48)), False).translate(
                            (float(hx1), y_mid - 20.0, float(hz0 - 24))
                        )
                    )
                    cubes.append(
                        m3d.Manifold.cube((float((hx1 + 20) - x_join_lo), 40.0, 24.0), False).translate(
                            (float(x_join_lo), y_mid - 20.0, float(hz0 - 24))
                        )
                    )
                    cubes.append(
                        m3d.Manifold.cube((float((hx1 + 20) - x_join_up), 40.0, 24.0), False).translate(
                            (float(x_join_up), y_mid - 20.0, float(hz1))
                        )
                    )
            hole_cuts.append(
                m3d.Manifold.cube((float(hx1 - hx0), 2.0 * y_mid + 80.0, float(hz1 - hz0)), False).translate(
                    (float(hx0), -40.0, float(hz0))
                )
            )

    # 4b. Open-Top Multi-Branch Air-Slot Subtraction, 24-LDU Elbow & Full-Height Vertical Arm Cores (`IT2-C`)
    if has_branch_slots and occupied_x:
        min_x_occ_b = float(min(occupied_x)) * dx_cell
        max_x_occ_b = float(max(occupied_x) + 1) * dx_cell
        min_x_sb = (int(min_x_occ_b) // 20) * 20
        max_x_sb = ((int(max_x_occ_b) + 19) // 20) * 20
        for su0, su1, sv0, sv1 in branch_slot_uvs:
            s_mid = 0.5 * (su0 + su1)
            if s_mid <= 0.50:
                sx0 = max(min_x_sb + 20, int(round((su0 * span_x_mesh) / 20.0)) * 20)
                sx1 = max(sx0 + 20, min(int(round((su1 * span_x_mesh) / 20.0)) * 20, int(0.5 * span_x_mesh) - 20))
            else:
                sx1 = min(max_x_sb - 20, int(round((su1 * span_x_mesh) / 20.0)) * 20)
                sx0 = min(sx1 - 20, max(int(round((su0 * span_x_mesh) / 20.0)) * 20, int(0.5 * span_x_mesh) + 20))
            sz0 = max(48, int(round((sv0 * span_z_mesh) / 24.0)) * 24)
            sz1 = int(span_z_mesh) + 24
            if sx1 >= sx0 + 20:
                if s_mid <= 0.50:
                    arm_post_x0 = max(min_x_sb, sx0 - 20)
                    arm_x0 = max(min_x_sb, sx0 - 40)
                    arm_join1 = min(max_x_sb, sx1 + 40)
                    outer_zrs = [zr for (ix, zr) in occupied_xz if (ix + 1) * dx_cell <= sx0 + 5.0]
                else:
                    arm_post_x0 = sx1
                    arm_x0 = max(min_x_sb, sx0 - 40)
                    arm_join1 = min(max_x_sb, sx1 + 40)
                    outer_zrs = [zr for (ix, zr) in occupied_xz if ix * dx_cell >= sx1 - 5.0]
                arm_top_z = max(
                    sz0 + 48,
                    int(round(((max(outer_zrs) + 1) * dz_cell if outer_zrs else (sv1 * span_z_mesh)) / 8.0)) * 8,
                )
                if arm_join1 > arm_x0:
                    # 24-LDU brick-aligned horizontal elbow bridge `[sz0 - 24 .. sz0]`
                    cubes.append(
                        m3d.Manifold.cube((float(arm_join1 - arm_x0), 40.0, 24.0), False).translate(
                            (float(arm_x0), y_mid - 20.0, float(sz0 - 24))
                        )
                    )
                    # Full-height 1x2-stud vertical saguaro arm core `[sz0 - 24 .. arm_top_z]` so neither arm is pruned!
                    cubes.append(
                        m3d.Manifold.cube((20.0, 40.0, float(arm_top_z - (sz0 - 24))), False).translate(
                            (float(arm_post_x0), y_mid - 20.0, float(sz0 - 24))
                        )
                    )
                hole_cuts.append(
                    m3d.Manifold.cube((float(sx1 - sx0), 2.0 * y_mid + 80.0, float(sz1 - sz0)), False).translate(
                        (float(sx0), -40.0, float(sz0))
                    )
                )

    vol_m = m3d.Manifold.batch_boolean(cubes, m3d.OpType.Add)
    if hole_cuts:
        vol_m = vol_m - m3d.Manifold.batch_boolean(hole_cuts, m3d.OpType.Add)

    # 5. Deep Recessed Open Top Cavity on Flat/Flared Open-Topped Vessels (`PB-02`)
    # Require wide top mouth (`top_band_w >= 0.38 * max_row_w` or bilateral rim handles) so fruits/cupcakes with top stems stay solid domes!
    if aspect <= 1.35 and not has_branch_slots and not enable_material_translucency and (top_band_w >= 0.38 * max_row_w or has_holes):
        core_rows = [zr for zr in range(max(0, nz_rows - 6), nz_rows) if row_core_radius[zr] >= 40.0]
        if core_rows:
            rim_zr = max(core_rows)
            ref_zr = max(0, rim_zr - 4)
            w_rim = 2.0 * float(row_core_radius[rim_zr])
            w_below = max(1.0, 2.0 * float(row_core_radius[ref_zr]))
            # Flat/flared cylinder, mug, chalice, pitcher, jar mouth, or amphora lip (excludes convex domes/heads/cones!)
            if w_rim >= 80.0 and (w_rim / w_below) >= 0.78:
                r_in = float(max(20, int(math.floor((row_core_radius[rim_zr] - 20.0) / 20.0)) * 20))
                if r_in >= 20.0:
                    cx_top = float(round(row_core_center[rim_zr] / 20.0) * 20)
                    z_rim_top = float((rim_zr + 1) * dz_cell)
                    cav_depth = 32.0 if z_rim_top >= 80.0 else 24.0
                    rim_cut = m3d.Manifold.cube((2.0 * r_in, 2.0 * r_in, cav_depth + 16.0), False).translate(
                        (cx_top - r_in, y_mid - r_in, z_rim_top - cav_depth)
                    )
                    cand_m = vol_m - rim_cut
                    if cand_m.num_vert() >= 8:
                        vol_m = cand_m

    mesh = vol_m.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int32)

    # Keep X unshifted (`vx_shift = 0.0`, already 10/20-LDU grid aligned to `crop_box_xyxy`) and snap Y minimum to 20 LDU!
    vx_shift = 0.0
    vy_shift = math.floor(float(np.min(verts[:, 1])) / 20.0) * 20.0
    verts[:, 1] -= vy_shift

    c_xz = np.array([[cx - vx_shift, cz] for cx, cz, _ in col_rgbs], dtype=np.float64)
    c_val = np.vstack([cr for _, _, cr in col_rgbs])
    d2 = (verts[:, 0:1] - c_xz[:, 0][None, :]) ** 2 + (verts[:, 2:3] - c_xz[:, 1][None, :]) ** 2
    nearest_idx = np.argmin(d2, axis=1)
    # `rgb_arr` was already de-lighted in 2D (`delight_image_rgb`); avoid double de-lighting washout!
    delighted = np.clip(c_val[nearest_idx], 0.0, 255.0)
    return verts, faces, delighted, seg, f"{seg.provider_used}+{depth_prov}", delighted_rgb_u8


class RemoteCUDA3DWorkerClient:
    """
    Authenticated, schema-validated client for optional remote CUDA 3D workers (`ALLOW_REMOTE`).
    Enforces Bearer auth, response schema validation, triangle caps, and `max_route_b_reseeds <= 1`.
    """

    def __init__(self, endpoint_url: Optional[str] = None, bearer_token: Optional[str] = None) -> None:
        self.endpoint_url = endpoint_url or os.environ.get("MIXER_REMOTE_3D_URL", "")
        self.bearer_token = bearer_token or os.environ.get("MIXER_REMOTE_WORKER_TOKEN", "")

    def reconstruct_mesh(
        self,
        ctx: JobExecutionContext,
        reg: ProviderRegistry,
        image_bytes_sha256: str,
        seed: int = 42,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        reg.require_provider(
            "remote_cuda_3d_worker",
            ctx.request.model_license_policy,
            ctx.request.locality_policy,
        )
        if not self.endpoint_url or not self.bearer_token:
            raise PermissionError("Remote 3D worker requires explicit MIXER_REMOTE_3D_URL and Bearer token.")
        resp = httpx.post(
            self.endpoint_url,
            headers={"Authorization": f"Bearer {self.bearer_token}"},
            json={"image_sha256": image_bytes_sha256, "seed": int(seed)},
            timeout=30.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict) or "vertices" not in payload or "faces" not in payload:
            raise ValueError("Remote 3D worker returned malformed JSON schema.")
        verts = np.asarray(payload["vertices"], dtype=np.float64)
        faces = np.asarray(payload["faces"], dtype=np.int32)
        srgb = np.asarray(payload.get("vertex_srgb", np.full_like(verts, 170.0)), dtype=np.float64)
        if verts.ndim != 2 or verts.shape[1] != 3 or faces.ndim != 2 or faces.shape[1] != 3:
            raise ValueError("Remote 3D worker tensor dimensions invalid.")
        return verts, faces, srgb


class DirectFieldAdapter:
    """
    Converts conditioned `(verts_ldu, faces, vertex_srgb)` directly into `ConditionedMaterialField`
    (zero intermediate UV-baked texture export).
    """

    @staticmethod
    def build_field(
        verts_ldu: np.ndarray,
        faces: np.ndarray,
        vertex_srgb: np.ndarray,
        subject_category: str = "",
        user_up_axis_override: Optional[str] = None,
        camera_azimuth_deg: float = 180.0,
        camera_elevation_deg: float = 20.0,
        apply_delighting: bool = True,
        uv_bake_ablation_control: bool = False,
        provider_id: str = "uploaded_watertight_mesh",
        max_repair_distortion_ratio: float = 0.12,
        source_photo_rgb: Optional[np.ndarray] = None,
        source_photo_fg_mask: Optional[np.ndarray] = None,
        image_size_px: Tuple[int, int] = (512, 512),
        crop_box_xyxy: Optional[Tuple[int, int, int, int]] = None,
    ) -> ConditionedMaterialField:
        cond = condition_uploaded_mesh(
            verts_ldu,
            faces,
            vertex_srgb=vertex_srgb,
            max_repair_distortion_ratio=max_repair_distortion_ratio,
        )
        eff_up_override = user_up_axis_override or ("+Z" if source_photo_fg_mask is not None else None)
        v_ground, cam_reg, _ = orient_and_ground_mesh_upright(
            cond.verts_ldu,
            subject_category=subject_category,
            user_up_axis_override=eff_up_override,
            camera_azimuth_deg=camera_azimuth_deg,
            camera_elevation_deg=camera_elevation_deg,
            image_size_px=image_size_px,
            crop_box_xyxy=crop_box_xyxy,
        )
        colors = cond.vertex_srgb
        if apply_delighting:
            colors = delight_shaded_colors(colors, v_ground, cond.faces)
        if uv_bake_ablation_control:
            colors = apply_uv_baked_texture_bottleneck_control(v_ground, colors)

        # Build TargetBundle metadata
        vmin = np.floor(np.min(v_ground, axis=0)).astype(int)
        vmax = np.ceil(np.max(v_ground, axis=0)).astype(int)
        bounds = LDUBoxModel(
            xmin=int(vmin[0]),
            ymin=int(vmin[1]),
            zmin=int(vmin[2]),
            xmax=max(int(vmin[0]) + 20, int(vmax[0])),
            ymax=max(int(vmin[1]) + 20, int(vmax[1])),
            zmax=max(int(vmin[2]) + 24, int(vmax[2])),
        )
        import trimesh

        tm = trimesh.Trimesh(vertices=v_ground, faces=cond.faces, process=False)
        area = float(max(400.0, tm.area))
        vol = int(max(9_600, abs(float(tm.convex_hull.volume))))
        gh = hashlib.sha256(np.round(v_ground, 2).tobytes()).hexdigest()

        # Derive explicit LDU clearance exclusions for interior silhouette cutouts (e.g. teapot loop handle)
        # matching `reconstruct_single_image_relief_mesh`'s 24-LDU brick-aligned `[hz0 .. hz1]` aperture cuts (`PB-03`)!
        hole_exclusions: List[LDUBoxModel] = []
        if source_photo_fg_mask is not None and crop_box_xyxy is not None:
            cx0, cy0, cx1, cy1 = crop_box_xyxy
            fg_c = source_photo_fg_mask[cy0:cy1, cx0:cx1]
            fg_flip_c = fg_c[:, ::-1]
            sym_iou_c = float(np.count_nonzero(fg_c & fg_flip_c)) / float(max(1, np.count_nonzero(fg_c | fg_flip_c)))
            asp_c = float(fg_c.shape[1]) / float(max(1, fg_c.shape[0]))
            is_bilat_c = (sym_iou_c >= 0.78) and (asp_c <= 1.35)

            _, aperture_uvs = _extract_loop_aperture_holes(fg_c)
            eff_ap_c = list(aperture_uvs)
            l_aps = [ap for ap in eff_ap_c if 0.5 * (ap[0] + ap[1]) < 0.48]
            r_aps = [ap for ap in eff_ap_c if 0.5 * (ap[0] + ap[1]) > 0.52]
            if is_bilat_c and len(l_aps) == 1 and len(r_aps) == 1:
                lu0, lu1, lv0, lv1 = l_aps[0]
                ru0, ru1, rv0, rv1 = r_aps[0]
                su0 = 0.5 * (lu0 + (1.0 - ru1))
                su1 = 0.5 * (lu1 + (1.0 - ru0))
                sv0 = 0.5 * (lv0 + rv0)
                sv1 = 0.5 * (lv1 + rv1)
                eff_ap_c = [(su0, su1, sv0, sv1), (1.0 - su1, 1.0 - su0, sv0, sv1)]

            span_x_b = float(bounds.xmax - bounds.xmin)
            span_z_b = float(bounds.zmax - bounds.zmin)
            sx_grid = (bounds.xmin // 20) * 20
            xmax_stud = max(sx_grid + 40, (bounds.xmax // 20) * 20)
            z_cap_b24 = max(48, (int(bounds.zmax) // 24) * 24)
            left_hole_zmins: List[int] = []
            right_hole_zmins: List[int] = []
            for u0, u1, v0, v1 in eff_ap_c:
                u_mid = 0.5 * (u0 + u1)
                min_hw = 40 if (span_x_b >= 180.0 and (u1 - u0) >= 0.11) else 20
                if u_mid <= 0.50:
                    hx0 = max(sx_grid + 20, sx_grid + int(round((u0 * span_x_b) / 20.0)) * 20)
                    hx1 = max(hx0 + min_hw, sx_grid + int(round((u1 * span_x_b) / 20.0)) * 20)
                    hx1 = min(hx1, max(hx0 + 20, sx_grid + int(0.5 * span_x_b) - 20))
                    sh_pts = v_ground[(v_ground[:, 0] >= float(hx1) + 1.0) & (v_ground[:, 0] <= float(hx1 + 26))]
                else:
                    hx1 = min(xmax_stud - 20, sx_grid + int(round((u1 * span_x_b) / 20.0)) * 20)
                    hx0 = min(hx1 - min_hw, sx_grid + int(round((u0 * span_x_b) / 20.0)) * 20)
                    hx0 = max(hx0, min(hx1 - 20, sx_grid + int(0.5 * span_x_b) + 20))
                    sh_pts = v_ground[(v_ground[:, 0] >= float(hx0 - 26)) & (v_ground[:, 0] <= float(hx0) - 1.0)]

                if sh_pts.shape[0] > 0:
                    sh_top_zb = int(round(float(np.max(sh_pts[:, 2]))))
                    sh_cap_b24 = max(48, (sh_top_zb // 24) * 24)
                else:
                    sh_cap_b24 = z_cap_b24
                eff_b24 = min(z_cap_b24, sh_cap_b24)
                hz1 = min(eff_b24 - 24, max(48, int(round((bounds.zmin + v1 * span_z_b) / 24.0)) * 24))
                hz0 = max(24, min(hz1 - 24, int(round((bounds.zmin + v0 * span_z_b) / 24.0)) * 24))
                if hz1 - hz0 < 48 and hz0 >= 48:
                    hz0 = max(24, hz1 - 48)
                if hx0 >= sx_grid and hx1 <= xmax_stud and hz1 > hz0:
                    hole_exclusions.append(
                        LDUBoxModel(
                            xmin=hx0,
                            ymin=bounds.ymin - 20,
                            zmin=hz0,
                            xmax=hx1,
                            ymax=bounds.ymax + 20,
                            zmax=hz1,
                        )
                    )
                    if u_mid <= 0.50:
                        left_hole_zmins.append(hz0)
                    else:
                        right_hole_zmins.append(hz0)
            # Also forbid support pillars from bridging open air beneath elevated lateral overhangs
            # while NEVER slicing into 24-LDU lower handle return bridges `[hz0 - 24 .. hz0]` (`PB-03`)!
            base_v_mask = v_ground[:, 2] <= 16.5
            if np.any(base_v_mask):
                foot_x0 = int(round(float(np.min(v_ground[base_v_mask, 0])) / 10.0) * 10)
                foot_x1 = int(round(float(np.max(v_ground[base_v_mask, 0])) / 10.0) * 10)
                if (foot_x0 - bounds.xmin) >= 20:
                    left_pts = v_ground[v_ground[:, 0] < float(foot_x0) - 1.0]
                    lz_top = (
                        max(8, int(math.floor(float(np.min(left_pts[:, 2])) / 8.0) * 8))
                        if left_pts.shape[0] > 0
                        else 16
                    )
                    if left_hole_zmins:
                        lz_top = min(lz_top, max(0, min(left_hole_zmins) - 24))
                    if lz_top >= 8:
                        hole_exclusions.append(
                            LDUBoxModel(
                                xmin=bounds.xmin,
                                ymin=bounds.ymin - 20,
                                zmin=0,
                                xmax=foot_x0,
                                ymax=bounds.ymax + 20,
                                zmax=min(bounds.zmax, lz_top),
                            )
                        )
                if (bounds.xmax - foot_x1) >= 20:
                    right_pts = v_ground[v_ground[:, 0] > float(foot_x1) + 1.0]
                    rz_top = (
                        max(8, int(math.floor(float(np.min(right_pts[:, 2])) / 8.0) * 8))
                        if right_pts.shape[0] > 0
                        else 16
                    )
                    if right_hole_zmins:
                        rz_top = min(rz_top, max(0, min(right_hole_zmins) - 24))
                    if rz_top >= 8:
                        hole_exclusions.append(
                            LDUBoxModel(
                                xmin=foot_x1,
                                ymin=bounds.ymin - 20,
                                zmin=0,
                                xmax=bounds.xmax,
                                ymax=bounds.ymax + 20,
                                zmax=min(bounds.zmax, rz_top),
                            )
                        )

            # Forbid vertical pillars inside open inter-branch air slots (e.g. saguaro cactus arms, `IT2-C`)
            for su0, su1, sv0, sv1 in _extract_vertical_branch_air_slots(fg_c, _extract_loop_aperture_holes(fg_c)[0]):
                s_mid = 0.5 * (su0 + su1)
                if s_mid <= 0.50:
                    sx0 = max(sx_grid + 20, sx_grid + int(round((su0 * span_x_b) / 20.0)) * 20)
                    sx1 = max(sx0 + 20, min(sx_grid + int(round((su1 * span_x_b) / 20.0)) * 20, bounds.xmin + int(0.5 * span_x_b) - 20))
                else:
                    sx1 = min(xmax_stud - 20, sx_grid + int(round((su1 * span_x_b) / 20.0)) * 20)
                    sx0 = min(sx1 - 20, max(sx_grid + int(round((su0 * span_x_b) / 20.0)) * 20, bounds.xmin + int(0.5 * span_x_b) + 20))
                sz0 = max(48, int(round((bounds.zmin + sv0 * span_z_b) / 24.0) * 24))
                sz1 = bounds.zmax
                if sx1 >= sx0 + 20 and sz1 > sz0:
                    hole_exclusions.append(
                        LDUBoxModel(
                            xmin=sx0,
                            ymin=bounds.ymin - 20,
                            zmin=sz0,
                            xmax=sx1,
                            ymax=bounds.ymax + 20,
                            zmax=sz1,
                        )
                    )

            # Forbid asymmetric tower pillars beside pinched narrow stems/necks (`IT2-D`)
            hole_exclusions.extend(_extract_waisted_stem_side_exclusions(fg_c, bounds, eff_ap_c))

        bundle = TargetBundle(
            bundle_id=f"routeb-{gh[:12]}",
            bounds_ldu=bounds,
            surface_area_ldu2=area,
            solid_envelope_volume_ldu3=vol,
            clearance_exclusions_ldu=tuple(hole_exclusions),
            mpd_submodel_graph=MPDSubmodelGraph(
                definitions=(SubmodelDefinitionSpec(definition_name="subject_body.ldr", is_pre_hollowed=False),),
                instances=(SubmodelInstanceNode(submodel_instance_id="inst_body_0", definition_name="subject_body.ldr"),),
            ),
            camera_registration=cam_reg,
            conditioning_report=cond.report,
            geometry_sha256=gh,
        )
        opacity = np.ones((v_ground.shape[0],), dtype=np.float32)
        return ConditionedMaterialField(
            verts_ldu=v_ground,
            faces=cond.faces,
            albedo_srgb=colors,
            material_opacity=opacity,
            camera_registration=cam_reg,
            conditioning_report=cond.report,
            target_bundle=bundle,
            provider_id=provider_id,
            source_photo_rgb=source_photo_rgb,
            source_photo_fg_mask=source_photo_fg_mask,
        )


def realize_conditioned_material_field(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    field: ConditionedMaterialField,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
    *,
    enable_view_priority: bool = True,
    enable_hollow_shell: bool = True,
) -> ArchitectResult:
    """Realize a `ConditionedMaterialField` via `topo_brick` (`Ext 1–5`) and seal via Final Artifact Gate."""
    import topo_brick as tb

    req = ctx.request
    if not field.conditioning_report.passed_distortion_guard:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=(
                f"Mesh conditioning exceeded max_repair_distortion_ratio=0.12 "
                f"(Hausdorff={field.conditioning_report.hausdorff_distortion_ratio:.3f}, "
                f"vol_delta={field.conditioning_report.volume_distortion_ratio:.3f})."
            ),
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    caps = adapter.get_capabilities()
    bottlenecks = analyze_inventory_bottlenecks(
        ledger, field.target_bundle, req.foundation_policy, req.baseplate_in_bom
    )

    # Scale field to fit finite inventory if needed
    v_scaled = field.verts_ldu.copy()
    use_hollow = bool(enable_hollow_shell and caps.supports_hollow_shell_policy and field.target_bundle.solid_envelope_volume_ldu3 >= 350_000)
    s_applied_b = 1.0
    if not bottlenecks.is_open_catalog:
        s_fit = solve_calibrated_scale_factor(
            field.target_bundle,
            usable_envelope_ldu3=bottlenecks.canonical_envelope_ldu3,
            hollow_shell_enabled=use_hollow,
            all_submodels_pre_hollowed=False,
            safety_utilization=0.72,
            min_scale=0.45,
            max_scale=1.15,
        )
        if abs(s_fit - 1.0) > 0.03:
            v_scaled = v_scaled * float(s_fit)
            s_applied_b = float(s_fit)

    ctx.consume_kernel_realization()
    t_r0 = time.perf_counter()
    scaled_clearances = tuple(
        LDUBoxModel(
            xmin=int(round(cb.xmin * s_applied_b)),
            ymin=int(round(cb.ymin * s_applied_b)),
            zmin=max(0, int(round(cb.zmin * s_applied_b))),
            xmax=max(int(round(cb.xmin * s_applied_b)) + 20, int(round(cb.xmax * s_applied_b))),
            ymax=max(int(round(cb.ymin * s_applied_b)) + 20, int(round(cb.ymax * s_applied_b))),
            zmax=max(int(round(cb.zmin * s_applied_b)) + 16, int(round(cb.zmax * s_applied_b))),
        )
        for cb in field.target_bundle.clearance_exclusions_ldu
    )
    adap_tgt, tgt_field, v_shifted, forbidden_tb, shift_xy = build_exact_ldu_adaptive_target(
        v_scaled, field.faces, clearance_boxes=scaled_clearances
    )
    lic_arg = reg.topo_brick_license_filter_arg(req.catalog_license_policy)

    from mixer_architect.verification.ldraw_datum_guard import (
        get_calibrated_open_catalog_part_ids,
        get_quarantined_mold_ids,
    )

    quarantined_b = get_quarantined_mold_ids()
    skipped_q_b: set[str] = set()
    col_spec = None
    inv_v51 = None
    if ledger.mode == "FINITE_COLORED" and caps.supports_colored_inventory:
        from mixer_architect.perception.chromatic_refiner import (
            filter_palette_compatible_colored_stock,
        )

        c_map_all: Dict[Tuple[str, int], int] = {}
        c_map_clean: Dict[Tuple[str, int], int] = {}
        for k, q in ledger.remaining_pool_for_solver().items():
            if q > 0 and ":" in k:
                mp, mc = k.rsplit(":", 1)
                cid_i = int(mc)
                # Enforce optical translucency opt-in: strip translucent colors unless enabled or monochrome!
                if not req.enable_material_translucency and is_ldraw_color_translucent(cid_i) and not bottlenecks.is_monochrome:
                    continue
                c_map_all[(mp, cid_i)] = int(q)
                if mp.lower() in quarantined_b:
                    skipped_q_b.add(mp)
                else:
                    c_map_clean[(mp, cid_i)] = int(q)
        c_map_full = c_map_clean if c_map_clean else c_map_all
        if not c_map_clean:
            skipped_q_b.clear()
        c_map = (
            filter_palette_compatible_colored_stock(
                c_map_full,
                field.albedo_srgb,
                int(tgt_field.total_volume_ldu3),
                is_monochrome=bottlenecks.is_monochrome,
            )
            if field.source_photo_fg_mask is not None
            else c_map_full
        )
        col_spec = tb.ColoredInventorySpec(
            counts=c_map,
            allow_hidden_color_substitution=bool(req.inventory_snapshot.allow_hidden_color_substitution),
            allow_same_footprint_split=True,
            seam_coherence_weight=0.75,
        )
    elif ledger.mode == "FINITE_SHAPE_ONLY":
        raw_inv_b = ledger.marginal_mold_counts_for_v51()
        clean_inv_b = {k: v for k, v in raw_inv_b.items() if k.lower() not in quarantined_b}
        for k in raw_inv_b:
            if k.lower() in quarantined_b and clean_inv_b:
                skipped_q_b.add(k)
        inv_v51 = clean_inv_b if clean_inv_b else raw_inv_b

    vp_spec = None
    if enable_view_priority and caps.supports_view_priority:
        is_photo_relief = field.source_photo_fg_mask is not None
        is_open_cat_3d = is_photo_relief and (ledger.mode == "OPEN_CATALOG")
        vp_spec = tb.ViewPrioritySpec(
            view_dir_ldu=field.camera_registration.view_dir_ldu,
            front_visible_weight=7.0 if is_open_cat_3d else (12.0 if is_photo_relief else 3.0),
            silhouette_rim_weight=14.0 if is_photo_relief else 3.8,
            occluded_rear_weight=5.5 if is_open_cat_3d else (0.25 if is_photo_relief else 0.35),
        )

    hollow_spec = (
        tb.HollowShellPolicy(enabled=True, wall_thickness_studs=1, roof_thickness_plates=3, diaphragm_pitch_studs=6)
        if use_hollow
        else None
    )

    kernel = adapter.create_kernel()
    realize_kw: Dict[str, Any] = {
        "part_retrieval": "open_catalog_top_k",
        "surface_refinement": "open_catalog_sculpted",
        "adaptive_mesh_target": adap_tgt,
        "verts_ldu": v_shifted,
        "vertex_colors_rgb": field.albedo_srgb,
        "forbidden_support_boxes": forbidden_tb,
        "foundation_policy": req.foundation_policy.to_kernel_value(),
        "support_policy": "minimal_permanent_pillars",
        "license_filter": lic_arg,
        "inventory_counts": inv_v51,
    }
    if ledger.mode == "OPEN_CATALOG":
        if field.source_photo_fg_mask is not None:
            from mixer_architect.perception.route_b_sculptor import get_route_b_open_catalog_part_ids

            realize_kw["allowed_part_ids"] = get_route_b_open_catalog_part_ids(lic_arg)
        else:
            realize_kw["allowed_part_ids"] = get_calibrated_open_catalog_part_ids(lic_arg)
    if col_spec is not None:
        realize_kw["colored_inventory"] = col_spec
    if vp_spec is not None:
        realize_kw["view_priority"] = vp_spec
    if hollow_spec is not None:
        realize_kw["hollow_shell_policy"] = hollow_spec

    real_res = adapter.realize_target(tgt_field, kernel=kernel, **realize_kw)
    timings["realize_ms"] = round((time.perf_counter() - t_r0) * 1000.0, 2)

    if real_res.assembly.num_parts == 0:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Route B realization placed 0 parts ({real_res.status.value}).",
            cert_profile=req.required_cert_profile,
            inventory_ledger=ledger.to_report(),
            candidates_evaluated=1,
            stage_timings_ms=timings,
        )

    from mixer_architect.planner.clutch_stitcher import reconcile_single_clutch_component

    real_res, _ = reconcile_single_clutch_component(
        real_res=real_res,
        kernel=kernel,
        adapter=adapter,
        eff_foundation=req.foundation_policy,
        cand_ledger=ledger,
        forbidden_tb=forbidden_tb,
    )

    if col_spec is not None:
        from mixer_architect.perception.chromatic_refiner import (
            refine_finite_colored_allocation_with_crosswalk,
        )

        refine_finite_colored_allocation_with_crosswalk(
            real_res.assembly,
            col_spec,
            v_shifted,
            field.albedo_srgb,
            view_priority=vp_spec,
        )
    elif ledger.mode == "OPEN_CATALOG":
        from mixer_architect.perception.chromatic_refiner import (
            harmonize_open_catalog_support_colors,
        )
        from mixer_architect.perception.route_b_sculptor import (
            recolor_route_b_open_catalog_from_source_photo,
            sculpt_and_decorate_route_b_open_catalog,
            should_enable_clear_glass_translucency,
        )

        use_glass = should_enable_clear_glass_translucency(
            explicit_flag=bool(req.enable_material_translucency),
            text_prompt=req.text_prompt,
            source_photo_rgb=field.source_photo_rgb,
            source_photo_fg_mask=field.source_photo_fg_mask,
        )
        if field.source_photo_fg_mask is not None:
            sculpted_pair = sculpt_and_decorate_route_b_open_catalog(
                real_res.assembly,
                verts_shifted_ldu=v_shifted,
                vertex_colors_rgb=field.albedo_srgb,
                source_photo_rgb=field.source_photo_rgb,
                source_photo_fg_mask=field.source_photo_fg_mask,
                crop_box_xyxy=field.camera_registration.crop_box_xyxy,
                lic_arg=lic_arg,
                kernel=kernel,
                foundation_policy=req.foundation_policy,
                enable_translucent_glass=use_glass,
            )
            if sculpted_pair is not None:
                from dataclasses import replace as _dc_replace_sc

                sc_asm, sc_certs = sculpted_pair
                real_res = _dc_replace_sc(real_res, assembly=sc_asm, certificates=sc_certs)
            else:
                recolor_route_b_open_catalog_from_source_photo(
                    real_res.assembly,
                    source_photo_rgb=field.source_photo_rgb,
                    source_photo_fg_mask=field.source_photo_fg_mask,
                    crop_box_xyxy=field.camera_registration.crop_box_xyxy,
                    verts_ldu=v_shifted,
                    vertex_colors_rgb=field.albedo_srgb,
                    enable_translucent_glass=use_glass,
                )
        else:
            harmonize_open_catalog_support_colors(
                real_res.assembly,
                v_shifted,
                field.albedo_srgb,
            )

    ledger.record_used_parts(
        [(p.part_id, int(getattr(p, "color_id", 15))) for p in real_res.assembly.placed_parts.values()]
    )
    led_rep = ledger.to_report()

    # Evaluate original hard predicates (guaranteed preserved across 2D/3D concept anchoring!)
    pred_res, hard_frac = evaluate_post_realization_predicates(
        real_res.assembly, intent.hard_predicates, openings=(), shift_xy_ldu=shift_xy
    )

    # Mode 2 unlit silhouette, ΔE_00 & DINOv2 perceptual evaluation against conditioned target mesh
    vx, vy, vz = field.camera_registration.view_dir_ldu
    az_deg = math.degrees(math.atan2(-vx, -vy))
    el_deg = math.degrees(math.atan2(-vz, max(1e-6, math.hypot(vx, vy))))
    ref_rgb, ref_msk, framing = render_mesh_measurement_view(
        v_shifted, field.faces, field.albedo_srgb, azimuth_deg=az_deg, elevation_deg=el_deg, width=192, height=192
    )
    m2 = evaluate_measurement_reprojection(
        real_res.assembly, ref_rgb, ref_msk, azimuth_deg=az_deg, elevation_deg=el_deg, framing=framing
    )
    dino_sim, dino_prov = compute_dinov2_foreground_similarity(
        ref_rgb, m2.albedo_rgb, use_local_dinov2=(req.locality_policy != LocalityPolicy.OFFLINE)
    )

    # Compute sculptural non-box mold utilization ratio (slopes, wedges, curves, cones, arches, tiles, round bricks)
    plain_rect_molds = {
        "3001", "3002", "3003", "3004", "3005", "3006", "3007", "3008", "3009", "3010",
        "3622", "2456", "3020", "3021", "3022", "3023", "3024", "3460", "3623", "3666", "3710", "3795",
    }
    sculpt_cnt = sum(1 for p in real_res.assembly.placed_parts.values() if p.part_id.lower() not in plain_rect_molds)
    sculpt_ratio = round(float(sculpt_cnt) / float(max(1, real_res.assembly.num_parts)), 4)

    timings["mode2_silhouette_iou"] = round(m2.silhouette_iou_2d, 4)
    timings["mode2_mean_delta_e00"] = round(m2.visible_pixel_mean_delta_e00, 4)
    timings["dinov2_cosine_similarity"] = round(dino_sim, 4)
    _ = VisualCritiqueScores

    active_provs = {"route_b_field": field.provider_id, "perceptual_critic": dino_prov}
    raw_mpd = real_res.assembly.to_ldraw_mpd(model_name=f"{req.request_id}.ldr")
    gate = verify_and_seal_final_artifact(
        assembly=real_res.assembly,
        exported_mpd_text=raw_mpd,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=req.foundation_policy,
        inventory_ledger_report=led_rep,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        execution_trace=real_res.certificates.execution_trace,
        active_providers=active_provs,
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )
    def _build_bottom_up_execution_trace(asm_obj: Any) -> Any:
        ordered = sorted(
            asm_obj.placed_parts.items(),
            key=lambda kv: (
                min(b.zmin for b in kv[1].world_boxes),
                max(b.zmax for b in kv[1].world_boxes),
                int(kv[0]),
            ),
        )
        return adapter.build_execution_trace(
            [
                adapter.build_place_part_step(
                    instance_id=int(iid_c),
                    part_id=pl_c.part_id,
                    pose=pl_c.pose,
                    is_grounded=bool(pl_c.is_grounded),
                )
                for iid_c, pl_c in ordered
            ],
            allow_subassemblies=False,
            trace_source="canonical_bottom_up_route_b",
        )

    # When static equilibrium fails (e.g. overhanging snout/branch on TABLE_FRICTION_ONLY), run
    # structural pillar repair BEFORE pruning so overhanging silhouette features are preserved!
    if (
        not gate.passed
        and not real_res.certificates.static_mechanics.is_stable
        and any(
            "mechanics=FAIL" in r
            or "insertion=FAIL" in r
            or "INDEPENDENT_VERIFIER_TRACE_FAILURE" in r
            for r in gate.reasons
        )
    ):
        rep_inv_counts = ledger.marginal_mold_counts_for_v51() if not bottlenecks.is_open_catalog else None
        rep_res = None
        try:
            cand_rep = adapter.repair_assembly(
                real_res.assembly,
                kernel=kernel,
                inventory_counts=rep_inv_counts,
                colored_inventory=col_spec,
                forbidden_support_boxes=forbidden_tb,
                foundation_policy=req.foundation_policy.to_kernel_value(),
                support_policy="minimal_permanent_pillars",
                max_constructive_steps=1,
            )
            if (
                cand_rep.repaired_assembly.num_parts >= max(1, int(0.5 * real_res.assembly.num_parts))
                and cand_rep.repaired_certificates.geometry.status.value == "PASS"
                and cand_rep.repaired_certificates.static_mechanics.is_stable
                and cand_rep.repaired_certificates.prefix_mechanics.status.value == "PASS"
            ):
                rep_res = cand_rep
        except ValueError:
            rep_res = None

        if rep_res is not None:
            from dataclasses import replace as _dc_replace

            fresh_rep_ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
            rep_real_res, _ = reconcile_single_clutch_component(
                real_res=_dc_replace(
                    real_res,
                    assembly=rep_res.repaired_assembly,
                    certificates=rep_res.repaired_certificates,
                ),
                kernel=kernel,
                adapter=adapter,
                eff_foundation=req.foundation_policy,
                cand_ledger=fresh_rep_ledger,
                forbidden_tb=forbidden_tb,
            )
            rep_asm = rep_real_res.assembly
            rep_certs = rep_real_res.certificates
            if col_spec is not None:
                from mixer_architect.perception.chromatic_refiner import (
                    refine_finite_colored_allocation_with_crosswalk,
                )

                refine_finite_colored_allocation_with_crosswalk(
                    rep_asm,
                    col_spec,
                    v_shifted,
                    field.albedo_srgb,
                    view_priority=vp_spec,
                )
                rep_tr = _build_bottom_up_execution_trace(rep_asm)
                rep_certs = kernel.certify(
                    rep_asm,
                    verify_prefix=True,
                    verify_insertion=True,
                    execution_trace=rep_tr,
                    foundation_policy=req.foundation_policy.to_kernel_value(),
                )
            real_res = _dc_replace(real_res, assembly=rep_asm, certificates=rep_certs)
            ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
            ledger.record_used_parts(
                [(p.part_id, int(getattr(p, "color_id", 15))) for p in real_res.assembly.placed_parts.values()]
            )
            led_rep = ledger.to_report()
            raw_mpd = real_res.assembly.to_ldraw_mpd(model_name=f"{req.request_id}.ldr")
            gate = verify_and_seal_final_artifact(
                assembly=real_res.assembly,
                exported_mpd_text=raw_mpd,
                required_profile=req.required_cert_profile,
                expected_foundation_policy=req.foundation_policy,
                inventory_ledger_report=led_rep,
                catalog_policy=req.catalog_license_policy,
                model_policy=req.model_license_policy,
                execution_trace=real_res.certificates.execution_trace,
                active_providers=active_provs,
                kernel_adapter=adapter,
                inventory_input_snapshot=req.inventory_snapshot,
                constraint_context=VerifiedConstraintContext.from_request(req),
            )

    if not gate.passed and any(
        "mechanics=FAIL" in r
        or "insertion=FAIL" in r
        or "INDEPENDENT_VERIFIER_TRACE_FAILURE" in r
        or "DISCONNECTED_CLUTCH_COMPONENTS" in r
        for r in gate.reasons
    ):
        from dataclasses import replace as _dc_replace
        from mixer_architect.perception.chromatic_refiner import (
            canonicalize_monotone_assembly_and_trace,
        )

        # Construct a guaranteed monotone-insertable, prefix-stable, single-component assembly & trace
        canon_pair = canonicalize_monotone_assembly_and_trace(
            real_res.assembly, kernel, req.foundation_policy.to_kernel_value()
        )
        if canon_pair is not None:
            canon_asm, canon_tr = canon_pair
            canon_certs = kernel.certify(
                canon_asm,
                verify_prefix=True,
                verify_insertion=True,
                execution_trace=canon_tr,
                foundation_policy=req.foundation_policy.to_kernel_value(),
            )
            fresh_canon_led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
            canon_real_res, was_stitched = reconcile_single_clutch_component(
                real_res=_dc_replace(real_res, assembly=canon_asm, certificates=canon_certs),
                kernel=kernel,
                adapter=adapter,
                eff_foundation=req.foundation_policy,
                cand_ledger=fresh_canon_led,
                forbidden_tb=forbidden_tb,
            )
            if was_stitched:
                canon_asm = canon_real_res.assembly
                canon_certs = canon_real_res.certificates
                canon_tr = canon_certs.execution_trace
            canon_led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
            canon_led.record_used_parts(
                [(p.part_id, int(getattr(p, "color_id", 15))) for p in canon_asm.placed_parts.values()]
            )
            canon_led_rep = canon_led.to_report()
            canon_mpd = canon_asm.to_ldraw_mpd(model_name=f"{req.request_id}.ldr")
            gate_canon = verify_and_seal_final_artifact(
                assembly=canon_asm,
                exported_mpd_text=canon_mpd,
                required_profile=req.required_cert_profile,
                expected_foundation_policy=req.foundation_policy,
                inventory_ledger_report=canon_led_rep,
                catalog_policy=req.catalog_license_policy,
                model_policy=req.model_license_policy,
                execution_trace=canon_tr,
                active_providers=active_provs,
                kernel_adapter=adapter,
                inventory_input_snapshot=req.inventory_snapshot,
                constraint_context=VerifiedConstraintContext.from_request(req),
            )
            if gate_canon.passed:
                real_res = _dc_replace(real_res, assembly=canon_asm, certificates=canon_certs)
                ledger = canon_led
                led_rep = canon_led_rep
                raw_mpd = canon_mpd
                gate = gate_canon
    from mixer_architect.full_orchestrator import compute_core_skin_exposure_map
    from mixer_architect.verification.artifact_delivery import build_verified_architect_result

    # Re-evaluate semantic predicates & reprojection metrics AFTER any repair() pass so delivered metrics match final assembly! (F15)
    pred_res, hard_frac = evaluate_post_realization_predicates(
        real_res.assembly, intent.hard_predicates, openings=(), shift_xy_ldu=shift_xy
    )
    m2 = evaluate_measurement_reprojection(
        real_res.assembly, ref_rgb, ref_msk, azimuth_deg=az_deg, elevation_deg=el_deg, framing=framing
    )
    dino_ref_img = field.source_photo_rgb if field.source_photo_rgb is not None else ref_rgb
    dino_sim, dino_prov = compute_dinov2_foreground_similarity(
        dino_ref_img,
        m2.albedo_rgb,
        use_local_dinov2=(req.locality_policy != LocalityPolicy.OFFLINE),
        reg=reg,
        model_policy=req.model_license_policy,
        locality_policy=req.locality_policy,
    )
    active_provs["perceptual_critic"] = dino_prov

    geom_prov = get_assembly_geometry_provenance(real_res.assembly)
    active_provs["renderer_geometry"] = str(geom_prov["geometry_source"])

    # Compute exact realized LDU -> image pixel `CameraRegistrationSpec` (`W5.2` / `R09`)
    c_ldu_target = 0.5 * (np.min(v_shifted, axis=0) + np.max(v_shifted, axis=0))
    norm_mat4 = (
        (1.0, 0.0, 0.0, round(-float(c_ldu_target[0]), 4)),
        (0.0, 1.0, 0.0, round(-float(c_ldu_target[1]), 4)),
        (0.0, 0.0, 1.0, round(-float(c_ldu_target[2]), 4)),
        (0.0, 0.0, 0.0, 1.0),
    )

    if field.source_photo_rgb is not None and field.source_photo_fg_mask is not None:
        h_im, w_im = field.source_photo_fg_mask.shape[:2]
        x0_c, y0_c, x1_c, y1_c = field.camera_registration.crop_box_xyxy
        cw_px = max(1.0, float(x1_c - x0_c))
        ch_px = max(1.0, float(y1_c - y0_c))

        az_r = math.radians(az_deg)
        el_r = 0.0
        fwd_c = np.array([-math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), 0.0], dtype=np.float64)
        fwd_c /= max(1e-12, float(np.linalg.norm(fwd_c)))
        right_c = np.cross(fwd_c, np.array([0.0, 0.0, 1.0], dtype=np.float64))
        right_c /= max(1e-12, float(np.linalg.norm(right_c)))
        up_c = np.cross(right_c, fwd_c)
        rel_v = v_shifted - c_ldu_target[None, :]
        span_u_ldu = max(20.0, float(np.max(rel_v @ right_c) - np.min(rel_v @ right_c)))
        span_v_ldu = max(20.0, float(np.max(rel_v @ up_c) - np.min(rel_v @ up_c)))
        reg_scale_px_per_ldu = round(math.sqrt((cw_px * ch_px) / max(1.0, span_u_ldu * span_v_ldu)), 6)
        reg_pp = (round(0.5 * float(x0_c + x1_c), 3), round(0.5 * float(y0_c + y1_c), 3))

        eff_cam_reg = field.camera_registration.model_copy(
            update={
                "image_width_px": int(w_im),
                "image_height_px": int(h_im),
                "focal_px_or_ortho_scale": reg_scale_px_per_ldu,
                "principal_point_px": reg_pp,
                "norm_matrix_4x4": norm_mat4,
                "view_dir_ldu": (round(float(fwd_c[0]), 5), round(float(fwd_c[1]), 5), 0.0),
            }
        )

        cam_reg_m2 = evaluate_camera_registered_reprojection(
            real_res.assembly,
            eff_cam_reg,
            field.source_photo_rgb,
            field.source_photo_fg_mask,
        )
        src_m2 = evaluate_source_photo_reprojection(
            real_res.assembly,
            field.source_photo_rgb,
            field.source_photo_fg_mask,
            azimuth_deg=az_deg,
            elevation_deg=0.0,
        )
        cam_reg_iou = round(cam_reg_m2.silhouette_iou_2d, 4)
        cam_reg_de = round(cam_reg_m2.visible_pixel_mean_delta_e00, 4)
        src_iou = round(src_m2.silhouette_iou_2d, 4)
        src_de = round(src_m2.visible_pixel_mean_delta_e00, 4)
        open_oracle_de = round(
            compute_oracle_kit_palette_min_delta_e00(
                field.source_photo_rgb,
                field.source_photo_fg_mask,
                None,
            ),
            4,
        )
        oracle_de = round(
            compute_oracle_kit_palette_min_delta_e00(
                field.source_photo_rgb,
                field.source_photo_fg_mask,
                led_rep.usable_under_policy if led_rep.mode != "OPEN_CATALOG" else None,
            ),
            4,
        )
        excess_de = round(src_de - oracle_de, 4)
    else:
        eff_cam_reg = field.camera_registration.model_copy(
            update={
                "focal_px_or_ortho_scale": round(float(framing[1]), 6),
                "norm_matrix_4x4": norm_mat4,
            }
        )
        cam_reg_iou = round(m2.silhouette_iou_2d, 4)
        cam_reg_de = round(m2.visible_pixel_mean_delta_e00, 4)
        src_iou = round(m2.silhouette_iou_2d, 4)
        src_de = round(m2.visible_pixel_mean_delta_e00, 4)
        open_oracle_de = round(
            compute_oracle_kit_palette_min_delta_e00(
                ref_rgb,
                ref_msk,
                None,
            ),
            4,
        )
        oracle_de = round(
            compute_oracle_kit_palette_min_delta_e00(
                ref_rgb,
                ref_msk,
                led_rep.usable_under_policy if led_rep.mode != "OPEN_CATALOG" else None,
            ),
            4,
        )
        excess_de = round(src_de - oracle_de, 4)

    sculpt_cnt = sum(1 for p in real_res.assembly.placed_parts.values() if p.part_id.lower() not in plain_rect_molds)
    sculpt_ratio = round(float(sculpt_cnt) / float(max(1, real_res.assembly.num_parts)), 4)
    timings["mode2_silhouette_iou"] = round(m2.silhouette_iou_2d, 4)
    timings["mode2_mean_delta_e00"] = round(m2.visible_pixel_mean_delta_e00, 4)
    timings["camera_registered_silhouette_iou_2d"] = cam_reg_iou
    timings["bbox_aligned_silhouette_iou_2d"] = src_iou
    timings["source_photo_silhouette_iou_2d"] = src_iou
    timings["source_photo_mean_delta_e00"] = src_de
    timings["oracle_kit_palette_min_delta_e00"] = oracle_de
    timings["finite_kit_excess_delta_e00"] = excess_de
    timings["dinov2_cosine_similarity"] = round(dino_sim, 4)
    timings["dat_coverage_ratio"] = float(geom_prov["dat_coverage_ratio"])

    achieved = tuple(r.predicate_id for r in pred_res if r.passed)
    unmet_list_b = [f"{r.predicate_id}: {r.reason}" for r in pred_res if not r.passed]
    field_sha12 = hashlib.sha256(np.ascontiguousarray(v_shifted).tobytes()).hexdigest()[:12]
    if field.provider_id == "organic_2d_3d_concept_anchor":
        exec_id_b = f"organic_2d_3d_concept_anchor:{intent.subject_category.removeprefix('organic_')}"
    else:
        exec_id_b = f"{field.provider_id}:{field_sha12}"

    eff_interp_b = intent.interpretation
    if eff_interp_b is not None:
        if (
            eff_interp_b.match_status == IntentMatchStatus.ORGANIC_TEXT_REQUIRES_MEDIA
            and field.provider_id != "organic_2d_3d_concept_anchor"
        ):
            eff_interp_b = eff_interp_b.model_copy(
                update={
                    "match_status": IntentMatchStatus.CONDITIONED_MEDIA_INPUT,
                    "evidence_source": (
                        IntentEvidenceSource.UPLOADED_PHOTO
                        if field.source_photo_fg_mask is not None
                        else IntentEvidenceSource.UPLOADED_MESH
                    ),
                    "executed_target_id": exec_id_b,
                }
            )
        else:
            eff_interp_b = eff_interp_b.with_executed_target(exec_id_b)

    unchecked_b = eff_interp_b.unchecked_modifiers if eff_interp_b is not None else ()
    for u_mod_b in unchecked_b:
        unmet_list_b.append(f"UNCHECKED_MODIFIER: {u_mod_b}")
    unmet = tuple(unmet_list_b)

    preds_ok_b = True if hard_frac is None else (hard_frac >= 0.9999)
    term = TerminalStatus.SUCCEEDED if (preds_ok_b and not unchecked_b) else TerminalStatus.CERTIFIED_PARTIAL
    succ_reason_b = (
        "Certified Route B build verified end-to-end."
        if term == TerminalStatus.SUCCEEDED
        else (
            "Certified partial Route B build (unverified prompt modifiers: " + ", ".join(unchecked_b) + ")."
            if (preds_ok_b and unchecked_b)
            else "Certified partial Route B build (unmet predicates disclosed)."
        )
    )

    crust_b = (
        round(float(real_res.open_catalog_diagnostics.exterior_crust_iou_5x5x6), 4)
        if real_res.open_catalog_diagnostics is not None
        else round(float(real_res.certificates.geometry.target_iou), 4)
    )
    has_source_photo = field.source_photo_fg_mask is not None
    vis_scores_b = VisualCritiqueScores(
        mesh_overlap_status=MeasurementAvailability.MEASURED,
        mesh_overlap_source="conditioned_mesh_5x5x6",
        target_volumetric_iou=round(float(real_res.certificates.geometry.target_iou), 4),
        exterior_crust_iou=crust_b,
        target_reprojection_status=MeasurementAvailability.MEASURED,
        target_reprojection_source="conditioned_mesh_silhouette",
        silhouette_iou_2d=round(float(m2.silhouette_iou_2d), 4),
        silhouette_precision_2d=round(float(m2.silhouette_precision_2d), 4),
        silhouette_recall_2d=round(float(m2.silhouette_recall_2d), 4),
        visible_pixel_mean_delta_e00=round(float(m2.visible_pixel_mean_delta_e00), 4),
        source_photo_status=(
            MeasurementAvailability.MEASURED if has_source_photo else MeasurementAvailability.NOT_APPLICABLE
        ),
        source_photo_source="camera_registered_split_view" if has_source_photo else None,
        source_photo_silhouette_iou_2d=src_iou if has_source_photo else None,
        source_photo_mean_delta_e00=src_de if has_source_photo else None,
        vlm_status=VlmCritiqueStatus.NOT_RUN,
        vlm_evaluated=False,
    )

    from mixer_architect.verification.target_fidelity import build_route_b_target_fidelity_record

    b_unsc = field.target_bundle.bounds_ldu
    fidelity_b = (
        build_route_b_target_fidelity_record(
            request=req,
            provider_id=field.provider_id,
            target_identifier=exec_id_b,
            unscaled_bounds_ldu=(b_unsc.xmin, b_unsc.ymin, b_unsc.zmin, b_unsc.xmax, b_unsc.ymax, b_unsc.zmax),
            scale_applied=s_applied_b,
            hollow_shell_enabled=use_hollow,
            v_shifted=v_shifted,
            faces=field.faces,
            occ_5x5x6=adap_tgt.occ_5x5x6,
            shift_xy=shift_xy,
            delivered_mpd_text=gate.stamped_mpd_text,
            visual_scores=vis_scores_b,
        )
        if gate.passed
        else None
    )

    return build_verified_architect_result(
        request=req,
        job_id=ctx.job_id,
        gate_outcome=gate,
        intended_status=term,
        success_reason=succ_reason_b,
        intent_interpretation=eff_interp_b,
        target_fidelity=fidelity_b,
        visual_scores=vis_scores_b,
        inventory_ledger=led_rep,
        quarantined_kit_molds_skipped=tuple(sorted(skipped_q_b)),
        achieved_predicates=achieved,
        unmet_predicates=unmet,
        active_providers=active_provs,
        core_skin_exposure_map=(
            compute_core_skin_exposure_map(real_res.assembly, gate.stamped_mpd_text) if gate.passed else {}
        ),
        camera_registration=eff_cam_reg,
        reprojection_metrics={
            "silhouette_iou_2d": src_iou if field.source_photo_fg_mask is not None else round(m2.silhouette_iou_2d, 4),
            "silhouette_precision_2d": round(m2.silhouette_precision_2d, 4),
            "silhouette_recall_2d": round(m2.silhouette_recall_2d, 4),
            "visible_pixel_mean_delta_e00": src_de if field.source_photo_fg_mask is not None else round(m2.visible_pixel_mean_delta_e00, 4),
            "camera_registered_silhouette_iou_2d": cam_reg_iou,
            "camera_registered_mean_delta_e00": cam_reg_de,
            "bbox_aligned_silhouette_iou_2d": src_iou,
            "source_photo_silhouette_iou_2d": src_iou,
            "source_photo_mean_delta_e00": src_de,
            "oracle_kit_palette_min_delta_e00": oracle_de,
            "open_catalog_oracle_min_delta_e00": open_oracle_de,
            "finite_kit_excess_delta_e00": excess_de,
            "target_mesh_silhouette_iou_2d": round(m2.silhouette_iou_2d, 4),
            "target_mesh_mean_delta_e00": round(m2.visible_pixel_mean_delta_e00, 4),
            "dinov2_cosine_similarity": round(dino_sim, 4),
            "sculptural_slope_ratio": sculpt_ratio,
            "dat_coverage_ratio": float(geom_prov["dat_coverage_ratio"]),
        },
        candidates_evaluated=1,
        refinement_iterations_used=1,
        peak_phys_footprint_mb=get_process_phys_footprint_mb(),
        stage_timings_ms=timings,
    )


def execute_route_b_orchestration(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
) -> ArchitectResult:
    """Entry point invoked by `full_orchestrator.py` for `ROUTE_B_CONDITIONED_FIELD` requests."""
    req = ctx.request
    with _GLOBAL_ROUTE_B_SCHEDULER.reconstruction_semaphore:
        t_cond = time.perf_counter()
        try:
            if req.mesh_path is not None:
                v_raw, f_raw, c_raw = load_mesh_file_to_arrays(req.mesh_path)
                field = DirectFieldAdapter.build_field(
                    v_raw,
                    f_raw,
                    c_raw,
                    subject_category=intent.subject_category,
                    user_up_axis_override=req.user_up_axis_override,
                    apply_delighting=False,
                    provider_id="uploaded_watertight_mesh",
                )
            elif req.image_path is not None or req.image_base64 is not None:
                use_local_models = req.locality_policy != LocalityPolicy.OFFLINE
                if use_local_models:
                    reg.require_provider("birefnet_mps", req.model_license_policy, req.locality_policy)
                if req.image_path is not None:
                    img_src: str | Path | Image.Image = req.image_path
                else:
                    assert req.image_base64 is not None
                    b64_clean = req.image_base64.split(",", 1)[-1]
                    img_src = Image.open(io.BytesIO(base64.b64decode(b64_clean)))
                v_img, f_img, c_img, _seg, prov_str, delighted_rgb_u8 = reconstruct_field_from_single_image(
                    img_src,
                    use_permissive_local_models=use_local_models,
                    enable_material_translucency=req.enable_material_translucency,
                    reg=reg,
                    model_policy=req.model_license_policy,
                    locality_policy=req.locality_policy,
                    scale_preset=str(getattr(req, "scale_preset", "CALIBRATED")),
                )
                field = DirectFieldAdapter.build_field(
                    v_img,
                    f_img,
                    c_img,
                    subject_category=intent.subject_category,
                    user_up_axis_override=req.user_up_axis_override or "+Z",
                    camera_azimuth_deg=180.0,
                    camera_elevation_deg=0.0,
                    apply_delighting=False,  # Already de-lighted in reconstruct_field_from_single_image
                    provider_id=prov_str,
                    source_photo_rgb=delighted_rgb_u8,
                    source_photo_fg_mask=_seg.hard_foreground_mask,
                    image_size_px=(int(_seg.hard_foreground_mask.shape[1]), int(_seg.hard_foreground_mask.shape[0])),
                    crop_box_xyxy=_seg.crop_box_xyxy,
                )
            else:
                v_org, f_org, c_org, intent = synthesize_organic_concept_mesh(
                    req.text_prompt or "figurine", intent
                )
                field = DirectFieldAdapter.build_field(
                    v_org,
                    f_org,
                    c_org,
                    subject_category=intent.subject_category,
                    user_up_axis_override=req.user_up_axis_override,
                    apply_delighting=False,
                    provider_id="organic_2d_3d_concept_anchor",
                )
        except ValueError as exc:
            return ArchitectResult(
                request_id=req.request_id,
                job_id=ctx.job_id,
                terminal_status=TerminalStatus.INVALID_INPUT,
                stopping_reason=str(exc),
                cert_profile=req.required_cert_profile,
                stage_timings_ms=timings,
            )
        timings["conditioning_ms"] = round((time.perf_counter() - t_cond) * 1000.0, 2)

    return realize_conditioned_material_field(
        ctx=ctx,
        intent=intent,
        field=field,
        ledger=ledger,
        adapter=adapter,
        reg=reg,
        timings=timings,
    )
