"""
Gate Y4 — Instance-Exact Drawable Accounting, `SceneManager.onAfterRender` Pixel Confirmation,
Camera Ownership While Loading & Four-Clock Separation (`Phase Y4`, `ARCH-04`, `App. A Y4`).

Verifies in a real Chromium WebGL browser against the live Studio server:
  1. Unheld localhost `firstDrawableFrameMs < 1000 ms` performance check.
  2. Partly reused scene (`R = 2` bricks) + fast new brick (`1×`) + shared delayed mold (`2×` `3039.dat`)
     + unavailable `404` mold (`1×` `999999z.dat`) (`Y = 6`):
     - While `3039.dat` is held: asserts `drawableInstances == 3 == Y - 3`, `failedInstances == 1`,
       `missingPartIds == ["999999z.dat"]`, `"First pieces visible"` status active, AND real
       non-background brick pixels rendered on the WebGL canvas screenshot BEFORE releasing `3039.dat`!
     - Verifies `stalledPartIds == ["3039.dat"]` once held `>= 1.5s`.
  3. Camera ownership while loading: user orbits (and tests Fit model) while `3039.dat` is held ->
     releases `3039.dat` -> asserts `drawableInstances == 5 == Y - 1` (`+2` from shared `3039.dat`)
     and camera position/target remain bit-exact (`0` post-load camera hijack!).
  4. Mid-retry revision switch (`0` stale status/timer mutations) & distinct recovery actions across
     all 4 clocks (`.dat` `404`, `/sync` delay, job poll `503`, and `WALL_CLOCK_TIMEOUT`).
"""

from __future__ import annotations

import io
import socket
import threading
import time
from pathlib import Path
from typing import Generator, Tuple

from PIL import Image
import pytest
import uvicorn

from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_studio_server.app import create_studio_server_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _count_non_background_brick_pixels(png_bytes: bytes) -> int:
    """
    Count distinctly colored brick pixels (bright red `#c91a09` / yellow `#f2cd37` / white `#ffffff` shaded faces)
    excluding the `#0f172a` (`15, 23, 42`) dark slate background and neutral gray grid lines (`R ≈ G ≈ B`).
    """
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = img.size
    px = img.load()
    brick_px = 0
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            # Exclude dark slate background (#0f172a +/- antialiasing)
            if abs(r - 15) <= 18 and abs(g - 23) <= 18 and abs(b - 42) <= 22:
                continue
            # Exclude neutral desaturated grid lines where channels are nearly equal and dark/mid
            chroma = max(r, g, b) - min(r, g, b)
            if chroma >= 35 or max(r, g, b) >= 185:
                brick_px += 1
    return brick_px


@pytest.fixture()
def live_y4_studio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, official_ldraw_dir: Path
) -> Generator[Tuple[str, ArchitectJobCoordinator], None, None]:
    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None, "Expected official LDraw library directory on host"
    monkeypatch.setenv("LDRAW_DIR", str(ldraw_dir))
    data_dir = tmp_path / "y4_server_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("MIXER_DATA_DIR", str(data_dir))

    coord = ArchitectJobCoordinator(jobs_dir=data_dir / "jobs")
    app = create_studio_server_app(coordinator=coord)
    port = _find_free_port()
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(cfg)
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    import urllib.request

    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.1)
    else:
        srv.should_exit = True
        pytest.fail("Y4 Studio server did not start within 10s")

    try:
        yield base_url, coord
    finally:
        srv.should_exit = True
        th.join(timeout=5.0)


