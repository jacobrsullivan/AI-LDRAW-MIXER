"""
`ai-ldraw-mixer` Command-Line Interface (`mixer_architect/cli.py`, `v0.8.1`).

Commands:
  - `(default / no subcommand)`: 1-command Studio launcher (`uvx ai-ldraw-mixer` / `ai-ldraw-mixer`):
    auto-downloads official LDraw `complete.zip` (`CC-BY-4.0`) on first launch if needed, starts the
    3D Studio server, and opens `http://127.0.0.1:8765` in the default browser (`--port`, `--no-open`, `--ldraw`).
  - `models status`: Inspect host RAM, disk, Metal compiler, `topo_brick` capabilities, and
    `model-provenance-lock.json` license/cache status.
  - `models setup`: Explicit license-gated model weight setup with `STRICT_PERMISSIVE_DEFAULT` vs.
    `OPT_IN_EXTENDED_WEIGHTS` disclosures (`--dry-run` default, `--download` to fetch).
  - `catalog export-attribution-only`: Strip `CC-BY-SA-4.0` `TIER_B` LDCad Shadow records into a
    clean `ATTRIBUTION_ONLY_CATALOG` JSON.gz bundle (`DATA_LICENSE.md` compliance).
  - `build`: Run certified Text / Mesh / Image -> `.mpd` + `.cert.json` + `.sidecar.json` + `.bundle.json`.
  - `edit`: Run transactional `UC5` studio editing preserving prior finite/spare inventory & policy context (`N06`).
  - `verify`: Run standalone post-export Final Artifact, independent verifier, `ImportedEditEvidence` replay,
    exact inventory usage equality, and full `ProvenanceManifest` SHA-256 verification (`N03`, `N07`).
  - `instructions`: Plan and check a building order for a verified `.mixer.zip` (`--plan-only`); the PDF
    booklet is drawn and exported in the Studio.
  - `bootstrap-ldraw`: Opt-in official LDraw `complete.zip` (`CC-BY-4.0`) downloader & safe extractor
    populating `MIXER_DATA_DIR/ldraw/official` for 3D `.dat` rendering and alignment verification.
  - `serve`: Start the Unified Studio FastAPI + SSE + WebSocket + LDraw `.dat` server (`127.0.0.1:8765`).
"""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
from typing import Any, Dict, List, Optional
import typer

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CatalogLicensePolicy,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    VerifiedConstraintContext,
    VlmCritiqueStatus,
    default_mixer_data_dir,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import run_in_cancellable_worker
from mixer_architect.verification.artifact_delivery import (
    verify_and_unpack_mixer_zip_bytes,
    verify_persisted_artifact_bundle,
    write_persisted_artifact_bundle,
)

app = typer.Typer(name="ai-ldraw-mixer", no_args_is_help=False, add_completion=False)
models_app = typer.Typer(name="models", no_args_is_help=True)
catalog_app = typer.Typer(name="catalog", no_args_is_help=True)
app.add_typer(models_app, name="models")
app.add_typer(catalog_app, name="catalog")


def _detect_metal_compiler() -> Optional[str]:
    if platform.system() != "Darwin":
        return None
    try:
        out = subprocess.check_output(
            ["xcrun", "--find", "metal"], stderr=subprocess.DEVNULL, text=True
        ).strip()
        return out or None
    except Exception:
        return None


def _write_cli_artifact_bundle(
    output_mpd: Path,
    req: ArchitectRequest,
    res: ArchitectResult,
) -> Path:
    """Backwards-compatible wrapper around `write_persisted_artifact_bundle`."""
    bundle_path = write_persisted_artifact_bundle(output_mpd, req, res)
    assert bundle_path is not None
    return bundle_path


def _cli_supervised_pipeline_worker(job_id: str, request: ArchitectRequest) -> ArchitectResult:
    """Top-level picklable entrypoint for supervised CLI `build` / `edit` execution (`W3.2`, `R05`)."""
    return execute_architect_pipeline(JobExecutionContext(job_id=job_id, request=request))


def _run_cli_request_supervised(job_id: str, req: ArchitectRequest) -> ArchitectResult:
    try:
        return run_in_cancellable_worker(
            _cli_supervised_pipeline_worker,
            (job_id, req),
            timeout_s=float(req.budget.max_wall_clock_s),
        )
    except TimeoutError as exc:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=job_id,
            terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
            stopping_reason=f"Exceeded max_wall_clock_s ({req.budget.max_wall_clock_s:.3f}s): {exc}",
            cert_profile=req.required_cert_profile,
        )


def _load_inventory_file_snapshot(path: Path, *, is_total_stock: bool = True) -> InventoryInputSnapshot:
    if not path.is_file():
        raise typer.BadParameter(f"Inventory file does not exist: {path}")
    raw = path.read_text(encoding="utf-8")
    ext = path.suffix.lower()
    if ext == ".json":
        data = json.loads(raw)
        if isinstance(data, dict) and "mode" in data and ("format_kind" in data or "colored_counts" in data):
            snap = InventoryInputSnapshot.model_validate(data)
            return snap.model_copy(update={"is_total_stock": is_total_stock}) if "is_total_stock" not in data else snap
        if isinstance(data, dict) and isinstance(data.get("colored_counts"), dict):
            return InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="DICT",
                colored_counts={str(k): int(v) for k, v in data["colored_counts"].items()},
                is_total_stock=is_total_stock,
                allow_mold_alias_substitution=True,
            )
        if isinstance(data, dict) and isinstance(data.get("shape_counts"), dict):
            return InventoryInputSnapshot(
                mode="FINITE_SHAPE_ONLY",
                format_kind="DICT",
                shape_counts={str(k): int(v) for k, v in data["shape_counts"].items()},
                is_total_stock=is_total_stock,
                allow_mold_alias_substitution=True,
            )
        if isinstance(data, dict):
            return InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="DICT",
                colored_counts={str(k): int(v) for k, v in data.items()},
                is_total_stock=is_total_stock,
                allow_mold_alias_substitution=True,
            )
        raise typer.BadParameter(f"Unsupported inventory JSON structure in {path}")
    if ext == ".csv":
        return InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="REBRICKABLE_CSV",
            raw_payload=raw,
            is_total_stock=is_total_stock,
            allow_mold_alias_substitution=True,
        )
    if ext == ".xml":
        return InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="BRICKLINK_XML",
            raw_payload=raw,
            is_total_stock=is_total_stock,
            allow_mold_alias_substitution=True,
        )
    if ext in (".mpd", ".ldr"):
        return InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="LDR_MPD",
            raw_payload=raw,
            is_total_stock=is_total_stock,
            allow_mold_alias_substitution=True,
        )
    raise typer.BadParameter(f"Unsupported inventory file extension {ext!r} (expected .json, .csv, .xml, .mpd, .ldr).")


