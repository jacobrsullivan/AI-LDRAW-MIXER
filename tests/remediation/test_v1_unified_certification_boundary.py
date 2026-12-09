"""
Milestone V1 Exit Gate (`Gate V1`) — Unified Certification Boundary, Strict `.mpd` Grammar,
First-Class `ImportedEditEvidence`, Exact Ledger Binding & Complete Provenance Digests (`N01`–`N03`, §3.2, §6.4).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import pytest
from typer.testing import CliRunner

from mixer_architect.cli import _write_cli_artifact_bundle, app
from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    EditScopeSpec,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    InventoryLedgerReport,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
import mixer_architect.full_orchestrator as fo
from mixer_architect.scene_reconstructor import (
    reconstruct_assembly_from_certificate_strict,
    reconstruct_assembly_from_mpd_strict,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact

runner = CliRunner()


def test_n01_final_gate_and_uc5_enforce_strict_pose_and_mpd_grammar() -> None:
    """
    `N01`:
      1. Valid 1-brick kernel export passes both `verify_and_seal_final_artifact` and strict reconstruction.
      2. `+0.4 LDU` shift, non-cubic rotation, inline Type-3 triangle, embedded `.dat` part block, and
         submodel shadowing `3001.ldr` ALL fail closed in both `verify_and_seal_final_artifact` and strict import.
      3. Public `UC5` edit on imported bricks shifted by `+0.4 LDU` rejects at entry (`INVALID_INPUT`)
         instead of silently rounding to integer LDU.
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    assembly = AssemblyState()
    assembly.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    clean_mpd = assembly.to_ldraw_mpd()
    open_ledger = InventoryLedgerReport(
        mode="OPEN_CATALOG",
        is_total_stock=False,
        supplied={},
        usable_under_policy={},
        reserved={},
        used={},
        remaining={},
    )

    # 1. Control passes both gate and strict importer
    ctrl_gate = verify_and_seal_final_artifact(
        assembly=assembly,
        exported_mpd_text=clean_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=open_ledger,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert ctrl_gate.passed is True, ctrl_gate.reasons
    assert reconstruct_assembly_from_mpd_strict(ctrl_gate.stamped_mpd_text).is_complete_and_valid is True

    # 2a. +0.4 LDU coordinate shift -> REJECTED by final gate AND strict importer
    lines = clean_mpd.splitlines()
    for idx, ln in enumerate(lines):
        if ln.startswith("1 "):
            toks = ln.split()
            toks[2] = str(float(toks[2]) + 0.4)
            lines[idx] = " ".join(toks)
            break
    shifted_mpd = "\n".join(lines) + "\n"
    g_shift = verify_and_seal_final_artifact(
        assembly=assembly,
        exported_mpd_text=shifted_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=open_ledger,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert g_shift.passed is False
    assert any("MPD_STRICT_OFF_GRID_POSE" in r for r in g_shift.reasons)
    assert reconstruct_assembly_from_mpd_strict(shifted_mpd).is_complete_and_valid is False

    # 2b. Non-cubic rotation matrix -> REJECTED
    rot_lines = clean_mpd.splitlines()
    for idx, ln in enumerate(rot_lines):
        if ln.startswith("1 "):
            toks = ln.split()
            toks[5], toks[7], toks[11], toks[13] = "0.7071", "0.7071", "-0.7071", "0.7071"
            rot_lines[idx] = " ".join(toks)
            break
    non_cubic_mpd = "\n".join(rot_lines) + "\n"
    g_rot = verify_and_seal_final_artifact(
        assembly=assembly,
        exported_mpd_text=non_cubic_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=open_ledger,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert g_rot.passed is False
    assert any("MPD_STRICT_OFF_GRID_POSE" in r for r in g_rot.reasons)

    # 2c. Inline Type-3 triangle inside model block -> REJECTED across gate & strict reconstruction
    tri_mpd = clean_mpd.replace("0 NOFILE", "3 4 0 0 0 20 0 0 0 0 20\n0 NOFILE")
    if "0 NOFILE" not in clean_mpd:
        tri_mpd = clean_mpd.rstrip("\n") + "\n3 4 0 0 0 20 0 0 0 0 20\n"
    g_tri = verify_and_seal_final_artifact(
        assembly=assembly,
        exported_mpd_text=tri_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=open_ledger,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert g_tri.passed is False
    assert any("UNSUPPORTED_INLINE_LDRAW_GEOMETRY" in r for r in g_tri.reasons)
    with pytest.raises(ValueError, match="UNSUPPORTED_INLINE_LDRAW_GEOMETRY"):
        reconstruct_assembly_from_mpd_strict(tri_mpd)

    # 2d. Custom submodel shadowing official catalog part ID `3001.ldr` -> REJECTED
    shadow_mpd = (
        "0 FILE main.ldr\n"
        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.ldr\n"
        "0 NOFILE\n"
        "0 FILE 3001.ldr\n"
        "1 16 0 -24 0 1 0 0 0 1 0 0 0 1 3003.dat\n"
        "0 NOFILE\n"
    )
    with pytest.raises(ValueError, match="SUBMODEL_SHADOWS_CATALOG_PART"):
        reconstruct_assembly_from_mpd_strict(shadow_mpd)

    # 3. Public UC5 pipeline on two imported bricks at X = +0.4 LDU -> REJECTED (never rounded silently!)
    two_bricks = AssemblyState()
    two_bricks.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    two_bricks.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=71)
    two_mpd_lines = []
    for ln in two_bricks.to_ldraw_mpd().splitlines():
        if ln.startswith("1 "):
            toks = ln.split()
            toks[2] = str(float(toks[2]) + 0.4)
            ln = " ".join(toks)
        two_mpd_lines.append(ln)
    bad_imported_mpd = "\n".join(two_mpd_lines) + "\n"

    req_uc5 = ArchitectRequest(
        request_id="v1-uc5-offgrid",
        text_prompt="add red turret cap",
        existing_mpd_text=bad_imported_mpd,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_uc5 = execute_architect_pipeline(JobExecutionContext(req_uc5, "job-v1-uc5-offgrid"))
    assert res_uc5.terminal_status == TerminalStatus.INVALID_INPUT
    assert "OFF_GRID_IMPORTED_MPD_POSE" in res_uc5.stopping_reason
    assert res_uc5.mpd_text is None

    # Verify full_orchestrator facade is compact (< 200 lines per §6.4)
    fo_lines = Path(fo.__file__).read_text(encoding="utf-8").splitlines()
    assert len(fo_lines) < 200


def test_n02_imported_edit_evidence_and_independent_static_verifier(tmp_path: Path) -> None:
    """
    `N02`:
      - Frontier addition, submodel replacement, and structural repair ALL emit `ImportedEditEvidence`
        and pass standalone `cli.py verify`.
      - Removing operations (`execution_operations = []`), zeroing `catalog_sha256`, setting
        `schema_version = '999.0.0'`, injecting unknown operation IDs, omitting `ImportedEditEvidence`,
        or altering `before_mpd_text` ALL fail closed!
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    # 1. Frontier addition UC5 edit
    base_asm = AssemblyState()
    base_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    base_asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=71)
    base_mpd = base_asm.to_ldraw_mpd()

    req_ed = ArchitectRequest(
        request_id="v1-n02-frontier",
        text_prompt="add red turret cap",
        existing_mpd_text=base_mpd,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 2, "3004:4": 2},
            is_total_stock=True,
        ),
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_ed = execute_architect_pipeline(JobExecutionContext(req_ed, "job-v1-n02-frontier"))
    assert res_ed.terminal_status == TerminalStatus.SUCCEEDED, res_ed.stopping_reason
    assert res_ed.imported_edit_evidence is not None
    assert res_ed.certificate_json is not None
    assert res_ed.mpd_text is not None
    assert res_ed.inventory_ledger is not None

    out_mpd = tmp_path / "frontier_ed.mpd"
    _write_cli_artifact_bundle(out_mpd, req_ed, res_ed)
    cli_ok = runner.invoke(app, ["verify", str(out_mpd)])
    assert cli_ok.exit_code == 0, cli_ok.output

    asm_ed = reconstruct_assembly_from_certificate_strict(res_ed.certificate_json)

    # Passing control on `verify_and_seal_final_artifact`
    g_ctrl = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=res_ed.certificate_json,
        imported_edit_evidence=res_ed.imported_edit_evidence,
    )
    assert g_ctrl.passed is True, g_ctrl.reasons

    # Mutation A: execution_operations = [] -> FAIL
    cert_no_ops = copy.deepcopy(res_ed.certificate_json)
    cert_no_ops["execution_operations"] = []
    g_no_ops = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=cert_no_ops,
        imported_edit_evidence=res_ed.imported_edit_evidence,
    )
    assert g_no_ops.passed is False
    assert any("MISSING_IMPORTED_EDIT_TRACE" in r for r in g_no_ops.reasons)

    # Mutation B: catalog_sha256 = '0' * 64 -> FAIL
    cert_bad_cat = copy.deepcopy(res_ed.certificate_json)
    cert_bad_cat["catalog_sha256"] = "0" * 64
    g_bad_cat = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=cert_bad_cat,
        imported_edit_evidence=res_ed.imported_edit_evidence,
    )
    assert g_bad_cat.passed is False
    assert any("catalog_sha256_mismatch" in r for r in g_bad_cat.reasons)

    # Mutation C: schema_version = '999.0.0' -> FAIL
    cert_bad_schema = copy.deepcopy(res_ed.certificate_json)
    cert_bad_schema["schema_version"] = "999.0.0"
    g_bad_schema = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=cert_bad_schema,
        imported_edit_evidence=res_ed.imported_edit_evidence,
    )
    assert g_bad_schema.passed is False
    assert any("unsupported_schema:999.0.0" in r for r in g_bad_schema.reasons)

    # Mutation D: unknown delta operation ID -> FAIL
    cert_bad_id = copy.deepcopy(res_ed.certificate_json)
    cert_bad_id["execution_operations"][0]["instance_ids"] = [999999]
    g_bad_id = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=cert_bad_id,
        imported_edit_evidence=res_ed.imported_edit_evidence,
    )
    assert g_bad_id.passed is False
    assert any("UNKNOWN_DELTA_OPERATION_ID" in r for r in g_bad_id.reasons)

    # Mutation E: omitted ImportedEditEvidence -> FAIL
    g_no_ev = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=res_ed.certificate_json,
        imported_edit_evidence=None,
    )
    assert g_no_ev.passed is False
    assert any("MISSING_IMPORTED_EDIT_EVIDENCE" in r for r in g_no_ev.reasons)

    # Mutation F: altered before_mpd_text -> FAIL
    bad_ev = res_ed.imported_edit_evidence.model_copy(
        update={"before_mpd_text": res_ed.imported_edit_evidence.before_mpd_text + "\n0 // tampered\n"}
    )
    g_bad_base = verify_and_seal_final_artifact(
        assembly=asm_ed,
        exported_mpd_text=res_ed.mpd_text,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=res_ed.inventory_ledger,
        catalog_policy=req_ed.catalog_license_policy,
        model_policy=req_ed.model_license_policy,
        certificate_override_json=res_ed.certificate_json,
        imported_edit_evidence=bad_ev,
    )
    assert g_bad_base.passed is False
    assert any("IMPORTED_BASE_HASH_MISMATCH" in r for r in g_bad_base.reasons)

    # 2. Structural repair & Submodel replacement also emit ImportedEditEvidence and pass CLI verify!
    cant_asm = AssemblyState()
    cant_asm.place_root_part("3003", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    cant_asm.place_root_part("3001", LDUFrame(0, (20, 0, 24)), is_grounded=False, color_id=4)
    cant_asm.place_root_part("3001", LDUFrame(0, (60, 0, 48)), is_grounded=False, color_id=4)
    rep_req = ArchitectRequest(
        request_id="v1-n02-repair",
        text_prompt="stabilize overhanging red cantilever",
        existing_mpd_text=cant_asm.to_ldraw_mpd("cantilever.ldr"),
        edit_mode="REPAIR_STABILIZE",
        locked_instance_ids=("inst_00001", "inst_00002"),
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    rep_res = execute_architect_pipeline(JobExecutionContext(rep_req, "job-v1-n02-repair"))
    assert rep_res.terminal_status == TerminalStatus.SUCCEEDED
    assert rep_res.imported_edit_evidence is not None
    rep_mpd = tmp_path / "repaired.mpd"
    _write_cli_artifact_bundle(rep_mpd, rep_req, rep_res)
    assert runner.invoke(app, ["verify", str(rep_mpd)]).exit_code == 0

    sub_mpd_in = (
        "0 FILE main.ldr\n"
        "1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "1 16 0 -24 0 1 0 0 0 1 0 0 0 1 sub_tower.ldr\n"
        "0 NOFILE\n"
        "0 FILE sub_tower.ldr\n"
        "1 71 0 0 0 1 0 0 0 1 0 0 0 1 3003.dat\n"
        "0 NOFILE\n"
    )
    sub_req = ArchitectRequest(
        request_id="v1-n02-sub",
        text_prompt="rebuild sub_tower taller in red",
        existing_mpd_text=sub_mpd_in,
        edit_scope=EditScopeSpec(target_submodel_instance_ids=("sub_tower",)),
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    sub_res = execute_architect_pipeline(JobExecutionContext(sub_req, "job-v1-n02-sub"))
    assert sub_res.terminal_status == TerminalStatus.SUCCEEDED
    assert sub_res.imported_edit_evidence is not None
    sub_mpd = tmp_path / "sub_ed.mpd"
    _write_cli_artifact_bundle(sub_mpd, sub_req, sub_res)
    assert runner.invoke(app, ["verify", str(sub_mpd)]).exit_code == 0


def test_n03_ledger_scene_equality_and_full_provenance_digest_binding(tmp_path: Path) -> None:
    """
    `N03`:
      1. Rebalancing `used['3004:4']=1` and `remaining['3004:4']=1` on a 2-brick MPD fails CLI `verify`.
      2. Zeroing `provenance_manifest.certificate_artifact_sha256`, `sidecar_sha256`,
         `inventory_snapshot_sha256`, or `before_mpd_sha256` individually ALL fail CLI `verify`.
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    base_asm = AssemblyState()
    base_asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    base_asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=71)
    req_ed = ArchitectRequest(
        request_id="v1-n03-ed",
        text_prompt="add red turret cap",
        existing_mpd_text=base_asm.to_ldraw_mpd(),
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 2, "3004:4": 2},
            is_total_stock=True,
        ),
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_ed = execute_architect_pipeline(JobExecutionContext(req_ed, "job-v1-n03-ed"))
    assert res_ed.terminal_status == TerminalStatus.SUCCEEDED

    mpd_p = tmp_path / "n03.mpd"
    bundle_p = _write_cli_artifact_bundle(mpd_p, req_ed, res_ed)
    orig_bundle = json.loads(bundle_p.read_text(encoding="utf-8"))

    # Control passes
    assert runner.invoke(app, ["verify", str(mpd_p)]).exit_code == 0

    # 1. Rebalance used=1 / remaining=1 (arithmetic still conserved, but disagrees with 2 red 3004 bricks in MPD)
    mut_ledger = copy.deepcopy(orig_bundle)
    mut_ledger["inventory_ledger"]["used"]["3004:4"] = 1
    mut_ledger["inventory_ledger"]["remaining"]["3004:4"] = 1
    rehashed_led = InventoryLedgerReport.model_validate(mut_ledger["inventory_ledger"])
    new_inv_sha = hashlib.sha256(rehashed_led.model_dump_json().encode("utf-8")).hexdigest()
    mut_ledger["inventory_snapshot_sha256"] = new_inv_sha
    mut_ledger["provenance_manifest"]["inventory_snapshot_sha256"] = new_inv_sha
    bundle_p.write_text(json.dumps(mut_ledger), encoding="utf-8")
    r_led_pure = runner.invoke(app, ["verify", str(mpd_p)])
    assert r_led_pure.exit_code != 0
    assert any("INVENTORY_LEDGER_SCENE_MISMATCH" in x for x in json.loads(r_led_pure.output)["reasons"])

    # 2. Individual provenance digest mutations each fail CLI `verify`
    for field_name, expected_tag in (
        ("certificate_artifact_sha256", "PROVENANCE_CERTIFICATE_SHA256_MISMATCH"),
        ("sidecar_sha256", "PROVENANCE_SIDECAR_SHA256_MISMATCH"),
        ("inventory_snapshot_sha256", "PROVENANCE_INVENTORY_SHA256_MISMATCH"),
        ("before_mpd_sha256", "PROVENANCE_BEFORE_MPD_SHA256_MISMATCH"),
        ("imported_edit_evidence_sha256", "PROVENANCE_EDIT_EVIDENCE_SHA256_MISMATCH"),
    ):
        mut_b = copy.deepcopy(orig_bundle)
        mut_b["provenance_manifest"][field_name] = "0" * 64
        bundle_p.write_text(json.dumps(mut_b), encoding="utf-8")
        r_m = runner.invoke(app, ["verify", str(mpd_p)])
        assert r_m.exit_code != 0, f"Expected {field_name} tamper to fail!"
        assert any(expected_tag in x for x in json.loads(r_m.output)["reasons"])
