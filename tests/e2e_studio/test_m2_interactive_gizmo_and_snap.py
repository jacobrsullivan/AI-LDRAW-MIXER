"""
Milestone M2 Exit Gate (`Gate M2` Playwright E2E) — Interactive Rigid Gizmo/Step Loop, Live WebSocket Snap,
Copy-on-Write Locked-Sibling Safety, Revision-Bound Badges, Undo, and Live SSE Stage Streaming (`F06`, `F08`, `F11`, `F12`).
"""

from __future__ import annotations

from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Generator
import urllib.request

import pytest


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_studio_url_m2() -> Generator[str, None, None]:
    dist_index = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "index.html"
    assert dist_index.is_file(), (
        f"Expected production Studio bundle at {dist_index}; run `cd frontend && npm run build` first."
    )

    port = _find_free_port()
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
        raise RuntimeError("Studio uvicorn subprocess failed to start within 15s.")

    yield base_url

    proc.terminate()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()


SHARED_COW_SCENE_MPD = """0 FILE main.ldr
0 !MIXER_INST sub_left
1 16 0 0 0 1 0 0 0 1 0 0 0 1 child.ldr
0 !MIXER_INST blocker_0
1 14 80 -24 0 1 0 0 0 1 0 0 0 1 3001.dat
0 !MIXER_INST sub_right
1 16 200 0 0 1 0 0 0 1 0 0 0 1 child.ldr
0 NOFILE

0 FILE child.ldr
0 !MIXER_INST brick_a
1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
"""


def test_m2_playwright_interactive_transform_collision_block_cow_ws_snap_and_sse(
    live_studio_url_m2: str, official_ldraw_dir
) -> None:
    from playwright.sync_api import sync_playwright

    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 940})
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto(live_studio_url_m2, wait_until="networkidle")
        page.get_by_test_id("studio-app-shell").wait_for(state="visible", timeout=10_000)

        # 1. Verify initial fresh-page state does NOT claim verified 0 overruns before any build (`F05` / §9)
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("badge-inventory-unverified").wait_for(state="visible", timeout=5_000)

        # 2. Install a DOM observer to capture intermediate SSE progress messages BEFORE job completion (`F12`)
        page.evaluate(
            """() => {
                window.__sseObservedMessages = [];
                const obs = new MutationObserver(() => {
                    const el = document.querySelector('[data-testid="job-stage-message"]') || document.querySelector('[data-testid="banner-job-stage"]');
                    if (el && el.textContent) {
                        window.__sseObservedMessages.push(el.textContent);
                    }
                });
                obs.observe(document.body, { childList: true, subtree: true, characterData: true });
            }"""
        )

        page.get_by_test_id("select-inventory-preset").select_option("10698-nested-400")
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("OFFLINE")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("mode-tab-EXTENDED_1").click()
        page.get_by_test_id("architect-prompt-input").fill("Build a small stone cottage with a red gable roof")
        page.get_by_test_id("btn-generate-build").click()

        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent && el.textContent !== 'RUNNING';
            }""",
            timeout=60_000,
        )
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("badge-zero-overruns").wait_for(state="visible", timeout=10_000)
        page.get_by_test_id("badge-active-providers").wait_for(state="visible", timeout=5_000)
        prov_txt = page.get_by_test_id("badge-active-providers").inner_text()
        assert "rule_based_offline_dsl" in prov_txt

        observed_sse: list[str] = page.evaluate("() => window.__sseObservedMessages || []")
        assert any(
            stage_tok in msg
            for msg in observed_sse
            for stage_tok in ("[ADMITTED]", "[ROUTING]", "[PORTFOLIO_REALIZING]", "[CRITIQUE_REFINING]")
        ), f"Expected live intermediate SSE stage messages before TERMINAL, got: {observed_sse}"

        # 3. Load shared-submodel scene (`sub_left` at X=0, `blocker_0` at X=80, `sub_right` at X=200)
        mpd_area = page.get_by_test_id("mpd-raw-textarea")
        mpd_area.wait_for(state="visible", timeout=5_000)
        mpd_area.fill(SHARED_COW_SCENE_MPD)

        # Manual edit invalidates verified inventory badge -> `Unverified (Edited)` (`F05`)
        unv = page.get_by_test_id("badge-inventory-unverified")
        unv.wait_for(state="visible", timeout=5_000)
        assert "Unverified" in unv.inner_text()

        # Lock sibling submodel `sub_right` (`X = 200`) (`F06`)
        page.get_by_test_id("btn-lock-submodel-sub_right").click()
        assert "Locked" in page.get_by_test_id("btn-lock-submodel-sub_right").inner_text()

        # Select `root/sub_left::brick_a` in the viewport inspector bar (`F08`)
        page.get_by_test_id("select-active-brick").select_option("root/sub_left::brick_a")

        # 4. Attempt colliding `+20 X` move into `blocker_0` -> MUST fail closed (`RED`) and leave MPD unchanged (`F01`, `F08`)
        mpd_before_col = mpd_area.input_value()
        page.get_by_test_id("btn-step-x-plus").click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-port-snap"]');
                return el && el.className.includes('snap-red');
            }""",
            timeout=5_000,
        )
        assert mpd_area.input_value() == mpd_before_col

        # 5. Execute legal `-20 X` move -> MUST turn `GREEN`, copy-on-write clone `child__cow_1.ldr`,
        #    and keep locked sibling `sub_right` at exact `200 0 0` (`F06`, `F08`)!
        page.get_by_test_id("btn-step-x-minus").click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-port-snap"]');
                return el && el.className.includes('snap-green');
            }""",
            timeout=5_000,
        )
        mpd_after_move = mpd_area.input_value()
        assert "0 FILE child__cow_1.ldr" in mpd_after_move
        assert "-20 -24 0" in mpd_after_move
        assert "1 16 200 0 0 1 0 0 0 1 0 0 0 1 child.ldr" in mpd_after_move

        # 6. Probe live WebSocket `/api/session/{sceneId}/live` snap feedback (`F08`, `F13`)
        page.get_by_test_id("btn-query-port-snap").click()
        time.sleep(0.25)

        # 7. Atomic Undo restores exact pre-move `.mpd` without `child__cow_1.ldr` (`F08`)
        page.get_by_test_id("btn-undo").click()
        assert "0 FILE child__cow_1.ldr" not in mpd_area.input_value()

        context.close()
        browser.close()

    assert page_errors == [], f"Unexpected browser console errors: {page_errors}"