def _restore_inventory_from_prior_bundle(prior_bundle: Dict[str, Any]) -> InventoryInputSnapshot:
    """Restore finite/spare inventory constraints from a prior `.bundle.json` (`N06`)."""
    raw_snap = prior_bundle.get("inventory_input_snapshot")
    if isinstance(raw_snap, dict):
        return InventoryInputSnapshot.model_validate(raw_snap)
    raw_led = prior_bundle.get("inventory_ledger")
    if isinstance(raw_led, dict) and raw_led.get("mode") in ("FINITE_COLORED", "FINITE_SHAPE_ONLY"):
        mode_s = str(raw_led["mode"])
        counts_map = raw_led.get("supplied") or raw_led.get("usable_under_policy") or {}
        if mode_s == "FINITE_COLORED":
            return InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="DICT",
                colored_counts={str(k): int(v) for k, v in counts_map.items()},
                is_total_stock=bool(raw_led.get("is_total_stock", True)),
                allow_mold_alias_substitution=True,
            )
        return InventoryInputSnapshot(
            mode="FINITE_SHAPE_ONLY",
            format_kind="DICT",
            shape_counts={str(k): int(v) for k, v in counts_map.items()},
            is_total_stock=bool(raw_led.get("is_total_stock", True)),
            allow_mold_alias_substitution=True,
        )
    return InventoryInputSnapshot(mode="OPEN_CATALOG")


@models_app.command("status")
def models_status(
    policy: ModelLicensePolicy = typer.Option(
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT, "--policy", help="Model license policy gate."
    ),
    locality: LocalityPolicy = typer.Option(
        LocalityPolicy.LOCAL_ONLY, "--locality", help="Execution locality gate."
    ),
) -> None:
    """Report host hardware, Metal toolchain, kernel capabilities, and transitive model license status."""
    data_dir = default_mixer_data_dir()
    hub_dir = data_dir / "models" / "hub"
    disk_free_gb = round(
        shutil.disk_usage(data_dir if data_dir.exists() else Path.cwd()).free / (1024.0**3), 2
    )
    adapter = KernelCapabilityAdapter()
    caps = adapter.get_capabilities()
    reg = ProviderRegistry()

    providers_out = []
    for pid, desc in sorted(reg.providers.items()):
        allowed, reason = reg.check_provider_allowed(pid, policy, locality)
        hf_assets = [a for a in desc.transitive_assets if "/" in a.asset_id]
        primary_repo = hf_assets[0].asset_id if hf_assets else None
        primary_lic = hf_assets[0].license if hf_assets else "N/A"
        repo_slug = "models--" + primary_repo.replace("/", "--") if primary_repo else None
        cached = bool(repo_slug and (hub_dir / repo_slug).exists())
        providers_out.append(
            {
                "provider_id": pid,
                "hf_repo_id": primary_repo,
                "weights_license": primary_lic,
                "pinned_revision": desc.primary_pinned_revision,
                "est_memory_mb": desc.est_memory_mb,
                "transitive_dependencies": [
                    {
                        "asset_id": td.asset_id,
                        "kind": td.kind,
                        "revision": td.revision,
                        "config_sha256": td.config_sha256,
                        "license": td.license,
                    }
                    for td in desc.transitive_assets
                ],
                "allowed_under_policy": allowed,
                "blocked_reason": reason,
                "cached_locally": cached,
            }
        )

    summary = {
        "platform": f"{platform.system()}-{platform.machine()}",
        "data_dir": str(data_dir),
        "disk_free_gb": disk_free_gb,
        "xcode_metal_compiler": _detect_metal_compiler(),
        "active_policy": policy.value,
        "active_locality": locality.value,
        "kernel_capabilities": {
            "version": caps.package_version,
            "certificate_schema": caps.certificate_schema_version,
            "colored_inventory": caps.supports_colored_inventory,
            "hollow_shell": caps.supports_hollow_shell_policy,
            "compositional_mpd": caps.supports_compositional_mpd,
            "landmarks": caps.supports_landmark_attacher,
            "view_priority": caps.supports_view_priority,
            "consumer_api": caps.supports_consumer_api,
            "relying_party_obligations": caps.supports_relying_party_obligations,
            "mpd_roundtrip_verifier": caps.supports_mpd_roundtrip_verifier,
            "world_workbench_frame": caps.supports_world_workbench_frame,
        },
        "catalog_population": adapter.get_catalog_population_summary().to_dict(),
        "providers": providers_out,
    }
    typer.echo(json.dumps(summary, indent=2))


@models_app.command("setup")
def models_setup(
    policy: ModelLicensePolicy = typer.Option(
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT, "--policy"
    ),
    dry_run: bool = typer.Option(
        True, "--dry-run/--download", help="Print plan and disclosures without downloading (pass --download to fetch)."
    ),
) -> None:
    """Inspect or download local checkpoints permitted under `--policy` with explicit license disclosures."""
    reg = ProviderRegistry()
    eligible = []
    blocked = []
    for pid, desc in sorted(reg.providers.items()):
        hf_assets = [a for a in desc.transitive_assets if "/" in a.asset_id]
        if not hf_assets or desc.locality == LocalityPolicy.ALLOW_REMOTE:
            continue
        repo_id = hf_assets[0].asset_id
        w_rev = hf_assets[0].revision
        w_lic = hf_assets[0].license
        ok, reason = reg.check_provider_allowed(pid, policy, LocalityPolicy.LOCAL_ONLY)
        if ok:
            eligible.append((pid, repo_id, w_rev, w_lic))
        else:
            blocked.append((pid, repo_id, reason))

    report = {
        "policy": policy.value,
        "dry_run": dry_run,
        "disclosure": (
            "STRICT_PERMISSIVE_DEFAULT restricts downloads strictly to MIT/Apache-2.0/BSD weights "
            "(zero Meta-DINOv3-Custom or Open RAIL++-M checkpoints)."
            if policy == ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT
            else "OPT_IN_EXTENDED_WEIGHTS ENABLED: includes non-permissive/use-restricted transitive weights "
            "(Meta-DINOv3-Custom / CreativeML-Open-RAIL++-M). Review THIRD_PARTY_NOTICES.md before commercial use."
        ),
        "eligible_downloads": [
            {"provider_id": p, "hf_repo_id": r, "revision": rev, "license": lic}
            for p, r, rev, lic in eligible
        ],
        "blocked_by_policy": [
            {"provider_id": p, "hf_repo_id": r, "reason": rsn} for p, r, rsn in blocked
        ],
    }
    if not dry_run:
        from huggingface_hub import snapshot_download

        data_dir = default_mixer_data_dir() / "models"
        os.environ["HF_HOME"] = str(data_dir)
        for _, repo_id, rev, _ in eligible:
            snapshot_download(repo_id=repo_id, revision=rev if len(rev) == 40 else None)
    typer.echo(json.dumps(report, indent=2))


