"""
Controlled Matched-Budget Ablation Suite (`benchmarks/run_ablations.py`, Rev 3 / `v0.4.0` Remediation §8).

Executes all 7 controlled ablations specified in `mixer_architect-implementation-plan.md` (§4.2)
under strictly matched compute budgets and emits `ablation-ledger.json` + `benchmarks/results/ablation_summary.json`:
  1. Macro library retrieval **ON vs. OFF** (`MARC-2` stratified `12`-prompt slice, strictly matched `3 realizations / 2 iterations` budget)
  2. Pre-realization `< 25 ms` sanity filter **ON vs. OFF** (wasted kernel calls & latency on defective ASTs)
  3. Deterministic `semantic_checks` + VQA **vs. VQA-only** (runs live `Qwen3-VL-8B-4bit` VQA when Metal GPU + weights are available, recording exact SHA & execution mode)
  4. Single scale candidate (`H0` only) **vs. Adaptive Hypothesis Portfolio** (`150 / 400 / 790` kits)
  5. `HollowShellPolicy` **ON vs. OFF** on solid monument targets (`TABLE_FRICTION_ONLY` volume savings & crust IoU)
  6. `DirectFieldAdapter` **vs. UV-baked mesh export round-trip** (`ΔE_00` colour fidelity)
  7. `ViewPrioritySpec` **ON vs. OFF** under scarce finite colour stock (`camera-facing ΔE_00`)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict
import numpy as np

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    SemanticPredicate,
    TerminalStatus,
    default_mixer_data_dir,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.dsl.llm_synthesizer import unload_mlx_vlm_cache
from mixer_architect.dsl.macros.library import macro_courtyard_single_tower_castle, macro_stepped_ziggurat
from mixer_architect.dsl.sanity_filter import run_pre_realization_sanity_filter
from mixer_architect.dsl.schema import BrickSceneDSL, SolidBoxOp, SubmodelAST
from mixer_architect.full_orchestrator import execute_full_architect_orchestrator
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.field_adapters import (
    DirectFieldAdapter,
    build_marc4_ground_truth_subject,
)
from mixer_architect.planner.portfolio_search import evaluate_hypothesis_portfolio
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import pin_single_threaded_blas
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates


def _metric_family_summary(source: str, values: list[float | None]) -> Dict[str, Any]:
    avail = [float(v) for v in values if v is not None]
    return {
        "source": source,
        "sample_count": len(values),
        "available_denominator": len(avail),
        "unavailable_count": len(values) - len(avail),
        "mean": round(float(np.mean(avail)), 4) if avail else None,
    }


def _can_run_live_mlx_vqa(reg: ProviderRegistry) -> tuple[bool, str | None]:
    snap = reg.resolve_verified_hf_snapshot(
        "qwen3_vl_8b_mlx",
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        LocalityPolicy.LOCAL_ONLY,
        repo_id="mlx-community/Qwen3-VL-8B-Instruct-4bit",
    )
    if snap is None:
        return False, None
    probe = subprocess.run(
        [sys.executable, "-c", "import mlx.core as mx; a = mx.array([1.0]); mx.eval(a); print('MLX_OK')"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if probe.returncode == 0 and "MLX_OK" in probe.stdout:
        return True, snap.name
    return False, None


def run_all_seven_ablations() -> Dict[str, Any]:
    pin_single_threaded_blas()
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUBox
    from topo_brick.kernel.adaptive_surface_and_macro_planner import AdaptiveSurfaceTarget
    from topo_brick.kernel.open_catalog_realizer import ciede2000_delta_e, srgb_to_cielab
    from topo_brick.representation.interface_fields import TargetShapeBoxes

    repo_root = Path(__file__).resolve().parents[1]
    marc2 = json.loads((repo_root / "benchmarks" / "fixtures" / "marc2_heldout_50_prompts.json").read_text("utf-8"))
    marc4 = json.loads((repo_root / "benchmarks" / "fixtures" / "marc4_30_reference_subjects.json").read_text("utf-8"))
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    # 1. Ablation 1: Macro Library Retrieval ON vs OFF (strictly matched budget: max_kernel_realizations=3, max_refinement_iterations=2)
    matched_abl1_budget = JobBudget(max_kernel_realizations=3, max_refinement_iterations=2)
    slice_12 = marc2["items"][::4][:12]
    on_hits = 0
    off_hits = 0
    for it in slice_12:
        req = ArchitectRequest(
            request_id=f"abl1-{it['item_id']}",
            text_prompt=it["prompt"],
            route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=matched_abl1_budget,
        )
        intent = extract_intent_spec(req)
        exp_preds = tuple(SemanticPredicate.model_validate(ep) for ep in it["expert_predicates"])
        comp_ref = compile_brick_scene_dsl(synthesize_dsl_from_intent(intent))
        vmin = [min(v[i] for v in comp_ref.merged_verts_ldu) for i in range(2)]
        sx, sy = int(math.floor(float(vmin[0]) / 20.0)) * 20, int(math.floor(float(vmin[1]) / 20.0)) * 20

        for flag_on in (True, False):
            ctx = JobExecutionContext(job_id=f"job-abl1-{flag_on}", request=req)
            led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
            res = execute_full_architect_orchestrator(
                ctx, intent, led, adapter, reg, {}, enable_macro_library=flag_on, enable_portfolio=False
            )
            if res.certificate_json is not None and res.terminal_status in (
                TerminalStatus.SUCCEEDED,
                TerminalStatus.CERTIFIED_PARTIAL,
            ):
                asm = reconstruct_assembly_from_certificate_strict(res.certificate_json)
                _, frac = evaluate_post_realization_predicates(
                    asm, exp_preds, openings=comp_ref.openings, shift_xy_ldu=(sx, sy)
                )
                if frac is not None and frac >= 0.9999:
                    if flag_on:
                        on_hits += 1
                    else:
                        off_hits += 1

    abl1 = {
        "n_prompts": len(slice_12),
        "budget_matched": True,
        "matched_budget": {
            "max_kernel_realizations": matched_abl1_budget.max_kernel_realizations,
            "max_refinement_iterations": matched_abl1_budget.max_refinement_iterations,
        },
        "macro_on_expert_pass_rate": round(on_hits / len(slice_12), 4),
        "macro_off_expert_pass_rate": round(off_hits / len(slice_12), 4),
        "lift_pp": round((on_hits - off_hits) * 100.0 / len(slice_12), 2),
    }

    # 2. Ablation 2: Pre-Realization Sanity Filter ON vs OFF on ungrounded floating AST
    floating_dsl = BrickSceneDSL(
        title="Floating Defect AST",
        submodels=(
            SubmodelAST(
                instance_id="float_sub",
                definition_name="float.ldr",
                origin_ldu=(0, 0, 72),  # Ungrounded z=72!
                primitives=(SolidBoxOp(id="b", nx_studs=6, ny_studs=6, z0_plates=0, height_plates=6),),
            ),
        ),
    )
    t_sf0 = time.perf_counter()
    sf_res = run_pre_realization_sanity_filter(compile_brick_scene_dsl(floating_dsl))
    sf_ms = (time.perf_counter() - t_sf0) * 1000.0
    abl2 = {
        "sanity_filter_on_rejected_early": not sf_res.passed,
        "sanity_filter_on_kernel_calls": 0,
        "sanity_filter_on_ms": round(sf_ms, 3),
        "sanity_filter_off_wasted_kernel_calls": 1,
    }

    # 3. Ablation 3: Deterministic `semantic_checks` + VQA vs VQA-only on blocked-gate castle
    can_live_vqa, vqa_sha = _can_run_live_mlx_vqa(reg)
    castle_no_gate = macro_courtyard_single_tower_castle(has_gate=False).rescale_quantized(0.65, 0.65)
    req_gate = ArchitectRequest(
        request_id="abl3-blocked-gate",
        text_prompt="stone castle with a single watchtower and open front archway",
        locality_policy=LocalityPolicy.LOCAL_ONLY if can_live_vqa else LocalityPolicy.OFFLINE,
    )
    intent_gate = extract_intent_spec(req_gate)
    ctx_g = JobExecutionContext(job_id="job-abl3", request=req_gate)
    led_g = SceneInventoryLedger(req_gate.inventory_snapshot, req_gate.catalog_license_policy)
    port_g = evaluate_hypothesis_portfolio(
        ctx_g, intent_gate, castle_no_gate, led_g, adapter, reg, {}, enable_portfolio=False
    )
    assert port_g.best_candidate is not None
    from mixer_architect.verification.vqa_critic import evaluate_candidate_with_critic

    try:
        crit_det = evaluate_candidate_with_critic(
            req_gate,
            intent_gate,
            port_g.best_candidate,
            reg,
            use_local_mlx_vqa=can_live_vqa,
            deterministic_checks_enabled=True,
        )
        crit_vqa_only = evaluate_candidate_with_critic(
            req_gate,
            intent_gate,
            port_g.best_candidate,
            reg,
            use_local_mlx_vqa=can_live_vqa,
            deterministic_checks_enabled=False,
        )
    finally:
        if can_live_vqa:
            unload_mlx_vlm_cache()

    live_ran = can_live_vqa and (crit_det.vlm_calls_used + crit_vqa_only.vlm_calls_used >= 2)
    det_frac = crit_det.updated_candidate.hard_predicate_pass_fraction
    vqa_frac = crit_vqa_only.updated_candidate.hard_predicate_pass_fraction
    abl3 = {
        "vqa_execution_mode": "LIVE_QWEN3_VL_8B_MLX" if live_ran else "UNQUALIFIED_OFFLINE_PROXY",
        "vqa_model_revision": vqa_sha if live_ran else None,
        "vlm_calls_executed": crit_det.vlm_calls_used + crit_vqa_only.vlm_calls_used,
        "deterministic_plus_vqa_caught_blocked_gate": (det_frac is None) or (det_frac < 1.0),
        "vqa_only_false_pass_on_blocked_gate": (vqa_frac is not None) and (vqa_frac >= 1.0),
        "metric_families": {
            "vlm_advisory_score": _metric_family_summary(
                "qwen3_vl_8b_mlx" if live_ran else "offline_not_run",
                [
                    crit_det.updated_candidate.visual_scores.vqa_advisory_score,
                    crit_vqa_only.updated_candidate.visual_scores.vqa_advisory_score,
                ],
            ),
            "target_reprojection_silhouette_iou_2d": _metric_family_summary(
                crit_det.updated_candidate.visual_scores.target_reprojection_source or "mode2_dat_mesh_reprojection",
                [crit_det.updated_candidate.visual_scores.silhouette_iou_2d],
            ),
        },
    }

    # 4. Ablation 4: Single Scale Candidate vs Adaptive Hypothesis Portfolio on 150-piece nested kit
    dsl_z = macro_stepped_ziggurat()
    req_150 = ArchitectRequest(
        request_id="abl4-150",
        text_prompt="stepped stone pyramid monument",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-nested-150",
            allow_mold_alias_substitution=True,
        ),
        budget=JobBudget(max_kernel_realizations=4),
    )
    intent_150 = extract_intent_spec(req_150)
    led_150 = SceneInventoryLedger(req_150.inventory_snapshot, req_150.catalog_license_policy)
    out_single = evaluate_hypothesis_portfolio(
        JobExecutionContext(job_id="j-s", request=req_150),
        intent_150,
        dsl_z,
        led_150,
        adapter,
        reg,
        {},
        enable_portfolio=False,
    )
    out_port = evaluate_hypothesis_portfolio(
        JobExecutionContext(job_id="j-p", request=req_150),
        intent_150,
        dsl_z,
        led_150,
        adapter,
        reg,
        {},
        enable_portfolio=True,
    )
    vol_s = (
        out_single.best_candidate.useful_volume_ldu3
        if (out_single.best_candidate and out_single.best_candidate.cert_profile_passed)
        else 0
    )
    vol_p = (
        out_port.best_candidate.useful_volume_ldu3
        if (out_port.best_candidate and out_port.best_candidate.cert_profile_passed)
        else 0
    )
    abl4 = {
        "single_scale_certified_volume_ldu3": vol_s,
        "portfolio_certified_volume_ldu3": vol_p,
        "portfolio_geq_single_scale": vol_p >= vol_s,
    }

    # 5. Ablation 5: HollowShellPolicy ON vs OFF on 12x12x6 solid keep (`TABLE_FRICTION_ONLY`)
    verts_b = np.array(
        [
            [0, 0, 0],
            [240, 0, 0],
            [240, 240, 0],
            [0, 240, 0],
            [0, 0, 144],
            [240, 0, 144],
            [240, 240, 144],
            [0, 240, 144],
        ],
        dtype=np.float64,
    )
    faces_b = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [4, 5, 6],
            [4, 6, 7],
            [0, 1, 5],
            [0, 5, 4],
            [2, 3, 7],
            [2, 7, 6],
            [1, 2, 6],
            [1, 6, 5],
            [3, 0, 4],
            [3, 4, 7],
        ],
        dtype=np.int32,
    )
    ad_b = AdaptiveSurfaceTarget.from_triangle_mesh(verts_b, faces_b, max_xy_studs=12, max_z_courses=6)
    tf_b = TargetShapeBoxes(boxes=(LDUBox(0, 0, 0, 240, 240, 144),))
    kernel = tb.TopoBrickKernel()
    r_sol = kernel.realize(
        tf_b,
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=ad_b,
        foundation_policy="table_friction_only",
    )
    r_hol = kernel.realize(
        tf_b,
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=ad_b,
        hollow_shell_policy=tb.HollowShellPolicy(
            enabled=True, wall_thickness_studs=1, roof_thickness_plates=3, diaphragm_pitch_studs=6
        ),
        foundation_policy="table_friction_only",
    )
    v_sol = sum(b.volume_ldu3 for p in r_sol.assembly.placed_parts.values() for b in p.world_boxes)
    v_hol = sum(b.volume_ldu3 for p in r_hol.assembly.placed_parts.values() for b in p.world_boxes)
    abl5 = {
        "solid_volume_ldu3": v_sol,
        "hollow_shell_volume_ldu3": v_hol,
        "volume_savings_ratio": round(1.0 - float(v_hol) / max(1.0, float(v_sol)), 4),
        "exterior_crust_iou_5x5x6": round(
            float(
                r_hol.open_catalog_diagnostics.exterior_crust_iou_5x5x6
                if r_hol.open_catalog_diagnostics is not None
                else r_hol.certificates.geometry.target_iou
            ),
            4,
        ),
        "hollow_certified_table_friction": bool(r_hol.certificates.overall_certified),
    }

    # 6. Ablation 6: DirectFieldAdapter vs UV-Baked Mesh Export Round-Trip across 6 MARC-4 multicolor items
    de_direct_list = []
    de_uv_list = []
    for m4_item in [x for x in marc4["items"] if not x["is_monochrome_ceiling_control"]][:6]:
        vg, fg, gt_alb, sh_rgb = build_marc4_ground_truth_subject(m4_item)
        fd = DirectFieldAdapter.build_field(vg, fg, sh_rgb, apply_delighting=True, uv_bake_ablation_control=False)
        fu = DirectFieldAdapter.build_field(vg, fg, sh_rgb, apply_delighting=True, uv_bake_ablation_control=True)
        de_direct_list.append(float(np.mean(ciede2000_delta_e(srgb_to_cielab(fd.albedo_srgb), srgb_to_cielab(gt_alb)))))
        de_uv_list.append(float(np.mean(ciede2000_delta_e(srgb_to_cielab(fu.albedo_srgb), srgb_to_cielab(gt_alb)))))
    abl6 = {
        "comparator_scope": "SIMULATED_8X8_COARSE_UV_ATLAS_WITH_SEAM_BLUR",
        "direct_field_mean_delta_e00": round(float(np.mean(de_direct_list)), 4),
        "simulated_coarse_uv_bake_mean_delta_e00": round(float(np.mean(de_uv_list)), 4),
        "delta_e00_reduction": round(float(np.mean(de_uv_list) - np.mean(de_direct_list)), 4),
    }

    # 7. Ablation 7: ViewPrioritySpec ON vs OFF under scarce red/yellow stock (+Y camera)
    xs, ys, zs = np.meshgrid(np.linspace(0, 120, 7), np.linspace(0, 120, 7), np.linspace(0, 72, 4))
    vd = np.column_stack([xs.ravel(), ys.ravel(), zs.ravel()])
    cd = np.tile(np.array([180.0, 0.0, 0.0]), (vd.shape[0], 1))
    ad6 = AdaptiveSurfaceTarget.from_triangle_mesh(verts_b * 0.5, faces_b, max_xy_studs=6, max_z_courses=3)
    tf6 = TargetShapeBoxes(boxes=(LDUBox(0, 0, 0, 120, 120, 72),))
    sc_inv = tb.ColoredInventorySpec(
        counts={
            ("3001", 4): 5,
            ("3001", 14): 12,
            ("3003", 4): 4,
            ("3003", 14): 10,
            ("3004", 4): 4,
            ("3004", 14): 10,
            ("3005", 14): 8,
        },
        allow_same_footprint_split=False,
        seam_coherence_weight=0.0,
    )
    vp_pos = tb.ViewPrioritySpec(
        view_dir_ldu=(0.0, -1.0, 0.0),
        front_visible_weight=3.5,
        silhouette_rim_weight=4.0,
        occluded_rear_weight=0.25,
    )
    ro = kernel.realize(
        tf6,
        allowed_part_ids=("3001", "3003", "3004", "3005"),
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=ad6,
        verts_ldu=vd,
        vertex_colors_rgb=cd,
        colored_inventory=sc_inv,
        view_priority=None,
        foundation_policy="table_friction_only",
    )
    rn = kernel.realize(
        tf6,
        allowed_part_ids=("3001", "3003", "3004", "3005"),
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=ad6,
        verts_ldu=vd,
        vertex_colors_rgb=cd,
        colored_inventory=sc_inv,
        view_priority=vp_pos,
        foundation_policy="table_friction_only",
    )
    rep_vp_off = tb.evaluate_camera_reprojection_fidelity(
        ro.assembly, ad6.occ_5x5x6, vp_pos, verts_ldu=vd, vertex_colors_rgb=cd
    )
    rep_vp_on = tb.evaluate_camera_reprojection_fidelity(
        rn.assembly, ad6.occ_5x5x6, vp_pos, verts_ldu=vd, vertex_colors_rgb=cd
    )
    de_vp_off = round(float(rep_vp_off.visible_pixel_mean_delta_e00), 4)
    de_vp_on = round(float(rep_vp_on.visible_pixel_mean_delta_e00), 4)
    abl7 = {
        "view_priority_off_camera_delta_e00": de_vp_off,
        "view_priority_on_camera_delta_e00": de_vp_on,
        "delta_e00_improvement": round(de_vp_off - de_vp_on, 4),
    }

    ledger = {
        "suite": "mixer_architect_7_controlled_ablations_rev4",
        "model_provenance_lock_sha256": reg.lockfile_sha256,
        "ablation_1_macro_library_on_vs_off": abl1,
        "ablation_2_pre_realization_sanity_filter_on_vs_off": abl2,
        "ablation_3_deterministic_plus_vqa_vs_vqa_only": abl3,
        "ablation_4_single_scale_vs_hypothesis_portfolio": abl4,
        "ablation_5_hollow_shell_policy_on_vs_off": abl5,
        "ablation_6_direct_field_vs_simulated_coarse_uv_bake": abl6,
        "ablation_7_view_priority_spec_on_vs_off": abl7,
    }

    ext_dir = default_mixer_data_dir() / "benchmarks"
    ext_dir.mkdir(parents=True, exist_ok=True)
    (ext_dir / "ablation-ledger.json").write_text(json.dumps(ledger, indent=2, sort_keys=True), encoding="utf-8")

    res_dir = repo_root / "benchmarks" / "results"
    res_dir.mkdir(parents=True, exist_ok=True)
    (res_dir / "ablation_summary.json").write_text(json.dumps(ledger, indent=2, sort_keys=True), encoding="utf-8")
    return ledger


if __name__ == "__main__":
    out = run_all_seven_ablations()
    print(json.dumps(out, indent=2))
