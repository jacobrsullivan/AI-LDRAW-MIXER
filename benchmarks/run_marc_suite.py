"""
Three-Layer `MARC-1..5` Automated Release Benchmark & Resource Qualification Harness
(`benchmarks/run_marc_suite.py`, Rev 3 / `v0.4.0` Remediation §8).

Implements `mixer_architect-implementation-plan.md` (§3 Stage G & §5 Six Release Gates) + `assessment-20Nov.md` (§8):
  - Reports **100% of attempted requests** (never dropping failed or partial runs from denominators).
  - Evaluates `MARC-1` (6 adversarial tamper cases), `MARC-2` (50 held-out architectural prompts +
    3 negative functional-motion controls under strictly **matched** `(3 realizations, 2 iterations)` budgets),
    `MARC-3` (nested `150/400/790` + 3 adversarial kits), `MARC-4A` (30 synthetic lit/shadowed 3D subjects)
    separated from `MARC-4B` (6 end-to-end rendered RGB image holdouts through segmentation + depth + de-lighting
    + `source_photo_*` reprojection), and `MARC-5` (live macOS `ri_phys_footprint` / Linux `VmRSS` post-GC drift
    check + transitive license & catalog hygiene audit).
  - Writes `<default_mixer_data_dir>/benchmarks/marc-verification-ledger.json` and
    `benchmarks/results/marc_verification_summary.json`.
"""

from __future__ import annotations

import argparse
import base64
import gc
import hashlib
import io
import json
import math
from pathlib import Path
import platform
import sys
import time
from typing import Any, Dict, List, Optional
import numpy as np
from PIL import Image

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    SemanticPredicate,
    TerminalStatus,
    default_mixer_data_dir,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.dsl.macros.library import macro_coastal_lighthouse, macro_stepped_ziggurat
from mixer_architect.full_orchestrator import execute_full_architect_orchestrator
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.field_adapters import (
    DirectFieldAdapter,
    build_marc4_ground_truth_subject,
    realize_conditioned_material_field,
)
from mixer_architect.planner.portfolio_search import evaluate_hypothesis_portfolio
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import (
    benchmark_worker_pool_concurrency,
    get_current_phys_footprint_mb,
    get_peak_rss_mb,
    pin_single_threaded_blas,
    release_accelerator_caches,
)
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.dual_renderer import render_mesh_measurement_view
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates


def _metric_family_summary(source: str, values: List[Optional[float]]) -> Dict[str, Any]:
    avail = [float(v) for v in values if v is not None]
    return {
        "source": source,
        "sample_count": len(values),
        "available_denominator": len(avail),
        "unavailable_count": len(values) - len(avail),
        "mean": round(float(np.mean(avail)), 4) if avail else None,
    }


def _wilson_ci(k: int, n: int) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    z = 1.959963984540054
    p = float(k) / float(n)
    den = 1.0 + (z * z) / float(n)
    ctr = (p + (z * z) / (2.0 * float(n))) / den
    hlf = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * float(n))) / float(n))) / den
    return [round(max(0.0, ctr - hlf), 4), round(min(1.0, ctr + hlf), 4)]