@catalog_app.command("export-attribution-only")
def export_attribution_only_catalog(
    output: Path = typer.Option(..., "--output", "-o", help="Output .json.gz path for ATTRIBUTION_ONLY_CATALOG."),
) -> None:
    """Export a clean compiled catalog stripping 100% of `CC-BY-SA-4.0` LDCad Shadow records."""
    from topo_brick.interface.brick_catalog import get_declarative_part_spec
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG

    _ = COMPILED_LDRAW_CATALOG.keys()
    kept = {}
    excluded_sa = 0
    for pid, rec in sorted(COMPILED_LDRAW_CATALOG._raw_parts.items()):
        if str(rec.get("t", "")).startswith("TIER_B"):
            excluded_sa += 1
            continue
        spec = get_declarative_part_spec(pid)
        if "CC-BY-SA" in spec.provenance.connector_license:
            excluded_sa += 1
            continue
        kept[pid] = rec

    payload = {
        "catalog_policy": "ATTRIBUTION_ONLY_CATALOG",
        "attribution_only_stripped": True,
        "cc_by_sa_records_included": 0,
        "excluded_cc_by_sa_count": excluded_sa,
        "kept_part_count": len(kept),
        "parts": kept,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(output, "wt", encoding="utf-8") as gz:
        json.dump(payload, gz, sort_keys=True)
    typer.echo(json.dumps({k: v for k, v in payload.items() if k != "parts"}, indent=2))


@app.command("build")
def cli_build(
    prompt: Optional[str] = typer.Option(None, "--prompt", "-p"),
    image: Optional[Path] = typer.Option(None, "--image"),
    mesh: Optional[Path] = typer.Option(None, "--mesh"),
    inventory_preset: Optional[str] = typer.Option(None, "--inventory-preset"),
    inventory_file: Optional[Path] = typer.Option(
        None, "--inventory-file", "--inventory", help="Path to finite inventory (.json, .csv, .xml, .mpd, .ldr)."
    ),
    spare_stock: bool = typer.Option(False, "--spare-stock", help="Treat finite inventory as spare-only stock."),
    foundation: FoundationPolicySpec = typer.Option(FoundationPolicySpec.CLUTCHED_BASEPLATE, "--foundation"),
    catalog_policy: CatalogLicensePolicy = typer.Option(
        CatalogLicensePolicy.FULL_COMPILED_CATALOG, "--catalog-policy"
    ),
    archetype: Optional[str] = typer.Option(
        None,
        "--archetype",
        help="Explicitly override procedural archetype ID (validated against SUPPORTED_PROCEDURAL_ARCHETYPE_IDS).",
    ),
    accept_static_pose: bool = typer.Option(
        False,
        "--accept-static-pose",
        help="Explicitly accept a static pose build (CERTIFIED_PARTIAL) when prompt requests functional motion.",
    ),
    offline: bool = typer.Option(False, "--offline"),
    wall_clock: Optional[float] = typer.Option(None, "--wall-clock", help="Override max_wall_clock_s budget."),
    output: Path = typer.Option(..., "--output", "-o", help="Target .mpd output file."),
) -> None:
    """Generate a mechanically certified LDraw `.mpd` creation + `.bundle.json` from text, mesh, or image."""
    from pydantic import ValidationError

    if inventory_preset and inventory_file:
        raise typer.BadParameter("Specify at most one of --inventory-preset or --inventory-file/--inventory.")
    if inventory_file is not None:
        inv = _load_inventory_file_snapshot(inventory_file, is_total_stock=not spare_stock)
    elif inventory_preset:
        inv = InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id=inventory_preset,
            is_total_stock=not spare_stock,
            allow_mold_alias_substitution=True,
        )
    else:
        inv = InventoryInputSnapshot(mode="OPEN_CATALOG")

    budget = JobBudget(max_wall_clock_s=wall_clock) if wall_clock is not None else JobBudget()
    try:
        req = ArchitectRequest(
            request_id=f"cli-build-{output.stem}",
            text_prompt=prompt,
            image_path=str(image) if image else None,
            mesh_path=str(mesh) if mesh else None,
            accepted_archetype_override=archetype,
            accept_static_pose_substitute=accept_static_pose,
            foundation_policy=foundation,
            baseplate_in_bom=False,
            catalog_license_policy=catalog_policy,
            inventory_snapshot=inv,
            locality_policy=LocalityPolicy.OFFLINE if offline else LocalityPolicy.LOCAL_ONLY,
            budget=budget,
        )
    except ValidationError as exc:
        typer.echo(
            json.dumps(
                {
                    "terminal_status": TerminalStatus.INVALID_INPUT.value,
                    "stopping_reason": str(exc),
                },
                indent=2,
            )
        )
        raise typer.Exit(code=1) from exc

    res = _run_cli_request_supervised("job-cli-build", req)
    bundle_path: Optional[Path] = None
    if res.mpd_text is not None:
        bundle_path = _write_cli_artifact_bundle(output, req, res)
    typer.echo(
        json.dumps(
            {
                "terminal_status": res.terminal_status.value,
                "stopping_reason": res.stopping_reason,
                "infeasibility_domain": res.infeasibility_domain,
                "budget_exhaustion_kind": res.budget_exhaustion_kind,
                "output_mpd": str(output) if res.mpd_text else None,
                "output_bundle": str(bundle_path) if bundle_path else None,
                "intent_interpretation": (
                    res.intent_interpretation.model_dump(mode="json")
                    if res.intent_interpretation is not None
                    else None
                ),
                "achieved_predicates": list(res.achieved_predicates),
                "unmet_predicates": list(res.unmet_predicates),
                "dat_alignment_status": res.dat_alignment_status.value,
                "physical_validation_status": res.physical_validation_status,
                "vlm_evaluated": res.vlm_evaluated,
                "provider_selection_diagnostics": res.provider_selection_diagnostics,
                "human_recognition_status": res.human_recognition_status,
                "requested_dims_studs_plates": list(res.requested_dims_studs_plates)
                if res.requested_dims_studs_plates
                else None,
                "achieved_dims_studs_plates": list(res.achieved_dims_studs_plates)
                if res.achieved_dims_studs_plates
                else None,
            },
            indent=2,
        )
    )
    if res.terminal_status not in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL):
        raise typer.Exit(code=1)


