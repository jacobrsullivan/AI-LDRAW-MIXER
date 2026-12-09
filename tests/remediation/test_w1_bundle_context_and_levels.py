"""
Gate W1 (`remediation-v060-plan.md` Rev 2 — Milestone W1):
Canonical Hash-Bound Constraint Context, Snapshot-to-Ledger Consistency,
Strict `v3.0` / `v2.0` Bundle Members, External Sidecar Parity & CLI Fail-Closed Inheritance
(`A01`, `A02`, `§6.1`, `R02`, `R03`).
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CatalogLicensePolicy,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    InventoryLedgerReport,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    VerificationLevel,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.verification.artifact_delivery import (
    build_verified_architect_result,
    verify_persisted_artifact_bundle,
    write_persisted_artifact_bundle,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact


def _build_section_8_minimal_control(tmp_path: Path) -> tuple[Path, Path, Path, Path, dict]:
    """
    Exact §8 positive control from `assessment-21Nov-v050.md`:
      - `AssemblyState.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)`
      - Tabletop (`TABLE_FRICTION_ONLY`)
      - Finite colored ledger with supplied/usable `{"3001:4": 2}`, used `{"3001:4": 1}`, remaining `{"3001:4": 1}`.
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    raw_mpd = asm.to_ldraw_mpd(model_name="w1_ctrl.ldr")

    snap = InventoryInputSnapshot(
        mode="FINITE_COLORED",
        format_kind="DICT",
        colored_counts={"3001:4": 2},
        is_total_stock=True,
        allow_mold_alias_substitution=False,
    )
    ledger_rep = InventoryLedgerReport(
        mode="FINITE_COLORED",
        is_total_stock=True,
        supplied={"3001:4": 2},
        usable_under_policy={"3001:4": 2},
        reserved={},
        used={"3001:4": 1},
        remaining={"3001:4": 1},
    )
    req = ArchitectRequest(
        request_id="req-w1-ctrl",
        text_prompt="single red 2x4 brick",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        required_cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=snap,
    )
    gate = verify_and_seal_final_artifact(
        assembly=asm,
        exported_mpd_text=raw_mpd,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=req.foundation_policy,
        inventory_ledger_report=ledger_rep,
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        inventory_input_snapshot=snap,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )
    assert gate.passed, f"Control gate failed: {gate.reasons}"

    res = build_verified_architect_result(
        request=req,
        job_id="job-w1-ctrl",
        gate_outcome=gate,
        intended_status=TerminalStatus.SUCCEEDED,
        success_reason="W1 control verified",
        inventory_ledger=ledger_rep,
    )
    assert res.terminal_status == TerminalStatus.SUCCEEDED
    assert res.constraint_context is not None
    assert res.constraint_context_sha256 == res.constraint_context.sha256()

    mpd_path = tmp_path / "w1_ctrl.mpd"
    bundle_path = write_persisted_artifact_bundle(mpd_path, req, res)
    assert bundle_path is not None and bundle_path.is_file()
    cert_path = mpd_path.with_suffix(".cert.json")
    sidecar_path = mpd_path.with_suffix(".sidecar.json")
    assert cert_path.is_file() and sidecar_path.is_file()

    bundle_dict = json.loads(bundle_path.read_text(encoding="utf-8"))
    return mpd_path, cert_path, sidecar_path, bundle_path, bundle_dict


def _make_legacy_v2_bundle_dict(v3_bundle: dict) -> dict:
    """Convert a valid v3.0 bundle dictionary into a complete v2.0 legacy bundle dictionary."""
    v2 = copy.deepcopy(v3_bundle)
    v2["bundle_version"] = "2.0"
    v2.pop("constraint_context", None)
    v2.pop("constraint_context_sha256", None)
    v2.pop("inventory_input_snapshot_sha256", None)
    v2.pop("inventory_ledger_sha256", None)
    v2.pop("baseplate_in_bom", None)

    led_obj = InventoryLedgerReport.model_validate(v2["inventory_ledger"])
    led_sha = hashlib.sha256(led_obj.model_dump_json().encode("utf-8")).hexdigest()
    v2["inventory_snapshot_sha256"] = led_sha
    v2["provenance_manifest"]["inventory_snapshot_sha256"] = led_sha
    v2["provenance_manifest"]["inventory_input_snapshot_sha256"] = ""
    v2["provenance_manifest"]["inventory_ledger_sha256"] = ""
    v2["provenance_manifest"]["constraint_context_sha256"] = ""
    return v2


