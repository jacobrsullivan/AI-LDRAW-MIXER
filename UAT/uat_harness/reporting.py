"""
Unified Release Matrix & Candidate Report Generator (`UAT/uat_harness/reporting.py`).

Joins v2 candidate runs, local `UAT/runs/*`, historical archives (`25 Nov`, `rc1`, `rc2`),
race commissioning counts, and blinded study ingestion results into a single candidate-specific
Markdown + JSON release report (`docs/plans/archive/enhancement-UAT-capabilities-27Nov.md` Stage 3 & Stage 4).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .verifier import verify_run_directory
from .legacy_importer import import_all_retained_archives_readonly

HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER = "[HELD UNTIL HUMAN REVIEW RECORDED]"


def summarize_attempt_vlm_for_report(attempt: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Enforce post-verdict human-reviewer unblinding (`Issue #19b`, `App. A A.4.2`):
      - While `review_verdict == "PENDING_REVIEW"`, redacts all Pass 1 guesses, Pass 2 rubric scores,
        and defect descriptions behind `HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER`.
      - Reveals VLM outputs ONLY after an independent human `PASS` / `FAIL` / `BLOCKED` verdict is recorded
        in `observation.json` (or on cells that do not await human review).
    """
    vlm_obj = attempt.get("vlm_critique_advisory")
    if not isinstance(vlm_obj, dict):
        return None

    rev_verdict = str(attempt.get("review_verdict") or "PENDING_REVIEW")
    obs = attempt.get("observation")
    has_locked_human_verdict = rev_verdict in ("PASS", "FAIL", "BLOCKED") and (
        not isinstance(obs, dict) or bool(str(obs.get("reviewer") or "").strip())
    )
    is_pending_human = (rev_verdict == "PENDING_REVIEW") or (
        rev_verdict in ("PASS", "FAIL", "BLOCKED")
        and isinstance(obs, dict)
        and not str(obs.get("reviewer") or "").strip()
    )

    if is_pending_human or not (has_locked_human_verdict or rev_verdict == "NOT_APPLICABLE"):
        return {
            "unblinded": False,
            "review_verdict": rev_verdict,
            "vlm_status": HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER,
            "pass1_display": HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER,
            "pass2_display": HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER,
            "cited_tiles_display": HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER,
        }

    st = str(vlm_obj.get("vlm_status") or "NOT_RUN")
    if st != "MEASURED" or not vlm_obj.get("vlm_evaluated"):
        return {
            "unblinded": True,
            "review_verdict": rev_verdict,
            "vlm_status": st,
            "pass1_display": f"`{st}`",
            "pass2_display": f"`{st}`",
            "cited_tiles_display": "—",
        }

    p1 = vlm_obj.get("pass1_blinded_probe") or {}
    p2 = vlm_obj.get("pass2_defect_rubric") or {}
    top1 = str(p1.get("top1_guess") or "—")
    top3_match = p1.get("top3_semantic_match")
    match_tag = "match" if top3_match is True else ("mismatch" if top3_match is False else "unscored")

    sc = p2.get("scores") or {}
    mean_sc = p2.get("mean_rubric_score")
    axes_short = (
        f"conn={sc.get('connectivity_and_precarious_parts_1_to_5')}, "
        f"prop={sc.get('proportions_and_silhouette_1_to_5')}, "
        f"spec={sc.get('specialty_part_selection_1_to_5')}, "
        f"lmk={sc.get('landmark_placement_coherence_1_to_5')}"
    )
    tiles = ", ".join(p2.get("cited_view_tiles") or []) or "—"
    return {
        "unblinded": True,
        "review_verdict": rev_verdict,
        "vlm_status": st,
        "pass1_display": f"`{top1}` ({match_tag})",
        "pass2_display": f"`{mean_sc}` ({axes_short})",
        "cited_tiles_display": f"`{tiles}`" if tiles != "—" else "—",
    }