@app.command("edit")
def cli_edit(
    mpd: Path = typer.Option(..., "--mpd", help="Existing .mpd scene to edit."),
    prompt: str = typer.Option(..., "--prompt", "-p"),
    lock: Optional[List[str]] = typer.Option(None, "--lock", help="Persistent instance IDs to lock."),
    inventory_preset: Optional[str] = typer.Option(None, "--inventory-preset"),
    inventory_file: Optional[Path] = typer.Option(
        None, "--inventory-file", "--inventory", help="Explicit finite inventory file override."
    ),
    open_catalog: bool = typer.Option(
        False, "--open-catalog", help="Explicitly switch from a prior finite kit to unlimited OPEN_CATALOG."
    ),
    spare_stock: Optional[bool] = typer.Option(
        None, "--spare-stock/--total-stock", help="Override spare-only vs. total-stock semantics."
    ),
    foundation: Optional[FoundationPolicySpec] = typer.Option(None, "--foundation"),
    catalog_policy: Optional[CatalogLicensePolicy] = typer.Option(None, "--catalog-policy"),
    output: Path = typer.Option(..., "--output", "-o"),
    offline: Optional[bool] = typer.Option(None, "--offline/--local"),
    wall_clock: Optional[float] = typer.Option(None, "--wall-clock", help="Override max_wall_clock_s budget."),
) -> None:
    """Execute a transactional `UC5` edit inheriting prior inventory/policies/locks unless explicitly overridden (`N06`)."""
    if sum(1 for x in (bool(inventory_preset), inventory_file is not None, open_catalog) if x) > 1:
        raise typer.BadParameter(
            "Specify at most one of --inventory-preset, --inventory-file/--inventory, or --open-catalog."
        )

    mpd_txt = mpd.read_text(encoding="utf-8")
    prior_bundle_path = mpd.with_suffix(".bundle.json")
    prior_cert_path = mpd.with_suffix(".cert.json")
    has_explicit_inv = any((bool(inventory_preset), inventory_file is not None, open_catalog))

    prior_bundle: Dict[str, Any] = {}
    verified_prior_ctx: Optional[VerifiedConstraintContext] = None
    if prior_bundle_path.is_file():
        ok_prior, ver_prior = verify_persisted_artifact_bundle(
            mpd,
            bundle_path=prior_bundle_path,
            allow_legacy_v2=True,
        )
        if not ok_prior:
            typer.echo(
                json.dumps(
                    {
                        "terminal_status": TerminalStatus.INVALID_INPUT.value,
                        "stopping_reason": (
                            f"CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE: {ver_prior.get('reasons')}"
                        ),
                        "reasons": ver_prior.get("reasons", []),
                    },
                    indent=2,
                )
            )
            raise typer.Exit(code=1)
        prior_bundle = json.loads(prior_bundle_path.read_text(encoding="utf-8"))
        if isinstance(prior_bundle.get("constraint_context"), dict):
            verified_prior_ctx = VerifiedConstraintContext.model_validate(
                prior_bundle["constraint_context"]
            )
        else:
            verified_prior_ctx = VerifiedConstraintContext(
                inventory_input_snapshot=InventoryInputSnapshot.model_validate(
                    prior_bundle["inventory_input_snapshot"]
                ),
                foundation_policy=FoundationPolicySpec(prior_bundle["foundation_policy"]),
                baseplate_in_bom=bool(prior_bundle.get("baseplate_in_bom", True)),
                catalog_license_policy=CatalogLicensePolicy(prior_bundle["catalog_license_policy"]),
                model_license_policy=ModelLicensePolicy(prior_bundle["model_license_policy"]),
                locked_instance_ids=tuple(str(x) for x in (prior_bundle.get("locked_instance_ids") or ())),
            )
    elif prior_cert_path.is_file() and not has_explicit_inv:
        typer.echo(
            json.dumps(
                {
                    "terminal_status": TerminalStatus.INVALID_INPUT.value,
                    "stopping_reason": (
                        f"CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE: {prior_cert_path.name} exists without "
                        f"{prior_bundle_path.name}; pass an explicit inventory flag (--inventory-preset, "
                        "--inventory-file, or --open-catalog) or restore the artifact bundle."
                    ),
                    "reasons": [f"MISSING_ARTIFACT_BUNDLE: {prior_bundle_path}"],
                },
                indent=2,
            )
        )
        raise typer.Exit(code=1)

    eff_foundation = foundation or (
        verified_prior_ctx.foundation_policy
        if verified_prior_ctx is not None
        else FoundationPolicySpec.TABLE_FRICTION_ONLY
    )
    eff_baseplate_in_bom = (
        verified_prior_ctx.baseplate_in_bom if verified_prior_ctx is not None else True
    )
    eff_catalog = catalog_policy or (
        verified_prior_ctx.catalog_license_policy
        if verified_prior_ctx is not None
        else CatalogLicensePolicy.FULL_COMPILED_CATALOG
    )
    eff_model_pol = (
        verified_prior_ctx.model_license_policy
        if verified_prior_ctx is not None
        else ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT
    )
    if offline is not None:
        eff_locality = LocalityPolicy.OFFLINE if offline else LocalityPolicy.LOCAL_ONLY
    elif prior_bundle.get("locality_policy"):
        eff_locality = LocalityPolicy(prior_bundle["locality_policy"])
    else:
        eff_locality = LocalityPolicy.OFFLINE

    eff_locks = (
        tuple(lock)
        if lock is not None
        else (verified_prior_ctx.locked_instance_ids if verified_prior_ctx is not None else ())
    )

    eff_total_stock = True if spare_stock is None else (not spare_stock)
    if open_catalog:
        inv = InventoryInputSnapshot(mode="OPEN_CATALOG")
    elif inventory_file is not None:
        inv = _load_inventory_file_snapshot(inventory_file, is_total_stock=eff_total_stock)
    elif inventory_preset:
        inv = InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id=inventory_preset,
            is_total_stock=eff_total_stock,
            allow_mold_alias_substitution=True,
        )
    elif verified_prior_ctx is not None:
        inv = verified_prior_ctx.inventory_input_snapshot
        if spare_stock is not None:
            inv = inv.model_copy(update={"is_total_stock": not spare_stock})
    else:
        inv = InventoryInputSnapshot(mode="OPEN_CATALOG")

    budget = JobBudget(max_wall_clock_s=wall_clock) if wall_clock is not None else JobBudget()
    req = ArchitectRequest(
        request_id=f"cli-edit-{output.stem}",
        text_prompt=prompt,
        existing_mpd_text=mpd_txt,
        locked_instance_ids=eff_locks,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=eff_foundation,
        baseplate_in_bom=eff_baseplate_in_bom,
        catalog_license_policy=eff_catalog,
        model_license_policy=eff_model_pol,
        inventory_snapshot=inv,
        locality_policy=eff_locality,
        budget=budget,
    )
    res = _run_cli_request_supervised("job-cli-edit", req)
    bundle_path: Optional[Path] = None
    if res.mpd_text is not None:
        bundle_path = _write_cli_artifact_bundle(output, req, res)
    typer.echo(
        json.dumps(
            {
                "terminal_status": res.terminal_status.value,
                "stopping_reason": res.stopping_reason,
                "infeasibility_domain": res.infeasibility_domain,
                "new_scene_revision": res.new_scene_revision,
                "output_mpd": str(output) if res.mpd_text else None,
                "output_bundle": str(bundle_path) if bundle_path else None,
                "intent_interpretation": (
                    res.intent_interpretation.model_dump(mode="json")
                    if res.intent_interpretation is not None
                    else None
                ),
            },
            indent=2,
        )
    )
    if res.terminal_status not in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL):
        raise typer.Exit(code=1)


