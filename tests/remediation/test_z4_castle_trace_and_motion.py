"""
Gate Z4 — `"castle"` Serialized/Typed Trace Verification, Mismatched-Trace Rejection,
Gate Clearance & Stock Conservation, and Paired Gearbox Motion vs. Static Control (`UAT-002`, `UAT-009`, `App. A Z4`).
"""

from __future__ import annotations

import copy
from pathlib import Path

from topo_brick.evaluation.independent_verifier import (
    VerificationObligations,
    VersionedCertificateArtifact,
    verify_certificate_independently,
)

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    IntentMatchStatus,
    InventoryInputSnapshot,
    LocalityPolicy,
    RequiredMotionMode,
    TerminalStatus,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.intent_interpretation import resolve_request_interpretation
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.artifact_delivery import (
    verify_persisted_artifact_bundle,
    write_persisted_artifact_bundle,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact


def test_z4_castle_400pc_and_open_catalog_succeeded_with_independent_verify_and_tampered_trace_rejection(
    tmp_path: Path,
) -> None:
    for label, snap in [
        (
            "kit_400pc",
            InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-nested-400",
            ),
        ),
        ("open_catalog", InventoryInputSnapshot(mode="OPEN_CATALOG")),
    ]:
        req = ArchitectRequest(
            request_id=f"z4-castle-{label}",
            text_prompt="castle",
            scale_preset="CALIBRATED",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=snap,
        )
        ctx = JobExecutionContext(job_id=f"job-z4-castle-{label}", request=req)
        res = execute_architect_pipeline(ctx)

        assert res.terminal_status == TerminalStatus.SUCCEEDED, (
            f"castle ({label}) returned {res.terminal_status.value}: {res.stopping_reason}"
        )
        assert res.mpd_text is not None and res.certificate_json is not None
        assert res.inventory_ledger is not None
        assert res.inventory_ledger.is_conserved and not res.inventory_ledger.has_overrun
        assert len(res.achieved_predicates) >= 1 and res.unmet_predicates == ()

        # Independent standalone bundle & certificate verification
        out_dir = tmp_path / label
        out_dir.mkdir(parents=True, exist_ok=True)
        out_mpd = out_dir / "castle.mpd"
        write_persisted_artifact_bundle(out_mpd, req, res)
        passed_b, summary_b = verify_persisted_artifact_bundle(out_mpd)
        assert passed_b, f"Standalone bundle verification failed for {label}: {summary_b.get('reasons')}"

        cert_art = VersionedCertificateArtifact.from_json_dict(res.certificate_json)
        ind_rep = verify_certificate_independently(
            cert_art,
            obligations=VerificationObligations(
                require_static_mechanics=True,
                require_prefix_mechanics=True,
                require_monotone_insertion=True,
                require_inventory=True,
            ),
        )
        assert ind_rep.verified, f"Independent verifier failed for {label}: {ind_rep.failure_reasons}"

        # Verify 0 placed bricks intersect forbidden_support_boxes AND verify gate opening passability!
        asm = reconstruct_assembly_from_certificate_strict(res.certificate_json)
        from mixer_architect.dsl.csg_compiler import build_exact_ldu_adaptive_target, compile_brick_scene_dsl
        from mixer_architect.dsl.schema import BrickSceneDSL
        from mixer_architect.verification.semantic_checks import check_opening_passability_bfs

        assert res.target_fidelity is not None and res.target_fidelity.replay_recipe_dsl_json is not None
        replay_dsl = BrickSceneDSL.model_validate_json(res.target_fidelity.replay_recipe_dsl_json)
        comp_c = compile_brick_scene_dsl(replay_dsl)
        if comp_c.openings:
            _, _, _, _, shift_xy_c = build_exact_ldu_adaptive_target(
                comp_c.merged_verts_ldu,
                comp_c.merged_faces,
                clearance_boxes=tuple(op.world_corridor_box_ldu for op in comp_c.openings),
            )
            gate_ok, gate_msg, _ = check_opening_passability_bfs(asm, comp_c.openings, shift_xy_ldu=shift_xy_c)
            assert gate_ok, f"Castle main_gate obstructed ({label}): {gate_msg}"

        # Also verify gated castle prompt ("castle with arched gate") preserves unobstructed main_gate!
        req_gated = ArchitectRequest(
            request_id=f"z4-castle-gated-{label}",
            text_prompt="castle with arched gate",
            scale_preset="CALIBRATED",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=snap,
        )
        res_gated = execute_architect_pipeline(JobExecutionContext(job_id=f"job-z4-gated-{label}", request=req_gated))
        assert res_gated.terminal_status == TerminalStatus.SUCCEEDED
        assert res_gated.certificate_json is not None and res_gated.target_fidelity is not None
        asm_gated = reconstruct_assembly_from_certificate_strict(res_gated.certificate_json)
        dsl_gated = BrickSceneDSL.model_validate_json(res_gated.target_fidelity.replay_recipe_dsl_json or "")
        comp_gated = compile_brick_scene_dsl(dsl_gated)
        assert len(comp_gated.openings) >= 1
        _, _, _, _, shift_xy_g = build_exact_ldu_adaptive_target(
            comp_gated.merged_verts_ldu,
            comp_gated.merged_faces,
            clearance_boxes=tuple(op.world_corridor_box_ldu for op in comp_gated.openings),
        )
        g_ok, g_msg, _ = check_opening_passability_bfs(asm_gated, comp_gated.openings, shift_xy_ldu=shift_xy_g)
        assert g_ok, f"Gated castle main_gate obstructed ({label}): {g_msg}"

        for fb in cert_art.forbidden_support_boxes:
            fx0, fy0, fz0, fx1, fy1, fz1 = fb
            for p in asm.placed_parts.values():
                for b in p.world_boxes:
                    overlaps = (
                        b.xmin < fx1
                        and b.xmax > fx0
                        and b.ymin < fy1
                        and b.ymax > fy0
                        and b.zmin < fz1
                        and b.zmax > fz0
                    )
                    assert not overlaps, (
                        f"Part {p.instance_id} ({p.part_id}) intruded into forbidden gate box {fb}"
                    )

        # Adversarial mismatched-trace rejection (`App. A Z4`):
        # Tamper with `execution_operations` (drop last step / mutate pose) and assert `verify_and_seal_final_artifact`
        # fails closed even when `execution_trace=None` OR when a valid runtime `execution_trace` is supplied!
        tampered_drop = copy.deepcopy(res.certificate_json)
        tampered_drop["execution_operations"] = tampered_drop["execution_operations"][:-1]
        gate_drop = verify_and_seal_final_artifact(
            assembly=asm,
            exported_mpd_text=res.mpd_text,
            required_profile=req.required_cert_profile,
            expected_foundation_policy=req.foundation_policy,
            inventory_ledger_report=res.inventory_ledger,
            catalog_policy=req.catalog_license_policy,
            model_policy=req.model_license_policy,
            execution_trace=None,
            certificate_override_json=tampered_drop,
            kernel_adapter=KernelCapabilityAdapter(),
            inventory_input_snapshot=req.inventory_snapshot,
            constraint_context=VerifiedConstraintContext.from_request(req),
        )
        assert not gate_drop.passed
        assert any("TRACE_OPERATIONS_MISMATCH" in r for r in gate_drop.reasons)

        tampered_pose = copy.deepcopy(res.certificate_json)
        tampered_pose["execution_operations"][0]["pos"][0] += 20
        gate_pose = verify_and_seal_final_artifact(
            assembly=asm,
            exported_mpd_text=res.mpd_text,
            required_profile=req.required_cert_profile,
            expected_foundation_policy=req.foundation_policy,
            inventory_ledger_report=res.inventory_ledger,
            catalog_policy=req.catalog_license_policy,
            model_policy=req.model_license_policy,
            execution_trace=None,
            certificate_override_json=tampered_pose,
            kernel_adapter=KernelCapabilityAdapter(),
            inventory_input_snapshot=req.inventory_snapshot,
            constraint_context=VerifiedConstraintContext.from_request(req),
        )
        assert not gate_pose.passed
        assert any("TRACE_OPERATIONS_MISMATCH" in r for r in gate_pose.reasons)


