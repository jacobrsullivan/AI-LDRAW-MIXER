"""Route A Procedural `BrickSceneDSL`, Portfolio Search & Critique Workflow (`V1.4`)."""

from __future__ import annotations

import time
from typing import Any, Dict, Optional, Tuple

from mixer_architect.contracts import (
    ArchitectResult,
    BudgetExhaustionKind,
    IntentSpec,
    TerminalStatus,
)
from mixer_architect.coordinator import BudgetExhaustedError, JobExecutionContext
from mixer_architect.dsl.llm_synthesizer import (
    compute_dsl_ast_hash,
    patch_dsl_for_failure_root_cause,
    synthesize_initial_dsl,
)
from mixer_architect.intent_interpretation import rebind_intent_for_llm_selected_macro
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.portfolio_search import evaluate_hypothesis_portfolio
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import (
    UnifiedMemoryScheduler,
    get_process_phys_footprint_mb,
)
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.artifact_delivery import build_verified_architect_result
from mixer_architect.verification.target_fidelity import finalize_target_fidelity_record_for_mpd
from mixer_architect.verification.vqa_critic import (
    CandidateCycleDetector,
    MonotonicBestCandidateTracker,
    evaluate_candidate_with_critic,
)
from mixer_architect.workflows.common import (
    call_final_artifact_gate,
    compute_core_skin_exposure_map,
)


