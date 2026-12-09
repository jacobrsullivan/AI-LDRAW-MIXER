"""
Gate Z5 Live Browser E2E Sign-Off Regression Suite (`tests/e2e/test_z5_uat_26nov_signoff.py`).

Exercises critical `UAT-001`–`UAT-012` browser sign-off journeys against live packaged
`ai-ldraw-mixer serve` and `ai-ldraw-mixer serve --auth-token` subprocesses inside `pytest tests/e2e`:
  - `UAT-010` & `UAT-003`: Wrong-file Save blockers (independent SHA-256 byte checks + fresh-context reopen),
  - `UAT-011`: F5 refresh preserving filename & `*` dirty guard + cancel Open -> Save edit,
  - `UAT-012` & `UAT-006`: Zero pre-login `/api/parts/*` or `/api/session/*` requests + post-login & offline-reconnect 3D draw,
  - `UAT-007`: Offline 3D `.dat` WebGL blinded study viewer (`WEBGL_DEPTH_TEST`, occluded-feature orbit reveal, Stage 1/2 lock).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_matrix_runner():
    script_path = REPO_ROOT / "scripts" / "run_uat_26nov_matrix.py"
    spec = importlib.util.spec_from_file_location("run_uat_26nov_matrix", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_uat_26nov_matrix"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_z5_live_browser_uat_critical_save_auth_reconnect_and_blinded_webgl_gates(tmp_path: Path) -> None:
    runner = _load_matrix_runner()
    summary = runner.run_matrix(
        target_build="v0.8.1-pytest-e2e",
        browsers=["chromium"],
        widths=[1440],
        url=None,
        auth_url=None,
        auth_token="pytest-z5-token",
        output_dir=tmp_path / "z5_e2e_evidence",
        subset_ids=["UAT-013", "UAT-010", "UAT-003", "UAT-011", "UAT-012", "UAT-006", "UAT-007"],
    )
    assert summary["all_automated_attempts_passed"] is True
    assert summary["total_attempts"] == 7
    assert summary["human_recognition_status"] == "UNMEASURED"
    by_id = {r["uat_id"]: r for r in summary["attempts"]}
    assert (
        by_id["UAT-013"]["byte_check_sha256"]["doc_a_copy_sha256"]
        == by_id["UAT-013"]["byte_check_sha256"]["expected_airplane_87_sha256"]
    )
    assert (
        by_id["UAT-013"]["byte_check_sha256"]["doc_b_saved_sha256"]
        == by_id["UAT-013"]["byte_check_sha256"]["expected_restart_94_sha256"]
    )
    assert (
        by_id["UAT-010"]["byte_check_sha256"]["saved_after_rejected_open_sha256"]
        == by_id["UAT-010"]["byte_check_sha256"]["expected_stamped_airplane_sha256"]
    )
    assert (
        by_id["UAT-003"]["byte_check_sha256"]["saved_resave_sha256"]
        == by_id["UAT-003"]["byte_check_sha256"]["expected_airplane_87_sha256"]
    )


def test_missing_starter_barrier_retains_live_failure_evidence(tmp_path, monkeypatch) -> None:
    runner = _load_matrix_runner()
    from uat_harness.journeys import p0_document_persistence as documents

    original_context = documents.new_download_context

    def suppress_starter_sync(browser, width):
        context = original_context(browser, width)
        context.route("**/api/session/*/sync", lambda route: route.fulfill(status=503, body="unavailable"))
        return context

    monkeypatch.setattr(documents, "new_download_context", suppress_starter_sync)
    directory = tmp_path / "no-starter-trigger"
    summary = runner.run_matrix(target_build="negative-control", browsers=["chromium"], widths=[1440],
                                url=None, auth_url=None, auth_token="local-test",
                                output_dir=directory, subset_ids=["UAT-003"])
    assert summary["disposition_counts"]["FAIL"] == 1
    result = json.loads(next(directory.glob("attempts/*/result.json")).read_text())
    assert not any(a["passed"] and a["name"] == "event_barrier_observed_open_before_starter_sync_release"
                   for a in result["assertions"])
    artifacts = {entry["role"]: directory / entry["rel_path"] for entry in result["artifact_manifest"]}
    assert artifacts["screenshot_failure_untouched"].is_file()
    assert artifacts["service_log_tail"].is_file()
    assert result["transition_proof"]["four_clocks"]["clock-state-session-sync"]


def test_firefox_retains_last_page_for_a_failure_after_browser_actions(tmp_path, monkeypatch) -> None:
    runner = _load_matrix_runner()
    from uat_harness.assertions import AssertionRecorder

    original_check = AssertionRecorder.check_eq

    def reject_final_auth_check(self, name, observed, expected, **kwargs):
        if name == "zero_protected_requests_prior_to_confirmed_auth_session":
            observed = ["injected failure after browser actions"]
        return original_check(self, name, observed, expected, **kwargs)

    monkeypatch.setattr(AssertionRecorder, "check_eq", reject_final_auth_check)
    directory = tmp_path / "late-firefox-failure"
    summary = runner.run_matrix(target_build="negative-control", browsers=["firefox"], widths=[768],
                                url=None, auth_url=None, auth_token="local-test",
                                output_dir=directory, subset_ids=["UAT-012"])
    assert summary["disposition_counts"]["FAIL"] == 1
    result = json.loads(next(directory.glob("attempts/*/result.json")).read_text())
    assert any(a["name"] == "zero_protected_requests_prior_to_confirmed_auth_session" and not a["passed"]
               for a in result["assertions"])
    artifacts = {entry["role"]: directory / entry["rel_path"] for entry in result["artifact_manifest"]}
    assert artifacts["screenshot_failure_untouched"].is_file()
    assert artifacts["service_log_tail"].is_file()
    assert result["transition_proof"]["four_clocks"]["clock-state-session-sync"]
