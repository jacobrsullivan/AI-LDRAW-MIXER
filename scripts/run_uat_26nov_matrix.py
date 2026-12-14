#!/usr/bin/env python3
"""
Reproducible Cross-Browser Candidate UAT Sign-Off Matrix Runner (`scripts/run_uat_26nov_matrix.py`).

Backed by `UAT/uat_harness/matrix_executor.py` (`27 Nov UAT Capability Enhancement`):
  - Freezes the expected cell ledger BEFORE launching any browser (`planned_ledger.json`).
  - Rejects unknown `--subset` IDs (`UnknownUATIdentifierError`) and refuses `python -O` on CLI while
    using optimization-safe `AssertionRecorder` checks throughout `uat_harness`.
  - Allocates an exclusive output directory (creating a linked rerun directory if `--output-dir` already
    contains prior artifacts) and sets BOTH `AI_LDRAW_MIXER_DATA_DIR` and `MIXER_DATA_DIR` on local spawns.
  - Derives every capability flag (`chromium_browser_download_and_save_verified`, `login_pre_auth_zero_leak_verified`,
    etc.) strictly from its required scenarios, assertions, and evidence methods.
  - Emits both `run_summary.v2.json` + per-attempt `artifact_manifest.json` AND backward-compatible
    `uat_26nov_matrix_summary.json` (preserving the `tests/e2e/test_z5_uat_26nov_signoff.py` 7-case smoke interface).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from uat_harness.matrix_executor import run_uat_matrix  # noqa: E402
from uat_harness.reporting import write_candidate_release_reports  # noqa: E402


def run_matrix(
    *,
    target_build: str,
    browsers: Sequence[str],
    widths: Sequence[int],
    url: Optional[str],
    auth_url: Optional[str],
    auth_token: str,
    output_dir: Path,
    subset_ids: Optional[Sequence[str]] = None,
    profile: str = "candidate",
    include_out_of_band_release_cells: bool = False,
    include_advisory_vlm_cells: bool = False,
    allow_mixed_origins: bool = False,
    enforce_no_optimize_flag: bool = False,
    catalogue_path: Optional[Path] = None,
    aircraft_prompt: str = "airplane",
) -> Dict[str, Any]:
    return run_uat_matrix(
        target_build=target_build,
        browsers=browsers,
        widths=widths,
        url=url,
        auth_url=auth_url,
        auth_token=auth_token,
        output_dir=output_dir,
        profile=profile,
        subset_ids=subset_ids,
        include_out_of_band_release_cells=include_out_of_band_release_cells,
        include_advisory_vlm_cells=include_advisory_vlm_cells,
        allow_mixed_origins=allow_mixed_origins,
        enforce_no_optimize_flag=enforce_no_optimize_flag,
        catalogue_path=catalogue_path,
        aircraft_prompt=aircraft_prompt,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible Chromium+Firefox UAT sign-off matrix.")
    parser.add_argument("--target-build", default="v0.8.1-rc2", help="Candidate build tag.")
    parser.add_argument(
        "--profile",
        choices=["pr", "candidate", "all_release"],
        default="candidate",
        help="Execution profile from UAT/catalogue/scenarios.v1.json.",
    )
    parser.add_argument("--browsers", nargs="+", choices=["chromium", "firefox"], default=["chromium", "firefox"])
    parser.add_argument("--widths", nargs="+", type=int, choices=[1440, 768], default=[1440, 768])
    parser.add_argument("--url", default=None, help="Optional running Studio URL (spawns packaged serve if omitted).")
    parser.add_argument("--auth-url", default=None, help="Optional running auth-enabled Studio URL.")
    parser.add_argument("--auth-token", default="uat-v081-secret-token")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=UAT_DIR / "runs" / "matrix-v081-candidate",
        help="Exclusive directory for retained screenshots, downloaded files, and v2 + legacy JSON ledgers.",
    )
    parser.add_argument("--subset", nargs="*", default=None, help="Optional subset of UAT IDs or scenario IDs.")
    parser.add_argument(
        "--include-out-of-band-cells",
        action="store_true",
        help="Include installed/deployed/moderated cells explicitly as NOT_RUN in the planned ledger.",
    )
    parser.add_argument(
        "--include-advisory-vlm-cells",
        action="store_true",
        help="Emit separate LOCAL_MLX_VLM_CRITIQUE advisory cells without changing 76/76 OFFLINE_DETERMINISTIC counts.",
    )
    parser.add_argument(
        "--catalogue",
        type=Path,
        default=None,
        help="Optional scenario catalogue JSON path (e.g. UAT/catalogue/scenarios.v2.json).",
    )
    parser.add_argument(
        "--aircraft-prompt",
        default="airplane",
        help="Aircraft prompt exercised by airplane.generate-bundle-reopen (default: 'airplane').",
    )
    parser.add_argument(
        "--report-markdown",
        type=Path,
        default=None,
        help="Optional path to write the generated unified Markdown candidate report.",
    )
    args = parser.parse_args()

    summary = run_matrix(
        target_build=args.target_build,
        browsers=args.browsers,
        widths=args.widths,
        url=args.url,
        auth_url=args.auth_url,
        auth_token=args.auth_token,
        output_dir=args.output_dir,
        subset_ids=args.subset,
        profile=args.profile,
        include_out_of_band_release_cells=args.include_out_of_band_cells,
        include_advisory_vlm_cells=args.include_advisory_vlm_cells,
        enforce_no_optimize_flag=True,
        catalogue_path=args.catalogue,
        aircraft_prompt=args.aircraft_prompt,
    )
    eff_dir = Path(summary["effective_run_dir"])
    write_candidate_release_reports(eff_dir, markdown_out_path=args.report_markdown)
    counts = summary["disposition_counts"]
    print(
        json.dumps(
            {
                "target_build": summary["target_build"],
                "candidate_digest": summary["candidate_digest"],
                "effective_run_dir": summary.get("display_run_dir", summary["effective_run_dir"]),
                "planned_cell_count": summary["planned_cell_count"],
                "executed_attempt_count": summary["executed_attempt_count"],
                "disposition_counts": counts,
                "all_automated_attempts_passed": summary["all_automated_attempts_passed"],
                "all_planned_cells_satisfied": summary["all_planned_cells_satisfied"],
                "separate_target_coverage_status": summary["separate_target_coverage_status"],
            },
            indent=2,
        )
    )
    if args.include_out_of_band_cells:
        no_failures_or_blocks = (
            counts.get("FAIL", 0) == 0
            and counts.get("BLOCKED", 0) == 0
            and counts.get("INCOMPLETE", 0) == 0
            and summary["executed_attempt_count"] > 0
        )
        return 0 if no_failures_or_blocks else 1
    return 0 if summary["all_automated_attempts_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