def test_y4_progressive_framing_camera_ownership_and_four_clock_separation(
    live_y4_studio: Tuple[str, ArchitectJobCoordinator],
) -> None:
    from playwright.sync_api import sync_playwright

    studio_url, _coord = live_y4_studio
    page_errors: list[str] = []

    base_2_mpd = (
        "0 FILE base_two.ldr\n"
        "0 !MIXER_INST inst_reuse_1\n"
        "1 4 -20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 !MIXER_INST inst_reuse_2\n"
        "1 14 20 -24 0 1 0 0 0 1 0 0 0 1 3003.dat\n"
        "0 NOFILE\n"
    )

    # Y = 6 pieces: 2 reused (3001.dat, 3003.dat) + 1 fast new (3002.dat) + 2 shared held (3039.dat) + 1 404 (999999z.dat)
    mixed_6_mpd = (
        "0 FILE mixed_six.ldr\n"
        "0 !MIXER_INST inst_reuse_1\n"
        "1 4 -20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 !MIXER_INST inst_reuse_2\n"
        "1 14 20 -24 0 1 0 0 0 1 0 0 0 1 3003.dat\n"
        "0 !MIXER_INST inst_fast_new\n"
        "1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3002.dat\n"
        "0 !MIXER_INST inst_slope_a\n"
        "1 14 -60 -48 0 1 0 0 0 1 0 0 0 1 3039.dat\n"
        "0 !MIXER_INST inst_slope_b\n"
        "1 14 60 -48 0 1 0 0 0 1 0 0 0 1 3039.dat\n"
        "0 !MIXER_INST inst_missing_z\n"
        "1 1 0 -72 0 1 0 0 0 1 0 0 0 1 999999z.dat\n"
        "0 NOFILE\n"
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.goto(studio_url, wait_until="networkidle")

        # ------------------------------------------------------------------
        # 1. Separate Unheld Localhost Performance Check (`firstDrawableFrameMs < 1000 ms`)
        # ------------------------------------------------------------------
        page.wait_for_function(
            "() => window.__MIXER_VIEWPORT_DIAGNOSTICS__?.statusPhase === 'LOADED_COMPLETE'",
            timeout=10_000,
        )
        unheld_diag = page.evaluate("() => window.__MIXER_VIEWPORT_DIAGNOSTICS__")
        assert unheld_diag["drawableInstances"] == 5
        assert unheld_diag["expectedInstances"] == 5
        assert unheld_diag["firstDrawableFrameMs"] is not None
        assert float(unheld_diag["firstDrawableFrameMs"]) < 1000.0, (
            f"Expected localhost firstDrawableFrameMs < 1000ms, got {unheld_diag['firstDrawableFrameMs']}"
        )
        assert page.get_by_test_id("viewport-load-status-pill").inner_text() == "Loaded 5 of 5"
        assert page.get_by_test_id("btn-fit-model").is_visible()
        assert page.get_by_test_id("btn-viewport-retry-display").is_visible()
        assert page.get_by_test_id("btn-viewport-save-mpd").is_visible()

        # ------------------------------------------------------------------
        # 2. Seed R=2 Reused Base Scene (`3001.dat` + `3003.dat`), Clear 3039.dat From PartGeometryLoader Cache,
        #    and Hold `3039.dat` Behind an Explicit Browser Promise Gate!
        # ------------------------------------------------------------------
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(base_2_mpd)
        page.wait_for_function(
            "() => window.__MIXER_VIEWPORT_DIAGNOSTICS__?.expectedInstances === 2 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.drawableInstances === 2",
            timeout=10_000,
        )
        # Evict only `3039.dat` from PartGeometryLoader's cache (and THREE.Cache) while keeping `inst_reuse_1` & `inst_reuse_2` live in SceneManager!
        page.evaluate(
            """() => {
              const sm = window.__MIXER_SCENE_MANAGER__;
              if (sm && typeof sm.evictPartFromGeometryCache === 'function') {
                sm.evictPartFromGeometryCache('3039.dat');
              }
              const origFetch = window.fetch.bind(window);
              window.__origFetchY4 = origFetch;
              window.__held3039Entered = 0;
              let release3039 = null;
              let gate3039 = new Promise((resolve) => { release3039 = resolve; });
              window.__arm3039Gate = () => {
                window.__held3039Entered = 0;
                gate3039 = new Promise((resolve) => { release3039 = resolve; });
              };
              window.__release3039Gate = () => {
                if (release3039) release3039();
              };
              window.__hold3039Active = true;
              window.fetch = async (input, init) => {
                const url = typeof input === 'string'
                  ? input
                  : (input instanceof URL ? input.toString() : input.url);
                if (window.__hold3039Active && url.toLowerCase().includes('3039.dat')) {
                  window.__held3039Entered += 1;
                  await gate3039;
                }
                return origFetch(input, init);
              };
            }"""
        )

        # Load Y=6 scene: 2 reused + 1 fast new (3002.dat) + 2 shared held (3039.dat) + 1 404 (999999z.dat)
        page.get_by_test_id("mpd-raw-textarea").fill(mixed_6_mpd)
        page.wait_for_function(
            "() => window.__held3039Entered >= 1 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.expectedInstances === 6 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.drawableInstances === 3 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.failedInstances === 1 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.firstDrawableFrameRendered === true",
            timeout=10_000,
        )

        held_diag = page.evaluate("() => window.__MIXER_VIEWPORT_DIAGNOSTICS__")
        assert held_diag["reusedDrawableInstances"] == 2
        assert held_diag["newlyDrawableInstances"] == 1
        assert held_diag["drawableInstances"] == 3  # Y - 3 == 6 - 3 == 3!
        assert held_diag["failedInstances"] == 1
        assert held_diag["missingPartIds"] == ["999999z.dat"]
        assert held_diag["inFlightInstances"] == 2
        assert held_diag["inFlightPartIds"] == ["3039.dat"]
        assert "First pieces visible — loaded 3 of 6" in page.get_by_test_id("viewport-load-status-pill").inner_text()

        # Verify real non-background brick pixels on the WebGL canvas screenshot BEFORE releasing 3039.dat!
        canvas_loc = page.locator(".viewport-canvas-mount canvas")
        canvas_png = canvas_loc.screenshot()
        brick_pixels = _count_non_background_brick_pixels(canvas_png)
        assert brick_pixels >= 200, (
            f"Expected >= 200 real non-background brick pixels on WebGL canvas while 3039.dat is held, got {brick_pixels}"
        )

        # Wait past 1.5s stall timer while 3039.dat remains held -> stalledPartIds & STALLED_PARTIAL clock surface in Inspect!
        page.wait_for_function(
            "() => (window.__MIXER_VIEWPORT_DIAGNOSTICS__?.stalledPartIds || []).includes('3039.dat')",
            timeout=4_000,
        )
        assert page.get_by_test_id("clock-state-viewport-asset").inner_text() == "STALLED_PARTIAL"
        assert page.get_by_test_id("diag-clock-missing-part-ids").inner_text() == "999999z.dat"
        assert page.get_by_test_id("diag-clock-stalled-part-ids").inner_text() == "3039.dat"

        # ------------------------------------------------------------------
        # 3. Camera Ownership While Loading: Orbit While `3039.dat` Is Held -> Release -> 0 Camera Snap!
        # ------------------------------------------------------------------
        box = canvas_loc.bounding_box()
        assert box is not None
        cx = box["x"] + box["width"] * 0.5
        cy = box["y"] + box["height"] * 0.5
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 120, cy + 55, steps=8)
        page.mouse.up()
        # Allow OrbitControls damping inertia (`dampingFactor = 0.2`, `EPS = 1e-6`) to reach exact zero delta
        page.wait_for_function(
            """() => {
              const sm = window.__MIXER_SCENE_MANAGER__;
              if (!sm) return false;
              for (let i = 0; i < 40; i++) {
                sm.controls.update();
              }
              const a = [sm.camera.position.x, sm.camera.position.y, sm.camera.position.z];
              sm.controls.update();
              const b = [sm.camera.position.x, sm.camera.position.y, sm.camera.position.z];
              return a[0] === b[0] && a[1] === b[1] && a[2] === b[2];
            }""",
            timeout=3_000,
        )

        user_cam_pose = page.evaluate(
            """() => {
              const sm = window.__MIXER_SCENE_MANAGER__;
              return {
                touched: window.__MIXER_VIEWPORT_DIAGNOSTICS__?.cameraTouchedByUser,
                pos: [sm.camera.position.x, sm.camera.position.y, sm.camera.position.z],
                target: [sm.controls.target.x, sm.controls.target.y, sm.controls.target.z],
              };
            }"""
        )
        assert user_cam_pose["touched"] is True

        # Release `3039.dat` -> shared geometry promise resolves BOTH slope instances (+2 -> drawableInstances == 5 == Y - 1)!
        page.evaluate("() => { window.__hold3039Active = false; window.__release3039Gate(); }")
        page.wait_for_function(
            "() => window.__MIXER_VIEWPORT_DIAGNOSTICS__?.inFlightInstances === 0 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.drawableInstances === 5",
            timeout=10_000,
        )
        after_release_pose = page.evaluate(
            """() => {
              const sm = window.__MIXER_SCENE_MANAGER__;
              return {
                diag: window.__MIXER_VIEWPORT_DIAGNOSTICS__,
                pos: [sm.camera.position.x, sm.camera.position.y, sm.camera.position.z],
                target: [sm.controls.target.x, sm.controls.target.y, sm.controls.target.z],
              };
            }"""
        )
        assert after_release_pose["diag"]["newlyDrawableInstances"] == 3
        assert after_release_pose["diag"]["drawableInstances"] == 5
        assert after_release_pose["diag"]["failedInstances"] == 1
        assert after_release_pose["diag"]["missingPartIds"] == ["999999z.dat"]
        assert after_release_pose["diag"]["stalledPartIds"] == []
        assert page.get_by_test_id("viewport-load-status-pill").inner_text() == "Loaded 5 of 6"
        assert after_release_pose["pos"] == user_cam_pose["pos"], "Late .dat completion hijacked user camera position!"
        assert after_release_pose["target"] == user_cam_pose["target"], "Late .dat completion hijacked user camera target!"

        # ------------------------------------------------------------------
        # 4. Mid-Retry Revision Switch (`0` Stale Timer/Status Mutations) & Four-Clock Separation
        # ------------------------------------------------------------------
        page.evaluate("() => { window.__arm3039Gate(); window.__hold3039Active = true; }")
        page.get_by_test_id("btn-viewport-retry-display").click()
        page.wait_for_function("() => window.__held3039Entered >= 1", timeout=5_000)

        # Immediately switch to clean 2-brick revision BEFORE retry's 1.5s stall timer or 3039.dat resolves!
        page.get_by_test_id("mpd-raw-textarea").fill(base_2_mpd)
        page.wait_for_function(
            "() => window.__MIXER_VIEWPORT_DIAGNOSTICS__?.expectedInstances === 2 && "
            "window.__MIXER_VIEWPORT_DIAGNOSTICS__?.drawableInstances === 2",
            timeout=5_000,
        )
        # Wait past the old epoch's 1.5s stall window AND then release old 3039.dat -> 0 stale mutations!
        page.wait_for_timeout(1650)
        page.evaluate("() => { window.__hold3039Active = false; window.__release3039Gate(); }")
        page.wait_for_timeout(150)

        clean_diag = page.evaluate("() => window.__MIXER_VIEWPORT_DIAGNOSTICS__")
        assert clean_diag["expectedInstances"] == 2
        assert clean_diag["drawableInstances"] == 2
        assert clean_diag["stalledPartIds"] == []
        assert page.get_by_test_id("viewport-load-status-pill").inner_text() == "Loaded 2 of 2"
        assert page.get_by_test_id("clock-state-viewport-asset").inner_text() == "LOADED_COMPLETE"

        # Four-Clock Separation Check A: Delayed `/sync` (`> 1.2s`) turns sessionSyncClock -> DELAYED without touching viewportAssetClock!
        page.evaluate(
            """() => {
              const origFetch = window.__origFetchY4;
              window.__releaseDelayedSync = null;
              const syncGate = new Promise((resolve) => { window.__releaseDelayedSync = resolve; });
              window.fetch = async (input, init) => {
                const url = typeof input === 'string'
                  ? input
                  : (input instanceof URL ? input.toString() : input.url);
                if (url.includes('/api/session/') && url.endsWith('/sync')) {
                  await syncGate;
                }
                return origFetch(input, init);
              };
            }"""
        )
        edited_2_mpd = base_2_mpd.replace("20 -24 0", "40 -24 0")
        page.get_by_test_id("mpd-raw-textarea").fill(edited_2_mpd)
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"clock-state-session-sync\"]')?.textContent === 'DELAYED'",
            timeout=4_000,
        )
        assert page.get_by_test_id("clock-state-viewport-asset").inner_text() == "LOADED_COMPLETE"
        assert page.get_by_test_id("clock-state-worker-build").inner_text() == "IDLE"
        page.evaluate("() => { window.fetch = window.__origFetchY4; window.__releaseDelayedSync(); }")
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"clock-state-session-sync\"]')?.textContent === 'SYNCED'",
            timeout=5_000,
        )

        # Four-Clock Separation Check B: Job Poll HTTP 503 -> jobStatusPollClock=DISCONNECTED, workerBuildClock=RUNNING (not WALL_CLOCK_TIMEOUT), Retry status check recovers!
        page.evaluate(
            """() => {
              const origFetch = window.__origFetchY4;
              window.__failJobPoll503 = true;
              window.fetch = async (input, init) => {
                const url = typeof input === 'string'
                  ? input
                  : (input instanceof URL ? input.toString() : input.url);
                const method = (init && init.method) ? init.method.toUpperCase() : 'GET';
                if (window.__failJobPoll503 && method === 'GET' && /\\/api\\/architect\\/jobs\\/[^/]+$/.test(url)) {
                  return new Response(JSON.stringify({ detail: 'Simulated poll 503' }), {
                    status: 503,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                return origFetch(input, init);
              };
            }"""
        )
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("OFFLINE")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("small stone cottage")
        page.get_by_test_id("btn-generate-build").click()

        page.get_by_test_id("banner-status-disconnected").wait_for(state="visible", timeout=10_000)
        page.get_by_test_id("workspace-tab-inspect").click()
        assert page.get_by_test_id("clock-state-job-status-poll").inner_text() == "DISCONNECTED"
        assert page.get_by_test_id("clock-state-worker-build").inner_text() == "RUNNING"

        # Restore polling & click Retry status check -> reconnects to SAME job and completes SUCCEEDED!
        page.evaluate("() => { window.__failJobPoll503 = false; window.fetch = window.__origFetchY4; }")
        page.get_by_test_id("banner-btn-retry-status").click()
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"clock-state-worker-build\"]')?.textContent === 'SUCCEEDED'",
            timeout=30_000,
        )
        assert page.get_by_test_id("clock-state-job-status-poll").inner_text() == "COMPLETE"
        # Wait for the post-build cottage `/sync` and `.dat` asset loads to settle before starting Check C
        page.wait_for_function(
            "() => document.querySelector('[data-testid=\"clock-state-session-sync\"]')?.textContent === 'SYNCED' && "
            "(window.__MIXER_VIEWPORT_DIAGNOSTICS__?.inFlightInstances ?? 0) === 0",
            timeout=20_000,
        )

        # Four-Clock Separation Check C: WALL_CLOCK_TIMEOUT surfaces Retry at standard size (`banner-btn-retry-standard-size`)!
        page.evaluate(
            """() => {
              const origFetch = window.__origFetchY4;
              window.fetch = async (input, init) => {
                const url = typeof input === 'string'
                  ? input
                  : (input instanceof URL ? input.toString() : input.url);
                const method = (init && init.method) ? init.method.toUpperCase() : 'GET';
                if (method === 'POST' && url.endsWith('/api/architect/jobs')) {
                  return new Response(JSON.stringify({ job_id: 'job-sim-timeout' }), {
                    status: 202,
                    headers: { 'Content-Type': 'application/json' },
                  });
                }
                if (method === 'GET' && url.endsWith('/api/architect/jobs/job-sim-timeout')) {
                  return new Response(
                    JSON.stringify({
                      job_id: 'job-sim-timeout',
                      state: 'TERMINAL',
                      result: {
                        terminal_status: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
                        budget_exhaustion_kind: 'WALL_CLOCK_TIMEOUT',
                        stopping_reason: 'Exceeded 90s wall-clock budget.',
                        dat_alignment_status: 'UNCHECKED',
                        physical_validation_status: 'UNKNOWN',
                      },
                    }),
                    { status: 200, headers: { 'Content-Type': 'application/json' } }
                  );
                }
                return origFetch(input, init);
              };
            }"""
        )
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("btn-generate-build").click()
        page.get_by_test_id("banner-budget-exhausted").wait_for(state="visible", timeout=20_000)
        assert page.get_by_test_id("banner-btn-retry-standard-size").is_visible()
        page.get_by_test_id("workspace-tab-inspect").click()
        assert page.get_by_test_id("clock-state-worker-build").inner_text() == "WALL_CLOCK_TIMEOUT"
        assert page.get_by_test_id("clock-state-job-status-poll").inner_text() == "COMPLETE"

        ctx.close()
        browser.close()

    assert page_errors == [], f"Unexpected browser errors: {page_errors}"