@app.command("verify")
def cli_verify(
    mpd_arg: Optional[Path] = typer.Argument(None, help="Path to .mpd artifact to verify."),
    mpd: Optional[Path] = typer.Option(None, "--mpd", help="Path to .mpd artifact to verify."),
    cert: Optional[Path] = typer.Option(None, "--cert", help="Optional explicit .cert.json path."),
    bundle: Optional[Path] = typer.Option(None, "--bundle", help="Optional explicit .bundle.json path."),
    profile: Optional[CertificationProfile] = typer.Option(None, "--profile"),
    foundation: Optional[FoundationPolicySpec] = typer.Option(None, "--foundation"),
    catalog_policy: Optional[CatalogLicensePolicy] = typer.Option(None, "--catalog-policy"),
    allow_unbundled_cert: bool = typer.Option(
        False,
        "--allow-unbundled-cert",
        help="Explicitly allow standalone .mpd + .cert.json verification when no .bundle.json exists.",
    ),
    allow_legacy_v2: bool = typer.Option(
        False,
        "--allow-legacy-v2",
        help="Explicitly allow legacy bundle_version='2.0' / schema_version='1.1.0' verification.",
    ),
) -> None:
    """
    Run standalone post-export Final Artifact, independent verifier, `ImportedEditEvidence` replay,
    exact inventory usage equality, and full `ProvenanceManifest` SHA-256 verification (`W1`, `N01`–`N03`, `N07`).
    """
    target_mpd = mpd or mpd_arg
    if target_mpd is None:
        raise typer.BadParameter("Provide <mpd> path or --mpd <path>.")

    if str(target_mpd).lower().endswith(".zip"):
        passed, summary = verify_and_unpack_mixer_zip_bytes(
            target_mpd.read_bytes(),
            allow_legacy_v2=allow_legacy_v2,
        )
        summary.pop("mpd_text", None)
        summary.pop("bundle_json", None)
        summary.pop("verified_bundle_components", None)
    else:
        passed, summary = verify_persisted_artifact_bundle(
            target_mpd,
            cert_path=cert,
            bundle_path=bundle,
            profile_override=profile,
            foundation_override=foundation,
            catalog_policy_override=catalog_policy,
            allow_unbundled_cert=allow_unbundled_cert,
            allow_legacy_v2=allow_legacy_v2,
        )
    typer.echo(json.dumps(summary, indent=2))
    if not passed:
        raise typer.Exit(code=1)