def execute_route_a_workflow(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
    *,
    use_local_mlx: bool = False,
    enable_macro_library: bool = True,
    enable_sanity_filter: bool = True,
    enable_portfolio: bool = True,
    deterministic_checks_enabled: bool = True,
    provider_selection_diagnostics: Optional[Dict[str, Any]] = None,
) -> ArchitectResult:
    req = ctx.request
    eff_prov_diag = dict(provider_selection_diagnostics or {})
    mem_sched = UnifiedMemoryScheduler()
    ok_mem, cur_mb = mem_sched.check_memory_budget()
    if not ok_mem:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Unified memory budget exceeded ({cur_mb:.1f} MB > {mem_sched.memory_ceiling_mb:.1f} MB).",
            budget_exhaustion_kind=BudgetExhaustionKind.MEMORY_CEILING,
            cert_profile=req.required_cert_profile,
            provider_selection_diagnostics=eff_prov_diag,
            stage_timings_ms=timings,
        )

    t_syn0 = time.perf_counter()
    if use_local_mlx:
        ctx.consume_llm_vlm_call()
    dsl, dsl_prov, was_cold, init_llm_calls = synthesize_initial_dsl(
        req,
        intent,
        reg,
        use_local_mlx_llm=use_local_mlx,
        enable_macro_library=enable_macro_library,
    )
    llm_selected_macro = getattr(dsl, "_selected_macro_id", None)
    if (
        isinstance(llm_selected_macro, str)
        and llm_selected_macro
        and llm_selected_macro != intent.macro_template_id
        and req.accepted_archetype_override is None
    ):
        intent = rebind_intent_for_llm_selected_macro(req, intent, llm_selected_macro)
    if use_local_mlx and init_llm_calls == 0 and ctx.llm_vlm_calls_used > 0:
        ctx.llm_vlm_calls_used -= 1
    elif init_llm_calls > (1 if use_local_mlx else 0):
        for _ in range(init_llm_calls - (1 if use_local_mlx else 0)):
            ctx.consume_llm_vlm_call()
    timings["dsl_synthesis_ms"] = round((time.perf_counter() - t_syn0) * 1000.0, 2)

    active_providers: Dict[str, str] = {
        "intent_and_dsl": dsl_prov,
        "vqa_critic": "deterministic_predicate_verifier",
    }

    cycle_detector = CandidateCycleDetector()
    best_tracker = MonotonicBestCandidateTracker()
    total_cands = 0
    iters_used = 0
    max_iters = int(req.budget.max_refinement_iterations)
    wall_clock_expired = False
    first_requested_dims: Optional[Tuple[int, int, int]] = None

    for iter_idx in range(1, max_iters + 1):
        try:
            ctx.check_cancelled_and_wall_clock()
        except TimeoutError as exc:
            if "CANCELLED" in str(exc) or ctx.cancel_event.is_set():
                raise
            wall_clock_expired = True
            break
        except Exception as exc:
            if isinstance(exc, BudgetExhaustedError) or "Exceeded max_" in str(exc):
                break
            raise
        ast_hash = compute_dsl_ast_hash(dsl)
        if cycle_detector.mark_and_check_is_cycle(ast_hash):
            ctx.emit("CRITIQUE_REFINING", f"Cycle detected at DSL hash {ast_hash}; stopping refinement.")
            break

        iters_used = iter_idx
        t_iter0 = time.perf_counter()
        port_out = evaluate_hypothesis_portfolio(
            ctx=ctx,
            intent=intent,
            base_dsl=dsl,
            base_ledger=ledger,
            adapter=adapter,
            reg=reg,
            active_providers=active_providers,
            enable_portfolio=enable_portfolio,
            enable_sanity_filter=enable_sanity_filter,
        )
        if first_requested_dims is None and port_out.requested_dims_studs_plates is not None:
            first_requested_dims = port_out.requested_dims_studs_plates
        if port_out.timed_out_by_wall_clock:
            wall_clock_expired = True
        total_cands += len(port_out.all_candidates)
        if port_out.best_candidate is None:
            break

        t_crit0 = time.perf_counter()
        can_call_vlm = use_local_mlx and (ctx.llm_vlm_calls_used < req.budget.max_total_llm_vlm_calls)
        crit = evaluate_candidate_with_critic(
            request=req,
            intent=intent,
            cand=port_out.best_candidate,
            reg=reg,
            use_local_mlx_vqa=can_call_vlm,
            deterministic_checks_enabled=deterministic_checks_enabled,
        )
        if crit.vlm_calls_used > 0:
            active_providers["vqa_critic"] = "qwen3_vl_8b_mlx"
        for _ in range(crit.vlm_calls_used):
            try:
                ctx.consume_llm_vlm_call()
            except BudgetExhaustedError:
                break
        timings["critic_ms"] = round(timings.get("critic_ms", 0.0) + (time.perf_counter() - t_crit0) * 1000.0, 2)

        best_tracker.observe(crit.updated_candidate)
        if wall_clock_expired or not crit.should_refine or iter_idx >= max_iters:
            break
        if ctx.kernel_realizations_used >= req.budget.max_kernel_realizations:
            break
        iter_elapsed_s = time.perf_counter() - t_iter0
        if (
            best_tracker.best is not None
            and best_tracker.best.cert_profile_passed
            and (float(req.budget.max_wall_clock_s) - float(ctx.elapsed_s)) < max(12.0, 1.15 * iter_elapsed_s)
        ):
            break

        if crit.root_cause is not None:
            ctx.emit(
                "CRITIQUE_REFINING",
                f"Iteration {iter_idx}: patching DSL for root cause {crit.root_cause.value}",
                {"failed_predicates": list(crit.failed_predicate_ids)},
            )
            dsl = patch_dsl_for_failure_root_cause(
                dsl,
                intent,
                root_cause=crit.root_cause,
                failed_predicate_ids=crit.failed_predicate_ids,
                iteration_idx=iter_idx,
                enable_macro_library=enable_macro_library,
            )

    best = best_tracker.best
    peak_mb = get_process_phys_footprint_mb()
    final_ast_hash = compute_dsl_ast_hash(dsl)
    if not enable_macro_library:
        exec_target_id = f"zero_macro_baseline:{intent.subject_category}"
    elif dsl_prov != "rule_based_offline_dsl":
        exec_target_id = f"{dsl_prov}:{llm_selected_macro or final_ast_hash}"
    else:
        exec_target_id = intent.macro_template_id or f"dsl:{final_ast_hash}"
    eff_interp = (
        intent.interpretation.with_executed_target(exec_target_id)
        if intent.interpretation is not None
        else None
    )

    if best is None or not best.cert_profile_passed or best.mpd_text is None:
        suggestions = best.heuristic_suggested_additions if best is not None else ()
        led_out = best.inventory_ledger if best is not None else ledger.to_report()
        quar_skipped = best.quarantined_kit_molds_skipped if best is not None else ()
        if wall_clock_expired or float(ctx.elapsed_s) >= (float(req.budget.max_wall_clock_s) - 0.25):
            ex_kind = BudgetExhaustionKind.WALL_CLOCK_TIMEOUT
            stop_msg = (
                f"Wall-clock build budget ({req.budget.max_wall_clock_s:.0f}s) expired before a certified result was sealed "
                f"({total_cands} candidates across {iters_used} iterations)."
            )
        elif int(ctx.kernel_realizations_used) >= int(req.budget.max_kernel_realizations):
            ex_kind = BudgetExhaustionKind.CANDIDATE_BUDGET_EXHAUSTED
            stop_msg = (
                f"Candidate realization budget ({req.budget.max_kernel_realizations} realizations) exhausted "
                f"without a certified build ({total_cands} candidates evaluated)."
            )
        else:
            ex_kind = BudgetExhaustionKind.REFINEMENT_BUDGET_EXHAUSTED
            stop_msg = (
                f"No certified build found within {iters_used}/{max_iters} refinement iterations "
                f"({total_cands} candidates evaluated)."
            )
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=stop_msg,
            budget_exhaustion_kind=ex_kind,
            cert_profile=req.required_cert_profile,
            intent_interpretation=eff_interp,
            quarantined_kit_molds_skipped=quar_skipped,
            requested_dims_studs_plates=(
                best.requested_dims_studs_plates if (best is not None and best.requested_dims_studs_plates) else first_requested_dims
            ),
            inventory_ledger=led_out,
            heuristic_suggested_additions=suggestions,
            active_providers=active_providers,
            provider_selection_diagnostics=eff_prov_diag,
            candidates_evaluated=total_cands,
            refinement_iterations_used=iters_used,
            llm_vlm_calls_used=ctx.llm_vlm_calls_used,
            is_cold_start=was_cold,
            peak_phys_footprint_mb=peak_mb,
            stage_timings_ms=timings,
        )

    achieved = tuple(r.predicate_id for r in best.predicate_results if r.passed)
    unmet_list = [f"{r.predicate_id}: {r.reason}" for r in best.predicate_results if not r.passed]
    unchecked_mods = eff_interp.unchecked_modifiers if eff_interp is not None else ()
    for u_mod in unchecked_mods:
        unmet_list.append(f"UNCHECKED_MODIFIER: {u_mod}")
    unmet = tuple(unmet_list)

    preds_satisfied = (
        best.predicates_evaluated_count >= 1
        and best.hard_predicate_pass_fraction is not None
        and best.hard_predicate_pass_fraction >= 0.9999
    )
    term_status = (
        TerminalStatus.SUCCEEDED
        if (preds_satisfied and not unchecked_mods)
        else TerminalStatus.CERTIFIED_PARTIAL
    )

    assert best.certificate_json is not None
    from mixer_architect.contracts import VerifiedConstraintContext

    asm_final = reconstruct_assembly_from_certificate_strict(best.certificate_json)
    gate_final = call_final_artifact_gate(
        assembly=asm_final,
        exported_mpd_text=best.mpd_text,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=req.foundation_policy,
        inventory_ledger_report=best.inventory_ledger,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        execution_trace=getattr(best, "_execution_trace", None),
        certificate_override_json=best.certificate_json,
        before_edit_mpd_text=req.existing_mpd_text,
        locked_instance_ids=req.locked_instance_ids,
        active_providers=active_providers,
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )

    eff_req_dims = best.requested_dims_studs_plates or first_requested_dims
    eff_ach_dims = best.achieved_dims_studs_plates
    if term_status == TerminalStatus.SUCCEEDED and eff_req_dims and eff_ach_dims and eff_ach_dims != eff_req_dims:
        succ_msg = (
            f"Built at {eff_ach_dims[0]}×{eff_ach_dims[1]}×{eff_ach_dims[2]} "
            f"(fallback from {eff_req_dims[0]}×{eff_req_dims[1]}×{eff_req_dims[2]})."
        )
    elif term_status == TerminalStatus.SUCCEEDED:
        succ_msg = "Certified architectural build verified end-to-end."
    elif unchecked_mods and preds_satisfied:
        succ_msg = (
            "Certified partial architectural build (unverified prompt modifiers: "
            + ", ".join(unchecked_mods)
            + ")."
        )
    else:
        succ_msg = "Certified partial architectural build (unmet predicates disclosed)."

    final_fidelity = (
        finalize_target_fidelity_record_for_mpd(
            best.target_fidelity,
            delivered_mpd_text=gate_final.stamped_mpd_text,
            visual_scores=best.visual_scores,
            target_identifier=exec_target_id,
        )
        if gate_final.passed
        else None
    )

    return build_verified_architect_result(
        request=req,
        job_id=ctx.job_id,
        gate_outcome=gate_final,
        intended_status=term_status,
        success_reason=succ_msg,
        intent_interpretation=eff_interp,
        target_fidelity=final_fidelity,
        visual_scores=best.visual_scores,
        inventory_ledger=best.inventory_ledger,
        achieved_predicates=achieved,
        unmet_predicates=unmet,
        heuristic_suggested_additions=best.heuristic_suggested_additions,
        landmark_substitutions_or_omissions=best.landmark_substitutions_or_omissions,
        quarantined_kit_molds_skipped=best.quarantined_kit_molds_skipped,
        requested_dims_studs_plates=eff_req_dims,
        achieved_dims_studs_plates=eff_ach_dims,
        active_providers=active_providers,
        provider_selection_diagnostics=eff_prov_diag,
        vlm_evaluated=bool(best.visual_scores.vlm_evaluated),
        core_skin_exposure_map=(
            compute_core_skin_exposure_map(asm_final, gate_final.stamped_mpd_text) if gate_final.passed else {}
        ),
        candidates_evaluated=total_cands,
        refinement_iterations_used=iters_used,
        llm_vlm_calls_used=ctx.llm_vlm_calls_used,
        is_cold_start=was_cold,
        peak_phys_footprint_mb=peak_mb,
        stage_timings_ms={**timings, **best.stage_timings_ms},
    )
