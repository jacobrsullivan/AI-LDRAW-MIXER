"""
Stage 1 Exit Gate Suite (`tests/remediation/test_uat27_stage1_verifier_and_legacy.py`).

Verifies all Stage 1 deliverables from `docs/plans/archive/enhancement-UAT-capabilities-27Nov.md`:
  1. Read-only import of `UAT/evidence/2026-11-25/attempts.json` (`44` attempts, `30` auto passes,
     `23` review passes, `18` review fails, `3` blocked, and the exact `7` mechanical-pass / review-fail
     disagreements), `v0.8.1-rc1` (`48` finding cells), and `v0.8.1-rc2` (`52` finding cells, `164` cited
     paths vs `208` payload files, `8` whitespace-trimmed `UAT-013` digests), with missing v2 metadata
     labelled `"UNKNOWN"` and open release gates preserved.
  2. Offline evidence verifier & catalogue checks fail closed on:
     - unknown scenario or finding IDs,
     - duplicate planned cell keys,
     - absent required files & missing mandatory artifact roles,
     - unindexed payload files,
     - wrong candidate digest,
     - a single modified byte (`+1` trailing newline byte on a `.mpd`),
     - an artifact copied from another attempt (including PNG `UATAttemptId` provenance),
     - a login-only run claiming Chromium save/download verification.
  3. `UAT/scripts/record.py` enforces mandatory artifact roles before closing guided tasks (`PASS`).
  4. `scripts/score_blinded_responses.py` rejects anonymous rows, missing study session IDs, mismatched
     `pack_sha256`, cross-arm contamination, duplicate `(participant_id, trial_id)` rows, and scripted or
     synthetic rows from `total_human_responses`.
  5. `AssertionRecorder` and `verify_evidence.py` enforce checks identically under `python -O` (`optimize=1`).
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from uat_harness.assertions import AssertionRecorder, UATAssertionFailureError  # noqa: E402
from uat_harness.catalogue import (  # noqa: E402
    DuplicateCellKeyError,
    UnknownUATIdentifierError,
    load_scenario_catalogue,
)
from uat_harness.legacy_importer import import_all_retained_archives_readonly  # noqa: E402
from uat_harness.schema import (  # noqa: E402
    ArtifactManifestEntry,
    build_planned_cells,
    canonical_mpd_sha256_from_bytes,
    compute_cell_disposition,
    sha256_bytes,
)
from uat_harness.verifier import stamp_png_provenance, verify_run_directory  # noqa: E402


EXPECTED_NOV25_DISAGREEMENTS = [
    "20261125T203407Z-airplane-e98ec424",
    "20261125T203459Z-reference-d3d552e4",
    "20261125T203514Z-airplane-464654a5",
    "20261125T203603Z-reference-e65ecd91",
    "20261125T203810Z-unsupported-d673d2a8",
    "20261125T204339Z-dirty-refresh-3d0f6795",
    "20261125T204425Z-auth-retry-c3b82075",
]


def _make_valid_v2_login_only_pack(run_dir: Path, candidate: str = "cand-sha-v081-test") -> tuple[str, str]:
    cat = load_scenario_catalogue()
    login_spec = cat.by_id["recovery.auth-valid-and-invalid-first"]
    save_spec = cat.by_id["save.dirty-refresh-and-guard"]
    planned = build_planned_cells(
        candidate_digest=candidate,
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[login_spec, save_spec],
        catalogue=cat,
    )
    login_cell = planned[0]
    aid = "20261127T040000Z-chromium-1440-auth-a1b2c3"
    login_cell.status = "PASS"
    login_cell.attempt_id = aid

    run_dir.mkdir(parents=True, exist_ok=True)
    att_dir = run_dir / "attempts" / aid
    att_dir.mkdir(parents=True, exist_ok=True)

    roles = (
        ("screenshot_auth_modal", "01_modal.png", (15, 23, 42)),
        ("screenshot_invalid_token_error", "02_invalid.png", (120, 25, 35)),
        ("screenshot_post_login_airplane_87", "03_loaded87.png", (25, 95, 60)),
    )
    manifest_entries = []
    for role_name, fname, rgb in roles:
        p = att_dir / fname
        Image.new("RGB", (32, 24), rgb).save(p, format="PNG")
        stamp_png_provenance(p, attempt_id=aid, candidate_digest=candidate, step=role_name)
        raw_b = p.read_bytes()
        manifest_entries.append(
            ArtifactManifestEntry(
                attempt_id=aid,
                role=role_name,
                rel_path=p.relative_to(run_dir).as_posix(),
                bytes=len(raw_b),
                raw_sha256=sha256_bytes(raw_b),
                producing_step=role_name,
                media_type="image/png",
            ).to_dict()
        )

    assertions = [
        {"name": req_a, "passed": True, "expected": True, "observed": True, "detail": ""}
        for req_a in login_spec.required_assertions
    ]
    att_record = {
        "schema_version": "2.0",
        "attempt_id": aid,
        "cell_key": login_cell.cell_key.key_string(),
        "scenario_id": login_spec.scenario_id,
        "candidate_digest": candidate,
        "automation_outcome": "PASS",
        "review_verdict": "NOT_APPLICABLE",
        "cell_disposition": compute_cell_disposition(
            automation_outcome="PASS",
            review_verdict="NOT_APPLICABLE",
            requires_human_review=False,
            assertions=assertions,
            required_assertion_names=login_spec.required_assertions,
        ),
        "assertions": assertions,
        "artifact_manifest": manifest_entries,
        "environment_proof": {
            "candidate_digest": candidate,
            "browser_family": "chromium",
            "browser_version": "Chromium test",
            "viewport": "1440x900",
        },
        "lineage": {"attempt_id": aid, "prior_attempt_id": None, "fault_injection_mode": "NONE"},
    }
    (att_dir / "result.json").write_text(json.dumps(att_record, indent=2) + "\n", encoding="utf-8")
    (att_dir / "artifact_manifest.json").write_text(
        json.dumps({"attempt_id": aid, "artifacts": manifest_entries}, indent=2) + "\n",
        encoding="utf-8",
    )
    ledger = {
        "schema_version": "2.0",
        "candidate_digest": candidate,
        "profile": "pr",
        "requested_selectors": ["UAT-012", "UAT-011"],
        "planned_cells": [pc.to_dict() for pc in planned],
    }
    (run_dir / "planned_ledger.json").write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    return aid, login_cell.cell_key.key_string()


def test_stage1_readonly_legacy_archives_regenerate_48_rc1_52_rc2_and_7_nov25_disagreements() -> None:
    if not (UAT_DIR / "evidence" / "2026-11-25" / "attempts.json").is_file():
        pytest.skip(
            "Historical UAT binary evidence packs are archived outside Git in open-source checkouts."
        )
    # Hash legacy files before & after import to guarantee 100% read-only preservation
    tracked_legacy = [
        UAT_DIR / "evidence" / "2026-11-25" / "attempts.json",
        UAT_DIR / "evidence" / "2026-11-26-v0.8.1-rc1" / "uat_26nov_matrix_summary.json",
        UAT_DIR / "evidence" / "2026-11-26-v0.8.1-rc2" / "uat_26nov_matrix_summary.json",
        UAT_DIR / "reports" / "2026-11-25-comprehensive.md",
        UAT_DIR / "reports" / "2026-11-26-remediation-verification.md",
    ]
    before_hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked_legacy}

    corpus = import_all_retained_archives_readonly()

    after_hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked_legacy}
    assert before_hashes == after_hashes, "Read-only legacy importer mutated a retained archive file!"

    nov25 = corpus["nov25_exploratory"]
    assert nov25["total_attempts"] == 44
    assert nov25["automation_pass_count"] == 30
    assert nov25["review_pass_count"] == 23
    assert nov25["review_fail_count"] == 18
    assert nov25["review_blocked_count"] == 3
    assert nov25["disagreement_count"] == 7
    assert nov25["automation_pass_review_fail_attempt_ids"] == EXPECTED_NOV25_DISAGREEMENTS
    # Every disagreement has automation_outcome == PASS, review_verdict == FAIL, and cell_disposition == FAIL!
    for att in nov25["attempts"]:
        assert att["environment_proof"]["static_ui_index_sha256"] == "UNKNOWN"
        if att["attempt_id"] in EXPECTED_NOV25_DISAGREEMENTS:
            assert att["automation_outcome"] == "PASS"
            assert att["review_verdict"] == "FAIL"
            assert att["cell_disposition"] == "FAIL"

    rc1 = corpus["v081_rc1_matrix"]
    assert rc1["finding_cell_count"] == 48
    assert rc1["independent_review"] is not None
    assert all(c["environment_proof"]["candidate_digest"] == "UNKNOWN" for c in rc1["cells"])

    rc2 = corpus["v081_rc2_matrix"]
    assert rc2["finding_cell_count"] == 52
    assert rc2["distinct_cited_evidence_paths"] == 164
    assert rc2["payload_files_on_disk_count"] == 208
    assert rc2["unindexed_payload_files_count"] == 44
    assert any("teapot_kit_400pc.mpd" in p for p in rc2["unindexed_payload_files"])
    assert len(rc2["trimmed_only_mpd_sha_matches"]) == 8
    assert rc2["human_recognition_status"] == "UNMEASURED"
    assert rc2["physical_validation_status"] == "UNKNOWN"
    assert rc2["open_release_gates"]["native_macos_os_save_dialog_status"] == "PENDING_OPERATOR_INTERACTIVE_TARGET"
    assert rc2["open_release_gates"]["external_hosted_origin_status"] == "PENDING_DEPLOYED_HOST_TARGET"
    # Visual cells UAT-005 and UAT-007 stay PENDING_REVIEW in imported v2 dispositions until human review!
    rc2_disps = {c["uat_id"]: c["cell_disposition"] for c in rc2["cells"]}
    assert rc2_disps["UAT-005"] == "PENDING_REVIEW"
    assert rc2_disps["UAT-007"] == "PENDING_REVIEW"
    assert rc2_disps["UAT-013"] == "PASS"


def test_stage1_catalogue_verifier_catches_unknown_duplicate_missing_modified_byte_copied_and_login_claim(
    tmp_path: Path,
) -> None:
    cat = load_scenario_catalogue()

    # 1. Unknown scenario / finding IDs fail closed
    with pytest.raises(UnknownUATIdentifierError):
        cat.resolve_requested_selectors(["UAT-012", "UAT-999-DOES-NOT-EXIST"])
    with pytest.raises(UnknownUATIdentifierError):
        cat.validate_finding_subset_ids(["UAT-012", "bogus.scenario"])

    # 2. Duplicate cell keys fail closed
    s12 = cat.by_id["recovery.auth-valid-and-invalid-first"]
    with pytest.raises(DuplicateCellKeyError):
        build_planned_cells(
            candidate_digest="cand-1",
            profile="pr",
            browsers=["chromium", "chromium"],
            widths=[1440],
            scenarios_override=[s12],
            catalogue=cat,
        )

    # 3. Valid partial pack: login passed, save unrun -> login capability TRUE, Chromium save FALSE, release FALSE
    pack_dir = tmp_path / "login_only_pack"
    aid, _ck = _make_valid_v2_login_only_pack(pack_dir)
    ver_clean = verify_run_directory(pack_dir)
    assert ver_clean["passed"] is True, ver_clean["violations"]
    rec_sum = ver_clean["recomputed_summary"]
    assert rec_sum["disposition_counts"]["PASS"] == 1
    assert rec_sum["disposition_counts"]["NOT_RUN"] == 1
    assert rec_sum["all_planned_cells_satisfied"] is False
    assert rec_sum["capabilities"]["login_pre_auth_zero_leak_verified"] is True
    assert rec_sum["capabilities"]["chromium_browser_download_and_save_verified"] is False

    # 3b. Forged login-only summary claiming Chromium save verified -> UNSUPPORTED_CAPABILITY_CLAIM!
    forged_sum = {
        "all_planned_cells_satisfied": True,
        "separate_target_coverage_status": {"chromium_browser_download_and_save_verified": True},
    }
    (pack_dir / "uat_26nov_matrix_summary.json").write_text(json.dumps(forged_sum), encoding="utf-8")
    ver_forged = verify_run_directory(pack_dir)
    assert ver_forged["passed"] is False
    forged_codes = {v["code"] for v in ver_forged["violations"]}
    assert "UNSUPPORTED_CAPABILITY_CLAIM" in forged_codes
    assert "UNSUPPORTED_RELEASE_COMPLETENESS_CLAIM" in forged_codes
    (pack_dir / "uat_26nov_matrix_summary.json").unlink()

    # 4. Wrong candidate digest -> CANDIDATE_DIGEST_MISMATCH
    ver_wrong_cand = verify_run_directory(pack_dir, expected_candidate_digest="different-candidate-digest")
    assert ver_wrong_cand["passed"] is False
    assert any(v["code"] == "CANDIDATE_DIGEST_MISMATCH" for v in ver_wrong_cand["violations"])

    # 5. Unindexed payload file -> UNINDEXED_PAYLOAD_FILE
    stray_mpd = pack_dir / "attempts" / aid / "unindexed_teapot.mpd"
    stray_mpd.write_text("0 FILE stray.ldr\n0 NOFILE\n", encoding="utf-8")
    ver_stray = verify_run_directory(pack_dir)
    assert ver_stray["passed"] is False
    assert any(v["code"] == "UNINDEXED_PAYLOAD_FILE" for v in ver_stray["violations"])
    stray_mpd.unlink()

    # 6. Single modified byte (`+1` trailing newline on indexed MPD) -> ARTIFACT_BYTE_LENGTH_MISMATCH + ARTIFACT_RAW_SHA256_MISMATCH
    mpd_pack = tmp_path / "mpd_byte_pack"
    aid_m, _ = _make_valid_v2_login_only_pack(mpd_pack)
    att_m_dir = mpd_pack / "attempts" / aid_m
    mpd_p = att_m_dir / "saved_model.mpd"
    mpd_bytes = b"0 FILE model.ldr\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
    mpd_p.write_bytes(mpd_bytes)
    man_path = att_m_dir / "artifact_manifest.json"
    man_obj = json.loads(man_path.read_text(encoding="utf-8"))
    man_obj["artifacts"].append(
        ArtifactManifestEntry(
            attempt_id=aid_m,
            role="saved_mpd_test",
            rel_path=mpd_p.relative_to(mpd_pack).as_posix(),
            bytes=len(mpd_bytes),
            raw_sha256=sha256_bytes(mpd_bytes),
            canonical_mpd_sha256=canonical_mpd_sha256_from_bytes(mpd_bytes),
            producing_step="save",
            media_type="text/plain",
        ).to_dict()
    )
    man_path.write_text(json.dumps(man_obj, indent=2), encoding="utf-8")
    assert verify_run_directory(mpd_pack)["passed"] is True

    # Append a single trailing newline (`+1` byte): canonical_mpd_sha256 stays identical, raw_sha256 & bytes fail!
    mpd_p.write_bytes(mpd_bytes + b"\n")
    assert canonical_mpd_sha256_from_bytes(mpd_p.read_bytes()) == canonical_mpd_sha256_from_bytes(mpd_bytes)
    ver_newline = verify_run_directory(mpd_pack)
    assert ver_newline["passed"] is False
    nl_codes = {v["code"] for v in ver_newline["violations"]}
    assert "ARTIFACT_BYTE_LENGTH_MISMATCH" in nl_codes
    assert "ARTIFACT_RAW_SHA256_MISMATCH" in nl_codes

    # 7. Absent required file & missing mandatory role
    (att_m_dir / "01_modal.png").unlink()
    ver_missing = verify_run_directory(mpd_pack)
    assert any(v["code"] == "MISSING_ARTIFACT_FILE" for v in ver_missing["violations"])
    assert any(v["code"] == "MISSING_REQUIRED_ARTIFACT_ROLE" for v in ver_missing["violations"])

    # 8. Artifact copied from another attempt (even if rehashed in manifest!) caught via PNG UATAttemptId provenance!
    copy_pack = tmp_path / "copy_pack"
    aid_c, _ = _make_valid_v2_login_only_pack(copy_pack)
    att_c_dir = copy_pack / "attempts" / aid_c
    foreign_png = tmp_path / "foreign.png"
    Image.new("RGB", (32, 24), (80, 90, 100)).save(foreign_png, format="PNG")
    stamp_png_provenance(foreign_png, attempt_id="foreign-attempt-999", candidate_digest="cand-sha-v081-test", step="x")
    target_modal = att_c_dir / "01_modal.png"
    target_modal.write_bytes(foreign_png.read_bytes())
    # Even if attacker updates bytes & raw_sha256 in artifact_manifest.json, PNG provenance catches the copy!
    c_man = json.loads((att_c_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
    for ent in c_man["artifacts"]:
        if ent["role"] == "screenshot_auth_modal":
            ent["bytes"] = target_modal.stat().st_size
            ent["raw_sha256"] = sha256_bytes(target_modal.read_bytes())
    (att_c_dir / "artifact_manifest.json").write_text(json.dumps(c_man, indent=2), encoding="utf-8")
    ver_copied = verify_run_directory(copy_pack)
    assert ver_copied["passed"] is False
    assert any(v["code"] == "CROSS_ATTEMPT_ARTIFACT_COPY" for v in ver_copied["violations"])


def test_stage1_record_py_role_validation_and_blinded_scorer_ingestion_hygiene(tmp_path: Path) -> None:
    # 1. `record.py` role validation on guided `kit` attempt (requires worksheet + exported_bom_or_bundle + screenshot)
    sheet = tmp_path / "worksheet.md"
    sheet.write_text("# Observation\nCompleted.\n", encoding="utf-8")
    shot = tmp_path / "ledger.png"
    Image.new("RGB", (16, 16), (10, 20, 30)).save(shot, format="PNG")
    xml = tmp_path / "wanted.xml"
    xml.write_text("<INVENTORY></INVENTORY>\n", encoding="utf-8")

    # Missing `exported_bom_or_bundle` on `kit` PASS must fail!
    bad_rec = subprocess.run(
        [
            sys.executable,
            str(UAT_DIR / "scripts" / "record.py"),
            "manual",
            "kit",
            "PASS",
            "--target-build",
            "test-v081",
            "--environment",
            "local test",
            "--reviewer",
            "QA01",
            "--note",
            "Missing XML attachment test",
            "--evidence",
            str(sheet),
            "--evidence",
            str(shot),
        ],
        capture_output=True,
        text=True,
    )
    assert bad_rec.returncode != 0
    assert "exported_bom_or_bundle" in bad_rec.stderr

    # 2. `score_blinded_responses.py` ingestion hygiene
    spec_s = importlib.util.spec_from_file_location(
        "score_blinded_responses", REPO_ROOT / "scripts" / "score_blinded_responses.py"
    )
    assert spec_s and spec_s.loader
    mod_s = importlib.util.module_from_spec(spec_s)
    spec_s.loader.exec_module(mod_s)

    key_path = tmp_path / "answer_key.secret.json"
    key_payload = {
        "schema_version": "2.0",
        "pack_sha256": "pack-digest-abc123",
        "accepted_aircraft_hit_terms": ["airplane", "biplane"],
        "trials": {
            "S-01-aaaa": {
                "condition": "STATIC_STARTING_VIEW",
                "archetype_id": "v070_upgraded_biplane",
                "is_aircraft": True,
                "intended_category": "airplane",
            },
            "R-01-bbbb": {
                "condition": "ROTATABLE_WEBGL",
                "archetype_id": "v070_upgraded_biplane",
                "is_aircraft": True,
                "intended_category": "airplane",
            },
        },
    }
    key_path.write_text(json.dumps(key_payload), encoding="utf-8")

    valid_row = {
        "study_session_id": "SESS-01",
        "participant_id": "P101",
        "assigned_condition": "STATIC_STARTING_VIEW",
        "pack_sha256": "pack-digest-abc123",
        "response_origin": "HUMAN_PARTICIPANT",
        "trial_id": "S-01-aaaa",
        "condition": "STATIC_STARTING_VIEW",
        "verbatim_free_text": "red biplane",
        "expectation_match_1_to_5": 5,
    }
    anon_row = {**copy.deepcopy(valid_row), "participant_id": "anon", "study_session_id": "SESS-02"}
    missing_sess_row = {**copy.deepcopy(valid_row), "participant_id": "P102", "study_session_id": ""}
    wrong_pack_row = {
        **copy.deepcopy(valid_row),
        "participant_id": "P103",
        "study_session_id": "SESS-03",
        "pack_sha256": "wrong-pack-999",
    }
    dup_trial_row = copy.deepcopy(valid_row)
    cross_arm_row = {
        **copy.deepcopy(valid_row),
        "assigned_condition": "ROTATABLE_WEBGL",
        "condition": "ROTATABLE_WEBGL",
        "trial_id": "R-01-bbbb",
    }
    scripted_matrix_row = {
        "study_session_id": "SESS-UAT007",
        "participant_id": "P104",
        "assigned_condition": "ROTATABLE_WEBGL",
        "pack_sha256": "pack-digest-abc123",
        "response_origin": "SCRIPTED_HARNESS_VALIDATION",
        "trial_id": "R-01-bbbb",
        "condition": "ROTATABLE_WEBGL",
        "verbatim_free_text": "red biplane",
        "expectation_match_1_to_5": 5,
    }

    scored = mod_s.score_blinded_responses(
        key_path,
        [valid_row, anon_row, missing_sess_row, wrong_pack_row, dup_trial_row, cross_arm_row, scripted_matrix_row],
    )
    # ONLY the single clean human row (`P101`) enters `total_human_responses`; all 6 invalid/scripted rows are rejected!
    assert scored["total_human_responses"] == 1
    assert scored["rejected_row_count"] == 6
    reasons = {r["reason"] for r in scored["rejected_rows"]}
    assert {
        "ANONYMOUS_OR_MISSING_PARTICIPANT_ID",
        "MISSING_STUDY_SESSION_ID",
        "PACK_SHA256_MISMATCH",
        "DUPLICATE_PARTICIPANT_OR_SESSION_TRIAL",
        "CROSS_ARM_CONTAMINATION",
        "NON_HUMAN_OR_SYNTHETIC_RESPONSE_EXCLUDED",
    } == reasons


def test_stage1_wrong_file_fixture_rejected_under_both_normal_and_optimized_python_dash_O(tmp_path: Path) -> None:
    # Direct check in current process
    rec = AssertionRecorder(fail_fast=True)
    with pytest.raises(UATAssertionFailureError):
        rec.check_eq("saved_mpd_sha256", "wrong_5pc_starter_sha", "expected_87pc_airplane_sha")

    # Subprocess probe under both normal Python and `python -O` (`__debug__ == False`)!
    probe_code = (
        "import sys; sys.path.insert(0, 'UAT'); "
        "from uat_harness.assertions import AssertionRecorder, UATAssertionFailureError; "
        "r = AssertionRecorder(fail_fast=False); "
        "r.check_eq('wrong_file_sha256', 'starter_5pc_hash', 'airplane_87pc_hash'); "
        "sys.exit(0 if (not __debug__ and r.all_passed is False and r.failed_names == ['wrong_file_sha256']) "
        "or (__debug__ and r.all_passed is False) else 1)"
    )
    normal_proc = subprocess.run([sys.executable, "-c", probe_code], cwd=str(REPO_ROOT), capture_output=True, text=True)
    opt_proc = subprocess.run([sys.executable, "-O", "-c", probe_code], cwd=str(REPO_ROOT), capture_output=True, text=True)
    assert normal_proc.returncode == 0, normal_proc.stderr
    assert opt_proc.returncode == 0, opt_proc.stderr
