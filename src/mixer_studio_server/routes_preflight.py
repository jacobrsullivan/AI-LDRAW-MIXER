"""
Fast Synchronous Pre-Flight Budget & Scale Preview Endpoint (`routes_preflight.py`, Phase E3).

Implements [`extended-use-cases.md`](../../docs/overview/extended-use-cases.md) (`Extended-1` Step 2 & `Extended-3` Step 2)
and [`topo_brick-extension-tech-design.md`](../../docs/architecture/topo_brick-extension-tech-design.md) (§2 Stage 2 & §4.2):
  - Runs `< 50 ms` intent routing + envelope sizing + hollow-shell / hidden-core-filler savings estimation
    BEFORE launching a multi-second build job.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException, Request

from mixer_architect.contracts import (
    ArchitectRequest,
    GenerationRoute,
    LDUBoxModel,
    MPDSubmodelGraph,
    SubmodelDefinitionSpec,
    SubmodelInstanceNode,
    TargetBundle,
)
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.inventory_ledger import InvalidInventoryError, SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.envelope_sizer import (
    analyze_inventory_bottlenecks,
    estimate_required_envelope_ldu3,
    quantize_dims_studs_plates,
    solve_calibrated_scale_factor,
)
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent

router = APIRouter(prefix="/api/architect", tags=["preflight"])


@router.post("/preflight")
def preflight_scale_and_budget_preview(req: ArchitectRequest, http_request: Request) -> Dict[str, Any]:
    if req.image_path is not None or req.mesh_path is not None:
        raise HTTPException(
            status_code=422,
            detail="Direct filesystem paths (image_path/mesh_path) are forbidden over HTTP; use upload_id or image_base64.",
        )
    t0 = time.perf_counter()
    eff_req = req
    if req.upload_id is not None:
        resolver = getattr(http_request.app.state, "upload_resolver", None)
        if resolver is not None:
            kind, resolved_path = resolver(req.upload_id)
            if kind == "mesh":
                eff_req = req.model_copy(update={"mesh_path": str(resolved_path), "upload_id": None})
            else:
                eff_req = req.model_copy(update={"image_path": str(resolved_path), "upload_id": None})

    try:
        ledger = SceneInventoryLedger(eff_req.inventory_snapshot, eff_req.catalog_license_policy)
    except InvalidInventoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    intent = extract_intent_spec(eff_req)
    adapter = KernelCapabilityAdapter()
    pop_summary = adapter.get_catalog_population_summary(eff_req.catalog_license_policy).to_dict()
    ok_cap, cap_reason = adapter.check_request_compatibility(eff_req, intent=intent)
    interp_dump = intent.interpretation.model_dump(mode="json") if intent.interpretation is not None else None
    proposed_alts = list(intent.interpretation.proposed_alternatives) if intent.interpretation is not None else []

    if (
        intent.macro_template_id is None
        and eff_req.existing_mpd_text is None
        and not ok_cap
    ) or (intent.selected_route == GenerationRoute.ROUTE_A_PROCEDURAL_DSL and intent.macro_template_id is None and eff_req.existing_mpd_text is None):
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = cap_reason or "Unrecognized prompt subject; upload a reference photo/mesh or select a supported archetype."
        return {
            "compatible": False,
            "selected_route": intent.selected_route.value,
            "capability_tier": intent.capability_tier.value,
            "subject_category": None,
            "macro_template_id": None,
            "intent_interpretation": interp_dump,
            "proposed_alternatives": proposed_alts,
            "catalog_population": pop_summary,
            "hard_predicates": [],
            "recommended_scale_factor": None,
            "proposed_studs_xy": None,
            "proposed_courses_z": None,
            "hollow_shell_volume_savings_pct": 0.0,
            "hidden_core_filler_savings_pct": 0.0,
            "human_summary": msg,
            "scale_presets": [],
            "warnings": [msg],
            "elapsed_ms": elapsed_ms,
        }

    all_pre_hollowed = False
    if intent.selected_route == GenerationRoute.ROUTE_A_PROCEDURAL_DSL and req.existing_mpd_text is None:
        dsl = synthesize_dsl_from_intent(intent)
        compiled = compile_brick_scene_dsl(dsl)
        bundle = compiled.target_bundle
        all_pre_hollowed = all(s.is_pre_hollowed for s in dsl.submodels)
    else:
        # Nominal single-subject sculptural target envelope (`14x14` studs x `10` courses = `280x280x240 LDU`)
        bundle = TargetBundle(
            bundle_id="preflight-routeb-nominal",
            bounds_ldu=LDUBoxModel(xmin=0, ymin=0, zmin=0, xmax=240, ymax=240, zmax=216),
            surface_area_ldu2=float(2 * (240 * 240 + 240 * 216 + 240 * 216)),
            solid_envelope_volume_ldu3=int(0.55 * 240 * 240 * 216),
            mpd_submodel_graph=MPDSubmodelGraph(
                definitions=(SubmodelDefinitionSpec(definition_name="subject.ldr"),),
                instances=(SubmodelInstanceNode(submodel_instance_id="inst_0", definition_name="subject.ldr"),),
            ),
            geometry_sha256="0" * 64,
        )

    bottlenecks = analyze_inventory_bottlenecks(
        ledger, bundle, req.foundation_policy, req.baseplate_in_bom
    )
    b = bundle.bounds_ldu
    bounds_tup = (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)

    solid_vol_1x = estimate_required_envelope_ldu3(
        bundle, 1.0, 1.0, hollow_shell_enabled=False, all_submodels_pre_hollowed=False
    )
    hollow_vol_1x = estimate_required_envelope_ldu3(
        bundle, 1.0, 1.0, hollow_shell_enabled=True, all_submodels_pre_hollowed=all_pre_hollowed
    )
    hollow_savings_pct = round(100.0 * max(0.0, 1.0 - float(hollow_vol_1x) / float(max(1, solid_vol_1x))), 1)

    if bottlenecks.is_open_catalog:
        rec_scale = 1.45 if req.scale_preset == "MEGASTRUCTURE" else (0.68 if req.scale_preset == "MINI" else 1.0)
        nx_s, ny_s, nz_p = quantize_dims_studs_plates(bounds_tup, rec_scale, rec_scale)
        nz_c = max(1, nz_p // 3)
        est_vol = estimate_required_envelope_ldu3(
            bundle, rec_scale, rec_scale, hollow_shell_enabled=True, all_submodels_pre_hollowed=all_pre_hollowed
        )
        est_pcs = max(24, int(round(est_vol / 28_800.0)))
        summary = (
            f"Open-Catalog ({req.catalog_license_policy.value}): ready to build a `{nx_s}x{ny_s}`-stud × "
            f"`{nz_c}`-course ({est_pcs}+ piece) {intent.subject_category.replace('_', ' ')}."
        )
        filler_savings_pct = 0.0
    else:
        rec_scale = solve_calibrated_scale_factor(
            bundle,
            usable_envelope_ldu3=bottlenecks.canonical_envelope_ldu3,
            hollow_shell_enabled=not all_pre_hollowed,
            all_submodels_pre_hollowed=all_pre_hollowed,
            safety_utilization=0.72,
            max_scale=1.0,
        )
        nx_s, ny_s, nz_p = quantize_dims_studs_plates(
            bounds_tup, rec_scale, rec_scale, force_even_studs=bottlenecks.has_odd_parity_shortage
        )
        nz_c = max(1, nz_p // 3)
        total_pcs = sum(ledger.usable_under_policy.values())
        # §6.3: Compute geometry-backed hidden-core-filler savings estimate from occluded interior ratio & color diversity
        distinct_colors = len({k.rsplit(":", 1)[-1] for k in ledger.usable_under_policy if ":" in k})
        color_div_factor = min(1.0, max(0.25, (distinct_colors - 1) / 8.0)) if distinct_colors > 1 else 0.0
        occluded_wall_frac = max(0.18, min(0.52, float(hollow_vol_1x) / float(max(1, solid_vol_1x)) * 0.58))
        filler_savings_pct = (
            round(100.0 * occluded_wall_frac * color_div_factor, 1)
            if req.inventory_snapshot.allow_hidden_color_substitution and distinct_colors > 1
            else 0.0
        )
        summary = (
            f"Your {total_pcs} usable pieces can build a hollow-walled `{nx_s}x{ny_s}`-stud × `{nz_c}`-course "
            f"{intent.subject_category.replace('_', ' ')} (scale {rec_scale:.2f}x; "
            f"ribbed shell saves ~{hollow_savings_pct:.0f}% interior volume (est.)"
            + (
                f", hidden core filler saves ~{filler_savings_pct:.0f}% exterior color stock (est.))."
                if filler_savings_pct > 0
                else ")."
            )
        )

    presets_out: List[Dict[str, Any]] = []
    preset_defs = [
        ("MINI", "Mini Silhouette", 0.68),
        ("CALIBRATED", "Calibrated Fit (Recommended)", rec_scale if not bottlenecks.is_open_catalog else 1.0),
        ("MAX_HOLLOW_SHELL", "Max Ribbed Hollow Shell", min(1.0, rec_scale * 1.12) if not bottlenecks.is_open_catalog else 1.15),
    ]
    if bottlenecks.is_open_catalog:
        preset_defs.append(("MEGASTRUCTURE", "Megastructure Macro-Blocks (800+ pcs)", 1.45))

    for pid_p, lbl_p, sc_p in preset_defs:
        px, py, pz = quantize_dims_studs_plates(bounds_tup, sc_p, sc_p, force_even_studs=bottlenecks.has_odd_parity_shortage)
        ev = estimate_required_envelope_ldu3(
            bundle, sc_p, sc_p, hollow_shell_enabled=True, all_submodels_pre_hollowed=all_pre_hollowed
        )
        presets_out.append(
            {
                "preset_id": pid_p,
                "label": lbl_p,
                "scale_factor": round(float(sc_p), 3),
                "studs_xy": [px, py],
                "courses_z": max(1, pz // 3),
                "est_pieces": max(16, int(round(ev / 28_800.0))),
                "feasible": bool(bottlenecks.is_open_catalog or ev <= int(bottlenecks.canonical_envelope_ldu3 * 1.05)),
            }
        )

    warnings: List[str] = []
    if not ok_cap and cap_reason:
        warnings.append(cap_reason)
    if intent.interpretation is not None and intent.interpretation.unchecked_modifiers:
        warnings.append(
            "Unverified prompt modifiers (will return CERTIFIED_PARTIAL): "
            + ", ".join(intent.interpretation.unchecked_modifiers)
        )
    if bottlenecks.has_odd_parity_shortage:
        warnings.append("1x1 single-stud parts are scarce; even-parity course snapping enabled automatically.")
    if not bottlenecks.is_open_catalog and not bottlenecks.has_arch_or_lintel_bricks and len(bundle.clearance_exclusions_ldu) > 0:
        warnings.append("Inventory has few long bridging beams; wide arch spans will downscale to safe corbel widths.")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "compatible": ok_cap,
        "selected_route": intent.selected_route.value,
        "capability_tier": intent.capability_tier.value,
        "subject_category": intent.subject_category,
        "macro_template_id": intent.macro_template_id,
        "intent_interpretation": interp_dump,
        "proposed_alternatives": proposed_alts,
        "catalog_population": pop_summary,
        "hard_predicates": [p.model_dump() for p in intent.hard_predicates],
        "recommended_scale_factor": round(float(rec_scale), 4),
        "proposed_studs_xy": [nx_s, ny_s],
        "proposed_courses_z": nz_c,
        "hollow_shell_volume_savings_pct": hollow_savings_pct,
        "hidden_core_filler_savings_pct": filler_savings_pct,
        "human_summary": summary,
        "scale_presets": presets_out,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
    }
