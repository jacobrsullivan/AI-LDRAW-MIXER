"""
Fail-Closed Final Result Delivery & Strict Versioned Bundle Verification Service (`verification/artifact_delivery.py`).

Guarantees (`F03`, `N03`, `N06`, `N07`, `A01`, `A02`, `R02`, `R03`):
  1. NO orchestration route (`Route A`, `Route B`, `UC5` edit/repair, or Stage-B fallback) can construct
     a `SUCCEEDED` or `CERTIFIED_PARTIAL` `ArchitectResult` when `FinalArtifactGateOutcome.passed` is `False`
     or when `VerifiedConstraintContext` contradicts `InventoryLedgerReport`.
  2. Persisted `.bundle.json` (`bundle_version = "3.0"`) binds a mandatory `VerifiedConstraintContext`
     (`constraint_context_sha256`), separate `inventory_input_snapshot_sha256` and `inventory_ledger_sha256`,
     external `<stem>.sidecar.json` + embedded `instance_sidecar_json`, and `imported_edit_evidence`.
  3. Standalone `verify_persisted_artifact_bundle()` validates strict Pydantic bundle schemas
     (`COMPLETE_V3_BUNDLE`, opt-in `LEGACY_V2_BUNDLE`, or opt-in `STANDALONE_MPD_CERT_PAIR`) with zero
     presence-conditioned digest skips and zero synthetic `OPEN_CATALOG` fallbacks.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple
import zipfile
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CameraRegistrationSpec,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    FoundationPolicySpec,
    ImportedEditEvidence,
    IntentInterpretation,
    InventoryInputSnapshot,
    InventoryLedgerReport,
    LocalityPolicy,
    ModelLicensePolicy,
    ProvenanceManifest,
    SuggestedPartAddition,
    TargetFidelityRecord,
    TerminalStatus,
    VerificationLevel,
    VerifiedConstraintContext,
    VisualCritiqueScores,
)
from mixer_architect.identity_and_locks import compute_scene_revision
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.final_artifact_gate import (
    FinalArtifactGateOutcome,
    verify_and_seal_final_artifact,
)
from mixer_architect.verification.target_fidelity import verify_target_fidelity_record_replay


class PersistedArtifactBundleV3_1(BaseModel):
    """Strict `v3.1` persisted bundle schema (`Phase Y3.1`, mandatory intent interpretation & target fidelity)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle_version: Literal["3.1"] = "3.1"
    mpd_sha256: str = Field(min_length=64, max_length=64)
    certificate_artifact_sha256: str = Field(min_length=64, max_length=64)
    sidecar_sha256: str = Field(min_length=64, max_length=64)
    constraint_context_sha256: str = Field(min_length=64, max_length=64)
    inventory_input_snapshot_sha256: str = Field(min_length=64, max_length=64)
    inventory_ledger_sha256: str = Field(min_length=64, max_length=64)
    inventory_snapshot_sha256: str = Field(min_length=64, max_length=64)
    intent_interpretation_sha256: str = Field(min_length=64, max_length=64)
    target_fidelity_sha256: str = Field(min_length=64, max_length=64)
    scene_revision: str = Field(min_length=5)
    cert_profile: CertificationProfile
    foundation_policy: FoundationPolicySpec
    baseplate_in_bom: bool = True
    catalog_license_policy: CatalogLicensePolicy
    model_license_policy: ModelLicensePolicy
    locality_policy: LocalityPolicy
    locked_instance_ids: Tuple[str, ...] = ()
    constraint_context: VerifiedConstraintContext
    inventory_input_snapshot: InventoryInputSnapshot
    certificate_path: str = Field(min_length=1)
    sidecar_path: str = Field(min_length=1)
    instance_sidecar_json: Dict[str, Any]
    inventory_ledger: InventoryLedgerReport
    imported_edit_evidence: Optional[ImportedEditEvidence] = None
    intent_interpretation: IntentInterpretation
    target_fidelity: TargetFidelityRecord
    visual_scores: VisualCritiqueScores = Field(default_factory=VisualCritiqueScores)
    core_skin_exposure_map: Dict[str, str] = Field(default_factory=dict)
    provenance_manifest: ProvenanceManifest
    active_providers: Dict[str, str] = Field(default_factory=dict)
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    physical_validation_status: str = "UNKNOWN"
    landmark_substitutions_or_omissions: Tuple[str, ...] = ()
    quarantined_kit_molds_skipped: Tuple[str, ...] = ()
    provider_selection_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    vlm_evaluated: bool = False
    human_recognition_status: str = "UNMEASURED"


class PersistedArtifactBundleV3(BaseModel):
    """Strict `v3.0` persisted bundle schema (`W1.3`, zero optional mandatory members)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle_version: Literal["3.0"] = "3.0"
    mpd_sha256: str = Field(min_length=64, max_length=64)
    certificate_artifact_sha256: str = Field(min_length=64, max_length=64)
    sidecar_sha256: str = Field(min_length=64, max_length=64)
    constraint_context_sha256: str = Field(min_length=64, max_length=64)
    inventory_input_snapshot_sha256: str = Field(min_length=64, max_length=64)
    inventory_ledger_sha256: str = Field(min_length=64, max_length=64)
    inventory_snapshot_sha256: str = Field(min_length=64, max_length=64)
    scene_revision: str = Field(min_length=5)
    cert_profile: CertificationProfile
    foundation_policy: FoundationPolicySpec
    baseplate_in_bom: bool = True
    catalog_license_policy: CatalogLicensePolicy
    model_license_policy: ModelLicensePolicy
    locality_policy: LocalityPolicy
    locked_instance_ids: Tuple[str, ...] = ()
    constraint_context: VerifiedConstraintContext
    inventory_input_snapshot: InventoryInputSnapshot
    certificate_path: str = Field(min_length=1)
    sidecar_path: str = Field(min_length=1)
    instance_sidecar_json: Dict[str, Any]
    inventory_ledger: InventoryLedgerReport
    imported_edit_evidence: Optional[ImportedEditEvidence] = None
    provenance_manifest: ProvenanceManifest
    active_providers: Dict[str, str] = Field(default_factory=dict)
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    physical_validation_status: str = "UNKNOWN"
    landmark_substitutions_or_omissions: Tuple[str, ...] = ()
    quarantined_kit_molds_skipped: Tuple[str, ...] = ()
    provider_selection_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    vlm_evaluated: bool = False
    human_recognition_status: str = "UNMEASURED"


class PersistedArtifactBundleV2(BaseModel):
    """Strict `v2.0` legacy bundle schema (`W1.3`, requires all `v2.0` members when `--allow-legacy-v2` is set)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle_version: Literal["2.0"]
    mpd_sha256: str = Field(min_length=64, max_length=64)
    certificate_artifact_sha256: str = Field(min_length=64, max_length=64)
    sidecar_sha256: str = Field(min_length=64, max_length=64)
    inventory_snapshot_sha256: str = Field(min_length=64, max_length=64)
    scene_revision: str = Field(min_length=5)
    cert_profile: CertificationProfile
    foundation_policy: FoundationPolicySpec
    catalog_license_policy: CatalogLicensePolicy
    model_license_policy: ModelLicensePolicy
    locality_policy: LocalityPolicy
    locked_instance_ids: Tuple[str, ...] = ()
    inventory_input_snapshot: InventoryInputSnapshot
    certificate_path: str = Field(min_length=1)
    sidecar_path: str = Field(min_length=1)
    instance_sidecar_json: Dict[str, Any]
    inventory_ledger: InventoryLedgerReport
    imported_edit_evidence: Optional[ImportedEditEvidence] = None
    provenance_manifest: ProvenanceManifest
    active_providers: Dict[str, str] = Field(default_factory=dict)
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    physical_validation_status: str = "UNKNOWN"
    landmark_substitutions_or_omissions: Tuple[str, ...] = ()
    quarantined_kit_molds_skipped: Tuple[str, ...] = ()
    provider_selection_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    vlm_evaluated: bool = False
    human_recognition_status: str = "UNMEASURED"


