"""
Stage 3 & Stage 4 Exit Gate Suite (`tests/remediation/test_uat27_stage3_and_stage4_gates.py`).

Verifies the live `27 Nov` Stage 3 & Stage 4 deliverables (`docs/plans/archive/enhancement-UAT-capabilities-27Nov.md`):
  1. Zero Python `assert` statements (`ast.Assert`) anywhere in `UAT/uat_harness/` (`100%` `AssertionRecorder`).
  2. Operator worksheets (`UAT/templates/native_picker_worksheet.md` and `UAT/templates/deployed_origin_checklist.md`)
     and versioned catalogue (`UAT/catalogue/scenarios.v1.json`) cover all 23 scenario variants across `pr`,
     `candidate`, `installed`, `deployed`, and `moderated` profiles.
  3. Retained Stage 3 `10x` critical race commissioning summary (`80 / 80` passes across Chromium & Firefox,
     `0` contradictory outcomes, `6 / 6` seeded bad-oracle faults detected).
  4. Retained Stage 4 candidate `v0.8.1-rc2` dual-report evidence pack (`UAT/evidence/2026-11-27-v0.8.1-rc2-v2/`
     and `UAT/reports/2026-11-27-v0.8.1-rc2-candidate-matrix.md`):
     - `80` planned release cells (`76` executed across Chromium+Firefox × 1440+768 + `4` explicit `NOT_RUN`
       `installed` / `deployed` / `moderated` cells),
     - visual cells (`open.pinned-87-and-fit`, `airplane.generate-bundle-reopen`,
       `reference.teapot-paired-and-second-silhouette`, `recognition.stimulus-chirality-and-pack-hygiene`)
       held honestly in `PENDING_REVIEW` (`all_planned_cells_satisfied == False`,
       `all_automated_attempts_passed == False` because `4` out-of-band cells remain `NOT_RUN`),
     - `0` offline verifier violations (`verify_run_directory` passes both in-place and when copied to a
       clean temporary directory, reproducing identical mechanical dispositions!),
     - blinded study rehearsal keeps `total_human_responses == 0` (`human_recognition_status == "UNMEASURED"`).
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import shutil
import sys
from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.schema import (  # noqa: E402
    ArtifactManifestEntry,
    build_planned_cells,
    compute_cell_disposition,
    sha256_bytes,
)
from uat_harness.verifier import stamp_png_provenance, verify_run_directory  # noqa: E402


def _resolve_rc2_v2_archive_dir() -> Path:
    env_dir = os.environ.get("UAT_EVIDENCE_ARCHIVE_DIR", "").strip()
    if env_dir:
        cand = Path(env_dir).expanduser().resolve() / "2026-11-27-v0.8.1-rc2-v2"
        if cand.is_dir():
            return cand
    return UAT_DIR / "evidence" / "2026-11-27-v0.8.1-rc2-v2"


def _synthesize_minimal_candidate_pack(
    pack_dir: Path,
    candidate: str = f"v0.8.1-kernel5.4.1-ui112233445566-backend{'a' * 64}",
) -> Path:
    """Build a lightweight 2-attempt v2 candidate pack in `pack_dir` when 138 MB `UAT/evidence/` is externalized."""
    backend_sha = "a" * 64
    cat = load_scenario_catalogue()
    planned = build_planned_cells(
        candidate_digest=candidate,
        profile="candidate",
        browsers=["chromium", "firefox"],
        widths=[1440, 768],
        include_out_of_band_release_cells=True,
        catalogue=cat,
    )
    pack_dir.mkdir(parents=True, exist_ok=True)

    # Populate 1 non-visual PASS cell + 1 visual PENDING_REVIEW (`open.pinned-87-and-fit`) cell
    auth_cell = next(c for c in planned if c.cell_key.scenario_id == "recovery.auth-valid-and-invalid-first")
    open_cell = next(c for c in planned if c.cell_key.scenario_id == "open.pinned-87-and-fit")

    for idx, (cell, aid) in enumerate(
        (
            (auth_cell, "20261127T050000Z-chromium-1440-auth-111111"),
            (open_cell, "20261127T050100Z-chromium-1440-open-pinned-87-and-fit-222222"),
        )
    ):
        spec = cat.by_id[cell.cell_key.scenario_id]
        att_dir = pack_dir / "attempts" / aid
        att_dir.mkdir(parents=True, exist_ok=True)
        manifest_entries = []
        for r_idx, role_name in enumerate(spec.mandatory_artifact_roles):
            is_png = "screenshot" in role_name or "png" in role_name
            fname = f"{r_idx:02d}_{role_name}.{'png' if is_png else 'txt'}"
            f_p = att_dir / fname
            if is_png:
                Image.new("RGB", (24, 24), (20 + idx * 30, 50 + r_idx * 10, 80)).save(f_p, format="PNG")
                stamp_png_provenance(f_p, attempt_id=aid, candidate_digest=candidate, step=role_name)
            else:
                f_p.write_text(f"0 FILE synth_{aid}_{r_idx}.ldr\n0 NOFILE\n", encoding="utf-8")
            raw_b = f_p.read_bytes()
            manifest_entries.append(
                ArtifactManifestEntry(
                    attempt_id=aid,
                    role=role_name,
                    rel_path=f_p.relative_to(pack_dir).as_posix(),
                    bytes=len(raw_b),
                    raw_sha256=sha256_bytes(raw_b),
                    producing_step=role_name,
                    media_type="image/png" if is_png else "text/plain",
                ).to_dict()
            )
        assertions = [
            {"name": req_a, "passed": True, "expected": True, "observed": True, "detail": ""}
            for req_a in spec.required_assertions
        ]
        rev_verdict = "PENDING_REVIEW" if spec.requires_human_review else "NOT_APPLICABLE"
        disp = compute_cell_disposition(
            automation_outcome="PASS",
            review_verdict=rev_verdict,
            requires_human_review=spec.requires_human_review,
            assertions=assertions,
            required_assertion_names=spec.required_assertions,
        )
        cell.status = disp
        cell.attempt_id = aid
        att_record = {
            "schema_version": "2.0",
            "attempt_id": aid,
            "cell_key": cell.cell_key.key_string(),
            "scenario_id": spec.scenario_id,
            "candidate_digest": candidate,
            "automation_outcome": "PASS",
            "review_verdict": rev_verdict,
            "cell_disposition": disp,
            "assertions": assertions,
            "artifact_manifest": manifest_entries,
            "environment_proof": {
                "candidate_digest": candidate,
                "backend_sha256": backend_sha,
                "identity_verified": True,
                "browser_family": "chromium",
                "browser_version": "Chromium synth",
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
        "profile": "candidate",
        "matrix_scope": {
            "os_label": "macOS",
            "browsers": ["chromium", "firefox"],
            "widths": [1440, 768],
            "include_out_of_band_release_cells": True,
        },
        "planned_cells": [pc.to_dict() for pc in planned],
    }
    (pack_dir / "planned_ledger.json").write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    return pack_dir


def test_stage3_zero_ast_asserts_catalogue_profiles_and_operator_worksheets() -> None:
    offending_files = []
    for py_file in sorted((UAT_DIR / "uat_harness").rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        if any(isinstance(node, ast.Assert) for node in ast.walk(tree)):
            offending_files.append(str(py_file))
    assert offending_files == [], f"Found bare Python assert statements in uat_harness: {offending_files}"

    cat = load_scenario_catalogue()
    assert len(cat.scenarios) == 23
    for prof in ("pr", "candidate", "installed", "deployed", "moderated"):
        assert len(cat.scenarios_for_profile(prof)) >= 1

    native_ws = (UAT_DIR / "templates" / "native_picker_worksheet.md").read_text(encoding="utf-8")
    deployed_cl = (UAT_DIR / "templates" / "deployed_origin_checklist.md").read_text(encoding="utf-8")
    assert "SHA-256 Before Action" in native_ws and "Save MPD As" in native_ws
    assert "candidate_digest" in deployed_cl and "static_ui_index_sha256" in deployed_cl


def test_stage3_and_stage4_commissioning_candidate_pack_and_cleanroom_reverification(tmp_path: Path) -> None:
    cand_dir = _resolve_rc2_v2_archive_dir()
    report_md = UAT_DIR / "reports" / "2026-11-27-v0.8.1-rc2-candidate-matrix.md"
    assert report_md.is_file(), f"Missing published candidate report at {report_md}"
    if not cand_dir.is_dir():
        pytest.skip(
            "Historical UAT binary evidence pack 2026-11-27-v0.8.1-rc2-v2 is archived outside Git "
            "(set UAT_EVIDENCE_ARCHIVE_DIR to run full-pack cleanroom replay)."
        )

    comm = json.loads((cand_dir / "commissioning_summary.json").read_text(encoding="utf-8"))
    assert comm["commissioning_gate_passed"] is True
    assert comm["repetitions_per_engine"] == 10
    assert comm["total_race_executions"] == 80
    assert comm["total_passes"] == 80
    assert comm["contradictory_outcomes_count"] == 0
    assert comm["seeded_faults_detected"] == comm["seeded_faults_total"] == 6

    v2_sum = json.loads((cand_dir / "run_summary.v2.json").read_text(encoding="utf-8"))
    compat_sum = json.loads((cand_dir / "uat_26nov_matrix_summary.json").read_text(encoding="utf-8"))
    stage4_rec = json.loads((cand_dir / "stage4_rehearsal_and_cleanroom.json").read_text(encoding="utf-8"))

    # 19 automated scenarios * 2 browsers * 2 widths = 76 executed cells + 4 out-of-band NOT_RUN cells = 80 planned cells
    assert v2_sum["planned_cell_count"] == 80
    counts = v2_sum["disposition_counts"]
    assert counts["FAIL"] == 0
    assert counts["BLOCKED"] == 0
    assert counts["INCOMPLETE"] == 0
    assert counts["NOT_RUN"] == 4
    assert counts["PENDING_REVIEW"] == 16  # 4 human-visual scenarios * 2 browsers * 2 widths
    assert counts["PASS"] == 60            # 15 non-visual scenarios * 2 browsers * 2 widths
    assert v2_sum["all_planned_cells_satisfied"] is False

    caps = v2_sum["capabilities"]
    assert caps["login_pre_auth_zero_leak_verified"] is True
    assert caps["chromium_browser_download_and_save_verified"] is True
    assert caps["chromium_opfs_writable_handle_race_verified"] is True
    assert caps["firefox_browser_download_and_save_verified"] is True
    assert caps["native_macos_os_save_dialog_status"] == "PENDING_OPERATOR_INTERACTIVE_TARGET"
    assert caps["external_hosted_origin_status"] == "PENDING_DEPLOYED_HOST_TARGET"
    assert caps["human_recognition_status"] == "UNMEASURED"
    assert caps["physical_validation_status"] == "UNKNOWN"
    assert compat_sum["human_recognition_status"] == "UNMEASURED"

    assert stage4_rec["study_rehearsal"]["human_count_after_rehearsal"] == 0
    assert stage4_rec["study_rehearsal"]["adversarial_human_count"] == 0
    assert stage4_rec["cleanroom_verification"]["cleanroom_verified"] is True
    assert stage4_rec["cleanroom_verification"]["disputed_nov25_located_count"] == 7

    # Independent clean-directory re-verification right inside pytest!
    clean_copy = tmp_path / "clean_reviewer_copy"
    shutil.copytree(cand_dir, clean_copy)
    ver = verify_run_directory(clean_copy, expected_candidate_digest=v2_sum["candidate_digest"])
    assert ver["passed"] is True, ver["violations"]
    assert ver["recomputed_summary"]["disposition_counts"] == counts
    assert ver["recomputed_summary"]["capabilities"] == caps


def test_strict_candidate_rejects_a_truncated_export(tmp_path: Path) -> None:
    arch_source = _resolve_rc2_v2_archive_dir()
    source = arch_source if arch_source.is_dir() else _synthesize_minimal_candidate_pack(tmp_path / "synth_src")
    out_pack = tmp_path / "truncated_pack"
    out_pack.mkdir(parents=True, exist_ok=True)
    ledger = json.loads((source / "planned_ledger.json").read_text())
    only = next(cell for cell in ledger["planned_cells"] if cell["status"] == "PASS")
    ledger["planned_cells"] = [only]
    (out_pack / "planned_ledger.json").write_text(json.dumps(ledger))
    attempt = Path("attempts") / only["attempt_id"]
    shutil.copytree(source / attempt, out_pack / attempt)
    result = verify_run_directory(out_pack, require_all_planned_satisfied=True)
    assert not result["passed"]
    assert result["recomputed_summary"]["all_planned_cells_satisfied"] is False
    assert result["recomputed_summary"]["planned_cell_count"] == 80
    assert result["recomputed_summary"]["disposition_counts"]["NOT_RUN"] == 79
    assert "PROFILE_CELL_SET_MISMATCH" in {v["code"] for v in result["violations"]}

    ledger["matrix_scope"] = {"os_label": "macOS", "browsers": ["chromium"], "widths": [1440],
                              "include_out_of_band_release_cells": False}
    (out_pack / "planned_ledger.json").write_text(json.dumps(ledger))
    narrowed = verify_run_directory(out_pack, require_all_planned_satisfied=True)
    assert narrowed["recomputed_summary"]["planned_cell_count"] == 80
    assert "PROFILE_CELL_SET_MISMATCH" in {v["code"] for v in narrowed["violations"]}


def test_published_report_applies_recorded_operator_veto(tmp_path: Path) -> None:
    import subprocess
    from uat_harness.reporting import write_candidate_release_reports

    arch_source = _resolve_rc2_v2_archive_dir()
    pack = tmp_path / "candidate"
    if arch_source.is_dir():
        shutil.copytree(arch_source, pack)
    else:
        _synthesize_minimal_candidate_pack(pack)
    attempt = next((pack / "attempts").glob("*-open-pinned-87-and-fit-*"))
    subprocess.run([sys.executable, str(UAT_DIR / "scripts/record.py"), "review", str(attempt),
                    "FAIL", "--reviewer", "QA-test", "--note", "Regression control for reviewer veto"], check=True)
    report = write_candidate_release_reports(pack)["in_run_markdown"].read_text()
    assert "| `FAIL` | `1` |" in report
    row = next(line for line in report.splitlines() if attempt.name in line)
    assert "| `PASS` | `FAIL` | **`FAIL`** |" in row


def test_shim_cannot_support_a_chromium_opfs_claim() -> None:
    from uat_harness.schema import build_planned_cells, derive_capability_and_coverage_summary

    cat = load_scenario_catalogue()
    spec = cat.by_id["save.switch-document-during-write"]
    cell, = build_planned_cells(candidate_digest="test", profile="candidate", catalogue=cat,
                                scenarios_override=[spec], browsers=["chromium"], widths=[1440])
    attempt = {
        "automation_outcome": "PASS", "cell_disposition": "PASS",
        "assertions": [{"name": name, "passed": True} for name in spec.required_assertions],
        "environment_proof": {"browser_family": "chromium", "observed_picker_backend": "WRITABLE_HANDLE_SHIM"},
    }
    summary = derive_capability_and_coverage_summary([cell], {cell.cell_key.key_string(): attempt}, cat)
    assert summary["capabilities"]["chromium_opfs_writable_handle_race_verified"] is False