@app.command("instructions")
def cli_instructions(
    model: Path = typer.Argument(..., help="Verified model bundle (.mixer.zip)."),
    plan_only: bool = typer.Option(
        False, "--plan-only", help="Write the checked building plan as JSON. Required: the PDF needs the Studio."
    ),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Plan file to write (default: <model>.plan.json)."),
    density: str = typer.Option("standard", "--density", help="beginner, standard or expert."),
    stepped_mpd: Optional[Path] = typer.Option(
        None, "--stepped-mpd", help="Also write an ordinary LDraw file with steps, for LPub3D or BrickLink Studio."
    ),
) -> None:
    """Plan a step-by-step building order that a person can follow, and check it independently."""
    from mixer_architect.instructions.contracts import Density, InstructionError, InstructionOptions
    from mixer_architect.instructions.parts_list import owned_from_bundle_json
    from mixer_architect.instructions.service import create_instruction_plan
    from mixer_architect.instructions.stepped_mpd import to_stepped_mpd

    if not plan_only:
        raise typer.BadParameter(
            "The PDF is drawn in the Studio: run 'ai-ldraw-mixer', open the model and choose Export instructions. "
            "Use --plan-only to write the building plan here."
        )
    if not model.is_file():
        raise typer.BadParameter(f"Model does not exist: {model}")
    if density not in {d.value for d in Density}:
        raise typer.BadParameter("--density must be beginner, standard or expert.")

    passed, summary = verify_and_unpack_mixer_zip_bytes(model.read_bytes())
    parts = summary.get("verified_bundle_components") or {}
    if not passed or not parts:
        typer.echo(f"Not a verified model: {'; '.join(str(r) for r in summary.get('reasons') or [])}", err=True)
        raise typer.Exit(code=1)
    try:
        plan = create_instruction_plan(
            parts["mpd_text"],
            parts["cert_json_text"],
            options=InstructionOptions(density=Density(density)),
            title=model.name,
            owned=owned_from_bundle_json(parts.get("bundle_json_text")),
        )
    except InstructionError as exc:
        typer.echo(f"{exc.code}: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    stem = model.name.removesuffix(".zip").removesuffix(".mixer")
    target = out or model.with_name(f"{stem}.plan.json")
    target.write_text(plan.canonical_json() + "\n", encoding="utf-8")
    if stepped_mpd is not None:
        stepped_mpd.write_text(to_stepped_mpd(plan, parts["mpd_text"]), encoding="utf-8")
    typer.echo(
        f"{target}: {plan.total_parts} parts, {sum(len(a.steps) for a in plan.assemblies)} steps, "
        f"{len(plan.assemblies) - 1} sub-assemblies"
    )


@app.command("critique")
def cli_critique(
    target_arg: Optional[Path] = typer.Argument(None, help="Path to .mpd/.ldr or .mixer.zip artifact to critique."),
    mpd: Optional[Path] = typer.Option(None, "--mpd", help="Path to .mpd/.ldr or .mixer.zip artifact to critique."),
    prompt: Optional[str] = typer.Option(None, "--prompt", help="Optional subject prompt for domain inference / Pass 2 rubric."),
    inventory_mode: Optional[str] = typer.Option(
        None, "--inventory-mode", help="Inventory mode (OPEN_CATALOG, FINITE_COLORED, FINITE_SHAPE_ONLY)."
    ),
    domain: Optional[str] = typer.Option(
        None, "--domain", help="Explicit subject domain (e.g. VEHICLE_AIRCRAFT)."
    ),
    contact_sheet: Optional[Path] = typer.Option(
        None, "--contact-sheet", help="Optional 6-view unbadged contact sheet PNG for two-pass local VLM critique."
    ),
    offline: bool = typer.Option(
        True, "--offline/--no-offline", help="Run deterministic 3D LDU & mold-taxonomy telemetry offline (pass --no-offline to enable advisory local MLX VLM critique)."
    ),
) -> None:
    """
    Compute 3D LDU silhouette & `15,684`-mold catalog expressiveness telemetry (`Issue #19a`)
    and optional advisory two-pass VLM visual critique (`Issue #19b`).
    """
    import zipfile
    from mixer_architect.verification.expressiveness_telemetry import (
        extract_silhouette_and_catalog_telemetry,
    )
    from mixer_architect.verification.ldraw_datum_guard import verify_delivered_mpd_dat_and_joints

    target_path = mpd or target_arg
    if target_path is None:
        raise typer.BadParameter("Provide <path> or --mpd <path>.")
    if not target_path.is_file():
        raise typer.BadParameter(f"Artifact does not exist: {target_path}")

    bundle_dict: Optional[Dict[str, Any]] = None
    if str(target_path).lower().endswith(".zip"):
        mpd_text: Optional[str] = None
        with zipfile.ZipFile(target_path, "r") as zf:
            for name in sorted(zf.namelist()):
                low = name.lower()
                if low.endswith(".bundle.json"):
                    bundle_dict = json.loads(zf.read(name).decode("utf-8"))
                elif low.endswith((".mpd", ".ldr")) and not low.endswith(".sidecar.json") and mpd_text is None:
                    mpd_text = zf.read(name).decode("utf-8")
        if not mpd_text:
            raise typer.BadParameter(f"No .mpd/.ldr payload found in {target_path}")
    else:
        mpd_text = target_path.read_text(encoding="utf-8")
        comp_bundle = target_path.with_suffix(".bundle.json")
        if comp_bundle.is_file():
            try:
                bundle_dict = json.loads(comp_bundle.read_text(encoding="utf-8"))
            except Exception:
                bundle_dict = None

    eff_inv_mode = inventory_mode
    if not eff_inv_mode and isinstance(bundle_dict, dict):
        led = bundle_dict.get("inventory_ledger")
        if isinstance(led, dict) and led.get("mode"):
            eff_inv_mode = str(led["mode"])
    if not eff_inv_mode:
        eff_inv_mode = "OPEN_CATALOG"

    telemetry = extract_silhouette_and_catalog_telemetry(
        mpd_text,
        inventory_mode=eff_inv_mode,
        subject_domain=domain,
        prompt=prompt,
        bundle_dict=bundle_dict,
    )
    dat_rep = verify_delivered_mpd_dat_and_joints(mpd_text, enforce_single_clutch_component=True)

    vlm_block: Dict[str, Any] = {
        "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
        "vlm_evaluated": False,
        "critic_origin": "AUTOMATED_VLM_PROBE",
        "human_recognition_status": "UNMEASURED",
        "reason": "Offline deterministic mode (--offline)" if offline else "Local MLX VLM not run",
        "pass1_blinded_probe": None,
        "pass2_defect_rubric": None,
    }
    if not offline:
        import tempfile as _tempfile
        from mixer_architect.verification.two_pass_vlm_critic import (
            render_unbadged_6view_contact_sheet,
            run_two_pass_vlm_critique,
        )

        if contact_sheet is not None:
            vlm_block = run_two_pass_vlm_critique(
                contact_sheet,
                prompt=prompt or telemetry["subject_domain"],
                inventory_mode=eff_inv_mode,
                subject_domain=telemetry["subject_domain"],
                artifact_role="contact_sheet_6view",
            )
        else:
            with _tempfile.TemporaryDirectory(prefix="mixer_cli_critique_") as td_s:
                auto_sheet = Path(td_s) / "contact_sheet_6view_cli.png"
                render_unbadged_6view_contact_sheet(mpd_text, tile_size_px=640).save(auto_sheet, format="PNG")
                vlm_block = run_two_pass_vlm_critique(
                    auto_sheet,
                    prompt=prompt or telemetry["subject_domain"],
                    inventory_mode=eff_inv_mode,
                    subject_domain=telemetry["subject_domain"],
                    artifact_role="contact_sheet_6view",
                )

    out_payload = {
        "artifact": str(target_path),
        "expressiveness_telemetry": telemetry,
        "mechanical_clutch_and_dat": {
            "passed": bool(dat_rep.passed),
            "status": dat_rep.status.value,
            "clutch_component_count": int(dat_rep.clutch_component_count),
            "max_joint_gap_ldu": float(dat_rep.max_joint_gap_ldu),
            "reasons": list(dat_rep.reasons),
        },
        "vlm_critique": vlm_block,
    }
    typer.echo(json.dumps(out_payload, indent=2))


LDRAW_CC_BY_4_ATTRIBUTION = (
    "LDraw Parts Library & LDConfig.ldr Copyright (c) LDraw.org and contributors, licensed under "
    "Creative Commons Attribution 4.0 International (CC-BY-4.0, https://creativecommons.org/licenses/by/4.0/). "
    "LDraw is a trademark owned and licensed by the Estate of James Jessiman."
)


def _perform_ldraw_bootstrap(
    *,
    dest: Optional[Path] = None,
    archive: Optional[Path] = None,
    url: str = "https://library.ldraw.org/library/updates/complete.zip",
    force: bool = False,
    show_progress: bool = False,
) -> Dict[str, Any]:
    """Download or extract official LDraw `complete.zip` (`CC-BY-4.0`) safely into `target_dir`."""
    import tempfile
    import zipfile

    target_dir = (dest or (default_mixer_data_dir() / "ldraw" / "official")).expanduser().resolve()
    if (target_dir / "parts").is_dir() and not force:
        return {
            "status": "ALREADY_INSTALLED",
            "dest": str(target_dir),
            "license": "CC-BY-4.0",
            "license_uri": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": LDRAW_CC_BY_4_ATTRIBUTION,
        }

    max_uncompressed_bytes = 1536 * 1024 * 1024  # 1.5 GiB ceiling for complete.zip (~480 MB uncompressed)
    max_download_bytes = 256 * 1024 * 1024  # 256 MiB ceiling for compressed complete.zip (~85 MB)

    with tempfile.TemporaryDirectory(prefix="mixer_ldraw_bootstrap_") as tmp_s:
        tmp_dir = Path(tmp_s)
        if archive is not None:
            if not archive.is_file():
                raise typer.BadParameter(f"Archive file does not exist: {archive}")
            zip_path = archive
        else:
            import httpx

            zip_path = tmp_dir / "complete.zip"
            downloaded = 0
            if show_progress:
                from rich.console import Console
                from rich.progress import (
                    BarColumn,
                    DownloadColumn,
                    Progress,
                    SpinnerColumn,
                    TextColumn,
                    TransferSpeedColumn,
                )

                err_console = Console(stderr=True)
                err_console.print(
                    "\n[bold cyan]================================================================================[/bold cyan]\n"
                    "  [bold]AI-LDRAW-MIXER — First-Run LDraw Parts Library Setup[/bold]\n"
                    "[bold cyan]================================================================================[/bold cyan]\n"
                    f"Downloading official LDraw complete.zip (~85 MB -> ~478 MB extracted) to:\n  [green]{target_dir}[/green]\n"
                    f"[dim]{LDRAW_CC_BY_4_ATTRIBUTION}[/dim]\n"
                )
                with httpx.stream("GET", url, follow_redirects=True, timeout=180.0) as resp:
                    resp.raise_for_status()
                    total_hdr = int(resp.headers.get("content-length", "0") or "0") or None
                    with Progress(
                        SpinnerColumn(),
                        TextColumn("[progress.description]{task.description}"),
                        BarColumn(),
                        DownloadColumn(),
                        TransferSpeedColumn(),
                        console=err_console,
                    ) as progress:
                        dl_task = progress.add_task("Downloading complete.zip", total=total_hdr)
                        with zip_path.open("wb") as out_fp:
                            for chunk in resp.iter_bytes(chunk_size=65536):
                                downloaded += len(chunk)
                                if downloaded > max_download_bytes:
                                    raise RuntimeError(
                                        f"Downloaded archive exceeded {max_download_bytes} byte safety limit."
                                    )
                                out_fp.write(chunk)
                                progress.update(dl_task, advance=len(chunk))
            else:
                with httpx.stream("GET", url, follow_redirects=True, timeout=180.0) as resp:
                    resp.raise_for_status()
                    with zip_path.open("wb") as out_fp:
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            downloaded += len(chunk)
                            if downloaded > max_download_bytes:
                                raise RuntimeError(
                                    f"Downloaded archive exceeded {max_download_bytes} byte safety limit."
                                )
                            out_fp.write(chunk)

        stage_extract = (tmp_dir / "extracted").resolve()
        stage_extract.mkdir(parents=True, exist_ok=True)
        extracted_files = 0
        extracted_bytes = 0

        with zipfile.ZipFile(zip_path, mode="r") as zf:
            infos = zf.infolist()
            if show_progress:
                from rich.console import Console
                from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn

                err_console = Console(stderr=True)
                progress_ctx: Any = Progress(
                    SpinnerColumn(),
                    TextColumn("[progress.description]{task.description}"),
                    BarColumn(),
                    MofNCompleteColumn(),
                    console=err_console,
                )
            else:
                from contextlib import nullcontext

                progress_ctx = nullcontext(None)

            with progress_ctx as prog:
                ex_task = prog.add_task("Extracting LDraw parts", total=len(infos)) if prog is not None else None
                for info in infos:
                    if prog is not None and ex_task is not None:
                        prog.update(ex_task, advance=1)
                    unix_mode = (int(info.external_attr) >> 16) & 0o170000
                    if unix_mode == 0o120000:
                        raise ValueError(f"Refusing symlink entry in LDraw archive: {info.filename!r}")
                    if info.is_dir():
                        continue
                    norm = info.filename.replace("\\", "/").lstrip("/")
                    parts_rel = [seg for seg in norm.split("/") if seg]
                    if not parts_rel or ".." in parts_rel:
                        raise ValueError(f"Unsafe path in LDraw archive: {info.filename!r}")
                    if parts_rel[0].lower() == "ldraw" and len(parts_rel) > 1:
                        parts_rel = parts_rel[1:]
                    out_file = (stage_extract / Path(*parts_rel)).resolve()
                    if not out_file.is_relative_to(stage_extract):
                        raise ValueError(f"Archive entry escaped staging root: {info.filename!r}")
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, mode="r") as src_fp, out_file.open("wb") as dst_fp:
                        while True:
                            buf = src_fp.read(65536)
                            if not buf:
                                break
                            extracted_bytes += len(buf)
                            if extracted_bytes > max_uncompressed_bytes:
                                raise ValueError("Uncompressed LDraw archive exceeded 1.5 GiB safety ceiling.")
                            dst_fp.write(buf)
                    extracted_files += 1

        if not (stage_extract / "parts").is_dir():
            raise ValueError("Extracted archive did not contain a top-level 'parts/' directory.")

        target_dir.parent.mkdir(parents=True, exist_ok=True)
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.move(str(stage_extract), str(target_dir))

    return {
        "status": "INSTALLED",
        "dest": str(target_dir),
        "extracted_files": extracted_files,
        "extracted_bytes": extracted_bytes,
        "ldconfig_present": (target_dir / "LDConfig.ldr").is_file(),
        "license": "CC-BY-4.0",
        "license_uri": "https://creativecommons.org/licenses/by/4.0/",
        "attribution": LDRAW_CC_BY_4_ATTRIBUTION,
    }


