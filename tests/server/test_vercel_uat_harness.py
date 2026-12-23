"""
Vercel UAT Profile, Public-Demo Matrix Isolation, Secret Redaction & Verifier Contract Suite
(`tests/server/test_vercel_uat_harness.py`).
"""

from __future__ import annotations

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "UAT") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "UAT"))

from mixer_studio_server.app import create_studio_server_app  # noqa: E402
from uat_harness.catalogue import (  # noqa: E402
    DEFAULT_CATALOGUE_PATH,
    V2_CATALOGUE_PATH,
    load_scenario_catalogue,
)
from uat_harness.runner import (  # noqa: E402
    build_target_extra_headers,
    redact_secrets,
    validate_no_unintended_mixed_origins,
)
from uat_harness.schema import (  # noqa: E402
    VERCEL_QUALIFICATION_REQUIRED_SCENARIOS,
    build_planned_cells,
    derive_capability_and_coverage_summary,
)
from uat_harness.verifier import verify_run_directory  # noqa: E402


def test_v2_catalogue_defines_vercel_profile_while_v1_stays_frozen() -> None:
    cat_v1 = load_scenario_catalogue(DEFAULT_CATALOGUE_PATH)
    assert len(cat_v1.scenarios) == 23
    assert "vercel" not in cat_v1.profiles

    cat_v2 = load_scenario_catalogue(V2_CATALOGUE_PATH)
    assert "vercel" in cat_v2.profiles
    vercel_specs = cat_v2.scenarios_for_profile("vercel")
    assert tuple(s.scenario_id for s in vercel_specs) == VERCEL_QUALIFICATION_REQUIRED_SCENARIOS

    cells = build_planned_cells(
        candidate_digest="v0.8.1-test",
        profile="vercel",
        catalogue=cat_v2,
    )
    # 5 scenarios * 2 browsers (chromium, firefox) * 2 widths (1440, 768) = 20 cells
    assert len(cells) == 20


def test_vercel_headers_secret_redaction_and_public_demo_origin_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL_AUTOMATION_BYPASS_SECRET", "vbp_super_secret_12345")
    monkeypatch.setenv("MIXER_UAT_BYPASS_TOKEN", "uat_rate_secret_67890")

    hdrs = build_target_extra_headers()
    assert hdrs["x-vercel-protection-bypass"] == "vbp_super_secret_12345"
    assert hdrs["x-vercel-set-bypass-cookie"] == "true"
    assert hdrs["x-mixer-uat-token"] == "uat_rate_secret_67890"

    leaked = "Failed with headers vbp_super_secret_12345 and uat_rate_secret_67890"
    scrubbed = redact_secrets(leaked, [])
    assert "vbp_super_secret_12345" not in scrubbed
    assert "uat_rate_secret_67890" not in scrubbed
    assert scrubbed.count("[REDACTED_TOKEN]") == 2

    # Standard mode still forbids external --url without --auth-url
    with pytest.raises(ValueError, match="MIXED_TARGET_ORIGINS_FORBIDDEN"):
        validate_no_unintended_mixed_origins("https://ai-ldraw-mixer.vercel.app", None)

    # Public-demo target mode allows external HTTPS --url without --auth-url
    validate_no_unintended_mixed_origins(
        "https://ai-ldraw-mixer.vercel.app",
        None,
        public_demo_target=True,
    )


def test_mixer_uat_bypass_token_skips_demo_rate_limiter_except_on_explicit_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MIXER_UAT_BYPASS_TOKEN", "signed-uat-secret-token")

    app = create_studio_server_app(public_demo=True, demo_jobs_per_minute=2)
    with TestClient(app) as client:
        # Authorized UAT header bypasses the 2 req/min limit across >4 calls
        for _ in range(5):
            r = client.post(
                "/api/architect/jobs",
                json={},
                headers={"x-mixer-uat-token": "signed-uat-secret-token"},
            )
            assert r.status_code == 422

        # Explicit rate-limit test probe (`x-mixer-uat-test-ratelimit: 1`) still enforces 429!
        statuses = [
            client.post(
                "/api/architect/jobs",
                json={},
                headers={
                    "x-mixer-uat-token": "signed-uat-secret-token",
                    "x-mixer-uat-test-ratelimit": "1",
                },
            ).status_code
            for _ in range(4)
        ]
        assert 429 in statuses


