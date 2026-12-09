"""
Planner-Free Independent Static Certificate Verifier & `CERT_IMPORTED_EDIT_STATIC` Delta Replay
(`src/mixer_architect/verification/imported_edit_verifier.py`, `Phase Y5.2`).

Strictly isolated from `planner.*`, `dsl.llm_synthesizer`, `workflows.*`, and planner-side
`kernel_adapter` realization helpers (`AST` import-direction invariant).
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from mixer_architect.contracts import (
    FoundationPolicySpec,
    ImportedEditEvidence,
    ImportedEditKind,
)
from mixer_architect.identity_and_locks import verify_locked_instances_unchanged
from mixer_architect.inventory_ledger import load_color_crosswalk

SUPPORTED_KERNEL_FOUNDATION_POLICIES: frozenset[str] = frozenset(
    p.to_kernel_value() for p in FoundationPolicySpec
)
SUPPORTED_STATIC_ASSEMBLY_MODES: frozenset[str] = frozenset({"cubic_ldu"})
CANONICAL_JOINT_ASSUMPTIONS_REQUIRED: Dict[str, Tuple[float, ...]] = {
    "clutch_force_capacity_grams": (99.9,),
    "moment_arm_capacity_ldu": (8.0, 40.0),
    "friction_coeff": (0.50,),
}
CANONICAL_JOINT_ASSUMPTIONS_OPTIONAL: Dict[str, Tuple[float, ...]] = {
    "coulomb_friction_coeff": (0.60,),
    "normal_crush_ratio": (25.0,),
    "locking_hinge_detent_moment_ldu_g": (380.0,),
    "ball_joint_friction_moment_ldu_g": (220.0,),
}


def is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def verify_static_certificate_independently(
    cert_art: Any,
    expected_foundation_str: str,
    *,
    allow_legacy_schema_1_1: bool = False,
) -> Tuple[bool, List[str]]:
    """
    Planner-free independent static verifier (`N02`, `W4.1`, `A06`, `R01`, zero `TopoBrickKernel` imports).
    """
    from topo_brick.evaluation.independent_verifier import (
        CERTIFICATE_SCHEMA_VERSION,
        _independent_cubic_equilibrium_lp,
        check_fine_csg_voxel_collision_2ldu,
        compute_catalog_sha256,
    )
    from topo_brick.interface.brick_catalog import (
        are_connectors_compatible,
        get_brick_primitive,
        is_known_part_id,
    )
    from topo_brick.interface.ldu_frames import LDUFrame

    errs: List[str] = []
    allowed_schemas = (
        frozenset({CERTIFICATE_SCHEMA_VERSION, "1.1.0"})
        if allow_legacy_schema_1_1
        else frozenset({CERTIFICATE_SCHEMA_VERSION})
    )
    if cert_art.schema_version not in allowed_schemas:
        errs.append(
            f"unsupported_schema_version:{cert_art.schema_version} (unsupported_schema:{cert_art.schema_version})"
        )

    if cert_art.assembly_mode not in SUPPORTED_STATIC_ASSEMBLY_MODES:
        errs.append(f"unsupported_assembly_mode:{cert_art.assembly_mode!r}")

    eff_schema_for_sha = (
        str(cert_art.schema_version)
        if str(cert_art.schema_version) in ("1.0.0", "1.1.0", "1.1.1")
        else CERTIFICATE_SCHEMA_VERSION
    )
    if cert_art.catalog_sha256 != compute_catalog_sha256(schema_version=eff_schema_for_sha):
        errs.append("catalog_sha256_mismatch")

    eff_ground_z = float(getattr(cert_art, "ground_plane_z_ldu", 0.0))
    if not math.isfinite(eff_ground_z) or abs(eff_ground_z) > 1e6:
        errs.append(f"invalid_ground_plane_z_ldu:{eff_ground_z!r}")
        eff_ground_z = 0.0

    if (
        str(cert_art.foundation_policy) not in SUPPORTED_KERNEL_FOUNDATION_POLICIES
        or str(cert_art.foundation_policy) != expected_foundation_str
    ):
        errs.append(
            f"foundation_policy_mismatch:cert={cert_art.foundation_policy!r}!=expected={expected_foundation_str!r}"
        )

    tols_dict = cert_art.tolerances if isinstance(cert_art.tolerances, dict) else {}
    if "eq_residual_tol_g" not in tols_dict or "ub_violation_tol" not in tols_dict:
        errs.append("invalid_certificate_tolerances:missing_required_keys")
        eq_tol, ub_tol = 1e-5, 1e-5
    else:
        eq_tol = float(tols_dict["eq_residual_tol_g"])
        ub_tol = float(tols_dict["ub_violation_tol"])
        csg_vox = float(tols_dict.get("fine_csg_voxel_ldu", 2.0))
        if (
            not all(math.isfinite(float(v)) for v in tols_dict.values())
            or not (0.0 <= eq_tol <= 1e-4)
            or not (0.0 <= ub_tol <= 1e-4)
            or not (0.0 < csg_vox <= 2.0)
        ):
            errs.append("invalid_certificate_tolerances")

    ja_dict = cert_art.joint_assumptions if isinstance(cert_art.joint_assumptions, dict) else {}
    if not all(k in ja_dict for k in CANONICAL_JOINT_ASSUMPTIONS_REQUIRED) or not all(
        math.isfinite(float(v)) for v in ja_dict.values()
    ):
        errs.append("invalid_joint_assumptions")
    else:
        for jk, allowed_vals in CANONICAL_JOINT_ASSUMPTIONS_REQUIRED.items():
            jv = float(ja_dict[jk])
            if not any(abs(jv - jexp) <= 1e-6 for jexp in allowed_vals):
                errs.append(f"invalid_joint_assumptions:{jk}={ja_dict[jk]!r}!=allowed={allowed_vals}")
                break
        else:
            for jk_opt, allowed_opt in CANONICAL_JOINT_ASSUMPTIONS_OPTIONAL.items():
                if jk_opt in ja_dict:
                    jv_opt = float(ja_dict[jk_opt])
                    if not any(abs(jv_opt - jexp) <= 1e-6 for jexp in allowed_opt):
                        errs.append(
                            f"invalid_joint_assumptions:{jk_opt}={ja_dict[jk_opt]!r}!=allowed={allowed_opt}"
                        )
                        break

    by_code, _, _, _ = load_color_crosswalk()
    placed_valid = True
    seen_placed_iids: Set[int] = set()
    if not cert_art.placed_parts:
        errs.append("empty_placed_parts")
        placed_valid = False
    else:
        for entry in cert_art.placed_parts:
            if not isinstance(entry, dict):
                errs.append("malformed_placed_part_entry")
                placed_valid = False
                break
            raw_iid = entry.get("instance_id")
            if not is_strict_int(raw_iid) or int(raw_iid) in seen_placed_iids:
                errs.append(f"duplicate_or_invalid_placed_part_id:{raw_iid!r}")
                placed_valid = False
                break
            seen_placed_iids.add(int(raw_iid))

            raw_pid = entry.get("part_id")
            if not isinstance(raw_pid, str) or not raw_pid.strip() or not is_known_part_id(raw_pid.lower()):
                errs.append(f"unknown_placed_part_id:{raw_pid!r}")
                placed_valid = False
                break

            raw_cid = entry.get("color_id")
            if not is_strict_int(raw_cid) or int(raw_cid) not in by_code or int(raw_cid) == 16:
                errs.append(f"invalid_placed_part_color:{raw_cid!r}")
                placed_valid = False
                break

            raw_rot = entry.get("rot_id")
            if not is_strict_int(raw_rot) or not (0 <= int(raw_rot) < 24):
                errs.append(f"invalid_placed_part_rot_id:{raw_rot!r}")
                placed_valid = False
                break

            raw_pos = entry.get("pos")
            if (
                not isinstance(raw_pos, (list, tuple))
                or len(raw_pos) != 3
                or not all(is_strict_int(c) for c in raw_pos)
            ):
                errs.append(f"invalid_placed_part_pos:{raw_pos!r}")
                placed_valid = False
                break

            raw_gr = entry.get("is_grounded")
            if not isinstance(raw_gr, bool):
                errs.append(f"invalid_placed_part_is_grounded:{raw_gr!r}")
                placed_valid = False
                break

            if raw_gr and str(cert_art.foundation_policy) in ("table_friction_only", "clutched_baseplate"):
                pose_e = LDUFrame(int(raw_rot), (int(raw_pos[0]), int(raw_pos[1]), int(raw_pos[2])))
                p_zmin = min(b.transform(pose_e).zmin for b in get_brick_primitive(raw_pid.lower()).hull_boxes)
                if p_zmin > eff_ground_z + 0.25:
                    errs.append(f"invalid_placed_part_grounding:iid={raw_iid},zmin={p_zmin}>{eff_ground_z}")
                    placed_valid = False
                    break

    if not placed_valid:
        return False, errs

    if cert_art.inventory_spec is not None:
        counts: Dict[str, int] = {}
        for entry in cert_art.placed_parts:
            pid = str(entry["part_id"])
            counts[pid] = counts.get(pid, 0) + 1
        for pid, used in counts.items():
            if used > int(cert_art.inventory_spec.get(pid, 0)):
                errs.append(f"inventory_exceeded:{pid}")
                break

    if cert_art.colored_inventory_spec is not None:
        col_counts: Dict[str, int] = {}
        for entry in cert_art.placed_parts:
            ck = f"{entry['part_id']}:{int(entry['color_id'])}"
            col_counts[ck] = col_counts.get(ck, 0) + 1
        for ck, used_c in col_counts.items():
            if used_c > int(cert_art.colored_inventory_spec.get(ck, 0)):
                errs.append(f"colored_inventory_exceeded:{ck}")
                break

    csg_ok, csg_pairs = check_fine_csg_voxel_collision_2ldu(cert_art.placed_parts)
    if not csg_ok:
        errs.append(f"csg_2ldu_collision:{csg_pairs}")

    parts_by_id = {int(e["instance_id"]): e for e in cert_art.placed_parts}
    for (ia, pa_id), (ib, pb_id) in cert_art.matched_port_pairs:
        if ia not in parts_by_id or ib not in parts_by_id:
            errs.append("incompatible_matched_ports")
            break
        ports_a = get_brick_primitive(str(parts_by_id[ia]["part_id"]).lower()).ports
        ports_b = get_brick_primitive(str(parts_by_id[ib]["part_id"]).lower()).ports
        if not (0 <= pa_id < len(ports_a)) or not (0 <= pb_id < len(ports_b)):
            errs.append("incompatible_matched_ports")
            break
        sa = ports_a[pa_id]
        sb = ports_b[pb_id]
        if not are_connectors_compatible(sa.connector_type, sa.polarity, sb.connector_type, sb.polarity):
            errs.append("incompatible_matched_ports")
            break

    w_eq = float(cert_art.lp_witness_summary.get("max_eq_residual_g", 0.0))
    w_ub = float(cert_art.lp_witness_summary.get("max_ub_violation", 0.0))
    if not math.isfinite(w_eq) or not math.isfinite(w_ub) or w_eq < 0.0 or w_ub < 0.0:
        errs.append("invalid_witness_residuals")
    elif w_eq > eq_tol or w_ub > ub_tol:
        errs.append(f"witness_residual_exceeded:eq={w_eq:.2e},ub={w_ub:.2e}")

    if cert_art.assembly_mode in SUPPORTED_STATIC_ASSEMBLY_MODES and not errs:
        lp_stable, eta_opt, eq_r, ub_v = _independent_cubic_equilibrium_lp(
            parts_by_id,
            str(cert_art.foundation_policy),
            dict(cert_art.joint_assumptions),
            ground_plane_z_ldu=eff_ground_z,
        )
        if not lp_stable or eta_opt > 1.0 + ub_tol or eq_r > eq_tol or ub_v > ub_tol:
            errs.append(
                f"independent_static_lp_failed:stable={lp_stable},eta={eta_opt:.4f},eq={eq_r:.2e},ub={ub_v:.2e}"
            )

    return len(errs) == 0, errs


def verify_imported_edit_delta_and_replay(
    *,
    cert_art: Any,
    assembly: Any,
    before_rec: Optional[Any],
    strict_rec: Any,
    stamped_mpd: str,
    imported_edit_evidence: Optional[ImportedEditEvidence],
    expected_foundation_policy: FoundationPolicySpec,
    allow_legacy_v2: bool,
    reasons: List[str],
) -> Optional[Any]:
    """
    Validate `CERT_IMPORTED_EDIT_STATIC` delta operations, baseline/final partitions, and constructive
    step-by-step delta replay (`W4.2`, `A07`, `R04`, `R08`). Appends failure codes to `reasons` and
    returns `replay_asm_verified` on full replay success.
    """
    import topo_brick as tb
    from topo_brick.evaluation.independent_verifier import (
        _independent_cubic_equilibrium_lp,
        check_fine_csg_voxel_collision_2ldu,
    )
    from topo_brick.interface.brick_catalog import (
        EXTENDED_BRICK_CATALOG,
        get_brick_primitive,
        is_known_part_id,
    )
    from topo_brick.interface.ldu_frames import LDUBox, LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState
    from topo_brick.kernel.construction_kernel import check_monotone_insertion_corridor

    if len(cert_art.execution_operations) == 0 and (
        imported_edit_evidence is None
        or len(imported_edit_evidence.removed_instance_ids) == 0
        or len(imported_edit_evidence.delta_tb_iid_steps) > 0
    ):
        reasons.append("MISSING_IMPORTED_EDIT_TRACE: certificate execution_operations is empty.")

    if imported_edit_evidence is None:
        reasons.append(
            "MISSING_IMPORTED_EDIT_EVIDENCE: CERT_IMPORTED_EDIT_STATIC requires explicit ImportedEditEvidence."
        )
        return None

    actual_before_sha = hashlib.sha256(
        imported_edit_evidence.before_mpd_text.encode("utf-8")
    ).hexdigest()
    if actual_before_sha != imported_edit_evidence.before_mpd_sha256:
        reasons.append(
            f"IMPORTED_BASE_HASH_MISMATCH: expected={imported_edit_evidence.before_mpd_sha256} actual={actual_before_sha}"
        )

    if (
        len(imported_edit_evidence.delta_tb_iid_steps) == 0
        and len(imported_edit_evidence.removed_instance_ids) == 0
    ):
        reasons.append("MISSING_IMPORTED_EDIT_TRACE: edit evidence contains zero delta changes.")

    by_code_ed, _, _, _ = load_color_crosswalk()
    cert_parts_by_id: Dict[int, Dict[str, Any]] = {
        int(p["instance_id"]): p
        for p in cert_art.placed_parts
        if isinstance(p, dict) and is_strict_int(p.get("instance_id"))
    }
    valid_asm_iids = {int(k) for k in assembly.placed_parts.keys()}
    seen_delta_op_iids: Set[int] = set()
    cert_op_groups: List[Tuple[int, ...]] = []
    validated_ops: List[Dict[str, Any]] = []

    def _validate_single_place_part_payload(
        op_dict: Dict[str, Any],
        expected_iid: int,
        step_label: str,
        *,
        ground_datum_z: int = 0,
    ) -> Optional[Dict[str, Any]]:
        raw_pid = op_dict.get("part_id")
        if not isinstance(raw_pid, str) or not raw_pid.strip() or not is_known_part_id(raw_pid.lower()):
            reasons.append(f"INVALID_DELTA_OP_PART_ID: {step_label} part_id={raw_pid!r}")
            return None
        norm_pid = tb.normalize_ldraw_part_id(raw_pid.lower(), EXTENDED_BRICK_CATALOG)
        if not is_known_part_id(norm_pid):
            norm_pid = raw_pid.lower()

        raw_rot = op_dict.get("rot_id")
        if not is_strict_int(raw_rot) or not (0 <= int(raw_rot) < 24):
            reasons.append(f"INVALID_DELTA_OP_ROT_ID: {step_label} rot_id={raw_rot!r}")
            return None

        raw_pos = op_dict.get("pos")
        if (
            not isinstance(raw_pos, (list, tuple))
            or len(raw_pos) != 3
            or not all(is_strict_int(c) for c in raw_pos)
        ):
            reasons.append(f"INVALID_DELTA_OP_POS: {step_label} pos={raw_pos!r}")
            return None
        pos_t = (int(raw_pos[0]), int(raw_pos[1]), int(raw_pos[2]))

        raw_gr = op_dict.get("is_grounded")
        if not isinstance(raw_gr, bool):
            reasons.append(f"INVALID_DELTA_OP_GROUNDING: {step_label} is_grounded={raw_gr!r}")
            return None

        pose_op = LDUFrame(int(raw_rot), pos_t)
        op_boxes = tuple(b.transform(pose_op) for b in get_brick_primitive(norm_pid).hull_boxes)
        op_zmin = min(b.zmin for b in op_boxes)
        if raw_gr and expected_foundation_policy in (
            FoundationPolicySpec.TABLE_FRICTION_ONLY,
            FoundationPolicySpec.CLUTCHED_BASEPLATE,
        ) and op_zmin > ground_datum_z:
            reasons.append(
                f"INVALID_DELTA_OP_GROUNDING: {step_label} is_grounded=True at zmin={op_zmin} > {ground_datum_z}"
            )
            return None

        if not allow_legacy_v2 or "color_id" in op_dict:
            if "color_id" not in op_dict:
                reasons.append(f"MISSING_OR_INVALID_DELTA_OP_COLOR: {step_label} missing color_id")
                return None
            raw_col = op_dict.get("color_id")
            if not is_strict_int(raw_col) or int(raw_col) not in by_code_ed or int(raw_col) == 16:
                reasons.append(f"MISSING_OR_INVALID_DELTA_OP_COLOR: {step_label} color_id={raw_col!r}")
                return None
            resolved_col = int(raw_col)
        else:
            ref_cp = cert_parts_by_id.get(expected_iid)
            if ref_cp is None:
                reasons.append(f"LEGACY_DELTA_OP_MISMATCH: {step_label} iid={expected_iid} missing from placed_parts")
                return None
            ref_pid = tb.normalize_ldraw_part_id(str(ref_cp["part_id"]).lower(), EXTENDED_BRICK_CATALOG)
            ref_pos = (int(ref_cp["pos"][0]), int(ref_cp["pos"][1]), int(ref_cp["pos"][2]))
            if ref_pid != norm_pid or int(ref_cp["rot_id"]) != int(raw_rot) or ref_pos != pos_t:
                reasons.append(
                    f"LEGACY_DELTA_OP_MISMATCH: {step_label} iid={expected_iid} disagrees with placed_parts"
                )
                return None
            raw_ref_col = ref_cp.get("color_id")
            if not is_strict_int(raw_ref_col) or int(raw_ref_col) not in by_code_ed or int(raw_ref_col) == 16:
                reasons.append(f"MISSING_OR_INVALID_DELTA_OP_COLOR: {step_label} legacy color_id={raw_ref_col!r}")
                return None
            resolved_col = int(raw_ref_col)

        return {
            "instance_id": expected_iid,
            "part_id": norm_pid,
            "rot_id": int(raw_rot),
            "pos": pos_t,
            "pose": pose_op,
            "world_boxes": op_boxes,
            "zmin": op_zmin,
            "is_grounded": bool(raw_gr),
            "color_id": resolved_col,
        }

    for idx_op, op_d in enumerate(cert_art.execution_operations):
        if not isinstance(op_d, dict):
            reasons.append(f"INVALID_DELTA_OP_PAYLOAD: step={idx_op} not a dict")
            break
        op_t = op_d.get("op_type")
        if op_t not in ("PLACE_PART", "PLACE_SUBASSEMBLY"):
            reasons.append(f"INVALID_DELTA_OP_TYPE: step={idx_op} op_type={op_t!r}")
            break
        raw_iids = op_d.get("instance_ids")
        if not isinstance(raw_iids, (list, tuple)) or len(raw_iids) == 0:
            reasons.append(f"INVALID_DELTA_OP_CARDINALITY: step={idx_op} instance_ids={raw_iids!r}")
            break
        if not all(is_strict_int(x) for x in raw_iids):
            reasons.append(f"INVALID_DELTA_OP_INSTANCE_ID: step={idx_op} instance_ids={raw_iids!r}")
            break
        if op_t == "PLACE_PART" and len(raw_iids) != 1:
            reasons.append(
                f"INVALID_DELTA_OP_CARDINALITY: step={idx_op} PLACE_PART requires len(instance_ids)==1, got {len(raw_iids)}"
            )
            break

        grp = tuple(int(did) for did in raw_iids)
        if len(set(grp)) != len(grp) or any(did in seen_delta_op_iids for did in grp):
            reasons.append(f"DUPLICATE_DELTA_OPERATION_INSTANCE_ID: step={idx_op} ids={list(grp)}")
            break
        unknown_dids = [did for did in grp if did not in valid_asm_iids]
        if unknown_dids:
            reasons.append(f"UNKNOWN_DELTA_OPERATION_ID: step={idx_op} ids={unknown_dids}")
            break
        seen_delta_op_iids.update(grp)
        cert_op_groups.append(grp)

        if op_t == "PLACE_PART":
            v_part = _validate_single_place_part_payload(op_d, grp[0], f"step={idx_op}", ground_datum_z=0)
            if v_part is None:
                break
            validated_ops.append({"op_type": "PLACE_PART", "part": v_part})
        else:
            sub_raw = op_d.get("subtrace")
            if not isinstance(sub_raw, (list, tuple)) or len(sub_raw) == 0:
                reasons.append(f"INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD: step={idx_op} missing or empty subtrace")
                break
            sub_seen: List[int] = []
            sub_prelim_zmins: List[int] = []
            sub_bad = False
            for s_idx, sop in enumerate(sub_raw):
                if not isinstance(sop, dict) or sop.get("op_type") != "PLACE_PART":
                    reasons.append(
                        f"INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD: step={idx_op}.sub[{s_idx}] must be PLACE_PART"
                    )
                    sub_bad = True
                    break
                s_iids = sop.get("instance_ids")
                if not isinstance(s_iids, (list, tuple)) or len(s_iids) != 1 or not is_strict_int(s_iids[0]):
                    reasons.append(
                        f"INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD: step={idx_op}.sub[{s_idx}] invalid instance_ids={s_iids!r}"
                    )
                    sub_bad = True
                    break
                sub_seen.append(int(s_iids[0]))
                s_pid = sop.get("part_id")
                s_rot = sop.get("rot_id")
                s_pos = sop.get("pos")
                if (
                    isinstance(s_pid, str)
                    and s_pid.strip()
                    and is_known_part_id(s_pid.lower())
                    and is_strict_int(s_rot)
                    and 0 <= int(s_rot) < 24
                    and isinstance(s_pos, (list, tuple))
                    and len(s_pos) == 3
                    and all(is_strict_int(c) for c in s_pos)
                ):
                    fr_tmp = LDUFrame(int(s_rot), (int(s_pos[0]), int(s_pos[1]), int(s_pos[2])))
                    sub_prelim_zmins.append(
                        min(b.transform(fr_tmp).zmin for b in get_brick_primitive(s_pid.lower()).hull_boxes)
                    )
            if sub_bad:
                break
            if len(set(sub_seen)) != len(sub_seen) or set(sub_seen) != set(grp):
                reasons.append(
                    f"INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD: step={idx_op} subtrace ids {sub_seen} != group {list(grp)}"
                )
                break
            sub_datum_z = min(sub_prelim_zmins) if sub_prelim_zmins else 0
            v_sub_parts: List[Dict[str, Any]] = []
            for s_idx, sop in enumerate(sub_raw):
                siid = int(sop["instance_ids"][0])
                vp = _validate_single_place_part_payload(
                    sop, siid, f"step={idx_op}.sub[{s_idx}]", ground_datum_z=sub_datum_z
                )
                if vp is None:
                    sub_bad = True
                    break
                v_sub_parts.append(vp)
            if sub_bad:
                break
            validated_ops.append({"op_type": "PLACE_SUBASSEMBLY", "subparts": v_sub_parts})

    if not any(k in r for r in reasons for k in ("DELTA", "SUBASSEMBLY", "LEGACY_DELTA")):
        if tuple(cert_op_groups) != tuple(imported_edit_evidence.delta_tb_iid_steps):
            reasons.append(
                f"DELTA_TRACE_EVIDENCE_MISMATCH: cert_ops={cert_op_groups} != evidence={list(imported_edit_evidence.delta_tb_iid_steps)}"
            )

    if before_rec is None or not before_rec.is_complete_and_valid or not strict_rec.is_complete_and_valid:
        return None

    before_set = set(before_rec.leaf_ids_in_order)
    after_set = set(strict_rec.leaf_ids_in_order)
    ret_set = set(imported_edit_evidence.retained_instance_ids)
    rem_set = set(imported_edit_evidence.removed_instance_ids)
    add_set = set(imported_edit_evidence.added_instance_ids)

    if not ret_set.isdisjoint(rem_set) or (ret_set | rem_set) != before_set:
        reasons.append("IMPORTED_BASE_PARTITION_MISMATCH: retained ⊔ removed does not equal baseline MPD leaves.")
    if not ret_set.isdisjoint(add_set) or (ret_set | add_set) != after_set:
        reasons.append("IMPORTED_FINAL_PARTITION_MISMATCH: retained ⊔ added does not equal final MPD leaves.")

    if ret_set:
        ret_ok, ret_viols = verify_locked_instances_unchanged(
            before_rec.stamped_mpd_text,
            stamped_mpd,
            locked_ids=tuple(sorted(ret_set)),
            pos_tol_ldu=0.05,
            rot_tol=1e-3,
        )
        if not ret_ok:
            reasons.extend(f"IMPORTED_BASE_RETAINED_MISMATCH: {v}" for v in ret_viols[:3])

    delta_flat_iids = {did for grp in imported_edit_evidence.delta_tb_iid_steps for did in grp}
    if len(delta_flat_iids) != len(add_set):
        reasons.append(
            f"DELTA_ADDED_COUNT_MISMATCH: delta_iids={len(delta_flat_iids)} != added_leaves={len(add_set)}"
        )
        return None
    if reasons:
        return None

    def _asm_to_cert_parts_list(st_asm: Any) -> List[Dict[str, Any]]:
        return [
            {
                "instance_id": int(iid_a),
                "part_id": str(pa.part_id),
                "rot_id": int(pa.pose.rot_id),
                "pos": [int(c) for c in pa.pose.pos],
                "is_grounded": bool(pa.is_grounded),
                "color_id": int(getattr(pa, "color_id", 15)),
            }
            for iid_a, pa in sorted(st_asm.placed_parts.items())
        ]

    def _check_independent_lp_on_asm(st_asm: Any) -> bool:
        p_list = _asm_to_cert_parts_list(st_asm)
        if not p_list:
            return False
        p_map = {int(e["instance_id"]): e for e in p_list}
        eq_t = float(cert_art.tolerances.get("eq_residual_tol_g", 1e-5))
        ub_t = float(cert_art.tolerances.get("ub_violation_tol", 1e-5))
        lp_s, eta_s, eq_r_s, ub_v_s = _independent_cubic_equilibrium_lp(
            p_map,
            expected_foundation_policy.to_kernel_value(),
            dict(cert_art.joint_assumptions),
        )
        return bool(lp_s and eta_s <= 1.0 + ub_t and eq_r_s <= eq_t and ub_v_s <= ub_t)

    def _has_group_corridor(existing_asm: Any, group_boxes: Sequence[LDUBox]) -> bool:
        ex_boxes = [b for pa in existing_asm.placed_parts.values() for b in pa.world_boxes]
        for dx, dy, dz in ((0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
            clear_d = True
            for dist in (8, 16, 24, 36, 48):
                for nb in group_boxes:
                    sb = LDUBox(
                        nb.xmin + dx * dist,
                        nb.ymin + dy * dist,
                        nb.zmin + dz * dist,
                        nb.xmax + dx * dist,
                        nb.ymax + dy * dist,
                        nb.zmax + dz * dist,
                    )
                    if any(sb.intersects(eb) for eb in ex_boxes):
                        clear_d = False
                        break
                if not clear_d:
                    break
            if clear_d:
                return True
        return False

    replay_asm = AssemblyState()
    for lid_ret in before_rec.leaf_ids_in_order:
        if lid_ret in rem_set:
            continue
        b_tb_iid = before_rec.leaf_to_tb_iid[lid_ret]
        pl_b = before_rec.assembly.placed_parts[b_tb_iid]
        replay_asm.place_root_part(
            pl_b.part_id,
            LDUFrame(pl_b.pose.rot_id, pl_b.pose.pos),
            is_grounded=pl_b.is_grounded,
            color_id=int(getattr(pl_b, "color_id", 15)),
        )

    check_step_eq = imported_edit_evidence.edit_kind in (
        ImportedEditKind.FRONTIER_ADDITION,
        ImportedEditKind.SUBMODEL_REPLACEMENT,
    )
    check_corridor = imported_edit_evidence.edit_kind == ImportedEditKind.FRONTIER_ADDITION

    for step_idx, v_op in enumerate(validated_ops):
        if v_op["op_type"] == "PLACE_PART":
            vp = v_op["part"]
            if check_corridor and not check_monotone_insertion_corridor(replay_asm, vp["part_id"], vp["pose"]):
                reasons.append(f"IMPORTED_DELTA_INSERTION_BLOCKED: step={step_idx} part={vp['part_id']}")
                break
            try:
                replay_asm.place_root_part(
                    vp["part_id"],
                    vp["pose"],
                    is_grounded=vp["is_grounded"],
                    color_id=vp["color_id"],
                )
            except ValueError as exc:
                reasons.append(f"IMPORTED_DELTA_COLLISION: step={step_idx} ({exc})")
                break
            csg_rep_ok, csg_rep_pairs = check_fine_csg_voxel_collision_2ldu(_asm_to_cert_parts_list(replay_asm))
            if not csg_rep_ok:
                reasons.append(f"IMPORTED_DELTA_CSG_COLLISION: step={step_idx} pairs={csg_rep_pairs}")
                break
        else:
            sub_asm = AssemblyState()
            sub_group_boxes: List[LDUBox] = []
            sp_datum_z = min((sp["zmin"] for sp in v_op["subparts"]), default=0)
            for s_idx, sp in enumerate(v_op["subparts"]):
                wb_pose = LDUFrame(
                    sp["pose"].rot_id,
                    (sp["pose"].pos[0], sp["pose"].pos[1], sp["pose"].pos[2] - sp_datum_z),
                )
                if not check_monotone_insertion_corridor(sub_asm, sp["part_id"], wb_pose):
                    reasons.append(f"SUBASSEMBLY_INTERNAL_INSERTION_BLOCKED: step={step_idx}.sub[{s_idx}]")
                    break
                try:
                    sub_asm.place_root_part(
                        sp["part_id"],
                        wb_pose,
                        is_grounded=sp["is_grounded"],
                        color_id=sp["color_id"],
                    )
                except ValueError as exc:
                    reasons.append(f"SUBASSEMBLY_INTERNAL_COLLISION: step={step_idx}.sub[{s_idx}] ({exc})")
                    break
                csg_sub_ok, csg_sub_pairs = check_fine_csg_voxel_collision_2ldu(_asm_to_cert_parts_list(sub_asm))
                if not csg_sub_ok:
                    reasons.append(
                        f"SUBASSEMBLY_INTERNAL_CSG_COLLISION: step={step_idx}.sub[{s_idx}] pairs={csg_sub_pairs}"
                    )
                    break
                if not _check_independent_lp_on_asm(sub_asm):
                    reasons.append(f"SUBASSEMBLY_INTERNAL_EQUILIBRIUM_FAILED: step={step_idx}.sub[{s_idx}]")
                    break
                sub_group_boxes.extend(sp["world_boxes"])
            if reasons:
                break
            if check_corridor and not _has_group_corridor(replay_asm, sub_group_boxes):
                reasons.append(
                    f"IMPORTED_DELTA_INSERTION_BLOCKED: step={step_idx} subassembly group corridor blocked"
                )
                break
            for sp in v_op["subparts"]:
                world_gr = (
                    bool(sp["is_grounded"] and sp["zmin"] <= 0)
                    if expected_foundation_policy
                    in (FoundationPolicySpec.TABLE_FRICTION_ONLY, FoundationPolicySpec.CLUTCHED_BASEPLATE)
                    else bool(cert_parts_by_id.get(sp["instance_id"], {}).get("is_grounded", False))
                )
                try:
                    replay_asm.place_root_part(
                        sp["part_id"],
                        sp["pose"],
                        is_grounded=world_gr,
                        color_id=sp["color_id"],
                    )
                except ValueError as exc:
                    reasons.append(f"IMPORTED_DELTA_COLLISION: step={step_idx} ({exc})")
                    break
            if reasons:
                break
            csg_rep_ok, csg_rep_pairs = check_fine_csg_voxel_collision_2ldu(_asm_to_cert_parts_list(replay_asm))
            if not csg_rep_ok:
                reasons.append(f"IMPORTED_DELTA_CSG_COLLISION: step={step_idx} pairs={csg_rep_pairs}")
                break

        if check_step_eq and not _check_independent_lp_on_asm(replay_asm):
            reasons.append(
                f"IMPORTED_DELTA_EQUILIBRIUM_FAILED: step={step_idx} unstable under {expected_foundation_policy.value}"
            )
            break

    if not reasons and not check_step_eq:
        if not _check_independent_lp_on_asm(replay_asm):
            reasons.append(
                f"IMPORTED_DELTA_EQUILIBRIUM_FAILED: repaired replay unstable under {expected_foundation_policy.value}"
            )

    return replay_asm if not reasons else None