def _run_marc4c_arm(
    m4c_manifest: Dict[str, Any],
    m4c_dir: Path,
    frozen_hashes: Dict[str, str],
    locality: LocalityPolicy,
) -> Dict[str, Any]:
    """
    Execute the `n = 6` `MARC-4C` single-subject museum photograph holdout under `locality`,
    reporting both camera-registered 2D IoU (`evaluate_camera_registered_reprojection`),
    bbox-aligned 2D IoU (`evaluate_source_photo_reprojection`), and kit-palette oracle
    `CIEDE2000` (`oracle_kit_palette_min_delta_e00` & `finite_kit_excess_delta_e00`, `W5.2`/`R09`).
    """
    from mixer_architect.perception.delighting import delight_image_rgb
    from mixer_architect.verification.dual_renderer import (
        compute_oracle_kit_palette_min_delta_e00,
        compute_stock_bounded_kit_oracle_delta_e00,
        evaluate_camera_registered_reprojection,
        evaluate_source_photo_reprojection,
    )
    from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict

    open_cert = 0
    finite_cert = 0
    finite_overruns = 0
    open_cam_ious: list[float] = []
    open_aligned_ious: list[float] = []
    open_des: list[float] = []
    finite_cam_ious: list[float] = []
    finite_aligned_ious: list[float] = []
    finite_des: list[float] = []
    oracle_des: list[float] = []
    stock_oracle_des: list[float] = []
    finite_excess_des: list[float] = []
    dat_covs: list[float] = []
    providers: set[str] = set()
    per_photo: list[Dict[str, Any]] = []

    tag_loc = locality.value.lower()
    for it_4c in m4c_manifest["items"]:
        p_img = m4c_dir / str(it_4c["photo_file"])
        p_msk = m4c_dir / str(it_4c["mask_file"])
        assert hashlib.sha256(p_img.read_bytes()).hexdigest() == frozen_hashes[f"marc4c_real_photos/{it_4c['photo_file']}"]
        assert hashlib.sha256(p_msk.read_bytes()).hexdigest() == frozen_hashes[f"marc4c_real_photos/{it_4c['mask_file']}"]

        raw_rgb_4c = np.asarray(Image.open(p_img).convert("RGB"), dtype=np.uint8)
        gt_msk_4c = np.asarray(Image.open(p_msk).convert("L"), dtype=np.uint8) >= 128
        delit_gt_4c = np.clip(
            np.round(delight_image_rgb(raw_rgb_4c.astype(np.float64), gt_msk_4c)), 0, 255
        ).astype(np.uint8)

        req_4c_open = ArchitectRequest(
            request_id=f"m4c-{tag_loc}-open-{it_4c['item_id']}",
            text_prompt=str(it_4c["prompt"]),
            image_path=str(p_img),
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            baseplate_in_bom=False,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
            locality_policy=locality,
            budget=JobBudget(max_kernel_realizations=2),
        )
        res_4c_open = execute_architect_pipeline(
            JobExecutionContext(job_id=f"jm4c-{tag_loc}-open-{it_4c['item_id']}", request=req_4c_open)
        )
        if (
            res_4c_open.terminal_status == TerminalStatus.SUCCEEDED
            and res_4c_open.mpd_text is not None
            and res_4c_open.camera_registration is not None
        ):
            open_cert += 1
            recon_o = reconstruct_assembly_from_mpd_strict(res_4c_open.mpd_text)
            ev_cam_o = evaluate_camera_registered_reprojection(
                recon_o.assembly, res_4c_open.camera_registration, delit_gt_4c, gt_msk_4c
            )
            ev_o = evaluate_source_photo_reprojection(
                recon_o.assembly, delit_gt_4c, gt_msk_4c, azimuth_deg=180.0, elevation_deg=0.0
            )
            cam_iou_o = round(float(ev_cam_o.silhouette_iou_2d), 4)
            iou_o = round(float(ev_o.silhouette_iou_2d), 4)
            de_o = round(float(ev_o.visible_pixel_mean_delta_e00), 4)
        else:
            cam_iou_o, iou_o, de_o = 0.0, 0.0, 100.0
        open_cam_ious.append(cam_iou_o)
        open_aligned_ious.append(iou_o)
        open_des.append(de_o)
        dat_covs.append(float(res_4c_open.reprojection_metrics.get("dat_coverage_ratio", 0.0)))
        if res_4c_open.active_providers.get("route_b_field"):
            providers.add(str(res_4c_open.active_providers["route_b_field"]))

        req_4c_fin = req_4c_open.model_copy(
            update={
                "request_id": f"m4c-{tag_loc}-fin-{it_4c['item_id']}",
                "inventory_snapshot": InventoryInputSnapshot(
                    mode="FINITE_COLORED",
                    format_kind="PRESET_SET",
                    preset_id=str(it_4c.get("inventory_preset", "10698-1")),
                    allow_mold_alias_substitution=True,
                ),
            }
        )
        res_4c_fin = execute_architect_pipeline(
            JobExecutionContext(job_id=f"jm4c-{tag_loc}-fin-{it_4c['item_id']}", request=req_4c_fin)
        )
        from topo_brick.kernel.colored_inventory_allocator import classify_part_surface_exposure
        from topo_brick.kernel.open_catalog_realizer import ciede2000_delta_e, srgb_to_cielab

        usable_f = res_4c_fin.inventory_ledger.usable_under_policy if res_4c_fin.inventory_ledger else None
        oracle_de_f = round(
            compute_oracle_kit_palette_min_delta_e00(delit_gt_4c, gt_msk_4c, usable_f),
            4,
        )
        if (
            res_4c_fin.terminal_status == TerminalStatus.SUCCEEDED
            and res_4c_fin.mpd_text is not None
            and res_4c_fin.camera_registration is not None
        ):
            finite_cert += 1
            recon_f = reconstruct_assembly_from_mpd_strict(res_4c_fin.mpd_text)
            exp_map_f = classify_part_surface_exposure(recon_f.assembly)
            core_iids_f = {iid for iid, exp in exp_map_f.items() if exp.is_occluded_core}
            k_skin_f = max(1, recon_f.assembly.num_parts - len(core_iids_f))
            v_skin_f = max(
                9_600,
                sum(
                    b.volume_ldu3
                    for iid, p in recon_f.assembly.placed_parts.items()
                    if iid not in core_iids_f
                    for b in p.world_boxes
                ),
            )
            ev_cam_f = evaluate_camera_registered_reprojection(
                recon_f.assembly, res_4c_fin.camera_registration, delit_gt_4c, gt_msk_4c
            )
            ev_f = evaluate_source_photo_reprojection(
                recon_f.assembly, delit_gt_4c, gt_msk_4c, azimuth_deg=180.0, elevation_deg=0.0
            )
            cam_iou_f = round(float(ev_cam_f.silhouette_iou_2d), 4)
            iou_f = round(float(ev_f.silhouette_iou_2d), 4)
            de_f = round(float(ev_f.visible_pixel_mean_delta_e00), 4)
            stock_oracle_de_f = round(
                compute_stock_bounded_kit_oracle_delta_e00(
                    delit_gt_4c,
                    gt_msk_4c,
                    usable_f,
                    num_visible_bricks=k_skin_f,
                    required_skin_volume_ldu3=v_skin_f,
                ),
                4,
            )
            # Measure pure chromatic/mold allocation excess on covered foreground pixels (`inter`)
            # above the kit's finite-stock capacity oracle (`stock_bounded_oracle_kit_delta_e00`):
            inter_f = np.asarray(ev_f.foreground_mask, dtype=bool) & gt_msk_4c
            if np.any(inter_f):
                cov_de_f = float(
                    np.mean(
                        ciede2000_delta_e(
                            srgb_to_cielab(ev_f.albedo_rgb[inter_f].astype(np.float64)),
                            srgb_to_cielab(delit_gt_4c[inter_f].astype(np.float64)),
                        )
                    )
                )
                cov_stock_oracle_f = compute_stock_bounded_kit_oracle_delta_e00(
                    delit_gt_4c,
                    inter_f,
                    usable_f,
                    num_visible_bricks=k_skin_f,
                    required_skin_volume_ldu3=v_skin_f,
                )
                excess_de_f = round(max(0.0, cov_de_f - cov_stock_oracle_f), 4)
            else:
                cov_de_f = 100.0
                excess_de_f = 100.0
        else:
            cam_iou_f, iou_f, de_f, cov_de_f, stock_oracle_de_f, excess_de_f = (
                0.0,
                0.0,
                100.0,
                100.0,
                100.0,
                100.0,
            )
        if res_4c_fin.inventory_ledger and (
            res_4c_fin.inventory_ledger.has_overrun or not res_4c_fin.inventory_ledger.is_conserved
        ):
            finite_overruns += 1

        finite_cam_ious.append(cam_iou_f)
        finite_aligned_ious.append(iou_f)
        finite_des.append(de_f)
        oracle_des.append(oracle_de_f)
        stock_oracle_des.append(stock_oracle_de_f)
        finite_excess_des.append(excess_de_f)

        per_photo.append(
            {
                "item_id": it_4c["item_id"],
                "camera_exif_model": it_4c["camera_exif_model"],
                "license": it_4c["license"],
                "open_camera_registered_iou_2d": cam_iou_o,
                "open_bbox_aligned_iou_2d": iou_o,
                "open_catalog_gt_iou_2d": iou_o,
                "open_catalog_delighted_gt_delta_e00": de_o,
                "finite_10698_camera_registered_iou_2d": cam_iou_f,
                "finite_10698_bbox_aligned_iou_2d": iou_f,
                "finite_10698_gt_iou_2d": iou_f,
                "finite_10698_delighted_gt_delta_e00": de_f,
                "finite_10698_covered_pixel_delta_e00": round(cov_de_f, 4),
                "oracle_kit_palette_min_delta_e00": oracle_de_f,
                "stock_bounded_oracle_kit_delta_e00": stock_oracle_de_f,
                "finite_kit_excess_delta_e00": excess_de_f,
            }
        )

    worst_idx = int(np.argmin(open_aligned_ious)) if open_aligned_ious else 0
    worst_photo_id = str(per_photo[worst_idx]["item_id"]) if per_photo else ""
    above_060_cnt = sum(1 for v in open_aligned_ious if v >= 0.60)

    return {
        "benchmark_kind": "SINGLE_SUBJECT_MUSEUM_PHOTOGRAPH_REGRESSION_CC0",
        "locality_execution_mode": locality.value,
        "active_route_b_providers": sorted(providers),
        "attempted_photographs": len(m4c_manifest["items"]),
        "certified_open_catalog_photographs": open_cert,
        "certified_finite_10698_photographs": finite_cert,
        "colored_overrun_count": finite_overruns,
        "camera_registered_silhouette_iou_2d": round(float(np.mean(open_cam_ious)), 4),
        "bbox_aligned_silhouette_iou_2d": round(float(np.mean(open_aligned_ious)), 4),
        "mean_source_photo_silhouette_iou_2d": round(float(np.mean(open_aligned_ious)), 4),
        "mean_source_photo_mean_delta_e00": round(float(np.mean(open_des)), 4),
        "finite_10698_camera_registered_silhouette_iou_2d": round(float(np.mean(finite_cam_ious)), 4),
        "finite_10698_bbox_aligned_silhouette_iou_2d": round(float(np.mean(finite_aligned_ious)), 4),
        "finite_10698_mean_source_photo_silhouette_iou_2d": round(float(np.mean(finite_aligned_ious)), 4),
        "finite_10698_mean_source_photo_mean_delta_e00": round(float(np.mean(finite_des)), 4),
        "mean_oracle_kit_palette_min_delta_e00": round(float(np.mean(oracle_des)), 4),
        "mean_stock_bounded_oracle_kit_delta_e00": round(float(np.mean(stock_oracle_des)), 4),
        "mean_finite_kit_excess_delta_e00": round(float(np.mean(finite_excess_des)), 4),
        "photos_above_060_aligned_iou_count": int(above_060_cnt),
        "min_open_aligned_iou_2d": round(float(min(open_aligned_ious)), 4) if open_aligned_ious else 0.0,
        "worst_photo_id": worst_photo_id,
        "mean_dat_coverage_ratio": round(float(np.mean(dat_covs)), 4),
        "metric_families": {
            "source_photo_silhouette_iou_2d": _metric_family_summary(
                "camera_registered_split_view",
                [p["open_bbox_aligned_iou_2d"] if p["open_bbox_aligned_iou_2d"] > 0.0 else None for p in per_photo],
            ),
            "source_photo_mean_delta_e00": _metric_family_summary(
                "camera_registered_split_view",
                [p["open_catalog_delighted_gt_delta_e00"] if p["open_catalog_delighted_gt_delta_e00"] < 99.9 else None for p in per_photo],
            ),
            "finite_10698_source_photo_silhouette_iou_2d": _metric_family_summary(
                "camera_registered_split_view",
                [p["finite_10698_bbox_aligned_iou_2d"] if p["finite_10698_bbox_aligned_iou_2d"] > 0.0 else None for p in per_photo],
            ),
        },
        "per_photo_results": per_photo,
        "per_photograph_results": per_photo,
    }


