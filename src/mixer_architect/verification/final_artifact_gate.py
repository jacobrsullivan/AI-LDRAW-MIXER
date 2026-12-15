"""
Post-Export Final Artifact & Round-Trip Verification Gate (`verification/final_artifact_gate.py`, `<= 950` LOC).

Strictly isolated from `planner.*`, `dsl.llm_synthesizer`, `workflows.*`, and planner-side
`kernel_adapter` realization helpers (`Phase Y5.2` AST import-direction gate).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import numpy as np

from mixer_architect.contracts import (
    CERTIFICATION_PROFILE_NON_CLAIMS,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    FoundationPolicySpec,
    ImportedEditEvidence,
    InventoryInputSnapshot,
    InventoryLedgerReport,
    ModelLicensePolicy,
    ProvenanceManifest,
    VerifiedConstraintContext,
)
from mixer_architect.identity_and_locks import (
    WorldLeafInstance,
    verify_locked_instances_unchanged,
)
from mixer_architect.inventory_ledger import (
    SceneInventoryLedger,
    load_color_crosswalk,
    resolve_part_and_policy_eligibility,
)
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.imported_edit_verifier import (
    CANONICAL_JOINT_ASSUMPTIONS_OPTIONAL,
    CANONICAL_JOINT_ASSUMPTIONS_REQUIRED,
    SUPPORTED_KERNEL_FOUNDATION_POLICIES,
    SUPPORTED_STATIC_ASSEMBLY_MODES,
    is_strict_int as _is_strict_int,
    verify_imported_edit_delta_and_replay,
    verify_static_certificate_independently,
)
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    is_complete_official_ldraw_library,
    resolve_ldraw_library_dir,
    verify_delivered_mpd_dat_and_joints,
)

__all__ = [
    "CANONICAL_JOINT_ASSUMPTIONS_OPTIONAL",
    "CANONICAL_JOINT_ASSUMPTIONS_REQUIRED",
    "SUPPORTED_KERNEL_FOUNDATION_POLICIES",
    "SUPPORTED_STATIC_ASSEMBLY_MODES",
    "FinalArtifactGateOutcome",
    "compute_normalized_mpd_usage",
    "verify_and_seal_final_artifact",
    "verify_static_certificate_independently",
]


@dataclass(frozen=True, slots=True)
class FinalArtifactGateOutcome:
    passed: bool
    reasons: Tuple[str, ...]
    stamped_mpd_text: str
    instance_sidecar_json: Dict[str, Any]
    certificate_json: Dict[str, Any]
    mandatory_cert_statuses: Dict[str, str]
    provenance_manifest: Optional[ProvenanceManifest]
    imported_edit_evidence: Optional[ImportedEditEvidence] = None
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    dat_alignment_diagnostics: Dict[str, Any] = field(default_factory=dict)


def _resolve_topo_brick_version(tb: Any) -> str:
    pkg_ver = getattr(tb, "__version__", None)
    if pkg_ver:
        return str(pkg_ver)
    try:
        tb_file = getattr(tb, "__file__", None)
        if tb_file:
            lock_path = Path(tb_file).resolve().parents[1] / "UPSTREAM_LOCK.json"
            if lock_path.is_file():
                ver = json.loads(lock_path.read_text(encoding="utf-8")).get("upstream_version")
                if ver:
                    return str(ver)
    except Exception:
        pass
    return "5.4.1"


def _resolve_attribution_only_wheel_catalog_sha256(schema_version: str) -> Optional[str]:
    lock_f = Path(__file__).resolve().parent.parent / "assets" / "attribution_only_catalog_lock.json"
    if not lock_f.is_file():
        return None
    try:
        data = json.loads(lock_f.read_text(encoding="utf-8"))
        by_schema = data.get("catalog_sha256_by_schema", {})
        val = by_schema.get(str(schema_version))
        return str(val).strip().lower() if isinstance(val, str) and len(val.strip()) == 64 else None
    except Exception:
        return None


def compute_normalized_mpd_usage(
    leaves: Sequence[WorldLeafInstance],
    mode: str,
    catalog_policy: CatalogLicensePolicy,
    *,
    allow_mold_alias_substitution: bool = True,
) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for lf in leaves:
        res_pid, _ = resolve_part_and_policy_eligibility(
            lf.part_id,
            allow_mold_alias_substitution=allow_mold_alias_substitution,
            catalog_policy=catalog_policy,
        )
        eff_pid = (res_pid or lf.part_id).lower()
        key = eff_pid if mode == "FINITE_SHAPE_ONLY" else f"{eff_pid}:{int(lf.resolved_color_id)}"
        out[key] = out.get(key, 0) + 1
    return out


def verify_and_seal_final_artifact(
    assembly: Any,
    exported_mpd_text: str,
    required_profile: CertificationProfile,
    expected_foundation_policy: FoundationPolicySpec,
    inventory_ledger_report: InventoryLedgerReport,
    catalog_policy: CatalogLicensePolicy,
    model_policy: ModelLicensePolicy,
    target_field: Optional[Any] = None,
    execution_trace: Optional[Any] = None,
    certificate_override_json: Optional[Dict[str, Any]] = None,
    before_edit_mpd_text: Optional[str] = None,
    locked_instance_ids: Sequence[str] = (),
    imported_edit_evidence: Optional[ImportedEditEvidence] = None,
    active_providers: Optional[Dict[str, str]] = None,
    kernel_adapter: Optional[Any] = None,
    inventory_input_snapshot: Optional[InventoryInputSnapshot] = None,
    constraint_context: Optional[VerifiedConstraintContext] = None,
    allow_legacy_v2: bool = False,
    allow_legacy_multi_component: bool = False,
) -> FinalArtifactGateOutcome:
    """Run the complete post-export Final Artifact Gate (`N01`–`N03`)."""
    import topo_brick as tb
    from topo_brick.api import (
        VerificationObligations,
        VersionedCertificateArtifact,
        export_certificate_artifact,
        verify_certificate_independently,
    )
    from topo_brick.interface.brick_catalog import (
        EXTENDED_BRICK_CATALOG,
        ConnectorType,
        get_brick_primitive,
    )
    from topo_brick.interface.ldu_frames import rot_id_to_matrix

    from mixer_architect.scene_reconstructor import reconstruct_execution_trace_from_operations

    _ = kernel_adapter
    reasons: List[str] = []

    try:
        strict_rec = reconstruct_assembly_from_mpd_strict(
            exported_mpd_text, pos_tol_ldu=0.05, rot_tol=1e-3, allow_empty_scene=False
        )
    except Exception as exc:
        return FinalArtifactGateOutcome(
            passed=False,
            reasons=(f"DUPLICATE_OR_INVALID_MPD_INSTANCE: {exc}",),
            stamped_mpd_text=exported_mpd_text,
            instance_sidecar_json={},
            certificate_json={},
            mandatory_cert_statuses={},
            provenance_manifest=None,
            imported_edit_evidence=imported_edit_evidence,
        )

    stamped_mpd = strict_rec.stamped_mpd_text
    sidecar = strict_rec.sidecar_json
    mpd_leaves = list(strict_rec.leaves)

    if len(mpd_leaves) == 0:
        reasons.append("MPD_STRICT_EMPTY_SCENE: exported .mpd contains zero valid leaf bricks.")
    if strict_rec.unknown_leaf_ids:
        reasons.append(f"MPD_STRICT_UNKNOWN_PARTS: {list(strict_rec.unknown_leaf_ids)}")
    if strict_rec.off_grid_leaf_ids:
        reasons.append(f"MPD_STRICT_OFF_GRID_POSE: {list(strict_rec.off_grid_leaf_ids)}")
    if strict_rec.colliding_leaf_ids:
        reasons.append(f"MPD_STRICT_COLLISION: {list(strict_rec.colliding_leaf_ids)}")

    eff_before_mpd = (
        imported_edit_evidence.before_mpd_text
        if imported_edit_evidence is not None
        else before_edit_mpd_text
    )

    if eff_before_mpd is not None and locked_instance_ids:
        try:
            lock_ok, lock_viols = verify_locked_instances_unchanged(
                eff_before_mpd, stamped_mpd, locked_ids=locked_instance_ids, pos_tol_ldu=0.05, rot_tol=1e-3
            )
            if not lock_ok:
                reasons.extend(f"LOCKED_WORLD_POSE_VIOLATION: {v}" for v in lock_viols)
        except Exception as exc:
            reasons.append(f"LOCKED_WORLD_POSE_VIOLATION: invalid baseline MPD ({exc})")

    before_rec = None
    before_mpd_usage: Dict[str, int] = {}
    if eff_before_mpd is not None:
        try:
            before_rec = reconstruct_assembly_from_mpd_strict(
                eff_before_mpd, pos_tol_ldu=0.05, rot_tol=1e-3, allow_empty_scene=False
            )
            if not before_rec.is_complete_and_valid:
                reasons.append(
                    f"IMPORTED_BASE_INVALID_GEOMETRY: unknown={list(before_rec.unknown_leaf_ids)} "
                    f"off_grid={list(before_rec.off_grid_leaf_ids)} colliding={list(before_rec.colliding_leaf_ids)}"
                )
            elif inventory_ledger_report.mode != "OPEN_CATALOG":
                eff_alias_bef = (
                    constraint_context.inventory_input_snapshot.allow_mold_alias_substitution
                    if constraint_context is not None
                    else (
                        inventory_input_snapshot.allow_mold_alias_substitution
                        if inventory_input_snapshot is not None
                        else True
                    )
                )
                before_mpd_usage = compute_normalized_mpd_usage(
                    before_rec.leaves,
                    inventory_ledger_report.mode,
                    catalog_policy,
                    allow_mold_alias_substitution=eff_alias_bef,
                )
        except Exception as exc:
            reasons.append(f"IMPORTED_BASE_INVALID_GEOMETRY: {exc}")

    eff_legacy_multi = bool(allow_legacy_v2 or allow_legacy_multi_component)
    if required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC and before_rec is not None:
        before_clutch_cnt, _ = compute_mechanical_clutch_components(before_rec.assembly)
        max_allowed_clutch = max(1, before_clutch_cnt)
    else:
        max_allowed_clutch = 1

    if not eff_legacy_multi and len(mpd_leaves) > 0:
        strict_clutch_cnt, strict_clutch_comps = compute_mechanical_clutch_components(strict_rec.assembly)
        if strict_clutch_cnt > max_allowed_clutch:
            clutch_sizes = [len(c) for c in strict_clutch_comps]
            detached_pids = [
                str(strict_rec.assembly.placed_parts[iid].part_id)
                for comp_extra in strict_clutch_comps[max_allowed_clutch:]
                for iid in comp_extra
                if iid in strict_rec.assembly.placed_parts
            ]
            reasons.append(
                f"DISCONNECTED_CLUTCH_COMPONENTS: exported .mpd splits into {strict_clutch_cnt} "
                f"table-excluded mechanical clutch components (sizes={clutch_sizes}, "
                f"detached_parts={detached_pids[:6]}); max allowed is {max_allowed_clutch}"
            )

    eff_cert_usable: Dict[str, int] = dict(inventory_ledger_report.usable_under_policy)
    if not inventory_ledger_report.is_total_stock and before_mpd_usage:
        for rk, rq in before_mpd_usage.items():
            eff_cert_usable[rk] = eff_cert_usable.get(rk, 0) + rq

    cert_inv_counts: Optional[Dict[str, int]] = None
    cert_col_spec: Optional[Any] = None
    if inventory_ledger_report.mode == "FINITE_SHAPE_ONLY":
        cert_inv_counts = eff_cert_usable
    elif inventory_ledger_report.mode == "FINITE_COLORED":
        agg_shape: Dict[str, int] = {}
        col_pairs: Dict[Tuple[str, int], int] = {}
        for k, qty in eff_cert_usable.items():
            if ":" in k:
                pid, cid_s = k.rsplit(":", 1)
                agg_shape[pid] = agg_shape.get(pid, 0) + int(qty)
                if int(qty) > 0:
                    col_pairs[(pid, int(cid_s))] = int(qty)
            else:
                agg_shape[k] = agg_shape.get(k, 0) + int(qty)
        cert_inv_counts = agg_shape
        if hasattr(tb, "ColoredInventorySpec"):
            cert_col_spec = tb.ColoredInventorySpec(counts=col_pairs)

    kernel = tb.TopoBrickKernel()
    verify_seq = required_profile != CertificationProfile.CERT_IMPORTED_EDIT_STATIC
    need_substud = required_profile == CertificationProfile.CERT_EMPIRICAL_STUD_CALIBRATED

    cert_art_override: Optional[VersionedCertificateArtifact] = None
    if certificate_override_json is not None:
        try:
            cert_art_override = VersionedCertificateArtifact.from_json_dict(certificate_override_json)
        except Exception as exc:
            return FinalArtifactGateOutcome(
                passed=False,
                reasons=(f"INVALID_CERTIFICATE_SCHEMA: {exc}",),
                stamped_mpd_text=stamped_mpd,
                instance_sidecar_json=sidecar,
                certificate_json=certificate_override_json,
                mandatory_cert_statuses={},
                provenance_manifest=None,
                imported_edit_evidence=imported_edit_evidence,
            )
        if verify_seq:
            try:
                reconstructed_trace = reconstruct_execution_trace_from_operations(
                    cert_art_override.execution_operations,
                    cert_art_override.placed_parts,
                )
                if execution_trace is None:
                    execution_trace = reconstructed_trace
            except ValueError as exc_tr:
                return FinalArtifactGateOutcome(
                    passed=False,
                    reasons=(f"INDEPENDENT_VERIFIER_TRACE_FAILURE: {exc_tr}",),
                    stamped_mpd_text=stamped_mpd,
                    instance_sidecar_json=sidecar,
                    certificate_json=certificate_override_json,
                    mandatory_cert_statuses={"prefix_mechanics": "FAIL", "insertion": "FAIL"},
                    provenance_manifest=None,
                    imported_edit_evidence=imported_edit_evidence,
                )

    run_certify_seq = verify_seq and cert_art_override is None
    certs = kernel.certify(
        assembly,
        target_field=target_field,
        verify_prefix=run_certify_seq,
        verify_insertion=run_certify_seq,
        verify_calibrated_substud_physics=need_substud,
        execution_trace=None if cert_art_override is not None else execution_trace,
        foundation_policy=expected_foundation_policy.to_kernel_value(),
        inventory_counts=cert_inv_counts,
        colored_inventory=cert_col_spec,
    )

    statuses: Dict[str, str] = {
        "geometry": certs.geometry.status.value,
        "static_mechanics": certs.static_mechanics.status.value,
        "prefix_mechanics": (
            "NOT_EVALUATED_UNTRACED_IMPORT"
            if required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC
            else (certs.prefix_mechanics.status.value if run_certify_seq else "PENDING_INDEPENDENT_REPLAY")
        ),
        "insertion": (
            "NOT_EVALUATED_UNTRACED_IMPORT"
            if required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC
            else (certs.insertion.status.value if run_certify_seq else "PENDING_INDEPENDENT_REPLAY")
        ),
        "physical_validation": certs.physical_validation.status.value,
    }

    if certs.geometry.status.value != "PASS":
        reasons.append(f"MANDATORY_CERT_FAILED: geometry={certs.geometry.status.value}")
    if certs.static_mechanics.status.value != "PASS":
        reasons.append(f"MANDATORY_CERT_FAILED: static_mechanics={certs.static_mechanics.status.value}")

    if run_certify_seq and required_profile in (
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        CertificationProfile.CERT_EMPIRICAL_STUD_CALIBRATED,
    ):
        if certs.prefix_mechanics.status.value != "PASS":
            reasons.append(f"MANDATORY_CERT_FAILED: prefix_mechanics={certs.prefix_mechanics.status.value}")
        if certs.insertion.status.value != "PASS":
            reasons.append(f"MANDATORY_CERT_FAILED: insertion={certs.insertion.status.value}")

    if required_profile == CertificationProfile.CERT_EMPIRICAL_STUD_CALIBRATED:
        if certs.physical_validation.status.value != "PASS":
            reasons.append(
                f"MANDATORY_CERT_FAILED: physical_validation={certs.physical_validation.status.value}"
            )
        for ga, _gb in getattr(assembly, "matched_port_pairs", {}).items():
            pa = assembly.placed_parts[ga[0]]
            sa = get_brick_primitive(pa.part_id).ports[ga[1]]
            if sa.connector_type not in (ConnectorType.STANDARD_STUD, ConnectorType.HOLLOW_STUD):
                reasons.append(
                    f"EMPIRICAL_PROFILE_NON_STUD_CONNECTOR: {sa.connector_type.name} on part {pa.part_id}"
                )
                break

    if cert_art_override is not None:
        cert_art = cert_art_override
        cert_json = certificate_override_json
    else:
        export_kwargs: Dict[str, Any] = {
            "assembly": assembly,
            "certificates": certs,
            "validator": kernel.validator,
            "target_field": target_field,
            "license_filter": (
                "cc_by_4_0_only"
                if catalog_policy == CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG
                else "all"
            ),
            "foundation_policy": expected_foundation_policy.to_kernel_value(),
        }
        if cert_inv_counts is not None:
            export_kwargs["inventory_counts"] = cert_inv_counts
        if cert_col_spec is not None:
            export_kwargs["colored_inventory"] = eff_cert_usable
        cert_art = export_certificate_artifact(**export_kwargs)
        cert_json = cert_art.to_json_dict()

    if str(cert_art.foundation_policy) != expected_foundation_policy.to_kernel_value():
        reasons.append(
            f"FOUNDATION_POLICY_MISMATCH: cert={cert_art.foundation_policy!r} != expected={expected_foundation_policy.to_kernel_value()!r}"
        )

    stat_ok, stat_errs = verify_static_certificate_independently(
        cert_art,
        expected_foundation_policy.to_kernel_value(),
        allow_legacy_schema_1_1=allow_legacy_v2,
    )
    if not stat_ok:
        reasons.append(f"INDEPENDENT_STATIC_VERIFIER_FAILURE: reasons={stat_errs}")

    replay_asm_verified: Optional[Any] = None

    if verify_seq:
        attr_wheel_sha = _resolve_attribution_only_wheel_catalog_sha256(str(cert_art.schema_version))
        ind_rep = verify_certificate_independently(
            cert_art,
            obligations=VerificationObligations(
                require_static_mechanics=True,
                require_prefix_mechanics=True,
                require_monotone_insertion=True,
                require_inventory=True,
                trusted_custom_catalog_sha256=attr_wheel_sha,
            ),
        )
        if not ind_rep.verified:
            reasons.append(f"INDEPENDENT_VERIFIER_TRACE_FAILURE: reasons={ind_rep.failure_reasons}")
            if not run_certify_seq:
                statuses["prefix_mechanics"] = "FAIL"
                statuses["insertion"] = "FAIL"
        elif not run_certify_seq:
            statuses["prefix_mechanics"] = "PASS"
            statuses["insertion"] = "PASS"
        expected_iids = {
            int(p["instance_id"])
            for p in cert_art.placed_parts
            if isinstance(p, dict) and _is_strict_int(p.get("instance_id"))
        }
        traced_iids: Set[int] = set()
        by_code_seq, _, _, _ = load_color_crosswalk()
        for idx_s, op in enumerate(cert_art.execution_operations):
            op_t = str(op.get("op_type", ""))
            if op_t in ("PLACE_PART", "PLACE_SUBASSEMBLY"):
                for x in op.get("instance_ids", ()):
                    if _is_strict_int(x):
                        traced_iids.add(int(x))
            if op_t == "PLACE_PART" and (not allow_legacy_v2 or "color_id" in op):
                raw_op_col = op.get("color_id")
                if not _is_strict_int(raw_op_col) or int(raw_op_col) not in by_code_seq or int(raw_op_col) == 16:
                    reasons.append(f"MISSING_OR_INVALID_OP_COLOR: step={idx_s} color_id={raw_op_col!r}")
                    break
        if traced_iids != expected_iids or len(expected_iids) != len(assembly.placed_parts):
            reasons.append(
                f"INDEPENDENT_VERIFIER_TRACE_FAILURE: trace_coverage_mismatch "
                f"(traced={len(traced_iids)} vs placed={len(expected_iids)} vs assembly={len(assembly.placed_parts)})"
            )
    elif required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC:
        replay_asm_verified = verify_imported_edit_delta_and_replay(
            cert_art=cert_art,
            assembly=assembly,
            before_rec=before_rec,
            strict_rec=strict_rec,
            stamped_mpd=stamped_mpd,
            imported_edit_evidence=imported_edit_evidence,
            expected_foundation_policy=expected_foundation_policy,
            allow_legacy_v2=allow_legacy_v2,
            reasons=reasons,
        )

    asm_parts = list(assembly.placed_parts.values())
    strict_mpd_parts = list(strict_rec.assembly.placed_parts.values())
    if len(strict_mpd_parts) != len(asm_parts) or len(mpd_leaves) != len(asm_parts):
        reasons.append(
            f"MPD_REPARSE_PART_COUNT_MISMATCH: assembly={len(asm_parts)}, strict_mpd={len(strict_mpd_parts)}, leaves={len(mpd_leaves)}"
        )
    else:
        def _sig_asm(p: Any) -> Tuple[str, int, Tuple[int, int, int], Tuple[int, ...]]:
            cid_norm = tb.normalize_ldraw_part_id(p.part_id.lower(), EXTENDED_BRICK_CATALOG)
            if hasattr(p, "pose"):
                pos_i = (int(round(p.pose.pos[0])), int(round(p.pose.pos[1])), int(round(p.pose.pos[2])))
                r_flat = tuple(int(round(x * 1000)) for x in np.asarray(rot_id_to_matrix(p.pose.rot_id)).ravel())
            else:
                pos_i = (
                    int(round(p.continuous_pose.pos[0])),
                    int(round(p.continuous_pose.pos[1])),
                    int(round(p.continuous_pose.pos[2])),
                )
                r_flat = tuple(int(round(x * 1000)) for x in np.asarray(p.continuous_pose.rot_matrix).ravel())
            return (cid_norm, int(getattr(p, "color_id", 15)), pos_i, r_flat)

        def _sig_cert(p_d: Dict[str, Any]) -> Tuple[str, int, Tuple[int, int, int], Tuple[int, ...]]:
            cid_norm = tb.normalize_ldraw_part_id(str(p_d["part_id"]).lower(), EXTENDED_BRICK_CATALOG)
            pos_raw = p_d["pos"]
            pos_i = (int(round(pos_raw[0])), int(round(pos_raw[1])), int(round(pos_raw[2])))
            r_flat = tuple(int(round(x * 1000)) for x in np.asarray(rot_id_to_matrix(int(p_d["rot_id"]))).ravel())
            return (cid_norm, int(p_d.get("color_id", 15)), pos_i, r_flat)

        c_asm = Counter(_sig_asm(p) for p in asm_parts)
        c_mpd = Counter(_sig_asm(p) for p in strict_mpd_parts)
        c_cert = Counter(_sig_cert(p_d) for p_d in cert_art.placed_parts)

        c_asm_ground = Counter((_sig_asm(p), bool(getattr(p, "is_grounded", False))) for p in asm_parts)
        c_cert_ground = Counter((_sig_cert(p_d), bool(p_d.get("is_grounded", False))) for p_d in cert_art.placed_parts)
        asm_by_iid = {
            int(iid_a): (_sig_asm(pa), bool(getattr(pa, "is_grounded", False)))
            for iid_a, pa in assembly.placed_parts.items()
        }
        cert_by_iid = {
            int(p_d["instance_id"]): (_sig_cert(p_d), bool(p_d.get("is_grounded", False)))
            for p_d in cert_art.placed_parts
            if isinstance(p_d, dict) and _is_strict_int(p_d.get("instance_id"))
        }
        if c_cert != c_asm or c_cert_ground != c_asm_ground or cert_by_iid != asm_by_iid:
            diff_cert = list((c_cert_ground - c_asm_ground).elements())[:3]
            diff_asm = list((c_asm_ground - c_cert_ground).elements())[:3]
            reasons.append(
                f"CERTIFICATE_ASSEMBLY_MISMATCH: supplied certificate records differed from assembly ({diff_cert} vs {diff_asm})"
            )

        if c_asm != c_mpd:
            diff_a = list((c_asm - c_mpd).elements())[:3]
            diff_b = list((c_mpd - c_asm).elements())[:3]
            reasons.append(
                f"MPD_REPARSE_OR_INVENTORY_COLOR_MISMATCH: assembly vs strict .mpd differed ({diff_a} vs {diff_b})"
            )

        if replay_asm_verified is not None:
            rep_parts = list(replay_asm_verified.placed_parts.values())
            c_rep = Counter(_sig_asm(p) for p in rep_parts)
            c_rep_ground = Counter((_sig_asm(p), bool(getattr(p, "is_grounded", False))) for p in rep_parts)
            if c_rep != c_asm or c_rep_ground != c_asm_ground or c_rep_ground != c_cert_ground or c_rep != c_mpd:
                diff_rep = list((c_rep_ground - c_asm_ground).elements())[:3]
                diff_exp = list((c_asm_ground - c_rep_ground).elements())[:3]
                reasons.append(
                    f"REPLAY_STATE_BIJECTION_MISMATCH: constructive operation replay differed from final state ({diff_rep} vs {diff_exp})"
                )

    for lf in mpd_leaves:
        res_pid, err_pol = resolve_part_and_policy_eligibility(
            lf.part_id, allow_mold_alias_substitution=True, catalog_policy=catalog_policy
        )
        if res_pid is None:
            reasons.append(f"CATALOG_POLICY_VIOLATION_IN_OUTPUT: part={lf.part_id!r} ({err_pol})")
            break

    eff_inv_snapshot: Optional[InventoryInputSnapshot] = (
        inventory_input_snapshot
        if inventory_input_snapshot is not None
        else (constraint_context.inventory_input_snapshot if constraint_context is not None else None)
    )

    if constraint_context is not None:
        norm_locks = tuple(sorted({str(s).strip() for s in locked_instance_ids if str(s).strip()}))
        if constraint_context.foundation_policy != expected_foundation_policy:
            reasons.append(
                f"CONSTRAINT_CONTEXT_MISMATCH: foundation_policy {constraint_context.foundation_policy.value!r} != {expected_foundation_policy.value!r}"
            )
        if constraint_context.catalog_license_policy != catalog_policy:
            reasons.append(
                f"CONSTRAINT_CONTEXT_MISMATCH: catalog_license_policy {constraint_context.catalog_license_policy.value!r} != {catalog_policy.value!r}"
            )
        if constraint_context.model_license_policy != model_policy:
            reasons.append(
                f"CONSTRAINT_CONTEXT_MISMATCH: model_license_policy {constraint_context.model_license_policy.value!r} != {model_policy.value!r}"
            )
        if constraint_context.locked_instance_ids != norm_locks:
            reasons.append(
                f"CONSTRAINT_CONTEXT_MISMATCH: locked_instance_ids {constraint_context.locked_instance_ids!r} != {norm_locks!r}"
            )
        if imported_edit_evidence is not None:
            if constraint_context.before_mpd_sha256 != imported_edit_evidence.before_mpd_sha256:
                reasons.append(
                    "CONSTRAINT_CONTEXT_MISMATCH: before_mpd_sha256 in constraint_context does not match imported_edit_evidence"
                )
            if constraint_context.edit_kind != imported_edit_evidence.edit_kind:
                reasons.append(
                    "CONSTRAINT_CONTEXT_MISMATCH: edit_kind in constraint_context does not match imported_edit_evidence"
                )
        if inventory_input_snapshot is not None and constraint_context.inventory_input_snapshot != inventory_input_snapshot:
            reasons.append(
                "CONSTRAINT_CONTEXT_HASH_MISMATCH: inventory_input_snapshot disagrees with constraint_context.inventory_input_snapshot"
            )

    if eff_inv_snapshot is not None:
        try:
            base_led = SceneInventoryLedger(eff_inv_snapshot, catalog_policy, retained_scene_mpd=None).to_report()
            if inventory_ledger_report.mode != eff_inv_snapshot.mode:
                reasons.append(
                    f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.mode={inventory_ledger_report.mode!r} != snapshot.mode={eff_inv_snapshot.mode!r}"
                )
            if inventory_ledger_report.is_total_stock != eff_inv_snapshot.is_total_stock:
                reasons.append(
                    f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.is_total_stock={inventory_ledger_report.is_total_stock!r} != snapshot.is_total_stock={eff_inv_snapshot.is_total_stock!r}"
                )
            if inventory_ledger_report.supplied != base_led.supplied:
                reasons.append("INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.supplied does not match input snapshot")
            if inventory_ledger_report.usable_under_policy != base_led.usable_under_policy:
                reasons.append(
                    "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.usable_under_policy does not match input snapshot under catalog_policy"
                )
            if inventory_ledger_report.policy_excluded_items != base_led.policy_excluded_items:
                reasons.append(
                    "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.policy_excluded_items does not match input snapshot"
                )
            if inventory_ledger_report.unknown_or_sticker_items != base_led.unknown_or_sticker_items:
                reasons.append(
                    "INVENTORY_SNAPSHOT_LEDGER_MISMATCH: ledger.unknown_or_sticker_items does not match input snapshot"
                )
        except Exception as exc:
            reasons.append(f"INVENTORY_SNAPSHOT_LEDGER_MISMATCH: invalid inventory_input_snapshot ({exc})")

    if inventory_ledger_report.mode != "OPEN_CATALOG":
        for rk, rqty in inventory_ledger_report.reserved.items():
            u_bound = inventory_ledger_report.usable_under_policy.get(rk, 0)
            if int(rqty) < 0 or int(rqty) > u_bound:
                reasons.append(
                    f"INVENTORY_LEDGER_RESERVED_OUT_OF_BOUNDS: reserved[{rk!r}]={rqty} outside [0, {u_bound}]"
                )
                break

    if not inventory_ledger_report.is_conserved or inventory_ledger_report.has_overrun:
        reasons.append("INVENTORY_LEDGER_OVERRUN: ledger conservation or stock bound violated.")
    elif inventory_ledger_report.mode != "OPEN_CATALOG":
        if (
            not inventory_ledger_report.is_total_stock
            and required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC
            and (imported_edit_evidence is None or eff_before_mpd is None)
        ):
            reasons.append(
                "MISSING_SPARE_STOCK_BASELINE: spare-bin imported edit verification requires ImportedEditEvidence with baseline MPD."
            )
        else:
            eff_alias = eff_inv_snapshot.allow_mold_alias_substitution if eff_inv_snapshot is not None else True
            mpd_used = compute_normalized_mpd_usage(
                mpd_leaves,
                inventory_ledger_report.mode,
                catalog_policy,
                allow_mold_alias_substitution=eff_alias,
            )
            if inventory_ledger_report.is_total_stock or eff_before_mpd is None:
                expected_used = mpd_used
            else:
                expected_used = {
                    k: cnt - before_mpd_usage.get(k, 0)
                    for k, cnt in mpd_used.items()
                    if cnt > before_mpd_usage.get(k, 0)
                }

            all_inv_keys = sorted(
                set(inventory_ledger_report.usable_under_policy)
                | set(inventory_ledger_report.used)
                | set(inventory_ledger_report.remaining)
                | set(expected_used)
            )
            for k in all_inv_keys:
                usable_k = inventory_ledger_report.usable_under_policy.get(k, 0)
                exp_u = expected_used.get(k, 0)
                rep_u = inventory_ledger_report.used.get(k, 0)
                rep_rem = inventory_ledger_report.remaining.get(k, 0)
                if exp_u > usable_k:
                    reasons.append(
                        f"INVENTORY_LEDGER_OVERRUN: exported .mpd consumes {exp_u}x {k!r} > usable {usable_k}"
                    )
                    break
                if rep_u != exp_u:
                    reasons.append(
                        f"INVENTORY_LEDGER_SCENE_MISMATCH: ledger reports used[{k!r}]={rep_u}, actual scene consumption is {exp_u}"
                    )
                    break
                if rep_rem != usable_k - rep_u:
                    reasons.append(
                        f"INVENTORY_LEDGER_OVERRUN: remaining[{k!r}]={rep_rem} != usable({usable_k}) - used({rep_u})"
                    )
                    break

    enforce_full_dat = is_complete_official_ldraw_library(resolve_ldraw_library_dir()) and not allow_legacy_v2
    dat_rep = verify_delivered_mpd_dat_and_joints(
        stamped_mpd,
        assembly=assembly,
        z_datum_shift_ldu=int(getattr(strict_rec, "z_datum_shift_ldu", 0)),
        retained_instance_ids=(
            imported_edit_evidence.retained_instance_ids if imported_edit_evidence is not None else ()
        ),
        require_full_dat_coverage=enforce_full_dat,
        enforce_single_clutch_component=False if eff_legacy_multi else None,
        max_clutch_components=None if eff_legacy_multi else max_allowed_clutch,
    )
    if not dat_rep.passed:
        reasons.extend(dat_rep.reasons)

    passed = len(reasons) == 0
    statuses["inventory_conservation"] = "PASS" if not any("INVENTORY" in r for r in reasons) else "FAIL"
    statuses["mpd_roundtrip_bijection"] = (
        "PASS" if not any(r.startswith(("MPD_REPARSE", "MPD_STRICT")) for r in reasons) else "FAIL"
    )
    statuses["dat_mesh_and_joint_alignment"] = dat_rep.status.value
    statuses["physical_validation"] = "UNKNOWN"

    prov: Optional[ProvenanceManifest] = None
    if passed:
        _, _, _, ldcfg_sha = load_color_crosswalk()
        mpd_sha = hashlib.sha256(stamped_mpd.encode("utf-8")).hexdigest()
        side_sha = hashlib.sha256(json.dumps(sidecar, sort_keys=True).encode("utf-8")).hexdigest()
        cert_sha = hashlib.sha256(json.dumps(cert_json, sort_keys=True).encode("utf-8")).hexdigest()
        inv_ledger_sha = hashlib.sha256(
            inventory_ledger_report.model_dump_json().encode("utf-8")
        ).hexdigest()
        before_sha = (
            hashlib.sha256(imported_edit_evidence.before_mpd_text.encode("utf-8")).hexdigest()
            if imported_edit_evidence is not None
            else (
                hashlib.sha256(eff_before_mpd.encode("utf-8")).hexdigest()
                if eff_before_mpd is not None
                else None
            )
        )
        ev_sha = (
            hashlib.sha256(imported_edit_evidence.model_dump_json().encode("utf-8")).hexdigest()
            if imported_edit_evidence is not None
            else None
        )
        synth_snap = eff_inv_snapshot or InventoryInputSnapshot(
            mode=inventory_ledger_report.mode,  # type: ignore[arg-type]
            format_kind="DICT",
            colored_counts=(
                dict(inventory_ledger_report.supplied)
                if inventory_ledger_report.mode == "FINITE_COLORED"
                else {}
            ),
            shape_counts=(
                dict(inventory_ledger_report.supplied)
                if inventory_ledger_report.mode == "FINITE_SHAPE_ONLY"
                else {}
            ),
            is_total_stock=inventory_ledger_report.is_total_stock,
        )
        eff_ctx = constraint_context or VerifiedConstraintContext(
            inventory_input_snapshot=synth_snap,
            foundation_policy=expected_foundation_policy,
            baseplate_in_bom=True,
            catalog_license_policy=catalog_policy,
            model_license_policy=model_policy,
            locked_instance_ids=tuple(locked_instance_ids),
            before_mpd_sha256=before_sha if imported_edit_evidence is not None else None,
            edit_kind=imported_edit_evidence.edit_kind if imported_edit_evidence is not None else None,
        )
        inv_input_sha = eff_ctx.inventory_input_snapshot_sha256()
        ctx_sha = eff_ctx.sha256()
        prov = ProvenanceManifest(
            mpd_sha256=mpd_sha,
            sidecar_sha256=side_sha,
            reparsed_bijection_sha256=hashlib.sha256(f"{mpd_sha}:{side_sha}".encode("utf-8")).hexdigest(),
            certificate_artifact_sha256=cert_sha,
            inventory_snapshot_sha256=inv_input_sha,
            inventory_input_snapshot_sha256=inv_input_sha,
            inventory_ledger_sha256=inv_ledger_sha,
            constraint_context_sha256=ctx_sha,
            before_mpd_sha256=before_sha,
            imported_edit_evidence_sha256=ev_sha,
            catalog_sha256=str(cert_art.catalog_sha256),
            ldconfig_sha256=ldcfg_sha,
            kernel_version=_resolve_topo_brick_version(tb),
            certificate_schema_version=str(cert_art.schema_version),
            catalog_license_policy=catalog_policy,
            model_license_policy=model_policy,
            active_providers=dict(active_providers or {}),
            dat_alignment_status=dat_rep.status,
            physical_validation_status="UNKNOWN",
            profile_non_claims=CERTIFICATION_PROFILE_NON_CLAIMS[required_profile],
        )

    return FinalArtifactGateOutcome(
        passed=passed,
        reasons=tuple(reasons),
        stamped_mpd_text=stamped_mpd,
        instance_sidecar_json=sidecar,
        certificate_json=cert_json,
        mandatory_cert_statuses=statuses,
        provenance_manifest=prov,
        imported_edit_evidence=imported_edit_evidence,
        dat_alignment_status=dat_rep.status,
        dat_alignment_diagnostics={
            **dat_rep.diagnostics,
            "total_leaves": dat_rep.total_leaves,
            "resolved_dat_leaves": dat_rep.resolved_dat_leaves,
            "missing_dat_part_ids": list(dat_rep.missing_dat_part_ids),
            "max_envelope_err_ldu": dat_rep.max_envelope_err_ldu,
            "max_joint_gap_ldu": dat_rep.max_joint_gap_ldu,
            "floating_part_ids": list(dat_rep.floating_part_ids),
            "mismatched_part_ids": list(dat_rep.mismatched_part_ids),
            "clutch_component_count": dat_rep.clutch_component_count,
            "disconnected_clutch_part_ids": list(dat_rep.disconnected_clutch_part_ids),
        },
    )
