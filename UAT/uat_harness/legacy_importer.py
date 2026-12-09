"""
Read-Only Legacy UAT Archive Importer (`UAT/uat_harness/legacy_importer.py`).

Imports historical UAT records WITHOUT modifying any file under `UAT/evidence/` or `UAT/reports/`:
  1. `UAT/evidence/2026-11-25/attempts.json` (`44` starter/exploratory attempts, reproducing the exact
     `30` automation passes, `23` review passes, `18` review fails, `3` blocked, and `7` mechanical-pass /
     review-fail disagreements).
  2. `UAT/evidence/2026-11-26-v0.8.1-rc1/uat_26nov_matrix_summary.json` (`48` finding cells) +
     `UAT/evidence/2026-11-26-independent-review/review.json` (independent rerun + `UAT-013` wrong-file discovery).
  3. `UAT/evidence/2026-11-26-v0.8.1-rc2/uat_26nov_matrix_summary.json` (`52` finding cells, including
     read-only disk audit of cited paths vs unindexed payload files and whitespace-trimmed `UAT-013` digests).
  4. Local `UAT/runs/*` attempt directories (`result.json` + optional `observation.json`).

All absent v2 environment/transition metadata is labelled explicitly as `"UNKNOWN"` (`Stage 1` exit gate).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .catalogue import ScenarioCatalogue, load_scenario_catalogue
from .schema import (
    SCHEMA_VERSION_V2,
    canonical_mpd_sha256_from_bytes,
    compute_cell_disposition,
    sha256_bytes,
)

UAT_DIR = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = UAT_DIR / "evidence"

LEGACY_FINDING_TO_SCENARIO_ID: Dict[str, str] = {
    "UAT-001": "airplane.generate-bundle-reopen",
    "UAT-002": "recovery.castle-kit-and-acyclic-budget-ladder",
    "UAT-003": "restart.starter-sync-409-and-competing-writer",
    "UAT-004": "kit.preset-400-custom-csv-and-xml-lots",
    "UAT-005": "reference.teapot-paired-and-second-silhouette",
    "UAT-006": "recovery.poll-drop-and-cold-offline",
    "UAT-007": "recognition.stimulus-chirality-and-pack-hygiene",
    "UAT-008": "kit.preset-400-custom-csv-and-xml-lots",
    "UAT-009": "recovery.gearbox-motion-refusal-vs-static-stl",
    "UAT-010": "save.rejected-open-clean-and-dirty",
    "UAT-011": "save.dirty-refresh-and-guard",
    "UAT-012": "recovery.auth-valid-and-invalid-first",
    "UAT-013": "save.switch-document-during-write",
}


def import_25nov_attempts_readonly(
    attempts_json_path: Path = EVIDENCE_DIR / "2026-11-25" / "attempts.json",
) -> Dict[str, Any]:
    raw = json.loads(attempts_json_path.read_text(encoding="utf-8"))
    build_commit = str(raw.get("build") or "UNKNOWN")
    imported: List[Dict[str, Any]] = []
    disagreements: List[str] = []

    auto_pass = 0
    rev_pass = 0
    rev_fail = 0
    rev_blocked = 0

    for item in raw.get("attempts") or []:
        aid = str(item.get("id"))
        auto = str(item.get("automation") or "UNKNOWN")
        rev = item.get("review") or {}
        verd = str(rev.get("verdict") or "PENDING_REVIEW")

        if auto == "PASS":
            auto_pass += 1
        if verd == "PASS":
            rev_pass += 1
        elif verd == "FAIL":
            rev_fail += 1
        elif verd == "BLOCKED":
            rev_blocked += 1

        if auto == "PASS" and verd == "FAIL":
            disagreements.append(aid)

        vp_raw = item.get("viewport")
        vp_str = f"{vp_raw[0]}x{vp_raw[1]}" if isinstance(vp_raw, list) and len(vp_raw) == 2 else "UNKNOWN"
        disp = compute_cell_disposition(
            automation_outcome="MANUAL" if auto == "MANUAL" else auto,
            review_verdict=verd,
            requires_human_review=True,
            assertions=[],
            required_assertion_names=(),
            artifact_verification_passed=True,
        )
        imported.append(
            {
                "schema_version": SCHEMA_VERSION_V2,
                "legacy_source": "UAT/evidence/2026-11-25/attempts.json",
                "attempt_id": aid,
                "legacy_scenario": str(item.get("scenario") or "UNKNOWN"),
                "candidate_digest": build_commit,
                "target_build": str(item.get("target_build") or "UNKNOWN"),
                "automation_outcome": auto,
                "review_verdict": verd,
                "cell_disposition": disp,
                "disagreement_mechanical_pass_review_fail": (auto == "PASS" and verd == "FAIL"),
                "reviewer": str(rev.get("reviewer") or "UNKNOWN"),
                "review_note": str(rev.get("note") or ""),
                "environment_proof": {
                    "candidate_digest": build_commit,
                    "browser_version": str(item.get("browser") or "UNKNOWN"),
                    "viewport": vp_str,
                    "static_ui_index_sha256": "UNKNOWN",
                    "kernel_version": "UNKNOWN",
                    "context_temperature": "UNKNOWN",
                    "service_store_temperature": "UNKNOWN",
                    "parts_model_cache_state": "UNKNOWN",
                    "active_providers": "UNKNOWN",
                },
            }
        )

    return {
        "source_path": str(attempts_json_path),
        "build_commit": build_commit,
        "total_attempts": len(imported),
        "automation_pass_count": auto_pass,
        "review_pass_count": rev_pass,
        "review_fail_count": rev_fail,
        "review_blocked_count": rev_blocked,
        "disagreement_count": len(disagreements),
        "automation_pass_review_fail_attempt_ids": disagreements,
        "attempts": imported,
    }


def import_matrix_archive_readonly(
    summary_json_path: Path,
    *,
    catalogue: Optional[ScenarioCatalogue] = None,
    independent_review_path: Optional[Path] = None,
) -> Dict[str, Any]:
    cat = catalogue or load_scenario_catalogue()
    archive_dir = summary_json_path.parent.resolve()
    raw = json.loads(summary_json_path.read_text(encoding="utf-8"))
    target_build = str(raw.get("target_build") or "UNKNOWN")

    cited_rel_paths: Set[str] = set()
    missing_cited_paths: List[str] = []
    trimmed_only_sha_matches: List[Dict[str, str]] = []
    exact_raw_sha_matches: int = 0
    cells: List[Dict[str, Any]] = []

    for rec in raw.get("attempts") or []:
        uat_id = str(rec.get("uat_id") or "UNKNOWN")
        scen_id = LEGACY_FINDING_TO_SCENARIO_ID.get(uat_id, "UNKNOWN")
        spec = cat.by_id.get(scen_id)
        requires_review = bool(spec.requires_human_review) if spec else (uat_id in ("UAT-005", "UAT-007"))
        b_fam = str(rec.get("browser_family") or "UNKNOWN")
        vp = str(rec.get("viewport") or "UNKNOWN")
        auto_status = str(rec.get("status") or "UNKNOWN")

        ev_paths = [str(p) for p in (rec.get("evidence_paths") or [])]
        byte_checks = dict(rec.get("byte_check_sha256") or {})

        for rel_p in ev_paths:
            cited_rel_paths.add(rel_p)
            abs_p = archive_dir / rel_p
            if not abs_p.is_file():
                missing_cited_paths.append(rel_p)
                continue
            if abs_p.suffix.lower() in (".mpd", ".ldr") and byte_checks:
                data = abs_p.read_bytes()
                r_sha = sha256_bytes(data)
                c_sha = canonical_mpd_sha256_from_bytes(data)
                trimmed_sha = sha256_bytes(data.decode("utf-8", errors="replace").strip().encode("utf-8"))
                recorded_vals = set(byte_checks.values())
                if r_sha in recorded_vals:
                    exact_raw_sha_matches += 1
                elif trimmed_sha in recorded_vals or (c_sha and c_sha in recorded_vals):
                    trimmed_only_sha_matches.append(
                        {
                            "attempt_id": str(rec.get("attempt_id")),
                            "uat_id": uat_id,
                            "rel_path": rel_p,
                            "raw_sha256": r_sha,
                            "trimmed_sha256": trimmed_sha,
                        }
                    )

        ev_method = (
            "chromium_opfs"
            if (uat_id == "UAT-013" and b_fam == "chromium")
            else ("writable_handle_shim" if uat_id == "UAT-013" else "browser_download")
        )
        rev_verdict = "PENDING_REVIEW" if requires_review else "NOT_APPLICABLE"
        disp = compute_cell_disposition(
            automation_outcome=auto_status,
            review_verdict=rev_verdict,
            requires_human_review=requires_review,
            assertions=[],
            required_assertion_names=(),
            artifact_verification_passed=(len(missing_cited_paths) == 0),
        )
        cells.append(
            {
                "schema_version": SCHEMA_VERSION_V2,
                "legacy_source": str(summary_json_path.relative_to(UAT_DIR.parent) if summary_json_path.is_relative_to(UAT_DIR.parent) else summary_json_path),
                "attempt_id": str(rec.get("attempt_id") or "UNKNOWN"),
                "uat_id": uat_id,
                "mapped_scenario_id": scen_id,
                "target_build": target_build,
                "browser_family": b_fam,
                "browser": str(rec.get("browser") or "UNKNOWN"),
                "viewport": vp,
                "evidence_method": ev_method,
                "automation_outcome": auto_status,
                "review_verdict": rev_verdict,
                "cell_disposition": disp,
                "evidence_paths": ev_paths,
                "environment_proof": {
                    "candidate_digest": "UNKNOWN",
                    "target_build_label": target_build,
                    "browser_version": str(rec.get("browser") or "UNKNOWN"),
                    "viewport": vp,
                    "static_ui_index_sha256": "UNKNOWN",
                    "kernel_version": "UNKNOWN",
                    "context_temperature": "COLD_FRESH_CONTEXT",
                    "service_store_temperature": "SHARED_LOCAL_MATRIX_SERVICE",
                    "parts_model_cache_state": "UNKNOWN",
                    "effective_ai_ldraw_data_dir": "UNKNOWN",
                    "active_providers": "UNKNOWN",
                },
            }
        )

    payload_files_on_disk = sorted(
        p.relative_to(archive_dir).as_posix()
        for p in archive_dir.rglob("*")
        if p.is_file() and p.name != summary_json_path.name
    )
    unindexed_payload_files = sorted(set(payload_files_on_disk) - cited_rel_paths)

    indep_info: Optional[Dict[str, Any]] = None
    if independent_review_path and independent_review_path.is_file():
        indep_raw = json.loads(independent_review_path.read_text(encoding="utf-8"))
        indep_info = {
            "source_path": str(independent_review_path),
            "raw_keys": sorted(indep_raw.keys()) if isinstance(indep_raw, dict) else [],
            "summary": indep_raw,
        }

    cov = dict(raw.get("separate_target_coverage_status") or {})
    return {
        "source_path": str(summary_json_path),
        "target_build": target_build,
        "finding_cell_count": len(cells),
        "distinct_cited_evidence_paths": len(cited_rel_paths),
        "payload_files_on_disk_count": len(payload_files_on_disk),
        "unindexed_payload_files_count": len(unindexed_payload_files),
        "unindexed_payload_files": unindexed_payload_files,
        "missing_cited_paths": missing_cited_paths,
        "exact_raw_mpd_sha_matches": exact_raw_sha_matches,
        "trimmed_only_mpd_sha_matches": trimmed_only_sha_matches,
        "human_recognition_status": str(raw.get("human_recognition_status") or "UNMEASURED"),
        "physical_validation_status": str(raw.get("physical_validation_status") or "UNKNOWN"),
        "open_release_gates": {
            "native_macos_os_save_dialog_status": str(
                cov.get("native_macos_os_save_dialog_status") or "PENDING_OPERATOR_INTERACTIVE_TARGET"
            ),
            "external_hosted_origin_status": str(
                cov.get("external_hosted_origin_status") or "PENDING_DEPLOYED_HOST_TARGET"
            ),
            "release_signoff_gate_status": str(
                cov.get("release_signoff_gate_status") or "OPEN_PENDING_OPERATOR_REVIEW"
            ),
            "visual_review_pending_findings": ["UAT-005", "UAT-007"],
        },
        "independent_review": indep_info,
        "cells": cells,
    }


def import_all_retained_archives_readonly(evidence_root: Path = EVIDENCE_DIR) -> Dict[str, Any]:
    cat = load_scenario_catalogue()
    nov25 = import_25nov_attempts_readonly(evidence_root / "2026-11-25" / "attempts.json")
    rc1 = import_matrix_archive_readonly(
        evidence_root / "2026-11-26-v0.8.1-rc1" / "uat_26nov_matrix_summary.json",
        catalogue=cat,
        independent_review_path=evidence_root / "2026-11-26-independent-review" / "review.json",
    )
    rc2 = import_matrix_archive_readonly(
        evidence_root / "2026-11-26-v0.8.1-rc2" / "uat_26nov_matrix_summary.json",
        catalogue=cat,
    )
    return {
        "schema_version": SCHEMA_VERSION_V2,
        "readonly_import": True,
        "nov25_exploratory": nov25,
        "v081_rc1_matrix": rc1,
        "v081_rc2_matrix": rc2,
    }
