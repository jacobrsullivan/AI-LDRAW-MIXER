#!/usr/bin/env python3
"""
Stage 3 Critical Race Commissioning & Seeded Fault Detection Runner (`UAT/scripts/run_race_commissioning.py`).

Executes each critical asynchronous race `N` times (`default: 10`) per applicable browser engine
(`chromium` and `firefox`) with deliberately varied event ordering (`order_variant = 0..N-1`),
plus runs all 6 paired seeded-bad fault controls (`fault_injection_mode = "SEEDED_BAD_ORACLE"`)
to verify `100%` seeded-fault detection and `0` unexplained contradictory outcomes!
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Dict, List
from uuid import uuid4
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from playwright.sync_api import sync_playwright

UAT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = UAT_DIR.parent
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.identity_and_locks import stamp_persistent_instance_tags  # noqa: E402
from uat_harness.assertions import refuse_optimized_python_if_enabled  # noqa: E402
from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.journeys.helpers import AIRPLANE_87_FIXTURE  # noqa: E402
from uat_harness.matrix_executor import _dispatch_automated_scenario  # noqa: E402
from uat_harness.oracles import (  # noqa: E402
    compute_expected_bricklink_lots_from_mpd,
    verify_bricklink_xml_and_5bucket_oracle,
    verify_colocated_handle_void_oracle,
    verify_mpd_document_identity_oracle,
    verify_studio_screenshot_asymmetric_landmarks_oracle,
)
from uat_harness.runner import (  # noqa: E402
    AttemptExecutionContext,
    IsolatedStudioService,
    atomic_write_json,
    make_environment_proof,
    preflight_browser_engines,
    prepare_exclusive_run_directory,
    safe_display_path,
)
from uat_harness.schema import build_planned_cells  # noqa: E402

# Each trigger is recorded at the point where the controlled event is observed.
TRIGGER_ASSERTIONS = {
    "save.switch-document-during-write": "held_save_released_after_competing_open",
    "restart.starter-sync-409-and-competing-writer": "event_barrier_observed_open_before_starter_sync_release",
    "recovery.auth-valid-and-invalid-first": "invalid_then_valid_session_confirmed",
    "recovery.poll-drop-and-cold-offline": "cold_offline_outage_recovers_same_job_id_and_assets",
    "recovery.gearbox-motion-refusal-vs-static-stl": "post_open_motion_submission_free_of_sync_conflict",
}


def _run_seeded_bad_oracle_controls(seed_dir: Path) -> Dict[str, Any]:
    seed_dir.mkdir(parents=True, exist_ok=True)
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    checks: List[Dict[str, Any]] = []

    # 1. Retained 5-piece starter wrong save
    bad_5pc = seed_dir / "seeded_bad_5pc_starter.mpd"
    bad_5pc.write_text(
        "\n".join(
            [
                "0 FILE courtyard_keep.ldr",
                *[f"1 71 {i * 20} -24 0 1 0 0 0 1 0 0 0 1 3001.dat" for i in range(5)],
                "0 NOFILE\n",
            ]
        ),
        encoding="utf-8",
    )
    r1 = verify_mpd_document_identity_oracle(bad_5pc, stamped_87)
    checks.append({"control": "wrong_5pc_starter_save", "detected": not r1["passed"], "mismatch": r1["mismatch_kind"]})

    # 2. Rejected malformed LDraw text
    bad_ldr = seed_dir / "seeded_bad_rejected.ldr"
    bad_ldr.write_text("1 15 0 0 0 1 0\nmalformed_rejected_line\n", encoding="utf-8")
    r2 = verify_mpd_document_identity_oracle(bad_ldr, stamped_87)
    checks.append({"control": "rejected_ldraw_text", "detected": not r2["passed"], "mismatch": r2["mismatch_kind"]})

    # 3. Same-count (87-pc) wrong-color MPD
    bad_col = seed_dir / "seeded_bad_87pc_wrong_color.mpd"
    bad_col.write_text(stamped_87.replace("\n1 71 ", "\n1 14 "), encoding="utf-8")
    r3 = verify_mpd_document_identity_oracle(bad_col, stamped_87)
    checks.append({"control": "same_count_87_wrong_color", "detected": not r3["passed"], "mismatch": r3["mismatch_kind"]})

    # 4. Mutated BrickLink XML lot with identical total piece count (`sum(MINQTY) == 87`)
    exp_lots = compute_expected_bricklink_lots_from_mpd(stamped_87)
    first_pid, first_col = next(iter(exp_lots.keys()))
    xml_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<INVENTORY>"]
    for (pid, bl_col), qty in exp_lots.items():
        use_col = (bl_col + 55) if (pid == first_pid and bl_col == first_col) else bl_col
        xml_lines.append(f"  <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>{pid}</ITEMID><COLOR>{use_col}</COLOR><MINQTY>{qty}</MINQTY></ITEM>")
    xml_lines.append("</INVENTORY>\n")
    bad_xml = seed_dir / "seeded_bad_same_total_xml.xml"
    bad_xml.write_text("\n".join(xml_lines), encoding="utf-8")
    r4 = verify_bricklink_xml_and_5bucket_oracle(bad_xml, stamped_87)
    checks.append({"control": "same_total_mutated_bricklink_lot", "detected": not r4["passed"], "mismatch": r4["mismatch_kind"]})

    # 5. Silhouette with enclosed opening displaced away from expected handle
    src_hole = np.zeros((80, 80), dtype=bool)
    src_hole[25:45, 10:24] = True
    disp_fg = np.zeros((80, 80), dtype=bool)
    disp_fg[15:65, 28:72] = True
    disp_fg[28:42, 48:60] = False
    r5 = verify_colocated_handle_void_oracle(disp_fg, src_hole)
    checks.append({"control": "displaced_handle_void", "detected": not r5["passed"], "mismatch": r5["mismatch_kind"]})

    # 6. Mirrored & clipped Studio images
    base_img = Image.new("RGB", (260, 180), (15, 23, 42))
    dr = ImageDraw.Draw(base_img)
    dr.rectangle([50, 60, 95, 130], fill=(205, 35, 35))
    dr.rectangle([135, 50, 190, 135], fill=(235, 238, 242))
    good_png = seed_dir / "seeded_ref_good.png"
    mir_png = seed_dir / "seeded_bad_mirrored.png"
    base_img.save(good_png, format="PNG")
    ImageOps.mirror(base_img).save(mir_png, format="PNG")
    r6 = verify_studio_screenshot_asymmetric_landmarks_oracle(mir_png, good_png, expected_red_minus_white_dx_sign=-1)
    checks.append({"control": "mirrored_studio_image", "detected": not r6["passed"], "mismatch": r6["mismatch_kind"]})

    # 7. Touching-but-unclutched z=0 detached brick MPD + automatic clutch isolation overlay emission (`Issue #18a`)
    from mixer_architect.verification.clutch_overlay_renderer import (
        render_clutch_isolation_overlay_png,
        should_emit_clutch_isolation_overlay,
    )
    from mixer_architect.verification.ldraw_datum_guard import verify_delivered_mpd_dat_and_joints

    touching_unclutched_mpd = "\n".join(
        [
            "0 FILE seeded_touching_unclutched.ldr",
            "0 !MIXER_INST inst_main_0",
            "1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 !MIXER_INST inst_main_1",
            "1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 !MIXER_INST inst_touching_loose",
            "1 14 40 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE\n",
        ]
    )
    r7 = verify_delivered_mpd_dat_and_joints(touching_unclutched_mpd, enforce_single_clutch_component=True)
    ov7_png = seed_dir / "seeded_bad_touching_unclutched_overlay.png"
    _, ov7_meta = render_clutch_isolation_overlay_png(touching_unclutched_mpd, out_path=ov7_png, dat_report=r7)
    checks.append(
        {
            "control": "touching_unclutched_brick_and_overlay",
            "detected": (not r7.passed)
            and should_emit_clutch_isolation_overlay(r7)
            and ov7_png.is_file()
            and len(ov7_meta["highlighted_offenders"]) == 1,
            "mismatch": "DAT_DISCONNECTED_CLUTCH_COMPONENTS",
        }
    )

    # 8. Binary orthographic silhouette mask with separated floating/lateral pixel island (`Issue #17`)
    from uat_harness.pixel_island_detector import analyze_ortho_mask_pixel_islands

    mask_img = Image.new("L", (256, 256), 0)
    dr_m = ImageDraw.Draw(mask_img)
    # FRONT tile (0..128, 0..128): main body + separated floating island above
    dr_m.rectangle([28, 64, 96, 112], fill=255)
    dr_m.rectangle([56, 16, 68, 36], fill=255)
    # RIGHT_SIDE tile (128..256, 0..128): main body + separated floating island above
    dr_m.rectangle([156, 64, 224, 112], fill=255)
    dr_m.rectangle([184, 16, 196, 36], fill=255)
    # TOP_PLANFORM tile (0..128, 128..256): main body + lateral ground island
    dr_m.rectangle([24, 156, 80, 224], fill=255)
    dr_m.rectangle([96, 180, 116, 204], fill=255)
    # BOTTOM_UNDERCARRIAGE tile (128..256, 128..256)
    dr_m.rectangle([152, 156, 208, 224], fill=255)
    bad_mask_png = seed_dir / "seeded_bad_ortho_masks.png"
    mask_img.save(bad_mask_png, format="PNG")
    r8 = analyze_ortho_mask_pixel_islands(bad_mask_png)
    checks.append(
        {
            "control": "ortho_mask_separated_pixel_islands",
            "detected": (not r8["single_island_across_checked_views"])
            and set(r8["multi_island_views"]) == {"FRONT", "RIGHT_SIDE", "TOP_PLANFORM"},
            "mismatch": "MULTI_PIXEL_ISLANDS",
        }
    )

    detected = sum(1 for c in checks if c["detected"])
    return {
        "seeded_faults_total": len(checks),
        "seeded_faults_detected": detected,
        "all_seeded_faults_detected": detected == len(checks),
        "controls": checks,
    }


def run_commissioning(
    *,
    output_dir: Path,
    browsers: List[str],
    repetitions: int = 10,
    auth_token: str = "uat27-race-commission-token",
) -> Dict[str, Any]:
    refuse_optimized_python_if_enabled()
    if repetitions < 1 or not browsers or len(set(browsers)) != len(browsers):
        raise ValueError("Commissioning requires positive repetitions and distinct browser engines")
    cat = load_scenario_catalogue()
    run_dir, _prior, _ = prepare_exclusive_run_directory(output_dir)
    temp_stores = Path(tempfile.mkdtemp(prefix="mixer_uat27_comm_"))

    open_srv = IsolatedStudioService(data_dir=temp_stores / "open_srv")
    auth_srv = IsolatedStudioService(data_dir=temp_stores / "auth_srv", auth_token=auth_token)
    try:
        health = open_srv.start()
        auth_health = auth_srv.start()
        if auth_health["candidate_digest"] != health["candidate_digest"]:
            raise ValueError("Commissioning origins serve different candidates")
        cand = str(health.get("candidate_digest") or "UNKNOWN")

        seeded_report = _run_seeded_bad_oracle_controls(run_dir / "seeded_bad_controls")

        per_scenario_engine: List[Dict[str, Any]] = []
        total_execs = 0
        total_passes = 0
        total_contradictions = 0

        with sync_playwright() as pw:
            launched, blocked = preflight_browser_engines(pw, browsers, headless=True)
            if blocked:
                raise RuntimeError(f"Browser preflight blocked during commissioning: {blocked}")
            try:
                for scen_id in TRIGGER_ASSERTIONS:
                    spec = cat.by_id[scen_id]
                    for b_fam in browsers:
                        browser_obj = launched[b_fam]
                        b_ver = f"{b_fam} {browser_obj.version}"
                        passes = 0
                        failures = 0
                        triggers = 0
                        outcomes_seen: set[str] = set()

                        for rep in range(repetitions):
                            pcell = build_planned_cells(
                                candidate_digest=cand,
                                profile="pr",
                                browsers=[b_fam],
                                widths=[1440],
                                scenarios_override=[spec],
                                catalogue=cat,
                            )[0]
                            aid = f"comm-{scen_id.replace('.', '-')}-{b_fam}-r{rep:02d}-{uuid4().hex[:5]}"
                            is_login = scen_id == "recovery.auth-valid-and-invalid-first"
                            active_service = auth_srv if is_login else open_srv
                            env_p = make_environment_proof(
                                requested_target=cand,
                                observed_origin=active_service.base_url,
                                health=auth_health if is_login else health,
                                browser_family=b_fam,
                                browser_version=b_ver,
                                width=1440,
                                context_temperature="COLD_FRESH_CONTEXT",
                                service_store_temperature="SHARED_COMMISSIONING_PROCESS_AND_STORE",
                                parts_model_cache_state="FRESH_BROWSER_CONTEXT_SHARED_SERVER_CACHES",
                                data_dir=active_service.data_dir,
                                runner_file=Path(__file__),
                            )
                            ctx_exec = AttemptExecutionContext(
                                run_dir=run_dir,
                                planned_cell=pcell,
                                attempt_id=aid,
                                environment_proof=env_p,
                                fault_injection_mode="CONTROLLED_BARRIER",
                                secrets_to_redact=[auth_token],
                            )
                            ctx_exec.set_service_log_reader(active_service.read_log_tail)
                            ctx_exec.write_start_record()
                            try:
                                res = _dispatch_automated_scenario(
                                    scen_id,
                                    ctx_exec,
                                    browser=browser_obj,
                                    width=1440,
                                    base_url=open_srv.base_url,
                                    auth_url=auth_srv.base_url,
                                    auth_token=auth_token,
                                    order_variant=rep,
                                )
                            except Exception as exc:
                                res = ctx_exec.finalize(
                                    "FAIL",
                                    expected_summary=spec.title,
                                    observed_summary=f"FAILED on rep {rep}: {exc}",
                                    error_message=str(exc),
                                )
                            total_execs += 1
                            outcome = str(res["automation_outcome"])
                            outcomes_seen.add(outcome)
                            if any(a["name"] == TRIGGER_ASSERTIONS[scen_id] and a["passed"] is True
                                   for a in res["assertions"]):
                                triggers += 1
                            if outcome == "PASS":
                                passes += 1
                                total_passes += 1
                            else:
                                failures += 1

                        disagreements = 1 if len(outcomes_seen) > 1 else 0
                        total_contradictions += disagreements
                        per_scenario_engine.append(
                            {
                                "scenario_id": scen_id,
                                "browser": b_fam,
                                "runs": repetitions,
                                "barrier_triggers": triggers,
                                "passes": passes,
                                "failures": failures,
                                "disagreements": disagreements,
                            }
                        )
            finally:
                for b_obj in launched.values():
                    b_obj.close()

        summary = {
            "schema_version": "2.0",
            "trigger_evidence_version": 1,
            "generated_utc": datetime.now(timezone.utc).isoformat(),
            "candidate_digest": cand,
            "run_dir": safe_display_path(run_dir),
            "repetitions_per_engine": repetitions,
            "browsers": browsers,
            "total_race_executions": total_execs,
            "total_passes": total_passes,
            "contradictory_outcomes_count": total_contradictions,
            "seeded_faults_total": seeded_report["seeded_faults_total"],
            "seeded_faults_detected": seeded_report["seeded_faults_detected"],
            "all_seeded_faults_detected": seeded_report["all_seeded_faults_detected"],
            "seeded_controls": seeded_report["controls"],
            "per_scenario_engine": per_scenario_engine,
            "commissioning_gate_passed": (
                repetitions >= 10 and set(browsers) == {"chromium", "firefox"}
                and all(row["barrier_triggers"] == repetitions for row in per_scenario_engine)
                and total_passes == total_execs
                and total_contradictions == 0
                and seeded_report["all_seeded_faults_detected"]
            ),
        }
        atomic_write_json(run_dir / "commissioning_summary.json", summary)
        return summary
    finally:
        open_srv.stop()
        auth_srv.stop()
        shutil.rmtree(temp_stores, ignore_errors=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-dir", type=Path, default=UAT_DIR / "runs" / "commissioning-10x")
    p.add_argument("--browsers", nargs="+", choices=["chromium", "firefox"], default=["chromium", "firefox"])
    p.add_argument("--repetitions", type=int, default=10)
    args = p.parse_args()

    summary = run_commissioning(
        output_dir=args.output_dir,
        browsers=list(args.browsers),
        repetitions=args.repetitions,
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "seeded_controls"}, indent=2))
    return 0 if summary["commissioning_gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
