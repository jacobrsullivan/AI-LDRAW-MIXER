"""
Issue #17 Remediation Suite — Grid-Off 6-View WebGL Contact Sheet & Binary Ortho Mask
2D Pixel Floating-Island Detector
(`tests/remediation/test_issue17_contact_sheet_and_pixel_islands.py`).

Verifies:
  1. Positive Control (Dark & Translucent LDraw Palette): Single-component assembly containing
     LDraw Black (`0`), Dark Blue (`272`), and Trans-Black/Smoke (`40`) canopy bricks ->
     `pixel_island_count == 1` across `FRONT`, `RIGHT_SIDE`, and `TOP_PLANFORM` (`0` dark/translucent dropouts).
  2. Seeded Fault Control A (`airplane_tabletop_87.mpd`): Detects `pixel_island_count >= 2` in
     `FRONT` and `RIGHT_SIDE` with a secondary island bounding box located strictly above the
     upper-wing `Y` band at the projected `(x, y)` locus of floating `3957b.dat`.
  3. Seeded Fault Control B (Visibly Separated `z = 0` Ground Island): Grounded `2x4` body +
     detached `1x2` plate offset `40 LDU` laterally at `z = 0` -> `pixel_island_count == 2` in
     `FRONT` and `TOP_PLANFORM` (`0` floor-grid bridging).
  4. Chiral 3-Axis Landmark Projection Parity across all `6` tiles (`FRONT`, `RIGHT_SIDE`,
     `TOP_PLANFORM`, `BOTTOM_UNDERCARRIAGE`, `FRONT_ISO_3_4`, `REAR_ISO_3_4`).
  5. Offline `verify_run_directory` & `python -O` mask re-verification + tamper detection.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Tuple
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from topo_brick.interface.ldu_frames import LDUFrame  # noqa: E402
from topo_brick.interface.port_manifold import AssemblyState  # noqa: E402

from uat_harness.assertions import UATAssertionFailureError  # noqa: E402
from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.journeys.helpers import (  # noqa: E402
    AIRPLANE_87_FIXTURE,
    new_download_context,
    open_file_via_chooser,
    wait_loaded_bricks,
)
from uat_harness.pixel_island_detector import analyze_ortho_mask_pixel_islands  # noqa: E402
from uat_harness.runner import (  # noqa: E402
    AttemptExecutionContext,
    IsolatedStudioService,
    finalize_planned_ledger_and_v2_summary,
    make_environment_proof,
    preflight_browser_engines,
    prepare_exclusive_run_directory,
)
from uat_harness.schema import build_planned_cells  # noqa: E402
from uat_harness.verifier import stamp_png_provenance, verify_run_directory  # noqa: E402


def _build_dark_and_translucent_single_component_mpd(out_path: Path) -> Path:
    """Single clutched component made exclusively of LDraw Black (0), Dark Blue (272), and Trans-Black (40)."""
    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=0)
    asm.place_root_part("3001", LDUFrame(0, (40, 0, 0)), is_grounded=True, color_id=272)
    asm.place_root_part("3001", LDUFrame(0, (20, 0, 24)), is_grounded=False, color_id=0)
    asm.place_root_part("3039", LDUFrame(0, (20, 0, 48)), is_grounded=False, color_id=40)
    asm.place_root_part("3039", LDUFrame(0, (20, 40, 48)), is_grounded=False, color_id=40)
    out_path.write_text(asm.to_ldraw_mpd("dark_trans_positive_control.ldr"), encoding="utf-8")
    return out_path


def _build_separated_ground_island_mpd(out_path: Path) -> Path:
    """Grounded 2x4 body at x=0..40 + visibly separated 1x2 plate at x=80..100 (40 LDU gap at z=0)."""
    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=15)
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    asm.place_root_part("3023", LDUFrame(0, (80, 20, 0)), is_grounded=True, color_id=14)
    out_path.write_text(asm.to_ldraw_mpd("separated_ground_island.ldr"), encoding="utf-8")
    return out_path


def _build_3axis_chiral_landmark_mpd(out_path: Path) -> Path:
    """
    3-axis chiral probe in `topo_brick` (`+X_tb` = `+X_3js`, `+Y_tb` = `+Z_3js`, `+Z_tb` = `+Y_3js`):
      - Central tall WHITE (`15`) tower at `(0, 0, z=0..96)` (`+Y_3js` tall spine)
      - East RED (`4`) arm at `(+80, 0, z=0..24)` (`+X_3js`)
      - Aft BLUE (`1`) arm at `(0, +80, z=0..24)` (`+Z_3js`)
    """
    asm = AssemblyState()
    for z_lvl in (0, 24, 48, 72):
        asm.place_root_part("3001", LDUFrame(0, (0, 0, z_lvl)), is_grounded=(z_lvl == 0), color_id=15)
    asm.place_root_part("3001", LDUFrame(0, (80, 0, 0)), is_grounded=True, color_id=4)
    asm.place_root_part("3001", LDUFrame(0, (80, 0, 24)), is_grounded=False, color_id=4)
    asm.place_root_part("3001", LDUFrame(0, (0, 80, 0)), is_grounded=True, color_id=1)
    asm.place_root_part("3001", LDUFrame(0, (0, 80, 24)), is_grounded=False, color_id=1)
    out_path.write_text(asm.to_ldraw_mpd("chiral_3axis_probe.ldr"), encoding="utf-8")
    return out_path


def _color_centroid_xy(tile_rgb: np.ndarray, kind: str) -> Tuple[float, float, int]:
    arr = tile_rgb.astype(np.int32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    if kind == "red":
        mask = (r >= 135) & ((r - g) >= 70) & ((r - b) >= 70)
    elif kind == "blue":
        mask = (b >= 130) & ((b - r) >= 65) & ((b - g) >= 35)
    elif kind == "white":
        mask = (r >= 175) & (g >= 175) & (b >= 175) & (np.abs(r - g) <= 25) & (np.abs(g - b) <= 25)
    else:
        raise ValueError(kind)
    cnt = int(np.count_nonzero(mask))
    if cnt == 0:
        return (0.0, 0.0, 0)
    ys, xs = np.nonzero(mask)
    return (float(np.mean(xs)), float(np.mean(ys)), cnt)


def test_issue17_live_webgl_6view_contact_sheet_masks_chirality_and_offline_verifier(
    tmp_path: Path, official_ldraw_dir
) -> None:
    dark_mpd = _build_dark_and_translucent_single_component_mpd(tmp_path / "dark_trans.mpd")
    ground_island_mpd = _build_separated_ground_island_mpd(tmp_path / "ground_island.mpd")
    chiral_mpd = _build_3axis_chiral_landmark_mpd(tmp_path / "chiral_3axis.mpd")

    cat = load_scenario_catalogue()
    spec = cat.by_id["open.pinned-87-and-fit"]
    run_dir, _, _ = prepare_exclusive_run_directory(tmp_path / "uat_17_run")

    srv = IsolatedStudioService(data_dir=tmp_path / "studio_store")
    try:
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
        env = make_environment_proof(
            requested_target=srv.base_url,
            observed_origin=srv.base_url,
            health=health,
            browser_family="chromium",
            browser_version="Chromium",
            width=1440,
            context_temperature="COLD_FRESH_CONTEXT",
            service_store_temperature="COLD_DISPOSABLE_STORE",
            parts_model_cache_state="COLD",
            data_dir=srv.data_dir,
            runner_file=Path(__file__),
        )
        ctx = AttemptExecutionContext(
            run_dir=run_dir,
            planned_cell=planned[0],
            attempt_id="att-issue17-webgl",
            environment_proof=env,
        )
        ctx.write_start_record()

        with sync_playwright() as pw:
            launched, blocked = preflight_browser_engines(pw, ["chromium"], headless=True)
            assert not blocked, blocked
            browser = launched["chromium"]
            try:
                with ctx.browser_context(new_download_context(browser, 1440)) as bctx:
                    page = bctx.new_page()
                    ctx.bind_active_page(page)
                    page.goto(srv.base_url, wait_until="domcontentloaded")
                    wait_loaded_bricks(page, 5)

                    # 1. Positive Control: LDraw Black (0) + Dark Blue (272) + Trans-Black (40) -> 1 island!
                    open_file_via_chooser(page, dark_mpd)
                    wait_loaded_bricks(page, 5)
                    diag_dark = ctx.capture_six_view_contact_sheet(
                        page,
                        label="dark_trans_positive",
                        enforce_single_island=True,
                    )
                    assert diag_dark["shaded_width_px"] == 1920
                    assert diag_dark["shaded_height_px"] == 1280
                    assert diag_dark["mask_width_px"] == 1280
                    assert diag_dark["mask_height_px"] == 1280
                    assert diag_dark["island_analysis"]["single_island_across_checked_views"] is True
                    for v_id in ("FRONT", "RIGHT_SIDE", "TOP_PLANFORM"):
                        v_rep = diag_dark["island_analysis"]["views"][v_id]
                        assert v_rep["pixel_island_count"] == 1
                        assert v_rep["ldu_per_px"] > 0
                        assert v_rep["min_resolvable_gap_ldu"] == pytest.approx(3.0 * v_rep["ldu_per_px"], abs=1e-2)

                    # 2. Seeded Fault Control A (`airplane_tabletop_87.mpd`): floating 85.4 LDU `3957b.dat` antenna bbox!
                    open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
                    wait_loaded_bricks(page, 87)
                    diag_87 = ctx.capture_six_view_contact_sheet(
                        page,
                        label="legacy_87_antenna",
                        enforce_single_island=False,
                    )
                    for v_id in ("FRONT", "RIGHT_SIDE"):
                        v_87 = diag_87["island_analysis"]["views"][v_id]
                        assert v_87["pixel_island_count"] >= 2
                        prim_top_y = v_87["primary_bbox_norm"][1]
                        sec_islands = v_87["secondary_islands"]
                        assert len(sec_islands) >= 1
                        # At least one secondary island (3957b mast) sits strictly above the upper-wing Y band!
                        assert any(
                            sec["bbox_norm"][3] < prim_top_y and 0.20 <= sec["centroid_norm"][0] <= 0.80
                            for sec in sec_islands
                        ), f"{v_id} secondary islands {sec_islands} did not sit above primary wing top {prim_top_y}"

                    # 3. Seeded Fault Control B: visibly separated z=0 lateral ground island (0 floor-grid bridging!)
                    open_file_via_chooser(page, ground_island_mpd)
                    wait_loaded_bricks(page, 3)
                    with pytest.raises(UATAssertionFailureError, match="single_pixel_island"):
                        ctx.capture_six_view_contact_sheet(
                            page,
                            label="lateral_ground_island",
                            enforce_single_island=True,
                        )
                    diag_ground = ctx.contact_sheet_diagnostics["lateral_ground_island"]
                    assert diag_ground["island_analysis"]["views"]["FRONT"]["pixel_island_count"] == 2
                    assert diag_ground["island_analysis"]["views"]["TOP_PLANFORM"]["pixel_island_count"] == 2

                    # 4. Chiral 3-Axis Landmark Projection Parity across all 6 tiles!
                    open_file_via_chooser(page, chiral_mpd)
                    wait_loaded_bricks(page, 8)
                    diag_chiral = ctx.capture_six_view_contact_sheet(
                        page,
                        label="chiral_3axis",
                        enforce_single_island=False,
                    )
                    shaded_chiral_path = run_dir / diag_chiral["shaded_rel_path"]
                    shaded_arr = np.asarray(Image.open(shaded_chiral_path).convert("RGB"), dtype=np.uint8)
                    tile_by_id = {t["viewId"]: t for t in diag_chiral["tiles"]}

                    def _crop_shaded(vid: str) -> np.ndarray:
                        rx, ry, rw, rh = tile_by_id[vid]["shadedRectPx"]
                        return shaded_arr[ry : ry + rh, rx : rx + rw]

                    # FRONT (+Z_3js -> -Z_3js, up +Y_3js): Red (+X) RIGHT of White; White tower top ABOVE Red
                    rx_f, ry_f, rc_f = _color_centroid_xy(_crop_shaded("FRONT"), "red")
                    wx_f, wy_f, wc_f = _color_centroid_xy(_crop_shaded("FRONT"), "white")
                    assert rc_f > 50 and wc_f > 50
                    assert rx_f > wx_f + 25.0
                    assert wy_f < ry_f - 15.0

                    # RIGHT_SIDE (+X_3js -> -X_3js, up +Y_3js): Blue (+Z_3js) LEFT of White; White tower top ABOVE Blue
                    bx_rs, by_rs, bc_rs = _color_centroid_xy(_crop_shaded("RIGHT_SIDE"), "blue")
                    wx_rs, wy_rs, wc_rs = _color_centroid_xy(_crop_shaded("RIGHT_SIDE"), "white")
                    assert bc_rs > 50 and wc_rs > 50
                    assert bx_rs < wx_rs - 25.0
                    assert wy_rs < by_rs - 15.0

                    # TOP_PLANFORM (+Y_3js -> -Y_3js, up -Z_3js): Red (+X) RIGHT of White; Blue (+Z_3js) BELOW White
                    rx_tp, _ry_tp, rc_tp = _color_centroid_xy(_crop_shaded("TOP_PLANFORM"), "red")
                    bx_tp, by_tp, bc_tp = _color_centroid_xy(_crop_shaded("TOP_PLANFORM"), "blue")
                    wx_tp, wy_tp, wc_tp = _color_centroid_xy(_crop_shaded("TOP_PLANFORM"), "white")
                    assert rc_tp > 50 and bc_tp > 50 and wc_tp > 50
                    assert rx_tp > wx_tp + 25.0
                    assert by_tp > wy_tp + 25.0

                    # BOTTOM_UNDERCARRIAGE (-Y_3js -> +Y_3js, up +Z_3js): Red (+X) RIGHT of White; Blue (+Z_3js) ABOVE White
                    rx_bu, _ry_bu, rc_bu = _color_centroid_xy(_crop_shaded("BOTTOM_UNDERCARRIAGE"), "red")
                    _bx_bu, by_bu, bc_bu = _color_centroid_xy(_crop_shaded("BOTTOM_UNDERCARRIAGE"), "blue")
                    wx_bu, wy_bu, wc_bu = _color_centroid_xy(_crop_shaded("BOTTOM_UNDERCARRIAGE"), "white")
                    assert rc_bu > 50 and bc_bu > 50 and wc_bu > 50
                    assert rx_bu > wx_bu + 25.0
                    assert by_bu < wy_bu - 25.0

                    # FRONT_ISO_3_4 (az=215, el=28) vs REAR_ISO_3_4 (az=35, el=28): opposite horizontal chirality!
                    rx_fi, _ry_fi, rc_fi = _color_centroid_xy(_crop_shaded("FRONT_ISO_3_4"), "red")
                    wx_fi, _wy_fi, wc_fi = _color_centroid_xy(_crop_shaded("FRONT_ISO_3_4"), "white")
                    rx_ri, _ry_ri, rc_ri = _color_centroid_xy(_crop_shaded("REAR_ISO_3_4"), "red")
                    wx_ri, _wy_ri, wc_ri = _color_centroid_xy(_crop_shaded("REAR_ISO_3_4"), "white")
                    assert rc_fi > 30 and wc_fi > 30 and rc_ri > 30 and wc_ri > 30
                    assert rx_fi < wx_fi - 15.0
                    assert rx_ri > wx_ri + 15.0

                # Finalize attempt while Playwright loop is active so `_close_last_context()` closes cleanly
                ctx.finalize("FAIL", expected_summary="seeded lateral island fault caught", observed_summary="caught")
            finally:
                browser.close()

        finalize_planned_ledger_and_v2_summary(
            run_dir, planned, candidate_digest=cand, profile="pr", requested_selectors=["UAT-007"], catalogue=cat
        )
        ver_ok = verify_run_directory(run_dir, expected_candidate_digest=cand, catalogue=cat)
        assert ver_ok["passed"] is True, ver_ok["violations"]

        # Standalone mask re-analysis from archived PNG bytes (zero browser required)
        standalone_dark = analyze_ortho_mask_pixel_islands(
            run_dir / diag_dark["ortho_masks_rel_path"], diag_dark["tiles"]
        )
        assert standalone_dark["single_island_across_checked_views"] is True

        # Verify `python -O UAT/scripts/verify_evidence.py` passes offline mask re-verification
        opt_ver = subprocess.run(
            [sys.executable, "-O", str(UAT_DIR / "scripts" / "verify_evidence.py"), "--run-dir", str(run_dir)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        assert opt_ver.returncode == 0, opt_ver.stderr + opt_ver.stdout

        # Tamper with `contact_sheet_ortho_masks_dark_trans_positive.png` (paint an extra island + re-stamp/re-hash)
        # -> offline `verify_run_directory` MUST flag `CONTACT_SHEET_MASK_MISMATCH`!
        tamper_mask = run_dir / diag_dark["ortho_masks_rel_path"]
        im_t = Image.open(tamper_mask).convert("RGB")
        arr_t = np.asarray(im_t, dtype=np.uint8).copy()
        arr_t[16:40, 16:40, :] = 255
        Image.fromarray(arr_t, mode="RGB").save(tamper_mask, format="PNG")
        stamp_png_provenance(tamper_mask, attempt_id=ctx.attempt_id, candidate_digest=cand, step="tampered")
        ver_tampered = verify_run_directory(run_dir, expected_candidate_digest=cand, catalogue=cat)
        assert ver_tampered["passed"] is False
        codes = {v["code"] for v in ver_tampered["violations"]}
        assert "CONTACT_SHEET_MASK_MISMATCH" in codes
    finally:
        srv.stop()
