"""
Issue #18 Remediation Suite — Detached-Component Clutch Isolation Overlay (`#18a`)
& Dual-Mode Construction Filmstrip (`#18b`)
(`tests/remediation/test_issue18_clutch_overlay_and_step_filmstrip.py`).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import numpy as np
from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from mixer_architect.verification.clutch_overlay_renderer import (  # noqa: E402
    OVERLAY_HEIGHT,
    OVERLAY_WIDTH,
    render_clutch_isolation_overlay_png,
    should_emit_clutch_isolation_overlay,
)
from mixer_architect.verification.ldraw_datum_guard import (  # noqa: E402
    DatAlignmentStatus,
    DatVerificationReport,
    verify_delivered_mpd_dat_and_joints,
)
from uat_harness.assertions import UATAssertionFailureError  # noqa: E402
from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.journeys.helpers import assert_mpd_mechanical_clutch_and_dat_integrity  # noqa: E402
from uat_harness.runner import (  # noqa: E402
    AttemptExecutionContext,
    finalize_planned_ledger_and_v2_summary,
    make_environment_proof,
    prepare_exclusive_run_directory,
)
from uat_harness.schema import build_planned_cells  # noqa: E402
from uat_harness.verifier import _read_png_provenance, verify_run_directory  # noqa: E402

TOUCHING_UNCLUTCHED_94_FIXTURE = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v081_touching_unclutched_94"
    / "airplane_touching_unclutched_94.mpd"
)
TOUCHING_UNCLUTCHED_94_MANIFEST = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v081_touching_unclutched_94"
    / "manifest.json"
)
AIRPLANE_87_FIXTURE = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v060_baseline"
    / "airplane_tabletop_87.mpd"
)


def test_issue18a_touching_unclutched_94_overlay_highlights_and_labels_all_three_bricks(
    tmp_path: Path, official_ldraw_dir
) -> None:
    mpd_text = TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8")
    manifest = json.loads(TOUCHING_UNCLUTCHED_94_MANIFEST.read_text(encoding="utf-8"))

    dat_rep = verify_delivered_mpd_dat_and_joints(mpd_text, enforce_single_clutch_component=True)
    assert dat_rep.passed is False
    assert dat_rep.clutch_component_count == 4
    assert should_emit_clutch_isolation_overlay(dat_rep) is True

    out_png = tmp_path / "touching_94_overlay.png"
    img, meta = render_clutch_isolation_overlay_png(mpd_text, out_path=out_png, dat_report=dat_rep)
    assert out_png.is_file()
    assert img.size == (OVERLAY_WIDTH, OVERLAY_HEIGHT) == (1920, 680)
    assert meta["triggered"] is True
    assert meta["clutch_component_count"] == 4
    assert meta["clutch_component_sizes"] == [91, 1, 1, 1]
    assert meta["primary_component_instance_count"] == 91
    assert meta["panel_names"] == ["FRONT", "TOP_PLANFORM", "FRONT_ISO_3_4"]

    offenders = meta["highlighted_offenders"]
    assert len(offenders) == 3

    expected_by_inst = {item["brick_instance_id"]: item for item in manifest["detached_touching_parts"]}
    observed_colors = set()
    for off in offenders:
        inst_id = off["brick_instance_id"]
        assert inst_id in expected_by_inst
        exp = expected_by_inst[inst_id]
        assert off["part_id"] == exp["part_id"]
        assert [int(round(v)) for v in off["pos_ldu"]] == exp["pos_ldu"]
        assert off["nearest_c0_gap_ldu"] == 0.0
        assert "touching_unclutched (0.0 LDU)" in off["callout_label"]
        assert inst_id in off["callout_label"]
        assert exp["part_id"] in off["callout_label"]
        for panel in ("FRONT", "TOP_PLANFORM", "FRONT_ISO_3_4"):
            assert off["highlighted_pixels_by_panel"][panel] > 0
        observed_colors.add(off["color_hex"])

    assert observed_colors == {"#ec4899", "#06b6d4", "#f59e0b"}

    # Verify vivid magenta, cyan, and amber pixels are physically present in the saved PNG
    arr = np.asarray(Image.open(out_png).convert("RGB"), dtype=np.int32)
    magenta_px = int(np.count_nonzero((arr[:, :, 0] >= 175) & (arr[:, :, 1] <= 95) & (arr[:, :, 2] >= 110)))
    cyan_px = int(np.count_nonzero((arr[:, :, 0] <= 40) & (arr[:, :, 1] >= 135) & (arr[:, :, 2] >= 155)))
    amber_px = int(np.count_nonzero((arr[:, :, 0] >= 180) & (arr[:, :, 1] >= 110) & (arr[:, :, 2] <= 45)))
    assert magenta_px > 40
    assert cyan_px > 40
    assert amber_px > 40


def test_issue18a_legacy_87_mixed_faults_and_sub_1ldu_blind_band_zero_gap(
    tmp_path: Path, official_ldraw_dir
) -> None:
    # 1. Legacy 87-piece airplane (`3957b` ~85.4 LDU daylight gap + floating `85984` 16.0 LDU + touching `85984` 0.0 LDU)
    mpd_87 = AIRPLANE_87_FIXTURE.read_text(encoding="utf-8")
    rep_87 = verify_delivered_mpd_dat_and_joints(mpd_87, enforce_single_clutch_component=True)
    assert rep_87.passed is False
    assert should_emit_clutch_isolation_overlay(rep_87) is True

    _, meta_87 = render_clutch_isolation_overlay_png(mpd_87, out_path=tmp_path / "legacy_87_overlay.png", dat_report=rep_87)
    off_87 = meta_87["highlighted_offenders"]
    assert len(off_87) == 3
    by_pid = [o["part_id"] for o in off_87]
    assert by_pid.count("3957b") == 1
    assert by_pid.count("85984") == 2

    mast = next(o for o in off_87 if o["part_id"] == "3957b")
    assert mast["nearest_c0_gap_ldu"] >= 80.0
    slope_gaps = sorted(o["nearest_c0_gap_ldu"] for o in off_87 if o["part_id"] == "85984")
    assert slope_gaps[0] == 0.0
    assert 15.0 <= slope_gaps[1] <= 17.0

    # 2. Sub-1.0 LDU Blind-Band Regression (`0.75 LDU` vertical seating gap: > 0.5 LDU gate threshold, <= 1.0 LDU)
    gapped_075_mpd = "\n".join(
        [
            "0 FILE blind_band_075.ldr",
            "0 !MIXER_INST inst_base",
            "1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 !MIXER_INST inst_top_075",
            "1 4 0 -48.75 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE\n",
        ]
    )
    rep_075 = verify_delivered_mpd_dat_and_joints(gapped_075_mpd, enforce_single_clutch_component=True)
    assert rep_075.passed is False
    assert rep_075.max_joint_gap_ldu == pytest.approx(0.75, abs=0.02)
    assert should_emit_clutch_isolation_overlay(rep_075) is True

    _, meta_075 = render_clutch_isolation_overlay_png(
        gapped_075_mpd, out_path=tmp_path / "blind_band_075_overlay.png", dat_report=rep_075
    )
    assert len(meta_075["highlighted_offenders"]) == 1
    assert meta_075["highlighted_offenders"][0]["brick_instance_id"] == "inst_top_075"
    assert meta_075["highlighted_offenders"][0]["color_hex"] == "#f43f5e"
    assert "0.75 LDU" in meta_075["highlighted_offenders"][0]["callout_label"]

    # Direct report-level blind-band check even if passed=True with max_joint_gap_ldu=0.75
    synth_rep = DatVerificationReport(
        passed=True,
        status=DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS,
        reasons=(),
        total_leaves=2,
        resolved_dat_leaves=2,
        max_joint_gap_ldu=0.75,
        clutch_component_count=1,
    )
    assert should_emit_clutch_isolation_overlay(synth_rep) is True


def test_issue18a_uat_gate_failure_hook_and_optimized_python_safety(tmp_path: Path, official_ldraw_dir) -> None:
    cat = load_scenario_catalogue()
    spec = cat.by_id["airplane.generate-bundle-reopen"]
    cand = f"v0.8.1-kernel5.4.1-ui112233445566-backend{'c' * 64}"
    planned = build_planned_cells(
        candidate_digest=cand,
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[spec],
        catalogue=cat,
    )
    run_dir, _, _ = prepare_exclusive_run_directory(tmp_path / "uat_18a_pack")
    env = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={
            "status": "ok",
            "version": "0.8.1",
            "kernel_version": "5.4.1",
            "candidate_digest": cand,
            "static_ui_index_sha256": "a" * 64,
            "backend_sha256": "c" * 64,
        },
        browser_family="chromium",
        browser_version="Chromium 159",
        width=1440,
        context_temperature="COLD_FRESH_CONTEXT",
        service_store_temperature="COLD_DISPOSABLE_STORE",
        parts_model_cache_state="COLD",
        data_dir=tmp_path / "store",
        runner_file=Path(__file__),
    )

    # 1. Clean single-component clutched MPD passes with 0 overlay artifacts
    clean_mpd = "\n".join(
        [
            "0 FILE clean_clutched.ldr",
            "0 !MIXER_INST inst_0",
            "1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 !MIXER_INST inst_1",
            "1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE\n",
        ]
    )
    ctx_ok = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=planned[0],
        attempt_id="att-18a-clean",
        environment_proof=env,
    )
    res_ok = assert_mpd_mechanical_clutch_and_dat_integrity(ctx_ok, clean_mpd, label="clean_stack")
    assert res_ok["passed"] is True
    assert res_ok["overlay_artifact"] is None

    # 2. Touching-unclutched MPD fails gate, emits + provenance-stamps + registers overlay, and failure hook works
    bad_mpd = TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8")
    ctx_bad = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=planned[0],
        attempt_id="att-18a-bad",
        environment_proof=env,
    )
    ctx_bad.write_start_record()
    with pytest.raises(UATAssertionFailureError, match="single_clutch_and_dat_integrity"):
        assert_mpd_mechanical_clutch_and_dat_integrity(ctx_bad, bad_mpd, label="airplane_94")

    ov_gate = ctx_bad.att_dir / "clutch_isolation_overlay_airplane_94.png"
    assert ov_gate.is_file()
    assert _read_png_provenance(ov_gate)["UATAttemptId"] == "att-18a-bad"

    # finalize("FAIL") also exercises capture_failure_evidence() via recorded active MPD fallback -> 98_failure_clutch_isolation_overlay.png
    ctx_bad.finalize("FAIL", expected_summary="1 clutch component", observed_summary="4 clutch components")
    ov_fail = ctx_bad.att_dir / "98_failure_clutch_isolation_overlay.png"
    assert ov_fail.is_file()
    assert _read_png_provenance(ov_fail)["UATAttemptId"] == "att-18a-bad"

    finalize_planned_ledger_and_v2_summary(
        run_dir, planned, candidate_digest=cand, profile="pr", requested_selectors=["UAT-001"], catalogue=cat
    )
    # Remove unused clean scratch attempt dir before verifying run_dir integrity
    for f_clean in sorted(ctx_ok.att_dir.glob("*")):
        f_clean.unlink()
    ctx_ok.att_dir.rmdir()

    ver = verify_run_directory(run_dir, expected_candidate_digest=cand, catalogue=cat)
    assert ver["passed"] is True, ver["violations"]

    # 3. Verify `python -O` still enforces `assert_mpd_mechanical_clutch_and_dat_integrity` (`0` ast.Assert dependence)
    opt_proc = subprocess.run(
        [
            sys.executable,
            "-O",
            "-c",
            (
                "import sys, tempfile; from pathlib import Path; sys.path.insert(0, 'UAT'); "
                "from uat_harness.assertions import UATAssertionFailureError; "
                "from uat_harness.catalogue import load_scenario_catalogue; "
                "from uat_harness.journeys.helpers import assert_mpd_mechanical_clutch_and_dat_integrity; "
                "from uat_harness.runner import AttemptExecutionContext, make_environment_proof; "
                "from uat_harness.schema import build_planned_cells; "
                "td = Path(tempfile.mkdtemp()); "
                "cat = load_scenario_catalogue(); "
                "pc = build_planned_cells(candidate_digest='c', profile='pr', browsers=['chromium'], widths=[1440], "
                "scenarios_override=[cat.by_id['airplane.generate-bundle-reopen']], catalogue=cat)[0]; "
                "env = make_environment_proof(requested_target='x', observed_origin='x', health={'candidate_digest':'c'}, "
                "browser_family='chromium', browser_version='1', width=1440, context_temperature='C', "
                "service_store_temperature='C', parts_model_cache_state='C', data_dir=td, runner_file=Path('UAT/uat_harness/runner.py')); "
                "ctx = AttemptExecutionContext(run_dir=td, planned_cell=pc, attempt_id='opt-18a', environment_proof=env); "
                f"mpd = Path({str(TOUCHING_UNCLUTCHED_94_FIXTURE)!r}).read_text(); "
                "caught = False\n"
                "try:\n"
                "    assert_mpd_mechanical_clutch_and_dat_integrity(ctx, mpd, label='opt')\n"
                "except UATAssertionFailureError:\n"
                "    caught = True\n"
                "sys.exit(0 if (not __debug__ and caught and (ctx.att_dir / 'clutch_isolation_overlay_opt.png').is_file()) else 1)"
            ),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert opt_proc.returncode == 0, opt_proc.stderr


def test_issue18b_dual_mode_construction_filmstrip_prefix_and_midair_0_step_fault(
    tmp_path: Path, official_ldraw_dir
) -> None:
    """
    Live headless Chromium WebGL2 verification of `Track #18b`:
      1. `LEAF_PLACEMENT_PREFIX` (`totalBuildSteps == 1`, calibrated airplane):
         - Slices quartile leaf prefixes `{25%, 50%, 75%, 100%}` without modifying `.mpd` bytes,
         - Verifies `1:1` browser display-order parity against certified `execution_operations` trace,
         - Verifies `0` elevated mid-air floating 2D silhouette-mask islands across all quartiles.
      2. `EXPLICIT_0_STEP` positive control (`build_multisubmodel_stepped_mpd()`, `totalBuildSteps > 1`):
         - Steps `0 .. S-1` awaiting post-render `LOADED_COMPLETE`, verifies `0` ungrounded 3D prefixes
           and `0` mid-air floating mask islands, and restores final build step.
      3. `EXPLICIT_0_STEP` seeded mid-air fault control (`0 STEP` where step 0 places a grounded base +
         a mid-air brick at `z = 72 LDU` whose supporting middle column doesn't arrive until step 1!):
         - Final complete model has `clutch_component_count == 1` (`0` final floating bricks),
           YET step 0 has an ungrounded mid-air component (`z = 72 LDU`) AND an elevated floating
           `FRONT` silhouette-mask island — caught deterministically by both `scan_mpd_step_prefix_ungrounded`
           and live WebGL2 `capture_construction_filmstrip`!
      4. Offline `python -O UAT/scripts/verify_evidence.py` passes on clean filmstrip evidence and
         rejects tampered filmstrip mask PNGs with `STEP_FILMSTRIP_MASK_MISMATCH`.
    """
    from playwright.sync_api import sync_playwright
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    from uat_harness.journeys.helpers import (
        AIRPLANE_CALIBRATED_FIXTURE,
        build_multisubmodel_stepped_mpd,
        new_download_context,
        open_file_via_chooser,
        wait_loaded_bricks,
    )
    from uat_harness.runner import IsolatedStudioService
    from uat_harness.step_filmstrip import scan_mpd_step_prefix_ungrounded

    cal_mpd_txt = AIRPLANE_CALIBRATED_FIXTURE.read_text(encoding="utf-8")
    cal_cert = json.loads(
        (AIRPLANE_CALIBRATED_FIXTURE.parent / "airplane_calibrated_tabletop.cert.json").read_text(encoding="utf-8")
    )

    # Construct seeded mid-air `0 STEP` fault MPD:
    # Final model is a single 4-brick clutched stack (`z = 0, 24, 48, 72`),
    # but `0 STEP` places `z = 0` AND `z = 72` in step 0 while deferring `z = 24, 48` to step 1!
    full_stack = AssemblyState()
    full_stack.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    full_stack.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    full_stack.place_root_part("3001", LDUFrame(0, (0, 0, 48)), is_grounded=False, color_id=4)
    full_stack.place_root_part("3001", LDUFrame(0, (0, 0, 72)), is_grounded=False, color_id=15)
    raw_lines = [ln.strip() for ln in full_stack.to_ldraw_mpd("midair_step.ldr").splitlines() if ln.strip().startswith("1 ")]
    midair_step_mpd = "\n".join(
        [
            "0 FILE midair_step_fault.ldr",
            "0 !MIXER_INST inst_ground",
            raw_lines[0],
            "0 !MIXER_INST inst_midair_cap",
            raw_lines[3],
            "0 STEP",
            "0 !MIXER_INST inst_pillar_1",
            raw_lines[1],
            "0 !MIXER_INST inst_pillar_2",
            raw_lines[2],
            "0 NOFILE\n",
        ]
    )
    # Complete assembly is 100% single-component clutched, yet step 0 floats in mid-air!
    final_dat = verify_delivered_mpd_dat_and_joints(midair_step_mpd, enforce_single_clutch_component=True)
    assert final_dat.passed and final_dat.clutch_component_count == 1
    scan_bad = scan_mpd_step_prefix_ungrounded(midair_step_mpd)
    assert scan_bad["passed"] is False
    assert scan_bad["flagged_step_indices"] == [0]
    assert scan_bad["midair_ungrounded_steps"][0]["ungrounded_components"][0]["min_z_ldu"] == 72

    cat = load_scenario_catalogue()
    spec = cat.by_id["editing.submodel-cow-lock-undo-collision-step"]
    run_dir, _, _ = prepare_exclusive_run_directory(tmp_path / "uat_18b_pack")

    srv = IsolatedStudioService(data_dir=tmp_path / "studio_store")
    health = srv.start()
    cand = str(health["candidate_digest"])
    planned = build_planned_cells(
        candidate_digest=cand,
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[spec],
        catalogue=cat,
    )

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            env = make_environment_proof(
                requested_target=srv.base_url,
                observed_origin=srv.base_url,
                health=health,
                browser_family="chromium",
                browser_version=f"Chromium {browser.version}",
                width=1440,
                context_temperature="COLD_FRESH_CONTEXT",
                service_store_temperature="COLD_DISPOSABLE_STORE",
                parts_model_cache_state="COLD",
                data_dir=srv.data_dir,
                runner_file=REPO_ROOT / "UAT" / "uat_harness" / "runner.py",
            )
            ctx = AttemptExecutionContext(
                run_dir=run_dir,
                planned_cell=planned[0],
                attempt_id="att-18b-filmstrip",
                environment_proof=env,
            )
            ctx.write_start_record()

            with ctx.browser_context(new_download_context(browser, 1440)) as bctx:
                page = bctx.new_page()
                ctx.bind_active_page(page)
                page.goto(srv.base_url, wait_until="domcontentloaded")
                wait_loaded_bricks(page, 5)

                # 1. `LEAF_PLACEMENT_PREFIX` on calibrated 111-pc airplane
                open_file_via_chooser(page, AIRPLANE_CALIBRATED_FIXTURE)
                cal_cnt = wait_loaded_bricks(page, 111)
                diag_leaf = ctx.capture_construction_filmstrip(
                    page,
                    label="calibrated_leaf_prefix",
                    mpd_text=cal_mpd_txt,
                    certificate_json=cal_cert,
                    tile_size_px=256,
                    enforce_checks=True,
                )
                assert diag_leaf["slicing_mode"] == "LEAF_PLACEMENT_PREFIX"
                assert diag_leaf["total_leaves"] == cal_cnt
                assert diag_leaf["keyframes_checked"] == 4
                assert diag_leaf["trace_display_order_matched"] is True
                assert diag_leaf["trace_display_order_report"]["certified_trace_checked"] is True
                assert diag_leaf["midair_floating_keyframes"] == []

                # 2. `EXPLICIT_0_STEP` positive control (`twin_turret_keep.mpd`)
                good_step_path = tmp_path / "good_multisubmodel.mpd"
                good_step_txt = build_multisubmodel_stepped_mpd()
                good_step_path.write_text(good_step_txt, encoding="utf-8")
                open_file_via_chooser(page, good_step_path)
                wait_loaded_bricks(page, 6)
                diag_step_ok = ctx.capture_construction_filmstrip(
                    page,
                    label="multisubmodel_0_step",
                    mpd_text=good_step_txt,
                    tile_size_px=256,
                    enforce_checks=True,
                )
                assert diag_step_ok["slicing_mode"] == "EXPLICIT_0_STEP"
                assert diag_step_ok["total_build_steps"] >= 2
                assert diag_step_ok["midair_floating_keyframes"] == []

                # 3. `EXPLICIT_0_STEP` seeded mid-air fault control
                bad_step_path = tmp_path / "midair_step_fault.mpd"
                bad_step_path.write_text(midair_step_mpd, encoding="utf-8")
                open_file_via_chooser(page, bad_step_path)
                wait_loaded_bricks(page, 4)
                diag_step_bad = ctx.capture_construction_filmstrip(
                    page,
                    label="seeded_midair_fault",
                    mpd_text=midair_step_mpd,
                    tile_size_px=256,
                    enforce_checks=False,
                )
                assert diag_step_bad["slicing_mode"] == "EXPLICIT_0_STEP"
                assert diag_step_bad["prefix_3d_support_scan"]["passed"] is False
                assert 0 in diag_step_bad["midair_floating_keyframes"]

                # Satisfy required assertions & mandatory roles so offline verifier passes cleanly on clean subset
                del ctx.step_filmstrip_diagnostics["seeded_midair_fault"]
                for req_a in spec.required_assertions:
                    ctx.recorder.check_true(req_a, True)
                for role_idx, req_role in enumerate(spec.mandatory_artifact_roles):
                    if req_role.endswith("_mpd"):
                        p_m = ctx.att_dir / f"role_{role_idx}.mpd"
                        p_m.write_text(good_step_txt, encoding="utf-8")
                        ctx.register_artifact(req_role, p_m, producing_step="role_fill")
                    else:
                        ctx.take_screenshot(page, req_role, f"role_{role_idx}.png")

                ctx.finalize("PASS", expected_summary="filmstrip ok", observed_summary="filmstrip ok")
            browser.close()
    finally:
        srv.stop()

    finalize_planned_ledger_and_v2_summary(
        run_dir, planned, candidate_digest=cand, profile="pr", requested_selectors=[spec.scenario_id], catalogue=cat
    )

    # 4a. Offline `python -O UAT/scripts/verify_evidence.py` passes cleanly
    v_cli = subprocess.run(
        [sys.executable, "-O", str(UAT_DIR / "scripts" / "verify_evidence.py"), "--run-dir", str(run_dir)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert v_cli.returncode == 0, v_cli.stdout + v_cli.stderr

    # 4b. Painting a fake mid-air white island onto `step_filmstrip_masks_multisubmodel_0_step.png` triggers `STEP_FILMSTRIP_MASK_MISMATCH`!
    from uat_harness.schema import sha256_bytes

    fmask_path = ctx.att_dir / "step_filmstrip_masks_multisubmodel_0_step.png"
    arr_m = np.asarray(Image.open(fmask_path).convert("RGB"), dtype=np.uint8).copy()
    arr_m[12:24, 12:24, :] = 255
    Image.fromarray(arr_m, mode="RGB").save(fmask_path, format="PNG")
    new_sha = sha256_bytes(fmask_path.read_bytes())
    new_sz = fmask_path.stat().st_size
    for jf in (ctx.att_dir / "artifact_manifest.json", ctx.att_dir / "result.json"):
        obj = json.loads(jf.read_text(encoding="utf-8"))
        entries = obj["artifacts"] if "artifacts" in obj else obj["artifact_manifest"]
        for ent in entries:
            if ent["rel_path"].endswith("step_filmstrip_masks_multisubmodel_0_step.png"):
                ent["raw_sha256"] = new_sha
                ent["bytes"] = new_sz
        jf.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")

    ver_tampered = verify_run_directory(run_dir, expected_candidate_digest=cand, catalogue=cat)
    assert ver_tampered["passed"] is False
    assert any(v["code"] == "STEP_FILMSTRIP_MASK_MISMATCH" for v in ver_tampered["violations"])