def test_vercel_capability_derivation_and_tampered_summary_detection(tmp_path: Path) -> None:
    import json

    cat_v2 = load_scenario_catalogue(V2_CATALOGUE_PATH)
    cand = "v0.8.1-kernel5.4.1-ui123456789abc-backend" + ("a" * 64)
    cells = build_planned_cells(
        candidate_digest=cand,
        profile="vercel",
        browsers=["chromium"],
        widths=[1440],
        catalogue=cat_v2,
    )
    assert len(cells) == 5

    # Partial completion (only 1 of 5 scenarios) must keep vercel_deployment_qualification_status PENDING
    c0 = cells[0]
    partial_attempts = {
        c0.cell_key.key_string(): {
            "attempt_id": "att-1",
            "cell_key": c0.cell_key.key_string(),
            "scenario_id": c0.cell_key.scenario_id,
            "automation_outcome": "PASS",
            "review_verdict": "NOT_APPLICABLE",
            "cell_disposition": "PASS",
            "assertions": [{"name": n, "passed": True} for n in c0.required_assertions],
            "environment_proof": {
                "browser_family": "chromium",
                "observed_origin": "https://ai-ldraw-mixer.vercel.app",
            },
        }
    }
    part_sum = derive_capability_and_coverage_summary(cells, partial_attempts, cat_v2)
    assert part_sum["capabilities"]["vercel_deployment_qualification_status"] == "PENDING_VERCEL_PROFILE_RUN"
    assert part_sum["capabilities"]["external_hosted_origin_status"] == "PENDING_DEPLOYED_HOST_TARGET"

    # Full 5/5 completion on external https:// origin flips both capabilities to VERIFIED
    full_attempts = {}
    for idx, pc in enumerate(cells):
        full_attempts[pc.cell_key.key_string()] = {
            "attempt_id": f"att-{idx}",
            "cell_key": pc.cell_key.key_string(),
            "scenario_id": pc.cell_key.scenario_id,
            "automation_outcome": "PASS",
            "review_verdict": "NOT_APPLICABLE",
            "cell_disposition": "PASS",
            "assertions": [{"name": n, "passed": True} for n in pc.required_assertions],
            "environment_proof": {
                "browser_family": "chromium",
                "observed_origin": "https://ai-ldraw-mixer.vercel.app",
            },
        }
    full_sum = derive_capability_and_coverage_summary(cells, full_attempts, cat_v2)
    assert full_sum["capabilities"]["vercel_deployment_qualification_status"] == "VERIFIED"
    assert full_sum["capabilities"]["external_hosted_origin_status"] == "VERIFIED"

    # Verify offline verifier rejects an unsupported capability claim in run_summary.v2.json
    run_dir = tmp_path / "tampered_vercel_run"
    run_dir.mkdir(parents=True)
    (run_dir / "planned_ledger.json").write_text(
        json.dumps(
            {
                "schema_version": "2.0",
                "catalogue_version": "2.0",
                "candidate_digest": cand,
                "profile": "vercel",
                "planned_cells": [pc.to_dict() for pc in cells],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (run_dir / "run_summary.v2.json").write_text(
        json.dumps(
            {
                "schema_version": "2.0",
                "capabilities": {"vercel_deployment_qualification_status": "VERIFIED"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    ver = verify_run_directory(run_dir)
    assert ver["passed"] is False
    assert any(v["code"] == "UNSUPPORTED_CAPABILITY_CLAIM" for v in ver["violations"])
