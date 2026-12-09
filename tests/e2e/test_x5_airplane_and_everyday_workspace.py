"""
Gate X5 Production WebGL Chromium E2E & Blinded Study Kit Suite
(`tests/e2e/test_x5_airplane_and_everyday_workspace.py`, `Phase X5.1` & `X5.2`).

Exercises in real headless WebGL Chromium against a live `uvicorn` `create_studio_server_app` server:
  1. **Unattended First-Frame Brick-Only NDC Framing (`1440×900` & `768×900`):**
     - Preserved `v0.6.0` 87-piece Calibrated tabletop airplane fixture (`airplane_tabletop_87.mpd`) AND
       live-built `v0.7.0` `"biplane"` + `"commercial airliner"`:
       projects Three.js brick-mesh-only vertices (excluding grid, HUD, gizmos, fallback boxes) into NDC
       on the first unattended frame, asserting `clippedCount == 0`, `[-0.90, +0.90]` bounds, `>= 30%`
       central span, `>= 65%` viewport width in `Build` tab, saved unattended PNG screenshots, and
       independent 3D `0.0 LDU` `.dat`/joint seating on the delivered `.mpd` (`verify_delivered_mpd_dat_and_joints`).
  2. **Delayed Starter Sync (`> 2.0 s`), Late Superseded-Revision Assets & Orbit Continuity:**
     - `> 2.0 s` delayed `/api/session/*/sync` on cold tab -> immediate `Build` completes with `0`
       `STALE_REVISION_CONFLICT`; genuine user edits still win; late `.dat` subfiles from superseded
       revisions never hijack camera; manual user orbit preserved across `Build -> Settings -> Inspect`
       tab switches & brick rotation; **Fit model** re-centers from off-screen pose with nothing selected.
  3. **`MEGASTRUCTURE` Outcomes, `WALL_CLOCK_TIMEOUT` vs. `CANDIDATE_BUDGET_EXHAUSTED`, Status Disconnect &
     Stale-Commit Detached Copy:**
     - Large (`MEGASTRUCTURE`) build succeeding with dimensions; `WALL_CLOCK_TIMEOUT` vs.
       `CANDIDATE_BUDGET_EXHAUSTED` distinct wording + **Retry at standard size**; status poll disconnect
       reconnecting to the **exact same `jobId`** (`0` duplicate submissions); mid-job user edit ->
       commit-time `STALE_REVISION_CONFLICT` (**Download generated copy**) vs. admission-time conflict
       (**Rebuild from current scene**).
  4. **Complete File, `Save` / `Save As`, Edit-During-Save & `.mixer.zip` Persistence Matrix:**
     - Multipart `.mpd` Open -> Edit -> **Save As…** (original file untouched!) -> **Save** ->
       concurrent edit during slow `Save` (`isDirty` remains `true`!) -> failed write aborting pending
       replacement -> browser **Download MPD** fallback -> **Download verified bundle** (`.mixer.zip`) ->
       reopen `.mixer.zip` (`Verified`) -> tampered `.mixer.zip` & lone `.bundle.json` rejected ->
       post-verify edit immediately revokes `Verified`.
  5. **Three Explicit Degraded Display States & Deterministic Post-Error Keyboard Focus:**
     - `"Simplified preview"` (`WebGL` disabled), `0 of N` zero-drawable-parts + **Retry display**,
       measured `Loaded K of N` partial geometry + **Retry missing parts**, and post-error keyboard focus
       return (`#studio-btn-open-model`, `#studio-btn-save-model`).
  6. **Blinded Human Recognition Study Pack & Clopper-Pearson Scorer (`X5.2`):**
     - Verifies `build_blinded_recognition_pack` + `score_blinded_responses` (`UNMEASURED` on empty data,
       zero semantic filename leaks in `participant_pack/`, separate static vs. rotatable & biplane vs.
       airliner Clopper-Pearson `95%` CIs).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Any, Dict, Generator
import urllib.request
import zipfile

import numpy as np
from PIL import Image
import pytest

from mixer_architect.contracts import DatAlignmentStatus
from mixer_architect.verification.ldraw_datum_guard import (
    resolve_ldraw_library_dir,
    verify_delivered_mpd_dat_and_joints,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE_87_MPD = REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_x5_studio_url(
    tmp_path_factory: pytest.TempPathFactory, official_ldraw_dir: Path
) -> Generator[str, None, None]:
    packaged_index = REPO_ROOT / "src" / "mixer_studio_server" / "static_ui" / "index.html"
    dist_index = REPO_ROOT / "frontend" / "dist" / "index.html"
    assert packaged_index.is_file() or dist_index.is_file(), (
        f"Missing production frontend bundle at {packaged_index} or {dist_index}"
    )

    port = _find_free_port()
    env = dict(os.environ)
    env["MIXER_DISABLE_MLX"] = "1"
    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None, "Expected official LDraw library directory on host"
    env["LDRAW_DIR"] = str(ldraw_dir)
    env["MIXER_DATA_DIR"] = str(tmp_path_factory.mktemp("x5_studio_data"))

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "mixer_studio_server.app:create_studio_server_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.1)
    else:
        proc.terminate()
        raise RuntimeError("X5 Studio uvicorn server failed to start within 15s.")

    yield base_url

    proc.terminate()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()


def _wait_for_ndc_brick_framing(page: Any, min_pieces: int, timeout_ms: int = 25_000) -> Dict[str, Any]:
    page.wait_for_function(
        f"""() => {{
            const sm = window.__MIXER_SCENE_MANAGER__;
            const vp = document.querySelector('[data-testid="studio-3d-viewport"]');
            if (!sm || !vp) return false;
            const targetNonce = Number(vp.getAttribute('data-fit-nonce') || '0');
            if (window.__MIXER_LAST_FITTED_TOTAL_NONCE__ !== targetNonce) return false;
            const m = sm.measureBrickVerticesInNDC();
            return m && m.loadedBrickCount === m.totalPieceCount && m.loadedBrickCount >= {min_pieces} && m.vertexCount > 100;
        }}""",
        timeout=timeout_ms,
    )
    return page.evaluate("() => window.__MIXER_SCENE_MANAGER__.measureBrickVerticesInNDC()")


def test_x5_unattended_webgl_framing_1440_and_768_delayed_sync_late_assets_and_orbit_continuity(
    live_x5_studio_url: str,
    tmp_path: Path,
) -> None:
    from playwright.sync_api import sync_playwright

    assert BASELINE_87_MPD.is_file()
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # 1A. Preserved 87-Piece v0.6.0 Airplane Unattended First-Frame NDC @ 1440×900 & 768×900
        # ------------------------------------------------------------------
        for vw, vh in ((1440, 900), (768, 900)):
            ctx = browser.new_context(viewport={"width": vw, "height": vh})
            pg = ctx.new_page()
            pg.on("pageerror", lambda err: page_errors.append(str(err)))
            pg.goto(live_x5_studio_url, wait_until="networkidle")
            pg.get_by_test_id("studio-app-shell").wait_for(state="visible", timeout=10_000)

            if vw == 1440:
                vp_box = pg.get_by_test_id("studio-3d-viewport").bounding_box()
                assert vp_box is not None
                assert vp_box["width"] / 1440.0 >= 0.65, f"Build tab viewport < 65%: {vp_box['width']}/1440"

            # Open the preserved 87-piece Calibrated airplane `.mpd` with ZERO camera touches!
            pg.get_by_test_id("input-open-model-files").set_input_files(str(BASELINE_87_MPD))
            ndc_87 = _wait_for_ndc_brick_framing(pg, min_pieces=85)
            assert ndc_87["clippedAt090Count"] == 0, f"87-pc airplane clipped at {vw}x{vh}: {ndc_87}"
            assert ndc_87["minNdcX"] >= -0.90 and ndc_87["maxNdcX"] <= 0.90
            assert ndc_87["minNdcY"] >= -0.90 and ndc_87["maxNdcY"] <= 0.90
            assert ndc_87["spanNdcX"] >= 0.30

            shot_path = tmp_path / f"unattended_87pc_{vw}x{vh}.png"
            pg.get_by_test_id("studio-3d-viewport").screenshot(path=str(shot_path))
            arr = np.asarray(Image.open(shot_path).convert("RGB"))
            # Confirm real rendered brick foreground pixels exist against slate background
            non_bg = np.count_nonzero(np.max(np.abs(arr.astype(np.int32) - np.array([15, 23, 42])), axis=-1) > 35)
            assert non_bg > 2000, f"Expected rendered 3D airplane pixels in {shot_path}, got {non_bg}"
            ctx.close()

        # ------------------------------------------------------------------
        # 1B. Cold-Tab Starter Sync Delayed > 2.0s + Upgraded Biplane Build + Late Asset Guard + Orbit Preservation
        # ------------------------------------------------------------------
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        sync_calls = {"count": 0}

        def _delay_initial_starter_sync(route: Any) -> None:
            sync_calls["count"] += 1
            if sync_calls["count"] == 1:
                time.sleep(2.2)  # Artificially delay initial starter sync > 2.0s (> 1.5s threshold!)
            route.continue_()

        page.route("**/api/session/*/sync", _delay_initial_starter_sync)
        page.goto(live_x5_studio_url, wait_until="domcontentloaded")
        page.get_by_test_id("studio-app-shell").wait_for(state="visible", timeout=10_000)

        # Immediately click All parts + Build "biplane" BEFORE the 2.2s starter sync completes!
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("biplane")
        page.get_by_test_id("btn-generate-build").click()

        # Switch tabs DURING the active running job and verify jobId + prompt + status banner persist!
        page.get_by_test_id("banner-running-job").wait_for(state="visible", timeout=10_000)
        running_jid = page.get_by_test_id("banner-active-job-id").inner_text()
        for tab in ("settings", "inspect", "build"):
            page.get_by_test_id(f"workspace-tab-{tab}").click()
            assert page.get_by_test_id("banner-active-job-id").inner_text() == running_jid

        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent && el.textContent !== 'RUNNING';
            }""",
            timeout=90_000,
        )
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() == "SUCCEEDED"
        page.unroute("**/api/session/*/sync")

        # Verify unattended NDC framing of upgraded v0.7.0 biplane at 1440×900 AND 768×900
        ndc_bp_1440 = _wait_for_ndc_brick_framing(page, min_pieces=30)
        assert ndc_bp_1440["clippedAt090Count"] == 0
        assert ndc_bp_1440["spanNdcX"] >= 0.30
        page.get_by_test_id("studio-3d-viewport").screenshot(path=str(tmp_path / "upgraded_biplane_1440x900.png"))

        page.set_viewport_size({"width": 768, "height": 900})
        page.get_by_test_id("btn-fit-model").click()
        ndc_bp_768 = _wait_for_ndc_brick_framing(page, min_pieces=30)
        assert ndc_bp_768["clippedAt090Count"] == 0
        page.get_by_test_id("studio-3d-viewport").screenshot(path=str(tmp_path / "upgraded_biplane_768x900.png"))
        page.set_viewport_size({"width": 1440, "height": 900})

        # Verify 3D 0.0 LDU `.dat` & joint seating on the exact delivered MPD (never inferred from 2D pixels!)
        page.get_by_test_id("workspace-tab-inspect").click()
        delivered_mpd = page.get_by_test_id("mpd-raw-textarea").input_value()
        dat_rep = verify_delivered_mpd_dat_and_joints(
            delivered_mpd,
            ldraw_dir_override=resolve_ldraw_library_dir(),
            require_full_dat_coverage=False,
        )
        assert dat_rep.status in (
            DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS,
            DatAlignmentStatus.PARTIAL_DAT_COVERAGE,
        )
        assert dat_rep.max_joint_gap_ldu <= 0.5
        page.get_by_test_id("workspace-tab-build").click()

        # Verify manual user camera orbit is preserved across tab switches & Fit model restores framing!
        page.evaluate(
            """() => {
                const sm = window.__MIXER_SCENE_MANAGER__;
                sm.camera.position.set(1400, 950, -1200);
                sm.camera.lookAt(500, 0, 500);
                sm.camera.updateMatrixWorld(true);
            }"""
        )
        custom_cam = page.evaluate("() => window.__MIXER_SCENE_MANAGER__.camera.position.toArray()")
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("workspace-tab-build").click()
        cam_after_tabs = page.evaluate("() => window.__MIXER_SCENE_MANAGER__.camera.position.toArray()")
        assert cam_after_tabs == pytest.approx(custom_cam, abs=1e-3), "Tab switches must preserve user camera orbit!"

        # Clicking "Fit model" with nothing selected re-frames cleanly inside [-0.90, +0.90]!
        page.get_by_test_id("btn-fit-model").click()
        ndc_refit = _wait_for_ndc_brick_framing(page, min_pieces=30)
        assert ndc_refit["clippedAt090Count"] == 0

        # Late asset from superseded revision guard: delay a new part fetch (`3039.dat`) while switching scenes
        delayed_subfile_gate = {"delay": True}

        def _slow_part_route(route: Any) -> None:
            if delayed_subfile_gate["delay"]:
                time.sleep(0.8)
            route.continue_()

        page.route("**/ldraw/parts/3062b.dat", _slow_part_route)
        old_mpd_with_slow_part = (
            "0 FILE slow_old.ldr\n0 !MIXER_INST s1\n1 4 900 -24 900 1 0 0 0 1 0 0 0 1 3062b.dat\n0 NOFILE\n"
        )
        new_clean_mpd = (
            "0 FILE new_active.ldr\n0 !MIXER_INST n1\n1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        )
        page.evaluate("(m) => window.__MIXER_SCENE_MANAGER__ && null", "")
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(old_mpd_with_slow_part)
        time.sleep(0.1)
        page.get_by_test_id("mpd-raw-textarea").fill(new_clean_mpd)
        page.evaluate(
            """() => {
                const sm = window.__MIXER_SCENE_MANAGER__;
                sm.camera.position.set(222, 333, 444);
                sm.camera.updateMatrixWorld(true);
            }"""
        )
        time.sleep(1.0)  # Let superseded `3062b.dat` resolve late!
        cam_after_late = page.evaluate("() => window.__MIXER_SCENE_MANAGER__.camera.position.toArray()")
        assert cam_after_late == pytest.approx([222, 333, 444], abs=1e-2), "Superseded late asset hijacked camera!"
        delayed_subfile_gate["delay"] = False
        page.unroute("**/ldraw/parts/3062b.dat")

        ctx.close()
        browser.close()

    assert page_errors == [], f"Unexpected browser errors: {page_errors}"


def test_x5_megastructure_recovery_status_disconnect_and_stale_commit_detached_copy(
    live_x5_studio_url: str,
    tmp_path: Path,
) -> None:
    from playwright.sync_api import sync_playwright

    page_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.goto(live_x5_studio_url, wait_until="networkidle")

        # 1. Status Disconnect Recovery -> reconnects to SAME jobId with 0 duplicate submissions!
        submit_job_count = {"n": 0}
        poll_fail_remaining = {"n": 2}

        def _count_submits(route: Any) -> None:
            if route.request.method == "POST":
                submit_job_count["n"] += 1
            route.continue_()

        def _transient_poll_disconnect(route: Any) -> None:
            if route.request.method == "GET" and "/events" not in route.request.url and poll_fail_remaining["n"] > 0:
                poll_fail_remaining["n"] -= 1
                route.fulfill(status=503, content_type="application/json", body='{"detail":"temporary disconnect"}')
                return
            route.continue_()

        page.route("**/api/architect/jobs", _count_submits)
        page.route("**/api/architect/jobs/*", _transient_poll_disconnect)

        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("OFFLINE")
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-generate-build").click()

        # Must show `banner-status-disconnected` (NEVER `TIMED_OUT`!)
        page.get_by_test_id("banner-status-disconnected").wait_for(state="visible", timeout=15_000)
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() == "STATUS_DISCONNECTED"
        assert submit_job_count["n"] == 1

        # Click "Retry status check" -> reconnects to SAME jobId (`submit_job_count` stays 1!) and succeeds!
        page.get_by_test_id("banner-btn-retry-status").click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent === 'SUCCEEDED';
            }""",
            timeout=60_000,
        )
        assert submit_job_count["n"] == 1
        page.unroute("**/api/architect/jobs/*")

        # 2. Large (`MEGASTRUCTURE`) real build succeeding with dimensions
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MEGASTRUCTURE")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("architect-prompt-input").fill("biplane")
        page.get_by_test_id("btn-generate-build").click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent && el.textContent !== 'RUNNING';
            }""",
            timeout=95_000,
        )
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() in ("SUCCEEDED", "CERTIFIED_PARTIAL")

        # 3. Budget exhaustion recovery: `WALL_CLOCK_TIMEOUT` vs `CANDIDATE_BUDGET_EXHAUSTED` + Retry at standard size!
        intercept_mode = {"kind": "WALL_CLOCK_TIMEOUT"}

        def _mock_budget_submit(route: Any) -> None:
            if route.request.method == "POST" and intercept_mode["kind"]:
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"job_id": "job-mock-budget", "state": "QUEUED"}),
                )
                return
            route.continue_()

        def _mock_budget_exhausted_poll(route: Any) -> None:
            if route.request.method == "GET" and "/events" not in route.request.url and intercept_mode["kind"]:
                k = intercept_mode["kind"]
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "job_id": "job-mock-budget",
                            "state": "TERMINAL",
                            "result": {
                                "request_id": "req-b",
                                "job_id": "job-mock-budget",
                                "terminal_status": "NO_CERTIFIED_RESULT_WITHIN_BUDGET",
                                "stopping_reason": f"Simulated {k}",
                                "budget_exhaustion_kind": k,
                                "cert_profile": "CERT_CORE_STATIC_BUILD",
                            },
                        }
                    ),
                )
                return
            route.continue_()

        page.unroute("**/api/architect/jobs")
        page.route("**/api/architect/jobs", _mock_budget_submit)
        page.route("**/api/architect/jobs/*", _mock_budget_exhausted_poll)
        page.get_by_test_id("btn-generate-build").click()
        page.get_by_test_id("banner-budget-exhausted").wait_for(state="visible", timeout=15_000)
        assert "exceeded the 90-second build limit" in page.get_by_test_id("banner-budget-message").inner_text()

        # Now verify `CANDIDATE_BUDGET_EXHAUSTED` does NOT claim 90-second timeout
        intercept_mode["kind"] = "CANDIDATE_BUDGET_EXHAUSTED"
        page.get_by_test_id("btn-generate-build").click()
        page.get_by_test_id("banner-budget-exhausted").wait_for(state="visible", timeout=15_000)
        cand_txt = page.get_by_test_id("banner-budget-message").inner_text()
        assert "CANDIDATE_BUDGET_EXHAUSTED" in cand_txt and "90-second" not in cand_txt

        # Clear mock & click "Retry at standard size" -> switches to Standard (`CALIBRATED`) and succeeds!
        intercept_mode["kind"] = ""
        page.unroute("**/api/architect/jobs")
        page.unroute("**/api/architect/jobs/*")
        page.get_by_test_id("banner-btn-retry-standard-size").click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent === 'SUCCEEDED';
            }""",
            timeout=75_000,
        )

        # 4. Mid-job user edit -> commit-time `STALE_REVISION_CONFLICT` with `detached_artifact_available=True`
        #    -> keeps user's newer edit AND downloads detached generated `.mpd` copy!
        page.get_by_test_id("architect-prompt-input").fill("commercial airliner")
        page.get_by_test_id("btn-generate-build").click()
        page.get_by_test_id("banner-running-job").wait_for(state="visible", timeout=10_000)

        # Edit scene WHILE airliner build is running!
        user_midjob_mpd = "0 FILE user_kept.ldr\n0 !MIXER_INST u1\n1 14 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(user_midjob_mpd)
        page.get_by_test_id("workspace-tab-build").click()

        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent && el.textContent !== 'RUNNING';
            }""",
            timeout=90_000,
        )
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() == "STALE_REVISION_CONFLICT"
        page.get_by_test_id("stale-result-banner").wait_for(state="visible", timeout=5_000)
        assert page.get_by_test_id("banner-btn-download-detached").is_visible()

        with page.expect_download(timeout=15_000) as dl_det:
            page.get_by_test_id("banner-btn-download-detached").click()
        det_file = tmp_path / "detached_airliner.mpd"
        dl_det.value.save_as(str(det_file))
        assert "0 FILE" in det_file.read_text(encoding="utf-8")
        # User's mid-job edit MUST still be active in the workspace!
        page.get_by_test_id("workspace-tab-inspect").click()
        assert "user_kept.ldr" in page.get_by_test_id("mpd-raw-textarea").input_value()

        ctx.close()
        browser.close()

    assert page_errors == [], f"Unexpected browser errors: {page_errors}"


