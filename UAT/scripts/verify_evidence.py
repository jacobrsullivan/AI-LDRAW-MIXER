#!/usr/bin/env python3
"""
Standalone Offline UAT Evidence Verifier & Read-Only Legacy Corpus Auditor (`UAT/scripts/verify_evidence.py`).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict

UAT_DIR = Path(__file__).resolve().parents[1]
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from uat_harness.legacy_importer import import_all_retained_archives_readonly  # noqa: E402
from uat_harness.reporting import write_candidate_release_reports  # noqa: E402
from uat_harness.runner import safe_display_path  # noqa: E402
from uat_harness.verifier import verify_run_directory  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=None, help="Path to a v2 UAT run directory to verify offline.")
    parser.add_argument(
        "--expected-candidate",
        default=None,
        help="Optional expected candidate digest that every cell and artifact must match.",
    )
    parser.add_argument(
        "--require-all-satisfied",
        action="store_true",
        help="Fail with exit code 1 unless every planned cell has achieved PASS disposition.",
    )
    parser.add_argument(
        "--import-legacy-corpus",
        action="store_true",
        help="Import 25 Nov, rc1, independent-review, and rc2 archives read-only and emit unified v2 audit JSON.",
    )
    parser.add_argument("--output-json", type=Path, default=None, help="Optional path to write verification JSON.")
    parser.add_argument("--report-markdown", type=Path, help="Regenerate the candidate report using current reviews")
    args = parser.parse_args()
    if args.report_markdown and not args.run_dir:
        parser.error("--report-markdown requires --run-dir")

    if not args.run_dir and not args.import_legacy_corpus:
        parser.error("Specify --run-dir <path> and/or --import-legacy-corpus.")

    out: Dict[str, Any] = {}
    exit_code = 0

    if args.import_legacy_corpus:
        legacy = import_all_retained_archives_readonly()
        out["legacy_corpus"] = {
            "nov25_total_attempts": legacy["nov25_exploratory"]["total_attempts"],
            "nov25_automation_pass_count": legacy["nov25_exploratory"]["automation_pass_count"],
            "nov25_review_pass_count": legacy["nov25_exploratory"]["review_pass_count"],
            "nov25_review_fail_count": legacy["nov25_exploratory"]["review_fail_count"],
            "nov25_review_blocked_count": legacy["nov25_exploratory"]["review_blocked_count"],
            "nov25_disagreement_count": legacy["nov25_exploratory"]["disagreement_count"],
            "nov25_disagreement_ids": legacy["nov25_exploratory"]["automation_pass_review_fail_attempt_ids"],
            "rc1_finding_cells": legacy["v081_rc1_matrix"]["finding_cell_count"],
            "rc2_finding_cells": legacy["v081_rc2_matrix"]["finding_cell_count"],
            "rc2_cited_paths": legacy["v081_rc2_matrix"]["distinct_cited_evidence_paths"],
            "rc2_payload_files_on_disk": legacy["v081_rc2_matrix"]["payload_files_on_disk_count"],
            "rc2_unindexed_payload_files_count": legacy["v081_rc2_matrix"]["unindexed_payload_files_count"],
            "rc2_trimmed_only_mpd_sha_count": len(legacy["v081_rc2_matrix"]["trimmed_only_mpd_sha_matches"]),
            "rc2_open_release_gates": legacy["v081_rc2_matrix"]["open_release_gates"],
        }

    if args.run_dir:
        ver = verify_run_directory(
            args.run_dir,
            expected_candidate_digest=args.expected_candidate,
            require_all_planned_satisfied=args.require_all_satisfied,
        )
        ver["run_dir"] = safe_display_path(args.run_dir)
        out["run_verification"] = ver
        if args.report_markdown:
            if args.expected_candidate and ver.get("candidate_digest") != args.expected_candidate:
                parser.error("Report candidate differs from --expected-candidate")
            try:
                write_candidate_release_reports(args.run_dir, markdown_out_path=args.report_markdown)
            except ValueError as exc:
                parser.error(str(exc))
        if not ver["passed"]:
            exit_code = 1

    serialized = json.dumps(out, indent=2) + "\n"
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