def _schedule_browser_open_when_healthy(host: str, port: int, timeout_s: float = 15.0) -> None:
    """Poll `/api/health` in a background thread and open the default browser as soon as Studio is ready."""
    import threading
    import time
    import urllib.request
    import webbrowser

    connect_host = "127.0.0.1" if host in ("0.0.0.0", "::", "[::]") else host
    base_url = f"http://{connect_host}:{port}"
    health_url = f"{base_url}/api/health"

    def _wait_and_open() -> None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.15)
        try:
            webbrowser.open(base_url)
        except Exception:
            typer.echo(f"Open your browser to: {base_url}", err=True)

    threading.Thread(target=_wait_and_open, name="mixer-browser-open", daemon=True).start()


def _launch_studio_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    workers: int = 1,
    ldraw: Optional[Path] = None,
    open_browser: bool = False,
    bootstrap_ldraw: bool = False,
    ldraw_archive: Optional[Path] = None,
    allow_lan: bool = False,
    auth_token: Optional[str] = None,
) -> None:
    from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir
    from mixer_studio_server.app import create_studio_server_app, enforce_single_worker_authority

    try:
        enforce_single_worker_authority(explicit_workers=workers)
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc

    is_loopback = host in ("127.0.0.1", "localhost", "::1")
    if not is_loopback and not (allow_lan and auth_token):
        raise typer.BadParameter(
            f"Refusing to bind non-loopback host {host!r} without both --allow-lan and --auth-token (or MIXER_STUDIO_TOKEN)."
        )

    if ldraw is not None:
        resolved_custom = ldraw.expanduser().resolve()
        if not (resolved_custom / "parts").is_dir():
            raise typer.BadParameter(
                f"Custom LDraw directory does not contain 'parts/': {resolved_custom}"
            )
        os.environ["LDRAW_DIR"] = str(resolved_custom)

    active_ldraw = resolve_ldraw_library_dir()
    if active_ldraw is None and bootstrap_ldraw:
        try:
            boot_res = _perform_ldraw_bootstrap(archive=ldraw_archive, show_progress=True)
            os.environ["LDRAW_DIR"] = str(boot_res["dest"])
            active_ldraw = Path(boot_res["dest"])
        except Exception as exc:
            typer.echo(
                f"Warning: Automatic LDraw library download did not complete ({exc}). "
                "Starting Studio with fallback geometry; run 'ai-ldraw-mixer bootstrap-ldraw' when online "
                "or pass '--ldraw /path/to/ldraw'.",
                err=True,
            )

    connect_host = "127.0.0.1" if host in ("0.0.0.0", "::", "[::]") else host
    typer.echo(
        f"\nStarting AI-LDRAW-MIXER 3D Studio (v0.8.1)...\n"
        f"  URL:   http://{connect_host}:{port}\n"
        f"  LDraw: {active_ldraw if active_ldraw is not None else 'not installed (fallback geometry)'}\n",
        err=True,
    )

    import uvicorn

    api_app = create_studio_server_app(allow_lan=allow_lan, auth_token=auth_token)
    if open_browser:
        _schedule_browser_open_when_healthy(host=host, port=port)
    uvicorn.run(api_app, host=host, port=port, workers=1)