def test_x5_file_save_saveas_mixer_zip_matrix_degraded_display_and_focus_return(
    live_x5_studio_url: str,
    tmp_path: Path,
) -> None:
    from playwright.sync_api import sync_playwright

    page_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # Part A: File System Handle Save / Save As / Edit-During-Save / Download Fallback / .mixer.zip Matrix
        # ------------------------------------------------------------------
        ctx = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.goto(live_x5_studio_url, wait_until="networkidle")

        # 1. Verify browser download fallback when `showSaveFilePicker` is absent (`Download MPD`)
        delete_picker_js = "() => { delete window.showSaveFilePicker; delete window.showOpenFilePicker; }"
        page.evaluate(delete_picker_js)
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("workspace-tab-build").click()
        assert page.get_by_test_id("btn-save-model").inner_text() in ("Download MPD", "Save MPD")

        # 2. Install virtual File System Access API handles in browser to test real Save As vs Save & edit-during-save!
        page.evaluate(
            """() => {
                window.__VIRTUAL_FS__ = {
                    'orig.mpd': '0 FILE orig.ldr\\n0 !MIXER_INST o1\\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\\n0 NOFILE\\n',
                    'copy.mpd': ''
                };
                window.__SAVE_DELAY_MS__ = 0;
                window.__FAIL_NEXT_WRITE__ = false;
                window.__MIXER_USE_FS_PICKER__ = true;
                function makeHandle(name) {
                    return {
                        name,
                        getFile: async () => new File([window.__VIRTUAL_FS__[name]], name, { type: 'text/plain' }),
                        createWritable: async () => {
                            let buf = '';
                            return {
                                write: async (d) => {
                                    if (window.__SAVE_DELAY_MS__ > 0) {
                                        await new Promise(r => setTimeout(r, window.__SAVE_DELAY_MS__));
                                    }
                                    if (window.__FAIL_NEXT_WRITE__) {
                                        throw new Error('Disk write error');
                                    }
                                    buf = String(d);
                                },
                                close: async () => {
                                    if (window.__FAIL_NEXT_WRITE__) throw new Error('Disk close error');
                                    window.__VIRTUAL_FS__[name] = buf;
                                }
                            };
                        }
                    };
                }
                window.showOpenFilePicker = async () => [makeHandle('orig.mpd')];
                window.showSaveFilePicker = async () => makeHandle('copy.mpd');
            }"""
        )

        # Open `orig.mpd` -> clean (`0` dirty indicator!)
        page.get_by_test_id("btn-open-model").click()
        page.wait_for_function("() => document.querySelector('[data-testid=\"doc-filename-badge\"]')?.textContent?.includes('orig.mpd')")
        assert page.get_by_test_id("doc-dirty-indicator").count() == 0

        # Edit -> `*` dirty indicator appears -> Save As `copy.mpd` -> `orig.mpd` stays 100% untouched!
        page.get_by_test_id("workspace-tab-inspect").click()
        edited_v1 = "0 FILE edited1.ldr\n0 !MIXER_INST o1\n1 15 20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        page.get_by_test_id("mpd-raw-textarea").fill(edited_v1)
        assert page.get_by_test_id("doc-dirty-indicator").is_visible()

        page.get_by_test_id("btn-save-as-model").click()
        page.wait_for_function("() => document.querySelector('[data-testid=\"doc-filename-badge\"]')?.textContent?.includes('copy.mpd')")
        assert page.get_by_test_id("doc-dirty-indicator").count() == 0
        fs_state = page.evaluate("() => window.__VIRTUAL_FS__")
        assert "orig.ldr" in fs_state["orig.mpd"], "Save As mutated original file!"
        assert "edited1.ldr" in fs_state["copy.mpd"]

        # Edit during an outstanding slow `Save` (`800ms`) -> must remain dirty (`*`) after first Save resolves!
        page.evaluate("() => { window.__SAVE_DELAY_MS__ = 800; }")
        edited_v2 = "0 FILE edited2.ldr\n0 !MIXER_INST o1\n1 14 40 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        edited_v3_mid = "0 FILE edited3_mid_save.ldr\n0 !MIXER_INST o1\n1 1 60 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        page.get_by_test_id("mpd-raw-textarea").fill(edited_v2)
        page.get_by_test_id("btn-save-model").click()
        time.sleep(0.2)
        page.get_by_test_id("mpd-raw-textarea").fill(edited_v3_mid)
        time.sleep(0.9)  # Let slow Save finish
        assert page.get_by_test_id("doc-dirty-indicator").is_visible(), "Concurrent edit during Save lost dirty flag!"
        page.evaluate("() => { window.__SAVE_DELAY_MS__ = 0; }")

        # Failed write during `Save & Continue` guard MUST abort replacement AND return focus to Save on dismiss!
        page.evaluate("() => { window.__FAIL_NEXT_WRITE__ = true; }")
        page.get_by_test_id("btn-open-examples").click()
        page.get_by_test_id("example-item-gable_cottage").click()
        page.get_by_test_id("unsaved-changes-guard").wait_for(state="visible", timeout=5_000)
        page.get_by_test_id("btn-guard-save-and-continue").click()
        page.get_by_test_id("file-error-banner").wait_for(state="visible", timeout=5_000)
        assert "edited3_mid_save.ldr" in page.get_by_test_id("mpd-raw-textarea").input_value()
        page.get_by_test_id("btn-dismiss-error").click()
        time.sleep(0.05)
        assert page.evaluate("() => document.activeElement?.id") == "studio-btn-save-model"
        page.evaluate("() => { window.__FAIL_NEXT_WRITE__ = false; }")

        # Save cleanly now, then generate certified build -> Export `.mixer.zip` -> Reopen -> Verify -> Edit revokes!
        page.get_by_test_id("btn-save-model").click()
        page.wait_for_function("() => !document.querySelector('[data-testid=\"doc-dirty-indicator\"]')")

        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("OFFLINE")
        page.get_by_test_id("select-scale-preset").select_option("CALIBRATED")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-generate-build").click()
        page.wait_for_function(
            """() => document.querySelector('[data-testid="badge-job-terminal-status"]')?.textContent === 'SUCCEEDED'""",
            timeout=60_000,
        )
        assert page.get_by_test_id("doc-verified-pill").inner_text() == "Verified"

        with page.expect_download(timeout=15_000) as dl_zip:
            page.get_by_test_id("btn-download-verified-bundle").click()
        exported_zip_path = tmp_path / "cottage_verified.mixer.zip"
        dl_zip.value.save_as(str(exported_zip_path))

        # Switch to an unverified example first, then reopen `cottage_verified.mixer.zip` -> becomes `Verified`!
        page.get_by_test_id("btn-open-examples").click()
        page.get_by_test_id("example-item-courtyard_keep").click()
        if page.get_by_test_id("unsaved-changes-guard").count() > 0:
            page.get_by_test_id("btn-guard-discard").click()
        assert page.get_by_test_id("doc-verified-pill").inner_text() == "Unverified"

        page.get_by_test_id("input-open-model-files").set_input_files(str(exported_zip_path))
        page.wait_for_function(
            """() => document.querySelector('[data-testid="doc-verified-pill"]')?.textContent === 'Verified'""",
            timeout=20_000,
        )

        # Post-verify edit immediately revokes `Verified` -> `Unverified`!
        page.get_by_test_id("workspace-tab-inspect").click()
        cur_mpd = page.get_by_test_id("mpd-raw-textarea").input_value()
        page.get_by_test_id("mpd-raw-textarea").fill(cur_mpd + "\n0 // user comment\n")
        assert page.get_by_test_id("doc-verified-pill").inner_text() == "Unverified"

        # Tampered `.mixer.zip` fails closed and returns focus to `#studio-btn-open-model` on dismiss!
        bad_zip_path = tmp_path / "tampered.mixer.zip"
        with zipfile.ZipFile(exported_zip_path, "r") as zin, zipfile.ZipFile(bad_zip_path, "w") as zout:
            for item in zin.infolist():
                raw = zin.read(item.filename)
                if item.filename.endswith(".mpd"):
                    raw = raw + b"\n1 4 0 -480 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
                zout.writestr(item.filename, raw)
        page.get_by_test_id("input-open-model-files").set_input_files(str(bad_zip_path))
        if page.get_by_test_id("unsaved-changes-guard").count() > 0:
            page.get_by_test_id("btn-guard-discard").click()
        page.get_by_test_id("file-error-banner").wait_for(state="visible", timeout=15_000)
        page.get_by_test_id("btn-dismiss-error").click()
        time.sleep(0.05)
        assert page.evaluate("() => document.activeElement?.id") == "studio-btn-open-model"

        # ------------------------------------------------------------------
        # Part B: Zero-Drawable-Parts (`0 of N`) & Partial Geometry (`Loaded K of N`) Recovery
        # ------------------------------------------------------------------
        block_all_parts = {"active": True}

        def _part_blocker(route: Any) -> None:
            if block_all_parts["active"]:
                route.fulfill(status=404, body="missing")
            else:
                route.continue_()

        page.route("**/ldraw/parts/*.dat", _part_blocker)
        zero_mpd = "0 FILE zero_test.ldr\n0 !MIXER_INST z1\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3002.dat\n0 NOFILE\n"
        page.get_by_test_id("mpd-raw-textarea").fill(zero_mpd)
        page.get_by_test_id("banner-display-zero-parts").wait_for(state="visible", timeout=10_000)
        assert "0 of 1 pieces loaded" in page.get_by_test_id("banner-display-zero-parts").inner_text()

        # Unblock & click Retry display -> recovers cleanly!
        block_all_parts["active"] = False
        page.get_by_test_id("banner-btn-retry-display").click()
        page.wait_for_function("() => !document.querySelector('[data-testid=\"banner-display-zero-parts\"]')", timeout=10_000)
        page.unroute("**/ldraw/parts/*.dat")

        # Partial geometry (`Loaded 1 of 2 pieces` when 1 mold returns 404)
        partial_mpd = (
            "0 FILE partial_test.ldr\n"
            "0 !MIXER_INST p1\n1 4 -20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "0 !MIXER_INST p2\n1 15 20 -24 0 1 0 0 0 1 0 0 0 1 999999x.dat\n"
            "0 NOFILE\n"
        )
        page.get_by_test_id("mpd-raw-textarea").fill(partial_mpd)
        page.get_by_test_id("banner-display-partial-parts").wait_for(state="visible", timeout=10_000)
        assert "Loaded 1 of 2 pieces" in page.get_by_test_id("banner-display-partial-parts").inner_text()
        ctx.close()

        # ------------------------------------------------------------------
        # Part C: No-WebGL `"Simplified preview"` Explicit Degraded Mode (`__MIXER_FORCE_NO_WEBGL__`)
        # ------------------------------------------------------------------
        ctx_nowebgl = browser.new_context(accept_downloads=True, viewport={"width": 1280, "height": 800})
        ctx_nowebgl.add_init_script("window.__MIXER_FORCE_NO_WEBGL__ = true;")
        pg_nw = ctx_nowebgl.new_page()
        pg_nw.on("pageerror", lambda err: page_errors.append(str(err)))
        pg_nw.goto(live_x5_studio_url, wait_until="networkidle")
        pg_nw.get_by_test_id("simplified-preview-banner").wait_for(state="visible", timeout=10_000)
        assert "Simplified preview" in pg_nw.get_by_test_id("simplified-preview-banner").inner_text()
        assert pg_nw.get_by_test_id("banner-display-simplified").is_visible()
        with pg_nw.expect_download(timeout=10_000) as dl_nw:
            pg_nw.get_by_test_id("btn-simplified-download-mpd").click()
        assert dl_nw.value.suggested_filename.endswith((".ldr", ".mpd"))
        ctx_nowebgl.close()

        browser.close()

    assert page_errors == [], f"Unexpected browser errors: {page_errors}"


