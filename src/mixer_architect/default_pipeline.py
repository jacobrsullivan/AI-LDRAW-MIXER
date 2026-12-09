"""
End-to-End Orchestration Pipeline (`mixer_architect/default_pipeline.py`).

Stage B baseline: executes deterministic `IntentSpec -> BrickSceneDSL -> CSG -> SanityFilter ->
TopoBrickKernel.realize() -> PostRealizationSemanticChecks -> DualRenderer -> FinalArtifactGate`
on `topo_brick` `v5.1.0` (and seamlessly activates Phase 11 colour/shell/MPD/landmark/view-priority
& Stage D/E/F modules when present).
"""

from __future__ import annotations

import time
from typing import Dict

from mixer_architect.contracts import (
    ArchitectResult,
    GenerationRoute,
    TerminalStatus,
    VerifiedConstraintContext,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.dsl.csg_compiler import (
    build_exact_ldu_adaptive_target,
    compile_brick_scene_dsl,
)
from mixer_architect.dsl.sanity_filter import run_pre_realization_sanity_filter
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent
from mixer_architect.runtime.provider_registry import ProviderRegistry, is_mlx_metal_usable
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates


def execute_architect_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
    import topo_brick as tb

    req = ctx.request
    timings: Dict[str, float] = {}
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    # 1. Intent & Capability Gate
    t0 = time.perf_counter()
    intent = extract_intent_spec(req)
    timings["intent_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    ctx.emit("ROUTING", f"Selected route {intent.selected_route.value} ({intent.subject_category})")

    ok_cap, err_cap = adapter.check_request_compatibility(req, intent=intent)
    if not ok_cap:
        inf_dom = None
        if intent.interpretation is not None:
            ms_val = intent.interpretation.match_status.value
            if ms_val == "UNSUPPORTED_SUBJECT":
                inf_dom = "UNRECOGNIZED_PROMPT_SUBJECT"
            elif ms_val == "ORGANIC_TEXT_REQUIRES_MEDIA":
                inf_dom = "ORGANIC_TEXT_REQUIRES_MEDIA"
            elif ms_val == "FUNCTIONAL_MOTION_UNSUPPORTED":
                inf_dom = "FUNCTIONAL_MOTION_UNSUPPORTED"
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.UNSUPPORTED_CAPABILITY,
            stopping_reason=err_cap or "Unsupported capability",
            infeasibility_domain=inf_dom,
            cert_profile=req.required_cert_profile,
            intent_interpretation=intent.interpretation,
            stage_timings_ms=timings,
        )

    # 2. Inventory Ledger Initialization
    ledger = SceneInventoryLedger(
        snapshot=req.inventory_snapshot,
        catalog_policy=req.catalog_license_policy,
        retained_scene_mpd=req.existing_mpd_text,
    )
    if req.inventory_snapshot.mode != "OPEN_CATALOG" and sum(ledger.usable_under_policy.values()) == 0:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.PROVEN_INFEASIBLE_IN_SCOPE,
            stopping_reason="Zero usable inventory bricks remain after catalog/policy filtering.",
            infeasibility_domain="inventory_usable_under_policy == 0",
            cert_profile=req.required_cert_profile,
            intent_interpretation=intent.interpretation,
            inventory_ledger=ledger.to_report(),
            stage_timings_ms=timings,
        )

    # Delegate to full portfolio/Route-B orchestrator if module exists (never swallow internal ImportErrors!)
    import importlib.util

    if importlib.util.find_spec("mixer_architect.full_orchestrator") is not None:
        from mixer_architect.contracts import LocalityPolicy
        from mixer_architect.full_orchestrator import execute_full_architect_orchestrator

        use_mlx = False
        mlx_usable = bool(is_mlx_metal_usable())
        snap_present = False
        fallback_reason = None

        if req.locality_policy == LocalityPolicy.OFFLINE:
            fallback_reason = "locality_policy_offline"
        elif not mlx_usable:
            fallback_reason = "mlx_metal_unavailable_or_disabled"
        else:
            try:
                snap_q = reg.resolve_verified_hf_snapshot(
                    "qwen3_vl_8b_mlx",
                    req.model_license_policy,
                    req.locality_policy,
                    repo_id="mlx-community/Qwen3-VL-8B-Instruct-4bit",
                )
                if snap_q is not None:
                    snap_present = True
                    use_mlx = True
                else:
                    fallback_reason = "verified_hf_snapshot_missing"
            except Exception as exc_snap:
                fallback_reason = f"verified_hf_snapshot_error:{type(exc_snap).__name__}"
                use_mlx = False

        prov_diag = {
            "requested_locality": req.locality_policy.value,
            "mlx_metal_usable": mlx_usable,
            "verified_snapshot_present": snap_present,
            "selected_provider": "qwen3_vl_8b_mlx" if use_mlx else "deterministic_macro_dsl",
            "fallback_reason": fallback_reason,
        }

        res_full = execute_full_architect_orchestrator(
            ctx,
            intent,
            ledger,
            adapter,
            reg,
            timings,
            use_local_mlx=use_mlx,
            provider_selection_diagnostics=prov_diag,
        )
        if not res_full.provider_selection_diagnostics:
            res_full = res_full.model_copy(update={"provider_selection_diagnostics": prov_diag})
        return res_full

    if intent.selected_route != GenerationRoute.ROUTE_A_PROCEDURAL_DSL:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.UNSUPPORTED_CAPABILITY,
            stopping_reason="Route B conditioning module not yet loaded in Stage B baseline.",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    # 3. Compile BrickSceneDSL & Run Pre-Realization Sanity Filter
    t_dsl = time.perf_counter()
    dsl = synthesize_dsl_from_intent(intent)
    compiled = compile_brick_scene_dsl(dsl)
    sanity = run_pre_realization_sanity_filter(compiled)
    timings["dsl_and_csg_ms"] = round((time.perf_counter() - t_dsl) * 1000.0, 2)
    timings["sanity_filter_ms"] = round(sanity.elapsed_ms, 2)

    if not sanity.passed:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.FAILED,
            stopping_reason=f"Pre-realization sanity filter failed: {'; '.join(sanity.errors)}",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    # 4. Realize via TopoBrickKernel (`v5.1.0` compatible)
    ctx.consume_kernel_realization()
    ctx.emit("PORTFOLIO_REALIZING", "Realizing target geometry via TopoBrickKernel")
    t_real = time.perf_counter()
    adap_tgt, tgt_field, v_shifted, forbidden_tb, shift_xy = build_exact_ldu_adaptive_target(
        compiled.merged_verts_ldu,
        compiled.merged_faces,
        clearance_boxes=compiled.target_bundle.clearance_exclusions_ldu,
    )
    lic_arg = reg.topo_brick_license_filter_arg(req.catalog_license_policy)
    inv_v51 = ledger.marginal_mold_counts_for_v51() if req.inventory_snapshot.mode == "FINITE_SHAPE_ONLY" else None
    from mixer_architect.verification.ldraw_datum_guard import get_calibrated_open_catalog_part_ids

    cal_ids = (
        get_calibrated_open_catalog_part_ids(lic_arg)
        if req.inventory_snapshot.mode == "OPEN_CATALOG"
        else None
    )

    kernel = tb.TopoBrickKernel()
    real_res = kernel.realize(
        tgt_field,
        allowed_part_ids=cal_ids,
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=adap_tgt,
        verts_ldu=v_shifted,
        vertex_colors_rgb=compiled.merged_vertex_srgb,
        forbidden_support_boxes=forbidden_tb,
        foundation_policy=req.foundation_policy.to_kernel_value(),
        support_policy="none" if compiled.openings else "minimal_permanent_pillars",
        license_filter=lic_arg,
        inventory_counts=inv_v51,
    )
    timings["realize_ms"] = round((time.perf_counter() - t_real) * 1000.0, 2)

    if real_res.assembly.num_parts == 0:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Kernel returned {real_res.status.value} with 0 placed parts.",
            cert_profile=req.required_cert_profile,
            inventory_ledger=ledger.to_report(),
            candidates_evaluated=1,
            stage_timings_ms=timings,
        )

    ledger.record_used_parts(
        [(p.part_id, int(getattr(p, "color_id", 15))) for p in real_res.assembly.placed_parts.values()]
    )
    ledger_rep = ledger.to_report()

    # 5. Post-Realization Deterministic Semantic Checks
    t_sem = time.perf_counter()
    pred_results, hard_frac = evaluate_post_realization_predicates(
        real_res.assembly,
        intent.hard_predicates,
        openings=compiled.openings,
        shift_xy_ldu=shift_xy,
    )
    timings["semantic_checks_ms"] = round((time.perf_counter() - t_sem) * 1000.0, 2)

    # 6. Post-Export Final Artifact & Round-Trip Verification Gate
    t_gate = time.perf_counter()
    raw_mpd = real_res.assembly.to_ldraw_mpd(model_name=f"{req.request_id}.ldr")
    gate = verify_and_seal_final_artifact(
        assembly=real_res.assembly,
        exported_mpd_text=raw_mpd,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=req.foundation_policy,
        inventory_ledger_report=ledger_rep,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        target_field=None,  # Certify physical self-consistency & equilibrium of exported build
        execution_trace=real_res.certificates.execution_trace,
        before_edit_mpd_text=req.existing_mpd_text,
        locked_instance_ids=req.locked_instance_ids,
        active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )
    timings["final_gate_ms"] = round((time.perf_counter() - t_gate) * 1000.0, 2)

    achieved = tuple(r.predicate_id for r in pred_results if r.passed)
    unmet = tuple(f"{r.predicate_id}: {r.reason}" for r in pred_results if not r.passed)
    has_unchecked = bool(intent.interpretation and intent.interpretation.unchecked_modifiers)
    preds_ok = len(pred_results) >= 1 and hard_frac is not None and hard_frac >= 0.9999
    term_status = (
        TerminalStatus.SUCCEEDED
        if (preds_ok and not has_unchecked)
        else TerminalStatus.CERTIFIED_PARTIAL
    )
    _ = VisualCritiqueScores

    from mixer_architect.contracts import CandidatePlan
    from mixer_architect.planner.envelope_sizer import quantize_dims_studs_plates
    from mixer_architect.verification.artifact_delivery import build_verified_architect_result
    from mixer_architect.verification.target_fidelity import (
        build_route_a_target_fidelity_record,
        compute_voxel_5x5x6_volumetric_iou,
    )
    from mixer_architect.verification.visual_measurement import measure_route_a_candidate_visuals

    b_sb = compiled.target_bundle.bounds_ldu
    dims_sb = quantize_dims_studs_plates((b_sb.xmin, b_sb.ymin, b_sb.zmin, b_sb.xmax, b_sb.ymax, b_sb.zmax), 1.0, 1.0)
    plan_sb = CandidatePlan(
        plan_id="stage-b-h0",
        hypothesis_tag="H0_CALIBRATED",
        target_bundle_sha256=compiled.target_bundle.geometry_sha256,
        scale_xy=1.0,
        scale_z=1.0,
        quantized_dims_studs_plates=dims_sb,
        estimated_required_envelope_ldu3=compiled.target_bundle.solid_envelope_volume_ldu3,
    )
    vol_sb = compute_voxel_5x5x6_volumetric_iou(real_res.assembly, adap_tgt.occ_5x5x6)
    vis_sb = measure_route_a_candidate_visuals(
        assembly=real_res.assembly,
        v_shifted=v_shifted,
        faces=compiled.merged_faces,
        vertex_srgb=compiled.merged_vertex_srgb,
        target_volumetric_iou=vol_sb,
        exterior_crust_iou=float(real_res.certificates.geometry.target_iou),
        kernel_mean_delta_e00=None,
    )
    fid_sb = (
        build_route_a_target_fidelity_record(
            request=req,
            base_dsl=dsl,
            plan=plan_sb,
            compiled_winner=compiled,
            v_shifted=v_shifted,
            occ_5x5x6=adap_tgt.occ_5x5x6,
            shift_xy=shift_xy,
            requested_dims_studs_plates=dims_sb,
            delivered_mpd_text=gate.stamped_mpd_text,
            visual_scores=vis_sb,
            target_identifier=intent.macro_template_id or dsl.title,
        )
        if gate.passed
        else None
    )

    return build_verified_architect_result(
        request=req,
        job_id=ctx.job_id,
        gate_outcome=gate,
        intended_status=term_status,
        success_reason="Certified artifact verified end-to-end." if term_status == TerminalStatus.SUCCEEDED else "Certified partial build.",
        intent_interpretation=intent.interpretation,
        target_fidelity=fid_sb,
        visual_scores=vis_sb,
        inventory_ledger=ledger_rep,
        achieved_predicates=achieved,
        unmet_predicates=unmet,
        active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        candidates_evaluated=1,
        refinement_iterations_used=1,
        stage_timings_ms=timings,
    )
