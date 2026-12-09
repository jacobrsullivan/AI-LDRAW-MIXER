#!/usr/bin/env python3
"""
Blinded Human Recognition Response Scorer (`scripts/score_blinded_responses.py`, `Phase X5.2` & `27 Nov Stage 1/4`).

Implements `airplane-assessment-22Nov.md` (§5), `usability-study-protocol.md` (§2.1–2.2), and
`enhancement-UAT-capabilities-27Nov.md` (`P1` finding #8 & `Stage 4`):
  1. Evaluates participant responses (`JSON` list or `JSONL`) against `answer_key.secret.json`.
  2. Enforces strict ingestion hygiene before any row enters human denominators:
       - Requires `study_session_id`, non-anonymous `participant_id`, `assigned_condition`,
         `pack_sha256` matching `answer_key.secret.json`, and `response_origin == "HUMAN_PARTICIPANT"`.
       - Rejects anonymous rows, unknown trial IDs, mismatched study pack digests, cross-arm contamination
         (a participant assigned to more than one viewing condition), duplicate `(participant_id, trial_id)`
         rows, duplicate `(study_session_id, trial_id)` rows, and scripted/synthetic responses
         (`SCRIPTED_HARNESS_VALIDATION`, `SYNTHETIC_REHEARSAL`) from `total_human_responses`!
  3. Supports `--rehearsal` (`allow_synthetic_rehearsal=True`) to rehearse the Clopper-Pearson & confusion
     pipeline on labelled `SYNTHETIC_REHEARSAL` rows while keeping `total_human_responses == 0` and
     `human_recognition_status == "UNMEASURED"`.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from scipy.stats import beta

VALID_CONDITIONS: Set[str] = {"STATIC_STARTING_VIEW", "ROTATABLE_WEBGL"}
FORBIDDEN_ANON_IDS: Set[str] = {"", "anon", "anonymous", "unknown", "none", "null"}


def clopper_pearson_95_ci(hits: int, total: int) -> Tuple[Optional[float], Optional[float]]:
    """Compute exact two-sided 95% Clopper-Pearson binomial confidence interval."""
    if total <= 0:
        return None, None
    alpha = 0.05
    lo = 0.0 if hits <= 0 else float(beta.ppf(alpha / 2.0, hits, total - hits + 1))
    hi = 1.0 if hits >= total else float(beta.ppf(1.0 - alpha / 2.0, hits + 1, total - hits))
    return round(lo, 4), round(hi, 4)


def normalize_free_text(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s-]+", " ", (raw or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_aircraft_hit(raw_answer: str, accepted_terms: Sequence[str]) -> bool:
    norm = normalize_free_text(raw_answer)
    if not norm:
        return False
    for term in accepted_terms:
        t_norm = normalize_free_text(term)
        if t_norm and re.search(rf"\b{re.escape(t_norm)}\b", norm):
            return True
    return False


def _load_response_rows(responses_path: Optional[Path]) -> List[Dict[str, Any]]:
    if responses_path is None or not responses_path.is_file():
        return []
    raw_txt = responses_path.read_text(encoding="utf-8").strip()
    if not raw_txt:
        return []
    if raw_txt.startswith("["):
        parsed = json.loads(raw_txt)
        return [r for r in parsed if isinstance(r, dict)]
    if raw_txt.startswith("{") and "\n" not in raw_txt:
        obj = json.loads(raw_txt)
        return [obj] if isinstance(obj, dict) else []
    rows: List[Dict[str, Any]] = []
    for ln in raw_txt.splitlines():
        s = ln.strip()
        if s:
            obj = json.loads(s)
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def _summarize_grouped_trials(
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]]
) -> Tuple[Dict[str, Any], int, int, int]:
    cell_summaries: Dict[str, Any] = {}
    total_scored = 0
    distractor_hits = 0
    distractor_total = 0

    for (cond, arch), items in sorted(grouped.items()):
        n = len(items)
        total_scored += n
        hits = sum(1 for it in items if it["aircraft_hit"])
        ci_lo, ci_hi = clopper_pearson_95_ci(hits, n)
        exp_vals = [it["expectation_match_1_to_5"] for it in items if it["expectation_match_1_to_5"] is not None]
        confusion = Counter(it["normalized_label"] for it in items)
        is_air = bool(items[0]["is_aircraft_stimulus"])
        if not is_air:
            distractor_total += n
            distractor_hits += hits

        cell_summaries[f"{cond}::{arch}"] = {
            "condition": cond,
            "archetype_id": arch,
            "is_aircraft_stimulus": is_air,
            "denominator": n,
            "aircraft_hits": hits,
            "hit_rate": round(hits / float(n), 4),
            "clopper_pearson_95_ci": [ci_lo, ci_hi],
            "mean_expectation_match_1_to_5": round(sum(exp_vals) / len(exp_vals), 3) if exp_vals else None,
            "confusion_label_counts": dict(confusion.most_common(12)),
            "verbatim_answers": [it["verbatim_free_text"] for it in items],
        }
    return cell_summaries, total_scored, distractor_hits, distractor_total


def score_blinded_responses(
    key_path: Path,
    responses_rows: Iterable[Dict[str, Any]],
    *,
    allow_synthetic_rehearsal: bool = False,
) -> Dict[str, Any]:
    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    accepted_terms = list(key_data.get("accepted_aircraft_hit_terms") or [])
    trials_map: Dict[str, Dict[str, Any]] = dict(key_data.get("trials") or {})
    expected_pack_sha = str(key_data.get("pack_sha256") or "")

    rows = list(responses_rows)
    if not rows:
        return {
            "pack_sha256": expected_pack_sha or "UNKNOWN",
            "human_recognition_status": "UNMEASURED",
            "total_human_responses": 0,
            "rejected_row_count": 0,
            "rejected_rows": [],
            "note": "No human participant responses recorded yet; spontaneous human recognition remains UNMEASURED.",
            "by_condition_and_archetype": {},
            "distractor_false_aircraft_rate": None,
        }

    human_grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    rehearsal_grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    rejected_rows: List[Dict[str, Any]] = []

    participant_assigned_arm: Dict[str, str] = {}
    participant_session_owner: Dict[str, str] = {}
    seen_participant_trials: Set[Tuple[str, str]] = set()
    seen_session_trials: Set[Tuple[str, str]] = set()

    for idx, row in enumerate(rows):
        tid = str(row.get("trial_id") or "").strip()
        meta = trials_map.get(tid)
        if meta is None:
            rejected_rows.append({"row_index": idx, "trial_id": tid, "reason": "UNKNOWN_TRIAL_ID"})
            continue

        session_id = str(row.get("study_session_id") or "").strip()
        if not session_id:
            rejected_rows.append({"row_index": idx, "trial_id": tid, "reason": "MISSING_STUDY_SESSION_ID"})
            continue

        pid = str(row.get("participant_id") or "").strip()
        if pid.lower() in FORBIDDEN_ANON_IDS:
            rejected_rows.append({"row_index": idx, "trial_id": tid, "reason": "ANONYMOUS_OR_MISSING_PARTICIPANT_ID"})
            continue

        row_pack_sha = str(row.get("pack_sha256") or "").strip()
        if expected_pack_sha and row_pack_sha != expected_pack_sha:
            rejected_rows.append(
                {
                    "row_index": idx,
                    "trial_id": tid,
                    "participant_id": pid,
                    "reason": "PACK_SHA256_MISMATCH",
                }
            )
            continue

        assigned_arm = str(row.get("assigned_condition") or "").strip()
        true_cond = str(meta["condition"])
        row_cond = str(row.get("condition") or true_cond).strip()
        if assigned_arm not in VALID_CONDITIONS or assigned_arm != true_cond or row_cond != true_cond:
            rejected_rows.append(
                {
                    "row_index": idx,
                    "trial_id": tid,
                    "participant_id": pid,
                    "reason": "ASSIGNED_CONDITION_MISMATCH",
                }
            )
            continue

        prev_arm = participant_assigned_arm.get(pid)
        if prev_arm is not None and prev_arm != assigned_arm:
            rejected_rows.append(
                {
                    "row_index": idx,
                    "trial_id": tid,
                    "participant_id": pid,
                    "reason": "CROSS_ARM_CONTAMINATION",
                }
            )
            continue

        prev_sess = participant_session_owner.get(pid)
        if prev_sess is not None and prev_sess != session_id:
            rejected_rows.append(
                {
                    "row_index": idx,
                    "trial_id": tid,
                    "participant_id": pid,
                    "reason": "REPEATED_PARTICIPANT_ACROSS_SESSIONS",
                }
            )
            continue

        if (pid, tid) in seen_participant_trials or (session_id, tid) in seen_session_trials:
            rejected_rows.append(
                {
                    "row_index": idx,
                    "trial_id": tid,
                    "participant_id": pid,
                    "reason": "DUPLICATE_PARTICIPANT_OR_SESSION_TRIAL",
                }
            )
            continue

        origin = str(row.get("response_origin") or "").strip()
        if origin != "HUMAN_PARTICIPANT" or pid.upper().startswith(("SYNTH", "SCRIPTED")):
            if allow_synthetic_rehearsal and origin == "SYNTHETIC_REHEARSAL":
                participant_assigned_arm[pid] = assigned_arm
                participant_session_owner[pid] = session_id
                seen_participant_trials.add((pid, tid))
                seen_session_trials.add((session_id, tid))
                verbatim = str(row.get("verbatim_free_text") or "")
                exp_val = row.get("expectation_match_1_to_5")
                rehearsal_grouped[(true_cond, str(meta["archetype_id"]))].append(
                    {
                        "participant_id": pid,
                        "trial_id": tid,
                        "verbatim_free_text": verbatim,
                        "normalized_label": normalize_free_text(verbatim) or "<blank>",
                        "aircraft_hit": is_aircraft_hit(verbatim, accepted_terms),
                        "expectation_match_1_to_5": float(exp_val) if isinstance(exp_val, (int, float)) else None,
                        "is_aircraft_stimulus": bool(meta["is_aircraft"]),
                    }
                )
            else:
                rejected_rows.append(
                    {
                        "row_index": idx,
                        "trial_id": tid,
                        "participant_id": pid,
                        "response_origin": origin or "MISSING",
                        "reason": "NON_HUMAN_OR_SYNTHETIC_RESPONSE_EXCLUDED",
                    }
                )
            continue

        participant_assigned_arm[pid] = assigned_arm
        participant_session_owner[pid] = session_id
        seen_participant_trials.add((pid, tid))
        seen_session_trials.add((session_id, tid))

        verbatim = str(row.get("verbatim_free_text") or "")
        hit = is_aircraft_hit(verbatim, accepted_terms)
        exp_val = row.get("expectation_match_1_to_5")
        exp_num = float(exp_val) if isinstance(exp_val, (int, float)) else None

        human_grouped[(true_cond, str(meta["archetype_id"]))].append(
            {
                "participant_id": pid,
                "study_session_id": session_id,
                "trial_id": tid,
                "verbatim_free_text": verbatim,
                "normalized_label": normalize_free_text(verbatim) or "<blank>",
                "aircraft_hit": hit,
                "expectation_match_1_to_5": exp_num,
                "is_aircraft_stimulus": bool(meta["is_aircraft"]),
            }
        )

    cell_summaries, total_scored, distractor_hits, distractor_total = _summarize_grouped_trials(human_grouped)
    status = "UNMEASURED" if total_scored == 0 else ("MEASURED_PILOT" if total_scored < 30 else "MEASURED")

    result: Dict[str, Any] = {
        "pack_sha256": expected_pack_sha or "UNKNOWN",
        "human_recognition_status": status,
        "total_human_responses": total_scored,
        "rejected_row_count": len(rejected_rows),
        "rejected_rows": rejected_rows,
        "by_condition_and_archetype": cell_summaries,
        "distractor_false_aircraft_hits": distractor_hits,
        "distractor_denominator": distractor_total,
        "distractor_false_aircraft_rate": (
            round(distractor_hits / float(distractor_total), 4) if distractor_total > 0 else None
        ),
    }

    if allow_synthetic_rehearsal:
        reh_cells, reh_total, reh_dist_hits, reh_dist_total = _summarize_grouped_trials(rehearsal_grouped)
        result["synthetic_rehearsal"] = {
            "labelled_synthetic_only": True,
            "total_rehearsal_responses": reh_total,
            "by_condition_and_archetype": reh_cells,
            "distractor_false_aircraft_rate": (
                round(reh_dist_hits / float(reh_dist_total), 4) if reh_dist_total > 0 else None
            ),
        }

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Score blinded human recognition trial responses.")
    parser.add_argument("--key", type=Path, required=True, help="Path to answer_key.secret.json")
    parser.add_argument("--responses", type=Path, default=None, help="Optional JSON/JSONL participant response file.")
    parser.add_argument(
        "--rehearsal",
        action="store_true",
        help="Allow labelled SYNTHETIC_REHEARSAL rows into synthetic_rehearsal without counting toward human denominators.",
    )
    args = parser.parse_args()
    rows = _load_response_rows(args.responses)
    report = score_blinded_responses(args.key, rows, allow_synthetic_rehearsal=args.rehearsal)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
