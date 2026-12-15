"""
Inventory Reservation, `.dat`-Verified Landmark Seating, Compositional Subassembly Node Building,
and `.mpd` Export Helpers (`src/mixer_architect/planner/landmark_seating.py`, `Phase Y5.2`).

Extracted from `planner/portfolio_search.py` so portfolio search stays within its `< 950` LOC
responsibility ceiling while routing all `topo_brick` execution through `KernelCapabilityAdapter`.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from mixer_architect.contracts import (
    CandidatePlan,
    FoundationPolicySpec,
    TargetBundle,
)
from mixer_architect.dsl.csg_compiler import (
    CompiledSceneArtifacts,
    build_exact_ldu_adaptive_target,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilities, KernelCapabilityAdapter
from mixer_architect.planner.envelope_sizer import BASEPLATE_PART_IDS
from mixer_architect.verification.ldraw_datum_guard import (
    get_calibrated_landmark_part_ids_for_role,
    get_quarantined_mold_ids,
    verify_delivered_mpd_dat_and_joints,
)


def reserve_scene_items_on_cloned_ledger(
    base_ledger: SceneInventoryLedger,
    bundle: TargetBundle,
    foundation_policy: FoundationPolicySpec,
    baseplate_in_bom: bool,
    lic_filter_arg: str,
) -> Tuple[SceneInventoryLedger, Dict[str, int], Dict[str, Tuple[str, int]]]:
    """
    Clone `base_ledger` for an isolated candidate run and pre-reserve:
      1. Baseplate (`baseplate_in_bom=True` under `CLUTCHED_BASEPLATE` in finite stock),
      2. Semantic landmarks (`LandmarkSlotSpec` -> `LANDMARK_DETAIL_INDEX`).
    Returns `(candidate_ledger, reserved_summary, slot_id_to_reserved_part_color)`.
    """
    import topo_brick as tb

    led = copy.deepcopy(base_ledger)
    reserved_summary: Dict[str, int] = {}
    landmark_picks: Dict[str, Tuple[str, int]] = {}
    if led.mode == "OPEN_CATALOG":
        return led, reserved_summary, landmark_picks

    if foundation_policy == FoundationPolicySpec.CLUTCHED_BASEPLATE and baseplate_in_bom:
        for bp_id in BASEPLATE_PART_IDS:
            matching_keys = [
                k
                for k in sorted(led.usable_under_policy.keys())
                if (k == bp_id or k.startswith(f"{bp_id}:")) and led.available_unreserved(k) > 0
            ]
            if matching_keys:
                led.reserve(matching_keys[0], 1)
                reserved_summary[matching_keys[0]] = reserved_summary.get(matching_keys[0], 0) + 1
                break

    quarantined = get_quarantined_mold_ids()
    lm_index = getattr(tb, "LANDMARK_DETAIL_INDEX", None)
    if lm_index is not None:
        for slot in bundle.landmark_slots:
            entries = lm_index.query_role(slot.role, license_filter=lic_filter_arg)
            picked_key: Optional[str] = None
            picked_pair: Optional[Tuple[str, int]] = None
            for ent in entries:
                pid = ent.part_id
                if pid.lower() in quarantined:
                    continue
                if led.mode == "FINITE_SHAPE_ONLY":
                    if led.available_unreserved(pid) > 0:
                        picked_key = pid
                        picked_pair = (pid, int(slot.preferred_color_id or 15))
                        break
                else:
                    if slot.preferred_color_id is not None:
                        pref_k = f"{pid}:{int(slot.preferred_color_id)}"
                        if led.available_unreserved(pref_k) > 0:
                            picked_key = pref_k
                            picked_pair = (pid, int(slot.preferred_color_id))
                            break
                    cands_k = [
                        (led.available_unreserved(k), k)
                        for k in sorted(led.usable_under_policy.keys())
                        if k.startswith(f"{pid}:") and led.available_unreserved(k) > 0
                    ]
                    if cands_k:
                        cands_k.sort(reverse=True)
                        picked_key = cands_k[0][1]
                        picked_pair = (pid, int(picked_key.rsplit(":", 1)[1]))
                        break
            if picked_key is not None and picked_pair is not None:
                led.reserve(picked_key, 1)
                reserved_summary[picked_key] = reserved_summary.get(picked_key, 0) + 1
                landmark_picks[slot.slot_id] = picked_pair

    return led, reserved_summary, landmark_picks


def build_colored_spec_from_ledger(
    led: SceneInventoryLedger,
    include_reserved: bool = False,
) -> Tuple[Optional[Any], Tuple[str, ...]]:
    import topo_brick as tb

    if led.mode != "FINITE_COLORED" or not hasattr(tb, "ColoredInventorySpec"):
        return None, ()
    quarantined = get_quarantined_mold_ids()
    counts_clean: Dict[Tuple[str, int], int] = {}
    counts_all: Dict[Tuple[str, int], int] = {}
    skipped_pids: set[str] = set()
    for k in sorted(led.usable_under_policy.keys()):
        qty = (led.usable_under_policy[k] - led.used.get(k, 0)) if include_reserved else led.available_unreserved(k)
        if qty > 0 and ":" in k:
            pid, cid_s = k.rsplit(":", 1)
            counts_all[(pid, int(cid_s))] = int(qty)
            if pid.lower() in quarantined:
                skipped_pids.add(pid)
            else:
                counts_clean[(pid, int(cid_s))] = int(qty)
    eff_counts = counts_clean if counts_clean else counts_all
    eff_skipped = tuple(sorted(skipped_pids)) if counts_clean else ()
    return (
        tb.ColoredInventorySpec(
            counts=eff_counts,
            allow_hidden_color_substitution=bool(led.snapshot.allow_hidden_color_substitution),
            allow_same_footprint_split=bool(getattr(led.snapshot, "allow_same_footprint_split", True)),
            seam_coherence_weight=0.75,
        ),
        eff_skipped,
    )


def attach_verified_landmarks_post_realization(
    *,
    kernel: Any,
    assembly: Any,
    slots: Tuple[Any, ...],
    sx: int,
    sy: int,
    lic_arg: str,
    cand_ledger: SceneInventoryLedger,
    eff_foundation: FoundationPolicySpec,
    base_trace: Optional[Any] = None,
    adapter: Optional[KernelCapabilityAdapter] = None,
) -> List[str]:
    """
    Attach `.dat`-verified, upright, seated semantic landmarks (`Phase X1.1` & `X1.4`) onto `assembly`
    without touching `vendor/topo_brick/`, recording explicit substitution or omission notes when
    primary `v5.2.0` seeds (e.g. `3957b`) are quarantined.
    """
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUBox

    eff_adapter = adapter or KernelCapabilityAdapter()
    notes: List[str] = []
    if not slots or assembly.num_parts == 0:
        return notes

    used_fin: Dict[Tuple[str, int], int] = {}
    if cand_ledger.mode == "FINITE_COLORED":
        for pb in assembly.placed_parts.values():
            bk = (pb.part_id, int(getattr(pb, "color_id", 15)))
            used_fin[bk] = used_fin.get(bk, 0) + 1

    rem_col: Optional[Dict[Tuple[str, int], int]] = None
    rem_inv: Optional[Dict[str, int]] = None
    if cand_ledger.mode == "FINITE_COLORED":
        rem_col = {}
        rem_inv = {}
        for k_all, u_tot in cand_ledger.usable_under_policy.items():
            if ":" in k_all:
                pk, ck = k_all.rsplit(":", 1)
                rq = u_tot - cand_ledger.used.get(k_all, 0) - used_fin.get((pk, int(ck)), 0)
                if rq > 0:
                    rem_col[(pk, int(ck))] = rq
                    rem_inv[pk] = rem_inv.get(pk, 0) + rq
    elif cand_ledger.mode == "FINITE_SHAPE_ONLY":
        used_shp: Dict[str, int] = {}
        for pb in assembly.placed_parts.values():
            used_shp[pb.part_id] = used_shp.get(pb.part_id, 0) + 1
        rem_inv = {
            pk: u_tot - cand_ledger.used.get(pk, 0) - used_shp.get(pk, 0)
            for pk, u_tot in cand_ledger.usable_under_policy.items()
            if (u_tot - cand_ledger.used.get(pk, 0) - used_shp.get(pk, 0)) > 0
        }

    added_steps: List[Any] = []
    quar_set_low = {m.lower() for m in get_quarantined_mold_ids()}
    for slot in slots:
        all_role_recs = tb.LANDMARK_DETAIL_INDEX.query_role(slot.role, license_filter=lic_arg)
        clean_pids, quar_pids = get_calibrated_landmark_part_ids_for_role(slot.role, lic_arg)
        eff_clean = [p for p in clean_pids if rem_inv.get(p, 0) > 0] if rem_inv is not None else list(clean_pids)

        if not eff_clean:
            if quar_pids:
                notes.append(
                    f"{slot.slot_id} ({slot.role}): omitted — quarantined mold(s) {list(quar_pids[:3])} "
                    f"have >4.5 LDU .dat/port offset and 0 clean molds are available under {lic_arg}/{cand_ledger.mode}."
                )
            else:
                notes.append(f"{slot.slot_id} ({slot.role}): omitted — 0 eligible molds in stock.")
            continue

        ab = slot.anchor_box_ldu
        req_one = eff_adapter.make_landmark_request(
            role=slot.role,
            anchor_box_ldu=LDUBox(
                ab.xmin - sx, ab.ymin - sy, max(0, ab.zmin), ab.xmax - sx, ab.ymax - sy, max(1, ab.zmax)
            ),
            preferred_color_id=slot.preferred_color_id,
            license_filter=lic_arg,
        )

        trial_asm = assembly.clone_cold_rebuild()
        added_one = eff_adapter.attach_landmarks(
            kernel=kernel,
            state=trial_asm,
            requests=[req_one],
            default_license_filter=lic_arg,
            allowed_part_ids=eff_clean,
            rem_inv=dict(rem_inv) if rem_inv is not None else None,
            foundation_policy_str=eff_foundation.to_kernel_value(),
        )
        if not added_one:
            if quar_pids:
                notes.append(
                    f"{slot.slot_id} ({slot.role}): omitted — quarantined {quar_pids[0]} skipped and no clean mold seated on exposed port."
                )
            else:
                notes.append(f"{slot.slot_id} ({slot.role}): omitted — no collision-free exposed port in anchor box.")
            continue

        _lid_t, lpid_t, lpose_t, lgr_t = added_one[0]
        if slot.role == "BAR_POLE_ANTENNA" and lpose_t.z_axis != (0, 0, 1):
            notes.append(
                f"{slot.slot_id} ({slot.role}): omitted — candidate {lpid_t} attached non-upright ({lpose_t.z_axis})."
            )
            continue

        trial_mpd = trial_asm.to_ldraw_mpd(model_name="trial_lm.ldr")
        dat_chk = verify_delivered_mpd_dat_and_joints(trial_mpd, assembly=trial_asm)
        if not dat_chk.passed:
            notes.append(
                f"{slot.slot_id} ({slot.role}): omitted — candidate {lpid_t} rejected by .dat joint check ({dat_chk.reasons[:1]})."
            )
            continue

        picked_color = int(slot.preferred_color_id or 15)
        if rem_col is not None:
            opts_c = [(q, c) for (p2, c), q in rem_col.items() if p2 == lpid_t and q > 0]
            if opts_c:
                pref_c = [
                    c for _q, c in opts_c if slot.preferred_color_id is not None and c == int(slot.preferred_color_id)
                ]
                picked_color = pref_c[0] if pref_c else sorted(opts_c, reverse=True)[0][1]
                rem_col[(lpid_t, picked_color)] = max(0, rem_col[(lpid_t, picked_color)] - 1)
        if rem_inv is not None and lpid_t in rem_inv:
            rem_inv[lpid_t] = max(0, rem_inv[lpid_t] - 1)

        new_iid = assembly.place_root_part(lpid_t, lpose_t, is_grounded=bool(lgr_t), color_id=int(picked_color))
        added_steps.append(
            eff_adapter.build_place_part_step(
                instance_id=int(new_iid),
                part_id=lpid_t,
                pose=lpose_t,
                is_grounded=bool(lgr_t),
            )
        )
        role_ids_low = [r.part_id.lower() for r in all_role_recs]
        placed_rank = role_ids_low.index(lpid_t.lower()) if lpid_t.lower() in role_ids_low else len(role_ids_low)
        quar_higher = [r.part_id for r in all_role_recs[:placed_rank] if r.part_id.lower() in quar_set_low]
        if quar_higher:
            notes.append(
                f"{slot.slot_id} ({slot.role}): substituted verified seated mold {lpid_t} "
                f"(quarantined {quar_higher[0]} due to .dat/port frame offset)"
            )

    if added_steps:
        base_tr = getattr(assembly, "_execution_trace", None) or base_trace
        if base_tr is not None:
            assembly._execution_trace = eff_adapter.build_execution_trace(  # type: ignore[attr-defined]
                list(base_tr.steps) + added_steps,
                allow_subassemblies=bool(base_tr.allow_subassemblies),
                trace_source="body_plus_verified_landmarks",
            )
    return notes


def export_compositional_or_flat_mpd(
    *,
    assembly: Any,
    compiled: CompiledSceneArtifacts,
    sx: int,
    sy: int,
    model_name: str,
) -> str:
    import topo_brick as tb

    if (
        assembly.num_parts > 0
        and len(compiled.submodels) >= 2
        and hasattr(tb, "SubmodelRealizationRecord")
        and hasattr(tb, "export_compositional_mpd")
    ):
        from topo_brick.interface.ldu_frames import LDUFrame

        sub_meta = []
        inst_map = {n.submodel_instance_id: n for n in compiled.target_bundle.mpd_submodel_graph.instances}
        for idx_cs, cs in enumerate(compiled.submodels):
            vx_min = float(np.min(cs.verts_world_ldu[:, 0])) - float(sx)
            vy_min = float(np.min(cs.verts_world_ldu[:, 1])) - float(sy)
            vz_min = max(0.0, float(np.min(cs.verts_world_ldu[:, 2])))
            vx_max = float(np.max(cs.verts_world_ldu[:, 0])) - float(sx)
            vy_max = float(np.max(cs.verts_world_ldu[:, 1])) - float(sy)
            vz_max = float(np.max(cs.verts_world_ldu[:, 2]))
            wx_s = int(math.floor(vx_min / 20.0)) * 20
            wy_s = int(math.floor(vy_min / 20.0)) * 20
            wz_s = max(0, int(round(vz_min / 8.0)) * 8)
            is_child = 1 if inst_map[cs.instance_id].parent_submodel_instance_id is not None else 0
            sub_meta.append(
                (
                    idx_cs,
                    f"{cs.instance_id}_{cs.definition_name}",
                    (wx_s, wy_s, wz_s),
                    (vx_min, vy_min, vz_min, vx_max, vy_max, vz_max),
                    is_child,
                )
            )
        entries_by_idx: Dict[int, List[Tuple[int, str, Any, int]]] = {m[0]: [] for m in sub_meta}
        for w_iid, pl in sorted(assembly.placed_parts.items()):
            cx = 0.5 * (min(b.xmin for b in pl.world_boxes) + max(b.xmax for b in pl.world_boxes))
            cy = 0.5 * (min(b.ymin for b in pl.world_boxes) + max(b.ymax for b in pl.world_boxes))
            cz = 0.5 * (min(b.zmin for b in pl.world_boxes) + max(b.zmax for b in pl.world_boxes))
            best_key = None
            best_idx = 0
            for m_idx, _m_name, _m_off, (bx0, by0, bz0, bx1, by1, bz1), is_ch in sub_meta:
                dx = max(0.0, bx0 - cx, cx - bx1)
                dy = max(0.0, by0 - cy, cy - by1)
                dz = max(0.0, bz0 - cz, cz - bz1)
                dist2 = dx * dx + dy * dy + dz * dz
                cand_k = (round(dist2, 2), -is_ch, m_idx)
                if best_key is None or cand_k < best_key:
                    best_key = cand_k
                    best_idx = m_idx
            wx_b, wy_b, wz_b = sub_meta[best_idx][2]
            loc_pose = LDUFrame(
                pl.pose.rot_id,
                (pl.pose.pos[0] - wx_b, pl.pose.pos[1] - wy_b, pl.pose.pos[2] - wz_b),
            )
            entries_by_idx[best_idx].append((int(w_iid), pl.part_id, loc_pose, int(pl.color_id)))
        recs = [
            tb.SubmodelRealizationRecord(
                submodel_name=m_name,
                world_offset_ldu=m_off,
                local_part_entries=tuple(entries_by_idx[m_idx]),
            )
            for m_idx, m_name, m_off, _bb, _ch in sub_meta
            if entries_by_idx[m_idx]
        ]
        if len(recs) >= 2:
            return tb.export_compositional_mpd(
                submodel_records=recs,
                state=assembly,
                main_model_name=model_name,
            )
    return assembly.to_ldraw_mpd(model_name=model_name)


def try_realize_megastructure_macro_blocks(
    *,
    adapter: KernelCapabilityAdapter,
    kernel: Any,
    adap_merged: Any,
    hollow_arg: Optional[Any],
    forbidden_tb: Tuple[Any, ...],
    eff_foundation: FoundationPolicySpec,
    has_openings: bool,
    inv_v51: Optional[Dict[str, int]],
    col_spec_body: Optional[Any],
    col_v_shifted: np.ndarray,
    col_c_srgb: Optional[np.ndarray],
) -> Optional[Any]:
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUBox

    occ6_m = adap_merged.occ_5x5x6
    if hollow_arg is not None and hasattr(tb, "apply_hollow_shell_policy"):
        _, occ6_m = tb.apply_hollow_shell_policy(
            adap_merged.occ_5x5x2,
            adap_merged.occ_5x5x6,
            hollow_arg,
            forbidden_support_boxes=forbidden_tb,
        )
    nx_m, ny_m, nz_m = adap_merged.nx_studs, adap_merged.ny_studs, adap_merged.nz_courses
    occ_course = occ6_m.reshape(nx_m, 4, ny_m, 4, nz_m, 4).mean(axis=(1, 3, 5)) >= 0.20
    for fb in forbidden_tb:
        ix0 = max(0, fb.xmin // 20)
        ix1 = min(nx_m, (fb.xmax + 19) // 20)
        iy0 = max(0, fb.ymin // 20)
        iy1 = min(ny_m, (fb.ymax + 19) // 20)
        iz0 = max(0, fb.zmin // 24)
        iz1 = min(nz_m, (fb.zmax + 23) // 24)
        occ_course[ix0:ix1, iy0:iy1, iz0:iz1] = False

    skip_macro_for_cantilever = False
    if eff_foundation == FoundationPolicySpec.TABLE_FRICTION_ONLY and nz_m > 1:
        base_xy = occ_course[:, :, 0]
        upper_xy = np.any(occ_course[:, :, 1:], axis=2)
        if not np.any(base_xy) and np.any(upper_xy):
            skip_macro_for_cantilever = True
        elif np.any(base_xy) and np.any(upper_xy):
            bx_idx, by_idx = np.nonzero(base_xy)
            ux_idx, uy_idx = np.nonzero(upper_xy)
            overhang_studs = max(
                int(bx_idx.min()) - int(ux_idx.min()),
                int(ux_idx.max()) - int(bx_idx.max()),
                int(by_idx.min()) - int(uy_idx.min()),
                int(uy_idx.max()) - int(by_idx.max()),
            )
            if overhang_studs > 3:
                skip_macro_for_cantilever = True

    macro_boxes: List[LDUBox] = []
    if not skip_macro_for_cantilever:
        for iz in range(nz_m):
            z0_b, z1_b = iz * 24, (iz + 1) * 24
            for iy in range(ny_m):
                y0_b, y1_b = iy * 20, (iy + 1) * 20
                row = occ_course[:, iy, iz]
                ix = 0
                while ix < nx_m:
                    if not row[ix]:
                        ix += 1
                        continue
                    ix_end = ix + 1
                    while ix_end < nx_m and row[ix_end]:
                        ix_end += 1
                    macro_boxes.append(LDUBox(ix * 20, y0_b, z0_b, ix_end * 20, y1_b, z1_b))
                    ix = ix_end

    if not macro_boxes:
        return None

    macro_tf = tb.TargetShapeBoxes(boxes=tuple(macro_boxes))
    macro_res = adapter.realize_target(
        macro_tf,
        kernel=kernel,
        macro_block_mode="force",
        allowed_part_ids=tb.EXTENDED_10PART_RECT_KIT,
        support_policy="none" if has_openings else "minimal_permanent_pillars",
        foundation_policy=eff_foundation.to_kernel_value(),
        forbidden_support_boxes=forbidden_tb,
        inventory_counts=inv_v51,
        colored_inventory=col_spec_body,
    )
    if macro_res.assembly.num_parts > 0:
        if col_spec_body is not None:
            tb.allocate_inventory_colors_min_cost(
                macro_res.assembly,
                col_spec_body,
                verts_ldu=col_v_shifted,
                vertex_colors_rgb=col_c_srgb,
            )
        else:
            tb.assign_perceptual_ldraw_colors(
                macro_res.assembly,
                col_v_shifted,
                col_c_srgb,
            )
        return macro_res
    return None


def build_compositional_submodel_nodes(
    *,
    compiled: CompiledSceneArtifacts,
    plan: CandidatePlan,
    caps: KernelCapabilities,
    sx: int,
    sy: int,
    style_hint: Optional[str],
) -> Tuple[Any, ...]:
    import topo_brick as tb

    sub_nodes = []
    inst_by_id = {n.submodel_instance_id: n for n in compiled.target_bundle.mpd_submodel_graph.instances}
    def_name_by_iid = {cs.instance_id: f"{cs.instance_id}_{cs.definition_name}" for cs in compiled.submodels}
    raw_sub_targets: Dict[str, Tuple[Any, Tuple[int, int, int], Any, Any]] = {}
    for cs in compiled.submodels:
        v_loc = cs.verts_world_ldu.copy()
        ox_s = int(math.floor(float(np.min(v_loc[:, 0])) / 20.0)) * 20
        oy_s = int(math.floor(float(np.min(v_loc[:, 1])) / 20.0)) * 20
        oz_s = max(0, int(round(float(np.min(v_loc[:, 2])) / 8.0)) * 8)
        v_loc_zero = v_loc.copy()
        v_loc_zero[:, 0] -= float(ox_s)
        v_loc_zero[:, 1] -= float(oy_s)
        v_loc_zero[:, 2] = np.maximum(0.0, v_loc_zero[:, 2] - float(oz_s))
        ad_sub, _, v_sub_sh, _, _ = build_exact_ldu_adaptive_target(v_loc_zero, cs.faces)
        raw_sub_targets[cs.instance_id] = (ad_sub, (ox_s, oy_s, oz_s), v_sub_sh, cs)

    for cs in compiled.submodels:
        ad_sub, (ox_s, oy_s, oz_s), v_sub_sh, _ = raw_sub_targets[cs.instance_id]
        o2_p = ad_sub.occ_5x5x2.copy()
        o6_p = ad_sub.occ_5x5x6.copy()
        carved = False
        for ch_cs in compiled.submodels:
            if inst_by_id[ch_cs.instance_id].parent_submodel_instance_id != cs.instance_id:
                continue
            ad_ch, (cox, coy, coz), _, _ = raw_sub_targets[ch_cs.instance_id]
            if coz <= oz_s:
                continue
            dx5 = (cox - ox_s) // 5
            dy5 = (coy - oy_s) // 5
            dz2 = max(0, (coz - oz_s) // 2)
            dz6 = max(0, (coz - oz_s) // 6)
            px0, px1 = max(0, dx5), min(o2_p.shape[0], dx5 + ad_ch.occ_5x5x2.shape[0])
            py0, py1 = max(0, dy5), min(o2_p.shape[1], dy5 + ad_ch.occ_5x5x2.shape[1])
            if px1 > px0 and py1 > py0:
                if dz2 < o2_p.shape[2]:
                    o2_p[px0:px1, py0:py1, dz2:] = False
                    carved = True
                if dz6 < o6_p.shape[2]:
                    o6_p[px0:px1, py0:py1, dz6:] = False
                    carved = True
        if carved:
            ad_sub = tb.AdaptiveSurfaceTarget(
                nx_studs=ad_sub.nx_studs,
                ny_studs=ad_sub.ny_studs,
                nz_courses=ad_sub.nz_courses,
                occ_5x5x2=o2_p,
                occ_5x5x6=o6_p,
                mesh_surf_pts=ad_sub.mesh_surf_pts,
                rasterize_ms=ad_sub.rasterize_ms,
            )
        p_iid = inst_by_id[cs.instance_id].parent_submodel_instance_id
        p_name = def_name_by_iid.get(p_iid) if p_iid is not None else None
        sub_hollow = (
            tb.HollowShellPolicy(enabled=True, wall_thickness_studs=plan.wall_thickness_studs)
            if (plan.hollow_shell_enabled and not cs.is_pre_hollowed and caps.supports_hollow_shell_policy)
            else None
        )
        if cs.color_verts_world_ldu is not None and cs.color_srgb is not None:
            c_sub_sh = cs.color_verts_world_ldu.copy()
            c_sub_sh[:, 0] -= float(ox_s)
            c_sub_sh[:, 1] -= float(oy_s)
            c_sub_sh[:, 2] = np.maximum(0.0, c_sub_sh[:, 2] - float(oz_s))
            c_sub_rgb = cs.color_srgb
        else:
            c_sub_sh = v_sub_sh
            c_sub_rgb = cs.vertex_srgb
        sub_nodes.append(
            tb.SubmodelNodeSpec(
                submodel_name=def_name_by_iid[cs.instance_id],
                adaptive_target=ad_sub,
                world_offset_ldu=(ox_s - sx, oy_s - sy, oz_s),
                parent_submodel=p_name,
                hollow_shell_policy=sub_hollow,
                semantic_style_hint=style_hint,
                verts_ldu=c_sub_sh,
                vertex_colors_rgb=c_sub_rgb,
            )
        )
    return tuple(sub_nodes)


def maybe_repair_unstable_route_a_realization(
    *,
    adapter: KernelCapabilityAdapter,
    kernel: Any,
    real_res: Any,
    forbidden_tb: Tuple[Any, ...],
    eff_foundation: FoundationPolicySpec,
    inv_v51: Optional[Dict[str, int]],
    col_spec: Optional[Any],
    cand_ledger: Optional[SceneInventoryLedger] = None,
    semantic_roles: Tuple[str, ...] = (),
    lic_arg: str = "all",
    landmark_slots: Tuple[Any, ...] = (),
    shift_xy: Tuple[int, int] = (0, 0),
) -> Any:
    """
    When a Route A realization (`e.g. castle` with tall corner watchtower on `TABLE_FRICTION_ONLY`)
    leaves static equilibrium unstable, run a 1-step constructive `minimal_permanent_pillars` repair
    strictly respecting `forbidden_support_boxes` (`main_gate` / openings) (`Phase Z4.1`), reconcile
    table-excluded single-component brick clutch connectivity (`Issue #15`), and apply open-catalog
    aerospace resurfacing (`Issue #16`) when `semantic_role == "VEHICLE_AIRCRAFT"`.
    """
    from dataclasses import replace as _dc_replace
    from mixer_architect.planner.aircraft_sculpting import refine_open_catalog_aircraft_realization
    from mixer_architect.planner.clutch_stitcher import reconcile_single_clutch_component

    if real_res is None or real_res.assembly.num_parts == 0:
        return real_res
    if not real_res.certificates.static_mechanics.is_stable:
        try:
            cand_rep = adapter.repair_assembly(
                real_res.assembly,
                kernel=kernel,
                inventory_counts=inv_v51,
                colored_inventory=col_spec,
                forbidden_support_boxes=forbidden_tb,
                foundation_policy=eff_foundation.to_kernel_value(),
                support_policy="minimal_permanent_pillars",
                max_constructive_steps=1,
            )
            if (
                cand_rep.repaired_assembly.num_parts >= max(1, int(0.6 * real_res.assembly.num_parts))
                and cand_rep.repaired_certificates.geometry.status.value == "PASS"
                and cand_rep.repaired_certificates.static_mechanics.is_stable
                and cand_rep.repaired_certificates.prefix_mechanics.status.value == "PASS"
            ):
                real_res = _dc_replace(
                    real_res,
                    assembly=cand_rep.repaired_assembly,
                    certificates=cand_rep.repaired_certificates,
                    compositional_mpd_text=None,
                )
        except (RuntimeError, ValueError):
            pass

    real_res, _ = reconcile_single_clutch_component(
        real_res=real_res,
        kernel=kernel,
        adapter=adapter,
        eff_foundation=eff_foundation,
        cand_ledger=cand_ledger,
        forbidden_tb=forbidden_tb,
    )
    if (
        real_res is not None
        and real_res.assembly.num_parts >= 180
        and cand_ledger is not None
        and cand_ledger.mode == "OPEN_CATALOG"
    ):
        from mixer_architect.perception.chromatic_refiner import canonicalize_monotone_assembly_and_trace

        f_str_w = eff_foundation.to_kernel_value()
        canon_w = canonicalize_monotone_assembly_and_trace(real_res.assembly, kernel, f_str_w)
        if canon_w is not None and canon_w[0].num_parts == real_res.assembly.num_parts:
            c_asm_w, c_tr_w = canon_w
            certs_w = kernel.certify(
                c_asm_w,
                verify_prefix=True,
                verify_insertion=True,
                execution_trace=c_tr_w,
                foundation_policy=f_str_w,
            )
            if (
                certs_w.geometry.status.value == "PASS"
                and certs_w.static_mechanics.is_stable
                and certs_w.prefix_mechanics.status.value == "PASS"
                and certs_w.insertion.status.value == "PASS"
            ):
                c_asm_w._execution_trace = c_tr_w  # type: ignore[attr-defined]
                real_res = _dc_replace(
                    real_res,
                    assembly=c_asm_w,
                    certificates=certs_w,
                    compositional_mpd_text=None,
                )
    if cand_ledger is not None and cand_ledger.mode == "OPEN_CATALOG":
        if "VEHICLE_AIRCRAFT" in semantic_roles:
            real_res = refine_open_catalog_aircraft_realization(
                real_res=real_res,
                kernel=kernel,
                eff_foundation=eff_foundation,
                cand_ledger=cand_ledger,
                lic_arg=lic_arg,
            )
        elif semantic_roles:
            from mixer_architect.planner.domain_sculpting import refine_open_catalog_domain_realization

            real_res = refine_open_catalog_domain_realization(
                real_res=real_res,
                kernel=kernel,
                eff_foundation=eff_foundation,
                cand_ledger=cand_ledger,
                semantic_roles=semantic_roles,
                lic_arg=lic_arg,
                landmark_slots=landmark_slots,
                shift_xy=shift_xy,
            )
    return real_res
