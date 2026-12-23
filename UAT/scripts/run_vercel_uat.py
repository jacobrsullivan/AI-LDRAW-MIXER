#!/usr/bin/env python3
"""
Vercel Deployment UAT Qualification Runner (`UAT/scripts/run_vercel_uat.py`).

Executes the `--profile vercel` Playwright UAT matrix across Chromium and Firefox (`1440x900` & `768x900`)
against a Vercel Preview or Production URL (or a local `--spawn-local-demo` rehearsal server), runs
`verify_run_directory` offline fail-closed across every artifact and embedded PNG provenance tag, and
writes `vercel_uat_report.md` inside the evidence pack directory.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
from typing import List, Optional

UAT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = UAT_DIR.parent
for extra_p in (UAT_DIR, REPO_ROOT / "src", REPO_ROOT / "vendor"):
    if str(extra_p) not in sys.path:
        sys.path.insert(0, str(extra_p))

from uat_harness.assertions import refuse_optimized_python_if_enabled  # noqa: E402
from uat_harness.catalogue import V2_CATALOGUE_PATH  # noqa: E402
from uat_harness.matrix_executor import run_uat_matrix  # noqa: E402
from uat_harness.runner import IsolatedStudioService, build_target_extra_headers  # noqa: E402
from uat_harness.verifier import verify_run_directory  # noqa: E402


def _write_markdown_report(run_dir: Path, summary: dict, verification: dict, target_url: str) -> Path:
    lines: List[str] = [
        "# Vercel Deployment UAT Qualification Report",
        "",
        f"- **Generated (UTC):** `{datetime.now(timezone.utc).isoformat()}`",
        f"- **Target URL:** `{target_url}`",
        f"- **Target Build:** `{summary.get('target_build')}`",
        f"- **Candidate Digest:** `{summary.get('candidate_digest')}`",
        f"- **Browsers Exercised:** `{', '.join(summary.get('browsers_exercised') or [])}`",
        f"- **Viewports Exercised:** `{', '.join(summary.get('viewports_exercised') or [])}`",
        f"- **Planned Cells:** `{summary.get('planned_cell_count')}` (`dispositions = {summary.get('disposition_counts')}`)",
        f"- **Offline Verifier Passed:** `{verification.get('passed')}` (`violations = {verification.get('violation_count')}`)",
        f"- **Vercel Qualification Status:** `{verification['recomputed_summary']['capabilities'].get('vercel_deployment_qualification_status')}`",
        f"- **External Hosted Origin Status:** `{verification['recomputed_summary']['capabilities'].get('external_hosted_origin_status')}`",
        "",
        "## Cell Execution Matrix",
        "",
        "| Scenario ID | Browser | Viewport | Outcome | Disposition | Observed Summary |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    rows = summary.get("attempts") or []
    if rows:
        for row in rows:
            obs = str(row.get("observed") or "").replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| `{row.get('scenario_id')}` | `{row.get('browser_family')}` | `{row.get('viewport')}` | "
                f"`{row.get('status')}` | `{row.get('cell_disposition')}` | {obs} |"
            )
    else:
        for cr in verification.get("cell_results") or []:
            ep = cr.get("environment_proof") or {}
            lines.append(
                f"| `{cr.get('scenario_id')}` | `{ep.get('browser_family')}` | `{ep.get('viewport')}` | "
                f"`{cr.get('automation_outcome')}` | `{cr.get('cell_disposition')}` |  |"
            )
    report_path = run_dir / "vercel_uat_report.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def main(argv: Optional[List[str]] = None) -> int:
    refuse_optimized_python_if_enabled()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="https://ai-ldraw-mixer.vercel.app",
        help="Vercel Preview or Production HTTPS URL (ignored when --spawn-local-demo is passed).",
    )
    parser.add_argument(
        "--target-build",
        default=f"vercel-{datetime.now(timezone.utc):%Y%m%d}",
        help="Deployment ID or build label (e.g. dpl_FuFku8bHFA8jGD7QVvJg8UCW2vCx).",
    )
    parser.add_argument(
        "--browsers",
        nargs="+",
        default=["chromium", "firefox"],
        choices=["chromium", "firefox"],
        help="Playwright browser engines to run.",
    )
    parser.add_argument(
        "--widths",
        nargs="+",
        type=int,
        default=[1440, 768],
        choices=[1440, 768],
        help="Viewport widths (px, height=900).",
    )
    parser.add_argument(
        "--subset",
        nargs="+",
        default=None,
        help="Optional subset of vercel.* scenario IDs to execute.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output evidence directory (defaults to UAT/runs/<UTC>-vercel-matrix).",
    )
    parser.add_argument(
        "--inter-cell-cooldown-s",
        type=float,
        default=1.5,
        help="Cooldown seconds between cells to pace Fluid Compute demo rate limits.",
    )
    parser.add_argument(
        "--spawn-local-demo",
        action="store_true",
        help="Spawn an isolated local public_demo=True Studio server to rehearse the Vercel suite offline.",
    )
    args = parser.parse_args(argv)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.output_dir or (UAT_DIR / "runs" / f"{stamp}-vercel-qualification")
    extra_headers = build_target_extra_headers()

    local_srv: Optional[IsolatedStudioService] = None
    tmp_root: Optional[Path] = None
    target_url = args.url
    try:
        if args.spawn_local_demo:
            tmp_root = Path(tempfile.mkdtemp(prefix="mixer_vercel_uat_local_"))
            local_srv = IsolatedStudioService(data_dir=tmp_root / "demo_data", public_demo=True)
            local_srv.start()
            target_url = local_srv.base_url

        summary = run_uat_matrix(
            target_build=args.target_build,
            browsers=args.browsers,
            widths=args.widths,
            url=target_url,
            auth_url=None,
            auth_token="unused-public-demo",
            output_dir=out_dir,
            profile="vercel",
            subset_ids=args.subset,
            per_cell_disposable_service=False,
            catalogue_path=V2_CATALOGUE_PATH,
            extra_http_headers=extra_headers,
            inter_cell_cooldown_s=args.inter_cell_cooldown_s,
        )
        eff_dir = Path(summary["effective_run_dir"])
        verification = verify_run_directory(
            eff_dir,
            catalogue=None,
            include_cell_results=True,
            require_all_planned_satisfied=(args.subset is None),
        )
        report_p = _write_markdown_report(eff_dir, summary, verification, target_url)
        print(f"Evidence directory: {eff_dir}")
        print(f"Markdown report:    {report_p}")
        print(f"Dispositions:       {summary['disposition_counts']}")
        print(f"Verifier passed:    {verification['passed']} (violations={verification['violation_count']})")
        if not verification["passed"] or not summary.get("all_automated_attempts_passed"):
            for v in verification.get("violations") or []:
                print(f"  VIOLATION [{v.get('code')}]: {v.get('message')}", file=sys.stderr)
            return 1
        return 0
    finally:
        if local_srv is not None:
            local_srv.stop()


if __name__ == "__main__":
    raise SystemExit(main())
