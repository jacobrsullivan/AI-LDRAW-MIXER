"""
Transactional `UC5` Imported & Submodel-Scoped `.mpd` Edit Workflow (`V1.1`–`V1.4`).

Uses `reconstruct_assembly_from_mpd_strict()` exclusively (`0` bespoke rounding loops) and emits
first-class `ImportedEditEvidence` + `ExecutionTrace` across all edit modes (`N01`, `N02`).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Set, Tuple
import numpy as np

from mixer_architect.contracts import (
    ArchitectResult,
    ImportedEditKind,
    IntentSpec,
    MeasurementAvailability,
    TerminalStatus,
    VerifiedConstraintContext,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.inventory_ledger import (
    SceneInventoryLedger,
    resolve_part_and_policy_eligibility,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import get_process_phys_footprint_mb
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.artifact_delivery import build_verified_architect_result
from mixer_architect.verification.ldraw_datum_guard import (
    get_calibrated_landmark_part_ids_for_role,
    get_quarantined_mold_ids,
)
from mixer_architect.verification.target_fidelity import build_not_applicable_target_fidelity_record
from mixer_architect.workflows.common import (
    build_imported_edit_evidence,
    call_final_artifact_gate,
    compute_core_skin_exposure_map,
    detect_requested_landmark_roles,
    split_mpd_blocks,
)
from mixer_architect.workflows.repair_workflow import execute_hero_locked_repair


def execute_transactional_uc5_edit(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
) -> ArchitectResult:
    from topo_brick.interface.brick_catalog import (
        PortPolarity,
        are_connectors_compatible,
        get_brick_primitive,
        is_known_part_id,
    )
    from topo_brick.interface.ldu_frames import (
        C4_Z_ROT_IDS,
        LDUBox,
        LDUFrame,
        relative_transform,
        rot_id_to_matrix,
    )
    from topo_brick.interface.port_manifold import AssemblyState
    from topo_brick.interface.se3_kinematics import (
        ContinuousSE3Pose,
        _topo_brick_se3_to_ldraw_line,
    )

    _ = intent
    req = ctx.request
    assert req.existing_mpd_text is not None
    t_ed0 = time.perf_counter()

    # 1. Reconstruct baseline scene strictly (`<= 0.05 LDU`, `<= 1e-3` rotation, strict grammar — `N01`)!
    try:
        before_rec = reconstruct_assembly_from_mpd_strict(
            req.existing_mpd_text, pos_tol_ldu=0.05, rot_tol=1e-3, allow_empty_scene=False
        )
    except ValueError as exc:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=f"INVALID_IMPORTED_MPD_GRAMMAR: {exc}",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    if before_rec.unknown_leaf_ids:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=f"Imported scene contains unknown or unresolvable parts: {list(before_rec.unknown_leaf_ids)}",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )
    if before_rec.off_grid_leaf_ids:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=(
                f"OFF_GRID_IMPORTED_MPD_POSE: imported scene leaves exceed 0.05 LDU / 1e-3 cubic pose tolerance: "
                f"{list(before_rec.off_grid_leaf_ids)}"
            ),
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )
    if before_rec.colliding_leaf_ids:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.PROVEN_INFEASIBLE_IN_SCOPE,
            stopping_reason=f"Imported base scene has pre-existing collision on leaves: {list(before_rec.colliding_leaf_ids)}",
            infeasibility_domain="imported_base_scene_collision",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )
    if not before_rec.is_complete_and_valid:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason="Imported base scene contains zero valid bricks.",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    stamped_before = before_rec.stamped_mpd_text
    leaves_before = list(before_rec.leaves)
    state = before_rec.assembly
    z_datum_shift = int(getattr(before_rec, "z_datum_shift_ldu", 0))

    from mixer_architect.identity_and_locks import compute_scene_revision

    actual_base_rev = compute_scene_revision(
        stamped_before,
        req.instance_sidecar_json if req.instance_sidecar_json is not None else before_rec.sidecar_json,
    )
    if req.base_scene_revision is not None and req.base_scene_revision != actual_base_rev:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=(
                f"BASE_SCENE_REVISION_CONFLICT: expected {req.base_scene_revision!r}, "
                f"current scene revision is {actual_base_rev!r}."
            ),
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    valid_ids = {lf.brick_instance_id for lf in leaves_before} | {
        sp for lf in leaves_before for sp in lf.submodel_instance_path
    }
    missing_locks = [lid for lid in req.locked_instance_ids if lid not in valid_ids]
    if missing_locks:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.INVALID_INPUT,
            stopping_reason=f"Requested locked_instance_ids not found in scene: {missing_locks}",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )

    ctx.consume_kernel_realization()
    kernel = adapter.create_kernel()
    rem_pool = ledger.remaining_pool_for_solver()
    lic_arg = reg.topo_brick_license_filter_arg(req.catalog_license_policy)
    prompt_low = (req.text_prompt or "").lower()
    preferred_color = (
        4
        if "red" in prompt_low
        else (1 if "blue" in prompt_low else (14 if "yellow" in prompt_low else (15 if "white" in prompt_low else 71)))
    )

    tb_iids_in_order = list(before_rec.tb_iids_in_order)
    locked_tb_iids_set: Set[int] = set()
    req_lock_set = set(req.locked_instance_ids)
    for lf in leaves_before:
        t_iid = before_rec.leaf_to_tb_iid[lf.brick_instance_id]
        if lf.brick_instance_id in req_lock_set or any(sp in req_lock_set for sp in lf.submodel_instance_path):
            locked_tb_iids_set.add(t_iid)

    # -----------------------------------------------------------------------
    # Mode A: Hero-Locked Structural Auto-Repair (`REPAIR_STABILIZE` / UC4)
    # -----------------------------------------------------------------------
    wants_repair = getattr(req, "edit_mode", "ADD_OR_REPROMPT") == "REPAIR_STABILIZE" or any(
        w in prompt_low for w in ("stabilize", "auto-repair", "repair overhang", "fix tipping", "counterweight")
    )
    if wants_repair:
        return execute_hero_locked_repair(
            ctx=ctx,
            before_rec=before_rec,
            locked_tb_iids_set=locked_tb_iids_set,
            ledger=ledger,
            rem_pool=rem_pool,
            preferred_color=preferred_color,
            adapter=adapter,
            kernel=kernel,
            timings=timings,
            t_ed0=t_ed0,
            intent_interpretation=intent.interpretation,
        )

    existing_inst_tags = {
        m_ex.group(1).strip()
        for ln_ex in stamped_before.splitlines()
        for m_ex in (re.match(r"^\s*0\s+!MIXER_INST\s+(\S+)", ln_ex),)
        if m_ex
    }

    # -----------------------------------------------------------------------
    # Mode B: Submodel-Scoped Re-Prompting (`target_submodel_instance_ids`)
    # -----------------------------------------------------------------------
    target_sub_tokens = tuple(req.edit_scope.target_submodel_instance_ids) if req.edit_scope else ()
    mpd_blocks = split_mpd_blocks(stamped_before)
    if target_sub_tokens and len(mpd_blocks) >= 2:
        matched_block_name: str | None = None
        for b_name, _b_lines in mpd_blocks[1:]:
            b_low = b_name.lower()
            if any(tok.lower() == b_low or tok.lower() in b_low for tok in target_sub_tokens):
                matched_block_name = b_name
                break

        if matched_block_name is not None:
            target_leaf_indices: List[int] = []
            for idx_lf, lf in enumerate(leaves_before):
                in_target = (lf.definition_block.lower() == matched_block_name.lower()) or any(
                    matched_block_name.lower() in sp.lower() or any(t.lower() in sp.lower() for t in target_sub_tokens)
                    for sp in lf.submodel_instance_path
                )
                if in_target:
                    target_leaf_indices.append(idx_lf)

            if target_leaf_indices:
                for idx_t in target_leaf_indices:
                    if tb_iids_in_order[idx_t] in locked_tb_iids_set:
                        return ArchitectResult(
                            request_id=req.request_id,
                            job_id=ctx.job_id,
                            terminal_status=TerminalStatus.INVALID_INPUT,
                            stopping_reason=f"Target submodel {matched_block_name!r} contains locked bricks; unlock it before re-prompting.",
                            cert_profile=req.required_cert_profile,
                            stage_timings_ms=timings,
                        )

                sub_offset_zup = (0, 0, 0)
                for r_ln in mpd_blocks[0][1]:
                    toks = r_ln.strip().split()
                    if len(toks) >= 15 and toks[0] == "1" and " ".join(toks[14:]).lower() == matched_block_name.lower():
                        sub_offset_zup = (
                            int(round(float(toks[2]))),
                            int(round(float(toks[4]))),
                            int(round(-float(toks[3]))),
                        )
                        break

                old_sub_boxes = [
                    b for idx_t in target_leaf_indices for b in state.placed_parts[tb_iids_in_order[idx_t]].world_boxes
                ]
                s_xmin = min(b.xmin for b in old_sub_boxes)
                s_ymin = min(b.ymin for b in old_sub_boxes)
                s_zmin = min(b.zmin for b in old_sub_boxes)
                s_xmax = max(b.xmax for b in old_sub_boxes)
                s_ymax = max(b.ymax for b in old_sub_boxes)
                s_zmax = max(b.zmax for b in old_sub_boxes)

                freed_counts: Dict[Tuple[str, int], int] = {}
                for idx_t in target_leaf_indices:
                    pl_old = state.placed_parts[tb_iids_in_order[idx_t]]
                    fk = (pl_old.part_id, int(pl_old.color_id))
                    freed_counts[fk] = freed_counts.get(fk, 0) + 1

                # Build retained `AssemblyState` strictly from validated `before_rec.assembly`!
                retained_state = AssemblyState()
                target_idx_set = set(target_leaf_indices)
                for idx_r, lf_r in enumerate(leaves_before):
                    if idx_r in target_idx_set:
                        continue
                    old_tb_iid = before_rec.leaf_to_tb_iid[lf_r.brick_instance_id]
                    pl_ret = state.placed_parts[old_tb_iid]
                    retained_state.place_root_part(
                        pl_ret.part_id,
                        LDUFrame(pl_ret.pose.rot_id, pl_ret.pose.pos),
                        is_grounded=bool(pl_ret.is_grounded),
                        color_id=int(pl_ret.color_id),
                    )

                old_courses = max(1, (s_zmax - s_zmin) // 24)
                desired_courses = (
                    old_courses + 2
                    if any(w in prompt_low for w in ("taller", "higher", "extend", "raise", "spire", "watchtower"))
                    else max(2, old_courses - 1 if "shorter" in prompt_low or "compact" in prompt_low else old_courses + 1)
                )
                avail_sub: Dict[str, List[Tuple[int, int]]] = {}
                if ledger.mode != "OPEN_CATALOG":
                    for k, q in rem_pool.items():
                        if q > 0:
                            if ":" in k:
                                mp, mc = k.rsplit(":", 1)
                                avail_sub.setdefault(mp, []).append((int(q), int(mc)))
                            else:
                                avail_sub.setdefault(k, []).append((int(q), preferred_color))
                    for (f_pid, f_cid), f_q in freed_counts.items():
                        avail_sub.setdefault(f_pid, []).append((int(f_q), int(f_cid)))

                quar_molds = get_quarantined_mold_ids()
                sub_molds = ("3003", "3004", "3001", "3005", "3062b", "4589")
                if ledger.mode != "OPEN_CATALOG":
                    sub_molds = tuple(m for m in sub_molds if m in avail_sub and m.lower() not in quar_molds) or tuple(
                        m for m in sorted(avail_sub.keys()) if m.lower() not in quar_molds
                    )[:16]

                ox_sub, oy_sub, oz_sub = sub_offset_zup
                new_sub_lines: List[str] = [f"0 FILE {matched_block_name}"]
                new_sub_used: List[Tuple[str, int]] = []
                sub_delta_steps: List[Any] = []
                sub_delta_groups: List[Tuple[int, ...]] = []
                sub_tag_seq = 0

                for _c_idx in range(desired_courses * 2):
                    fr_s = retained_state.get_active_frontier()
                    ports_s = [
                        ep
                        for ep in fr_s.ports
                        if ep.polarity == PortPolarity.STUD
                        and ep.world_frame.z_axis == (0, 0, 1)
                        and (s_xmin - 20) <= ep.world_frame.pos[0] <= (s_xmax + 20)
                        and (s_ymin - 20) <= ep.world_frame.pos[1] <= (s_ymax + 20)
                        and ep.world_frame.pos[2] >= max(0, s_zmin - 8)
                    ]
                    ports_s.sort(key=lambda ep: (ep.world_frame.pos[2], ep.world_frame.pos[0], ep.world_frame.pos[1]))
                    placed_c = False
                    for pid_s in sub_molds:
                        if not is_known_part_id(pid_s):
                            continue
                        rp_ok, _ = resolve_part_and_policy_eligibility(pid_s, True, req.catalog_license_policy)
                        if rp_ok is None:
                            continue
                        if ledger.mode == "OPEN_CATALOG":
                            col_s = preferred_color
                        else:
                            opts_s = [(q, c) for q, c in avail_sub.get(pid_s, []) if q > 0]
                            if not opts_s:
                                continue
                            pref_s = [c for q, c in opts_s if c == preferred_color]
                            col_s = pref_s[0] if pref_s else sorted(opts_s, reverse=True)[0][1]

                        prim_s = get_brick_primitive(pid_s)
                        for ep_s in ports_s:
                            for ps_s in prim_s.ports:
                                if not are_connectors_compatible(
                                    ep_s.connector_type, ep_s.polarity, ps_s.connector_type, ps_s.polarity
                                ):
                                    continue
                                for yaw_s in C4_Z_ROT_IDS:
                                    tw_s = ep_s.world_frame.compose(LDUFrame(yaw_s, (0, 0, 0)))
                                    inv_ls = relative_transform(ps_s.local_frame, LDUFrame(0, (0, 0, 0)))
                                    pose_w = tw_s.compose(inv_ls)
                                    wbs_s = tuple(b.transform(pose_w) for b in prim_s.hull_boxes)
                                    if any(
                                        b.xmin < s_xmin - 20
                                        or b.xmax > s_xmax + 20
                                        or b.ymin < s_ymin - 20
                                        or b.ymax > s_ymax + 20
                                        for b in wbs_s
                                    ):
                                        continue
                                    if retained_state.check_boxes_collision(wbs_s):
                                        continue
                                    if not adapter.check_insertion_corridor(retained_state, pid_s, pose_w):
                                        continue
                                    is_gr_s = min(b.zmin for b in wbs_s) <= 0
                                    tok_s = None
                                    try:
                                        tok_s = retained_state.push_trial_part(
                                            pid_s, pose_w, is_grounded=is_gr_s
                                        )
                                        if not adapter.evaluate_warm_equilibrium(
                                            retained_state,
                                            foundation_policy=req.foundation_policy.to_kernel_value(),
                                            kernel=kernel,
                                        ).is_stable:
                                            continue
                                    except ValueError:
                                        continue
                                    finally:
                                        if tok_s is not None:
                                            retained_state.pop_trial_part(tok_s)

                                    sub_iid = retained_state.place_root_part(
                                        pid_s, pose_w, is_grounded=is_gr_s, color_id=col_s
                                    )
                                    sub_delta_steps.append(
                                        adapter.build_place_part_step(
                                            instance_id=int(sub_iid),
                                            part_id=pid_s,
                                            pose=pose_w,
                                            is_grounded=is_gr_s,
                                        )
                                    )
                                    sub_delta_groups.append((int(sub_iid),))
                                    new_sub_used.append((pid_s, col_s))
                                    if ledger.mode != "OPEN_CATALOG":
                                        avail_sub[pid_s] = [
                                            (q - 1 if c == col_s else q, c)
                                            for q, c in avail_sub[pid_s]
                                            if (q - 1 if c == col_s else q) > 0
                                        ]
                                    local_pos = (
                                        float(pose_w.pos[0] - ox_sub),
                                        float(pose_w.pos[1] - oy_sub),
                                        float(pose_w.pos[2] - z_datum_shift - oz_sub),
                                    )
                                    cp_loc = ContinuousSE3Pose.from_matrix_and_pos(
                                        np.asarray(rot_id_to_matrix(pose_w.rot_id), dtype=np.float64),
                                        local_pos,
                                        orthonormalize=False,
                                    )
                                    while f"sub_reprompt_{sub_tag_seq:04d}" in existing_inst_tags:
                                        sub_tag_seq += 1
                                    s_tag = f"sub_reprompt_{sub_tag_seq:04d}"
                                    existing_inst_tags.add(s_tag)
                                    sub_tag_seq += 1
                                    new_sub_lines.append(f"0 !MIXER_INST {s_tag}")
                                    new_sub_lines.append(_topo_brick_se3_to_ldraw_line(pid_s, cp_loc, col_s))
                                    new_sub_lines.append("0 STEP")
                                    placed_c = True
                                    break
                                if placed_c:
                                    break
                            if placed_c:
                                break
                        if placed_c:
                            break
                    if not placed_c:
                        break

                lm_roles = detect_requested_landmark_roles(prompt_low)
                if lm_roles and new_sub_used:
                    quar_uc5 = get_quarantined_mold_ids()
                    rem_inv_sub: Dict[str, int] | None = None
                    allowed_lm_ids: List[str] | None = None
                    if ledger.mode != "OPEN_CATALOG":
                        rem_inv_sub = {}
                        for mp, lst in avail_sub.items():
                            if mp.lower() in quar_uc5:
                                continue
                            tot_m = sum(mq for mq, _mc in lst if mq > 0)
                            if tot_m > 0:
                                rem_inv_sub[mp] = tot_m
                        allowed_lm_ids = sorted(rem_inv_sub.keys())
                    else:
                        clean_union: List[str] = []
                        for r_nm in lm_roles:
                            c_r, _ = get_calibrated_landmark_part_ids_for_role(r_nm, lic_arg)
                            for pid_r in c_r:
                                if pid_r not in clean_union:
                                    clean_union.append(pid_r)
                        allowed_lm_ids = clean_union
                    top_z = max(
                        b.zmax
                        for b in retained_state.placed_parts[list(retained_state.placed_parts.keys())[-1]].world_boxes
                    )
                    lm_reqs_sub = [
                        adapter.make_landmark_request(
                            role=r_nm,
                            anchor_box_ldu=LDUBox(
                                s_xmin - 20, s_ymin - 20, max(0, top_z - 24), s_xmax + 20, s_ymax + 20, top_z + 24
                            ),
                            preferred_color_id=preferred_color,
                            license_filter=lic_arg,
                        )
                        for r_nm in lm_roles
                    ]
                    added_lms = adapter.attach_landmarks(
                        kernel=kernel,
                        state=retained_state,
                        requests=lm_reqs_sub,
                        default_license_filter=lic_arg,
                        allowed_part_ids=allowed_lm_ids,
                        rem_inv=rem_inv_sub,
                        foundation_policy_str=req.foundation_policy.to_kernel_value(),
                    )
                    for l_idx, (liid, l_pid, l_pose, l_is_gr) in enumerate(added_lms):
                        l_col = int(retained_state.placed_parts[int(liid)].color_id)
                        if ledger.mode != "OPEN_CATALOG":
                            opts_lm = [(mq, mc) for mq, mc in avail_sub.get(l_pid, []) if mq > 0]
                            if opts_lm:
                                pref_hits = [mc for mq, mc in opts_lm if mc == preferred_color]
                                l_col = pref_hits[0] if pref_hits else sorted(opts_lm, reverse=True)[0][1]
                                avail_sub[l_pid] = [
                                    (mq - 1 if mc == l_col else mq, mc)
                                    for mq, mc in opts_lm
                                    if (mq - 1 if mc == l_col else mq) > 0
                                ]
                                retained_state.set_part_color(int(liid), int(l_col))
                        new_sub_used.append((l_pid, l_col))
                        sub_delta_steps.append(
                            adapter.build_place_part_step(
                                instance_id=int(liid),
                                part_id=l_pid,
                                pose=l_pose,
                                is_grounded=bool(l_is_gr),
                            )
                        )
                        sub_delta_groups.append((int(liid),))
                        cp_lm = ContinuousSE3Pose.from_matrix_and_pos(
                            np.asarray(rot_id_to_matrix(l_pose.rot_id), dtype=np.float64),
                            (
                                float(l_pose.pos[0] - ox_sub),
                                float(l_pose.pos[1] - oy_sub),
                                float(l_pose.pos[2] - z_datum_shift - oz_sub),
                            ),
                            orthonormalize=False,
                        )
                        lm_seq = l_idx
                        while f"sub_lm_{lm_seq:04d}" in existing_inst_tags:
                            lm_seq += 1
                        lm_tag = f"sub_lm_{lm_seq:04d}"
                        existing_inst_tags.add(lm_tag)
                        new_sub_lines.append(f"0 !MIXER_INST {lm_tag}")
                        new_sub_lines.append(_topo_brick_se3_to_ldraw_line(l_pid, cp_lm, l_col))

                new_sub_lines.append("0 NOFILE")
                if new_sub_used:
                    spliced_blocks: List[str] = []
                    for b_nm, b_lns in mpd_blocks:
                        if b_nm == matched_block_name:
                            spliced_blocks.append("\n".join(new_sub_lines))
                        else:
                            spliced_blocks.append("\n".join(b_lns))
                    after_sub_mpd = "\n".join(spliced_blocks) + "\n"

                    fresh_led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
                    if req.inventory_snapshot.is_total_stock:
                        fresh_led.record_used_parts(
                            [(p.part_id, int(p.color_id)) for p in retained_state.placed_parts.values()]
                        )
                    else:
                        net_add: List[Tuple[str, int]] = []
                        freed_mut = dict(freed_counts)
                        for npid, ncid in new_sub_used:
                            if freed_mut.get((npid, ncid), 0) > 0:
                                freed_mut[(npid, ncid)] -= 1
                            else:
                                net_add.append((npid, ncid))
                        fresh_led.record_used_parts(net_add)

                    led_sub_rep = fresh_led.to_report()
                    timings["uc5_edit_ms"] = round((time.perf_counter() - t_ed0) * 1000.0, 2)
                    active_sub_provs = {"uc5_editor": "submodel_scoped_reprompt_realizer"}
                    sub_trace = adapter.build_execution_trace(
                        sub_delta_steps,
                        allow_subassemblies=False,
                        trace_source="uc5_submodel_reprompt",
                    )
                    sub_evidence = build_imported_edit_evidence(
                        edit_kind=ImportedEditKind.SUBMODEL_REPLACEMENT,
                        before_rec=before_rec,
                        after_mpd_text=after_sub_mpd,
                        delta_tb_iid_steps=sub_delta_groups,
                    )
                    gate_sub = call_final_artifact_gate(
                        assembly=retained_state,
                        exported_mpd_text=after_sub_mpd,
                        required_profile=req.required_cert_profile,
                        expected_foundation_policy=req.foundation_policy,
                        inventory_ledger_report=led_sub_rep,
                        catalog_policy=req.catalog_license_policy,
                        model_policy=req.model_license_policy,
                        execution_trace=sub_trace,
                        before_edit_mpd_text=stamped_before,
                        locked_instance_ids=req.locked_instance_ids,
                        imported_edit_evidence=sub_evidence,
                        active_providers=active_sub_provs,
                        kernel_adapter=adapter,
                        inventory_input_snapshot=req.inventory_snapshot,
                        constraint_context=VerifiedConstraintContext.from_request(
                            req, imported_edit_evidence=sub_evidence
                        ),
                    )
                    if gate_sub.passed:
                        eff_sub_interp = (
                            intent.interpretation.with_executed_target("imported_edit:submodel_replacement")
                            if intent.interpretation is not None
                            else None
                        )
                        unchecked_sub = eff_sub_interp.unchecked_modifiers if eff_sub_interp is not None else ()
                        sub_vis = VisualCritiqueScores(
                            mesh_overlap_status=MeasurementAvailability.NOT_APPLICABLE,
                            target_reprojection_status=MeasurementAvailability.NOT_APPLICABLE,
                            source_photo_status=MeasurementAvailability.NOT_APPLICABLE,
                        )
                        sub_fidelity = build_not_applicable_target_fidelity_record(
                            edit_kind_label="submodel_replacement",
                            delivered_mpd_text=gate_sub.stamped_mpd_text,
                            visual_scores=sub_vis,
                        )
                        return build_verified_architect_result(
                            request=req,
                            job_id=ctx.job_id,
                            gate_outcome=gate_sub,
                            intended_status=(
                                TerminalStatus.CERTIFIED_PARTIAL if unchecked_sub else TerminalStatus.SUCCEEDED
                            ),
                            success_reason=f"Submodel {matched_block_name!r} re-prompted and certified.",
                            intent_interpretation=eff_sub_interp,
                            target_fidelity=sub_fidelity,
                            visual_scores=sub_vis,
                            unmet_predicates=tuple(f"UNCHECKED_MODIFIER: {m}" for m in unchecked_sub),
                            inventory_ledger=led_sub_rep,
                            active_providers=active_sub_provs,
                            core_skin_exposure_map=compute_core_skin_exposure_map(
                                retained_state, gate_sub.stamped_mpd_text
                            ),
                            candidates_evaluated=1,
                            refinement_iterations_used=1,
                            peak_phys_footprint_mb=get_process_phys_footprint_mb(),
                            stage_timings_ms=timings,
                        )

    # -----------------------------------------------------------------------
    # Mode C: Frontier Constructive Addition
    # -----------------------------------------------------------------------
    quar_frontier = get_quarantined_mold_ids()
    cand_molds = ("3004", "3003", "3001", "3005", "4589", "3023", "3024")
    if ledger.mode != "OPEN_CATALOG":
        avail_by_mold: Dict[str, List[Tuple[int, int]]] = {}
        for k, q in rem_pool.items():
            if q <= 0:
                continue
            if ":" in k:
                mp, mc = k.rsplit(":", 1)
                if mp.lower() not in quar_frontier:
                    avail_by_mold.setdefault(mp, []).append((int(q), int(mc)))
            else:
                if k.lower() not in quar_frontier:
                    avail_by_mold.setdefault(k, []).append((int(q), preferred_color))
        cand_molds = tuple(m for m in cand_molds if m in avail_by_mold) or tuple(sorted(avail_by_mold.keys())[:16])
    else:
        avail_by_mold = {}

    region_box = req.edit_scope.region_bounds_ldu if (req.edit_scope and req.edit_scope.region_bounds_ldu) else None
    added_lines: List[str] = []
    added_records: List[Tuple[str, int]] = []
    max_additions = 3 if any(w in prompt_low for w in ("turret", "tower", "crenellation")) else 2

    delta_trace_steps: List[Any] = []
    delta_iid_groups: List[Tuple[int, ...]] = []
    edit_tag_seq = 0

    for _step_add in range(max_additions):
        fr = state.get_active_frontier()
        ports = [
            ep
            for ep in fr.ports
            if ep.polarity == PortPolarity.STUD
            and ep.world_frame.z_axis == (0, 0, 1)
            and (
                region_box is None
                or (
                    region_box.xmin <= ep.world_frame.pos[0] <= region_box.xmax
                    and region_box.ymin <= ep.world_frame.pos[1] <= region_box.ymax
                    and region_box.zmin <= ep.world_frame.pos[2] <= region_box.zmax
                )
            )
        ]
        ports.sort(key=lambda ep: (-ep.world_frame.pos[2], ep.world_frame.pos[0], ep.world_frame.pos[1]))
        placed_step = False
        for pid in cand_molds:
            if not is_known_part_id(pid):
                continue
            res_p, _ = resolve_part_and_policy_eligibility(pid, True, req.catalog_license_policy)
            if res_p is None:
                continue

            if ledger.mode == "OPEN_CATALOG":
                col_choice = preferred_color
            else:
                opts = [(q, c) for q, c in avail_by_mold.get(pid, []) if q > 0]
                if not opts:
                    continue
                pref_match = [c for q, c in opts if c == preferred_color]
                col_choice = pref_match[0] if pref_match else sorted(opts, reverse=True)[0][1]

            prim_c = get_brick_primitive(pid)
            for ep in ports:
                for ps in prim_c.ports:
                    if not are_connectors_compatible(ep.connector_type, ep.polarity, ps.connector_type, ps.polarity):
                        continue
                    for yaw in C4_Z_ROT_IDS:
                        tw = ep.world_frame.compose(LDUFrame(yaw, (0, 0, 0)))
                        inv_l = relative_transform(ps.local_frame, LDUFrame(0, (0, 0, 0)))
                        c_pose = tw.compose(inv_l)
                        wbs = tuple(b.transform(c_pose) for b in prim_c.hull_boxes)
                        if state.check_boxes_collision(wbs):
                            continue
                        if not adapter.check_insertion_corridor(state, pid, c_pose):
                            continue
                        is_gr_c = min(b.zmin for b in wbs) <= 0
                        tok = None
                        try:
                            tok = state.push_trial_part(pid, c_pose, is_grounded=is_gr_c)
                            if not adapter.evaluate_warm_equilibrium(
                                state,
                                foundation_policy=req.foundation_policy.to_kernel_value(),
                                kernel=kernel,
                            ).is_stable:
                                continue
                        except ValueError:
                            continue
                        finally:
                            if tok is not None:
                                state.pop_trial_part(tok)

                        new_tb_iid = state.place_root_part(pid, c_pose, is_grounded=is_gr_c, color_id=col_choice)
                        delta_trace_steps.append(
                            adapter.build_place_part_step(
                                instance_id=int(new_tb_iid),
                                part_id=pid,
                                pose=c_pose,
                                is_grounded=is_gr_c,
                            )
                        )
                        delta_iid_groups.append((int(new_tb_iid),))
                        added_records.append((pid, col_choice))
                        if ledger.mode != "OPEN_CATALOG":
                            avail_by_mold[pid] = [
                                (q - 1 if c == col_choice else q, c)
                                for q, c in avail_by_mold[pid]
                                if (q - 1 if c == col_choice else q) > 0
                            ]
                        cp_se3 = ContinuousSE3Pose.from_matrix_and_pos(
                            np.asarray(rot_id_to_matrix(c_pose.rot_id), dtype=np.float64),
                            (float(c_pose.pos[0]), float(c_pose.pos[1]), float(c_pose.pos[2] - z_datum_shift)),
                            orthonormalize=False,
                        )
                        while f"edit_add_{edit_tag_seq:04d}" in existing_inst_tags:
                            edit_tag_seq += 1
                        new_tag = f"edit_add_{edit_tag_seq:04d}"
                        existing_inst_tags.add(new_tag)
                        added_lines.append(f"0 !MIXER_INST {new_tag}")
                        added_lines.append(_topo_brick_se3_to_ldraw_line(pid, cp_se3, col_choice))
                        placed_step = True
                        break
                    if placed_step:
                        break
                if placed_step:
                    break
            if placed_step:
                break
        if not placed_step:
            break

    if not added_records:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason="No certified conflict-free addition found within edit_scope and remaining inventory.",
            cert_profile=req.required_cert_profile,
            inventory_ledger=ledger.to_report(),
            candidates_evaluated=1,
            stage_timings_ms=timings,
        )

    ledger.record_used_parts(added_records)
    led_rep = ledger.to_report()

    if "0 NOFILE" in stamped_before:
        after_mpd = stamped_before.replace("0 NOFILE", "\n".join(added_lines) + "\n0 NOFILE", 1)
    else:
        after_mpd = stamped_before.rstrip("\n") + "\n" + "\n".join(added_lines) + "\n"

    timings["uc5_edit_ms"] = round((time.perf_counter() - t_ed0) * 1000.0, 2)

    t_gate = time.perf_counter()
    delta_trace = adapter.build_execution_trace(
        delta_trace_steps,
        allow_subassemblies=False,
        trace_source="uc5_delta_frontier_edit",
    )
    evidence = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=before_rec,
        after_mpd_text=after_mpd,
        delta_tb_iid_steps=delta_iid_groups,
    )
    active_ed_provs = {"uc5_editor": "deterministic_frontier_editor"}
    gate = call_final_artifact_gate(
        assembly=state,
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
        active_providers=active_ed_provs,
        kernel_adapter=adapter,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(
            req, imported_edit_evidence=evidence
        ),
    )
    timings["final_gate_ms"] = round((time.perf_counter() - t_gate) * 1000.0, 2)

    eff_front_interp = (
        intent.interpretation.with_executed_target("imported_edit:frontier_addition")
        if intent.interpretation is not None
        else None
    )
    unchecked_front = eff_front_interp.unchecked_modifiers if eff_front_interp is not None else ()
    front_vis = VisualCritiqueScores(
        mesh_overlap_status=MeasurementAvailability.NOT_APPLICABLE,
        target_reprojection_status=MeasurementAvailability.NOT_APPLICABLE,
        source_photo_status=MeasurementAvailability.NOT_APPLICABLE,
    )
    front_fidelity = (
        build_not_applicable_target_fidelity_record(
            edit_kind_label="frontier_addition",
            delivered_mpd_text=gate.stamped_mpd_text,
            visual_scores=front_vis,
        )
        if gate.passed
        else None
    )
    return build_verified_architect_result(
        request=req,
        job_id=ctx.job_id,
        gate_outcome=gate,
        intended_status=TerminalStatus.CERTIFIED_PARTIAL if unchecked_front else TerminalStatus.SUCCEEDED,
        success_reason="Transactional UC5 edit certified and verified.",
        intent_interpretation=eff_front_interp,
        target_fidelity=front_fidelity,
        visual_scores=front_vis,
        unmet_predicates=tuple(f"UNCHECKED_MODIFIER: {m}" for m in unchecked_front),
        inventory_ledger=led_rep,
        active_providers=active_ed_provs,
        core_skin_exposure_map=compute_core_skin_exposure_map(state, gate.stamped_mpd_text) if gate.passed else {},
        candidates_evaluated=1,
        refinement_iterations_used=1,
        peak_phys_footprint_mb=get_process_phys_footprint_mb(),
        stage_timings_ms=timings,
    )
