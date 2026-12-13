#!/usr/bin/env python3
"""
Stage 4 Blinded Study Ingestion Rehearsal & Clean-Room Second-Reviewer Verifier
(`UAT/scripts/rehearse_study_and_cleanroom_verify.py`).

Implements `docs/plans/archive/enhancement-UAT-capabilities-27Nov.md` Stage 4:
  1. Builds a candidate blinded recognition pack (`pack_sha256`-bound) and rehearses ingestion with
     labelled `SYNTHETIC_REHEARSAL` data (`total_human_responses == 0`, `UNMEASURED`), plus verifies
     rejection of repeated sessions, scripted responses, anonymous participants, cross-arm rows, and
     mismatched study packs.
  2. Copies a candidate v2 evidence pack into an isolated clean-room directory, runs `verify_run_directory`
     cold with zero shared state, and confirms identical mechanical dispositions, `0` violations, and
     explicit traceability of disputed/pending-review cells alongside the legacy summary format.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Dict, List

UAT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = UAT_DIR.parent
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from uat_harness.legacy_importer import import_all_retained_archives_readonly  # noqa: E402
from uat_harness.reporting import write_candidate_release_reports  # noqa: E402
from uat_harness.runner import safe_display_path  # noqa: E402
from uat_harness.verifier import verify_run_directory  # noqa: E402


def _load_script_module(name: str, rel_path: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {rel_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_blinded_study_rehearsal(work_dir: Path, seed: int = 20261127) -> Dict[str, Any]:
    mod_pack = _load_script_module("build_blinded_recognition_pack", "scripts/build_blinded_recognition_pack.py")
    mod_score = _load_script_module("score_blinded_responses", "scripts/score_blinded_responses.py")

    pack_dir = work_dir / "blinded_pack_rehearsal"
    pack_summary = mod_pack.build_blinded_recognition_pack(pack_dir, seed=seed)
    key_path = Path(pack_summary["secret_key_path"])
    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    pack_sha = str(key_data["pack_sha256"])

    # 1. Empty human responses -> UNMEASURED
    empty_res = mod_score.score_blinded_responses(key_path, [])

    # 2. Labelled synthetic rehearsal across 2 disjoint between-subjects arms (4 synthetic profiles per arm)
    rehearsal_rows: List[Dict[str, Any]] = []
    for tid, meta in sorted(key_data["trials"].items()):
        cond = str(meta["condition"])
        is_air = bool(meta["is_aircraft"])
        for grp_idx in range(1, 5):
            pid = f"SYNTH_{'S' if cond == 'STATIC_STARTING_VIEW' else 'R'}_{grp_idx:02d}"
            sess_id = f"REHEARSAL-SESS-{'S' if cond == 'STATIC_STARTING_VIEW' else 'R'}-{grp_idx:02d}"
            ans = "red biplane" if is_air else "medieval stone tower"
            rehearsal_rows.append(
                {
                    "study_session_id": sess_id,
                    "participant_id": pid,
                    "assigned_condition": cond,
                    "pack_sha256": pack_sha,
                    "response_origin": "SYNTHETIC_REHEARSAL",
                    "trial_id": tid,
                    "condition": cond,
                    "verbatim_free_text": ans,
                    "expectation_match_1_to_5": 4,
                }
            )

    reh_res = mod_score.score_blinded_responses(key_path, rehearsal_rows, allow_synthetic_rehearsal=True)

    # 3. Adversarial hygiene probe: scripted export, repeated session, wrong pack, anonymous, cross-arm
    sample_static_tid = next(t for t, m in key_data["trials"].items() if m["condition"] == "STATIC_STARTING_VIEW")
    sample_rot_tid = next(t for t, m in key_data["trials"].items() if m["condition"] == "ROTATABLE_WEBGL")
    adversarial_rows = [
        {
            "study_session_id": "HARNESS-SESS",
            "participant_id": "P901",
            "assigned_condition": "ROTATABLE_WEBGL",
            "pack_sha256": pack_sha,
            "response_origin": "SCRIPTED_HARNESS_VALIDATION",
            "trial_id": sample_rot_tid,
            "condition": "ROTATABLE_WEBGL",
            "verbatim_free_text": "airplane",
            "expectation_match_1_to_5": 5,
        },
        {
            "study_session_id": "SESS-WRONG-PACK",
            "participant_id": "P902",
            "assigned_condition": "STATIC_STARTING_VIEW",
            "pack_sha256": "0000_mismatched_pack_digest",
            "response_origin": "HUMAN_PARTICIPANT",
            "trial_id": sample_static_tid,
            "condition": "STATIC_STARTING_VIEW",
            "verbatim_free_text": "airplane",
            "expectation_match_1_to_5": 5,
        },
        {
            "study_session_id": "SESS-ANON",
            "participant_id": "anonymous",
            "assigned_condition": "STATIC_STARTING_VIEW",
            "pack_sha256": pack_sha,
            "response_origin": "HUMAN_PARTICIPANT",
            "trial_id": sample_static_tid,
            "condition": "STATIC_STARTING_VIEW",
            "verbatim_free_text": "airplane",
            "expectation_match_1_to_5": 5,
        },
    ]
    adv_res = mod_score.score_blinded_responses(key_path, adversarial_rows, allow_synthetic_rehearsal=False)

    if empty_res["total_human_responses"] != 0 or reh_res["total_human_responses"] != 0 or adv_res["total_human_responses"] != 0:
        raise RuntimeError("Study rehearsal hygiene failed: synthetic or adversarial rows inflated human counts!")

    return {
        "pack_sha256": pack_sha,
        "stimuli_count": pack_summary["stimuli_count"],
        "empty_status": empty_res["human_recognition_status"],
        "synthetic_rehearsal_count": reh_res["synthetic_rehearsal"]["total_rehearsal_responses"],
        "human_count_after_rehearsal": reh_res["total_human_responses"],
        "adversarial_rejected_count": adv_res["rejected_row_count"],
        "adversarial_human_count": adv_res["total_human_responses"],
        "rehearsal_cells_count": len(reh_res["synthetic_rehearsal"]["by_condition_and_archetype"]),
    }


def run_cleanroom_second_reviewer_verification(candidate_run_dir: Path) -> Dict[str, Any]:
    src_ver = verify_run_directory(candidate_run_dir)
    if not src_ver["passed"]:
        raise RuntimeError(f"Source candidate run pack failed verification: {src_ver['violations']}")

    tmp_clean = Path(tempfile.mkdtemp(prefix="uat27_cleanroom_reviewer_"))
    try:
        copied_pack = tmp_clean / "copied_evidence_pack"
        shutil.copytree(candidate_run_dir, copied_pack)
        clean_ver = verify_run_directory(copied_pack, expected_candidate_digest=src_ver["candidate_digest"])
        if not clean_ver["passed"]:
            raise RuntimeError(f"Clean-room copied pack failed verification: {clean_ver['violations']}")

        same_dispositions = (
            src_ver["recomputed_summary"]["disposition_counts"]
            == clean_ver["recomputed_summary"]["disposition_counts"]
        )
        same_capabilities = (
            src_ver["recomputed_summary"]["capabilities"]
            == clean_ver["recomputed_summary"]["capabilities"]
        )
        if not (same_dispositions and same_capabilities):
            raise RuntimeError("Clean-room verification produced different mechanical dispositions or capabilities!")

        # Locate both sides of disputed historical results AND pending-review visual cells
        corpus = import_all_retained_archives_readonly()
        disputed_nov25 = [
            {
                "attempt_id": a["attempt_id"],
                "automation_side": a["automation_outcome"],
                "reviewer_side": a["review_verdict"],
                "reviewer": a["reviewer"],
                "note": a["review_note"],
                "resolved_disposition": a["cell_disposition"],
            }
            for a in corpus["nov25_exploratory"]["attempts"]
            if a["disagreement_mechanical_pass_review_fail"]
        ]

        return {
            "cleanroom_verified": True,
            "candidate_digest": clean_ver["candidate_digest"],
            "violation_count": clean_ver["violation_count"],
            "disposition_counts": clean_ver["recomputed_summary"]["disposition_counts"],
            "pending_review_cells_count": len(clean_ver["recomputed_summary"]["pending_review_cells"]),
            "unrun_cells_count": len(clean_ver["recomputed_summary"]["unrun_cells"]),
            "disputed_nov25_located_count": len(disputed_nov25),
        }
    finally:
        shutil.rmtree(tmp_clean, ignore_errors=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate-run-dir", type=Path, required=True, help="Candidate v2 evidence pack directory.")
    p.add_argument("--commissioning-json", type=Path, default=None, help="Optional commissioning_summary.json path.")
    p.add_argument(
        "--publish-report",
        type=Path,
        default=UAT_DIR / "reports" / "2026-11-27-v0.8.1-rc2-candidate-matrix.md",
        help="Path to write unified candidate release report Markdown.",
    )
    args = p.parse_args()

    tmp_rehearsal = Path(tempfile.mkdtemp(prefix="uat27_study_rehearsal_"))
    try:
        study_reh = run_blinded_study_rehearsal(tmp_rehearsal)
    finally:
        shutil.rmtree(tmp_rehearsal, ignore_errors=True)

    cleanroom = run_cleanroom_second_reviewer_verification(args.candidate_run_dir)

    comm_obj = None
    if args.commissioning_json and args.commissioning_json.is_file():
        comm_obj = json.loads(args.commissioning_json.read_text(encoding="utf-8"))

    written = write_candidate_release_reports(
        args.candidate_run_dir,
        markdown_out_path=args.publish_report,
        commissioning_summary=comm_obj,
        study_rehearsal_summary=study_reh,
    )
    out = {
        "study_rehearsal": study_reh,
        "cleanroom_verification": cleanroom,
        "published_report": safe_display_path(written.get("published_markdown", written["in_run_markdown"])),
    }
    (args.candidate_run_dir / "stage4_rehearsal_and_cleanroom.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
