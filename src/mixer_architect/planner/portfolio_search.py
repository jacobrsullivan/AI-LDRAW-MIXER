"""
Discrete Hypothesis Portfolio Search, Pre-Quantization Deduplication, Compositional `.mpd`
Realization, and Shortfall-Driven Scale Adaptation (`planner/portfolio_search.py`, `<= 950` LOC).

Routes all `topo_brick` kernel execution through `KernelCapabilityAdapter` (`Phase Y5.1`) and
delegates landmark seating, ledger reservation, and subassembly node preparation to
`planner/landmark_seating.py` (`Phase Y5.2`).
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from mixer_architect.contracts import (
    ArchitectRequest,
    CandidatePlan,
    CandidateResult,
    FailureRootCause,
    FoundationPolicySpec,
    IntentSpec,
    SuggestedPartAddition,
    TargetBundle,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import BudgetExhaustedError, JobExecutionContext
from mixer_architect.dsl.csg_compiler import (
    CompiledSceneArtifacts,
    build_exact_ldu_adaptive_target,
    compile_brick_scene_dsl,
)
from mixer_architect.dsl.sanity_filter import run_pre_realization_sanity_filter
from mixer_architect.dsl.schema import BrickSceneDSL
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.envelope_sizer import (
    BASEPLATE_PART_IDS,
    InventoryBottleneckProfile,
    analyze_inventory_bottlenecks,
    estimate_required_envelope_ldu3,
    quantize_dims_studs_plates,
    solve_calibrated_scale_factor,
)
from mixer_architect.planner.landmark_seating import (
    attach_verified_landmarks_post_realization as _attach_verified_landmarks_post_realization,
    build_colored_spec_from_ledger as _build_colored_spec_from_ledger,
    build_compositional_submodel_nodes,
    export_compositional_or_flat_mpd as _export_compositional_or_flat_mpd,
    reserve_scene_items_on_cloned_ledger as _reserve_scene_items_on_cloned_ledger,
    try_realize_megastructure_macro_blocks,
)
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import run_in_cancellable_worker
from mixer_architect.verification.dual_renderer import (
    evaluate_measurement_reprojection,
    render_mesh_measurement_view,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.ldraw_datum_guard import (
    get_calibrated_open_catalog_part_ids,
    get_quarantined_mold_ids,
)
from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates
from mixer_architect.verification.target_fidelity import (
    build_route_a_target_fidelity_record,
    compute_voxel_5x5x6_volumetric_iou,
)
from mixer_architect.verification.visual_measurement import measure_route_a_candidate_visuals

RESERVE_VERIFY_AND_DELIVERY_S: float = 10.0


@dataclass(frozen=True, slots=True)
class PortfolioSearchOutcome:
    best_candidate: Optional[CandidateResult]
    all_candidates: Tuple[CandidateResult, ...]
    bottleneck_profile: InventoryBottleneckProfile
    deduplicated_plans_count: int
    requested_dims_studs_plates: Optional[Tuple[int, int, int]] = None
    timed_out_by_wall_clock: bool = False
    reaped_worker_pids: Tuple[int, ...] = ()


def generate_deduplicated_candidate_plans(
    bundle: TargetBundle,
    bottlenecks: InventoryBottleneckProfile,
    all_submodels_pre_hollowed: bool,
    supports_hollow_shell: bool,
    enable_portfolio: bool = True,
    scale_preset: str = "AUTO",
    seed: int = 42,
) -> List[CandidatePlan]:
    """
    Propose diverse structural hypotheses (`H0`, `H1`, `H2`), quantize each to integer
    `(nx_studs, ny_studs, nz_plates)` FIRST, and deduplicate by `CandidatePlan.candidate_hash()`.
    """
    b = bundle.bounds_ldu
    bounds_tup = (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)
    force_even = bottlenecks.has_odd_parity_shortage

    can_hollow = bool(supports_hollow_shell and not all_submodels_pre_hollowed)
    if scale_preset == "MINI":
        raw_specs = [("H0_PRESET_MINI", 0.68, 0.68, False, 1, 6)]
    elif scale_preset == "MEGASTRUCTURE" and bottlenecks.is_open_catalog:
        raw_specs = [
            ("H0_PRESET_MEGASTRUCTURE", 2.00, 1.65, can_hollow, 2, 6),
            ("H1_CANONICAL_FALLBACK", 1.0, 1.0, can_hollow, 1, 6),
        ]
    elif bottlenecks.is_open_catalog:
        if scale_preset == "CALIBRATED":
            raw_specs = [
                ("H0_CANONICAL_DEFAULT", 1.0, 1.0, can_hollow and bundle.solid_envelope_volume_ldu3 >= 800_000, 1, 6),
            ]
        elif scale_preset == "MAX_HOLLOW_SHELL":
            raw_specs = [
                ("H0_MAX_HOLLOW_SHELL", 1.15, 1.15, can_hollow, 1, 6),
                ("H1_CANONICAL_DEFAULT", 1.0, 1.0, can_hollow, 1, 6),
            ]
        else:
            raw_specs = [
                ("H0_CANONICAL_DEFAULT", 1.0, 1.0, can_hollow and bundle.solid_envelope_volume_ldu3 >= 800_000, 1, 6),
                ("H1_PROPORTION_TALL", 0.90, 1.15, can_hollow, 1, 6),
                ("H2_COMPACT_ROBUST", 0.80, 0.85, False, 2, 6),
            ]
    else:
        s_cal = solve_calibrated_scale_factor(
            bundle,
            usable_envelope_ldu3=bottlenecks.canonical_envelope_ldu3,
            hollow_shell_enabled=can_hollow,
            all_submodels_pre_hollowed=all_submodels_pre_hollowed,
            safety_utilization=0.72,
            max_scale=1.0,
        )
        s_cons = max(0.40, round(0.84 * s_cal, 4))
        s_amb = min(1.0, round(1.10 * s_cal, 4))
        if scale_preset == "CALIBRATED":
            raw_specs = [
                ("H0_CALIBRATED_ENVELOPE", s_cal, s_cal, can_hollow, 1, 6),
            ]
        elif scale_preset == "MAX_HOLLOW_SHELL":
            raw_specs = [
                ("H0_RIBBED_SHELL_AMBITIOUS", s_amb, s_amb, can_hollow, 1, 6),
                ("H1_CALIBRATED_ENVELOPE", s_cal, s_cal, can_hollow, 1, 6),
                ("H2_CONSERVATIVE_HIGH_MARGIN", s_cons, s_cons, False if s_cons <= 0.60 else can_hollow, 1, 5),
            ]
        else:
            raw_specs = [
                ("H0_CALIBRATED_ENVELOPE", s_cal, s_cal, can_hollow, 1, 6),
                ("H1_CONSERVATIVE_HIGH_MARGIN", s_cons, s_cons, False if s_cons <= 0.60 else can_hollow, 1, 5),
                ("H2_RIBBED_SHELL_AMBITIOUS", s_amb, s_amb, can_hollow, 1, 6),
            ]

    if not enable_portfolio:
        raw_specs = raw_specs[:1]

    plans: List[CandidatePlan] = []
    seen_hashes: set[str] = set()
    seen_quant_key: set[Tuple[Tuple[int, int, int], bool, int]] = set()

    for idx, (h_tag, s_xy, s_z, h_en, w_st, p_st) in enumerate(raw_specs):
        q_dims = quantize_dims_studs_plates(bounds_tup, s_xy, s_z, force_even_studs=force_even)
        q_key = (q_dims, bool(h_en), int(w_st))
        if q_key in seen_quant_key:
            continue
        seen_quant_key.add(q_key)
        est_vol = estimate_required_envelope_ldu3(
            bundle,
            scale_xy=s_xy,
            scale_z=s_z,
            hollow_shell_enabled=bool(h_en),
            wall_thickness_studs=w_st,
            diaphragm_pitch_studs=p_st,
            all_submodels_pre_hollowed=all_submodels_pre_hollowed,
        )
        plan = CandidatePlan(
            plan_id=f"plan-{idx}-{h_tag.lower()}",
            hypothesis_tag=h_tag,
            target_bundle_sha256=bundle.geometry_sha256,
            scale_xy=s_xy,
            scale_z=s_z,
            quantized_dims_studs_plates=q_dims,
            hollow_shell_enabled=bool(h_en) and not all_submodels_pre_hollowed,
            wall_thickness_studs=w_st,
            diaphragm_pitch_studs=p_st,
            is_pre_hollowed=all_submodels_pre_hollowed,
            estimated_required_envelope_ldu3=est_vol,
            seed=seed + idx,
        )
        ch = plan.candidate_hash()
        if ch not in seen_hashes:
            seen_hashes.add(ch)
            plans.append(plan)

    return plans


def realize_single_route_a_candidate(
    req: ArchitectRequest,
    intent: IntentSpec,
    base_dsl: BrickSceneDSL,
    plan: CandidatePlan,
    base_ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    active_providers: Dict[str, str],
    enable_sanity_filter: bool = True,
    requested_dims_studs_plates: Optional[Tuple[int, int, int]] = None,
) -> CandidateResult:
    """Compile a rescaled `BrickSceneDSL` for `plan`, realize via `KernelCapabilityAdapter`, and run Final Artifact Gate."""
    import topo_brick as tb

    eff_req_dims = requested_dims_studs_plates or plan.quantized_dims_studs_plates
    t0 = time.perf_counter()
    caps = adapter.get_capabilities()
    timings: Dict[str, float] = {}

    scaled_dsl = (
        base_dsl
        if (abs(plan.scale_xy - 1.0) < 1e-3 and abs(plan.scale_z - 1.0) < 1e-3)
        else base_dsl.rescale_quantized(plan.scale_xy, plan.scale_z)
    )
    compiled: CompiledSceneArtifacts = compile_brick_scene_dsl(scaled_dsl)
    timings["csg_compile_ms"] = round(compiled.compile_ms, 2)

    if enable_sanity_filter:
        sanity = run_pre_realization_sanity_filter(compiled)
        timings["sanity_filter_ms"] = round(sanity.elapsed_ms, 2)
        if not sanity.passed:
            return CandidateResult(
                plan_id=plan.plan_id,
                candidate_hash=plan.candidate_hash(),
                cert_profile=req.required_cert_profile,
                cert_profile_passed=False,
                mandatory_cert_statuses={"sanity_filter": "FAIL"},
                inventory_ledger=base_ledger.to_report(),
                hard_predicate_pass_fraction=0.0,
                failure_root_cause=FailureRootCause.TARGET_GEOMETRY,
                requested_dims_studs_plates=eff_req_dims,
                stage_timings_ms=timings,
            )

    lic_arg = reg.topo_brick_license_filter_arg(req.catalog_license_policy)
    cand_ledger, reserved_map, _ = _reserve_scene_items_on_cloned_ledger(
        base_ledger,
        compiled.target_bundle,
        foundation_policy=req.foundation_policy,
        baseplate_in_bom=req.baseplate_in_bom,
        lic_filter_arg=lic_arg,
    )
    _ = reserved_map

    eff_foundation = req.foundation_policy
    if (
        req.foundation_policy == FoundationPolicySpec.CLUTCHED_BASEPLATE
        and req.baseplate_in_bom
        and cand_ledger.mode != "OPEN_CATALOG"
    ):
        bp_prof = analyze_inventory_bottlenecks(
            cand_ledger, compiled.target_bundle, req.foundation_policy, req.baseplate_in_bom
        )
        if not bp_prof.has_baseplate_in_stock and not any(
            k.split(":")[0] in BASEPLATE_PART_IDS for k in cand_ledger.reserved
        ):
            return CandidateResult(
                plan_id=plan.plan_id,
                candidate_hash=plan.candidate_hash(),
                cert_profile=req.required_cert_profile,
                cert_profile_passed=False,
                mandatory_cert_statuses={"foundation_bom_check": "FAIL"},
                inventory_ledger=cand_ledger.to_report(),
                hard_predicate_pass_fraction=0.0,
                failure_root_cause=FailureRootCause.INVENTORY,
                heuristic_suggested_additions=(
                    SuggestedPartAddition(
                        part_id="3811",
                        color_id=71,
                        suggested_quantity=1,
                        reason="Required by CLUTCHED_BASEPLATE with baseplate_in_bom=True",
                    ),
                ),
                requested_dims_studs_plates=eff_req_dims,
                stage_timings_ms=timings,
            )

    t_real = time.perf_counter()
    kernel = adapter.create_kernel()
    adap_merged, tgt_field, v_shifted, forbidden_tb, shift_xy = build_exact_ldu_adaptive_target(
        compiled.merged_verts_ldu,
        compiled.merged_faces,
        clearance_boxes=compiled.target_bundle.clearance_exclusions_ldu,
    )
    sx, sy = shift_xy

    if compiled.merged_color_verts_ldu is not None and compiled.merged_color_srgb is not None:
        col_v_shifted = compiled.merged_color_verts_ldu.copy()
        col_v_shifted[:, 0] -= float(sx)
        col_v_shifted[:, 1] -= float(sy)
        col_c_srgb = compiled.merged_color_srgb
    else:
        col_v_shifted = v_shifted
        col_c_srgb = compiled.merged_vertex_srgb

    hollow_arg = None
    if plan.hollow_shell_enabled and not plan.is_pre_hollowed and caps.supports_hollow_shell_policy:
        hollow_arg = tb.HollowShellPolicy(
            enabled=True,
            wall_thickness_studs=plan.wall_thickness_studs,
            roof_thickness_plates=3,
            diaphragm_pitch_studs=plan.diaphragm_pitch_studs,
        )

    col_spec_body, skipped_q_body = _build_colored_spec_from_ledger(cand_ledger, include_reserved=False)
    col_spec_full, skipped_q_full = _build_colored_spec_from_ledger(cand_ledger, include_reserved=True)

    quarantined_molds = get_quarantined_mold_ids()
    skipped_q_shape: set[str] = set()
    inv_v51: Optional[Dict[str, int]] = None
    if cand_ledger.mode == "FINITE_SHAPE_ONLY":
        raw_inv = {
            k: cand_ledger.available_unreserved(k)
            for k in cand_ledger.usable_under_policy
            if cand_ledger.available_unreserved(k) > 0
        }
        clean_inv: Dict[str, int] = {}
        for k, q in raw_inv.items():
            if k.lower() in quarantined_molds:
                skipped_q_shape.add(k)
            else:
                clean_inv[k] = q
        inv_v51 = clean_inv if clean_inv else raw_inv
        if not clean_inv:
            skipped_q_shape.clear()

    quarantined_skipped_all = tuple(sorted(set(skipped_q_body) | set(skipped_q_full) | skipped_q_shape))
    cal_open_ids: Optional[Tuple[str, ...]] = (
        get_calibrated_open_catalog_part_ids(lic_arg) if cand_ledger.mode == "OPEN_CATALOG" else None
    )

    use_comp_mpd = (
        len(compiled.submodels) >= 2
        and caps.supports_compositional_mpd
        and caps.supports_recursive_subtrace_cert
        and not compiled.openings
    )
    style_hint = "smooth_studless" if req.surface_style == "SMOOTH_STUDLESS" else None
    use_macro_planner = (
        getattr(req, "scale_preset", "AUTO") == "MEGASTRUCTURE"
        and plan.hypothesis_tag.startswith("H0_PRESET_MEGASTRUCTURE")
        and hasattr(tb, "HierarchicalMacroBlockPlanner")
    )

    real_res = None
    comp_mpd_from_kernel: Optional[str] = None

    if use_macro_planner:
        real_res = try_realize_megastructure_macro_blocks(
            adapter=adapter,
            kernel=kernel,
            adap_merged=adap_merged,
            hollow_arg=hollow_arg,
            forbidden_tb=forbidden_tb,
            eff_foundation=eff_foundation,
            has_openings=bool(compiled.openings),
            inv_v51=inv_v51,
            col_spec_body=col_spec_body,
            col_v_shifted=col_v_shifted,
            col_c_srgb=col_c_srgb,
        )

    if real_res is None and use_comp_mpd:
        sub_nodes = build_compositional_submodel_nodes(
            compiled=compiled,
            plan=plan,
            caps=caps,
            sx=sx,
            sy=sy,
            style_hint=style_hint,
        )
        realize_kwargs: Dict[str, Any] = {
            "part_retrieval": "open_catalog_top_k",
            "license_filter": lic_arg,
            "subassembly_graph": sub_nodes,
            "landmark_requests": (),
            "foundation_policy": eff_foundation.to_kernel_value(),
            "support_policy": "none" if compiled.openings else "minimal_permanent_pillars",
            "inventory_counts": inv_v51,
        }
        if cal_open_ids is not None:
            realize_kwargs["allowed_part_ids"] = cal_open_ids
        if col_spec_body is not None:
            realize_kwargs["colored_inventory"] = col_spec_body
        elif col_spec_full is not None:
            realize_kwargs["colored_inventory"] = col_spec_full
        try:
            comp_try = adapter.realize_target(tgt_field, kernel=kernel, **realize_kwargs)
            if comp_try.assembly.num_parts > 0:
                real_res = comp_try
                comp_mpd_from_kernel = real_res.compositional_mpd_text
        except (RuntimeError, ValueError):
            real_res = None

    if real_res is None:
        realize_kwargs = {
            "part_retrieval": "open_catalog_top_k",
            "surface_refinement": "open_catalog_sculpted",
            "semantic_style_hint": style_hint,
            "adaptive_mesh_target": adap_merged,
            "verts_ldu": col_v_shifted,
            "vertex_colors_rgb": col_c_srgb,
            "forbidden_support_boxes": forbidden_tb,
            "foundation_policy": eff_foundation.to_kernel_value(),
            "support_policy": "none" if compiled.openings else "minimal_permanent_pillars",
            "license_filter": lic_arg,
            "inventory_counts": inv_v51,
            "landmark_requests": (),
        }
        if cal_open_ids is not None:
            realize_kwargs["allowed_part_ids"] = cal_open_ids
        if col_spec_body is not None:
            realize_kwargs["colored_inventory"] = col_spec_body
        elif col_spec_full is not None:
            realize_kwargs["colored_inventory"] = col_spec_full
        if hollow_arg is not None:
            realize_kwargs["hollow_shell_policy"] = hollow_arg

        real_res = adapter.realize_target(tgt_field, kernel=kernel, **realize_kwargs)
        if not real_res.certificates.static_mechanics.is_stable and compiled.openings:
            realize_kwargs["support_policy"] = "minimal_permanent_pillars"
            real_res = adapter.realize_target(tgt_field, kernel=kernel, **realize_kwargs)

    from mixer_architect.planner.landmark_seating import maybe_repair_unstable_route_a_realization

    real_res = maybe_repair_unstable_route_a_realization(
        adapter=adapter,
        kernel=kernel,
        real_res=real_res,
        forbidden_tb=forbidden_tb,
        eff_foundation=eff_foundation,
        inv_v51=inv_v51,
        col_spec=col_spec_body or col_spec_full,
        cand_ledger=cand_ledger,
        semantic_roles=tuple(s.semantic_role for s in scaled_dsl.submodels if s.semantic_role),
        lic_arg=lic_arg,
        landmark_slots=compiled.target_bundle.landmark_slots,
        shift_xy=(sx, sy),
    )
    comp_mpd_from_kernel = real_res.compositional_mpd_text if real_res is not None else None

    landmark_notes: List[str] = []
    exported_mpd = ""
    if real_res is not None and real_res.assembly.num_parts > 0:
        prev_parts_count = int(real_res.assembly.num_parts)
        if caps.supports_landmark_attacher and compiled.target_bundle.landmark_slots:
            landmark_notes = _attach_verified_landmarks_post_realization(
                kernel=kernel,
                assembly=real_res.assembly,
                slots=compiled.target_bundle.landmark_slots,
                sx=sx,
                sy=sy,
                lic_arg=lic_arg,
                cand_ledger=cand_ledger,
                eff_foundation=eff_foundation,
                base_trace=real_res.certificates.execution_trace,
                adapter=adapter,
            )
        if comp_mpd_from_kernel and int(real_res.assembly.num_parts) == prev_parts_count:
            exported_mpd = comp_mpd_from_kernel
        else:
            exported_mpd = _export_compositional_or_flat_mpd(
                assembly=real_res.assembly,
                compiled=compiled,
                sx=sx,
                sy=sy,
                model_name=f"{req.request_id}.ldr",
            )

    timings["realize_ms"] = round((time.perf_counter() - t_real) * 1000.0, 2)

    suggestions: List[SuggestedPartAddition] = []
    exhausted_molds: Tuple[str, ...] = ()
    sf = getattr(real_res, "inventory_shortfall", None)
    if sf is not None:
        exhausted_molds = tuple(sf.exhausted_critical_molds)
        for pid_s, cid_s, qty_s in getattr(sf, "suggested_minimum_additions", ()):
            suggestions.append(
                SuggestedPartAddition(
                    part_id=str(pid_s),
                    color_id=int(cid_s),
                    suggested_quantity=int(qty_s),
                    reason="Kernel shortfall slack recommendation",
                )
            )
    if not suggestions and cand_ledger.mode != "OPEN_CATALOG" and real_res.assembly.num_parts == 0:
        suggestions.append(
            SuggestedPartAddition(
                part_id="3001",
                color_id=71,
                suggested_quantity=16,
                reason="Heuristic structural 2x4 brick addition for minimum load-bearing wall courses",
            )
        )

    if real_res is None or real_res.assembly.num_parts == 0:
        return CandidateResult(
            plan_id=plan.plan_id,
            candidate_hash=plan.candidate_hash(),
            cert_profile=req.required_cert_profile,
            cert_profile_passed=False,
            mandatory_cert_statuses={"realization": "EMPTY"},
            inventory_ledger=cand_ledger.to_report(),
            hard_predicate_pass_fraction=0.0,
            failure_root_cause=FailureRootCause.INVENTORY if cand_ledger.mode != "OPEN_CATALOG" else FailureRootCause.MECHANICS,
            exhausted_molds=exhausted_molds,
            heuristic_suggested_additions=tuple(suggestions),
            quarantined_kit_molds_skipped=quarantined_skipped_all,
            requested_dims_studs_plates=eff_req_dims,
            stage_timings_ms=timings,
        )

    cand_ledger.record_used_parts(
        [(p.part_id, int(getattr(p, "color_id", 15))) for p in real_res.assembly.placed_parts.values()]
    )
    led_rep = cand_ledger.to_report()

    t_sem = time.perf_counter()
    pred_res, hard_frac = evaluate_post_realization_predicates(
        real_res.assembly,
        intent.hard_predicates,
        openings=compiled.openings,
        shift_xy_ldu=shift_xy,
    )
    timings["semantic_checks_ms"] = round((time.perf_counter() - t_sem) * 1000.0, 2)

    t_gate = time.perf_counter()
    exec_trace = getattr(real_res.assembly, "_execution_trace", None) or real_res.certificates.execution_trace
    gate = verify_and_seal_final_artifact(
        assembly=real_res.assembly,
        exported_mpd_text=exported_mpd,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=eff_foundation,
        inventory_ledger_report=led_rep,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        target_field=None,
        execution_trace=exec_trace,
        before_edit_mpd_text=req.existing_mpd_text,
        locked_instance_ids=req.locked_instance_ids,
        active_providers=active_providers,
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )
    timings["final_gate_ms"] = round((time.perf_counter() - t_gate) * 1000.0, 2)

    crust_raw = (
        real_res.open_catalog_diagnostics.exterior_crust_iou_5x5x6
        if (
            real_res.open_catalog_diagnostics is not None
            and real_res.open_catalog_diagnostics.exterior_crust_iou_5x5x6 > 0.0
        )
        else None
    ) or getattr(real_res, "exterior_crust_iou_5x5x6", None) or real_res.certificates.geometry.target_iou
    crust_iou = float(crust_raw)
    kernel_de00 = (
        float(real_res.open_catalog_diagnostics.mean_color_delta_e00)
        if real_res.open_catalog_diagnostics is not None
        else None
    )
    built_vol = sum(b.volume_ldu3 for p in real_res.assembly.placed_parts.values() for b in p.world_boxes)

    vol_5x5x6_iou = compute_voxel_5x5x6_volumetric_iou(real_res.assembly, adap_merged.occ_5x5x6)
    vis_scores = measure_route_a_candidate_visuals(
        assembly=real_res.assembly,
        v_shifted=v_shifted,
        faces=compiled.merged_faces,
        vertex_srgb=compiled.merged_vertex_srgb,
        target_volumetric_iou=vol_5x5x6_iou,
        exterior_crust_iou=crust_iou,
        kernel_mean_delta_e00=kernel_de00,
        render_fn=render_mesh_measurement_view,
        eval_fn=evaluate_measurement_reprojection,
    )
    cand_fidelity = (
        build_route_a_target_fidelity_record(
            request=req,
            base_dsl=base_dsl,
            plan=plan,
            compiled_winner=compiled,
            v_shifted=v_shifted,
            occ_5x5x6=adap_merged.occ_5x5x6,
            shift_xy=shift_xy,
            ground_plane_z_ldu=0,
            requested_dims_studs_plates=eff_req_dims,
            delivered_mpd_text=gate.stamped_mpd_text,
            visual_scores=vis_scores,
            target_identifier=intent.macro_template_id or base_dsl.title,
        )
        if gate.passed
        else None
    )

    root_cause: Optional[FailureRootCause] = None
    if not gate.passed:
        root_cause = FailureRootCause.INVENTORY if any("INVENTORY" in r for r in gate.reasons) else FailureRootCause.MECHANICS
    elif hard_frac is not None and hard_frac < 0.9999:
        root_cause = FailureRootCause.SEMANTICS

    timings["candidate_total_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    cand_out = CandidateResult(
        plan_id=plan.plan_id,
        candidate_hash=plan.candidate_hash(),
        cert_profile=req.required_cert_profile,
        cert_profile_passed=gate.passed,
        mandatory_cert_statuses=gate.mandatory_cert_statuses,
        inventory_ledger=led_rep,
        predicate_results=tuple(pred_res),
        hard_predicate_pass_fraction=round(hard_frac, 4) if hard_frac is not None else None,
        predicates_evaluated_count=len(pred_res),
        predicate_applicability="EVALUATED" if intent.hard_predicates else "NOT_APPLICABLE",
        visual_scores=vis_scores,
        target_fidelity=cand_fidelity,
        useful_volume_ldu3=int(built_vol),
        num_parts_placed=int(real_res.assembly.num_parts),
        safety_margin=round(float(real_res.certificates.static_mechanics.safety_margin), 4),
        failure_root_cause=root_cause,
        exhausted_molds=exhausted_molds,
        heuristic_suggested_additions=tuple(suggestions),
        dat_alignment_status=gate.dat_alignment_status,
        dat_alignment_diagnostics=gate.dat_alignment_diagnostics,
        landmark_substitutions_or_omissions=tuple(landmark_notes),
        quarantined_kit_molds_skipped=quarantined_skipped_all,
        requested_dims_studs_plates=eff_req_dims,
        achieved_dims_studs_plates=plan.quantized_dims_studs_plates,
        mpd_text=gate.stamped_mpd_text if gate.passed else None,
        certificate_json=gate.certificate_json if gate.passed else None,
        instance_sidecar_json=gate.instance_sidecar_json if gate.passed else None,
        stage_timings_ms=timings,
    )
    if gate.passed:
        cand_out._execution_trace = exec_trace
    return cand_out


def _realize_candidate_parallel_entry(payload: Tuple[Any, ...]) -> CandidateResult:
    if len(payload) >= 8:
        req, intent, base_dsl, plan, base_ledger, active_providers, enable_sanity_filter, req_dims = payload[:8]
    else:
        req, intent, base_dsl, plan, base_ledger, active_providers, enable_sanity_filter = payload[:7]
        req_dims = plan.quantized_dims_studs_plates
    return realize_single_route_a_candidate(
        req=req,
        intent=intent,
        base_dsl=base_dsl,
        plan=plan,
        base_ledger=base_ledger,
        adapter=KernelCapabilityAdapter(),
        reg=ProviderRegistry(),
        active_providers=active_providers,
        enable_sanity_filter=enable_sanity_filter,
        requested_dims_studs_plates=req_dims,
    )


def evaluate_hypothesis_portfolio(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    base_dsl: BrickSceneDSL,
    base_ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    active_providers: Dict[str, str],
    enable_portfolio: bool = True,
    enable_sanity_filter: bool = True,
    parallel_workers: int = 1,
    candidate_worker_fn: Optional[Any] = None,
) -> PortfolioSearchOutcome:
    """
    Generate deduplicated structural hypotheses (`H0/H1/H2`), adapt scale on inventory shortfall,
    enforce dynamic remaining-time sub-budgets with verified child termination (`X2.3`),
    respect `ctx.request.budget.max_kernel_realizations`, and rank lexicographically.
    """
    req = ctx.request
    caps = adapter.get_capabilities()
    compiled0 = compile_brick_scene_dsl(base_dsl)
    all_pre_hollowed = all(s.is_pre_hollowed for s in base_dsl.submodels)
    bottlenecks = analyze_inventory_bottlenecks(
        base_ledger,
        bundle=compiled0.target_bundle,
        foundation_policy=req.foundation_policy,
        baseplate_in_bom=req.baseplate_in_bom,
    )

    plans = generate_deduplicated_candidate_plans(
        bundle=compiled0.target_bundle,
        bottlenecks=bottlenecks,
        all_submodels_pre_hollowed=all_pre_hollowed,
        supports_hollow_shell=caps.supports_hollow_shell_policy,
        enable_portfolio=enable_portfolio,
        scale_preset=getattr(req, "scale_preset", "AUTO"),
        seed=req.deterministic_seed,
    )

    initial_dedup_count = len(plans)
    requested_dims: Optional[Tuple[int, int, int]] = (
        plans[0].quantized_dims_studs_plates if plans else None
    )
    evaluated: List[CandidateResult] = []
    seen_hashes = {p.candidate_hash() for p in plans}
    timed_out_by_wall_clock = False
    reaped_pids: List[int] = []

    if int(parallel_workers) > 1 and len(plans) > 1:
        from mixer_architect.runtime.scheduler import UnifiedMemoryScheduler

        rem_budget = max(0, int(req.budget.max_kernel_realizations) - int(ctx.kernel_realizations_used))
        batch_plans = list(plans)[:rem_budget]
        for _ in batch_plans:
            ctx.consume_kernel_realization()
        sched = UnifiedMemoryScheduler(max_cpu_workers=int(parallel_workers))
        payloads = [
            (req, intent, base_dsl, pl, base_ledger, dict(active_providers), enable_sanity_filter, requested_dims)
            for pl in batch_plans
        ]
        evaluated.extend(sched.map_candidates_parallel(_realize_candidate_parallel_entry, payloads))
        plans = []

    plan_list = list(plans)
    last_cand_s = 0.0
    p_idx = 0
    eff_reserve_s = min(RESERVE_VERIFY_AND_DELIVERY_S, 0.25 * float(req.budget.max_wall_clock_s))

    while p_idx < len(plan_list):
        plan = plan_list[p_idx]
        rem_wall_s = float(req.budget.max_wall_clock_s) - float(ctx.elapsed_s)
        if any(c.cert_profile_passed for c in evaluated):
            if rem_wall_s < max(12.0, 1.15 * last_cand_s):
                break
        try:
            ctx.check_cancelled_and_wall_clock()
            ctx.consume_kernel_realization()
        except TimeoutError as exc:
            if "CANCELLED" in str(exc) or ctx.cancel_event.is_set():
                raise
            timed_out_by_wall_clock = True
            break
        except Exception as exc:
            if isinstance(exc, BudgetExhaustedError) or "Exceeded max_" in str(exc):
                if "max_wall_clock_s" in str(exc):
                    timed_out_by_wall_clock = True
                break
            raise

        rem_plans = plan_list[p_idx + 1 :]
        has_fallbacks = len(rem_plans) > 0
        rem_wall_s = float(req.budget.max_wall_clock_s) - float(ctx.elapsed_s)
        usable_rem_s = rem_wall_s - eff_reserve_s

        isolate_in_worker = (
            candidate_worker_fn is not None
            or getattr(req, "scale_preset", "AUTO") == "MEGASTRUCTURE"
            or os.environ.get("MIXER_ISOLATE_CANDIDATE_WORKERS") == "1"
        )

        ctx.emit(
            "PORTFOLIO_REALIZING",
            f"Evaluating {plan.hypothesis_tag} at quantized dims {plan.quantized_dims_studs_plates}",
            {
                "plan_id": plan.plan_id,
                "scale_xy": plan.scale_xy,
                "hollow": plan.hollow_shell_enabled,
                "requested_dims": requested_dims,
            },
        )
        t_cand0 = time.perf_counter()

        if isolate_in_worker:
            if usable_rem_s <= 0.15 and rem_wall_s <= 0.5:
                timed_out_by_wall_clock = True
                break
            if has_fallbacks:
                cand_timeout_s = min(
                    25.0,
                    max(0.5, rem_wall_s - 0.35),
                    max(4.0 if float(req.budget.max_wall_clock_s) >= 16.0 else 0.6, 0.55 * max(0.5, usable_rem_s)),
                )
            else:
                cand_timeout_s = max(0.5, usable_rem_s if usable_rem_s >= 1.0 else max(0.4, rem_wall_s - 0.25))

            spawned_pid_box: List[int] = []
            worker_entry = candidate_worker_fn or _realize_candidate_parallel_entry
            payload_one = (
                req,
                intent,
                base_dsl,
                plan,
                base_ledger,
                dict(active_providers),
                enable_sanity_filter,
                requested_dims,
            )
            try:
                cand = run_in_cancellable_worker(
                    worker_entry,
                    (payload_one,),
                    timeout_s=cand_timeout_s,
                    startup_grace_s=min(8.0, max(2.0, rem_wall_s)),
                    cancel_event=ctx.cancel_event,
                    on_ready=lambda pid, box=spawned_pid_box: box.append(int(pid)),
                )
            except TimeoutError as exc:
                if "CANCELLED" in str(exc) or ctx.cancel_event.is_set():
                    raise
                dt_to = time.perf_counter() - t_cand0
                last_cand_s = dt_to
                if spawned_pid_box:
                    reaped_pids.append(spawned_pid_box[0])
                ctx.emit(
                    "CANDIDATE_SUBBUDGET_TIMEOUT",
                    f"Candidate {plan.hypothesis_tag} exceeded dynamic sub-budget ({cand_timeout_s:.2f}s); worker terminated.",
                    {
                        "plan_id": plan.plan_id,
                        "cand_timeout_s": round(cand_timeout_s, 3),
                        "reaped_worker_pid": spawned_pid_box[0] if spawned_pid_box else None,
                    },
                )
                evaluated.append(
                    CandidateResult(
                        plan_id=plan.plan_id,
                        candidate_hash=plan.candidate_hash(),
                        cert_profile=req.required_cert_profile,
                        cert_profile_passed=False,
                        mandatory_cert_statuses={"candidate_subbudget": "TIMEOUT"},
                        inventory_ledger=base_ledger.to_report(),
                        hard_predicate_pass_fraction=0.0,
                        failure_root_cause=FailureRootCause.MECHANICS,
                        requested_dims_studs_plates=requested_dims,
                        stage_timings_ms={"candidate_total_ms": round(dt_to * 1000.0, 2)},
                    )
                )
                rem_after = float(req.budget.max_wall_clock_s) - float(ctx.elapsed_s)
                if not has_fallbacks or rem_after <= max(0.5, 0.5 * eff_reserve_s):
                    timed_out_by_wall_clock = True
                    break
                p_idx += 1
                continue
        else:
            cand = realize_single_route_a_candidate(
                req=req,
                intent=intent,
                base_dsl=base_dsl,
                plan=plan,
                base_ledger=base_ledger,
                adapter=adapter,
                reg=reg,
                active_providers=active_providers,
                enable_sanity_filter=enable_sanity_filter,
                requested_dims_studs_plates=requested_dims,
            )

        last_cand_s = time.perf_counter() - t_cand0
        evaluated.append(cand)

        dominates_remaining = base_ledger.mode == "OPEN_CATALOG" or all(
            rp.scale_xy <= plan.scale_xy
            and rp.scale_z <= plan.scale_z
            and rp.estimated_required_envelope_ldu3 <= plan.estimated_required_envelope_ldu3
            for rp in rem_plans
        )
        if (
            cand.cert_profile_passed
            and (cand.hard_predicate_pass_fraction is None or cand.hard_predicate_pass_fraction >= 0.9999)
            and dominates_remaining
        ):
            break

        if (
            enable_portfolio
            and base_ledger.mode != "OPEN_CATALOG"
            and (
                not cand.cert_profile_passed
                or (cand.hard_predicate_pass_fraction is not None and cand.hard_predicate_pass_fraction < 0.9999)
            )
            and plan.scale_xy > 0.46
        ):
            ex_set = {m.lower() for m in cand.exhausted_molds}
            force_even_adapt = bottlenecks.has_odd_parity_shortage or bool(ex_set & {"3005", "3024"})
            has_span_shortage = bool(ex_set & {"3008", "3009", "3010", "3622", "3001", "3666", "3710"})
            downscale_ratio = 0.68 if has_span_shortage else 0.72
            adapt_s = max(0.42, round(plan.scale_xy * downscale_ratio, 4))
            b = compiled0.target_bundle.bounds_ldu
            q_adapt = quantize_dims_studs_plates(
                (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax),
                adapt_s,
                adapt_s,
                force_even_studs=force_even_adapt,
            )
            adapt_plan = CandidatePlan(
                plan_id=f"{plan.plan_id}-shortfall-adapt",
                hypothesis_tag="H_SHORTFALL_ADAPTED",
                target_bundle_sha256=compiled0.target_bundle.geometry_sha256,
                scale_xy=adapt_s,
                scale_z=adapt_s,
                quantized_dims_studs_plates=q_adapt,
                hollow_shell_enabled=plan.hollow_shell_enabled,
                wall_thickness_studs=plan.wall_thickness_studs,
                diaphragm_pitch_studs=plan.diaphragm_pitch_studs,
                is_pre_hollowed=all_pre_hollowed,
                estimated_required_envelope_ldu3=estimate_required_envelope_ldu3(
                    compiled0.target_bundle,
                    adapt_s,
                    adapt_s,
                    hollow_shell_enabled=plan.hollow_shell_enabled,
                    all_submodels_pre_hollowed=all_pre_hollowed,
                ),
                seed=plan.seed + 10,
            )
            if adapt_plan.candidate_hash() not in seen_hashes:
                seen_hashes.add(adapt_plan.candidate_hash())
                plan_list.append(adapt_plan)
        p_idx += 1

    if not evaluated:
        return PortfolioSearchOutcome(
            best_candidate=None,
            all_candidates=(),
            bottleneck_profile=bottlenecks,
            deduplicated_plans_count=initial_dedup_count,
            requested_dims_studs_plates=requested_dims,
            timed_out_by_wall_clock=timed_out_by_wall_clock,
            reaped_worker_pids=tuple(reaped_pids),
        )

    ranked = sorted(evaluated, key=lambda cr: cr.lexicographic_key(), reverse=True)
    return PortfolioSearchOutcome(
        best_candidate=ranked[0],
        all_candidates=tuple(ranked),
        bottleneck_profile=bottlenecks,
        deduplicated_plans_count=initial_dedup_count,
        requested_dims_studs_plates=requested_dims,
        timed_out_by_wall_clock=timed_out_by_wall_clock,
        reaped_worker_pids=tuple(reaped_pids),
    )