@app.callback(invoke_without_command=True)
def cli_root_launcher(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-v",
        help="Print the ai-ldraw-mixer version and exit.",
        is_eager=True,
    ),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address when launching Studio directly."),
    port: int = typer.Option(8765, "--port", help="Port to run the 3D Studio server on."),
    ldraw: Optional[Path] = typer.Option(
        None,
        "--ldraw",
        help="Path to an existing LDraw parts library directory (containing parts/).",
    ),
    open_browser: bool = typer.Option(
        True,
        "--open/--no-open",
        help="Automatically open the 3D Studio in your web browser once ready.",
    ),
    bootstrap_ldraw: bool = typer.Option(
        True,
        "--bootstrap-ldraw/--no-bootstrap-ldraw",
        help="Automatically download official LDraw complete.zip (CC-BY-4.0) on first run if missing.",
    ),
    ldraw_archive: Optional[Path] = typer.Option(
        None,
        "--ldraw-archive",
        hidden=True,
        help="Optional local LDraw complete.zip archive for offline first-run setup.",
    ),
    allow_lan: bool = typer.Option(
        False, "--allow-lan", help="Allow binding outside loopback (requires --auth-token)."
    ),
    auth_token: Optional[str] = typer.Option(
        None,
        "--auth-token",
        envvar="MIXER_STUDIO_TOKEN",
        help="Bearer/session token required on /api/* and WebSocket.",
    ),
) -> None:
    """
    AI-LDRAW-MIXER 3D Virtual Brick Studio & Certified CLI (`v0.8.1`).

    Running `ai-ldraw-mixer` with no subcommand automatically downloads the official LDraw parts
    library on first launch (if needed), starts the 3D Studio server, and opens your browser.
    """
    if version:
        from mixer_architect import __version__

        typer.echo(__version__)
        raise typer.Exit(code=0)

    if ctx.invoked_subcommand is not None:
        return

    _launch_studio_server(
        host=host,
        port=port,
        workers=1,
        ldraw=ldraw,
        open_browser=open_browser,
        bootstrap_ldraw=bootstrap_ldraw,
        ldraw_archive=ldraw_archive,
        allow_lan=allow_lan,
        auth_token=auth_token,
    )


@app.command("bootstrap-ldraw")
def cli_bootstrap_ldraw(
    dest: Optional[Path] = typer.Option(
        None,
        "--dest",
        help="Destination directory for official LDraw library (defaults to MIXER_DATA_DIR/ldraw/official).",
    ),
    archive: Optional[Path] = typer.Option(
        None,
        "--archive",
        help="Optional local LDraw complete.zip archive to extract offline without network access.",
    ),
    url: str = typer.Option(
        "https://library.ldraw.org/library/updates/complete.zip",
        "--url",
        help="Official LDraw complete.zip download URL.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="Re-extract even if destination already contains parts/.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Print LDraw CC-BY-4.0 license disclosure and target paths without downloading or extracting.",
    ),
) -> None:
    """Download or extract official LDraw `complete.zip` (`CC-BY-4.0`) into `MIXER_DATA_DIR/ldraw/official`."""
    target_dir = (dest or (default_mixer_data_dir() / "ldraw" / "official")).expanduser().resolve()
    if dry_run:
        typer.echo(
            json.dumps(
                {
                    "status": "DRY_RUN",
                    "dest": str(target_dir),
                    "source": str(archive) if archive is not None else url,
                    "already_installed": (target_dir / "parts").is_dir(),
                    "license": "CC-BY-4.0",
                    "license_uri": "https://creativecommons.org/licenses/by/4.0/",
                    "attribution": LDRAW_CC_BY_4_ATTRIBUTION,
                },
                indent=2,
            )
        )
        return

    result = _perform_ldraw_bootstrap(
        dest=target_dir,
        archive=archive,
        url=url,
        force=force,
        show_progress=False,
    )
    typer.echo(json.dumps(result, indent=2))


@app.command("serve")
def cli_serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
    workers: int = typer.Option(
        1,
        "--workers",
        help="Single-authority server worker count (must equal 1).",
    ),
    ldraw: Optional[Path] = typer.Option(
        None,
        "--ldraw",
        help="Optional custom LDraw parts library directory (containing parts/).",
    ),
    open_browser: bool = typer.Option(
        False,
        "--open/--no-open",
        help="Open the 3D Studio in your default browser once healthy (disabled by default for headless scripts).",
    ),
    bootstrap_ldraw: bool = typer.Option(
        False,
        "--bootstrap-ldraw/--no-bootstrap-ldraw",
        help="Download official LDraw complete.zip if missing before serving.",
    ),
    allow_lan: bool = typer.Option(
        False, "--allow-lan", help="Allow binding outside loopback (requires --auth-token)."
    ),
    auth_token: Optional[str] = typer.Option(
        None, "--auth-token", envvar="MIXER_STUDIO_TOKEN", help="Bearer/session token required on /api/* and WebSocket."
    ),
) -> None:
    """Launch the Unified Studio FastAPI + SSE + WebSocket + LDraw `.dat` server (headless-safe default)."""
    _launch_studio_server(
        host=host,
        port=port,
        workers=workers,
        ldraw=ldraw,
        open_browser=open_browser,
        bootstrap_ldraw=bootstrap_ldraw,
        allow_lan=allow_lan,
        auth_token=auth_token,
    )


if __name__ == "__main__":
    app()