def _write_spur_gear_stl(out_path: Path) -> Path:
    """
    Build a watertight `manifold3d` 12-tooth spur gear sculpture mounted on a display plinth (`Phase R3` / `UAT-009`),
    proving static gear geometry (not just a jar photo) is accepted, realized, and certified cleanly.
    """
    import manifold3d as m3d
    import numpy as np
    import trimesh

    plinth = m3d.Manifold.cube((120.0, 80.0, 16.0), False)
    pedestal = m3d.Manifold.cube((48.0, 40.0, 32.0), False).translate((36.0, 20.0, 12.0))
    hub = (
        m3d.Manifold.cylinder(36.0, 42.0, 42.0, 24, False)
        .rotate((90.0, 0.0, 0.0))
        .translate((60.0, 58.0, 80.0))
    )
    parts = [plinth, pedestal, hub]
    for k in range(12):
        ang_deg = float(k) * 30.0
        tooth = (
            m3d.Manifold.cube((14.0, 36.0, 18.0), True)
            .translate((0.0, 0.0, 47.0))
            .rotate((0.0, ang_deg, 0.0))
            .translate((60.0, 40.0, 80.0))
        )
        parts.append(tooth)

    gear_solid = m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)
    mesh = gear_solid.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int32)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    assert tm.is_watertight, "Expected 12-tooth spur-gear STL fixture to be watertight"
    tm.export(str(out_path))
    return out_path


