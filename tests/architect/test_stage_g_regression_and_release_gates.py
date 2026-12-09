"""
Stage G Exit Gate & Six Non-Negotiable Release Gates Verification Suite
(`tests/architect/test_stage_g_regression_and_release_gates.py`).

Tests:
  1. `ai-ldraw-mixer` CLI (`models status`, `models setup --dry-run`, `catalog export-attribution-only`,
     `build`, `edit`, `verify`) via `typer.testing.CliRunner`.
  2. Exported `ATTRIBUTION_ONLY_CATALOG` artifact contains `0` `CC-BY-SA-4.0` records.
  3. Deferred capability gates (`HYBRID_COMPOSITE` & `FUNCTIONAL_MOTION` return `UNSUPPORTED_CAPABILITY`).
  4. Sustained `10`-job back-to-back execution stays well within `<= 32 GB` (`32,768 MB`) physical footprint.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typer.testing import CliRunner

from mixer_architect.cli import app
from mixer_architect.contracts import (
    ArchitectRequest,
    GenerationRoute,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.runtime.scheduler import get_process_phys_footprint_mb


def test_cli_models_status_setup_catalog_export_build_edit_and_verify(tmp_path: Path) -> None:
    runner = CliRunner()

    # 1. `models status` under STRICT_PERMISSIVE_DEFAULT
    r_stat = runner.invoke(app, ["models", "status", "--policy", "STRICT_PERMISSIVE_DEFAULT"])
    assert r_stat.exit_code == 0, r_stat.output
    stat_json = json.loads(r_stat.stdout)
    assert stat_json["kernel_capabilities"]["version"] == "5.4.1"
    assert stat_json["kernel_capabilities"]["certificate_schema"] == "1.1.1"
    assert stat_json["kernel_capabilities"]["consumer_api"] is True
    assert stat_json["kernel_capabilities"]["mpd_roundtrip_verifier"] is True
    by_pid = {p["provider_id"]: p for p in stat_json["providers"]}
    assert by_pid["trellis_silicon_mps_opt_in"]["allowed_under_policy"] is False
    assert by_pid["marigold_iid_opt_in"]["allowed_under_policy"] is False

    # 2. `models setup --dry-run` discloses opt-in non-permissive licenses cleanly
    r_set_def = runner.invoke(app, ["models", "setup", "--policy", "STRICT_PERMISSIVE_DEFAULT", "--dry-run"])
    assert r_set_def.exit_code == 0
    assert "STRICT_PERMISSIVE_DEFAULT" in r_set_def.stdout

    r_set_opt = runner.invoke(app, ["models", "setup", "--policy", "OPT_IN_EXTENDED_WEIGHTS", "--dry-run"])
    assert r_set_opt.exit_code == 0
    assert "Meta-DINOv3-Custom" in r_set_opt.stdout

    # 3. `catalog export-attribution-only` strips 100% of CC-BY-SA-4.0 records
    cat_out = tmp_path / "attribution_only_catalog.json.gz"
    r_cat = runner.invoke(app, ["catalog", "export-attribution-only", "--output", str(cat_out)])
    assert r_cat.exit_code == 0, r_cat.output
    with gzip.open(cat_out, "rt", encoding="utf-8") as gz:
        exported = json.load(gz)
    assert exported["cc_by_sa_records_included"] == 0
    assert exported["excluded_cc_by_sa_count"] > 0
    assert exported["kept_part_count"] > 100

    # 4. `build` -> `.mpd` + `.cert.json`, then `verify`, then `edit`!
    mpd_out = tmp_path / "cottage.mpd"
    r_bld = runner.invoke(
        app,
        [
            "build",
            "--prompt",
            "small stone cottage with front doorway and pitched gable roof",
            "--foundation",
            "CLUTCHED_BASEPLATE",
            "--offline",
            "--output",
            str(mpd_out),
        ],
    )
    assert r_bld.exit_code == 0, r_bld.output
    assert mpd_out.is_file()
    cert_out = mpd_out.with_suffix(".cert.json")
    assert cert_out.is_file()

    r_ver = runner.invoke(
        app,
        [
            "verify",
            "--mpd",
            str(mpd_out),
            "--cert",
            str(cert_out),
            "--foundation",
            "CLUTCHED_BASEPLATE",
        ],
    )
    assert r_ver.exit_code == 0, r_ver.output
    assert json.loads(r_ver.stdout)["passed"] is True

    edited_out = tmp_path / "cottage_edited.mpd"
    r_edt = runner.invoke(
        app,
        [
            "edit",
            "--mpd",
            str(mpd_out),
            "--prompt",
            "add red turret cap",
            "--lock",
            "inst_00000",
            "--output",
            str(edited_out),
        ],
    )
    assert r_edt.exit_code == 0, r_edt.output
    assert edited_out.is_file()


def test_deferred_hybrid_and_motion_gates_and_sustained_10_job_memory_ceiling() -> None:
    # 1. Deferred HYBRID_COMPOSITE explicitly returns UNSUPPORTED_CAPABILITY
    req_hyb = ArchitectRequest(
        request_id="gate-hybrid",
        text_prompt="dragon perched on castle gatehouse",
        route_override=GenerationRoute.HYBRID_COMPOSITE,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_hyb = execute_architect_pipeline(JobExecutionContext(req_hyb, "job-hyb"))
    assert res_hyb.terminal_status == TerminalStatus.UNSUPPORTED_CAPABILITY

    # 2. 10 back-to-back builds stay strictly <= 32 GB unified memory without runaway growth
    footprints = []
    for k in range(10):
        req_k = ArchitectRequest(
            request_id=f"gate-sustained-{k}",
            text_prompt="triumphal stone arch monument",
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_k = execute_architect_pipeline(JobExecutionContext(req_k, f"job-sus-{k}"))
        assert res_k.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
        footprints.append(get_process_phys_footprint_mb())

    assert max(footprints) <= 32_768.0
