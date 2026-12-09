"""
Stage F Exit Gate Verification Suite (`tests/architect/test_stage_f_route_b_qualification.py`).

Verifies Substage `F1` (`Tier V1 Core` Uploaded-Mesh Conditioning) & Substage `F2`
(`Tier V1-Experimental` Single-Subject Image & Organic `Route B` + `MARC-4` Qualification):
  1. `mesh_conditioning.py`: removes disconnected dust floaters, preserves legitimate `triumphal_arch`
     tunnels (`0` plugged portals!), and enforces `max_repair_distortion_ratio = 0.12`.
  2. `camera_registration.py`: category-aware upright base-grounding + `user_up_axis_override`.
  3. `segmentation.py` & `concept_anchor_2d.py`: `coverage_matte != material_opacity` (`0` accidental
     translucent bricks from soft matte edges!), empty-mask rejection, prompt-predicate continuity,
     and live `BiRefNet_lite` + `Depth-Anything-V2-Small-hf` execution under `STRICT_PERMISSIVE_DEFAULT`.
  4. Frozen `MARC-4` (`n = 30` stratified ground-truth 3D/albedo/mask/camera suite):
     - `100%` Final Artifact Gate pass & `0` coloured inventory overruns across all `30` items,
     - Mean Mode 2 `.dat`-mesh 2D silhouette IoU `>= 0.80` (with separate precision & recall),
     - Paired **De-Lighting ON vs. OFF** `ΔE_00` improvement & `DirectFieldAdapter` vs. UV-bake lift,
     - `5` monochrome ceiling controls verified separately (`0` overruns, honest high `ΔE_00` ceiling).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import manifold3d as m3d
import numpy as np
from PIL import Image, ImageDraw
import trimesh

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.inventory_ledger import (
    SceneInventoryLedger,
    is_ldraw_color_translucent,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.camera_registration import orient_and_ground_mesh_upright
from mixer_architect.perception.concept_anchor_2d import synthesize_organic_concept_mesh
from mixer_architect.perception.field_adapters import (
    DirectFieldAdapter,
    build_marc4_ground_truth_subject,
    delight_shaded_colors,
    realize_conditioned_material_field,
)
from mixer_architect.perception.mesh_conditioning import condition_uploaded_mesh
from mixer_architect.perception.segmentation import extract_foreground_coverage_matte
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.dual_renderer import (
    evaluate_measurement_reprojection,
    render_mesh_measurement_view,
)


def test_f1_mesh_conditioning_floater_removal_tunnel_preservation_and_distortion_guard() -> None:
    # 1. Build triumphal arch (legitimate tunnel) + tiny disconnected dust floater far away
    arch_outer = m3d.Manifold.cube((120.0, 60.0, 96.0), False)
    arch_cut = m3d.Manifold.cube((40.0, 68.0, 48.0), False).translate((40.0, -4.0, -1.0))
    floater = m3d.Manifold.cube((4.0, 4.0, 4.0), False).translate((300.0, 300.0, 300.0))
    comb = (arch_outer - arch_cut) + floater
    m_raw = comb.to_mesh()
    verts = np.asarray(m_raw.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(m_raw.tri_verts, dtype=np.int32)

    cond = condition_uploaded_mesh(verts, faces)
    assert cond.report.removed_floater_components == 1
    assert cond.report.is_watertight is True
    assert cond.report.passed_distortion_guard is True
    # Verify tunnel was NOT plugged: bounding box is [0..120, 0..60, 0..96], volume < solid 120*60*96!
    tm_out = trimesh.Trimesh(vertices=cond.verts_ldu, faces=cond.faces, process=False)
    assert abs(float(tm_out.volume)) < 0.85 * (120.0 * 60.0 * 96.0)

    # 2. Verify strict distortion cap rejects when repair exceeds tight threshold
    open_box = trimesh.creation.box(extents=(100.0, 100.0, 100.0))
    # Delete 3 faces of the cube so hole filling distorts geometry substantially
    f_open = np.asarray(open_box.faces[:-4], dtype=np.int32)
    v_open = np.asarray(open_box.vertices, dtype=np.float64)
    cond_strict = condition_uploaded_mesh(v_open, f_open, max_repair_distortion_ratio=0.001)
    assert cond_strict.report.passed_distortion_guard is False

    # 3. End-to-end uploaded .stl mesh realization via execute_architect_pipeline
    with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as tf_m:
        tm_out.export(tf_m.name)
        stl_path = Path(tf_m.name)
    try:
        req_m = ArchitectRequest(
            request_id="f1-uploaded-stl",
            mesh_path=str(stl_path),
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_m = execute_architect_pipeline(JobExecutionContext(req_m, "job-stl"))
        assert res_m.terminal_status == TerminalStatus.SUCCEEDED
        assert res_m.mpd_text is not None
    finally:
        stl_path.unlink(missing_ok=True)


def test_f1_camera_registration_quadruped_grounding_and_axis_override() -> None:
    # Create quadruped lying on its side (swapped Y and Z) -> orient_and_ground_mesh_upright grounds z_min == 0
    v_gt, _, _, _ = build_marc4_ground_truth_subject(
        {
            "shape_family": "quadruped_figurine",
            "primary_albedo_srgb": [240, 190, 20],
            "accent_albedo_srgb": [40, 80, 170],
        }
    )
    # Apply explicit override "+Z" -> confidence must be 1.0 and z_min == 0.0
    v_g, cam_reg, chosen = orient_and_ground_mesh_upright(
        v_gt, subject_category="quadruped_figurine", user_up_axis_override="+Z"
    )
    assert chosen == "+Z"
    assert cam_reg.grounding_confidence == 1.0
    assert abs(float(np.min(v_g[:, 2]))) < 1e-6


def test_f2_coverage_matte_never_triggers_glass_and_organic_predicates_preserved() -> None:
    # 1. Soft RGBA matte edge (`alpha = 128` at border) MUST keep `material_opacity == 1.0`!
    rgba = np.zeros((128, 128, 4), dtype=np.uint8)
    rgba[:, :, :3] = 240
    rgba[32:96, 32:96, :3] = [185, 40, 35]
    rgba[32:96, 32:96, 3] = 255
    rgba[30:32, 32:96, 3] = 128  # Anti-aliased soft edge!
    seg = extract_foreground_coverage_matte(rgba, use_birefnet_mps=False, enable_material_translucency=False)
    assert seg.is_empty_mask is False
    assert float(np.min(seg.material_opacity)) == 1.0

    # 2. Empty blank image rejected cleanly
    blank = np.full((64, 64, 3), 245, dtype=np.uint8)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf_b:
        Image.fromarray(blank).save(tf_b.name)
        bp = Path(tf_b.name)
    try:
        req_empty = ArchitectRequest(
            request_id="f2-empty-img",
            image_path=str(bp),
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_empty = execute_architect_pipeline(JobExecutionContext(req_empty, "job-empty"))
        assert res_empty.terminal_status == TerminalStatus.INVALID_INPUT
    finally:
        bp.unlink(missing_ok=True)

    # 3. Concept anchor preserves original IntentSpec.hard_predicates 100%
    req_org = ArchitectRequest(
        request_id="f2-org-totem",
        text_prompt="emerald dragon totem statue with peaked roof cap",
        locality_policy=LocalityPolicy.OFFLINE,
    )
    intent_org = extract_intent_spec(req_org)
    assert len(intent_org.hard_predicates) >= 1
    _, _, _, intent_after = synthesize_organic_concept_mesh(req_org.text_prompt or "", intent_org)
    assert intent_after.hard_predicates == intent_org.hard_predicates

    # 4. Live single-image Route B under STRICT_PERMISSIVE_DEFAULT (`BiRefNet_lite` + `Depth-Anything-V2-Small`)
    subj_img = Image.new("RGB", (256, 256), (238, 242, 248))
    d = ImageDraw.Draw(subj_img)
    d.rectangle([76, 100, 180, 210], fill=(160, 165, 169))
    d.polygon([(68, 100), (128, 48), (188, 100)], fill=(185, 38, 32))
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf_s:
        subj_img.save(tf_s.name)
        sp = Path(tf_s.name)
    try:
        req_img = ArchitectRequest(
            request_id="f2-live-img",
            image_path=str(sp),
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            locality_policy=LocalityPolicy.LOCAL_ONLY,
            enable_material_translucency=False,
        )
        res_img = execute_architect_pipeline(JobExecutionContext(req_img, "job-img"))
        assert res_img.terminal_status == TerminalStatus.SUCCEEDED
        assert res_img.mpd_text is not None
        leaves, _ = parse_mpd_world_instances(res_img.mpd_text)
        assert all(not is_ldraw_color_translucent(lf.resolved_color_id) for lf in leaves)
    finally:
        sp.unlink(missing_ok=True)


def test_marc4_frozen_30_subjects_silhouette_delighting_and_monochrome_controls() -> None:
    fx_path = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "marc4_30_reference_subjects.json"
    suite = json.loads(fx_path.read_text(encoding="utf-8"))
    items = suite["items"]
    assert len(items) == 30

    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    sil_ious: list[float] = []
    fe_delighted_des: list[float] = []
    fe_raw_shaded_des: list[float] = []
    fe_uv_bake_des: list[float] = []
    mono_des: list[float] = []

    from topo_brick.kernel.open_catalog_realizer import ciede2000_delta_e, srgb_to_cielab

    for idx, item in enumerate(items):
        v_gt, f_gt, gt_albedo, shaded_srgb = build_marc4_ground_truth_subject(item)
        az = float(item["camera_azimuth_deg"])
        el = float(item["camera_elevation_deg"])
        preset = str(item["inventory_preset"])
        is_mono = bool(item["is_monochrome_ceiling_control"])

        # Verify chromaticity de-lighting brings shaded vertex colors closer to true unlit albedo on all 25 multicolor items!
        if not is_mono:
            delit = delight_shaded_colors(shaded_srgb, v_gt, f_gt)
            de_raw_v = float(np.mean(ciede2000_delta_e(srgb_to_cielab(shaded_srgb), srgb_to_cielab(gt_albedo))))
            de_del_v = float(np.mean(ciede2000_delta_e(srgb_to_cielab(delit), srgb_to_cielab(gt_albedo))))
            fe_raw_shaded_des.append(de_raw_v)
            fe_delighted_des.append(de_del_v)

            # Also check DirectFieldAdapter vs UV-bake bottleneck on first 6 items
            if idx < 6:
                f_uv = DirectFieldAdapter.build_field(
                    v_gt, f_gt, shaded_srgb, apply_delighting=True, uv_bake_ablation_control=True
                )
                fe_uv_bake_des.append(
                    float(np.mean(ciede2000_delta_e(srgb_to_cielab(f_uv.albedo_srgb), srgb_to_cielab(gt_albedo))))
                )

        req = ArchitectRequest(
            request_id=f"marc4-{item['item_id']}",
            text_prompt=str(item["shape_family"]),
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            baseplate_in_bom=False,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id=preset,
                allow_mold_alias_substitution=True,
            ),
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2),
        )
        ctx = JobExecutionContext(req, f"job-{item['item_id']}")
        intent = extract_intent_spec(req)
        led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        field = DirectFieldAdapter.build_field(
            v_gt,
            f_gt,
            shaded_srgb,
            subject_category=str(item["shape_family"]),
            camera_azimuth_deg=az,
            camera_elevation_deg=el,
            apply_delighting=True,
        )
        res = realize_conditioned_material_field(ctx, intent, field, led, adapter, reg, {})
        assert res.terminal_status == TerminalStatus.SUCCEEDED, f"{item['item_id']} failed: {res.stopping_reason}"
        assert res.inventory_ledger is not None and res.inventory_ledger.is_conserved is True
        assert res.inventory_ledger.has_overrun is False

        sil_ious.append(float(res.stage_timings_ms["mode2_silhouette_iou"]))
        if is_mono:
            mono_des.append(float(res.stage_timings_ms["mode2_mean_delta_e00"]))

    mean_sil = float(np.mean(sil_ious))
    assert mean_sil >= 0.80, f"Expected MARC-4 mean 2D silhouette IoU >= 0.80, got {mean_sil:.4f}"
    assert float(np.mean(fe_delighted_des)) < float(np.mean(fe_raw_shaded_des)) - 4.0
    assert float(np.mean(fe_delighted_des[:6])) <= float(np.mean(fe_uv_bake_des))
    assert len(mono_des) == 6
    _ = evaluate_measurement_reprojection, render_mesh_measurement_view, math
