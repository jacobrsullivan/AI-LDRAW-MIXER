"""
Versioned Attempt Format (`schema_version = "2.0"`), Planned Cell Ledger, Disposition Rules,
and Strict Capability Derivation (`UAT/uat_harness/schema.py`).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .catalogue import (
    DuplicateCellKeyError,
    ScenarioCatalogue,
    ScenarioSpec,
    load_scenario_catalogue,
)

SCHEMA_VERSION_V2 = "2.0"

VALID_AUTOMATION_OUTCOMES = ("NOT_RUN", "INCOMPLETE", "BLOCKED", "FAIL", "PASS", "MANUAL")
VALID_REVIEW_VERDICTS = ("NOT_APPLICABLE", "PENDING_REVIEW", "PASS", "FAIL", "BLOCKED")
VALID_CELL_DISPOSITIONS = ("NOT_RUN", "INCOMPLETE", "BLOCKED", "PENDING_REVIEW", "FAIL", "PASS")
ADVISORY_VLM_PROVIDER_PROFILE = "LOCAL_MLX_VLM_CRITIQUE"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_mpd_sha256_from_bytes(data: bytes) -> Optional[str]:
    """
    Separately named canonical-text SHA-256 for LDraw `.mpd`/`.ldr` files where line-ending normalization
    or trailing newline differences are tracked distinctly from `raw_sha256` (`P0` finding #4).
    """
    try:
        txt = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    norm_lines = [ln.rstrip() for ln in txt.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    while norm_lines and norm_lines[-1] == "":
        norm_lines.pop()
    canonical = "\n".join(norm_lines) + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CellKey:
    candidate_digest: str
    scenario_id: str
    browser_os: str
    viewport: str
    target_profile: str
    evidence_method: str
    context_temperature: str = "COLD_FRESH_CONTEXT"
    provider_profile: str = "OFFLINE_DETERMINISTIC"

    def key_string(self) -> str:
        return "::".join(
            [
                self.candidate_digest,
                self.scenario_id,
                self.browser_os,
                self.viewport,
                self.target_profile,
                self.evidence_method,
                self.context_temperature,
                self.provider_profile,
            ]
        )

    def to_dict(self) -> Dict[str, str]:
        d = asdict(self)
        d["cell_key"] = self.key_string()
        return d


@dataclass
class PlannedCell:
    cell_key: CellKey
    priority: str
    related_findings: Tuple[str, ...]
    requires_human_review: bool
    responsible_reviewer_role: str
    applicability_reason: str
    mandatory_artifact_roles: Tuple[str, ...]
    required_assertions: Tuple[str, ...]
    status: str = "NOT_RUN"
    attempt_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cell_key": self.cell_key.key_string(),
            "key_fields": self.cell_key.to_dict(),
            "priority": self.priority,
            "related_findings": list(self.related_findings),
            "requires_human_review": self.requires_human_review,
            "responsible_reviewer_role": self.responsible_reviewer_role,
            "applicability_reason": self.applicability_reason,
            "mandatory_artifact_roles": list(self.mandatory_artifact_roles),
            "required_assertions": list(self.required_assertions),
            "status": self.status,
            "attempt_id": self.attempt_id,
        }


@dataclass
class ArtifactManifestEntry:
    attempt_id: str
    role: str
    rel_path: str
    bytes: int
    raw_sha256: str
    producing_step: str
    canonical_mpd_sha256: Optional[str] = None
    media_type: str = "application/octet-stream"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EnvironmentProof:
    requested_target: str
    observed_origin: str
    identity_verified: bool
    candidate_digest: str
    app_version: str = "UNKNOWN"
    kernel_version: str = "UNKNOWN"
    backend_sha256: str = "UNKNOWN"
    static_ui_index_sha256: str = "UNKNOWN"
    harness_commit: str = "UNKNOWN"
    runner_sha256: str = "UNKNOWN"
    fixture_hashes: Dict[str, str] = field(default_factory=dict)
    browser_family: str = "UNKNOWN"
    browser_version: str = "UNKNOWN"
    os_platform: str = "UNKNOWN"
    viewport: str = "UNKNOWN"
    device_input: str = "desktop_pointer_and_keyboard"
    context_temperature: str = "UNKNOWN"
    service_store_temperature: str = "UNKNOWN"
    parts_model_cache_state: str = "UNKNOWN"
    effective_ai_ldraw_data_dir: str = "UNKNOWN"
    effective_mixer_data_dir: str = "UNKNOWN"
    ldraw_library_present: str = "UNKNOWN"
    observed_picker_backend: Optional[str] = None
    active_providers: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TransitionProof:
    starting_document: str = "UNKNOWN"
    starting_revision: str = "UNKNOWN"
    action_utc: str = "UNKNOWN"
    admitted_job_id: Optional[str] = None
    terminal_status: str = "NONE"
    new_revision: str = "UNKNOWN"
    first_drawable_ms: Optional[float] = None
    complete_frame_ms: Optional[float] = None
    usable_save_ms: Optional[float] = None
    settled_piece_count: Optional[int] = None
    four_clocks: Dict[str, str] = field(default_factory=dict)
    event_order: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AttemptLineage:
    attempt_id: str
    prior_attempt_id: Optional[str] = None
    fault_injection_mode: str = "NONE"
    retry_reason: Optional[str] = None
    triage_category: str = "PRODUCT_OR_CLEAN_EXECUTION"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_planned_cells(
    *,
    candidate_digest: str,
    profile: str,
    browsers: Optional[Sequence[str]] = None,
    widths: Optional[Sequence[int]] = None,
    os_label: str = "macOS",
    provider_profile: str = "OFFLINE_DETERMINISTIC",
    scenarios_override: Optional[Sequence[ScenarioSpec]] = None,
    catalogue: Optional[ScenarioCatalogue] = None,
    include_out_of_band_release_cells: bool = False,
) -> List[PlannedCell]:
    """
    Freeze the expected cell set BEFORE execution (`P0` finding #1 & `Decision procedure`).
    """
    cat = catalogue or load_scenario_catalogue()
    prof_meta = cat.profiles["candidate" if profile == "all_release" else profile]
    use_browsers = list(browsers) if browsers is not None else list(prof_meta.get("default_browsers", ["chromium"]))
    use_widths = [int(w) for w in widths] if widths is not None else [int(w) for w in prof_meta.get("default_widths", [1440])]

    selected_specs = list(scenarios_override) if scenarios_override is not None else cat.scenarios_for_profile(profile)
    planned: List[PlannedCell] = []
    seen_keys: set[str] = set()

    def _append_cell(spec: ScenarioSpec, b_fam: str, w_px: int, prof_name: str, reason: str) -> None:
        ev_method = spec.evidence_method_for_browser(b_fam)
        target_os = "macOS" if prof_name == "installed" else os_label
        ck = CellKey(
            candidate_digest=candidate_digest,
            scenario_id=spec.scenario_id,
            browser_os=f"{b_fam}/{target_os}",
            viewport=f"{w_px}x900",
            target_profile=prof_name,
            evidence_method=ev_method,
            context_temperature="COLD_FRESH_CONTEXT",
            provider_profile=provider_profile,
        )
        ks = ck.key_string()
        if ks in seen_keys:
            raise DuplicateCellKeyError(f"Duplicate planned cell key generated: {ks}")
        seen_keys.add(ks)
        planned.append(
            PlannedCell(
                cell_key=ck,
                priority=spec.priority,
                related_findings=spec.related_findings,
                requires_human_review=spec.requires_human_review,
                responsible_reviewer_role=spec.responsible_reviewer_role,
                applicability_reason=reason,
                mandatory_artifact_roles=spec.mandatory_artifact_roles,
                required_assertions=spec.required_assertions,
                status="NOT_RUN",
            )
        )

    for spec in selected_specs:
        if spec.profiles == ("installed",):
            _append_cell(spec, "workstation_browser", 1440, "installed", "Required native OS file-picker qualification cell.")
        elif spec.profiles == ("deployed",):
            _append_cell(spec, "chromium", 1440, "deployed", "Required external deployed hosted-origin qualification cell.")
        elif spec.profiles == ("moderated",):
            _append_cell(spec, "moderated_session", 1440, "moderated", "Required moderated human participant study cell.")
        else:
            for b_fam in use_browsers:
                for w_px in use_widths:
                    _append_cell(
                        spec,
                        b_fam,
                        w_px,
                        profile if profile != "all_release" else spec.profiles[-1],
                        f"Selected by profile={profile!r} for {b_fam} at {w_px}x900.",
                    )

    if include_out_of_band_release_cells and profile != "all_release":
        for extra_prof in ("installed", "deployed", "moderated"):
            for spec in cat.scenarios_for_profile(extra_prof):
                b_fam = (
                    "workstation_browser"
                    if extra_prof == "installed"
                    else ("chromium" if extra_prof == "deployed" else "moderated_session")
                )
                target_os = "macOS" if extra_prof == "installed" else os_label
                ck_probe = CellKey(
                    candidate_digest=candidate_digest,
                    scenario_id=spec.scenario_id,
                    browser_os=f"{b_fam}/{target_os}",
                    viewport="1440x900",
                    target_profile=extra_prof,
                    evidence_method=spec.evidence_method_for_browser(b_fam),
                    context_temperature="COLD_FRESH_CONTEXT",
                    provider_profile=provider_profile if extra_prof != "deployed" else "DEPLOYED_CONFIG",
                )
                if ck_probe.key_string() not in seen_keys:
                    seen_keys.add(ck_probe.key_string())
                    planned.append(
                        PlannedCell(
                            cell_key=ck_probe,
                            priority=spec.priority,
                            related_findings=spec.related_findings,
                            requires_human_review=spec.requires_human_review,
                            responsible_reviewer_role=spec.responsible_reviewer_role,
                            applicability_reason=f"Out-of-band {extra_prof} release cell kept explicitly visible.",
                            mandatory_artifact_roles=spec.mandatory_artifact_roles,
                            required_assertions=spec.required_assertions,
                            status="NOT_RUN",
                        )
                    )

    return planned


def build_advisory_vlm_cells(
    *,
    planned_cells: Sequence[PlannedCell],
) -> List[PlannedCell]:
    """
    Build separate opt-in `LOCAL_MLX_VLM_CRITIQUE` advisory `PlannedCell` entries for visual-review
    browser cells WITHOUT altering the `76 / 76` `OFFLINE_DETERMINISTIC` release matrix denominator
    (`Issue #19b`, `Phase V3b`, `App. A A.4.7`).
    """
    advisory: List[PlannedCell] = []
    seen_adv: set[str] = set()
    for pc in planned_cells:
        if pc.cell_key.provider_profile != "OFFLINE_DETERMINISTIC":
            continue
        if not pc.requires_human_review:
            continue
        if pc.cell_key.target_profile in ("installed", "deployed", "moderated"):
            continue
        adv_ck = CellKey(
            candidate_digest=pc.cell_key.candidate_digest,
            scenario_id=pc.cell_key.scenario_id,
            browser_os=pc.cell_key.browser_os,
            viewport=pc.cell_key.viewport,
            target_profile=pc.cell_key.target_profile,
            evidence_method=pc.cell_key.evidence_method,
            context_temperature=pc.cell_key.context_temperature,
            provider_profile=ADVISORY_VLM_PROVIDER_PROFILE,
        )
        ks = adv_ck.key_string()
        if ks in seen_adv:
            continue
        seen_adv.add(ks)
        advisory.append(
            PlannedCell(
                cell_key=adv_ck,
                priority=pc.priority,
                related_findings=pc.related_findings,
                requires_human_review=False,
                responsible_reviewer_role="ADVISORY_AUTOMATED_VLM_PROBE",
                applicability_reason=(
                    "Opt-in advisory local MLX two-pass VLM critique cell "
                    "(non-gating; excluded from OFFLINE_DETERMINISTIC release denominator and human study counts)."
                ),
                mandatory_artifact_roles=("contact_sheet_6view",),
                required_assertions=(),
                status="NOT_RUN",
            )
        )
    return advisory


def compute_cell_disposition(
    *,
    automation_outcome: str,
    review_verdict: str,
    requires_human_review: bool,
    assertions: Sequence[Dict[str, Any]],
    required_assertion_names: Sequence[str],
    artifact_verification_passed: bool = True,
) -> str:
    """
    Compute release disposition (`NOT_RUN | INCOMPLETE | BLOCKED | PENDING_REVIEW | FAIL | PASS`).
    - Never allows review PASS to override a failed/blocked/incomplete automation run.
    - Never allows automation PASS to override a reviewer FAIL (preserving the 7 Nov-25 disagreements!).
    - Keeps mechanical passes that require human judgement in `PENDING_REVIEW` until signed by an operator.
    """
    if automation_outcome == "NOT_RUN":
        return "NOT_RUN"
    if automation_outcome == "INCOMPLETE":
        return "INCOMPLETE"
    if automation_outcome == "BLOCKED" or review_verdict == "BLOCKED":
        return "BLOCKED"
    if automation_outcome == "FAIL" or review_verdict == "FAIL":
        return "FAIL"
    if not artifact_verification_passed:
        return "FAIL"

    if automation_outcome == "MANUAL":
        if review_verdict == "PASS":
            return "PASS"
        if review_verdict in ("PENDING_REVIEW", "NOT_APPLICABLE"):
            return "PENDING_REVIEW"
        return "FAIL"

    # automation_outcome == "PASS"
    by_name = {str(a.get("name")): bool(a.get("passed")) for a in assertions}
    if required_assertion_names:
        for req_name in required_assertion_names:
            if not by_name.get(req_name, False):
                return "FAIL"
    elif assertions and not all(bool(a.get("passed")) for a in assertions):
        return "FAIL"

    if requires_human_review and review_verdict != "PASS":
        return "PENDING_REVIEW"
    return "PASS"


# Capability-to-scenario mapping so a login-only run NEVER sets save/download flags (`P0` finding #1)!
CHROMIUM_DOWNLOAD_SAVE_REQUIRED_SCENARIOS = (
    "save.rejected-open-clean-and-dirty",
    "save.dirty-refresh-and-guard",
    "restart.starter-sync-409-and-competing-writer",
)
FIREFOX_DOWNLOAD_SAVE_REQUIRED_SCENARIOS = (
    "save.rejected-open-clean-and-dirty",
    "save.dirty-refresh-and-guard",
    "restart.starter-sync-409-and-competing-writer",
)
VERCEL_QUALIFICATION_REQUIRED_SCENARIOS = (
    "vercel.showcase-all6-and-edge-cache",
    "vercel.sse-stream-build-and-stateless-repack",
    "vercel.stateless-pdf-booklet-budget-and-visual-audit",
    "vercel.payload-guards-photo-downscale-and-mesh-cap",
    "vercel.security-origin-rate-limit-and-telemetry",
)


def observed_picker_backend(attempt: Dict[str, Any]) -> str:
    backend = (attempt.get("environment_proof") or {}).get("observed_picker_backend")
    if backend:
        return str(backend)
    # Original v2 records stored the observed backend in their leading summary field.
    first_field = str(attempt.get("observed", "")).split(",", 1)[0]
    return first_field.removeprefix("backend=") if first_field.startswith("backend=") else "UNKNOWN"


def derive_capability_and_coverage_summary(
    planned_cells: Sequence[PlannedCell],
    attempts_by_cell_key: Dict[str, Dict[str, Any]],
    catalogue: Optional[ScenarioCatalogue] = None,
) -> Dict[str, Any]:
    """
    Derive capability flags strictly from the required scenarios, required assertions, and verified
    `evidence_method` / `browser_family` — NEVER from `any(browser == 'chromium' and status == 'PASS')`!
    """
    cat = catalogue or load_scenario_catalogue()
    counts = {k: 0 for k in VALID_CELL_DISPOSITIONS}
    satisfied_findings: Dict[str, List[str]] = {}
    pending_review_cells: List[str] = []
    unrun_cells: List[str] = []
    failed_cells: List[str] = []
    blocked_cells: List[str] = []
    incomplete_cells: List[str] = []

    # Track verified mechanical/disposition completions per `(scenario_id, browser_family, evidence_method)`
    verified_execs: List[Dict[str, Any]] = []

    for pcell in planned_cells:
        ks = pcell.cell_key.key_string()
        att = attempts_by_cell_key.get(ks)
        if att is None:
            disp = "NOT_RUN"
        else:
            disp = str(att.get("cell_disposition") or "NOT_RUN")
        counts[disp] = counts.get(disp, 0) + 1
        if disp == "NOT_RUN":
            unrun_cells.append(ks)
        elif disp == "PENDING_REVIEW":
            pending_review_cells.append(ks)
        elif disp == "FAIL":
            failed_cells.append(ks)
        elif disp == "BLOCKED":
            blocked_cells.append(ks)
        elif disp == "INCOMPLETE":
            incomplete_cells.append(ks)

        if att is not None:
            env = att.get("environment_proof") or {}
            b_fam = str(env.get("browser_family") or pcell.cell_key.browser_os.split("/", 1)[0]).lower()
            ev_meth = str(pcell.cell_key.evidence_method)
            if pcell.cell_key.scenario_id == "save.switch-document-during-write":
                backend = observed_picker_backend(att)
                ev_meth = "chromium_opfs" if backend == "OPFS_FILESYSTEM_FILE_HANDLE" and b_fam == "chromium" else backend
            assertions = list(att.get("assertions") or [])
            spec = cat.by_id.get(pcell.cell_key.scenario_id)
            req_asserts = list(spec.required_assertions) if spec else []
            by_a = {str(a.get("name")): bool(a.get("passed")) for a in assertions}
            mech_ok = (
                str(att.get("automation_outcome")) == "PASS"
                and bool(att.get("artifact_verification_passed", True))
                and all(by_a.get(rn, False) for rn in req_asserts)
            )
            verified_execs.append(
                {
                    "cell_key": ks,
                    "scenario_id": pcell.cell_key.scenario_id,
                    "browser_family": b_fam,
                    "evidence_method": ev_meth,
                    "mechanical_passed": mech_ok,
                    "cell_disposition": disp,
                    "assertions_by_name": by_a,
                }
            )
            if disp == "PASS":
                for fid in pcell.related_findings:
                    satisfied_findings.setdefault(fid, []).append(ks)

    def _has_mech_pass(scen_id: str, browser_fam: str, ev_method: Optional[str] = None) -> bool:
        for ex in verified_execs:
            if ex["scenario_id"] == scen_id and ex["browser_family"] == browser_fam and ex["mechanical_passed"]:
                if ev_method is None or ex["evidence_method"] == ev_method:
                    return True
        return False

    def _has_disp_pass(scen_id: str, ev_method: Optional[str] = None) -> bool:
        for ex in verified_execs:
            if ex["scenario_id"] == scen_id and ex["cell_disposition"] == "PASS":
                if ev_method is None or ex["evidence_method"] == ev_method:
                    return True
        return False

    chromium_save_ok = all(
        _has_mech_pass(sid, "chromium", "browser_download") for sid in CHROMIUM_DOWNLOAD_SAVE_REQUIRED_SCENARIOS
    )
    firefox_save_ok = all(
        _has_mech_pass(sid, "firefox", "browser_download") for sid in FIREFOX_DOWNLOAD_SAVE_REQUIRED_SCENARIOS
    )
    chromium_opfs_ok = _has_mech_pass("save.switch-document-during-write", "chromium", "chromium_opfs")
    login_zero_leak_ok = any(
        ex["scenario_id"] == "recovery.auth-valid-and-invalid-first" and ex["mechanical_passed"]
        for ex in verified_execs
    )
    native_picker_ok = _has_disp_pass("save.native-workstation-picker", "native_os_picker")
    vercel_profile_ok = all(
        any(
            ex["scenario_id"] == req_s and ex["mechanical_passed"] and ex["cell_disposition"] == "PASS"
            for ex in verified_execs
        )
        for req_s in VERCEL_QUALIFICATION_REQUIRED_SCENARIOS
    )
    vercel_external_https_ok = vercel_profile_ok and all(
        any(
            ex["scenario_id"] == req_s
            and ex["mechanical_passed"]
            and ex["cell_disposition"] == "PASS"
            and str(
                ((attempts_by_cell_key.get(ex.get("cell_key", "")) or {}).get("environment_proof") or {}).get(
                    "observed_origin", ""
                )
            ).startswith("https://")
            for ex in verified_execs
        )
        for req_s in VERCEL_QUALIFICATION_REQUIRED_SCENARIOS
    )
    hosted_origin_ok = _has_disp_pass("deployed.disposable-hosted-smoke", "hosted_session") or vercel_external_https_ok

    total_planned = len(planned_cells)
    all_planned_dispositions_pass = total_planned > 0 and counts.get("PASS", 0) == total_planned
    all_executed_automated_passed = (
        total_planned > 0
        and counts.get("FAIL", 0) == 0
        and counts.get("BLOCKED", 0) == 0
        and counts.get("INCOMPLETE", 0) == 0
        and counts.get("NOT_RUN", 0) == 0
    )

    return {
        "schema_version": SCHEMA_VERSION_V2,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "planned_cell_count": total_planned,
        "disposition_counts": counts,
        "all_planned_cells_satisfied": all_planned_dispositions_pass,
        "all_planned_automated_checks_passed": all_executed_automated_passed,
        "unrun_cells": unrun_cells,
        "pending_review_cells": pending_review_cells,
        "failed_cells": failed_cells,
        "blocked_cells": blocked_cells,
        "incomplete_cells": incomplete_cells,
        "satisfied_findings": satisfied_findings,
        "capabilities": {
            "login_pre_auth_zero_leak_verified": login_zero_leak_ok,
            "chromium_browser_download_and_save_verified": chromium_save_ok,
            "chromium_opfs_writable_handle_race_verified": chromium_opfs_ok,
            "firefox_browser_download_and_save_verified": firefox_save_ok,
            "native_macos_os_save_dialog_status": (
                "VERIFIED" if native_picker_ok else "PENDING_OPERATOR_INTERACTIVE_TARGET"
            ),
            "external_hosted_origin_status": (
                "VERIFIED" if hosted_origin_ok else "PENDING_DEPLOYED_HOST_TARGET"
            ),
            "vercel_deployment_qualification_status": (
                "VERIFIED" if vercel_profile_ok else "PENDING_VERCEL_PROFILE_RUN"
            ),
            "human_recognition_status": (
                "MEASURED" if _has_disp_pass("study.blinded-recognition", "moderated_study") else "UNMEASURED"
            ),
            "first_time_usability_status": (
                "MEASURED" if _has_disp_pass("study.first-time-usability", "moderated_study") else "UNMEASURED"
            ),
            "physical_validation_status": "UNKNOWN",
            "release_signoff_gate_status": (
                "READY_FOR_RELEASE_OWNER_SIGNATURE"
                if all_planned_dispositions_pass and native_picker_ok and hosted_origin_ok
                else "OPEN_PENDING_OUTSTANDING_CELLS_AND_REVIEWS"
            ),
        },
    }
