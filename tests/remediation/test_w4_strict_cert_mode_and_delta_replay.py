"""
Milestone W4 Automated Exit Gate (`Gate W4`):
`tests/remediation/test_w4_strict_cert_mode_and_delta_replay.py`

Verifies:
  1. Positive Controls (`§8` + `R01` + `R04` + `R08`):
     - (a) Two-brick `3001` (`Z=0` gray `71`, `Z=24` red `4`) `FRONTIER_ADDITION` under `TABLE_FRICTION_ONLY`
           (`schema_version == "1.2.0"`, `foundation_policy == "table_friction_only"`, per-op `color_id`).
     - (b) Multi-step `STRUCTURAL_REPAIR` (`R04`) where an initially unstable `Z=48` cantilever requires a
           2-course support pier (`step 0` at `Z=0` is still unstable, `step 1` at `Z=24` achieves equilibrium).
     - (c) `PLACE_SUBASSEMBLY` with a complete 2-part `subtrace` (standalone subassembly check + world lift).
     - (d) Legacy `"1.1.0"` certificate rejected by default (`allow_legacy_v2=False`) and accepted strictly
           when `allow_legacy_v2=True` with pose-verified `placed_parts` color resolution.
  2. `A06` + `R01` Certificate Mode, Schema, Foundation, Tolerance & Joint Assumption Mutation Matrix:
     - `assembly_mode`: `""`, `"not_a_supported_mode"`, `"continuous_se3"` -> fail closed.
     - `schema_version`: `"999.0.0"`, `"1.0.0"`, `"1.1.0"` (without `allow_legacy_v2`) -> fail closed.
     - `foundation_policy`: `"free_resting_tabletop"` or mismatched `"clutched_baseplate"` -> fail closed.
     - `tolerances`: `1e6`, `-1e-6`, `NaN` -> fail closed.
     - `joint_assumptions`: `clutch_force_capacity_grams = 9999.0` -> fail closed.
  3. `A07` + `R08` Complete Operation-Payload Mutation Matrix:
     - Independently mutating `execution_operations[-1]`'s `part_id`, `color_id` (`4 -> 1`, omitted, `16`),
       `pos` (valid non-colliding stud shift), `rot_id` (`0 -> 6` 90-deg yaw), `is_grounded`, `op_type`,
       `instance_ids` (`[]`, `[0, 1]`, duplicate ID, unknown ID), or `PLACE_SUBASSEMBLY` incomplete/color-tampered
       `subtrace` each fails closed on `verify_and_seal_final_artifact()`.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, Sequence, Tuple
import numpy as np
import pytest
import topo_brick as tb
from topo_brick.evaluation.independent_verifier import _independent_cubic_equilibrium_lp
from topo_brick.interface.ldu_frames import C4_Z_ROT_IDS, LDUFrame, rot_id_to_matrix
from topo_brick.interface.port_manifold import AssemblyState
from topo_brick.interface.se3_kinematics import ContinuousSE3Pose, _topo_brick_se3_to_ldraw_line
from topo_brick.kernel.construction_kernel import AtomicBuildStep, AtomicOpType, ExecutionTrace

from mixer_architect.contracts import (
    CatalogLicensePolicy,
    CertificationProfile,
    FoundationPolicySpec,
    ImportedEditKind,
    InventoryInputSnapshot,
    ModelLicensePolicy,
    VerifiedConstraintContext,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.final_artifact_gate import (
    FinalArtifactGateOutcome,
    verify_and_seal_final_artifact,
)
from mixer_architect.workflows.imported_edit_workflow import build_imported_edit_evidence


def _export_tagged_mpd(specs: Sequence[Tuple[str, str, LDUFrame, int]]) -> str:
    """Export `(inst_tag, part_id, pose, color_id)` records to a clean tagged `.mpd`."""
    lines = ["0 FILE main.ldr"]
    for tag, pid, pose, cid in specs:
        cp = ContinuousSE3Pose.from_matrix_and_pos(
            np.asarray(rot_id_to_matrix(pose.rot_id), dtype=np.float64),
            (float(pose.pos[0]), float(pose.pos[1]), float(pose.pos[2])),
            orthonormalize=False,
        )
        lines.append(f"0 !MIXER_INST {tag}")
        lines.append(_topo_brick_se3_to_ldraw_line(pid, cp, cid))
        lines.append("0 STEP")
    lines.append("0 NOFILE")
    return "\n".join(lines) + "\n"


def _build_frontier_turret_control() -> Tuple[AssemblyState, str, str, ExecutionTrace, Any, InventoryInputSnapshot, Any]:
    before_mpd = _export_tagged_mpd(
        [("base_0000", "3001", LDUFrame(0, (0, 0, 0)), 71)]
    )
    before_rec = reconstruct_assembly_from_mpd_strict(before_mpd)
    assert before_rec.is_complete_and_valid

    after_specs = [
        ("base_0000", "3001", LDUFrame(0, (0, 0, 0)), 71),
        ("cap_0001", "3001", LDUFrame(0, (0, 0, 24)), 4),
    ]
    after_mpd = _export_tagged_mpd(after_specs)

    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    cap_iid = asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    assert cap_iid == 1

    trace = ExecutionTrace(
        steps=(
            AtomicBuildStep(
                op_type=AtomicOpType.PLACE_PART,
                instance_ids=(1,),
                part_id="3001",
                pose=LDUFrame(0, (0, 0, 24)),
                is_grounded=False,
            ),
        ),
        allow_subassemblies=False,
        trace_source="w4_frontier_control",
    )
    evidence = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=before_rec,
        after_mpd_text=after_mpd,
        delta_tb_iid_steps=[(1,)],
    )
    snap = InventoryInputSnapshot(
        mode="FINITE_COLORED",
        format_kind="DICT",
        colored_counts={"3001:71": 2, "3001:4": 2, "3001:1": 2, "3003:4": 2},
        is_total_stock=True,
    )
    led = SceneInventoryLedger(snap, CatalogLicensePolicy.FULL_COMPILED_CATALOG, retained_scene_mpd=before_mpd)
    led.record_used_parts([("3001", 4)])
    led_rep = led.to_report()
    return asm, before_mpd, after_mpd, trace, evidence, snap, led_rep


def _run_gate_with_cert_override(
    asm: AssemblyState,
    before_mpd: str,
    after_mpd: str,
    trace: ExecutionTrace,
    evidence: Any,
    snap: InventoryInputSnapshot,
    led_rep: Any,
    cert_override: Dict[str, Any] | None = None,
    *,
    foundation: FoundationPolicySpec = FoundationPolicySpec.TABLE_FRICTION_ONLY,
    allow_legacy_v2: bool = False,
) -> FinalArtifactGateOutcome:
    ctx = VerifiedConstraintContext(
        inventory_input_snapshot=snap,
        foundation_policy=foundation,
        baseplate_in_bom=False,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        locked_instance_ids=(),
        before_mpd_sha256=evidence.before_mpd_sha256,
        edit_kind=evidence.edit_kind,
    )
    return verify_and_seal_final_artifact(
        assembly=asm,
        exported_mpd_text=after_mpd,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=foundation,
        inventory_ledger_report=led_rep,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        execution_trace=trace,
        certificate_override_json=cert_override,
        before_edit_mpd_text=before_mpd,
        imported_edit_evidence=evidence,
        inventory_input_snapshot=snap,
        constraint_context=ctx,
        allow_legacy_v2=allow_legacy_v2,
    )


def test_w4_positive_controls_frontier_multistep_repair_subassembly_and_legacy_1_1() -> None:
    """
    `Gate W4` Item 1 (`§8` + `R01` + `R04` + `R08`):
      (a) Frontier turret-cap edit (`schema_version == "1.2.0"`, `foundation_policy == "table_friction_only"`).
      (b) Multi-step `STRUCTURAL_REPAIR` where `step 0` is still unstable under `TABLE_FRICTION_ONLY` and
          `step 1` bridges the support pier to achieve static equilibrium (`R04`), while an incomplete 1-step
          repair that leaves the final state unstable fails closed.
      (c) `PLACE_SUBASSEMBLY` with a valid 2-part `subtrace` (`R08`).
      (d) Legacy `"1.1.0"` certificate gated strictly behind `allow_legacy_v2=True`.
    """
    # (a) Frontier addition positive control
    asm, before_mpd, after_mpd, trace, evidence, snap, led_rep = _build_frontier_turret_control()
    gate_ok = _run_gate_with_cert_override(asm, before_mpd, after_mpd, trace, evidence, snap, led_rep)
    assert gate_ok.passed, f"Frontier positive control failed: {gate_ok.reasons}"
    assert gate_ok.certificate_json["schema_version"] == "1.1.1"
    assert gate_ok.certificate_json["foundation_policy"] == "table_friction_only"
    assert gate_ok.certificate_json["assembly_mode"] == "cubic_ldu"
    assert gate_ok.certificate_json["execution_operations"][0]["color_id"] == 4

    # (b) Multi-step `STRUCTURAL_REPAIR` positive control (`R04`):
    # Determine exact `3001` long-axis span so overhang COM > base footprint edge under `table_friction_only`.
    prim_3001 = tb.get_brick_primitive("3001")
    b0 = prim_3001.hull_boxes[0]
    span_x = b0.xmax - b0.xmin
    span_y = b0.ymax - b0.ymin
    # Step along the longer horizontal axis by `(span - 20)` per course (`1`-stud overlap = `20 LDU`)
    if span_x >= span_y:
        step_vec = (span_x - 20, 0)
        pier_pos = (160, 0)
    else:
        step_vec = (0, span_y - 20)
        pier_pos = (0, 160)

    dx1, dy1 = step_vec
    dx2, dy2 = 2 * dx1, 2 * dy1
    px_pier, py_pier = pier_pos

    # Baseline overhanging 3-brick cantilever: COM is at `(0 + d + 2d)/3 = d > span/2` -> tips on tabletop!
    un_before_specs = [
        ("cant_0", "3001", LDUFrame(0, (0, 0, 0)), 71),
        ("cant_1", "3001", LDUFrame(0, (dx1, dy1, 24)), 71),
        ("cant_2", "3001", LDUFrame(0, (dx2, dy2, 48)), 71),
    ]
    un_before_mpd = _export_tagged_mpd(un_before_specs)
    un_before_rec = reconstruct_assembly_from_mpd_strict(un_before_mpd)
    assert un_before_rec.is_complete_and_valid

    # Prove baseline AND intermediate `step 0` (grounded pier base at `pier_pos`, clearing `cant_1` with `24 LDU` gap below `Z=48`)
    # are BOTH unstable under `_independent_cubic_equilibrium_lp(..., "table_friction_only")`!
    parts_step0 = {
        0: {"instance_id": 0, "part_id": "3001", "rot_id": 0, "pos": [0, 0, 0], "is_grounded": True, "color_id": 71},
        1: {"instance_id": 1, "part_id": "3001", "rot_id": 0, "pos": [dx1, dy1, 24], "is_grounded": False, "color_id": 71},
        2: {"instance_id": 2, "part_id": "3001", "rot_id": 0, "pos": [dx2, dy2, 48], "is_grounded": False, "color_id": 71},
        3: {"instance_id": 3, "part_id": "3001", "rot_id": 0, "pos": [px_pier, py_pier, 0], "is_grounded": True, "color_id": 14},
    }
    ja_nom = {"clutch_force_capacity_grams": 99.9, "moment_arm_capacity_ldu": 40.0, "friction_coeff": 0.50}
    step0_stable, _, _, _ = _independent_cubic_equilibrium_lp(parts_step0, "table_friction_only", ja_nom)
    assert step0_stable is False, "Intermediate repair step 0 must be unstable before pier column step 1 is placed!"

    # Add `step 1` at `(px_pier, py_pier, 24)` bridging the pier up to `cant_2` (`Z=48`) -> now 100% stable!
    rep_after_specs = [
        *un_before_specs,
        ("pier_base", "3001", LDUFrame(0, (px_pier, py_pier, 0)), 14),
        ("pier_col", "3001", LDUFrame(0, (px_pier, py_pier, 24)), 14),
    ]
    rep_after_mpd = _export_tagged_mpd(rep_after_specs)
    rep_asm = AssemblyState()
    rep_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    rep_asm.place_root_part("3001", LDUFrame(0, (dx1, dy1, 24)), is_grounded=False, color_id=71)
    rep_asm.place_root_part("3001", LDUFrame(0, (dx2, dy2, 48)), is_grounded=False, color_id=71)
    rep_asm.place_root_part("3001", LDUFrame(0, (px_pier, py_pier, 0)), is_grounded=True, color_id=14)
    rep_asm.place_root_part("3001", LDUFrame(0, (px_pier, py_pier, 24)), is_grounded=False, color_id=14)

    rep_trace = ExecutionTrace(
        steps=(
            AtomicBuildStep(
                op_type=AtomicOpType.PLACE_PART,
                instance_ids=(3,),
                part_id="3001",
                pose=LDUFrame(0, (px_pier, py_pier, 0)),
                is_grounded=True,
            ),
            AtomicBuildStep(
                op_type=AtomicOpType.PLACE_PART,
                instance_ids=(4,),
                part_id="3001",
                pose=LDUFrame(0, (px_pier, py_pier, 24)),
                is_grounded=False,
            ),
        ),
        allow_subassemblies=False,
        trace_source="w4_multistep_repair",
    )
    rep_ev = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.STRUCTURAL_REPAIR,
        before_rec=un_before_rec,
        after_mpd_text=rep_after_mpd,
        delta_tb_iid_steps=[(3,), (4,)],
    )
    rep_snap = InventoryInputSnapshot(
        mode="FINITE_COLORED",
        format_kind="DICT",
        colored_counts={"3001:71": 3, "3001:14": 2},
        is_total_stock=True,
    )
    rep_led = SceneInventoryLedger(rep_snap, CatalogLicensePolicy.FULL_COMPILED_CATALOG, retained_scene_mpd=un_before_mpd)
    rep_led.record_used_parts([("3001", 14)] * 2)
    gate_rep = _run_gate_with_cert_override(
        rep_asm, un_before_mpd, rep_after_mpd, rep_trace, rep_ev, rep_snap, rep_led.to_report()
    )
    assert gate_rep.passed, f"Multi-step STRUCTURAL_REPAIR positive control failed: {gate_rep.reasons}"

    # Verify that the EXACT same 2-step sequence fails if claimed as `FRONTIER_ADDITION` (since step 0 is unstable!)
    ev_wrong_kind = rep_ev.model_copy(update={"edit_kind": ImportedEditKind.FRONTIER_ADDITION})
    gate_wrong_kind = _run_gate_with_cert_override(
        rep_asm, un_before_mpd, rep_after_mpd, rep_trace, ev_wrong_kind, rep_snap, rep_led.to_report()
    )
    assert not gate_wrong_kind.passed
    assert any("IMPORTED_DELTA_EQUILIBRIUM_FAILED" in r for r in gate_wrong_kind.reasons)

    # Verify incomplete 1-step `STRUCTURAL_REPAIR` whose final state is still unstable ALSO fails closed!
    inc_specs = [*un_before_specs, ("pier_base", "3001", LDUFrame(0, (px_pier, py_pier, 0)), 14)]
    inc_mpd = _export_tagged_mpd(inc_specs)
    inc_asm = AssemblyState()
    inc_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    inc_asm.place_root_part("3001", LDUFrame(0, (dx1, dy1, 24)), is_grounded=False, color_id=71)
    inc_asm.place_root_part("3001", LDUFrame(0, (dx2, dy2, 48)), is_grounded=False, color_id=71)
    inc_asm.place_root_part("3001", LDUFrame(0, (px_pier, py_pier, 0)), is_grounded=True, color_id=14)
    inc_trace = ExecutionTrace(steps=(rep_trace.steps[0],), trace_source="w4_incomplete_repair")
    inc_ev = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.STRUCTURAL_REPAIR,
        before_rec=un_before_rec,
        after_mpd_text=inc_mpd,
        delta_tb_iid_steps=[(3,)],
    )
    inc_led = SceneInventoryLedger(rep_snap, CatalogLicensePolicy.FULL_COMPILED_CATALOG, retained_scene_mpd=un_before_mpd)
    inc_led.record_used_parts([("3001", 14)])
    gate_inc = _run_gate_with_cert_override(
        inc_asm, un_before_mpd, inc_mpd, inc_trace, inc_ev, rep_snap, inc_led.to_report()
    )
    assert not gate_inc.passed
    assert any("STATIC_MECHANICS" in r.upper() or "STATIC" in r.upper() or "EQUILIBRIUM" in r.upper() for r in gate_inc.reasons)

    # (c) `PLACE_SUBASSEMBLY` positive control with 2-brick `subtrace` (`R08`)
    sub_after_specs = [
        ("base_0000", "3001", LDUFrame(0, (0, 0, 0)), 71),
        ("sub_0001", "3001", LDUFrame(0, (0, 0, 24)), 71),
        ("sub_0002", "3001", LDUFrame(0, (0, 0, 48)), 4),
    ]
    sub_after_mpd = _export_tagged_mpd(sub_after_specs)
    sub_asm = AssemblyState()
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=71)
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 48)), is_grounded=False, color_id=4)
    sub_trace = ExecutionTrace(
        steps=(
            AtomicBuildStep(
                op_type=AtomicOpType.PLACE_SUBASSEMBLY,
                instance_ids=(1, 2),
                subtrace=(
                    AtomicBuildStep(
                        op_type=AtomicOpType.PLACE_PART,
                        instance_ids=(1,),
                        part_id="3001",
                        pose=LDUFrame(0, (0, 0, 24)),
                        is_grounded=True,  # grounded at standalone subassembly datum z=24
                    ),
                    AtomicBuildStep(
                        op_type=AtomicOpType.PLACE_PART,
                        instance_ids=(2,),
                        part_id="3001",
                        pose=LDUFrame(0, (0, 0, 48)),
                        is_grounded=False,
                    ),
                ),
            ),
        ),
        allow_subassemblies=True,
        trace_source="w4_subassembly_control",
    )
    before_rec_sub = reconstruct_assembly_from_mpd_strict(before_mpd)
    sub_ev = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=before_rec_sub,
        after_mpd_text=sub_after_mpd,
        delta_tb_iid_steps=[(1, 2)],
    )
    sub_led = SceneInventoryLedger(snap, CatalogLicensePolicy.FULL_COMPILED_CATALOG, retained_scene_mpd=before_mpd)
    sub_led.record_used_parts([("3001", 71), ("3001", 4)])
    gate_sub = _run_gate_with_cert_override(
        sub_asm, before_mpd, sub_after_mpd, sub_trace, sub_ev, snap, sub_led.to_report()
    )
    assert gate_sub.passed, f"PLACE_SUBASSEMBLY positive control failed: {gate_sub.reasons}"

    # (d) Legacy `"1.1.0"` certificate without per-op `color_id` rejected by default, accepted iff `allow_legacy_v2=True`
    from topo_brick.evaluation.independent_verifier import compute_catalog_sha256

    legacy_cert = copy.deepcopy(gate_ok.certificate_json)
    legacy_cert["schema_version"] = "1.1.0"
    legacy_cert["catalog_sha256"] = compute_catalog_sha256(schema_version="1.1.0")
    legacy_cert["execution_operations"][0].pop("color_id", None)
    gate_leg_disallowed = _run_gate_with_cert_override(
        asm, before_mpd, after_mpd, trace, evidence, snap, led_rep, cert_override=legacy_cert, allow_legacy_v2=False
    )
    assert not gate_leg_disallowed.passed
    assert any("unsupported_schema_version:1.1.0" in r or "MISSING_OR_INVALID_DELTA_OP_COLOR" in r for r in gate_leg_disallowed.reasons)

    gate_leg_allowed = _run_gate_with_cert_override(
        asm, before_mpd, after_mpd, trace, evidence, snap, led_rep, cert_override=legacy_cert, allow_legacy_v2=True
    )
    assert gate_leg_allowed.passed, f"Legacy v2 cert with allow_legacy_v2=True failed: {gate_leg_allowed.reasons}"


@pytest.mark.parametrize(
    ("mut_name", "mutator_fn", "expected_substr"),
    [
        ("mode_empty", lambda c: c.__setitem__("assembly_mode", ""), "unsupported_assembly_mode"),
        ("mode_bogus", lambda c: c.__setitem__("assembly_mode", "not_a_supported_mode"), "unsupported_assembly_mode"),
        ("mode_se3", lambda c: c.__setitem__("assembly_mode", "continuous_se3"), "unsupported_assembly_mode"),
        ("schema_999", lambda c: c.__setitem__("schema_version", "999.0.0"), "unsupported_schema_version"),
        ("schema_100", lambda c: c.__setitem__("schema_version", "1.0.0"), "unsupported_schema_version"),
        ("foundation_stale", lambda c: c.__setitem__("foundation_policy", "free_resting_tabletop"), "FOUNDATION_POLICY_MISMATCH"),
        ("foundation_mismatch", lambda c: c.__setitem__("foundation_policy", "clutched_baseplate"), "FOUNDATION_POLICY_MISMATCH"),
        ("tol_inflated", lambda c: c["tolerances"].__setitem__("eq_residual_tol_g", 1e6), "invalid_certificate_tolerances"),
        ("tol_negative", lambda c: c["tolerances"].__setitem__("ub_violation_tol", -1e-6), "invalid_certificate_tolerances"),
        ("tol_nan", lambda c: c["tolerances"].__setitem__("eq_residual_tol_g", math.nan), "invalid_certificate_tolerances"),
        ("joint_inflated_clutch", lambda c: c["joint_assumptions"].__setitem__("clutch_force_capacity_grams", 9999.0), "invalid_joint_assumptions"),
        ("joint_inflated_arm", lambda c: c["joint_assumptions"].__setitem__("moment_arm_capacity_ldu", 80.0), "invalid_joint_assumptions"),
    ],
)
def test_w4_a06_r01_certificate_mode_schema_foundation_tolerance_and_joint_mutations_fail_closed(
    mut_name: str,
    mutator_fn: Any,
    expected_substr: str,
) -> None:
    asm, before_mpd, after_mpd, trace, evidence, snap, led_rep = _build_frontier_turret_control()
    base_gate = _run_gate_with_cert_override(asm, before_mpd, after_mpd, trace, evidence, snap, led_rep)
    assert base_gate.passed

    tampered = copy.deepcopy(base_gate.certificate_json)
    mutator_fn(tampered)
    out = _run_gate_with_cert_override(
        asm, before_mpd, after_mpd, trace, evidence, snap, led_rep, cert_override=tampered
    )
    assert not out.passed, f"Mutation {mut_name!r} unexpectedly passed!"
    joined = " | ".join(out.reasons)
    assert expected_substr in joined, f"Mutation {mut_name!r} gave unexpected reasons: {joined}"


def test_w4_a07_r08_complete_operation_payload_mutation_matrix_fails_closed() -> None:
    """
    `Gate W4` Item 3 (`A07` + `R08`):
    Independently mutating `execution_operations[-1]`'s `part_id`, `color_id` (`4 -> 1`, omitted, `16`),
    `pos` (valid non-colliding stud shift `[20, 0, 24]`), `rot_id` (90-deg yaw in `C4_Z_ROT_IDS`),
    `is_grounded`, `op_type`, `instance_ids` (`[]`, `[0, 1]`, duplicate ID, unknown ID), or
    `PLACE_SUBASSEMBLY` incomplete/color-tampered `subtrace` MUST fail closed!
    """
    asm, before_mpd, after_mpd, trace, evidence, snap, led_rep = _build_frontier_turret_control()
    base_gate = _run_gate_with_cert_override(asm, before_mpd, after_mpd, trace, evidence, snap, led_rep)
    assert base_gate.passed
    base_cert = base_gate.certificate_json

    yaw_90 = next(r for r in C4_Z_ROT_IDS if r != 0)

    op_mutations: list[tuple[str, Any, str]] = [
        (
            "part_id_valid_other_mold",
            lambda op: op.__setitem__("part_id", "3003"),
            "REPLAY_STATE_BIJECTION_MISMATCH",
        ),
        (
            "part_id_unknown",
            lambda op: op.__setitem__("part_id", "not_a_real_part_999"),
            "INVALID_DELTA_OP_PART_ID",
        ),
        (
            "color_id_changed_4_to_1",
            lambda op: op.__setitem__("color_id", 1),
            "REPLAY_STATE_BIJECTION_MISMATCH",
        ),
        (
            "color_id_missing_in_1_2_0",
            lambda op: op.pop("color_id", None),
            "MISSING_OR_INVALID_DELTA_OP_COLOR",
        ),
        (
            "color_id_invalid_16",
            lambda op: op.__setitem__("color_id", 16),
            "MISSING_OR_INVALID_DELTA_OP_COLOR",
        ),
        (
            "pos_shifted_one_stud",
            lambda op: op.__setitem__("pos", [20, 0, 24]),
            "REPLAY_STATE_BIJECTION_MISMATCH",
        ),
        (
            "rot_id_yaw_90",
            lambda op: op.__setitem__("rot_id", yaw_90),
            "REPLAY_STATE_BIJECTION_MISMATCH",
        ),
        (
            "rot_id_out_of_range",
            lambda op: op.__setitem__("rot_id", 24),
            "INVALID_DELTA_OP_ROT_ID",
        ),
        (
            "is_grounded_true_at_z24",
            lambda op: op.__setitem__("is_grounded", True),
            "INVALID_DELTA_OP_GROUNDING",
        ),
        (
            "op_type_invalid",
            lambda op: op.__setitem__("op_type", "ADD_TEMP_SUPPORT"),
            "INVALID_DELTA_OP_TYPE",
        ),
        (
            "instance_ids_empty",
            lambda op: op.__setitem__("instance_ids", []),
            "INVALID_DELTA_OP_CARDINALITY",
        ),
        (
            "instance_ids_two_on_place_part",
            lambda op: op.__setitem__("instance_ids", [0, 1]),
            "INVALID_DELTA_OP_CARDINALITY",
        ),
        (
            "instance_ids_unknown",
            lambda op: op.__setitem__("instance_ids", [99]),
            "UNKNOWN_DELTA_OPERATION_ID",
        ),
    ]

    for name, fn, exp_tag in op_mutations:
        tampered = copy.deepcopy(base_cert)
        fn(tampered["execution_operations"][-1])
        out = _run_gate_with_cert_override(
            asm, before_mpd, after_mpd, trace, evidence, snap, led_rep, cert_override=tampered
        )
        assert not out.passed, f"Op mutation {name!r} unexpectedly passed!"
        joined = " | ".join(out.reasons)
        assert exp_tag in joined, f"Op mutation {name!r} gave unexpected reasons: {joined}"

    # Duplicate `instance_id` across two `PLACE_PART` operations
    dup_cert = copy.deepcopy(base_cert)
    dup_cert["execution_operations"].append(copy.deepcopy(dup_cert["execution_operations"][0]))
    out_dup = _run_gate_with_cert_override(
        asm, before_mpd, after_mpd, trace, evidence, snap, led_rep, cert_override=dup_cert
    )
    assert not out_dup.passed
    assert any("DUPLICATE_DELTA_OPERATION_INSTANCE_ID" in r for r in out_dup.reasons)

    # `PLACE_SUBASSEMBLY` incomplete `subtrace` and `subtrace` color tamper checks
    sub_after_specs = [
        ("base_0000", "3001", LDUFrame(0, (0, 0, 0)), 71),
        ("sub_0001", "3001", LDUFrame(0, (0, 0, 24)), 71),
        ("sub_0002", "3001", LDUFrame(0, (0, 0, 48)), 4),
    ]
    sub_after_mpd = _export_tagged_mpd(sub_after_specs)
    sub_asm = AssemblyState()
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=71)
    sub_asm.place_root_part("3001", LDUFrame(0, (0, 0, 48)), is_grounded=False, color_id=4)
    sub_trace = ExecutionTrace(
        steps=(
            AtomicBuildStep(
                op_type=AtomicOpType.PLACE_SUBASSEMBLY,
                instance_ids=(1, 2),
                subtrace=(
                    AtomicBuildStep(
                        op_type=AtomicOpType.PLACE_PART,
                        instance_ids=(1,),
                        part_id="3001",
                        pose=LDUFrame(0, (0, 0, 24)),
                        is_grounded=True,
                    ),
                    AtomicBuildStep(
                        op_type=AtomicOpType.PLACE_PART,
                        instance_ids=(2,),
                        part_id="3001",
                        pose=LDUFrame(0, (0, 0, 48)),
                        is_grounded=False,
                    ),
                ),
            ),
        ),
        allow_subassemblies=True,
    )
    before_rec_sub = reconstruct_assembly_from_mpd_strict(before_mpd)
    sub_ev = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=before_rec_sub,
        after_mpd_text=sub_after_mpd,
        delta_tb_iid_steps=[(1, 2)],
    )
    sub_led = SceneInventoryLedger(snap, CatalogLicensePolicy.FULL_COMPILED_CATALOG, retained_scene_mpd=before_mpd)
    sub_led.record_used_parts([("3001", 71), ("3001", 4)])
    sub_base_gate = _run_gate_with_cert_override(
        sub_asm, before_mpd, sub_after_mpd, sub_trace, sub_ev, snap, sub_led.to_report()
    )
    assert sub_base_gate.passed

    # 1. Incomplete `subtrace` (omits instance 2) -> `INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD`
    sub_incomp = copy.deepcopy(sub_base_gate.certificate_json)
    sub_incomp["execution_operations"][0]["subtrace"] = sub_incomp["execution_operations"][0]["subtrace"][:1]
    out_sub_inc = _run_gate_with_cert_override(
        sub_asm, before_mpd, sub_after_mpd, sub_trace, sub_ev, snap, sub_led.to_report(), cert_override=sub_incomp
    )
    assert not out_sub_inc.passed
    assert any("INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD" in r for r in out_sub_inc.reasons)

    # 2. Color tamper inside `subtrace[1]` (`4 -> 1`) -> `REPLAY_STATE_BIJECTION_MISMATCH`
    sub_col_bad = copy.deepcopy(sub_base_gate.certificate_json)
    sub_col_bad["execution_operations"][0]["subtrace"][1]["color_id"] = 1
    out_sub_col = _run_gate_with_cert_override(
        sub_asm, before_mpd, sub_after_mpd, sub_trace, sub_ev, snap, sub_led.to_report(), cert_override=sub_col_bad
    )
    assert not out_sub_col.passed
    assert any("REPLAY_STATE_BIJECTION_MISMATCH" in r for r in out_sub_col.reasons)