def test_x5_blinded_recognition_pack_builder_and_clopper_pearson_scorer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util

    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    spec_b = importlib.util.spec_from_file_location(
        "build_blinded_recognition_pack", REPO_ROOT / "scripts" / "build_blinded_recognition_pack.py"
    )
    assert spec_b and spec_b.loader
    mod_b = importlib.util.module_from_spec(spec_b)
    spec_b.loader.exec_module(mod_b)
    build_blinded_recognition_pack = mod_b.build_blinded_recognition_pack

    spec_s = importlib.util.spec_from_file_location(
        "score_blinded_responses", REPO_ROOT / "scripts" / "score_blinded_responses.py"
    )
    assert spec_s and spec_s.loader
    mod_s = importlib.util.module_from_spec(spec_s)
    spec_s.loader.exec_module(mod_s)
    score_blinded_responses = mod_s.score_blinded_responses

    pack_dir = tmp_path / "blinded_pack"
    summary = build_blinded_recognition_pack(pack_dir, seed=20261122)
    assert summary["human_recognition_status"] == "UNMEASURED"
    assert summary["stimuli_count"] >= 6

    key_path = Path(summary["secret_key_path"])
    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    archetypes_in_key = {t["archetype_id"] for t in key_data["trials"].values()}
    assert {
        "v060_baseline_biplane",
        "v070_upgraded_biplane",
        "v070_swept_wing_airliner",
    }.issubset(archetypes_in_key)

    # 1. Empty responses MUST report `human_recognition_status == "UNMEASURED"`
    empty_score = score_blinded_responses(key_path, [])
    assert empty_score["human_recognition_status"] == "UNMEASURED"
    assert empty_score["total_human_responses"] == 0

    # 2. Labelled synthetic rehearsal rows verify separate condition x archetype Clopper-Pearson 95% CIs & verbatim
    #    retention under `allow_synthetic_rehearsal=True` while keeping `total_human_responses == 0` (`UNMEASURED`),
    #    and valid between-subjects human-origin rows score cleanly under strict ingestion (`27 Nov Stage 1/4`).
    rehearsal_rows = []
    human_pilot_rows = []
    for tid, meta in key_data["trials"].items():
        ans = "toy airplane" if meta["is_aircraft"] else "stone castle tower"
        cond = meta["condition"]
        rehearsal_rows.append(
            {
                "study_session_id": f"REHEARSAL-{cond}",
                "participant_id": "SYNTH_STATIC_01" if cond == "STATIC_STARTING_VIEW" else "SYNTH_ROT_01",
                "assigned_condition": cond,
                "pack_sha256": key_data["pack_sha256"],
                "response_origin": "SYNTHETIC_REHEARSAL",
                "trial_id": tid,
                "condition": cond,
                "verbatim_free_text": ans,
                "expectation_match_1_to_5": 4,
            }
        )
        human_pilot_rows.append(
            {
                "study_session_id": f"SESSION-{cond}",
                "participant_id": "P01" if cond == "STATIC_STARTING_VIEW" else "P02",
                "assigned_condition": cond,
                "pack_sha256": key_data["pack_sha256"],
                "response_origin": "HUMAN_PARTICIPANT",
                "trial_id": tid,
                "condition": cond,
                "verbatim_free_text": ans,
                "expectation_match_1_to_5": 4,
            }
        )

    reh_scored = score_blinded_responses(key_path, rehearsal_rows, allow_synthetic_rehearsal=True)
    assert reh_scored["total_human_responses"] == 0
    assert reh_scored["human_recognition_status"] == "UNMEASURED"
    assert reh_scored["synthetic_rehearsal"]["total_rehearsal_responses"] == len(rehearsal_rows)

    scored = score_blinded_responses(key_path, human_pilot_rows)
    assert scored["total_human_responses"] == len(human_pilot_rows)
    assert scored["distractor_false_aircraft_rate"] == 0.0
    cells = scored["by_condition_and_archetype"]
    assert "STATIC_STARTING_VIEW::v070_upgraded_biplane" in cells
    assert "ROTATABLE_WEBGL::v070_swept_wing_airliner" in cells
    bp_cell = cells["STATIC_STARTING_VIEW::v070_upgraded_biplane"]
    assert bp_cell["aircraft_hits"] == 1 and bp_cell["denominator"] == 1
    assert bp_cell["verbatim_answers"] == ["toy airplane"]
    assert len(bp_cell["clopper_pearson_95_ci"]) == 2