def _check_snapshot_matches_ledger(
    snapshot: InventoryInputSnapshot,
    catalog_policy: CatalogLicensePolicy,
    ledger: InventoryLedgerReport,
) -> Optional[str]:
    try:
        base_rep = SceneInventoryLedger(snapshot, catalog_policy, retained_scene_mpd=None).to_report()
    except Exception as exc:
        return f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: invalid inventory_input_snapshot ({exc})"
    if ledger.mode != snapshot.mode:
        return f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.mode={ledger.mode!r} != snapshot.mode={snapshot.mode!r}"
    if ledger.is_total_stock != snapshot.is_total_stock:
        return (
            f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.is_total_stock={ledger.is_total_stock!r} "
            f"!= snapshot.is_total_stock={snapshot.is_total_stock!r}"
        )
    if ledger.supplied != base_rep.supplied:
        return "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.supplied does not match request inventory_snapshot"
    if ledger.usable_under_policy != base_rep.usable_under_policy:
        return "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.usable_under_policy does not match request inventory_snapshot"
    if ledger.policy_excluded_items != base_rep.policy_excluded_items:
        return "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.policy_excluded_items does not match request inventory_snapshot"
    if ledger.unknown_or_sticker_items != base_rep.unknown_or_sticker_items:
        return "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.unknown_or_sticker_items does not match request inventory_snapshot"
    return None


def build_verified_architect_result(
    *,
    request: ArchitectRequest,
    job_id: str,
    gate_outcome: FinalArtifactGateOutcome,
    intended_status: TerminalStatus,
    success_reason: str,
    intent_interpretation: Optional[IntentInterpretation] = None,
    target_fidelity: Optional[TargetFidelityRecord] = None,
    visual_scores: Optional[VisualCritiqueScores] = None,
    inventory_ledger: Optional[InventoryLedgerReport] = None,
    achieved_predicates: Sequence[str] = (),
    unmet_predicates: Sequence[str] = (),
    heuristic_suggested_additions: Sequence[SuggestedPartAddition] = (),
    active_providers: Optional[Dict[str, str]] = None,
    provider_selection_diagnostics: Optional[Dict[str, Any]] = None,
    landmark_substitutions_or_omissions: Sequence[str] = (),
    quarantined_kit_molds_skipped: Sequence[str] = (),
    requested_dims_studs_plates: Optional[Tuple[int, int, int]] = None,
    achieved_dims_studs_plates: Optional[Tuple[int, int, int]] = None,
    vlm_evaluated: bool = False,
    core_skin_exposure_map: Optional[Dict[str, str]] = None,
    camera_registration: Optional[CameraRegistrationSpec] = None,
    reprojection_metrics: Optional[Dict[str, float]] = None,
    candidates_evaluated: int = 1,
    refinement_iterations_used: int = 1,
    llm_vlm_calls_used: int = 0,
    is_cold_start: bool = False,
    peak_phys_footprint_mb: float = 0.0,
    stage_timings_ms: Optional[Dict[str, float]] = None,
) -> ArchitectResult:
    """
    Construct a terminal `ArchitectResult` strictly gated on `gate_outcome.passed`,
    `provenance_manifest`, and `VerifiedConstraintContext` consistency (`F03`, `W1.1`–`W1.2`).
    """
    eff_providers = dict(active_providers or {})
    eff_timings = dict(stage_timings_ms or {})

    eff_ledger = inventory_ledger or SceneInventoryLedger(
        request.inventory_snapshot, request.catalog_license_policy
    ).to_report()

    snap_mismatch = (
        _check_snapshot_matches_ledger(request.inventory_snapshot, request.catalog_license_policy, eff_ledger)
        if gate_outcome.passed
        else None
    )

    if not gate_outcome.passed or gate_outcome.provenance_manifest is None or snap_mismatch is not None:
        all_reasons = list(gate_outcome.reasons)
        if snap_mismatch is not None:
            all_reasons.append(snap_mismatch)
        reasons_str = "; ".join(all_reasons) if all_reasons else "Final Artifact Gate failed"
        return ArchitectResult(
            request_id=request.request_id,
            job_id=job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Final Artifact Gate rejected build: {reasons_str}",
            new_scene_revision=None,
            cert_profile=request.required_cert_profile,
            mpd_text=None,
            instance_sidecar_json=None,
            certificate_json=None,
            dat_alignment_status=gate_outcome.dat_alignment_status,
            physical_validation_status="UNKNOWN",
            dat_alignment_diagnostics=dict(gate_outcome.dat_alignment_diagnostics),
            landmark_substitutions_or_omissions=tuple(landmark_substitutions_or_omissions),
            quarantined_kit_molds_skipped=tuple(quarantined_kit_molds_skipped),
            requested_dims_studs_plates=requested_dims_studs_plates,
            achieved_dims_studs_plates=None,
            achieved_predicates=tuple(achieved_predicates),
            unmet_predicates=tuple(unmet_predicates),
            intent_interpretation=intent_interpretation,
            target_fidelity=None,
            visual_scores=visual_scores,
            inventory_ledger=inventory_ledger,
            heuristic_suggested_additions=tuple(heuristic_suggested_additions),
            provenance_manifest=None,
            imported_edit_evidence=None,
            active_providers=eff_providers,
            provider_selection_diagnostics=dict(provider_selection_diagnostics or {}),
            vlm_evaluated=bool(vlm_evaluated),
            candidates_evaluated=candidates_evaluated,
            refinement_iterations_used=refinement_iterations_used,
            llm_vlm_calls_used=llm_vlm_calls_used,
            is_cold_start=is_cold_start,
            peak_phys_footprint_mb=peak_phys_footprint_mb,
            stage_timings_ms=eff_timings,
        )

    ctx = VerifiedConstraintContext.from_request(
        request, imported_edit_evidence=gate_outcome.imported_edit_evidence
    )
    ctx_sha = ctx.sha256()
    inp_sha = ctx.inventory_input_snapshot_sha256()
    led_sha = hashlib.sha256(eff_ledger.model_dump_json().encode("utf-8")).hexdigest()

    prov = gate_outcome.provenance_manifest.model_copy(
        update={
            "constraint_context_sha256": ctx_sha,
            "inventory_input_snapshot_sha256": inp_sha,
            "inventory_snapshot_sha256": inp_sha,
            "inventory_ledger_sha256": led_sha,
        }
    )

    new_rev = compute_scene_revision(gate_outcome.stamped_mpd_text, gate_outcome.instance_sidecar_json)
    return ArchitectResult(
        request_id=request.request_id,
        job_id=job_id,
        terminal_status=intended_status,
        stopping_reason=success_reason,
        new_scene_revision=new_rev,
        cert_profile=request.required_cert_profile,
        constraint_context=ctx,
        constraint_context_sha256=ctx_sha,
        mpd_text=gate_outcome.stamped_mpd_text,
        instance_sidecar_json=gate_outcome.instance_sidecar_json,
        certificate_json=gate_outcome.certificate_json,
        dat_alignment_status=gate_outcome.dat_alignment_status,
        physical_validation_status="UNKNOWN",
        dat_alignment_diagnostics=dict(gate_outcome.dat_alignment_diagnostics),
        landmark_substitutions_or_omissions=tuple(landmark_substitutions_or_omissions),
        quarantined_kit_molds_skipped=tuple(quarantined_kit_molds_skipped),
        requested_dims_studs_plates=requested_dims_studs_plates,
        achieved_dims_studs_plates=achieved_dims_studs_plates,
        achieved_predicates=tuple(achieved_predicates),
        unmet_predicates=tuple(unmet_predicates),
        intent_interpretation=intent_interpretation,
        target_fidelity=target_fidelity,
        visual_scores=visual_scores,
        inventory_ledger=eff_ledger,
        heuristic_suggested_additions=tuple(heuristic_suggested_additions),
        provenance_manifest=prov,
        imported_edit_evidence=gate_outcome.imported_edit_evidence,
        active_providers=eff_providers,
        provider_selection_diagnostics=dict(provider_selection_diagnostics or {}),
        vlm_evaluated=bool(vlm_evaluated),
        human_recognition_status="UNMEASURED",
        core_skin_exposure_map=dict(core_skin_exposure_map or {}),
        camera_registration=camera_registration,
        reprojection_metrics=dict(reprojection_metrics or {}),
        candidates_evaluated=candidates_evaluated,
        refinement_iterations_used=refinement_iterations_used,
        llm_vlm_calls_used=llm_vlm_calls_used,
        is_cold_start=is_cold_start,
        peak_phys_footprint_mb=peak_phys_footprint_mb,
        stage_timings_ms=eff_timings,
    )