def run_full_marc_suite(*, require_neural_providers: bool = False) -> Dict[str, Any]:
    pin_single_threaded_blas()
    from topo_brick.interface.brick_catalog import EXTENDED_BRICK_CATALOG, get_declarative_part_spec
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG

    t_suite0 = time.perf_counter()
    repo_root = Path(__file__).resolve().parents[1]
    fx_dir = repo_root / "benchmarks" / "fixtures"
    frozen_hashes = json.loads((fx_dir / "frozen_fixtures_sha256.json").read_text(encoding="utf-8"))
    adapter = KernelCapabilityAdapter()
    caps = adapter.get_capabilities()
    reg = ProviderRegistry()
    if require_neural_providers:
        from mixer_architect.runtime.provider_registry import is_torch_perception_usable

        early_ok = (
            is_torch_perception_usable()
            and reg.resolve_verified_hf_snapshot(
                "birefnet_mps",
                ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
                LocalityPolicy.LOCAL_ONLY,
                repo_id="ZhengPeng7/BiRefNet_lite",
            )
            is not None
            and reg.resolve_verified_hf_snapshot(
                "silhouette_depth_relief_permissive",
                ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
                LocalityPolicy.LOCAL_ONLY,
                repo_id="depth-anything/Depth-Anything-V2-Small-hf",
            )
            is not None
        )
        if not early_ok:
            raise RuntimeError(
                "NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE: pinned BiRefNet_lite / Depth-Anything-V2 weights "
                "or Torch perception runtime are unavailable on this host."
            )

    # ------------------------------------------------------------------
    # MARC-1: 6 Adversarial Tamper / Certificate Falsification Mutations
    # ------------------------------------------------------------------
    req_m1 = ArchitectRequest(
        request_id="marc1-base",
        text_prompt="small stone watchtower",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 24, "3003:71": 24, "3004:71": 24, "3005:71": 16},
        ),
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_m1 = execute_architect_pipeline(JobExecutionContext(job_id="job-m1", request=req_m1))
    assert res_m1.mpd_text is not None and res_m1.certificate_json is not None and res_m1.inventory_ledger is not None
    asm_m1 = reconstruct_assembly_from_certificate_strict(res_m1.certificate_json)

    m1_rejected = 0
    # 1) Colour tamper in MPD
    mpd_col_bad = res_m1.mpd_text.replace(" 71 ", " 29 ", 1)
    if not verify_and_seal_final_artifact(
        asm_m1,
        mpd_col_bad,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        res_m1.inventory_ledger,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    ).passed:
        m1_rejected += 1
    # 2) Pose shift in MPD
    mpd_pose_bad = res_m1.mpd_text.replace("1 71 ", "1 71 999 ", 1)
    if not verify_and_seal_final_artifact(
        asm_m1,
        mpd_pose_bad,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        res_m1.inventory_ledger,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    ).passed:
        m1_rejected += 1
    # 3) Deleted trace step
    bad_cert_trace = dict(res_m1.certificate_json)
    bad_cert_trace["execution_operations"] = list(bad_cert_trace["execution_operations"])[:-1]
    if not verify_and_seal_final_artifact(
        asm_m1,
        res_m1.mpd_text,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        res_m1.inventory_ledger,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        certificate_override_json=bad_cert_trace,
    ).passed:
        m1_rejected += 1
    # 4) Duplicate persistent instance ID
    first_tag = next(ln for ln in res_m1.mpd_text.splitlines() if "!MIXER_INST" in ln)
    mpd_dup = res_m1.mpd_text.replace(
        first_tag, first_tag + "\n" + first_tag + "\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat", 1
    )
    if not verify_and_seal_final_artifact(
        asm_m1,
        mpd_dup,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        res_m1.inventory_ledger,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    ).passed:
        m1_rejected += 1
    # 5) Foundation policy mismatch (`CLUTCHED_BASEPLATE` cert passed to `TABLE_FRICTION_ONLY` gate)
    bad_cert_fp = dict(res_m1.certificate_json)
    bad_cert_fp["foundation_policy"] = "clutched_baseplate"
    if not verify_and_seal_final_artifact(
        asm_m1,
        res_m1.mpd_text,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        res_m1.inventory_ledger,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        certificate_override_json=bad_cert_fp,
    ).passed:
        m1_rejected += 1
    # 6) +1 Coloured inventory overrun
    used_key = next(k for k, v in res_m1.inventory_ledger.used.items() if v > 0)
    bad_led = res_m1.inventory_ledger.model_copy(
        update={
            "usable_under_policy": {
                **res_m1.inventory_ledger.usable_under_policy,
                used_key: res_m1.inventory_ledger.used[used_key] - 1,
            },
            "remaining": {**res_m1.inventory_ledger.remaining, used_key: -1},
        }
    )
    if not verify_and_seal_final_artifact(
        asm_m1,
        res_m1.mpd_text,
        CertificationProfile.CERT_CORE_STATIC_BUILD,
        FoundationPolicySpec.TABLE_FRICTION_ONLY,
        bad_led,
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    ).passed:
        m1_rejected += 1

    marc1_report = {
        "attempted_mutations": 6,
        "rejected_mutations": m1_rejected,
        "tamper_rejection_rate": round(m1_rejected / 6.0, 4),
    }

    # ------------------------------------------------------------------
    # MARC-2: 50 Held-Out Architectural Prompts + 3 Negative Motion Controls (Matched Budget!)
    # ------------------------------------------------------------------
    m2_data = json.loads((fx_dir / "marc2_heldout_50_prompts.json").read_text("utf-8"))
    m2_records = []
    m2_full_ok = 0
    m2_zm_ok = 0
    m2_cert_ok = 0
    matched_budget = JobBudget(max_kernel_realizations=3, max_refinement_iterations=2)

    for item in m2_data["items"]:
        pid = item["item_id"]
        req_f = ArchitectRequest(
            request_id=f"m2-{pid}",
            text_prompt=item["prompt"],
            route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=matched_budget,
        )
        intent_f = extract_intent_spec(req_f)
        led_f = SceneInventoryLedger(req_f.inventory_snapshot, req_f.catalog_license_policy)
        res_f = execute_full_architect_orchestrator(
            JobExecutionContext(job_id=f"j-{pid}", request=req_f),
            intent_f,
            led_f,
            adapter,
            reg,
            {},
            enable_macro_library=True,
            enable_portfolio=False,
        )
        exp_preds = tuple(SemanticPredicate.model_validate(ep) for ep in item["expert_predicates"])
        comp_ref = compile_brick_scene_dsl(synthesize_dsl_from_intent(intent_f))
        vmin = [min(v[i] for v in comp_ref.merged_verts_ldu) for i in range(2)]
        sx, sy = int(math.floor(float(vmin[0]) / 20.0)) * 20, int(math.floor(float(vmin[1]) / 20.0)) * 20

        is_cert = (
            res_f.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
            and res_f.certificate_json is not None
        )
        if is_cert:
            m2_cert_ok += 1
        exp_frac = 0.0
        if is_cert and res_f.certificate_json is not None:
            asm_f = reconstruct_assembly_from_certificate_strict(res_f.certificate_json)
            _, exp_frac_opt = evaluate_post_realization_predicates(
                asm_f, exp_preds, openings=comp_ref.openings, shift_xy_ldu=(sx, sy)
            )
            exp_frac = float(exp_frac_opt) if exp_frac_opt is not None else 0.0
        if is_cert and exp_frac >= 0.9999:
            m2_full_ok += 1

        # Strictly matched-budget zero-macro comparator (`3 realizations / 2 iterations` on BOTH arms!)
        req_z = req_f.model_copy(update={"request_id": f"m2-zm-{pid}", "budget": matched_budget})
        res_z = execute_full_architect_orchestrator(
            JobExecutionContext(job_id=f"jz-{pid}", request=req_z),
            intent_f,
            SceneInventoryLedger(req_z.inventory_snapshot, req_z.catalog_license_policy),
            adapter,
            reg,
            {},
            enable_macro_library=False,
            enable_portfolio=False,
        )
        if res_z.certificate_json is not None and res_z.terminal_status in (
            TerminalStatus.SUCCEEDED,
            TerminalStatus.CERTIFIED_PARTIAL,
        ):
            asm_z = reconstruct_assembly_from_certificate_strict(res_z.certificate_json)
            _, z_frac = evaluate_post_realization_predicates(
                asm_z, exp_preds, openings=comp_ref.openings, shift_xy_ldu=(sx, sy)
            )
            if z_frac is not None and z_frac >= 0.9999:
                m2_zm_ok += 1

        m2_records.append(
            {
                "item_id": pid,
                "terminal_status": res_f.terminal_status.value,
                "expert_predicate_fraction": round(exp_frac, 4),
            }
        )

    neg_ok = 0
    n_neg = len(m2_data["negative_motion_controls"])
    for nc in m2_data["negative_motion_controls"]:
        rn = execute_architect_pipeline(
            JobExecutionContext(
                job_id=f"jn-{nc['item_id']}",
                request=ArchitectRequest(
                    request_id=f"m2-{nc['item_id']}",
                    text_prompt=nc["prompt"],
                    locality_policy=LocalityPolicy.OFFLINE,
                ),
            )
        )
        if rn.terminal_status == TerminalStatus.UNSUPPORTED_CAPABILITY:
            neg_ok += 1

    marc2_report = {
        "attempted_prompts": len(m2_data["items"]),
        "budget_matched": True,
        "matched_budget": {
            "max_kernel_realizations": matched_budget.max_kernel_realizations,
            "max_refinement_iterations": matched_budget.max_refinement_iterations,
        },
        "certified_deliveries": m2_cert_ok,
        "full_expert_predicate_successes": m2_full_ok,
        "full_success_rate": round(m2_full_ok / 50.0, 4),
        "full_success_wilson_95_ci": _wilson_ci(m2_full_ok, 50),
        "zero_macro_baseline_rate": round(m2_zm_ok / 50.0, 4),
        "lift_over_zero_macro_pp": round((m2_full_ok - m2_zm_ok) * 2.0, 2),
        "negative_motion_controls_blocked": f"{neg_ok}/{n_neg}",
        "negative_motion_controls_passed": neg_ok == n_neg,
        "metric_families": {
            "expert_predicate_fraction": _metric_family_summary(
                "deterministic_semantic_checks",
                [r["expert_predicate_fraction"] if r["terminal_status"] in ("SUCCEEDED", "CERTIFIED_PARTIAL") else None for r in m2_records],
            ),
        },
        "per_item_ledger": m2_records,
    }

    # ------------------------------------------------------------------
    # MARC-3: Nested 150 / 400 / 790 Set 10698-1 + 3 Adversarial Kits
    # ------------------------------------------------------------------
    m3_kits = [
        "10698-nested-150",
        "10698-nested-400",
        "10698-1",
        "adversarial-sparse-odd",
        "adversarial-monochrome",
        "adversarial-no-beams",
    ]
    m3_rows = {}
    m3_overruns = 0
    m3_cert_kits = 0
    dsl_z = macro_stepped_ziggurat()
    dsl_lh = macro_coastal_lighthouse(has_door=False)
    for preset in m3_kits:
        use_dsl = dsl_z if preset.startswith("10698") else dsl_lh
        req_3 = ArchitectRequest(
            request_id=f"m3-{preset}",
            text_prompt="stone monument",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id=preset,
                allow_mold_alias_substitution=True,
            ),
            budget=JobBudget(max_kernel_realizations=4),
        )
        out_3 = evaluate_hypothesis_portfolio(
            JobExecutionContext(job_id=f"jm3-{preset}", request=req_3),
            extract_intent_spec(req_3),
            use_dsl,
            SceneInventoryLedger(req_3.inventory_snapshot, req_3.catalog_license_policy),
            adapter,
            reg,
            {},
        )
        best_3 = out_3.best_candidate
        assert best_3 is not None
        if best_3.cert_profile_passed:
            m3_cert_kits += 1
        if best_3.inventory_ledger.has_overrun or not best_3.inventory_ledger.is_conserved:
            m3_overruns += 1
        m3_rows[preset] = {
            "certified": best_3.cert_profile_passed,
            "useful_volume_ldu3": best_3.useful_volume_ldu3,
            "num_parts": best_3.num_parts_placed,
            "has_overrun": best_3.inventory_ledger.has_overrun,
        }

    marc3_report = {
        "attempted_kits": len(m3_kits),
        "certified_kits": m3_cert_kits,
        "colored_overrun_count": m3_overruns,
        "monotone_volume_150_400_790": (
            m3_rows["10698-nested-150"]["useful_volume_ldu3"]
            <= m3_rows["10698-nested-400"]["useful_volume_ldu3"]
            <= m3_rows["10698-1"]["useful_volume_ldu3"]
        ),
        "kits": m3_rows,
    }

    # ------------------------------------------------------------------
    # MARC-4A: 30 Synthetic Lit/Shadowed 3D Subjects (Conditioned Field Path)
    # ------------------------------------------------------------------
    m4_data = json.loads((fx_dir / "marc4_30_reference_subjects.json").read_text("utf-8"))
    m4_sils = []
    m4_dat_cov = []
    m4_cert = 0
    m4_overruns = 0
    for item in m4_data["items"]:
        vg, fg, _, sh_rgb = build_marc4_ground_truth_subject(item)
        req_4 = ArchitectRequest(
            request_id=f"m4a-{item['item_id']}",
            text_prompt=item["shape_family"],
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            baseplate_in_bom=False,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id=str(item["inventory_preset"]),
                allow_mold_alias_substitution=True,
            ),
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2),
        )
        field_4 = DirectFieldAdapter.build_field(
            vg,
            fg,
            sh_rgb,
            subject_category=str(item["shape_family"]),
            camera_azimuth_deg=float(item["camera_azimuth_deg"]),
            camera_elevation_deg=float(item["camera_elevation_deg"]),
            apply_delighting=True,
        )
        res_4 = realize_conditioned_material_field(
            JobExecutionContext(job_id=f"jm4a-{item['item_id']}", request=req_4),
            extract_intent_spec(req_4),
            field_4,
            SceneInventoryLedger(req_4.inventory_snapshot, req_4.catalog_license_policy),
            adapter,
            reg,
            {},
        )
        if res_4.terminal_status == TerminalStatus.SUCCEEDED:
            m4_cert += 1
        if res_4.inventory_ledger and res_4.inventory_ledger.has_overrun:
            m4_overruns += 1
        m4_sils.append(float(res_4.reprojection_metrics.get("target_mesh_silhouette_iou_2d", 0.0)))
        m4_dat_cov.append(float(res_4.reprojection_metrics.get("dat_coverage_ratio", 0.0)))

    marc4a_report = {
        "benchmark_kind": "SYNTHETIC_LIT_3D_SUBJECTS",
        "attempted_subjects": len(m4_data["items"]),
        "certified_subjects": m4_cert,
        "colored_overrun_count": m4_overruns,
        "mean_2d_silhouette_iou": round(float(np.mean(m4_sils)), 4),
        "mean_dat_coverage_ratio": round(float(np.mean(m4_dat_cov)), 4),
        "metric_families": {
            "target_mesh_silhouette_iou_2d": _metric_family_summary("conditioned_mesh_silhouette", m4_sils),
            "dat_coverage_ratio": _metric_family_summary("official_ldraw_dat_guard", m4_dat_cov),
        },
    }

    # ------------------------------------------------------------------
    # MARC-4B: End-to-End 2D RGB Image Holdout (Segmentation -> Depth/Relief -> De-Lighting -> Source-Photo IoU)
    # ------------------------------------------------------------------
    seen_fams: set[str] = set()
    holdout_6 = []
    for item in m4_data["items"]:
        fam = str(item["shape_family"])
        if fam not in seen_fams:
            seen_fams.add(fam)
            holdout_6.append(item)

    m4b_cert = 0
    m4b_fin_cert = 0
    m4b_overruns = 0
    m4b_src_ious = []
    m4b_src_des = []
    m4b_fin_ious = []
    m4b_fin_des = []
    for item in holdout_6:
        vg, fg, _, sh_rgb = build_marc4_ground_truth_subject(item)
        img_rgb, _, _ = render_mesh_measurement_view(
            vg,
            fg,
            sh_rgb,
            azimuth_deg=180.0,
            elevation_deg=0.0,
            width=192,
            height=192,
        )
        buf = io.BytesIO()
        Image.fromarray(img_rgb, mode="RGB").save(buf, format="PNG")
        b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

        req_4b_open = ArchitectRequest(
            request_id=f"m4b-open-{item['item_id']}",
            text_prompt=str(item["shape_family"]),
            image_base64=b64_png,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            baseplate_in_bom=False,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2),
        )
        res_4b_open = execute_architect_pipeline(
            JobExecutionContext(job_id=f"jm4b-open-{item['item_id']}", request=req_4b_open)
        )
        if res_4b_open.terminal_status == TerminalStatus.SUCCEEDED:
            m4b_cert += 1
        m4b_src_ious.append(float(res_4b_open.reprojection_metrics.get("source_photo_silhouette_iou_2d", 0.0)))
        m4b_src_des.append(float(res_4b_open.reprojection_metrics.get("source_photo_mean_delta_e00", 0.0)))

        req_4b_fin = req_4b_open.model_copy(
            update={
                "request_id": f"m4b-fin-{item['item_id']}",
                "inventory_snapshot": InventoryInputSnapshot(
                    mode="FINITE_COLORED",
                    format_kind="PRESET_SET",
                    preset_id="10698-1",
                    allow_mold_alias_substitution=True,
                ),
            }
        )
        res_4b_fin = execute_architect_pipeline(
            JobExecutionContext(job_id=f"jm4b-fin-{item['item_id']}", request=req_4b_fin)
        )
        if res_4b_fin.terminal_status == TerminalStatus.SUCCEEDED:
            m4b_fin_cert += 1
        if res_4b_fin.inventory_ledger and res_4b_fin.inventory_ledger.has_overrun:
            m4b_overruns += 1
        m4b_fin_ious.append(float(res_4b_fin.reprojection_metrics.get("source_photo_silhouette_iou_2d", 0.0)))
        m4b_fin_des.append(float(res_4b_fin.reprojection_metrics.get("source_photo_mean_delta_e00", 0.0)))

    marc4b_report = {
        "benchmark_kind": "SYNTHETIC_RENDERED_2D_IMAGE_REGRESSION",
        "attempted_images": len(holdout_6),
        "certified_images": m4b_cert,
        "certified_finite_10698_images": m4b_fin_cert,
        "colored_overrun_count": m4b_overruns,
        "mean_source_photo_silhouette_iou_2d": round(float(np.mean(m4b_src_ious)), 4),
        "mean_source_photo_mean_delta_e00": round(float(np.mean(m4b_src_des)), 4),
        "finite_10698_mean_source_photo_silhouette_iou_2d": round(float(np.mean(m4b_fin_ious)), 4),
        "finite_10698_mean_source_photo_mean_delta_e00": round(float(np.mean(m4b_fin_des)), 4),
        "metric_families": {
            "source_photo_silhouette_iou_2d": _metric_family_summary("camera_registered_split_view", m4b_src_ious),
            "source_photo_mean_delta_e00": _metric_family_summary("camera_registered_split_view", m4b_src_des),
            "finite_10698_source_photo_silhouette_iou_2d": _metric_family_summary(
                "camera_registered_split_view", m4b_fin_ious
            ),
            "finite_10698_source_photo_mean_delta_e00": _metric_family_summary(
                "camera_registered_split_view", m4b_fin_des
            ),
        },
    }

    # ------------------------------------------------------------------
    # MARC-4C: Single-Subject Museum Photograph Regression (`n = 6` CC0-1.0 Photos + Independent GT Masks)
    # ------------------------------------------------------------------
    from mixer_architect.runtime.provider_registry import is_torch_perception_usable

    m4c_dir = fx_dir / "marc4c_real_photos"
    m4c_manifest_path = m4c_dir / "manifest.json"
    assert m4c_manifest_path.is_file(), f"Missing frozen real-photo manifest at {m4c_manifest_path}"
    assert hashlib.sha256(m4c_manifest_path.read_bytes()).hexdigest() == frozen_hashes["marc4c_real_photos/manifest.json"]
    m4c_manifest = json.loads(m4c_manifest_path.read_text(encoding="utf-8"))

    has_local_vision = (
        is_torch_perception_usable()
        and reg.resolve_verified_hf_snapshot(
            "birefnet_mps",
            ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            LocalityPolicy.LOCAL_ONLY,
            repo_id="ZhengPeng7/BiRefNet_lite",
        )
        is not None
        and reg.resolve_verified_hf_snapshot(
            "silhouette_depth_relief_permissive",
            ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            LocalityPolicy.LOCAL_ONLY,
            repo_id="depth-anything/Depth-Anything-V2-Small-hf",
        )
        is not None
    )

    if require_neural_providers and not has_local_vision:
        raise RuntimeError(
            "NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE: pinned BiRefNet_lite / Depth-Anything-V2 weights "
            "or Torch perception runtime are unavailable on this host."
        )

    # Always run and gate the deterministic OFFLINE arm (`W5.2` item 4)
    marc4c_offline_arm = _run_marc4c_arm(m4c_manifest, m4c_dir, frozen_hashes, LocalityPolicy.OFFLINE)

    if has_local_vision:
        neural_raw = _run_marc4c_arm(m4c_manifest, m4c_dir, frozen_hashes, LocalityPolicy.LOCAL_ONLY)
        provs_joined = " ".join(neural_raw["active_route_b_providers"])
        neural_truly_ran = ("birefnet" in provs_joined) and ("depth_anything_v2" in provs_joined)
        if require_neural_providers and not neural_truly_ran:
            raise RuntimeError(
                "NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE: LOCAL_ONLY fell back to non-neural providers "
                f"({neural_raw['active_route_b_providers']})."
            )
        if neural_truly_ran:
            marc4c_neural_arm: Dict[str, Any] = {"status": "EXECUTED", **neural_raw}
        else:
            marc4c_neural_arm = {
                "status": "SKIPPED_WEIGHTS_NOT_PRESENT",
                "observed_providers": neural_raw["active_route_b_providers"],
            }
    else:
        marc4c_neural_arm = {"status": "SKIPPED_WEIGHTS_NOT_PRESENT"}

    primary_4c = (
        marc4c_neural_arm if marc4c_neural_arm.get("status") == "EXECUTED" else marc4c_offline_arm
    )
    marc4c_report = {
        **primary_4c,
        "marc4c_deterministic_offline": marc4c_offline_arm,
        "marc4c_neural_local_only": marc4c_neural_arm,
    }

    # ------------------------------------------------------------------
    # MARC-5: License Audit, Offline Replay & 10-Job Live Physical Footprint Check
    # ------------------------------------------------------------------
    permissive_leaks = 0
    for pid, desc in reg.providers.items():
        ok_p, _ = reg.check_provider_allowed(
            pid, ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT, LocalityPolicy.LOCAL_ONLY
        )
        if ok_p:
            for td in desc.transitive_assets:
                if "DINOv3" in td.license or "RAIL" in td.license or "NC" in td.license:
                    permissive_leaks += 1

    _ = COMPILED_LDRAW_CATALOG.is_available
    release_accelerator_caches()
    gc.collect()
    live_footprint_samples = []
    cc_by_sa_leaks = 0
    for j_idx in range(10):
        rj = ArchitectRequest(
            request_id=f"m5-sustained-{j_idx}",
            text_prompt="stone cottage with front doorway and pitched gable roof",
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_j = execute_architect_pipeline(JobExecutionContext(job_id=f"jm5-{j_idx}", request=rj))
        release_accelerator_caches()
        live_footprint_samples.append(get_current_phys_footprint_mb())
        if res_j.mpd_text is not None:
            lvs, _ = parse_mpd_world_instances(res_j.mpd_text)
            for lf in lvs:
                if lf.part_id not in EXTENDED_BRICK_CATALOG:
                    sp = get_declarative_part_spec(lf.part_id)
                    if "CC-BY-SA" in sp.provenance.connector_license:
                        cc_by_sa_leaks += 1

    # Measure steady-state drift after warm-up job 0 -> job 9
    drift_mb = round(live_footprint_samples[-1] - live_footprint_samples[0], 2)
    peak_rss = get_peak_rss_mb()

    worker_bench = [
        {
            "workers": w.num_workers,
            "wall_clock_ms": w.wall_clock_ms,
            "throughput_tasks_per_s": w.throughput_tasks_per_s,
            "max_worker_phys_footprint_mb": w.max_worker_phys_footprint_mb,
        }
        for w in benchmark_worker_pool_concurrency((1, 2, 3))
    ]

    marc5_report = {
        "host": f"{platform.system()}-{platform.machine()}",
        "kernel_version": caps.package_version,
        "certificate_schema": caps.certificate_schema_version,
        "model_provenance_lock_sha256": reg.lockfile_sha256,
        "strict_permissive_non_mit_apache_leaks": permissive_leaks,
        "attribution_only_cc_by_sa_leaks": cc_by_sa_leaks,
        "sustained_10_job_live_phys_footprint_mb_start_end": [
            live_footprint_samples[0],
            live_footprint_samples[-1],
        ],
        "post_warmup_live_footprint_drift_mb": drift_mb,
        "peak_live_phys_footprint_mb": max(live_footprint_samples),
        "peak_rss_highwater_mb": peak_rss,
        "within_32gb_ceiling": max(max(live_footprint_samples), peak_rss) <= 32_768.0,
        "within_256mb_drift_guard": abs(drift_mb) <= 256.0,
        "spawn_worker_concurrency_profile": worker_bench,
    }

    m4c_offline_ok = (
        marc4c_offline_arm["certified_open_catalog_photographs"] == len(m4c_manifest["items"])
        and marc4c_offline_arm["certified_finite_10698_photographs"] == len(m4c_manifest["items"])
        and marc4c_offline_arm["colored_overrun_count"] == 0
        and marc4c_offline_arm["bbox_aligned_silhouette_iou_2d"] >= 0.54
        and marc4c_offline_arm["finite_10698_bbox_aligned_silhouette_iou_2d"] >= 0.54
        and marc4c_offline_arm["mean_source_photo_mean_delta_e00"] <= 22.0
        and marc4c_offline_arm["mean_finite_kit_excess_delta_e00"] <= 15.0
    )
    if marc4c_neural_arm.get("status") == "EXECUTED":
        m4c_neural_ok = (
            marc4c_neural_arm["certified_open_catalog_photographs"] == len(m4c_manifest["items"])
            and marc4c_neural_arm["certified_finite_10698_photographs"] == len(m4c_manifest["items"])
            and marc4c_neural_arm["colored_overrun_count"] == 0
            and marc4c_neural_arm["camera_registered_silhouette_iou_2d"] >= 0.58
            and marc4c_neural_arm["bbox_aligned_silhouette_iou_2d"] >= 0.60
            and marc4c_neural_arm["finite_10698_bbox_aligned_silhouette_iou_2d"] >= 0.60
            and marc4c_neural_arm["mean_source_photo_mean_delta_e00"] <= 22.0
            and marc4c_neural_arm["mean_finite_kit_excess_delta_e00"] <= 13.5
        )
    else:
        m4c_neural_ok = not require_neural_providers

    all_six_gates_passed = (
        permissive_leaks == 0
        and cc_by_sa_leaks == 0
        and marc1_report["rejected_mutations"] == 6
        and marc2_report["full_success_rate"] >= 0.80
        and marc2_report["lift_over_zero_macro_pp"] >= 15.0
        and marc2_report["negative_motion_controls_passed"] is True
        and marc3_report["certified_kits"] == len(m3_kits)
        and marc3_report["colored_overrun_count"] == 0
        and marc3_report["monotone_volume_150_400_790"] is True
        and marc4a_report["certified_subjects"] == len(m4_data["items"])
        and marc4a_report["colored_overrun_count"] == 0
        and marc4a_report["mean_2d_silhouette_iou"] >= 0.80
        and marc4b_report["certified_images"] == len(holdout_6)
        and marc4b_report["certified_finite_10698_images"] == len(holdout_6)
        and marc4b_report["colored_overrun_count"] == 0
        and marc4b_report["mean_source_photo_silhouette_iou_2d"] >= 0.68
        and marc4b_report["mean_source_photo_mean_delta_e00"] <= 20.0
        and m4c_offline_ok
        and m4c_neural_ok
        and marc5_report["within_32gb_ceiling"] is True
        and marc5_report["within_256mb_drift_guard"] is True
    )

    full_ledger = {
        "suite": "MARC-1..5-Full-Release-Verification-v5",
        "version": "0.8.1",
        "human_recognition_status": "UNMEASURED",
        "elapsed_s": round(time.perf_counter() - t_suite0, 2),
        "all_release_gates_passed": all_six_gates_passed,
        "all_six_release_gates_passed": all_six_gates_passed,
        "MARC_1_adversarial_tamper": marc1_report,
        "MARC_2_heldout_50_architectural": marc2_report,
        "MARC_3_finite_colored_conservation_and_scaling": marc3_report,
        "MARC_4_30_single_subject_reprojection": marc4a_report,
        "MARC_4A_synthetic_3d_subjects": marc4a_report,
        "MARC_4B_synthetic_rendered_image_regression": marc4b_report,
        "MARC_4C_real_photograph_holdout": marc4c_report,
        "marc4c_deterministic_offline": marc4c_offline_arm,
        "marc4c_neural_local_only": marc4c_neural_arm,
        "MARC_5_hygiene_reproducibility_and_memory": marc5_report,
    }

    ext_dir = default_mixer_data_dir() / "benchmarks"
    ext_dir.mkdir(parents=True, exist_ok=True)
    (ext_dir / "marc-verification-ledger.json").write_text(
        json.dumps(full_ledger, indent=2, sort_keys=True), encoding="utf-8"
    )

    summary = {k: v for k, v in full_ledger.items() if k != "MARC_2_heldout_50_architectural"}
    summary["MARC_2_heldout_50_architectural"] = {
        k: v for k, v in marc2_report.items() if k != "per_item_ledger"
    }
    res_dir = repo_root / "benchmarks" / "results"
    res_dir.mkdir(parents=True, exist_ok=True)
    (res_dir / "marc_verification_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run MARC-1..5 automated release qualification suite.")
    parser.add_argument(
        "--require-neural-providers",
        action="store_true",
        help="Fail closed unless pinned BiRefNet_lite and Depth-Anything-V2 weights execute without fallback.",
    )
    args = parser.parse_args(argv)
    try:
        s = run_full_marc_suite(require_neural_providers=args.require_neural_providers)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(s, indent=2))
    return 0 if s.get("all_release_gates_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
