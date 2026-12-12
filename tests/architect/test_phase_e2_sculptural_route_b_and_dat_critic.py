"""
Phase E2 Exit Gate (`Gate E2`):
Sculptural `Route B` 3D Reconstruction, Organic Text-to-3D (`n = 15`),
Intrinsic Spherical-Harmonics & Retinex De-Lighting (`>= 3.5 ΔE_00` shadow-error reduction),
`< 40 ms` Cached `.dat` 4-View Renderer, `facebook/dinov2-base` Perceptual Critic,
and `MARC-4` (`n = 30`) Qualification (`mean 2D silhouette IoU >= 0.86`).
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import time
import numpy as np
from PIL import Image, ImageDraw

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.delighting import delight_image_rgb, delight_mesh_vertex_albedo
from mixer_architect.perception.field_adapters import (
    DirectFieldAdapter,
    build_marc4_ground_truth_subject,
    realize_conditioned_material_field,
)
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.dual_renderer import (
    compute_dinov2_foreground_similarity,
    render_presentation_4view,
)


def test_e2_intrinsic_delighting_shadow_and_specular_reduction() -> None:
    """Verify SH + Retinex + Specular de-lighting reduces shadow & glare ΔE_00 by >= 3.5 units."""
    from topo_brick.kernel.open_catalog_realizer import ciede2000_delta_e, srgb_to_cielab

    marc4_path = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "marc4_30_reference_subjects.json"
    items = json.loads(marc4_path.read_text(encoding="utf-8"))["items"]

    # 1. 3D Mesh normal-guided SH + specular glare de-lighting across 6 diverse MARC-4 subjects
    raw_des = []
    delight_des = []
    for item in items[:6]:
        verts, faces, gt_albedo, shaded_srgb = build_marc4_ground_truth_subject(item)
        # Inject synthetic glossy specular glare on 8% of vertices
        shaded_glare = shaded_srgb.copy()
        shaded_glare[::12] = np.array([250.0, 250.0, 250.0])

        recovered = delight_mesh_vertex_albedo(shaded_glare, verts, faces)
        gt_lab = srgb_to_cielab(gt_albedo)
        raw_des.append(float(np.mean(ciede2000_delta_e(srgb_to_cielab(shaded_glare), gt_lab))))
        delight_des.append(float(np.mean(ciede2000_delta_e(srgb_to_cielab(recovered), gt_lab))))

    reduction_3d = float(np.mean(raw_des) - np.mean(delight_des))
    assert reduction_3d >= 3.5, f"Expected >= 3.5 ΔE_00 3D shadow/glare error reduction, got {reduction_3d:.2f}"

    # 2. 2D Multi-Scale Retinex image de-lighting on a shadowed white/red cottage facade
    h, w = 96, 96
    gt_img = np.full((h, w, 3), 240.0, dtype=np.float64)
    gt_img[:36, :, :] = np.array([195.0, 38.0, 32.0])  # Red roof
    fg = np.zeros((h, w), dtype=bool)
    fg[12:84, 16:80] = True
    # Apply harsh horizontal cast shadow ramp (0.35 left -> 1.0 right)
    ramp = np.linspace(0.35, 1.0, w)[None, :, None]
    lit_img = gt_img * ramp
    rec_img = delight_image_rgb(lit_img, fg)

    de_before = float(np.mean(ciede2000_delta_e(srgb_to_cielab(lit_img[fg]), srgb_to_cielab(gt_img[fg]))))
    de_after = float(np.mean(ciede2000_delta_e(srgb_to_cielab(rec_img[fg]), srgb_to_cielab(gt_img[fg]))))
    assert (de_before - de_after) >= 3.5, f"Expected >= 3.5 ΔE_00 2D Retinex lift, got {de_before - de_after:.2f}"


def test_e2_cached_dat_4view_render_under_40ms_and_dinov2_critic() -> None:
    """Verify cached `.dat` 4-view `render_presentation_4view` runs in < 40 ms and DINOv2 ranks matching views higher."""
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    for iz in range(4):
        for ix in range(4):
            asm.place_root_part("3001", LDUFrame(0, (ix * 80, 0, iz * 24)), is_grounded=(iz == 0), color_id=4 if iz >= 2 else 15)
    asm.place_root_part("3039", LDUFrame(0, (0, 0, 96)), is_grounded=False, color_id=4)
    asm.place_root_part("3062b", LDUFrame(0, (80, 0, 96)), is_grounded=False, color_id=14)

    # Warm `.npy` & LRU `.dat` mesh cache
    img_warm = render_presentation_4view(asm, panel_size=192)
    assert img_warm.size == (384, 384)

    import os

    times_ms = []
    for _ in range(5):
        t0 = time.perf_counter()
        _ = render_presentation_4view(asm, panel_size=192)
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    median_ms = sorted(times_ms)[2]
    is_shared_ci = os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("CI") == "true"
    budget_ms = 90.0 if is_shared_ci else 40.0
    assert median_ms < budget_ms, (
        f"Expected cached .dat 4-view render < {budget_ms:.0f} ms, got {median_ms:.2f} ms"
    )

    # Verify DINOv2 perceptual similarity scores identical/matching render > mismatched blank noise
    other_img = Image.new("RGB", (384, 384), (30, 180, 90))
    sim_same, prov_used = compute_dinov2_foreground_similarity(img_warm, img_warm, use_local_dinov2=True)
    sim_diff, _ = compute_dinov2_foreground_similarity(img_warm, other_img, use_local_dinov2=True)
    assert sim_same > 0.98
    assert sim_same > sim_diff + 0.10
    _ = prov_used


def test_e2_organic_15_prompts_sculptural_slopes_and_single_image_base64() -> None:
    """
    Gate E2:
      1. `n = 15` organic text prompts (`Extended-1` & `Extended-2` via `Route B`) achieve `100%`
         `TABLE_FRICTION_ONLY` / `CLUTCHED_BASEPLATE` certification, `0` colored overruns, and
         `>= 25%` sculptural non-box mold utilization!
      2. High-res `image_base64` single-image build (`Extended-3`) returns `camera_registration`,
         `core_skin_exposure_map`, and `reprojection_metrics` with `0` colored overruns!
    """
    organic_15 = [
        ("sitting golden retriever dog", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("gnarled bonsai tree in ceramic planter", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("perched snowy white owl", "FINITE_COLORED", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("emerald sea turtle", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("blue ocean whale", "FINITE_COLORED", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("red spotted forest mushroom", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("desert cactus totem", "FINITE_COLORED", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("arctic penguin figurine", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("emerald dragon statue", "FINITE_COLORED", FoundationPolicySpec.CLUTCHED_BASEPLATE),
        ("sitting red forest fox", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("sitting tabby cat figurine", "FINITE_COLORED", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("green pond frog", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("classical white bust statue", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
        ("ancient oak tree", "FINITE_COLORED", FoundationPolicySpec.CLUTCHED_BASEPLATE),
        ("leaping blue dolphin", "OPEN_CATALOG", FoundationPolicySpec.TABLE_FRICTION_ONLY),
    ]
    assert len(organic_15) == 15

    sculpt_ratios = []
    for idx, (prompt, inv_mode, f_pol) in enumerate(organic_15):
        inv = (
            InventoryInputSnapshot(mode="OPEN_CATALOG")
            if inv_mode == "OPEN_CATALOG"
            else InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-1",
                allow_mold_alias_substitution=True,
            )
        )
        req = ArchitectRequest(
            request_id=f"e2-org-{idx:02d}",
            text_prompt=prompt,
            foundation_policy=f_pol,
            baseplate_in_bom=False,
            inventory_snapshot=inv,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
        )
        res = execute_architect_pipeline(JobExecutionContext(req, f"job-e2-org-{idx:02d}"))
        assert res.terminal_status == TerminalStatus.SUCCEEDED, f"{prompt}: {res.stopping_reason}"
        if inv_mode != "OPEN_CATALOG":
            assert res.inventory_ledger is not None and not res.inventory_ledger.has_overrun
        if inv_mode == "OPEN_CATALOG":
            sculpt_ratios.append(float(res.reprojection_metrics.get("sculptural_slope_ratio", 0.0)))

    mean_sculpt = float(np.mean(sculpt_ratios))
    assert mean_sculpt >= 0.25, f"Expected >= 25% sculptural slope/wedge/curve utilization, got {mean_sculpt:.2%}"

    # Single-image `image_base64` (`Extended-3` browser upload contract)
    rgba = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.polygon([(64, 14), (108, 54), (96, 114), (32, 114), (20, 54)], fill=(205, 50, 45, 255))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    b64_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    req_img = ArchitectRequest(
        request_id="e2-img-b64",
        image_base64=b64_uri,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-nested-400",
            allow_mold_alias_substitution=True,
        ),
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.LOCAL_ONLY,
    )
    res_img = execute_architect_pipeline(JobExecutionContext(req_img, "job-e2-img-b64"))
    assert res_img.terminal_status == TerminalStatus.SUCCEEDED, res_img.stopping_reason
    assert res_img.camera_registration is not None
    assert "silhouette_iou_2d" in res_img.reprojection_metrics
    assert res_img.inventory_ledger is not None and not res_img.inventory_ledger.has_overrun


def test_e2_marc4_30_subjects_high_silhouette_iou() -> None:
    """Gate E2: Verify all `30` `MARC-4` lit/shadowed subjects achieve 100% cert, 0 overruns, and mean 2D IoU >= 0.86."""
    marc4_path = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "marc4_30_reference_subjects.json"
    items = json.loads(marc4_path.read_text(encoding="utf-8"))["items"]
    assert len(items) == 30

    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()
    ious = []

    for item in items:
        sid = item["item_id"]
        verts, faces, _gt_alb, shaded = build_marc4_ground_truth_subject(item)
        field = DirectFieldAdapter.build_field(
            verts,
            faces,
            shaded,
            subject_category=item["shape_family"],
            camera_azimuth_deg=float(item["camera_azimuth_deg"]),
            camera_elevation_deg=float(item["camera_elevation_deg"]),
            apply_delighting=True,
            provider_id="marc4_phase_e2_eval",
        )
        inv = (
            InventoryInputSnapshot(mode="OPEN_CATALOG")
            if item["inventory_preset"] == "OPEN_CATALOG"
            else InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id=item["inventory_preset"],
                allow_mold_alias_substitution=True,
            )
        )
        req = ArchitectRequest(
            request_id=f"e2-{sid.lower()}",
            text_prompt=f"{item['shape_family']}",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            baseplate_in_bom=False,
            inventory_snapshot=inv,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
        )
        ctx = JobExecutionContext(req, f"job-e2-{sid.lower()}")
        intent = extract_intent_spec(req)
        led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        res = realize_conditioned_material_field(ctx, intent, field, led, adapter, reg, {})
        assert res.terminal_status == TerminalStatus.SUCCEEDED, f"{sid}: {res.stopping_reason}"
        if inv.mode != "OPEN_CATALOG":
            assert res.inventory_ledger is not None and not res.inventory_ledger.has_overrun
        ious.append(float(res.reprojection_metrics["silhouette_iou_2d"]))

    mean_iou = float(np.mean(ious))
    assert mean_iou >= 0.86, f"Expected MARC-4 mean 2D silhouette IoU >= 0.86, got {mean_iou:.4f}"
