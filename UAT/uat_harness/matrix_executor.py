"""
Unified v2 Matrix Executor (`UAT/uat_harness/matrix_executor.py`).

Executes any frozen planned cell set (`pr`, `candidate`, or explicit finding/scenario subset)
with per-execution store isolation, deterministic barriers, atomic per-attempt checkpoints,
byte-exact manifests, and dual v2 + legacy `uat_26nov_matrix_summary.json` output.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import platform
import shutil
import tempfile
from typing import Any, Dict, List, Optional, Sequence
from uuid import uuid4

from playwright.sync_api import sync_playwright

from .assertions import refuse_optimized_python_if_enabled
from .catalogue import ScenarioCatalogue, load_scenario_catalogue
from .journeys.helpers import (
    AIRPLANE_87_FIXTURE,
    AIRPLANE_CALIBRATED_FIXTURE,
    HIPPO_PHOTO_FIXTURE,
    TEAPOT_PHOTO_FIXTURE,
    V30_BIPLANE_ZIP_FIXTURE,
    set_ambient_extra_http_headers,
)
from .journeys.vercel_deployment import (
    run_vercel_payload_guards_photo_downscale_and_mesh_cap,
    run_vercel_security_origin_rate_limit_and_telemetry,
    run_vercel_showcase_all6_and_edge_cache,
    run_vercel_sse_stream_build_and_stateless_repack,
    run_vercel_stateless_pdf_booklet_budget_and_visual_audit,
)
from .journeys.p0_document_persistence import (
    run_airplane_generate_bundle_reopen,
    run_open_calibrated_aircraft_and_fit,
    run_open_pinned_87_and_fit,
    run_restart_same_store_service_restart,
    run_restart_starter_sync_409_and_competing_writer,
    run_save_dirty_refresh_and_guard,
    run_save_rejected_open_clean_and_dirty,
    run_save_switch_document_during_write,
    run_settings_compact_estimate_tabs_orbit,
)
from .journeys.p0_recovery import (
    run_recovery_auth_valid_and_invalid_first,
    run_recovery_castle_kit_and_acyclic_budget_ladder,
    run_recovery_gearbox_motion_refusal_vs_static_stl,
    run_recovery_invalid_zip_missing_library_and_cancel,
    run_recovery_poll_drop_and_cold_offline,
)
from .journeys.p1_inventory_editing_a11y import (
    run_accessibility_framing_clocks_and_keyboard_walk,
    run_editing_bundle_loose_legacy_and_cli_reopen,
    run_editing_submodel_cow_lock_undo_collision_step,
    run_kit_preset_400_custom_csv_and_xml_lots,
    run_recognition_stimulus_chirality_and_pack_hygiene,
    run_reference_teapot_paired_and_second_silhouette,
)
from .runner import (
    AttemptExecutionContext,
    IsolatedStudioService,
    atomic_write_json,
    finalize_planned_ledger_and_v2_summary,
    make_environment_proof,
    preflight_browser_engines,
    prepare_exclusive_run_directory,
    safe_display_path,
    validate_no_unintended_mixed_origins,
    wait_studio_health,
)
from .schema import PlannedCell, build_advisory_vlm_cells, build_planned_cells


def _dispatch_automated_scenario(
    scenario_id: str,
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    auth_url: str,
    auth_token: str,
    order_variant: int = 0,
    aircraft_prompt: str = "airplane",
) -> Dict[str, Any]:
    if scenario_id == "open.pinned-87-and-fit":
        return run_open_pinned_87_and_fit(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "open.calibrated-aircraft-and-fit":
        return run_open_calibrated_aircraft_and_fit(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "airplane.generate-bundle-reopen":
        return run_airplane_generate_bundle_reopen(
            ctx_exec, browser=browser, width=width, base_url=base_url, aircraft_prompt=aircraft_prompt
        )
    if scenario_id == "settings.compact-estimate-tabs-orbit":
        return run_settings_compact_estimate_tabs_orbit(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "save.switch-document-during-write":
        return run_save_switch_document_during_write(
            ctx_exec, browser=browser, width=width, base_url=base_url, order_variant=order_variant
        )
    if scenario_id == "save.rejected-open-clean-and-dirty":
        return run_save_rejected_open_clean_and_dirty(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "save.dirty-refresh-and-guard":
        return run_save_dirty_refresh_and_guard(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "restart.starter-sync-409-and-competing-writer":
        return run_restart_starter_sync_409_and_competing_writer(
            ctx_exec, browser=browser, width=width, base_url=base_url, order_variant=order_variant
        )
    if scenario_id == "restart.same-store-service-restart":
        return run_restart_same_store_service_restart(ctx_exec, browser=browser, width=width)
    if scenario_id == "recovery.auth-valid-and-invalid-first":
        return run_recovery_auth_valid_and_invalid_first(
            ctx_exec, browser=browser, width=width, auth_url=auth_url, auth_token=auth_token, order_variant=order_variant
        )
    if scenario_id == "recovery.poll-drop-and-cold-offline":
        return run_recovery_poll_drop_and_cold_offline(
            ctx_exec, browser=browser, width=width, base_url=base_url, order_variant=order_variant
        )
    if scenario_id == "recovery.invalid-zip-missing-library-and-cancel":
        return run_recovery_invalid_zip_missing_library_and_cancel(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "recovery.castle-kit-and-acyclic-budget-ladder":
        return run_recovery_castle_kit_and_acyclic_budget_ladder(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "recovery.gearbox-motion-refusal-vs-static-stl":
        return run_recovery_gearbox_motion_refusal_vs_static_stl(
            ctx_exec, browser=browser, width=width, base_url=base_url, order_variant=order_variant
        )
    if scenario_id == "kit.preset-400-custom-csv-and-xml-lots":
        return run_kit_preset_400_custom_csv_and_xml_lots(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "reference.teapot-paired-and-second-silhouette":
        return run_reference_teapot_paired_and_second_silhouette(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "editing.submodel-cow-lock-undo-collision-step":
        return run_editing_submodel_cow_lock_undo_collision_step(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "editing.bundle-loose-legacy-and-cli-reopen":
        return run_editing_bundle_loose_legacy_and_cli_reopen(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "accessibility.framing-clocks-and-keyboard-walk":
        return run_accessibility_framing_clocks_and_keyboard_walk(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "recognition.stimulus-chirality-and-pack-hygiene":
        return run_recognition_stimulus_chirality_and_pack_hygiene(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "vercel.showcase-all6-and-edge-cache":
        return run_vercel_showcase_all6_and_edge_cache(ctx_exec, browser=browser, width=width, base_url=base_url)
    if scenario_id == "vercel.sse-stream-build-and-stateless-repack":
        return run_vercel_sse_stream_build_and_stateless_repack(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "vercel.stateless-pdf-booklet-budget-and-visual-audit":
        return run_vercel_stateless_pdf_booklet_budget_and_visual_audit(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "vercel.payload-guards-photo-downscale-and-mesh-cap":
        return run_vercel_payload_guards_photo_downscale_and_mesh_cap(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    if scenario_id == "vercel.security-origin-rate-limit-and-telemetry":
        return run_vercel_security_origin_rate_limit_and_telemetry(
            ctx_exec, browser=browser, width=width, base_url=base_url
        )
    raise ValueError(f"Scenario {scenario_id!r} requires manual/operator or hosted execution.")


def run_uat_matrix(
    *,
    target_build: str,
    browsers: Sequence[str],
    widths: Sequence[int],
    url: Optional[str],
    auth_url: Optional[str],
    auth_token: str,
    output_dir: Path,
    profile: str = "candidate",
    subset_ids: Optional[Sequence[str]] = None,
    include_out_of_band_release_cells: bool = False,
    allow_mixed_origins: bool = False,
    enforce_no_optimize_flag: bool = False,
    per_cell_disposable_service: bool = True,
    catalogue_path: Optional[Path] = None,
    include_advisory_vlm_cells: bool = False,
    aircraft_prompt: str = "airplane",
    extra_http_headers: Optional[Dict[str, str]] = None,
    inter_cell_cooldown_s: float = 0.0,
) -> Dict[str, Any]:
    import time

    if enforce_no_optimize_flag:
        refuse_optimized_python_if_enabled()

    validate_no_unintended_mixed_origins(
        url,
        auth_url,
        allow_mixed_origins=allow_mixed_origins,
        public_demo_target=(profile == "vercel"),
    )
    cat: ScenarioCatalogue = (
        load_scenario_catalogue(catalogue_path) if catalogue_path is not None else load_scenario_catalogue()
    )

    scenarios_to_plan = cat.matrix_subset(subset_ids)
    requested_findings = None if subset_ids is None else [
        str(fid).upper() for fid in subset_ids if str(fid).upper().startswith("UAT-")
    ]
    if subset_ids is not None:
        for token in subset_ids:
            if token in cat.by_id:
                requested_findings.extend(cat.by_id[token].related_findings)
    os_label = platform.system()
    if os_label == "Darwin":
        os_label = "macOS"
    matrix_scope = {"os_label": os_label, "browsers": list(browsers), "widths": list(widths),
                    "include_out_of_band_release_cells": include_out_of_band_release_cells}

    run_dir, prior_dir, prior_cell_map = prepare_exclusive_run_directory(output_dir)
    temp_stores_root = Path(tempfile.mkdtemp(prefix="mixer_uat27_stores_"))

    shared_open_srv: Optional[IsolatedStudioService] = None
    shared_auth_srv: Optional[IsolatedStudioService] = None

    try:
        # Probe or bootstrap initial health identity BEFORE freezing `planned_ledger.json`!
        set_ambient_extra_http_headers(extra_http_headers)
        probe_health: Dict[str, Any] = {}
        if url:
            probe_health = wait_studio_health(url, timeout_s=15.0, extra_headers=extra_http_headers)
        else:
            shared_open_srv = IsolatedStudioService(
                data_dir=temp_stores_root / "shared_open",
                public_demo=(profile == "vercel"),
            )
            probe_health = shared_open_srv.start()

        candidate_digest = probe_health.get("candidate_digest")
        if not candidate_digest or not probe_health.get("backend_sha256"):
            raise ValueError("Studio health must identify the deployed backend and candidate")

        is_public_demo_target = bool(probe_health.get("public_demo")) or profile == "vercel"
        if is_public_demo_target and not auth_url:
            auth_h = probe_health
        elif not auth_url:
            shared_auth_srv = IsolatedStudioService(data_dir=temp_stores_root / "shared_auth", auth_token=auth_token)
            auth_h = shared_auth_srv.start()
            if auth_h.get("candidate_digest") != candidate_digest:
                raise RuntimeError(
                    f"Auth server candidate_digest {auth_h.get('candidate_digest')!r} != open server {candidate_digest!r}"
                )
        else:
            auth_h = wait_studio_health(auth_url, timeout_s=15.0, extra_headers=extra_http_headers)
            if auth_h.get("candidate_digest") != candidate_digest:
                raise RuntimeError(
                    f"External auth_url candidate_digest {auth_h.get('candidate_digest')!r} != url {candidate_digest!r}"
                )

        planned_cells: List[PlannedCell] = build_planned_cells(
            candidate_digest=candidate_digest,
            profile=profile if subset_ids is None else "pr",
            browsers=browsers,
            widths=widths,
            scenarios_override=scenarios_to_plan,
            os_label=os_label,
            catalogue=cat,
            include_out_of_band_release_cells=include_out_of_band_release_cells,
        )
        advisory_cells: Optional[List[PlannedCell]] = (
            build_advisory_vlm_cells(planned_cells=planned_cells)
            if include_advisory_vlm_cells
            else None
        )

        def _persist_ledger() -> None:
            finalize_planned_ledger_and_v2_summary(
                run_dir,
                planned_cells,
                candidate_digest=candidate_digest,
                profile=profile,
                requested_selectors=subset_ids,
                matrix_scope=matrix_scope,
                prior_run_dir=prior_dir,
                catalogue=cat,
                advisory_vlm_cells=advisory_cells,
            )

        # Freeze planned ledger BEFORE running any browser cell!
        _persist_ledger()

        legacy_attempt_rows: List[Dict[str, Any]] = []
        fixture_list = [
            AIRPLANE_87_FIXTURE,
            AIRPLANE_CALIBRATED_FIXTURE,
            TEAPOT_PHOTO_FIXTURE,
            HIPPO_PHOTO_FIXTURE,
            V30_BIPLANE_ZIP_FIXTURE,
        ]

        with sync_playwright() as pw:
            launched_browsers, blocked_browsers = preflight_browser_engines(pw, browsers, headless=True)
            try:
                for idx, pcell in enumerate(planned_cells):
                    scen_id = pcell.cell_key.scenario_id
                    t_prof = pcell.cell_key.target_profile
                    # Out-of-band installed / deployed / moderated cells stay explicitly `NOT_RUN` unless targeted!
                    if t_prof in ("installed", "deployed", "moderated"):
                        continue

                    b_fam = pcell.cell_key.browser_os.split("/", 1)[0].lower()
                    w_px = int(pcell.cell_key.viewport.split("x", 1)[0])
                    aid = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{b_fam}-{w_px}-{scen_id.replace('.', '-')}-{uuid4().hex[:6]}"
                    prior_aid = prior_cell_map.get(pcell.cell_key.key_string())

                    if b_fam in blocked_browsers:
                        env_blk = make_environment_proof(
                            requested_target=target_build,
                            observed_origin=url or (shared_open_srv.base_url if shared_open_srv else "UNAVAILABLE"),
                            health=probe_health,
                            browser_family=b_fam,
                            browser_version="UNAVAILABLE",
                            width=w_px,
                            context_temperature="COLD_FRESH_CONTEXT",
                            service_store_temperature="UNAVAILABLE",
                            parts_model_cache_state="UNAVAILABLE",
                            data_dir=None,
                            runner_file=Path(__file__),
                            fixture_paths=fixture_list,
                        )
                        ctx_blk = AttemptExecutionContext(
                            run_dir=run_dir,
                            planned_cell=pcell,
                            attempt_id=aid,
                            environment_proof=env_blk,
                            prior_attempt_id=prior_aid,
                            secrets_to_redact=[auth_token],
                            on_persist_ledger=_persist_ledger,
                        )
                        ctx_blk.write_start_record()
                        ctx_blk.finalize(
                            "BLOCKED",
                            expected_summary=f"Launch {b_fam} browser",
                            observed_summary=blocked_browsers[b_fam],
                            error_message=blocked_browsers[b_fam],
                        )
                        continue

                    browser_obj = launched_browsers[b_fam]
                    browser_ver = f"{b_fam} {browser_obj.version}"

                    login = scen_id == "recovery.auth-valid-and-invalid-first"
                    service = shared_auth_srv if login else shared_open_srv
                    active_open_url = url or (shared_open_srv.base_url if shared_open_srv else "")
                    active_auth_url = auth_url or (shared_auth_srv.base_url if shared_auth_srv else "")
                    cell_service = None
                    if service is not None and per_cell_disposable_service:
                        cell_service = IsolatedStudioService(
                            data_dir=temp_stores_root / aid, auth_token=auth_token if login else None
                        )
                        service = cell_service
                        if login:
                            active_auth_url = service.base_url
                        else:
                            active_open_url = service.base_url
                    store_temp = "EXTERNAL_CONFIGURED_ORIGIN"
                    if service is not None:
                        store_temp = "FRESH_DISPOSABLE_PROCESS_AND_STORE" if cell_service else "SHARED_LOCAL_STORE"
                    env_proof = make_environment_proof(
                        requested_target=target_build,
                        observed_origin=(
                            active_auth_url if scen_id == "recovery.auth-valid-and-invalid-first" else active_open_url
                        ),
                        health=auth_h if scen_id == "recovery.auth-valid-and-invalid-first" else probe_health,
                        browser_family=b_fam,
                        browser_version=browser_ver,
                        width=w_px,
                        context_temperature="COLD_FRESH_CONTEXT",
                        service_store_temperature=store_temp,
                        parts_model_cache_state="COLD_BROWSER_CACHE_OFFICIAL_LDRAW",
                        data_dir=service.data_dir if service else None,
                        runner_file=Path(__file__),
                        fixture_paths=fixture_list,
                    )

                    ctx_exec = AttemptExecutionContext(
                        run_dir=run_dir,
                        planned_cell=pcell,
                        attempt_id=aid,
                        environment_proof=env_proof,
                        prior_attempt_id=prior_aid,
                        secrets_to_redact=[auth_token],
                        on_persist_ledger=_persist_ledger,
                    )
                    ctx_exec.set_service_log_reader(service.read_log_tail if service else None)
                    ctx_exec.write_start_record()

                    try:
                        if cell_service is not None:
                            live_health = cell_service.start()
                            if live_health["candidate_digest"] != candidate_digest:
                                raise RuntimeError("Per-cell service started a different candidate")
                    except Exception as exc:
                        cell_service.stop()
                        ctx_exec.finalize("BLOCKED", expected_summary="Start isolated Studio service",
                                          observed_summary=str(exc), error_message=str(exc))
                        continue
                    try:
                        att_res = _dispatch_automated_scenario(
                            scen_id,
                            ctx_exec,
                            browser=browser_obj,
                            width=w_px,
                            base_url=active_open_url,
                            auth_url=active_auth_url,
                            auth_token=auth_token,
                            aircraft_prompt=aircraft_prompt,
                        )
                    except Exception as exc:
                        att_res = ctx_exec.finalize(
                            "FAIL",
                            expected_summary=cat.by_id[scen_id].title,
                            observed_summary=f"FAILED: {exc}",
                            error_message=str(exc),
                        )
                    finally:
                        if cell_service is not None:
                            cell_service.stop()
                    if inter_cell_cooldown_s > 0.0 and idx + 1 < len(planned_cells):
                        time.sleep(inter_cell_cooldown_s)

                    # Emit compatible finding rows (`uat_26nov_matrix_summary.json`) referencing this exact `attempt_id`!
                    rel_ev_paths = [str(e["rel_path"]) for e in att_res.get("artifact_manifest", [])]
                    fids_for_row = list(pcell.related_findings)
                    if requested_findings is not None:
                        fids_for_row = [f for f in fids_for_row if f in requested_findings]
                    if not fids_for_row and requested_findings is None:
                        fids_for_row = [scen_id]

                    for fid in fids_for_row:
                        legacy_attempt_rows.append(
                            {
                                "build": target_build,
                                "candidate_digest": candidate_digest,
                                "browser": browser_ver,
                                "browser_family": b_fam,
                                "viewport": f"{w_px}x900",
                                "attempt_id": aid,
                                "uat_id": fid,
                                "scenario_id": scen_id,
                                "scenario": cat.by_id[scen_id].title,
                                "expected": att_res["expected"],
                                "observed": att_res["observed"],
                                "status": att_res["automation_outcome"],
                                "review_verdict": att_res["review_verdict"],
                                "cell_disposition": att_res["cell_disposition"],
                                "evidence_paths": rel_ev_paths,
                                "byte_check_sha256": att_res.get("byte_check_sha256") or {},
                            }
                        )
            finally:
                for b_obj in launched_browsers.values():
                    try:
                        b_obj.close()
                    except Exception:
                        pass

        v2_summary = finalize_planned_ledger_and_v2_summary(
            run_dir,
            planned_cells,
            candidate_digest=candidate_digest,
            profile=profile,
            requested_selectors=subset_ids,
            matrix_scope=matrix_scope,
            prior_run_dir=prior_dir,
            catalogue=cat,
            advisory_vlm_cells=advisory_cells,
        )

        # Build backward-compatible + truthful `uat_26nov_matrix_summary.json` using STRICT capability derivation!
        caps = v2_summary["capabilities"]
        compat_summary: Dict[str, Any] = {
            "schema_version": "2.0",
            "target_build": target_build,
            "candidate_digest": candidate_digest,
            "effective_run_dir": str(run_dir),
            "display_run_dir": safe_display_path(run_dir),
            "prior_run_dir": safe_display_path(prior_dir) if prior_dir else None,
            "generated_utc": v2_summary["generated_utc"],
            "browsers_exercised": list(browsers),
            "viewports_exercised": [f"{w}x900" for w in widths],
            "planned_cell_count": v2_summary["planned_cell_count"],
            "executed_attempt_count": sum(
                1 for pc in planned_cells if pc.status != "NOT_RUN"
            ),
            "total_attempts": len(legacy_attempt_rows),
            "all_automated_attempts_passed": v2_summary["all_planned_automated_checks_passed"],
            "all_planned_cells_satisfied": v2_summary["all_planned_cells_satisfied"],
            "disposition_counts": v2_summary["disposition_counts"],
            "human_recognition_status": caps["human_recognition_status"],
            "physical_validation_status": caps["physical_validation_status"],
            "separate_target_coverage_status": {
                "login_pre_auth_zero_leak_verified": caps["login_pre_auth_zero_leak_verified"],
                "chromium_browser_download_and_save_verified": caps["chromium_browser_download_and_save_verified"],
                "chromium_opfs_writable_handle_race_verified": caps["chromium_opfs_writable_handle_race_verified"],
                "firefox_browser_download_and_save_verified": caps["firefox_browser_download_and_save_verified"],
                "native_macos_os_save_dialog_status": caps["native_macos_os_save_dialog_status"],
                "external_hosted_origin_status": caps["external_hosted_origin_status"],
                "vercel_deployment_qualification_status": caps["vercel_deployment_qualification_status"],
                "release_signoff_gate_status": caps["release_signoff_gate_status"],
            },
            "attempts": legacy_attempt_rows,
        }
        persisted_compat = dict(compat_summary)
        persisted_compat["effective_run_dir"] = safe_display_path(run_dir)
        atomic_write_json(run_dir / "uat_26nov_matrix_summary.json", persisted_compat)
        return compat_summary
    finally:
        set_ambient_extra_http_headers(None)
        if shared_open_srv is not None:
            shared_open_srv.stop()
        if shared_auth_srv is not None:
            shared_auth_srv.stop()
        shutil.rmtree(temp_stores_root, ignore_errors=True)