def test_w1_canonical_context_golden_vectors_and_mandatory_certified_result_validator() -> None:
    """`W1.1` & `R03`: Golden canonical JSON/SHA-256 vectors + mandatory `constraint_context` on certified `ArchitectResult`."""
    ctx_a = VerifiedConstraintContext(
        inventory_input_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3004:1": 3, "3001:4": 2},
            is_total_stock=True,
        ),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        locked_instance_ids=("inst_0002", "inst_0001", "inst_0002"),
    )
    ctx_b = VerifiedConstraintContext(
        inventory_input_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:4": 2, "3004:1": 3},
            is_total_stock=True,
        ),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        locked_instance_ids=("inst_0001", "inst_0002"),
    )
    assert ctx_a.locked_instance_ids == ("inst_0001", "inst_0002")
    assert ctx_a.canonical_json() == ctx_b.canonical_json()
    expected_golden_json = (
        '{"baseplate_in_bom":false,"before_mpd_sha256":null,'
        '"catalog_license_policy":"ATTRIBUTION_ONLY_CATALOG","context_version":"1.0",'
        '"edit_kind":null,"foundation_policy":"TABLE_FRICTION_ONLY",'
        '"inventory_input_snapshot":{"allow_hidden_color_substitution":true,'
        '"allow_mold_alias_substitution":false,"allow_same_footprint_split":true,'
        '"colored_counts":{"3001:4":2,"3004:1":3},"exclude_spares":true,'
        '"format_kind":"DICT","is_total_stock":true,"mode":"FINITE_COLORED",'
        '"preset_id":null,"raw_payload":null,"shape_counts":{}},'
        '"locked_instance_ids":["inst_0001","inst_0002"],'
        '"model_license_policy":"STRICT_PERMISSIVE_DEFAULT"}'
    )
    assert ctx_a.canonical_json() == expected_golden_json
    assert ctx_a.sha256() == hashlib.sha256(expected_golden_json.encode("utf-8")).hexdigest()

    # SUCCEEDED or CERTIFIED_PARTIAL without constraint_context / constraint_context_sha256 MUST fail validation (`R03`)
    with pytest.raises(ValidationError, match="constraint_context"):
        ArchitectResult(
            request_id="r-missing-ctx",
            job_id="j-missing-ctx",
            terminal_status=TerminalStatus.SUCCEEDED,
            stopping_reason="bad stub",
            cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        )

    with pytest.raises(ValidationError, match="constraint_context_sha256 mismatch"):
        ArchitectResult(
            request_id="r-bad-sha",
            job_id="j-bad-sha",
            terminal_status=TerminalStatus.CERTIFIED_PARTIAL,
            stopping_reason="tampered sha",
            cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
            constraint_context=ctx_a,
            constraint_context_sha256="f" * 64,
        )