def test_z4_paired_working_motorised_gearbox_vs_explicit_static_gearbox_control(
    tmp_path: Path,
) -> None:
    req_working = ArchitectRequest(
        request_id="z4-gearbox-working",
        text_prompt="fully working motorised gearbox with moving gears",
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_working = execute_architect_pipeline(JobExecutionContext(job_id="job-z4-gb-work", request=req_working))
    assert res_working.terminal_status == TerminalStatus.UNSUPPORTED_CAPABILITY
    assert res_working.infeasibility_domain == "FUNCTIONAL_MOTION_UNSUPPORTED"
    assert res_working.intent_interpretation is not None
    assert res_working.intent_interpretation.match_status == IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
    assert "static" in res_working.stopping_reason.lower()
    assert all(
        "photo" not in alt.lower() and "mesh" not in alt.lower()
        for alt in res_working.intent_interpretation.proposed_alternatives
    )

    # Positive static gearbox controls (`App. A Z4` & `Phase R3`):
    # 1. Text prompt with explicit static gears is NOT blanket-banned as `FUNCTIONAL_MOTION_UNSUPPORTED`.
    req_static_text = ArchitectRequest(
        request_id="z4-gearbox-static-text",
        text_prompt="static decorative gearbox sculpture with fixed non-moving gears",
        locality_policy=LocalityPolicy.OFFLINE,
    )
    intent_static = resolve_request_interpretation(req_static_text)
    assert intent_static.required_motion == RequiredMotionMode.NONE
    assert intent_static.interpretation is not None
    assert intent_static.interpretation.match_status != IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED

    # 2. Watertight 12-tooth spur-gear `.stl` mesh builds and certifies end-to-end as a static display sculpture!
    gear_stl = _write_spur_gear_stl(tmp_path / "spur_gear_static.stl")
    req_static_gear_mesh = ArchitectRequest(
        request_id="z4-spur-gear-static-stl",
        text_prompt="static decorative spur gear sculpture on display plinth",
        mesh_path=str(gear_stl),
        scale_preset="MINI",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    res_gear = execute_architect_pipeline(JobExecutionContext(job_id="job-z4-gear-stl", request=req_static_gear_mesh))
    assert res_gear.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL), (
        f"Static 12-tooth spur-gear STL failed certification: {res_gear.terminal_status} ({res_gear.stopping_reason})"
    )
    assert res_gear.mpd_text is not None and res_gear.certificate_json is not None
    gear_cert = VersionedCertificateArtifact.from_json_dict(res_gear.certificate_json)
    assert len(gear_cert.placed_parts) >= 6
    gear_ver = verify_certificate_independently(
        gear_cert,
        obligations=VerificationObligations(
            require_static_mechanics=True,
            require_prefix_mechanics=True,
            require_monotone_insertion=True,
            require_inventory=False,
        ),
    )
    assert gear_ver.verified, f"Independent certificate check failed on spur-gear STL: {gear_ver.failure_reasons}"
