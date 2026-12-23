"""
Offline Evidence Pack Verifier (`UAT/uat_harness/verifier.py`).

Re-verifies any UAT v2 run directory (including after copying to a clean directory or machine)
with zero Python `assert` dependence:
  1. Validates `planned_ledger.json` against the versioned scenario catalogue (rejects unknown IDs & duplicate keys).
  2. Verifies candidate digest consistency across the ledger, every attempt, and embedded screenshot metadata.
  3. Rehashes every file in `artifact_manifest.json` (`bytes` + `raw_sha256` + optional `canonical_mpd_sha256`),
     catching `+1`-byte trailing newline mutations, missing files, missing mandatory roles, unindexed payload files,
     and artifacts copied across attempts.
  4. Recomputes cell dispositions and capability flags from scratch and flags any unsupported claim
     (such as a login-only run claiming Chromium save/download verification).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from PIL import Image

from .catalogue import (
    KNOWN_FINDING_IDS,
    ScenarioCatalogue,
    V2_CATALOGUE_PATH,
    load_scenario_catalogue,
)
from .schema import (
    CellKey,
    build_planned_cells,
    observed_picker_backend,
    PlannedCell,
    canonical_mpd_sha256_from_bytes,
    compute_cell_disposition,
    derive_capability_and_coverage_summary,
    sha256_bytes,
)

CONTROL_METADATA_FILENAMES: Set[str] = {
    "result.json",
    "start.json",
    "artifact_manifest.json",
    "observation.json",
}

UNIQUE_PER_ATTEMPT_ROLES_PREFIXES: Tuple[str, ...] = (
    "screenshot",
    "contact_sheet_",
    "clutch_isolation_overlay",
    "step_construction_filmstrip",
    "saved_bundle",
    "reexported_",
    "blinded_trial_response",
    "latency_and_a11y_metrics",
)


def stamp_png_provenance(png_path: Path, *, attempt_id: str, candidate_digest: str, step: str) -> None:
    """
    Embed non-pixel PNG `tEXt` provenance metadata (`UATAttemptId`, `UATCandidate`, `UATStep`)
    without altering a single RGB/RGBA pixel of the screenshot.
    """
    from PIL.PngImagePlugin import PngInfo

    with Image.open(png_path) as im:
        im.load()
        meta = PngInfo()
        for k, v in (im.info or {}).items():
            if isinstance(k, str) and isinstance(v, str) and not k.startswith("UAT"):
                meta.add_text(k, v)
        meta.add_text("UATAttemptId", str(attempt_id))
        meta.add_text("UATCandidate", str(candidate_digest))
        meta.add_text("UATStep", str(step))
        im.save(png_path, format="PNG", pnginfo=meta)


def _read_png_provenance(png_path: Path) -> Dict[str, str]:
    try:
        with Image.open(png_path) as im:
            info = im.info or {}
            return {
                k: str(v)
                for k, v in info.items()
                if k in ("UATAttemptId", "UATCandidate", "UATStep") and isinstance(v, str)
            }
    except Exception:
        return {}


def verify_run_directory(
    run_dir: Path,
    *,
    expected_candidate_digest: Optional[str] = None,
    catalogue: Optional[ScenarioCatalogue] = None,
    require_all_planned_satisfied: bool = False,
    include_cell_results: bool = False,
    audit_cached_summaries: bool = True,
) -> Dict[str, Any]:
    """
    Independently verify a v2 UAT run directory on disk.
    Returns a structured report (`passed: bool`, `violations: List[Dict]`, `recomputed_summary: Dict`).
    """
    cat = catalogue or load_scenario_catalogue()
    run_dir = run_dir.resolve()
    violations: List[Dict[str, Any]] = []

    def add_violation(code: str, message: str, **context: Any) -> None:
        violations.append({"code": code, "message": message, **context})

    ledger_path = run_dir / "planned_ledger.json"
    if not ledger_path.is_file():
        add_violation("MISSING_PLANNED_LEDGER", f"Missing planned_ledger.json in {run_dir}")
        return {
            "passed": False,
            "run_dir": str(run_dir),
            "violation_count": len(violations),
            "violations": violations,
            "recomputed_summary": None,
        }

    ledger_data = json.loads(ledger_path.read_text(encoding="utf-8"))
    if catalogue is None and str(ledger_data.get("catalogue_version") or "") == "2.0" and V2_CATALOGUE_PATH.is_file():
        cat = load_scenario_catalogue(V2_CATALOGUE_PATH)
    ledger_candidate = str(ledger_data.get("candidate_digest") or "")
    if not ledger_candidate:
        add_violation("MISSING_CANDIDATE_DIGEST", "planned_ledger.json has empty candidate_digest")
    if expected_candidate_digest and ledger_candidate != expected_candidate_digest:
        add_violation(
            "CANDIDATE_DIGEST_MISMATCH",
            f"Run candidate_digest {ledger_candidate!r} != expected {expected_candidate_digest!r}",
            expected=expected_candidate_digest,
            observed=ledger_candidate,
        )

    # Validate requested selectors if recorded
    for raw_sel in ledger_data.get("requested_selectors") or []:
        s_tok = str(raw_sel).strip()
        if s_tok not in cat.by_id and s_tok.upper() not in KNOWN_FINDING_IDS and s_tok.lower() not in cat.by_starter_card:
            add_violation("UNKNOWN_SCENARIO_OR_FINDING_ID", f"Unknown requested selector {raw_sel!r}", selector=raw_sel)

    planned_cells: List[PlannedCell] = []
    seen_cell_keys: Set[str] = set()
    raw_cells = list(ledger_data.get("planned_cells") or [])
    if not raw_cells:
        add_violation("EMPTY_PLANNED_LEDGER", "planned_ledger.json contains zero planned cells")

    for idx, rc in enumerate(raw_cells):
        kf = rc.get("key_fields") or {}
        sid = str(kf.get("scenario_id") or "")
        if sid not in cat.by_id:
            add_violation(
                "UNKNOWN_SCENARIO_OR_FINDING_ID",
                f"Planned cell #{idx} references unknown scenario_id {sid!r}",
                scenario_id=sid,
            )
        for fid in rc.get("related_findings") or []:
            if str(fid).upper() not in KNOWN_FINDING_IDS:
                add_violation("UNKNOWN_SCENARIO_OR_FINDING_ID", f"Unknown finding ID {fid!r}", finding_id=fid)

        ck = CellKey(
            candidate_digest=str(kf.get("candidate_digest") or ledger_candidate),
            scenario_id=sid,
            browser_os=str(kf.get("browser_os") or "UNKNOWN"),
            viewport=str(kf.get("viewport") or "UNKNOWN"),
            target_profile=str(kf.get("target_profile") or "UNKNOWN"),
            evidence_method=str(kf.get("evidence_method") or "UNKNOWN"),
            context_temperature=str(kf.get("context_temperature") or "COLD_FRESH_CONTEXT"),
            provider_profile=str(kf.get("provider_profile") or "OFFLINE_DETERMINISTIC"),
        )
        ks = ck.key_string()
        if ks in seen_cell_keys:
            add_violation("DUPLICATE_CELL_KEY", f"Duplicate cell_key in planned_ledger.json: {ks}", cell_key=ks)
            continue
        seen_cell_keys.add(ks)
        if ck.candidate_digest != ledger_candidate:
            add_violation(
                "CANDIDATE_DIGEST_MISMATCH",
                f"Cell {ks} candidate_digest {ck.candidate_digest!r} != ledger {ledger_candidate!r}",
                cell_key=ks,
            )
        spec = cat.by_id.get(sid)
        if spec is not None:
            for field, required in (("required_assertions", spec.required_assertions),
                                    ("mandatory_artifact_roles", spec.mandatory_artifact_roles)):
                if field in rc and set(rc[field]) != set(required):
                    add_violation("CATALOGUE_REQUIREMENTS_MISMATCH", f"{sid} changed {field}", cell_key=ks)
            if rc.get("requires_human_review", spec.requires_human_review) != spec.requires_human_review:
                add_violation("CATALOGUE_REQUIREMENTS_MISMATCH", f"{sid} changed the review requirement", cell_key=ks)
        planned_cells.append(
            PlannedCell(
                cell_key=ck,
                priority=str(rc.get("priority") or (spec.priority if spec else "P1")),
                related_findings=tuple(str(x) for x in (rc.get("related_findings") or (spec.related_findings if spec else ()))),
                requires_human_review=bool(
                    rc.get("requires_human_review", spec.requires_human_review if spec else False)
                ),
                responsible_reviewer_role=str(
                    rc.get("responsible_reviewer_role") or (spec.responsible_reviewer_role if spec else "QA")
                ),
                applicability_reason=str(rc.get("applicability_reason") or ""),
                mandatory_artifact_roles=tuple(
                    str(x) for x in (rc.get("mandatory_artifact_roles") or (spec.mandatory_artifact_roles if spec else ()))
                ),
                required_assertions=tuple(
                    str(x) for x in (rc.get("required_assertions") or (spec.required_assertions if spec else ()))
                ),
                status=str(rc.get("status") or "NOT_RUN"),
                attempt_id=rc.get("attempt_id"),
            )
        )

    # Re-expand the requested profile independently of the exported rows. Older
    # candidate packs did not persist axes, so use the catalogue release defaults.
    profile = ledger_data.get("profile")
    selectors = ledger_data.get("requested_selectors")
    scope = ledger_data.get("matrix_scope")
    if scope is not None or profile in ("candidate", "all_release") or require_all_planned_satisfied:
        try:
            axes = scope or {}
            planning_profile = "pr" if selectors else profile
            full_release = not selectors and profile in ("candidate", "all_release")
            defaults = cat.profiles["candidate" if full_release else planning_profile]
            strict_release = full_release and require_all_planned_satisfied
            browsers = axes.get("browsers", defaults["default_browsers"])
            widths = axes.get("widths", defaults["default_widths"])
            if strict_release:
                browsers = defaults["default_browsers"]
                widths = defaults["default_widths"]
            includes_external = axes.get("include_out_of_band_release_cells", any(
                pc.cell_key.target_profile in ("moderated", "installed", "deployed") for pc in planned_cells
            ))
            expected = build_planned_cells(
                candidate_digest=ledger_candidate, profile=planning_profile, catalogue=cat,
                os_label=axes.get("os_label", "macOS"), browsers=browsers, widths=widths,
                scenarios_override=cat.matrix_subset(selectors),
                include_out_of_band_release_cells=strict_release or includes_external,
            )
            expected_keys = {pc.cell_key.key_string() for pc in expected}
            if seen_cell_keys != expected_keys:
                add_violation("PROFILE_CELL_SET_MISMATCH", "Ledger differs from the requested catalogue matrix",
                              missing=sorted(expected_keys - seen_cell_keys), extra=sorted(seen_cell_keys - expected_keys))
                planned_cells.extend(pc for pc in expected if pc.cell_key.key_string() not in seen_cell_keys)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            add_violation("INVALID_MATRIX_SCOPE", str(exc))

    attempts_root = run_dir / "attempts"
    attempts_by_id: Dict[str, Tuple[Path, Dict[str, Any]]] = {}
    if attempts_root.is_dir():
        for att_dir in sorted(p for p in attempts_root.iterdir() if p.is_dir()):
            res_file = att_dir / "result.json"
            start_file = att_dir / "start.json"
            if not res_file.is_file():
                if start_file.is_file():
                    st_obj = json.loads(start_file.read_text(encoding="utf-8"))
                    aid = str(st_obj.get("attempt_id") or att_dir.name)
                    attempts_by_id[aid] = (
                        att_dir,
                        {
                            **st_obj,
                            "attempt_id": aid,
                            "automation_outcome": "INCOMPLETE",
                            "review_verdict": "NOT_APPLICABLE",
                            "cell_disposition": "INCOMPLETE",
                            "assertions": [],
                            "artifact_manifest": [],
                        },
                    )
                else:
                    add_violation(
                        "MISSING_ATTEMPT_RESULT",
                        f"Attempt directory {att_dir.name} has neither result.json nor start.json",
                        attempt_dir=att_dir.name,
                    )
                continue
            res_obj = json.loads(res_file.read_text(encoding="utf-8"))
            obs_file = att_dir / "observation.json"
            if obs_file.is_file():
                obs_obj = json.loads(obs_file.read_text(encoding="utf-8"))
                res_obj["review_verdict"] = str(obs_obj.get("verdict") or res_obj.get("review_verdict") or "PENDING_REVIEW")
                res_obj["observation"] = obs_obj
            aid = str(res_obj.get("attempt_id") or att_dir.name)
            attempts_by_id[aid] = (att_dir, res_obj)

    # Track unique output artifact hashes across attempts to detect cross-attempt copies!
    seen_unique_output_sha_owner: Dict[str, str] = {}
    attempts_by_cell_key: Dict[str, Dict[str, Any]] = {}
    planned_by_key = {pc.cell_key.key_string(): pc for pc in planned_cells}

    for aid, (att_dir, att) in attempts_by_id.items():
        ck_str = str(att.get("cell_key") or "")
        if ck_str and ck_str not in planned_by_key:
            add_violation(
                "UNPLANNED_CELL_EXECUTION",
                f"Attempt {aid} recorded unplanned cell_key {ck_str}",
                attempt_id=aid,
                cell_key=ck_str,
            )

        env_proof = att.get("environment_proof") or {}
        att_cand = str(env_proof.get("candidate_digest") or att.get("candidate_digest") or "")
        if att_cand and ledger_candidate and att_cand != ledger_candidate:
            add_violation(
                "CANDIDATE_DIGEST_MISMATCH",
                f"Attempt {aid} candidate_digest {att_cand!r} != ledger {ledger_candidate!r}",
                attempt_id=aid,
            )

        manifest_file = att_dir / "artifact_manifest.json"
        if manifest_file.is_file():
            manifest_entries = list(json.loads(manifest_file.read_text(encoding="utf-8")).get("artifacts") or [])
        else:
            manifest_entries = list(att.get("artifact_manifest") or [])

        indexed_abs_paths: Set[Path] = set()
        observed_roles: Set[str] = set()
        att_artifact_ok = True

        for entry in manifest_entries:
            ent_aid = str(entry.get("attempt_id") or "")
            role = str(entry.get("role") or "")
            rel_p = str(entry.get("rel_path") or "")
            exp_bytes = int(entry.get("bytes", -1))
            exp_sha = str(entry.get("raw_sha256") or "")
            exp_canon_sha = entry.get("canonical_mpd_sha256")

            if ent_aid != aid:
                att_artifact_ok = False
                add_violation(
                    "CROSS_ATTEMPT_ARTIFACT_COPY",
                    f"Manifest entry {rel_p!r} in {aid} declares foreign attempt_id {ent_aid!r}",
                    attempt_id=aid,
                    foreign_attempt_id=ent_aid,
                    rel_path=rel_p,
                )

            abs_p = (run_dir / rel_p).resolve()
            try:
                abs_p.relative_to(run_dir)
            except ValueError:
                att_artifact_ok = False
                add_violation(
                    "ARTIFACT_PATH_ESCAPE",
                    f"Artifact path {rel_p!r} escapes run_dir",
                    attempt_id=aid,
                    rel_path=rel_p,
                )
                continue

            if not abs_p.is_file():
                att_artifact_ok = False
                add_violation(
                    "MISSING_ARTIFACT_FILE",
                    f"Manifest file {rel_p!r} (role={role!r}) does not exist on disk",
                    attempt_id=aid,
                    role=role,
                    rel_path=rel_p,
                )
                continue

            indexed_abs_paths.add(abs_p)
            observed_roles.add(role)
            raw_bytes = abs_p.read_bytes()
            actual_len = len(raw_bytes)
            actual_sha = sha256_bytes(raw_bytes)

            if actual_len != exp_bytes:
                att_artifact_ok = False
                add_violation(
                    "ARTIFACT_BYTE_LENGTH_MISMATCH",
                    f"Artifact {rel_p!r} byte length {actual_len} != recorded {exp_bytes}",
                    attempt_id=aid,
                    rel_path=rel_p,
                    expected_bytes=exp_bytes,
                    observed_bytes=actual_len,
                )
            if actual_sha != exp_sha:
                att_artifact_ok = False
                add_violation(
                    "ARTIFACT_RAW_SHA256_MISMATCH",
                    f"Artifact {rel_p!r} raw_sha256 {actual_sha} != recorded {exp_sha}",
                    attempt_id=aid,
                    rel_path=rel_p,
                    expected_sha256=exp_sha,
                    observed_sha256=actual_sha,
                )
            if exp_canon_sha is not None:
                actual_canon = canonical_mpd_sha256_from_bytes(raw_bytes)
                if actual_canon != exp_canon_sha:
                    att_artifact_ok = False
                    add_violation(
                        "ARTIFACT_CANONICAL_MPD_SHA256_MISMATCH",
                        f"Artifact {rel_p!r} canonical_mpd_sha256 {actual_canon} != recorded {exp_canon_sha}",
                        attempt_id=aid,
                        rel_path=rel_p,
                    )

            # Provenance check on PNG screenshots (catches copying PNG + rehashing across attempts!)
            if abs_p.suffix.lower() == ".png":
                png_prov = _read_png_provenance(abs_p)
                png_aid = png_prov.get("UATAttemptId")
                png_cand = png_prov.get("UATCandidate")
                if png_aid and png_aid != aid:
                    att_artifact_ok = False
                    add_violation(
                        "CROSS_ATTEMPT_ARTIFACT_COPY",
                        f"PNG {rel_p!r} carries embedded UATAttemptId={png_aid!r} inside attempt {aid!r}",
                        attempt_id=aid,
                        embedded_attempt_id=png_aid,
                        rel_path=rel_p,
                    )
                if png_cand and ledger_candidate and png_cand != ledger_candidate:
                    att_artifact_ok = False
                    add_violation(
                        "CANDIDATE_DIGEST_MISMATCH",
                        f"PNG {rel_p!r} carries embedded UATCandidate={png_cand!r} != {ledger_candidate!r}",
                        attempt_id=aid,
                        rel_path=rel_p,
                    )

            if role.startswith(UNIQUE_PER_ATTEMPT_ROLES_PREFIXES):
                prev_owner = seen_unique_output_sha_owner.get(actual_sha)
                if prev_owner is not None and prev_owner != aid:
                    att_artifact_ok = False
                    add_violation(
                        "CROSS_ATTEMPT_ARTIFACT_COPY",
                        f"Output artifact {rel_p!r} (role={role!r}) has identical raw_sha256 to attempt {prev_owner!r}",
                        attempt_id=aid,
                        other_attempt_id=prev_owner,
                        rel_path=rel_p,
                    )
                else:
                    seen_unique_output_sha_owner[actual_sha] = aid

        # Scan attempt directory for unindexed payload files (`P0` finding #4)
        for disk_file in sorted(att_dir.rglob("*")):
            if not disk_file.is_file():
                continue
            if disk_file.name in CONTROL_METADATA_FILENAMES:
                continue
            if disk_file.resolve() not in indexed_abs_paths:
                att_artifact_ok = False
                add_violation(
                    "UNINDEXED_PAYLOAD_FILE",
                    f"Payload file {disk_file.relative_to(run_dir).as_posix()!r} is present on disk but omitted from artifact_manifest",
                    attempt_id=aid,
                    rel_path=disk_file.relative_to(run_dir).as_posix(),
                )

        # Offline re-verification of archived `contact_sheet_ortho_masks.png` pixel-island counts (`Issue #17`, `Phase C3`)
        cs_diags = att.get("contact_sheet_diagnostics")
        if isinstance(cs_diags, dict) and cs_diags:
            from .pixel_island_detector import analyze_ortho_mask_pixel_islands

            for cs_label, cs_entry in cs_diags.items():
                if not isinstance(cs_entry, dict):
                    continue
                mask_rel = str(cs_entry.get("ortho_masks_rel_path") or "")
                if not mask_rel:
                    continue
                mask_abs = (run_dir / mask_rel).resolve()
                if not mask_abs.is_file():
                    att_artifact_ok = False
                    add_violation(
                        "MISSING_ARTIFACT_FILE",
                        f"Contact-sheet ortho mask {mask_rel!r} referenced in contact_sheet_diagnostics is missing",
                        attempt_id=aid,
                        label=cs_label,
                    )
                    continue
                recomputed_islands = analyze_ortho_mask_pixel_islands(mask_abs, list(cs_entry.get("tiles") or []))
                recorded_views = ((cs_entry.get("island_analysis") or {}).get("views")) or {}
                for v_id, rec_v in recorded_views.items():
                    recomp_v = recomputed_islands["views"].get(v_id) or {}
                    if int(rec_v.get("pixel_island_count", -1)) != int(recomp_v.get("pixel_island_count", -2)):
                        att_artifact_ok = False
                        add_violation(
                            "CONTACT_SHEET_MASK_MISMATCH",
                            f"Attempt {aid} ({cs_label}:{v_id}) recorded pixel_island_count={rec_v.get('pixel_island_count')} "
                            f"!= offline mask recomputation {recomp_v.get('pixel_island_count')}",
                            attempt_id=aid,
                            label=cs_label,
                            view_id=v_id,
                        )

        # Offline re-verification of archived `step_filmstrip_masks_*.png` mid-air island counts (`Issue #18b`, `Phase F3b`)
        sf_diags = att.get("step_filmstrip_diagnostics")
        if isinstance(sf_diags, dict) and sf_diags:
            from .step_filmstrip import analyze_filmstrip_front_masks

            for sf_label, sf_entry in sf_diags.items():
                if not isinstance(sf_entry, dict):
                    continue
                fmask_rel = str(sf_entry.get("front_masks_rel_path") or "")
                if not fmask_rel:
                    continue
                fmask_abs = (run_dir / fmask_rel).resolve()
                if not fmask_abs.is_file():
                    att_artifact_ok = False
                    add_violation(
                        "MISSING_ARTIFACT_FILE",
                        f"Step-filmstrip front mask {fmask_rel!r} referenced in step_filmstrip_diagnostics is missing",
                        attempt_id=aid,
                        label=sf_label,
                    )
                    continue
                recomp_sf = analyze_filmstrip_front_masks(fmask_abs, list(sf_entry.get("keyframes") or []))
                rec_floating = list(sf_entry.get("midair_floating_keyframes") or [])
                if rec_floating != list(recomp_sf["midair_floating_columns"]):
                    att_artifact_ok = False
                    add_violation(
                        "STEP_FILMSTRIP_MASK_MISMATCH",
                        f"Attempt {aid} ({sf_label}) recorded midair_floating_keyframes={rec_floating} "
                        f"!= offline mask recomputation {recomp_sf['midair_floating_columns']}",
                        attempt_id=aid,
                        label=sf_label,
                    )

        # Check mandatory artifact roles when automation_outcome == "PASS" (or MANUAL PASS)
        pcell = planned_by_key.get(ck_str)
        auto_out = str(att.get("automation_outcome") or "INCOMPLETE")
        rev_verd = str(att.get("review_verdict") or "NOT_APPLICABLE")
        if scope is not None and auto_out == "PASS":
            backend = str(env_proof.get("backend_sha256") or "")
            if (len(backend) != 64 or any(c not in "0123456789abcdef" for c in backend)
                    or not ledger_candidate.endswith(f"-backend{backend}") or env_proof.get("identity_verified") is not True):
                att_artifact_ok = False
                add_violation("BACKEND_IDENTITY_MISMATCH", "Passing attempt lacks the candidate's observed backend digest",
                              attempt_id=aid)
        if pcell and auto_out == "PASS" and scope is not None and pcell.cell_key.scenario_id == "save.switch-document-during-write":
            required_backend = {"chromium_opfs": "OPFS_FILESYSTEM_FILE_HANDLE",
                                "writable_handle_shim": "WRITABLE_HANDLE_SHIM"}.get(pcell.cell_key.evidence_method)
            if not required_backend or env_proof.get("observed_picker_backend") != required_backend:
                att_artifact_ok = False
                add_violation("PICKER_BACKEND_MISMATCH", "Observed picker backend differs from the planned method",
                              attempt_id=aid, expected=required_backend, observed=env_proof.get("observed_picker_backend"))
        if pcell and (auto_out == "PASS" or (auto_out == "MANUAL" and rev_verd == "PASS")):
            for req_role in pcell.mandatory_artifact_roles:
                if req_role not in observed_roles:
                    att_artifact_ok = False
                    add_violation(
                        "MISSING_REQUIRED_ARTIFACT_ROLE",
                        f"Attempt {aid} ({pcell.cell_key.scenario_id}) is missing mandatory artifact role {req_role!r}",
                        attempt_id=aid,
                        scenario_id=pcell.cell_key.scenario_id,
                        missing_role=req_role,
                    )

        att_checked = dict(att)
        att_checked["artifact_verification_passed"] = att_artifact_ok
        if pcell:
            recomputed_disp = compute_cell_disposition(
                automation_outcome=auto_out,
                review_verdict=rev_verd,
                requires_human_review=pcell.requires_human_review,
                assertions=list(att.get("assertions") or []),
                required_assertion_names=pcell.required_assertions,
                artifact_verification_passed=att_artifact_ok,
            )
            recorded_disp = str(att.get("cell_disposition") or recomputed_disp)
            if recorded_disp == "PASS" and recomputed_disp != "PASS" and "observation" not in att:
                add_violation(
                    "DISPOSITION_MISMATCH",
                    f"Attempt {aid} recorded PASS disposition but recomputed {recomputed_disp}",
                    attempt_id=aid,
                    recorded=recorded_disp,
                    recomputed=recomputed_disp,
                )
            att_checked["cell_disposition"] = recomputed_disp

        # If multiple attempts exist for the same cell_key, retry rules require explicit prior_attempt_id lineage!
        if ck_str in attempts_by_cell_key:
            prev_att = attempts_by_cell_key[ck_str]
            lineage = att_checked.get("lineage") or {}
            if not lineage.get("prior_attempt_id"):
                add_violation(
                    "UNLINKED_CELL_RETRY",
                    f"Attempt {aid} repeats cell {ck_str} without prior_attempt_id linking to {prev_att.get('attempt_id')}",
                    attempt_id=aid,
                    cell_key=ck_str,
                )
        if ck_str:
            attempts_by_cell_key[ck_str] = att_checked

    recomputed_summary = derive_capability_and_coverage_summary(planned_cells, attempts_by_cell_key, cat)

    # Audit optional summary.json / uat_26nov_matrix_summary.json against recomputed capabilities!
    for sum_name in (("run_summary.v2.json", "uat_26nov_matrix_summary.json") if audit_cached_summaries else ()):
        sum_path = run_dir / sum_name
        if not sum_path.is_file():
            continue
        sum_obj = json.loads(sum_path.read_text(encoding="utf-8"))
        claimed_caps = sum_obj.get("capabilities") or sum_obj.get("separate_target_coverage_status") or {}
        true_caps = recomputed_summary["capabilities"]
        for cap_key in (
            "chromium_browser_download_and_save_verified",
            "chromium_opfs_writable_handle_race_verified",
            "firefox_browser_download_and_save_verified",
            "login_pre_auth_zero_leak_verified",
        ):
            if claimed_caps.get(cap_key) is True and true_caps.get(cap_key) is not True:
                add_violation(
                    "UNSUPPORTED_CAPABILITY_CLAIM",
                    f"{sum_name} claims {cap_key}=True, but required scenarios/assertions were not satisfied",
                    summary_file=sum_name,
                    capability=cap_key,
                )
        if (
            claimed_caps.get("vercel_deployment_qualification_status") == "VERIFIED"
            and true_caps.get("vercel_deployment_qualification_status") != "VERIFIED"
        ):
            add_violation(
                "UNSUPPORTED_CAPABILITY_CLAIM",
                f"{sum_name} claims vercel_deployment_qualification_status='VERIFIED' without all 5 vercel.* scenarios satisfied",
                summary_file=sum_name,
                capability="vercel_deployment_qualification_status",
            )
        if sum_obj.get("all_planned_cells_satisfied") is True and not recomputed_summary["all_planned_cells_satisfied"]:
            add_violation(
                "UNSUPPORTED_RELEASE_COMPLETENESS_CLAIM",
                f"{sum_name} claims all_planned_cells_satisfied=True with outstanding/failed cells",
                summary_file=sum_name,
            )

    if require_all_planned_satisfied and not recomputed_summary["all_planned_cells_satisfied"]:
        add_violation(
            "INCOMPLETE_RELEASE_PROFILE",
            "Not all planned cells achieved PASS disposition",
            disposition_counts=recomputed_summary["disposition_counts"],
        )

    verification = {
        "passed": len(violations) == 0,
        "run_dir": str(run_dir),
        "candidate_digest": ledger_candidate,
        "violation_count": len(violations),
        "violations": violations,
        "recomputed_summary": recomputed_summary,
    }

    if include_cell_results:
        verification["cell_results"] = [
            {
                k: att.get(k)
                for k in (
                    "attempt_id",
                    "cell_key",
                    "scenario_id",
                    "automation_outcome",
                    "review_verdict",
                    "cell_disposition",
                    "environment_proof",
                    "observation",
                    "vlm_critique_advisory",
                )
            }
            | {"observed_picker_backend": observed_picker_backend(att)}
            for att in attempts_by_cell_key.values()
        ]
    return verification