def test_w1_a01_snapshot_tamper_corrupt_bundle_and_r02_imported_edit_ledgers(tmp_path: Path) -> None:
    """
    `A01` + `R02`:
      1. §8 positive control verifies as `COMPLETE_V3_BUNDLE`.
      2. Total-stock imported edit with retained brick reservation (`reserved == {"3001:71": 1}`) and
         spare-stock (`is_total_stock=False`) imported edit BOTH verify cleanly (`R02`).
      3. Mutating `inventory_input_snapshot` (or `constraint_context.inventory_input_snapshot`) to `OPEN_CATALOG`
         fails `verify_persisted_artifact_bundle()` AND aborts `cli.py edit` (`exit_code != 0`).
      4. Corrupt `{not valid json` in `<stem>.bundle.json` or deleted `.bundle.json` next to `.cert.json`
         aborts `cli.py edit` (`exit_code != 0`, zero fallback to `OPEN_CATALOG`).
    """
    runner = CliRunner()
    mpd_p, cert_p, _side_p, bundle_p, orig_bundle = _build_section_8_minimal_control(tmp_path / "ctrl")

    ok_ctrl, rep_ctrl = verify_persisted_artifact_bundle(mpd_p)
    assert ok_ctrl is True, rep_ctrl
    assert rep_ctrl["verification_level"] == VerificationLevel.COMPLETE_V3_BUNDLE.value

    # R02 Positive Control A: Total-stock imported edit with retained brick (`reserved == {"3001:71": 1}`)
    base_mpd = (
        "0 FILE base.ldr\n"
        "0 !MIXER_INST b_ret_0\n"
        "1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n"
    )
    req_tot_edit = ArchitectRequest(
        request_id="req-w1-r02-tot",
        text_prompt="add a red cap brick on top",
        existing_mpd_text=base_mpd,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 1, "3004:4": 2},
            is_total_stock=True,
        ),
    )
    res_tot_edit = execute_architect_pipeline(JobExecutionContext(job_id="job-w1-r02-tot", request=req_tot_edit))
    assert res_tot_edit.terminal_status == TerminalStatus.SUCCEEDED, res_tot_edit.stopping_reason
    assert res_tot_edit.inventory_ledger is not None
    assert res_tot_edit.inventory_ledger.reserved == {"3001:71": 1}

    tot_mpd_p = tmp_path / "r02_tot" / "tot_edit.mpd"
    write_persisted_artifact_bundle(tot_mpd_p, req_tot_edit, res_tot_edit)
    ok_tot, rep_tot = verify_persisted_artifact_bundle(tot_mpd_p)
    assert ok_tot is True, rep_tot

    # R02 Positive Control B: Spare-stock (`is_total_stock=False`) imported edit
    req_spare_edit = ArchitectRequest(
        request_id="req-w1-r02-spare",
        text_prompt="add a red cap brick on top",
        existing_mpd_text=base_mpd,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3004:4": 2},  # Only spare bricks supplied (`3001:71` is NOT in spare stock)
            is_total_stock=False,
        ),
    )
    res_spare_edit = execute_architect_pipeline(JobExecutionContext(job_id="job-w1-r02-spare", request=req_spare_edit))
    assert res_spare_edit.terminal_status == TerminalStatus.SUCCEEDED, res_spare_edit.stopping_reason
    spare_mpd_p = tmp_path / "r02_spare" / "spare_edit.mpd"
    write_persisted_artifact_bundle(spare_mpd_p, req_spare_edit, res_spare_edit)
    ok_spare, rep_spare = verify_persisted_artifact_bundle(spare_mpd_p)
    assert ok_spare is True, rep_spare

    # A01 Attack 1: Mutate `inventory_input_snapshot` to `OPEN_CATALOG` in v3.0 bundle
    tampered_snap_v3 = copy.deepcopy(orig_bundle)
    tampered_snap_v3["inventory_input_snapshot"] = {"mode": "OPEN_CATALOG"}
    bundle_p.write_text(json.dumps(tampered_snap_v3), encoding="utf-8")

    ok_t1, rep_t1 = verify_persisted_artifact_bundle(mpd_p)
    assert ok_t1 is False
    assert any(
        "CONSTRAINT_CONTEXT_HASH_MISMATCH" in r or "INVENTORY_SNAPSHOT_LEDGER_MISMATCH" in r
        for r in rep_t1["reasons"]
    ), rep_t1

    r_edit_t1 = runner.invoke(
        cli_app,
        ["edit", "--mpd", str(mpd_p), "--prompt", "add blue brick", "--output", str(tmp_path / "out_t1.mpd")],
    )
    assert r_edit_t1.exit_code != 0
    assert "CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE" in r_edit_t1.output

    # A01 Attack 2: Rehash `constraint_context` with `OPEN_CATALOG` while leaving `inventory_ledger` finite
    tampered_ctx_v3 = copy.deepcopy(orig_bundle)
    open_ctx = VerifiedConstraintContext(
        inventory_input_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    tampered_ctx_v3["inventory_input_snapshot"] = open_ctx.inventory_input_snapshot.model_dump(mode="json")
    tampered_ctx_v3["constraint_context"] = open_ctx.model_dump(mode="json")
    tampered_ctx_v3["constraint_context_sha256"] = open_ctx.sha256()
    tampered_ctx_v3["inventory_input_snapshot_sha256"] = open_ctx.inventory_input_snapshot_sha256()
    tampered_ctx_v3["inventory_snapshot_sha256"] = open_ctx.inventory_input_snapshot_sha256()
    tampered_ctx_v3["provenance_manifest"]["constraint_context_sha256"] = open_ctx.sha256()
    tampered_ctx_v3["provenance_manifest"]["inventory_input_snapshot_sha256"] = open_ctx.inventory_input_snapshot_sha256()
    tampered_ctx_v3["provenance_manifest"]["inventory_snapshot_sha256"] = open_ctx.inventory_input_snapshot_sha256()
    bundle_p.write_text(json.dumps(tampered_ctx_v3), encoding="utf-8")

    ok_t2, rep_t2 = verify_persisted_artifact_bundle(mpd_p)
    assert ok_t2 is False
    assert any("INVENTORY_SNAPSHOT_LEDGER_MISMATCH" in r for r in rep_t2["reasons"]), rep_t2

    # A01 Attack 3: Mutate `inventory_input_snapshot` in a legacy `v2.0` bundle under `allow_legacy_v2=True`
    v2_clean = _make_legacy_v2_bundle_dict(orig_bundle)
    bundle_p.write_text(json.dumps(v2_clean), encoding="utf-8")
    ok_v2_clean, rep_v2_clean = verify_persisted_artifact_bundle(mpd_p, allow_legacy_v2=True)
    assert ok_v2_clean is True, rep_v2_clean
    assert rep_v2_clean["verification_level"] == VerificationLevel.LEGACY_V2_BUNDLE.value

    v2_tampered = copy.deepcopy(v2_clean)
    v2_tampered["inventory_input_snapshot"] = {"mode": "OPEN_CATALOG"}
    bundle_p.write_text(json.dumps(v2_tampered), encoding="utf-8")
    ok_v2_t, rep_v2_t = verify_persisted_artifact_bundle(mpd_p, allow_legacy_v2=True)
    assert ok_v2_t is False
    assert any("INVENTORY_SNAPSHOT_LEDGER_MISMATCH" in r for r in rep_v2_t["reasons"]), rep_v2_t

    # A01 Attack 4: Corrupt JSON in `.bundle.json` -> `cli.py edit` MUST fail closed (`exit_code != 0`)
    bundle_p.write_text("{not valid json", encoding="utf-8")
    r_edit_corrupt = runner.invoke(
        cli_app,
        ["edit", "--mpd", str(mpd_p), "--prompt", "add blue brick", "--output", str(tmp_path / "out_corrupt.mpd")],
    )
    assert r_edit_corrupt.exit_code != 0
    assert "CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE" in r_edit_corrupt.output

    # A01 Attack 5: Deleting `.bundle.json` while `.cert.json` remains -> `cli.py edit` without explicit inventory fails closed
    assert cert_p.is_file()
    bundle_p.unlink()
    r_edit_deleted_bundle = runner.invoke(
        cli_app,
        ["edit", "--mpd", str(mpd_p), "--prompt", "add blue brick", "--output", str(tmp_path / "out_del.mpd")],
    )
    assert r_edit_deleted_bundle.exit_code != 0
    assert "CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE" in r_edit_deleted_bundle.output


def test_w1_a02_omission_matrix_external_sidecar_parity_and_verification_levels(tmp_path: Path) -> None:
    """
    `A02` + Appendix A Sidecar & Level Contract:
      1. Deleting `<stem>.sidecar.json` fails with `MISSING_SIDECAR_FILE` on both `v3.0` and `v2.0` bundles
         (even when `instance_sidecar_json` is still embedded in `.bundle.json`).
      2. Mutating `<stem>.sidecar.json` relative to embedded `instance_sidecar_json` fails with
         `PROVENANCE_SIDECAR_SHA256_MISMATCH`.
      3. Removing `instance_sidecar_json`, `inventory_ledger`, `reparsed_bijection_sha256`, or `scene_revision`
         from `v3.0` and `v2.0` bundles EACH fails closed (`BUNDLE_MISSING_REQUIRED_MEMBER`).
      4. `v2.0` bundle fails by default (`LEGACY_V2_BUNDLE_DISALLOWED`) unless `--allow-legacy-v2` is passed.
      5. Deleting `<stem>.bundle.json` fails default `cli.py verify` (`MISSING_ARTIFACT_BUNDLE`); passing
         `--allow-unbundled-cert` succeeds and reports `verification_level == "STANDALONE_MPD_CERT_PAIR"`.
    """
    runner = CliRunner()
    mpd_p, _cert_p, side_p, bundle_p, orig_v3 = _build_section_8_minimal_control(tmp_path / "a02")
    orig_sidecar_bytes = side_p.read_bytes()
    orig_v2 = _make_legacy_v2_bundle_dict(orig_v3)

    # 1. Deleting external `<stem>.sidecar.json` MUST fail on both v3.0 and v2.0!
    side_p.unlink()
    ok_no_side_v3, rep_no_side_v3 = verify_persisted_artifact_bundle(mpd_p)
    assert ok_no_side_v3 is False
    assert any("MISSING_SIDECAR_FILE" in r for r in rep_no_side_v3["reasons"]), rep_no_side_v3

    bundle_p.write_text(json.dumps(orig_v2), encoding="utf-8")
    ok_no_side_v2, rep_no_side_v2 = verify_persisted_artifact_bundle(mpd_p, allow_legacy_v2=True)
    assert ok_no_side_v2 is False
    assert any("MISSING_SIDECAR_FILE" in r for r in rep_no_side_v2["reasons"]), rep_no_side_v2

    # Restore external sidecar and test external-vs-embedded sidecar divergence
    side_p.write_bytes(orig_sidecar_bytes)
    bundle_p.write_text(json.dumps(orig_v3), encoding="utf-8")
    mut_sidecar = json.loads(orig_sidecar_bytes.decode("utf-8"))
    mut_sidecar["tampered_extra"] = True
    side_p.write_text(json.dumps(mut_sidecar), encoding="utf-8")
    ok_div_side, rep_div_side = verify_persisted_artifact_bundle(mpd_p)
    assert ok_div_side is False
    assert any("SIDECAR_SHA256_MISMATCH" in r for r in rep_div_side["reasons"]), rep_div_side
    side_p.write_bytes(orig_sidecar_bytes)

    # 2. Field omission matrix across BOTH v3.0 and v2.0 bundles
    for ver_label, base_dict, allow_v2 in (
        ("v3.0", orig_v3, False),
        ("v2.0", orig_v2, True),
    ):
        for mut_kind in (
            "del_instance_sidecar_json",
            "null_instance_sidecar_json",
            "del_inventory_ledger",
            "null_inventory_ledger",
            "empty_reparsed_bijection_sha256",
            "del_scene_revision",
            "empty_scene_revision",
        ):
            cand = copy.deepcopy(base_dict)
            if mut_kind == "del_instance_sidecar_json":
                cand.pop("instance_sidecar_json", None)
            elif mut_kind == "null_instance_sidecar_json":
                cand["instance_sidecar_json"] = None
            elif mut_kind == "del_inventory_ledger":
                cand.pop("inventory_ledger", None)
            elif mut_kind == "null_inventory_ledger":
                cand["inventory_ledger"] = None
            elif mut_kind == "empty_reparsed_bijection_sha256":
                cand["provenance_manifest"]["reparsed_bijection_sha256"] = ""
            elif mut_kind == "del_scene_revision":
                cand.pop("scene_revision", None)
            elif mut_kind == "empty_scene_revision":
                cand["scene_revision"] = ""

            bundle_p.write_text(json.dumps(cand), encoding="utf-8")
            ok_m, rep_m = verify_persisted_artifact_bundle(mpd_p, allow_legacy_v2=allow_v2)
            assert ok_m is False, f"{ver_label} mutation {mut_kind} unexpectedly passed!"
            assert any("BUNDLE_MISSING_REQUIRED_MEMBER" in r for r in rep_m["reasons"]), (
                f"{ver_label} {mut_kind}: {rep_m}"
            )

    # 3. Legacy v2.0 rejected by default without `--allow-legacy-v2`
    bundle_p.write_text(json.dumps(orig_v2), encoding="utf-8")
    r_v2_default = runner.invoke(cli_app, ["verify", str(mpd_p)])
    assert r_v2_default.exit_code != 0
    assert "LEGACY_V2_BUNDLE_DISALLOWED" in r_v2_default.output

    r_v2_opt_in = runner.invoke(cli_app, ["verify", str(mpd_p), "--allow-legacy-v2"])
    assert r_v2_opt_in.exit_code == 0, r_v2_opt_in.output
    assert json.loads(r_v2_opt_in.output)["verification_level"] == VerificationLevel.LEGACY_V2_BUNDLE.value

    # 4. Deleting `.bundle.json` fails default `cli.py verify`, and `--allow-unbundled-cert` reports explicit level
    bundle_p.unlink()
    r_unb_default = runner.invoke(cli_app, ["verify", str(mpd_p)])
    assert r_unb_default.exit_code != 0
    assert "MISSING_ARTIFACT_BUNDLE" in r_unb_default.output

    r_unb_opt_in = runner.invoke(cli_app, ["verify", str(mpd_p), "--allow-unbundled-cert"])
    assert r_unb_opt_in.exit_code == 0, r_unb_opt_in.output
    unb_json = json.loads(r_unb_opt_in.output)
    assert unb_json["passed"] is True
    assert unb_json["verification_level"] == VerificationLevel.STANDALONE_MPD_CERT_PAIR.value