def write_persisted_artifact_bundle(
    output_mpd: Path,
    req: ArchitectRequest,
    res: ArchitectResult,
) -> Optional[Path]:
    """
    Persist `<output>.mpd`, `<output>.cert.json`, `<output>.sidecar.json`, and `<output>.bundle.json`
    (`bundle_version = "3.0"`) binding `VerifiedConstraintContext`, separate input/ledger digests,
    mandatory external sidecar parity, and `imported_edit_evidence` (`W1.1`–`W1.3`).
    """
    if res.mpd_text is None:
        return None
    if (
        res.certificate_json is None
        or res.instance_sidecar_json is None
        or res.inventory_ledger is None
        or res.provenance_manifest is None
        or res.constraint_context is None
        or not res.constraint_context_sha256
        or not res.new_scene_revision
    ):
        raise ValueError(
            "write_persisted_artifact_bundle requires a complete certified ArchitectResult "
            "(certificate_json, instance_sidecar_json, inventory_ledger, provenance_manifest, "
            "constraint_context, constraint_context_sha256, and new_scene_revision)."
        )

    output_mpd.parent.mkdir(parents=True, exist_ok=True)
    output_mpd.write_text(res.mpd_text, encoding="utf-8")

    cert_path = output_mpd.with_suffix(".cert.json")
    cert_path.write_text(json.dumps(res.certificate_json, indent=2), encoding="utf-8")
    cert_sha = hashlib.sha256(json.dumps(res.certificate_json, sort_keys=True).encode("utf-8")).hexdigest()

    sidecar_path = output_mpd.with_suffix(".sidecar.json")
    sidecar_path.write_text(json.dumps(res.instance_sidecar_json, indent=2, sort_keys=True), encoding="utf-8")
    sidecar_sha = hashlib.sha256(
        json.dumps(res.instance_sidecar_json, sort_keys=True).encode("utf-8")
    ).hexdigest()

    ctx = res.constraint_context
    ctx_sha = ctx.sha256()
    inp_sha = ctx.inventory_input_snapshot_sha256()
    led_sha = hashlib.sha256(res.inventory_ledger.model_dump_json().encode("utf-8")).hexdigest()
    mpd_sha = hashlib.sha256(res.mpd_text.encode("utf-8")).hexdigest()

    if res.intent_interpretation is not None and res.target_fidelity is not None:
        eff_vis = res.visual_scores or res.target_fidelity.visual_scores
        eff_tf = (
            res.target_fidelity
            if res.target_fidelity.delivered_mpd_sha256 == mpd_sha
            else res.target_fidelity.model_copy(update={"delivered_mpd_sha256": mpd_sha})
        )
        bundle_model: PersistedArtifactBundleV3_1 | PersistedArtifactBundleV3 = PersistedArtifactBundleV3_1(
            bundle_version="3.1",
            mpd_sha256=mpd_sha,
            certificate_artifact_sha256=cert_sha,
            sidecar_sha256=sidecar_sha,
            constraint_context_sha256=ctx_sha,
            inventory_input_snapshot_sha256=inp_sha,
            inventory_ledger_sha256=led_sha,
            inventory_snapshot_sha256=inp_sha,
            intent_interpretation_sha256=res.intent_interpretation.sha256(),
            target_fidelity_sha256=eff_tf.sha256(),
            scene_revision=res.new_scene_revision,
            cert_profile=res.cert_profile,
            foundation_policy=ctx.foundation_policy,
            baseplate_in_bom=ctx.baseplate_in_bom,
            catalog_license_policy=ctx.catalog_license_policy,
            model_license_policy=ctx.model_license_policy,
            locality_policy=req.locality_policy,
            locked_instance_ids=ctx.locked_instance_ids,
            constraint_context=ctx,
            inventory_input_snapshot=ctx.inventory_input_snapshot,
            certificate_path=cert_path.name,
            sidecar_path=sidecar_path.name,
            instance_sidecar_json=res.instance_sidecar_json,
            inventory_ledger=res.inventory_ledger,
            imported_edit_evidence=res.imported_edit_evidence,
            intent_interpretation=res.intent_interpretation,
            target_fidelity=eff_tf,
            visual_scores=eff_vis,
            core_skin_exposure_map=res.core_skin_exposure_map,
            provenance_manifest=res.provenance_manifest,
            active_providers=res.active_providers,
            dat_alignment_status=res.dat_alignment_status,
            physical_validation_status=res.physical_validation_status,
            landmark_substitutions_or_omissions=res.landmark_substitutions_or_omissions,
            quarantined_kit_molds_skipped=res.quarantined_kit_molds_skipped,
            provider_selection_diagnostics=res.provider_selection_diagnostics,
            vlm_evaluated=res.vlm_evaluated,
            human_recognition_status=res.human_recognition_status,
        )
    else:
        bundle_model = PersistedArtifactBundleV3(
            bundle_version="3.0",
            mpd_sha256=mpd_sha,
            certificate_artifact_sha256=cert_sha,
            sidecar_sha256=sidecar_sha,
            constraint_context_sha256=ctx_sha,
            inventory_input_snapshot_sha256=inp_sha,
            inventory_ledger_sha256=led_sha,
            inventory_snapshot_sha256=inp_sha,
            scene_revision=res.new_scene_revision,
            cert_profile=res.cert_profile,
            foundation_policy=ctx.foundation_policy,
            baseplate_in_bom=ctx.baseplate_in_bom,
            catalog_license_policy=ctx.catalog_license_policy,
            model_license_policy=ctx.model_license_policy,
            locality_policy=req.locality_policy,
            locked_instance_ids=ctx.locked_instance_ids,
            constraint_context=ctx,
            inventory_input_snapshot=ctx.inventory_input_snapshot,
            certificate_path=cert_path.name,
            sidecar_path=sidecar_path.name,
            instance_sidecar_json=res.instance_sidecar_json,
            inventory_ledger=res.inventory_ledger,
            imported_edit_evidence=res.imported_edit_evidence,
            provenance_manifest=res.provenance_manifest,
            active_providers=res.active_providers,
            dat_alignment_status=res.dat_alignment_status,
            physical_validation_status=res.physical_validation_status,
            landmark_substitutions_or_omissions=res.landmark_substitutions_or_omissions,
            quarantined_kit_molds_skipped=res.quarantined_kit_molds_skipped,
            provider_selection_diagnostics=res.provider_selection_diagnostics,
            vlm_evaluated=res.vlm_evaluated,
            human_recognition_status=res.human_recognition_status,
        )
    bundle_path = output_mpd.with_suffix(".bundle.json")
    bundle_path.write_text(
        json.dumps(bundle_model.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )
    return bundle_path


def repack_verified_bundle_components_to_mixer_zip(
    *,
    stem: str,
    mpd_text: str,
    cert_json_text: str,
    sidecar_json_text: str,
    bundle_json_text: str,
    allow_legacy_v2: bool = False,
) -> bytes:
    """
    Re-verify 4 persisted bundle components (`3.1`, `3.0`, or opt-in `2.0`) fail-closed on the server
    and package them into a deterministic `.mixer.zip` WITHOUT synthesizing missing historical `3.0` fields
    or requiring any producing `job_id` on disk (`Phase Y3.1` & `Y3.3`).
    """
    clean_stem = Path(stem).stem or "model"
    for suf in (".mixer", ".bundle", ".cert", ".sidecar"):
        if clean_stem.lower().endswith(suf):
            clean_stem = clean_stem[: -len(suf)] or "model"

    with tempfile.TemporaryDirectory(prefix="mixer_repack_") as td:
        td_p = Path(td)
        mpd_p = td_p / f"{clean_stem}.mpd"
        cert_p = td_p / f"{clean_stem}.cert.json"
        side_p = td_p / f"{clean_stem}.sidecar.json"
        bun_p = td_p / f"{clean_stem}.bundle.json"

        mpd_p.write_text(mpd_text, encoding="utf-8")
        cert_p.write_text(cert_json_text, encoding="utf-8")
        side_p.write_text(sidecar_json_text, encoding="utf-8")
        bun_p.write_text(bundle_json_text, encoding="utf-8")

        passed, summary = verify_persisted_artifact_bundle(
            mpd_p,
            cert_path=cert_p,
            bundle_path=bun_p,
            allow_legacy_v2=allow_legacy_v2,
        )
        if not passed:
            reasons = "; ".join(str(r) for r in (summary.get("reasons") or ["Bundle verification failed"]))
            raise ValueError(f"REPACK_VERIFICATION_FAILED: {reasons}")

        return pack_persisted_bundle_to_mixer_zip(mpd_p)


def pack_persisted_bundle_to_mixer_zip(output_mpd: Path) -> bytes:
    """
    Package `<stem>.mpd`, `<stem>.cert.json`, `<stem>.sidecar.json`, and `<stem>.bundle.json` into a
    deterministic self-contained `.mixer.zip` archive (`Phase X4.1`, accepted identically by CLI `verify`
    and Studio `Open model…`!).
    """
    cert_path = output_mpd.with_suffix(".cert.json")
    sidecar_path = output_mpd.with_suffix(".sidecar.json")
    bundle_path = output_mpd.with_suffix(".bundle.json")
    for req_p in (output_mpd, cert_path, sidecar_path, bundle_path):
        if not req_p.is_file():
            raise FileNotFoundError(f"Missing required bundle member for .mixer.zip: {req_p}")

    buf = io.BytesIO()
    fixed_dt = (2026, 11, 22, 0, 0, 0)
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for member_p in (output_mpd, cert_path, sidecar_path, bundle_path):
            zi = zipfile.ZipInfo(filename=member_p.name, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, member_p.read_bytes())
    return buf.getvalue()


def pack_result_to_mixer_zip_bytes(stem: str, req: ArchitectRequest, res: ArchitectResult) -> bytes:
    """Write `res` to a clean temporary directory and return self-contained `.mixer.zip` bytes."""
    clean_stem = Path(stem).stem or "model"
    with tempfile.TemporaryDirectory(prefix="mixer_zip_pack_") as td:
        mpd_p = Path(td) / f"{clean_stem}.mpd"
        write_persisted_artifact_bundle(mpd_p, req, res)
        return pack_persisted_bundle_to_mixer_zip(mpd_p)


def verify_and_unpack_mixer_zip_bytes(
    zip_bytes: bytes,
    *,
    allow_legacy_v2: bool = False,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Safely extract a `.mixer.zip` archive in an isolated temp directory (rejecting path traversal,
    zip bombs > 64 MiB, or missing companions) and run full `verify_persisted_artifact_bundle()`.
    Returns `(passed, summary_with_unpacked_payloads)`.
    """
    max_total_uncompressed = 64 * 1024 * 1024
    max_zip_members = 16
    chunk_size = 64 * 1024
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except Exception as exc:
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"MALFORMED_MIXER_ZIP: {exc}"],
        }

    with zf, tempfile.TemporaryDirectory(prefix="mixer_zip_verify_") as td:
        td_path = Path(td).resolve()
        total_bytes = 0
        member_count = 0
        mpd_candidates: List[Path] = []
        for info in zf.infolist():
            unix_mode = (int(info.external_attr) >> 16) & 0o170000
            if unix_mode == 0o120000:
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": [f"UNSAFE_ZIP_SYMLINK_MEMBER: {info.filename!r}"],
                }
            if info.is_dir():
                continue
            member_count += 1
            if member_count > max_zip_members:
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": [f"ZIP_TOO_MANY_MEMBERS: archive exceeds {max_zip_members} file limit."],
                }
            raw_name = info.filename.replace("\\", "/").lstrip("/")
            if "/" in raw_name or ".." in raw_name or not raw_name:
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": [f"UNSAFE_ZIP_MEMBER_PATH: {info.filename!r}"],
                }
            if int(info.file_size) > max_total_uncompressed:
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": ["ZIP_PAYLOAD_EXCEEDS_LIMIT: uncompressed size exceeds 64 MiB."],
                }
            out_f = (td_path / raw_name).resolve()
            if not out_f.is_relative_to(td_path):
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": [f"UNSAFE_ZIP_MEMBER_PATH: {info.filename!r}"],
                }
            try:
                with zf.open(info, mode="r") as src_fp, out_f.open("wb") as dst_fp:
                    while True:
                        chunk = src_fp.read(chunk_size)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_total_uncompressed:
                            return False, {
                                "passed": False,
                                "verification_level": None,
                                "reasons": ["ZIP_PAYLOAD_EXCEEDS_LIMIT: uncompressed size exceeds 64 MiB."],
                            }
                        dst_fp.write(chunk)
            except Exception as exc:
                return False, {
                    "passed": False,
                    "verification_level": None,
                    "reasons": [f"MALFORMED_MIXER_ZIP: {exc}"],
                }
            if raw_name.lower().endswith((".mpd", ".ldr")):
                mpd_candidates.append(out_f)

        if len(mpd_candidates) != 1:
            return False, {
                "passed": False,
                "verification_level": None,
                "reasons": [
                    f"MISSING_OR_AMBIGUOUS_MPD_IN_ZIP: expected exactly 1 .mpd/.ldr member, found {len(mpd_candidates)}"
                ],
            }

        target_mpd = mpd_candidates[0]
        passed, summary = verify_persisted_artifact_bundle(target_mpd, allow_legacy_v2=allow_legacy_v2)
        bundle_p = target_mpd.with_suffix(".bundle.json")
        cert_p = target_mpd.with_suffix(".cert.json")
        side_p = target_mpd.with_suffix(".sidecar.json")
        bundle_obj = json.loads(bundle_p.read_text(encoding="utf-8")) if bundle_p.is_file() else None
        summary["mpd_filename"] = target_mpd.name
        summary["mpd_text"] = target_mpd.read_text(encoding="utf-8") if passed else None
        summary["bundle_json"] = bundle_obj if passed else None
        if passed and bundle_p.is_file() and cert_p.is_file() and side_p.is_file():
            summary["verified_bundle_components"] = {
                "bundle_version": str((bundle_obj or {}).get("bundle_version") or "3.0"),
                "mpd_text": target_mpd.read_text(encoding="utf-8"),
                "cert_json_text": cert_p.read_text(encoding="utf-8"),
                "sidecar_json_text": side_p.read_text(encoding="utf-8"),
                "bundle_json_text": bundle_p.read_text(encoding="utf-8"),
            }
        return passed, summary


def _synthesize_ledger_from_cert_for_unbundled(
    cert_json: Dict[str, Any],
    catalog_policy: CatalogLicensePolicy,
) -> Tuple[InventoryInputSnapshot, InventoryLedgerReport]:
    col_spec = cert_json.get("colored_inventory_spec")
    shp_spec = cert_json.get("inventory_spec")
    placed = cert_json.get("placed_parts") or ()
    if isinstance(col_spec, dict) and col_spec:
        snap = InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={str(k): int(v) for k, v in col_spec.items() if int(v) > 0},
            is_total_stock=True,
            allow_mold_alias_substitution=True,
        )
    elif isinstance(shp_spec, dict) and shp_spec:
        snap = InventoryInputSnapshot(
            mode="FINITE_SHAPE_ONLY",
            format_kind="DICT",
            shape_counts={str(k): int(v) for k, v in shp_spec.items() if int(v) > 0},
            is_total_stock=True,
            allow_mold_alias_substitution=True,
        )
    else:
        snap = InventoryInputSnapshot(mode="OPEN_CATALOG")
    led = SceneInventoryLedger(snap, catalog_policy)
    if snap.mode != "OPEN_CATALOG":
        led.record_used_parts(
            [(str(p["part_id"]), int(p.get("color_id", 15))) for p in placed if isinstance(p, dict) and "part_id" in p]
        )
    return snap, led.to_report()


def verify_persisted_artifact_bundle(
    mpd_path: Path,
    *,
    cert_path: Optional[Path] = None,
    bundle_path: Optional[Path] = None,
    profile_override: Optional[CertificationProfile] = None,
    foundation_override: Optional[FoundationPolicySpec] = None,
    catalog_policy_override: Optional[CatalogLicensePolicy] = None,
    allow_unbundled_cert: bool = False,
    allow_legacy_v2: bool = False,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Standalone verifier for `<stem>.mpd` + `<stem>.cert.json` + `<stem>.bundle.json` + `<stem>.sidecar.json`
    (`W1.1`–`W1.3`, `A01`, `A02`).

    Enforces explicit `VerificationLevel`:
      - `COMPLETE_V3_BUNDLE` (`bundle_version == "3.0"`, default)
      - `LEGACY_V2_BUNDLE` (`bundle_version == "2.0"`, requires `allow_legacy_v2=True` and all v2 members)
      - `STANDALONE_MPD_CERT_PAIR` (when no `.bundle.json` exists AND `allow_unbundled_cert=True`)
    """
    if not mpd_path.is_file():
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"MPD_NOT_FOUND: {mpd_path}"],
        }

    if mpd_path.name.lower().endswith(".zip"):
        ok_z, sum_z = verify_and_unpack_mixer_zip_bytes(
            mpd_path.read_bytes(), allow_legacy_v2=allow_legacy_v2
        )
        # Strip large `mpd_text` / `bundle_json` / `verified_bundle_components` blobs from CLI JSON stdout summary
        sum_z.pop("mpd_text", None)
        sum_z.pop("bundle_json", None)
        sum_z.pop("verified_bundle_components", None)
        return ok_z, sum_z

    eff_cert_path = cert_path or mpd_path.with_suffix(".cert.json")
    if not eff_cert_path.is_file():
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"CERTIFICATE_NOT_FOUND: {eff_cert_path}"],
        }

    mpd_txt = mpd_path.read_text(encoding="utf-8")
    try:
        cert_json = json.loads(eff_cert_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"MALFORMED_CERTIFICATE_JSON: {exc}"],
        }

    eff_bundle_path = bundle_path or mpd_path.with_suffix(".bundle.json")
    if not eff_bundle_path.is_file():
        if not allow_unbundled_cert:
            return False, {
                "passed": False,
                "verification_level": None,
                "reasons": [
                    f"MISSING_ARTIFACT_BUNDLE: {eff_bundle_path} does not exist "
                    "(pass --allow-unbundled-cert to verify a standalone .mpd + .cert.json pair)."
                ],
            }
        try:
            asm_unb = reconstruct_assembly_from_certificate_strict(cert_json)
        except Exception as exc:
            return False, {
                "passed": False,
                "verification_level": VerificationLevel.STANDALONE_MPD_CERT_PAIR.value,
                "reasons": [f"INVALID_CERTIFICATE_GEOMETRY: {exc}"],
            }
        eff_prof_unb = profile_override or CertificationProfile.CERT_CORE_STATIC_BUILD
        raw_fp_str = str(cert_json.get("foundation_policy", "clutched_baseplate")).upper()
        try:
            eff_found_unb = foundation_override or FoundationPolicySpec(raw_fp_str)
        except Exception:
            return False, {
                "passed": False,
                "verification_level": VerificationLevel.STANDALONE_MPD_CERT_PAIR.value,
                "reasons": [f"INVALID_FOUNDATION_POLICY: {cert_json.get('foundation_policy')!r}"],
            }
        eff_cat_unb = catalog_policy_override or CatalogLicensePolicy.FULL_COMPILED_CATALOG
        snap_unb, led_unb = _synthesize_ledger_from_cert_for_unbundled(cert_json, eff_cat_unb)
        gate_unb = verify_and_seal_final_artifact(
            assembly=asm_unb,
            exported_mpd_text=mpd_txt,
            required_profile=eff_prof_unb,
            expected_foundation_policy=eff_found_unb,
            inventory_ledger_report=led_unb,
            catalog_policy=eff_cat_unb,
            model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            certificate_override_json=cert_json,
            inventory_input_snapshot=snap_unb,
            allow_legacy_v2=allow_legacy_v2,
        )
        return gate_unb.passed, {
            "passed": gate_unb.passed,
            "verification_level": VerificationLevel.STANDALONE_MPD_CERT_PAIR.value,
            "mpd": str(mpd_path),
            "cert": str(eff_cert_path),
            "bundle": None,
            "profile": eff_prof_unb.value,
            "foundation_policy": eff_found_unb.value,
            "catalog_policy": eff_cat_unb.value,
            "mandatory_cert_statuses": gate_unb.mandatory_cert_statuses,
            "reasons": list(gate_unb.reasons),
        }

    try:
        bundle_data = json.loads(eff_bundle_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"MALFORMED_BUNDLE_JSON: {exc}"],
        }
    if not isinstance(bundle_data, dict):
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": ["MALFORMED_BUNDLE_JSON: root JSON value must be an object."],
        }

    raw_ver = bundle_data.get("bundle_version")
    if raw_ver == "3.1":
        ver_level = VerificationLevel.COMPLETE_V3_1_BUNDLE
        try:
            b_v31 = PersistedArtifactBundleV3_1.model_validate(bundle_data)
        except ValidationError as exc:
            return False, {
                "passed": False,
                "verification_level": ver_level.value,
                "reasons": [f"BUNDLE_MISSING_REQUIRED_MEMBER: {exc}"],
            }
        b_obj: PersistedArtifactBundleV3_1 | PersistedArtifactBundleV3 | PersistedArtifactBundleV2 = b_v31
    elif raw_ver == "3.0":
        ver_level = VerificationLevel.COMPLETE_V3_BUNDLE
        try:
            b_v3 = PersistedArtifactBundleV3.model_validate(bundle_data)
        except ValidationError as exc:
            return False, {
                "passed": False,
                "verification_level": ver_level.value,
                "reasons": [f"BUNDLE_MISSING_REQUIRED_MEMBER: {exc}"],
            }
        b_obj = b_v3
    elif raw_ver == "2.0":
        ver_level = VerificationLevel.LEGACY_V2_BUNDLE
        if not allow_legacy_v2:
            return False, {
                "passed": False,
                "verification_level": ver_level.value,
                "reasons": [
                    "LEGACY_V2_BUNDLE_DISALLOWED: bundle_version='2.0' requires --allow-legacy-v2."
                ],
            }
        try:
            b_v2 = PersistedArtifactBundleV2.model_validate(bundle_data)
        except ValidationError as exc:
            return False, {
                "passed": False,
                "verification_level": ver_level.value,
                "reasons": [f"BUNDLE_MISSING_REQUIRED_MEMBER: {exc}"],
            }
        b_obj = b_v2
    else:
        return False, {
            "passed": False,
            "verification_level": None,
            "reasons": [f"UNSUPPORTED_BUNDLE_VERSION: {raw_ver!r}"],
        }

    reasons_extra: List[str] = []
    actual_mpd_sha = hashlib.sha256(mpd_txt.encode("utf-8")).hexdigest()
    actual_cert_sha = hashlib.sha256(json.dumps(cert_json, sort_keys=True).encode("utf-8")).hexdigest()

    # Mandatory external `<stem>.sidecar.json` + embedded `instance_sidecar_json` parity (`A02` + Appendix A)
    sidecar_path = mpd_path.with_suffix(".sidecar.json")
    if not sidecar_path.is_file():
        return False, {
            "passed": False,
            "verification_level": ver_level.value,
            "reasons": [f"MISSING_SIDECAR_FILE: required sidecar {sidecar_path} is missing on disk."],
        }
    try:
        disk_sidecar_obj = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {
            "passed": False,
            "verification_level": ver_level.value,
            "reasons": [f"MALFORMED_SIDECAR_JSON: {exc}"],
        }
    if not isinstance(disk_sidecar_obj, dict):
        return False, {
            "passed": False,
            "verification_level": ver_level.value,
            "reasons": ["MALFORMED_SIDECAR_JSON: sidecar root must be a JSON object."],
        }

    disk_sidecar_sha = hashlib.sha256(
        json.dumps(disk_sidecar_obj, sort_keys=True).encode("utf-8")
    ).hexdigest()
    embedded_sidecar_sha = hashlib.sha256(
        json.dumps(b_obj.instance_sidecar_json, sort_keys=True).encode("utf-8")
    ).hexdigest()
    if disk_sidecar_obj != b_obj.instance_sidecar_json or disk_sidecar_sha != embedded_sidecar_sha:
        reasons_extra.append(
            "PROVENANCE_SIDECAR_SHA256_MISMATCH: external .sidecar.json diverges from embedded instance_sidecar_json"
        )

    actual_sidecar_sha = disk_sidecar_sha
    prov_man = b_obj.provenance_manifest

    if not prov_man.sidecar_sha256 or len(prov_man.sidecar_sha256) != 64:
        reasons_extra.append("BUNDLE_MISSING_REQUIRED_MEMBER: provenance_manifest.sidecar_sha256 is empty")
    if not prov_man.reparsed_bijection_sha256 or len(prov_man.reparsed_bijection_sha256) != 64:
        reasons_extra.append("BUNDLE_MISSING_REQUIRED_MEMBER: provenance_manifest.reparsed_bijection_sha256 is empty")

    if b_obj.mpd_sha256 != actual_mpd_sha:
        reasons_extra.append(
            f"BUNDLE_MPD_SHA256_MISMATCH: expected={b_obj.mpd_sha256} actual={actual_mpd_sha}"
        )
    if prov_man.mpd_sha256 != actual_mpd_sha:
        reasons_extra.append(
            f"PROVENANCE_MPD_SHA256_MISMATCH: expected={prov_man.mpd_sha256} actual={actual_mpd_sha}"
        )

    if b_obj.certificate_artifact_sha256 != actual_cert_sha:
        reasons_extra.append(
            f"BUNDLE_CERTIFICATE_SHA256_MISMATCH: expected={b_obj.certificate_artifact_sha256} actual={actual_cert_sha}"
        )
    if prov_man.certificate_artifact_sha256 != actual_cert_sha:
        reasons_extra.append(
            f"PROVENANCE_CERTIFICATE_SHA256_MISMATCH: expected={prov_man.certificate_artifact_sha256} actual={actual_cert_sha}"
        )

    if b_obj.sidecar_sha256 != actual_sidecar_sha:
        reasons_extra.append(
            f"BUNDLE_SIDECAR_SHA256_MISMATCH: expected={b_obj.sidecar_sha256} actual={actual_sidecar_sha}"
        )
    if prov_man.sidecar_sha256 != actual_sidecar_sha:
        reasons_extra.append(
            f"PROVENANCE_SIDECAR_SHA256_MISMATCH: expected={prov_man.sidecar_sha256} actual={actual_sidecar_sha}"
        )

    expected_bij = hashlib.sha256(f"{actual_mpd_sha}:{actual_sidecar_sha}".encode("utf-8")).hexdigest()
    if prov_man.reparsed_bijection_sha256 != expected_bij:
        reasons_extra.append(
            f"PROVENANCE_BIJECTION_SHA256_MISMATCH: expected={prov_man.reparsed_bijection_sha256} actual={expected_bij}"
        )

    actual_rev = compute_scene_revision(mpd_txt, disk_sidecar_obj)
    if actual_rev != b_obj.scene_revision:
        reasons_extra.append(
            f"BUNDLE_SCENE_REVISION_MISMATCH: expected={b_obj.scene_revision} actual={actual_rev}"
        )

    actual_inp_sha = b_obj.inventory_input_snapshot.sha256()
    actual_led_sha = hashlib.sha256(b_obj.inventory_ledger.model_dump_json().encode("utf-8")).hexdigest()

    if isinstance(b_obj, (PersistedArtifactBundleV3_1, PersistedArtifactBundleV3)):
        expected_mirror_ctx = VerifiedConstraintContext(
            inventory_input_snapshot=b_obj.inventory_input_snapshot,
            foundation_policy=b_obj.foundation_policy,
            baseplate_in_bom=b_obj.baseplate_in_bom,
            catalog_license_policy=b_obj.catalog_license_policy,
            model_license_policy=b_obj.model_license_policy,
            locked_instance_ids=b_obj.locked_instance_ids,
            before_mpd_sha256=(
                b_obj.imported_edit_evidence.before_mpd_sha256
                if b_obj.imported_edit_evidence is not None
                else None
            ),
            edit_kind=(
                b_obj.imported_edit_evidence.edit_kind
                if b_obj.imported_edit_evidence is not None
                else None
            ),
        )
        actual_ctx_sha = b_obj.constraint_context.sha256()
        if b_obj.constraint_context != expected_mirror_ctx:
            reasons_extra.append(
                "CONSTRAINT_CONTEXT_HASH_MISMATCH: top-level bundle constraint fields diverge from constraint_context"
            )
        if b_obj.constraint_context_sha256 != actual_ctx_sha or prov_man.constraint_context_sha256 != actual_ctx_sha:
            reasons_extra.append(
                f"CONSTRAINT_CONTEXT_HASH_MISMATCH: expected={b_obj.constraint_context_sha256} actual={actual_ctx_sha}"
            )
        if (
            b_obj.inventory_input_snapshot_sha256 != actual_inp_sha
            or b_obj.inventory_snapshot_sha256 != actual_inp_sha
        ):
            reasons_extra.append(
                f"CONSTRAINT_CONTEXT_HASH_MISMATCH: inventory_input_snapshot_sha256 expected={b_obj.inventory_input_snapshot_sha256} actual={actual_inp_sha}"
            )
        if (
            prov_man.inventory_snapshot_sha256 != actual_inp_sha
            or prov_man.inventory_input_snapshot_sha256 != actual_inp_sha
        ):
            reasons_extra.append(
                f"PROVENANCE_INVENTORY_SHA256_MISMATCH: expected={prov_man.inventory_snapshot_sha256} actual={actual_inp_sha}"
            )
        if b_obj.inventory_ledger_sha256 != actual_led_sha or prov_man.inventory_ledger_sha256 != actual_led_sha:
            reasons_extra.append(
                f"PROVENANCE_INVENTORY_LEDGER_SHA256_MISMATCH: expected={prov_man.inventory_ledger_sha256} actual={actual_led_sha}"
            )
        if isinstance(b_obj, PersistedArtifactBundleV3_1):
            act_interp_sha = b_obj.intent_interpretation.sha256()
            if b_obj.intent_interpretation_sha256 != act_interp_sha:
                reasons_extra.append(
                    f"INTENT_INTERPRETATION_SHA256_MISMATCH: expected={b_obj.intent_interpretation_sha256} actual={act_interp_sha}"
                )
            act_tf_sha = b_obj.target_fidelity.sha256()
            if b_obj.target_fidelity_sha256 != act_tf_sha:
                reasons_extra.append(
                    f"TARGET_FIDELITY_SHA256_MISMATCH: expected={b_obj.target_fidelity_sha256} actual={act_tf_sha}"
                )
        eff_ctx = b_obj.constraint_context
    else:
        # Legacy v2.0 bundle: `inventory_snapshot_sha256` hashed `inventory_ledger`, while `eff_ctx` validates input snapshot -> ledger
        if b_obj.inventory_snapshot_sha256 != actual_led_sha:
            reasons_extra.append(
                f"BUNDLE_INVENTORY_SHA256_MISMATCH: expected={b_obj.inventory_snapshot_sha256} actual={actual_led_sha}"
            )
        if prov_man.inventory_snapshot_sha256 != actual_led_sha:
            reasons_extra.append(
                f"PROVENANCE_INVENTORY_SHA256_MISMATCH: expected={prov_man.inventory_snapshot_sha256} actual={actual_led_sha}"
            )
        eff_ctx = VerifiedConstraintContext(
            inventory_input_snapshot=b_obj.inventory_input_snapshot,
            foundation_policy=b_obj.foundation_policy,
            baseplate_in_bom=True,
            catalog_license_policy=b_obj.catalog_license_policy,
            model_license_policy=b_obj.model_license_policy,
            locked_instance_ids=b_obj.locked_instance_ids,
            before_mpd_sha256=(
                b_obj.imported_edit_evidence.before_mpd_sha256
                if b_obj.imported_edit_evidence is not None
                else None
            ),
            edit_kind=(
                b_obj.imported_edit_evidence.edit_kind
                if b_obj.imported_edit_evidence is not None
                else None
            ),
        )

    imp_evidence = b_obj.imported_edit_evidence
    eff_profile = profile_override or b_obj.cert_profile
    if eff_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC and imp_evidence is None:
        reasons_extra.append(
            "BUNDLE_MISSING_REQUIRED_MEMBER: CERT_IMPORTED_EDIT_STATIC bundle requires imported_edit_evidence"
        )
    if prov_man.before_mpd_sha256 is not None or imp_evidence is not None:
        if imp_evidence is None or not prov_man.before_mpd_sha256:
            reasons_extra.append("PROVENANCE_BEFORE_MPD_MISSING: before_mpd_sha256 / imported_edit_evidence incomplete")
        else:
            act_bef = hashlib.sha256(imp_evidence.before_mpd_text.encode("utf-8")).hexdigest()
            if prov_man.before_mpd_sha256 != act_bef:
                reasons_extra.append(
                    f"PROVENANCE_BEFORE_MPD_SHA256_MISMATCH: expected={prov_man.before_mpd_sha256} actual={act_bef}"
                )
    if prov_man.imported_edit_evidence_sha256 is not None or imp_evidence is not None:
        if imp_evidence is None or not prov_man.imported_edit_evidence_sha256:
            reasons_extra.append("PROVENANCE_EDIT_EVIDENCE_MISSING")
        else:
            act_ev = hashlib.sha256(imp_evidence.model_dump_json().encode("utf-8")).hexdigest()
            if prov_man.imported_edit_evidence_sha256 != act_ev:
                reasons_extra.append(
                    f"PROVENANCE_EDIT_EVIDENCE_SHA256_MISMATCH: expected={prov_man.imported_edit_evidence_sha256} actual={act_ev}"
                )

    if profile_override is not None and profile_override != b_obj.cert_profile:
        reasons_extra.append(
            f"BUNDLE_PROFILE_OVERRIDE_MISMATCH: override={profile_override.value} != bundle={b_obj.cert_profile.value}"
        )
    if foundation_override is not None and foundation_override != b_obj.foundation_policy:
        reasons_extra.append(
            f"FOUNDATION_POLICY_MISMATCH: override={foundation_override.value} != bundle={b_obj.foundation_policy.value}"
        )
    if catalog_policy_override is not None and catalog_policy_override != b_obj.catalog_license_policy:
        reasons_extra.append(
            f"CATALOG_POLICY_MISMATCH: override={catalog_policy_override.value} != bundle={b_obj.catalog_license_policy.value}"
        )

    try:
        asm = reconstruct_assembly_from_certificate_strict(cert_json)
    except Exception as exc:
        return False, {
            "passed": False,
            "verification_level": ver_level.value,
            "reasons": [*reasons_extra, f"INVALID_CERTIFICATE_GEOMETRY: {exc}"],
        }

    gate = verify_and_seal_final_artifact(
        assembly=asm,
        exported_mpd_text=mpd_txt,
        required_profile=b_obj.cert_profile,
        expected_foundation_policy=b_obj.foundation_policy,
        inventory_ledger_report=b_obj.inventory_ledger,
        catalog_policy=b_obj.catalog_license_policy,
        model_policy=b_obj.model_license_policy,
        certificate_override_json=cert_json,
        before_edit_mpd_text=imp_evidence.before_mpd_text if imp_evidence is not None else None,
        locked_instance_ids=b_obj.locked_instance_ids,
        imported_edit_evidence=imp_evidence,
        inventory_input_snapshot=b_obj.inventory_input_snapshot,
        constraint_context=eff_ctx,
        allow_legacy_v2=(ver_level == VerificationLevel.LEGACY_V2_BUNDLE),
        allow_legacy_multi_component=not isinstance(b_obj, PersistedArtifactBundleV3_1),
    )

    if isinstance(b_obj, PersistedArtifactBundleV3_1):
        reasons_extra.extend(
            verify_target_fidelity_record_replay(
                record=b_obj.target_fidelity,
                mpd_text=mpd_txt,
                assembly=asm,
                cert_profile=b_obj.cert_profile,
                intent_interpretation=b_obj.intent_interpretation,
            )
        )

    all_reasons = [*reasons_extra, *gate.reasons]
    passed = len(all_reasons) == 0
    hist_status = (
        None
        if isinstance(b_obj, PersistedArtifactBundleV3_1)
        else (
            "HISTORICAL_V3_0_NOT_RECORDED"
            if isinstance(b_obj, PersistedArtifactBundleV3)
            else "HISTORICAL_V2_0_NOT_RECORDED"
        )
    )
    return passed, {
        "passed": passed,
        "bundle_version": b_obj.bundle_version,
        "verification_level": ver_level.value,
        "historical_evidence_status": hist_status,
        "mpd": str(mpd_path),
        "cert": str(eff_cert_path),
        "bundle": str(eff_bundle_path),
        "sidecar": str(sidecar_path),
        "profile": b_obj.cert_profile.value,
        "cert_profile": b_obj.cert_profile.value,
        "foundation_policy": b_obj.foundation_policy.value,
        "catalog_policy": b_obj.catalog_license_policy.value,
        "catalog_license_policy": b_obj.catalog_license_policy.value,
        "constraint_context_sha256": eff_ctx.sha256(),
        "intent_interpretation": (
            b_obj.intent_interpretation.model_dump(mode="json")
            if isinstance(b_obj, PersistedArtifactBundleV3_1)
            else None
        ),
        "target_fidelity_mode": (
            b_obj.target_fidelity.fidelity_mode.value
            if isinstance(b_obj, PersistedArtifactBundleV3_1)
            else None
        ),
        "dat_alignment_status": gate.dat_alignment_status.value,
        "physical_validation_status": "UNKNOWN",
        "dat_alignment_diagnostics": gate.dat_alignment_diagnostics,
        "mandatory_cert_statuses": gate.mandatory_cert_statuses,
        "reasons": all_reasons,
    }
