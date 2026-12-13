"""
Hero-Locked Structural Auto-Repair Workflow (`REPAIR_STABILIZE` / `UC4`, `V1.2` & `V1.4`).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Set, Tuple
import numpy as np

from mixer_architect.contracts import (
    ArchitectResult,
    ImportedEditKind,
    IntentInterpretation,
    MeasurementAvailability,
    TerminalStatus,
    VerifiedConstraintContext,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.scheduler import get_process_phys_footprint_mb
from mixer_architect.scene_reconstructor import StrictSceneReconstruction
from mixer_architect.verification.artifact_delivery import build_verified_architect_result
from mixer_architect.planner.clutch_stitcher import prune_redundant_repair_pillar_islands
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    get_quarantined_mold_ids,
)
from mixer_architect.verification.target_fidelity import build_not_applicable_target_fidelity_record
from mixer_architect.workflows.common import (
    build_imported_edit_evidence,
    call_final_artifact_gate,
    compute_core_skin_exposure_map,
)


def execute_hero_locked_repair(
    *,
    ctx: JobExecutionContext,
    before_rec: StrictSceneReconstruction,
    locked_tb_iids_set: Set[int],
    ledger: SceneInventoryLedger,
    rem_pool: Dict[str, int],
    preferred_color: int,
    adapter: KernelCapabilityAdapter,
    kernel: Any,
    timings: Dict[str, float],
    t_ed0: float,
    intent_interpretation: IntentInterpretation | None = None,
) -> ArchitectResult:
    from topo_brick.interface.ldu_frames import rot_id_to_matrix
    from topo_brick.interface.se3_kinematics import (
        ContinuousSE3Pose,
        _topo_brick_se3_to_ldraw_line,
    )

    req = ctx.request
    state = before_rec.assembly
    stamped_before = before_rec.stamped_mpd_text
    z_datum_shift = int(getattr(before_rec, "z_datum_shift_ldu", 0))

    inv_for_repair: Dict[str, int] | None = None
    avail_col_for_repair: Dict[str, List[Tuple[int, int]]] = {}
    if ledger.mode != "OPEN_CATALOG":
        quar_rep = get_quarantined_mold_ids()
        inv_for_repair = {}
        for k, q in rem_pool.items():
            if q <= 0:
                continue
            if ":" in k:
                mp, mc = k.rsplit(":", 1)
                if mp.lower() in quar_rep:
                    continue
                inv_for_repair[mp] = inv_for_repair.get(mp, 0) + int(q)
                avail_col_for_repair.setdefault(mp, []).append((int(q), int(mc)))
            else:
                if k.lower() in quar_rep:
                    continue
                inv_for_repair[k] = inv_for_repair.get(k, 0) + int(q)
                avail_col_for_repair.setdefault(k, []).append((int(q), preferred_color))
        for _t_iid, pl_e in state.placed_parts.items():
            inv_for_repair[pl_e.part_id] = inv_for_repair.get(pl_e.part_id, 0) + 1

    orig_pose_map: Dict[Tuple[str, int, Tuple[int, int, int]], Tuple[str, int]] = {}
    for lid_o, tiid_o in before_rec.leaf_to_tb_iid.items():
        pl_o = state.placed_parts[tiid_o]
        orig_pose_map[(pl_o.part_id, pl_o.pose.rot_id, pl_o.pose.pos)] = (lid_o, int(pl_o.color_id))

    rep_res = adapter.repair_assembly(
        state,
        kernel=kernel,
        locked_instance_ids=frozenset(locked_tb_iids_set),
        inventory_counts=inv_for_repair,
        support_policy="minimal_permanent_pillars",
        foundation_policy=req.foundation_policy.to_kernel_value(),
        time_budget_ms=1500.0,
        max_constructive_steps=1,
    )
    rep_state = rep_res.repaired_assembly
    sm_status = str(
        getattr(
            rep_res.repaired_certificates.static_mechanics.status,
            "value",
            rep_res.repaired_certificates.static_mechanics.status,
        )
    )
    if sm_status != "PASS":
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.PROVEN_INFEASIBLE_IN_SCOPE
            if "INFEASIBLE" in str(rep_res.status).upper()
            else TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Structural auto-repair could not stabilize scene under locked constraints ({rep_res.status}).",
            infeasibility_domain="locked_overhang_equilibrium",
            cert_profile=req.required_cert_profile,
            inventory_ledger=ledger.to_report(),
            candidates_evaluated=1,
            stage_timings_ms=timings,
        )

    before_clutch_cnt, _ = compute_mechanical_clutch_components(state)
    rep_state = prune_redundant_repair_pillar_islands(
        repaired_assembly=rep_state,
        orig_pose_keys=set(orig_pose_map.keys()),
        kernel=kernel,
        foundation_str=req.foundation_policy.to_kernel_value(),
        target_max_components=max(1, before_clutch_cnt),
    )

    existing_rep_tags = {
        m_ex.group(1).strip()
        for ln_ex in stamped_before.splitlines()
        for m_ex in (re.match(r"^\s*0\s+!MIXER_INST\s+(\S+)", ln_ex),)
        if m_ex
    }
    out_lines_rep: List[str] = ["0 FILE repaired_scene.ldr"]
    added_repair_steps: List[Any] = []
    delta_iid_groups: List[Tuple[int, ...]] = []
    used_orig_keys: Set[Tuple[str, int, Tuple[int, int, int]]] = set()
    r_add_idx = 0

    for n_iid, pl_n in rep_state.placed_parts.items():
        pkey_n = (pl_n.part_id, pl_n.pose.rot_id, pl_n.pose.pos)
        if pkey_n in orig_pose_map and pkey_n not in used_orig_keys:
            used_orig_keys.add(pkey_n)
            keep_lid, keep_cid = orig_pose_map[pkey_n]
            rep_state.set_part_color(n_iid, keep_cid)
            inst_tag = keep_lid
            c_pick = keep_cid
        else:
            c_pick = int(getattr(pl_n, "color_id", preferred_color) or preferred_color)
            if ledger.mode != "OPEN_CATALOG":
                opts_r = [(q, c) for q, c in avail_col_for_repair.get(pl_n.part_id, []) if q > 0]
                if opts_r:
                    opts_r.sort(reverse=True)
                    c_pick = opts_r[0][1]
                    avail_col_for_repair[pl_n.part_id] = [
                        (q - 1 if c == c_pick else q, c) for q, c in opts_r if (q - 1 if c == c_pick else q) > 0
                    ]
            rep_state.set_part_color(n_iid, c_pick)
            while f"repair_add_{r_add_idx:04d}" in existing_rep_tags:
                r_add_idx += 1
            inst_tag = f"repair_add_{r_add_idx:04d}"
            existing_rep_tags.add(inst_tag)
            r_add_idx += 1
            added_repair_steps.append(
                adapter.build_place_part_step(
                    instance_id=int(n_iid),
                    part_id=pl_n.part_id,
                    pose=pl_n.pose,
                    is_grounded=bool(pl_n.is_grounded),
                )
            )
            delta_iid_groups.append((int(n_iid),))

        cp_se3 = ContinuousSE3Pose.from_matrix_and_pos(
            np.asarray(rot_id_to_matrix(pl_n.pose.rot_id), dtype=np.float64),
            (float(pl_n.pose.pos[0]), float(pl_n.pose.pos[1]), float(pl_n.pose.pos[2] - z_datum_shift)),
            orthonormalize=False,
        )
        out_lines_rep.append(f"0 !MIXER_INST {inst_tag}")
        out_lines_rep.append(_topo_brick_se3_to_ldraw_line(pl_n.part_id, cp_se3, c_pick))
        out_lines_rep.append("0 STEP")
    out_lines_rep.append("0 NOFILE")
    after_mpd = "\n".join(out_lines_rep) + "\n"

    # Recompute exact conserved ledger on `rep_state` (handles unlocked brick removals & spare-bin mode cleanly)
    fresh_led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
    if req.inventory_snapshot.is_total_stock:
        fresh_led.record_used_parts(
            [(p.part_id, int(getattr(p, "color_id", 15))) for p in rep_state.placed_parts.values()]
        )
    else:
        before_counts: Dict[Tuple[str, int], int] = {}
        for pl_b in state.placed_parts.values():
            bk = (pl_b.part_id, int(getattr(pl_b, "color_id", 15)))
            before_counts[bk] = before_counts.get(bk, 0) + 1
        after_counts: Dict[Tuple[str, int], int] = {}
        for pl_a in rep_state.placed_parts.values():
            ak = (pl_a.part_id, int(getattr(pl_a, "color_id", 15)))
            after_counts[ak] = after_counts.get(ak, 0) + 1
        net_adds: List[Tuple[str, int]] = []
        for (pid_a, cid_a), cnt_a in after_counts.items():
            diff = cnt_a - before_counts.get((pid_a, cid_a), 0)
            if diff > 0:
                net_adds.extend([(pid_a, cid_a)] * diff)
        fresh_led.record_used_parts(net_adds)

    led_rep = fresh_led.to_report()
    timings["uc5_edit_ms"] = round((time.perf_counter() - t_ed0) * 1000.0, 2)
    active_rep_provs = {"uc5_editor": "topo_brick_hero_locked_repair"}

    delta_trace = adapter.build_execution_trace(
        added_repair_steps,
        allow_subassemblies=False,
        trace_source="uc5_hero_locked_repair",
    )
    evidence = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.STRUCTURAL_REPAIR,
        before_rec=before_rec,
        after_mpd_text=after_mpd,
        delta_tb_iid_steps=delta_iid_groups,
    )

    gate = call_final_artifact_gate(
        assembly=rep_state,
        exported_mpd_text=after_mpd,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=req.foundation_policy,
        inventory_ledger_report=led_rep,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        execution_trace=delta_trace,
        before_edit_mpd_text=stamped_before,
        locked_instance_ids=req.locked_instance_ids,
        imported_edit_evidence=evidence,
        active_providers=active_rep_provs,
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(
            req, imported_edit_evidence=evidence
        ),
    )

    eff_rep_interp = (
        intent_interpretation.with_executed_target("imported_edit:structural_repair")
        if intent_interpretation is not None
        else None
    )
    unchecked_rep = eff_rep_interp.unchecked_modifiers if eff_rep_interp is not None else ()
    rep_status = TerminalStatus.CERTIFIED_PARTIAL if unchecked_rep else TerminalStatus.SUCCEEDED
    rep_vis = VisualCritiqueScores(
        mesh_overlap_status=MeasurementAvailability.NOT_APPLICABLE,
        target_reprojection_status=MeasurementAvailability.NOT_APPLICABLE,
        source_photo_status=MeasurementAvailability.NOT_APPLICABLE,
    )
    rep_fidelity = (
        build_not_applicable_target_fidelity_record(
            edit_kind_label="structural_repair",
            delivered_mpd_text=gate.stamped_mpd_text,
            visual_scores=rep_vis,
        )
        if gate.passed
        else None
    )
    return build_verified_architect_result(
        request=req,
        job_id=ctx.job_id,
        gate_outcome=gate,
        intended_status=rep_status,
        success_reason="Hero-locked structural auto-repair certified and verified.",
        intent_interpretation=eff_rep_interp,
        target_fidelity=rep_fidelity,
        visual_scores=rep_vis,
        unmet_predicates=tuple(f"UNCHECKED_MODIFIER: {m}" for m in unchecked_rep),
        inventory_ledger=led_rep,
        active_providers=active_rep_provs,
        core_skin_exposure_map=(
            compute_core_skin_exposure_map(rep_state, gate.stamped_mpd_text) if gate.passed else {}
        ),
        candidates_evaluated=1,
        refinement_iterations_used=1,
        peak_phys_footprint_mb=get_process_phys_footprint_mb(),
        stage_timings_ms=timings,
    )
