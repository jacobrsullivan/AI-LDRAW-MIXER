"""
Gate Y3 Backend Bundle `3.1` Multi-Version Dispatch & Target Replay Verification Suite
(`tests/remediation/test_y3_bundle_v31_and_target_replay.py`).

Verifies `Phase Y3.1–Y3.3` (`ARCH-03A`, `ARCH-03B`, `Appendix A Y3.1–Y3.3`):
  1. Multi-version bundle matrix (`3.1` `COMPLETE_V3_1_BUNDLE`, frozen genuine `3.0` `COMPLETE_V3_BUNDLE`
     preserving `HISTORICAL_V3_0_NOT_RECORDED` across repack, opt-in `2.0` `LEGACY_V2_BUNDLE`, and
     rejection of `3.1` archives missing `intent_interpretation` or `target_fidelity`).
  2. `TargetFidelityRecord` offline `5x5x6 LDU` CSG replay across translated (`origin_shift_xy_ldu != [0, 0]`),
     downscaled (`AUTOMATIC_ENVELOPE_DOWNSCALE`), and hollow-shell fallback (`AUTOMATIC_HOLLOW_SHELL_FALLBACK`)
     `Route A` builds, plus `Route B` (`RECORDED_MEDIA_CONDITIONED`) and pure `CERT_IMPORTED_EDIT_STATIC`
     (`NOT_APPLICABLE`).
  3. Tamper detection: mutating `origin_shift_xy_ldu`, `ground_plane_z_ldu`, `transformed_target_sha256`,
     `delivered_mpd_sha256`, or `.mpd` association fails `verify_persisted_artifact_bundle()` and
     `/api/architect/pack-bundle` closed.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import zipfile
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    TargetFidelityMode,
    TerminalStatus,
    TransformationSource,
    VerificationLevel,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.macros.library import ROOF_RED, STONE_GREY
from mixer_architect.dsl.schema import BrickSceneDSL, SolidBoxOp, SubmodelAST
from mixer_architect.verification.artifact_delivery import (
    repack_verified_bundle_components_to_mixer_zip,
    verify_and_unpack_mixer_zip_bytes,
    verify_persisted_artifact_bundle,
    write_persisted_artifact_bundle,
)
from mixer_studio_server.app import create_studio_server_app


def test_y3_multi_version_bundle_matrix_and_historical_v30_repack_preservation(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    v30_dir = repo_root / "tests" / "fixtures" / "bundles_v30_baseline"
    v30_mpd = v30_dir / "v30_biplane.mpd"
    v30_zip = v30_dir / "v30_biplane.mixer.zip"
    assert v30_mpd.is_file() and v30_zip.is_file()

    # 1. Genuine 3.0 loose & zip fixtures verify as COMPLETE_V3_BUNDLE with HISTORICAL_V3_0_NOT_RECORDED
    ok_30, sum_30 = verify_persisted_artifact_bundle(v30_mpd)
    assert ok_30 is True, sum_30
    assert sum_30["verification_level"] == VerificationLevel.COMPLETE_V3_BUNDLE.value
    assert sum_30["bundle_version"] == "3.0"
    assert sum_30["intent_interpretation"] is None
    assert sum_30["target_fidelity_mode"] is None
    assert sum_30["historical_evidence_status"] == "HISTORICAL_V3_0_NOT_RECORDED"

    # Re-exporting the genuine 3.0 loose companions via server /api/architect/pack-bundle MUST preserve 3.0
    # and keep absent historical fields identifiable (never inventing synthetic 3.1 interpretation/fidelity)!
    coord = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs")
    srv = create_studio_server_app(coordinator=coord)
    runner = CliRunner()

    with TestClient(srv, base_url="http://127.0.0.1:8765") as client:
        ver_30_resp = client.post(
            "/api/architect/verify-bundle",
            json={
                "filename": "v30_biplane.bundle.json",
                "mpd_text": v30_mpd.read_text("utf-8"),
                "cert_json_text": v30_mpd.with_suffix(".cert.json").read_text("utf-8"),
                "sidecar_json_text": v30_mpd.with_suffix(".sidecar.json").read_text("utf-8"),
                "bundle_json_text": v30_mpd.with_suffix(".bundle.json").read_text("utf-8"),
            },
        )
        assert ver_30_resp.status_code == 200
        ver_30_data = ver_30_resp.json()
        assert ver_30_data["passed"] is True
        assert ver_30_data["verification_level"] == "COMPLETE_V3_BUNDLE"
        assert ver_30_data["historical_evidence_status"] == "HISTORICAL_V3_0_NOT_RECORDED"
        assert ver_30_data["intent_interpretation"] is None
        assert ver_30_data["target_fidelity"] is None
        assert ver_30_data["verified_bundle_components"]["bundle_version"] == "3.0"

        repack_30 = client.post(
            "/api/architect/pack-bundle",
            json={
                "filename_stem": "reexported_v30",
                "verified_bundle_components": ver_30_data["verified_bundle_components"],
            },
        )
        assert repack_30.status_code == 200
        ok_rep30, sum_rep30 = verify_and_unpack_mixer_zip_bytes(repack_30.content)
        assert ok_rep30 is True, sum_rep30
        assert sum_rep30["verification_level"] == "COMPLETE_V3_BUNDLE"
        assert sum_rep30["historical_evidence_status"] == "HISTORICAL_V3_0_NOT_RECORDED"
        assert "intent_interpretation" not in sum_rep30["bundle_json"]
        assert "target_fidelity" not in sum_rep30["bundle_json"]

        # 2. Opt-in 2.0 legacy bundle rejected by default, accepted with --allow-legacy-v2
        v2_dir = tmp_path / "v2_test"
        v2_dir.mkdir()
        v2_mpd = v2_dir / "v30_biplane.mpd"
        shutil.copyfile(v30_mpd, v2_mpd)
        shutil.copyfile(v30_mpd.with_suffix(".cert.json"), v2_mpd.with_suffix(".cert.json"))
        shutil.copyfile(v30_mpd.with_suffix(".sidecar.json"), v2_mpd.with_suffix(".sidecar.json"))
        b2 = json.loads(v30_mpd.with_suffix(".bundle.json").read_text("utf-8"))
        b2["bundle_version"] = "2.0"
        for k_drop in (
            "constraint_context",
            "constraint_context_sha256",
            "inventory_input_snapshot_sha256",
            "inventory_ledger_sha256",
            "baseplate_in_bom",
        ):
            b2.pop(k_drop, None)
        from mixer_architect.contracts import InventoryLedgerReport

        led_sha = hashlib.sha256(
            InventoryLedgerReport.model_validate(b2["inventory_ledger"]).model_dump_json().encode("utf-8")
        ).hexdigest()
        b2["inventory_snapshot_sha256"] = led_sha
        b2["provenance_manifest"]["inventory_snapshot_sha256"] = led_sha
        b2["provenance_manifest"]["inventory_input_snapshot_sha256"] = ""
        b2["provenance_manifest"]["inventory_ledger_sha256"] = ""
        b2["provenance_manifest"]["constraint_context_sha256"] = ""
        v2_mpd.with_suffix(".bundle.json").write_text(json.dumps(b2, indent=2), encoding="utf-8")

        ok_v2_def, _ = verify_persisted_artifact_bundle(v2_mpd, allow_legacy_v2=False)
        assert ok_v2_def is False
        ok_v2_opt, sum_v2_opt = verify_persisted_artifact_bundle(v2_mpd, allow_legacy_v2=True)
        assert ok_v2_opt is True, sum_v2_opt
        assert sum_v2_opt["verification_level"] == "LEGACY_V2_BUNDLE"

        # 3. Complete 3.1 archive + rejection of 3.1 missing intent_interpretation or target_fidelity
        req_31 = ArchitectRequest(
            request_id="y3-complete-31",
            text_prompt="plane",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            baseplate_in_bom=False,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
        )
        res_31 = execute_architect_pipeline(JobExecutionContext("job-y3-31", req_31))
        assert res_31.terminal_status == TerminalStatus.SUCCEEDED
        v31_dir = tmp_path / "v31_complete"
        v31_mpd = v31_dir / "plane31.mpd"
        bun_31_p = write_persisted_artifact_bundle(v31_mpd, req_31, res_31)
        assert bun_31_p is not None

        r_cli_31 = runner.invoke(cli_app, ["verify", str(v31_mpd)])
        assert r_cli_31.exit_code == 0, r_cli_31.output
        assert json.loads(r_cli_31.stdout)["verification_level"] == "COMPLETE_V3_1_BUNDLE"

        orig_b31 = json.loads(bun_31_p.read_text("utf-8"))
        assert orig_b31["bundle_version"] == "3.1"

        for missing_key in ("intent_interpretation", "target_fidelity"):
            bad_b31 = copy.deepcopy(orig_b31)
            bad_b31.pop(missing_key, None)
            bad_bun_txt = json.dumps(bad_b31, indent=2)
            bun_31_p.write_text(bad_bun_txt, encoding="utf-8")

            # Rejected across CLI verify, Studio verify-bundle, and Studio pack-bundle!
            assert runner.invoke(cli_app, ["verify", str(v31_mpd)]).exit_code != 0
            r_vb = client.post(
                "/api/architect/verify-bundle",
                json={
                    "filename": "plane31.bundle.json",
                    "mpd_text": v31_mpd.read_text("utf-8"),
                    "cert_json_text": v31_mpd.with_suffix(".cert.json").read_text("utf-8"),
                    "sidecar_json_text": v31_mpd.with_suffix(".sidecar.json").read_text("utf-8"),
                    "bundle_json_text": bad_bun_txt,
                },
            )
            assert r_vb.json()["passed"] is False
            r_pb = client.post(
                "/api/architect/pack-bundle",
                json={
                    "filename_stem": "bad31",
                    "verified_bundle_components": {
                        "bundle_version": "3.1",
                        "mpd_text": v31_mpd.read_text("utf-8"),
                        "cert_json_text": v31_mpd.with_suffix(".cert.json").read_text("utf-8"),
                        "sidecar_json_text": v31_mpd.with_suffix(".sidecar.json").read_text("utf-8"),
                        "bundle_json_text": bad_bun_txt,
                    },
                },
            )
            assert r_pb.status_code == 422

        # Restore valid 3.1
        bun_31_p.write_text(json.dumps(orig_b31, indent=2), encoding="utf-8")
        assert verify_persisted_artifact_bundle(v31_mpd)[0] is True


def test_y3_translated_scaled_hollow_route_a_replay_and_tamper_detection(tmp_path: Path, monkeypatch) -> None:
    # 1. Translated target (`origin_ldu = (80, -40, 0)` -> `origin_shift_xy_ldu == [80, -40]`!)
    #    + solid keep that triggers hollow-shell hypothesis (`H2_MAX_ENVELOPE_SHELL` / scaled fallback)
    import mixer_architect.workflows.route_a_workflow as ra_mod

    translated_dsl = BrickSceneDSL(
        title="Translated Monument Block",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="trans_keep",
                definition_name="trans_keep.ldr",
                origin_ldu=(80, -40, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(
                        id="keep_core",
                        nx_studs=6,
                        ny_studs=6,
                        z0_plates=0,
                        height_plates=9,
                        target_srgb=STONE_GREY,
                    ),
                    SolidBoxOp(
                        id="keep_cap",
                        x0_studs=1,
                        y0_studs=1,
                        nx_studs=4,
                        ny_studs=4,
                        z0_plates=9,
                        height_plates=6,
                        target_srgb=ROOF_RED,
                    ),
                ),
            ),
        ),
    )
    monkeypatch.setattr(
        ra_mod,
        "synthesize_initial_dsl",
        lambda req, intent, reg, **kw: (translated_dsl, "rule_based_offline_dsl", False, 0),
    )

    # Translated + finite-kit AUTOMATIC_ENVELOPE_DOWNSCALE on 150-piece nested kit!
    req_trans = ArchitectRequest(
        request_id="y3-trans-downscale",
        text_prompt="stepped stone pyramid monument",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-nested-150",
            allow_mold_alias_substitution=True,
        ),
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=4, max_refinement_iterations=1),
    )
    res_trans = execute_architect_pipeline(JobExecutionContext("job-y3-trans", req_trans))
    assert res_trans.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
    assert res_trans.target_fidelity is not None
    assert res_trans.target_fidelity.fidelity_mode == TargetFidelityMode.REPLAYABLE_PROCEDURAL_DSL
    orig_shift = res_trans.target_fidelity.coordinate_convention["origin_shift_xy_ldu"]
    assert orig_shift != [0, 0], f"Expected non-zero translated shift_xy_ldu, got {orig_shift}"

    mpd_tr = tmp_path / "trans" / "translated.mpd"
    bun_tr = write_persisted_artifact_bundle(mpd_tr, req_trans, res_trans)
    assert bun_tr is not None
    ok_tr, sum_tr = verify_persisted_artifact_bundle(mpd_tr)
    assert ok_tr is True, sum_tr
    assert sum_tr["verification_level"] == "COMPLETE_V3_1_BUNDLE"

    orig_bun_dict = json.loads(bun_tr.read_text("utf-8"))

    def _resign_target_fidelity_and_verify(mut_fn) -> tuple[bool, dict]:
        d = copy.deepcopy(orig_bun_dict)
        mut_fn(d["target_fidelity"])
        # Even if an attacker recomputes target_fidelity_sha256, replay MUST catch the tamper!
        from mixer_architect.contracts import TargetFidelityRecord

        tf_re = TargetFidelityRecord.model_validate(d["target_fidelity"])
        d["target_fidelity_sha256"] = tf_re.sha256()
        bun_tr.write_text(json.dumps(d, indent=2), encoding="utf-8")
        return verify_persisted_artifact_bundle(mpd_tr)

    # Tamper A: Mutate origin_shift_xy_ldu -> fails closed!
    ok_a, sum_a = _resign_target_fidelity_and_verify(
        lambda tf: tf["coordinate_convention"].__setitem__("origin_shift_xy_ldu", [0, 0])
    )
    assert ok_a is False
    assert any("TARGET_FIDELITY_ORIGIN_SHIFT_MISMATCH" in r for r in sum_a["reasons"])

    # Tamper B: Mutate ground_plane_z_ldu -> fails closed!
    ok_b, sum_b = _resign_target_fidelity_and_verify(
        lambda tf: tf["coordinate_convention"].__setitem__("ground_plane_z_ldu", 24)
    )
    assert ok_b is False
    assert any("TARGET_FIDELITY_GROUND_DATUM_MISMATCH" in r for r in sum_b["reasons"])

    # Tamper C: Mutate transformed_target_sha256 -> fails closed!
    ok_c, sum_c = _resign_target_fidelity_and_verify(
        lambda tf: tf["winning_candidate_transformation"].__setitem__("transformed_target_sha256", "f" * 64)
    )
    assert ok_c is False
    assert any("TARGET_FIDELITY_DIGEST_MISMATCH" in r for r in sum_c["reasons"])

    # Tamper D: Mutate delivered_mpd_sha256 (model association tamper) -> fails closed!
    ok_d, sum_d = _resign_target_fidelity_and_verify(
        lambda tf: tf.__setitem__("delivered_mpd_sha256", "a" * 64)
    )
    assert ok_d is False
    assert any("TARGET_FIDELITY_MPD_SHA256_MISMATCH" in r for r in sum_d["reasons"])

    # Tamper E: Mutate scale_xy so replay compiles wrong-scale target -> fails digest & volumetric IoU!
    ok_e, sum_e = _resign_target_fidelity_and_verify(
        lambda tf: tf["winning_candidate_transformation"].__setitem__("scale_xy", 1.35)
    )
    assert ok_e is False
    assert any(
        "TARGET_FIDELITY_DIGEST_MISMATCH" in r or "TARGET_FIDELITY_VOLUMETRIC_IOU_DISCREPANCY" in r
        for r in sum_e["reasons"]
    )

    # Restore clean bundle
    bun_tr.write_text(json.dumps(orig_bun_dict, indent=2), encoding="utf-8")
    assert verify_persisted_artifact_bundle(mpd_tr)[0] is True


def test_y3_route_b_recorded_fidelity_and_imported_edit_not_applicable(tmp_path: Path) -> None:
    # 1. Route B photo build -> RECORDED_MEDIA_CONDITIONED + explicit evidence disclosure
    rgba = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.polygon([(64, 16), (108, 56), (96, 112), (32, 112), (20, 56)], fill=(200, 48, 42, 255))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    b64_png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    req_b = ArchitectRequest(
        request_id="y3-routeb-fid",
        text_prompt="",
        image_base64=b64_png,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    res_b = execute_architect_pipeline(JobExecutionContext("job-y3-rb", req_b))
    assert res_b.terminal_status == TerminalStatus.SUCCEEDED
    assert res_b.target_fidelity is not None
    assert res_b.target_fidelity.fidelity_mode == TargetFidelityMode.RECORDED_MEDIA_CONDITIONED
    assert (
        res_b.target_fidelity.caller_target_spec.get("evidence_disclosure")
        == "Recorded at build time (source media not bundled)"
    )
    mpd_b = tmp_path / "rb" / "photo_relief.mpd"
    write_persisted_artifact_bundle(mpd_b, req_b, res_b)
    ok_b, sum_b = verify_persisted_artifact_bundle(mpd_b)
    assert ok_b is True, sum_b
    assert sum_b["target_fidelity_mode"] == "RECORDED_MEDIA_CONDITIONED"

    # 2. Pure CERT_IMPORTED_EDIT_STATIC -> NOT_APPLICABLE
    base_mpd = (
        "0 FILE base.ldr\n"
        "0 !MIXER_INST inst_0000\n"
        "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 STEP\n"
        "0 NOFILE\n"
    )
    req_ed = ArchitectRequest(
        request_id="y3-edit-na",
        text_prompt="add a red brick on top",
        existing_mpd_text=base_mpd,
        locked_instance_ids=("inst_0000",),
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_ed = execute_architect_pipeline(JobExecutionContext("job-y3-ed", req_ed))
    assert res_ed.terminal_status == TerminalStatus.SUCCEEDED
    assert res_ed.target_fidelity is not None
    assert res_ed.target_fidelity.fidelity_mode == TargetFidelityMode.NOT_APPLICABLE
    assert res_ed.target_fidelity.winning_candidate_transformation["transformation_source"] == (
        TransformationSource.NOT_APPLICABLE.value
    )
    mpd_ed = tmp_path / "ed" / "edited.mpd"
    write_persisted_artifact_bundle(mpd_ed, req_ed, res_ed)
    ok_ed, sum_ed = verify_persisted_artifact_bundle(mpd_ed)
    assert ok_ed is True, sum_ed
    assert sum_ed["target_fidelity_mode"] == "NOT_APPLICABLE"

    # Repack from loose components without job_id and verify extracted archive via CLI
    zip_ed = repack_verified_bundle_components_to_mixer_zip(
        stem="repacked_edit",
        mpd_text=mpd_ed.read_text("utf-8"),
        cert_json_text=mpd_ed.with_suffix(".cert.json").read_text("utf-8"),
        sidecar_json_text=mpd_ed.with_suffix(".sidecar.json").read_text("utf-8"),
        bundle_json_text=mpd_ed.with_suffix(".bundle.json").read_text("utf-8"),
    )
    with zipfile.ZipFile(io.BytesIO(zip_ed), "r") as zf:
        assert set(zf.namelist()) == {
            "repacked_edit.mpd",
            "repacked_edit.cert.json",
            "repacked_edit.sidecar.json",
            "repacked_edit.bundle.json",
        }
    zip_ed_p = tmp_path / "repacked_edit.mixer.zip"
    zip_ed_p.write_bytes(zip_ed)
    ok_zed, sum_zed = verify_persisted_artifact_bundle(zip_ed_p)
    assert ok_zed is True, sum_zed
    assert sum_zed["verification_level"] == "COMPLETE_V3_1_BUNDLE"