def render_candidate_release_report_markdown(
    *,
    run_dir: Path,
    v2_summary: Dict[str, Any],
    planned_ledger: Dict[str, Any],
    attempts: List[Dict[str, Any]],
    commissioning_summary: Optional[Dict[str, Any]] = None,
    study_rehearsal_summary: Optional[Dict[str, Any]] = None,
    include_legacy_lineage: bool = True,
) -> str:
    cand = str(v2_summary.get("candidate_digest") or planned_ledger.get("candidate_digest") or "UNKNOWN")
    selectors = planned_ledger.get("requested_selectors")
    selection = ", ".join(selectors) if selectors else "Full profile"
    counts = v2_summary.get("disposition_counts") or {}
    caps = v2_summary.get("capabilities") or {}

    sample_env = (attempts[0].get("environment_proof") if attempts else None) or {}
    app_ver = sample_env.get("app_version", "UNKNOWN")
    kern_ver = sample_env.get("kernel_version", "UNKNOWN")
    ui_sha = sample_env.get("static_ui_index_sha256", "UNKNOWN")
    harness_commit = sample_env.get("harness_commit", "UNKNOWN")

    lines: List[str] = [
        f"# Studio Candidate Qualification & Release Matrix Report (`{cand}`)",
        "",
        f"**Generated UTC**: `{v2_summary.get('generated_utc', 'UNKNOWN')}` · **Profile**: `{v2_summary.get('profile', 'candidate')}`",
        "",
        "## 1. Candidate Build & Environment Binding",
        "",
        "| Field | Observed Value |",
        "| --- | --- |",
        f"| Candidate Digest | `{cand}` |",
        f"| Backend package SHA-256 | `{sample_env.get('backend_sha256', 'UNKNOWN')}` |",
        f"| Application Version | `{app_ver}` |",
        f"| Vendored Kernel Version | `{kern_ver}` |",
        f"| Packaged `static_ui/index.html` SHA-256 | `{ui_sha}` |",
        f"| Harness Git Commit | `{harness_commit}` |",
        f"| Scenario Selection | `{selection}` |",
        f"| Planned Cells | `{v2_summary.get('planned_cell_count', 0)}` |",
        f"| Executed Attempt Directories | `{len(attempts)}` |",
        f"| All Planned Cells Satisfied (`PASS`) | `{v2_summary.get('all_planned_cells_satisfied', False)}` |",
        f"| Release Sign-Off Gate Status | `{caps.get('release_signoff_gate_status', 'OPEN')}` |",
        "",
        "## 2. Disposition Counts & Honest Scope Boundaries",
        "",
        "| Disposition | Cell Count | Meaning |",
        "| --- | --- | --- |",
        f"| `PASS` | `{counts.get('PASS', 0)}` | Required assertions, byte/manifest verification, and required human reviews all passed on this candidate |",
        f"| `PENDING_REVIEW` | `{counts.get('PENDING_REVIEW', 0)}` | Mechanical checks & artifacts passed; awaiting identified human visual/moderator sign-off |",
        f"| `FAIL` | `{counts.get('FAIL', 0)}` | Broken user outcome, failed assertion, or failed reviewer verdict |",
        f"| `BLOCKED` | `{counts.get('BLOCKED', 0)}` | Missing environment prerequisite or unavailable target/engine |",
        f"| `INCOMPLETE` | `{counts.get('INCOMPLETE', 0)}` | Interrupted mid-execution (`start.json` without finalized `result.json`) |",
        f"| `NOT_RUN` | `{counts.get('NOT_RUN', 0)}` | Planned release cell not yet executed (kept explicitly visible) |",
        "",
        "### Capability & Non-Inferable Boundary Status",
        "",
        "| Capability / Boundary | Derived Status |",
        "| --- | --- |",
        f"| Login Pre-Auth Zero Request Leak (`UAT-012`) | `{caps.get('login_pre_auth_zero_leak_verified')}` |",
        f"| Chromium Browser Download & Save Verified | `{caps.get('chromium_browser_download_and_save_verified')}` |",
        f"| Chromium OPFS Delayed Handle Race Verified (`UAT-013`) | `{caps.get('chromium_opfs_writable_handle_race_verified')}` |",
        f"| Firefox Browser Download & Save Verified | `{caps.get('firefox_browser_download_and_save_verified')}` |",
        f"| Native macOS OS File Picker (`installed`) | `{caps.get('native_macos_os_save_dialog_status')}` |",
        f"| External Deployed Hosted Origin (`deployed`) | `{caps.get('external_hosted_origin_status')}` |",
        f"| First-Time Usability Study (`moderated`) | `{caps.get('first_time_usability_status')}` |",
        f"| Blinded Human Recognition (`moderated`) | `{caps.get('human_recognition_status')}` |",
        f"| Physical Brick Build Validation | `{caps.get('physical_validation_status')}` |",
        "",
        "## 3. Planned Cell Ledger (Executions vs. Dispositions)",
        "",
        "| Scenario ID | Profile | Browser/OS | Viewport | Evidence Method | Findings | Automation | Review | Disposition | Attempt ID |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]

    att_by_ck = {str(a.get("cell_key")): a for a in attempts}
    for pc in planned_ledger.get("planned_cells") or []:
        ck = str(pc.get("cell_key"))
        kf = pc.get("key_fields") or {}
        att = att_by_ck.get(ck)
        fids = ", ".join(pc.get("related_findings") or []) or "—"
        auto_out = str(att.get("automation_outcome")) if att else "NOT_RUN"
        rev_out = str(att.get("review_verdict")) if att else ("PENDING_REVIEW" if pc.get("requires_human_review") else "NOT_APPLICABLE")
        disp = str(att.get("cell_disposition") if att else "NOT_RUN")
        aid = f"`{att['attempt_id']}`" if att and att.get("attempt_id") else "—"
        method = kf.get("evidence_method")
        if att and kf.get("scenario_id") == "save.switch-document-during-write":
            method = f"{method} (observed {att['observed_picker_backend']})"
        lines.append(
            f"| `{kf.get('scenario_id')}` | `{kf.get('target_profile')}` | `{kf.get('browser_os')}` | "
            f"`{kf.get('viewport')}` | `{method}` | {fids} | `{auto_out}` | `{rev_out}` | **`{disp}`** | {aid} |"
        )

    if commissioning_summary is not None:
        lines.extend(
            [
                "",
                "## 4. Commissioning Gate: 10× Critical Race Repetitions & Seeded Fault Oracles",
                "",
                f"- **Repetitions per critical race per engine**: `{commissioning_summary.get('repetitions_per_engine')}`",
                f"- **Total race executions**: `{commissioning_summary.get('total_race_executions')}`",
                f"- **First-pass mechanical passes**: `{commissioning_summary.get('total_passes')}`",
                f"- **Unexplained contradictory outcomes**: `{commissioning_summary.get('contradictory_outcomes_count')}`",
                f"- **Seeded bad-oracle faults detected**: `{commissioning_summary.get('seeded_faults_detected')} / {commissioning_summary.get('seeded_faults_total')}`",
                "",
                "| Scenario ID | Engine | Runs | Triggered Barrier Count | Passes | Failures | Disagreements |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in commissioning_summary.get("per_scenario_engine") or []:
            lines.append(
                f"| `{row['scenario_id']}` | `{row['browser']}` | `{row['runs']}` | `{row['barrier_triggers']}` | "
                f"`{row['passes']}` | `{row['failures']}` | `{row['disagreements']}` |"
            )

        if commissioning_summary.get("trigger_evidence_version") != 1:
            lines.extend(["", "Historical commissioning counted passes as triggers. "
                          "The event order requires a run with the remediated barrier."])

    if study_rehearsal_summary is not None:
        lines.extend(
            [
                "",
                "## 5. Blinded Recognition Ingestion Rehearsal & Hygiene Proof",
                "",
                f"- **Candidate Stimulus Pack `pack_sha256`**: `{study_rehearsal_summary.get('pack_sha256')}`",
                f"- **Empty human response status**: `{study_rehearsal_summary.get('empty_status')}` (`total_human_responses = 0`)",
                f"- **Labelled synthetic rehearsal rows processed**: `{study_rehearsal_summary.get('synthetic_rehearsal_count')}` (`total_human_responses = {study_rehearsal_summary.get('human_count_after_rehearsal')}`)",
                f"- **Adversarial invalid/duplicate/scripted rows rejected**: `{study_rehearsal_summary.get('adversarial_rejected_count')}` (`0` inflation of human denominators)",
            ]
        )

    if include_legacy_lineage:
        legacy_nov25 = Path(__file__).resolve().parents[1] / "evidence" / "2026-11-25" / "attempts.json"
        if legacy_nov25.is_file():
            corpus = import_all_retained_archives_readonly()
            nov25 = corpus["nov25_exploratory"]
            rc1 = corpus["v081_rc1_matrix"]
            rc2 = corpus["v081_rc2_matrix"]
            lines.extend(
                [
                    "",
                    "## 6. Historical Product Failure & Retest Lineage (Read-Only Preserved Archives)",
                    "",
                    "| Archive | Build / Digest | Recorded Scope | Outcome Summary |",
                    "| --- | --- | --- | --- |",
                    f"| `2026-11-25` exploratory | `{nov25['build_commit']}` | `44` attempts | `30` auto PASS, `23` review PASS, `18` review FAIL (`7` auto-PASS/review-FAIL disagreements preserved) |",
                    f"| `2026-11-26-v0.8.1-rc1` + independent review | `{rc1['target_build']}` (`UNKNOWN` digest) | `48` finding cells | `48` automated passes; independent review discovered `UAT-013` cross-doc `Save MPD As…` race |",
                    f"| `2026-11-26-v0.8.1-rc2` legacy matrix | `{rc2['target_build']}` (`UNKNOWN` digest) | `52` finding cells | `52` automated passes (`164` cited paths / `208` payload files audited; `UAT-005`/`UAT-007` visual review open) |",
                    f"| Current v2 Candidate Pack | `{cand}` | `{v2_summary.get('planned_cell_count', 0)}` planned cells | Byte-verified manifest (`0` unindexed files), explicit `PENDING_REVIEW` & `NOT_RUN` cells retained |",
                ]
            )
        else:
            lines.extend(
                [
                    "",
                    "## 6. Candidate Pack Verification Summary",
                    "",
                    "| Archive | Build / Digest | Recorded Scope | Outcome Summary |",
                    "| --- | --- | --- | --- |",
                    f"| Current v2 Candidate Pack | `{cand}` | `{v2_summary.get('planned_cell_count', 0)}` planned cells | Byte-verified manifest (`0` unindexed files), explicit `PENDING_REVIEW` & `NOT_RUN` cells retained (historical `2026-11` binary archives externalized) |",
                ]
            )

    advisory_cells = list(planned_ledger.get("advisory_vlm_cells") or [])
    vlm_rows: List[str] = []
    for att in attempts:
        vlm_sum = summarize_attempt_vlm_for_report(att)
        if vlm_sum is None:
            continue
        vlm_rows.append(
            f"| `{att.get('scenario_id', 'UNKNOWN')}` | `{att.get('attempt_id', '—')}` | "
            f"`{vlm_sum['review_verdict']}` | `{'UNBLINDED_POST_REVIEW' if vlm_sum['unblinded'] else 'HELD_BLINDED'}` | "
            f"{vlm_sum['pass1_display']} | {vlm_sum['pass2_display']} | {vlm_sum['cited_tiles_display']} |"
        )

    if advisory_cells or vlm_rows:
        lines.extend(
            [
                "",
                "## 7. Advisory Two-Pass VLM Critique & Post-Review Unblinding Ledger (`Issue #19b`)",
                "",
                f"- **Advisory `LOCAL_MLX_VLM_CRITIQUE` cells tracked separately**: `{len(advisory_cells)}` (`0` change to `{v2_summary.get('planned_cell_count', 0)}` `OFFLINE_DETERMINISTIC` planned cells)",
                "- **Human recognition denominator isolation**: `critic_origin = AUTOMATED_VLM_PROBE`; `human_recognition_status` remains `UNMEASURED` unless moderated human study cells pass.",
                f"- **Reviewer blinding guardrail**: Cells in `PENDING_REVIEW` hold VLM outputs as `{HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER}` until `observation.json` locks an identified human verdict.",
                "",
            ]
        )
        if vlm_rows:
            lines.extend(
                [
                    "| Scenario ID | Attempt ID | Human Review Verdict | Reveal State | Pass 1 Blinded Probe | Pass 2 Rubric (Mean & Axes) | Cited Defect Tiles |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                    *vlm_rows,
                ]
            )

    lines.append("")
    return "\n".join(lines)


def write_candidate_release_reports(
    run_dir: Path,
    *,
    markdown_out_path: Optional[Path] = None,
    commissioning_summary: Optional[Dict[str, Any]] = None,
    study_rehearsal_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Path]:
    run_dir = run_dir.resolve()
    planned_ledger = json.loads((run_dir / "planned_ledger.json").read_text(encoding="utf-8"))
    commissioning_file = run_dir / "commissioning_summary.json"
    if commissioning_summary is None and commissioning_file.is_file():
        commissioning_summary = json.loads(commissioning_file.read_text())
    rehearsal_file = run_dir / "stage4_rehearsal_and_cleanroom.json"
    if study_rehearsal_summary is None and rehearsal_file.is_file():
        study_rehearsal_summary = json.loads(rehearsal_file.read_text()).get("study_rehearsal")
    if commissioning_summary and commissioning_summary.get("candidate_digest") != planned_ledger["candidate_digest"]:
        raise ValueError("Commissioning results belong to a different candidate")
    verified = verify_run_directory(run_dir, include_cell_results=True, audit_cached_summaries=False)
    if not verified["passed"]:
        raise ValueError(f"Cannot publish an invalid evidence pack: {verified['violations']}")
    v2_summary = verified["recomputed_summary"] | {
        "candidate_digest": verified["candidate_digest"], "profile": planned_ledger["profile"]
    }
    attempts = verified["cell_results"]

    md_text = render_candidate_release_report_markdown(
        run_dir=run_dir,
        v2_summary=v2_summary,
        planned_ledger=planned_ledger,
        attempts=attempts,
        commissioning_summary=commissioning_summary,
        study_rehearsal_summary=study_rehearsal_summary,
    )
    in_run_md = run_dir / "candidate_release_report.md"
    in_run_md.write_text(md_text, encoding="utf-8")
    written = {"in_run_markdown": in_run_md}
    if markdown_out_path is not None:
        markdown_out_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_out_path.write_text(md_text, encoding="utf-8")
        written["published_markdown"] = markdown_out_path
    return written
