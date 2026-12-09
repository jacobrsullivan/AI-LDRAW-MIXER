"""
Phase E5 Exit Gate (`Gate E5`): Full-Stack Automated Playwright Headless Chromium E2E Journeys.

Spins up `create_studio_server_app()` under `uvicorn` on an ephemeral localhost port (serving the
production `frontend/dist` bundle + all `/api/*` & `/ldraw/*` endpoints) and drives real headless
Chromium through:
  1. `Extended-1` (`Parts + Text`): Live `< 100 ms` Pre-Flight preview, certified finite-kit castle build,
     `0 Inventory Overruns` badge, 5-Bucket Conserved Ledger, Core-Filler Cutaway X-Ray, `0 STEP` scrubber,
     and live BrickLink Wanted XML browser download.
  2. `Extended-2` (`Open Catalog + Text`): `Commercial-Safe CC-BY-4.0` toggle, multi-submodel `.mpd` tree
     selection, single-submodel re-prompting with sibling pose locks, 3D Diff banner, and atomic `Undo`.
  3. `Extended-3` (`Parts + Photo`): Reference photo upload, de-lighting & Camera-Locked Split-View,
     `2D Silhouette IoU` & `Visible ΔE_00` reprojection badges, and `Unlock 360° Tabletop Orbit`.
"""

from __future__ import annotations

from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Generator
import urllib.request
from PIL import Image, ImageDraw
import pytest


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def live_studio_url() -> Generator[str, None, None]:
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


def _make_lit_reference_photo_png(tmp_path: Path) -> Path:
    """Create a clean foreground-isolated lit red/tan shrine photo PNG for Extended-3 upload."""
    img = Image.new("RGB", (192, 192), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Stepped tan base + red sloped roof with simulated right-side shadow
    draw.rectangle([38, 118, 154, 168], fill=(215, 186, 140))
    draw.rectangle([96, 118, 154, 168], fill=(155, 132, 98))
    draw.polygon([(48, 118), (96, 54), (144, 118)], fill=(205, 48, 38))
    out = tmp_path / "ext3_lit_shrine.png"
    img.save(out, format="PNG")
    return out


def test_phase_e5_studio_playwright_three_extended_journeys(live_studio_url: str, tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    photo_path = _make_lit_reference_photo_png(tmp_path)
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 920})
        page = context.new_page()
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto(live_studio_url, wait_until="networkidle")
        page.get_by_test_id("studio-app-shell").wait_for(state="visible", timeout=10_000)

        # ------------------------------------------------------------------
        # Journey 1: Extended-1 (Parts + Text -> Pre-Flight -> Build -> X-Ray -> Step Scrubber -> XML Export)
        # ------------------------------------------------------------------
        page.get_by_test_id("mode-tab-EXTENDED_1").click()
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("select-inventory-preset").select_option("10698-nested-400")
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("OFFLINE")

        # Verify live Pre-Flight card updates automatically in Settings
        preflight_card = page.get_by_test_id("preflight-summary-card")
        preflight_card.wait_for(state="visible", timeout=10_000)
        assert "usable pieces" in page.get_by_test_id("preflight-summary-text").inner_text()

        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("architect-prompt-input").fill("medieval watchtower with spire")

        rev_before_ext1 = page.get_by_test_id("header-scene-revision").inner_text()
        page.get_by_test_id("btn-generate-build").click()

        # Wait for certified build completion (`SUCCEEDED`)
        status_badge = page.get_by_test_id("badge-job-terminal-status")
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                return el && el.textContent && el.textContent !== 'RUNNING';
            }""",
            timeout=90_000,
        )
        assert status_badge.inner_text() in ("SUCCEEDED", "CERTIFIED_PARTIAL")
        rev_after_ext1 = page.get_by_test_id("header-scene-revision").inner_text()
        assert rev_after_ext1 != rev_before_ext1

        # Verify `0 Inventory Overruns`, 5-Bucket Ledger, `0 STEP` Scrubber, X-Ray & XML Export in Inspect tab
        page.get_by_test_id("workspace-tab-inspect").click()
        assert page.get_by_test_id("badge-zero-overruns").is_visible()
        assert int(page.get_by_test_id("bucket-supplied").inner_text()) > 100

        scrubber = page.get_by_test_id("build-step-scrubber")
        scrubber.fill("0")
        assert page.get_by_test_id("step-scrubber-label").inner_text().startswith("Step 1 /")

        # Toggle Core-Filler Cutaway X-Ray
        page.get_by_test_id("toggle-xray-cutaway").check()
        page.get_by_test_id("badge-xray-active").wait_for(state="visible", timeout=5_000)
        page.get_by_test_id("toggle-xray-cutaway").uncheck()

        # Download BrickLink Wanted XML and verify `<INVENTORY>` XML structure
        with page.expect_download(timeout=15_000) as dl_info:
            page.get_by_test_id("btn-export-bricklink-xml").click()
        dl = dl_info.value
        xml_out = tmp_path / dl.suggested_filename
        dl.save_as(str(xml_out))
        xml_text = xml_out.read_text(encoding="utf-8")
        assert "<INVENTORY>" in xml_text and "<ITEMID>" in xml_text

        # ------------------------------------------------------------------
        # Journey 2: Extended-2 (Open Catalog + CC-BY-4.0 + Submodel Re-Prompting + Undo)
        # ------------------------------------------------------------------
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-catalog-license").select_option("ATTRIBUTION_ONLY_CATALOG")
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="preflight-summary-text"]');
                return el && el.textContent && el.textContent.includes('ATTRIBUTION_ONLY_CATALOG');
            }""",
            timeout=10_000,
        )
        page.get_by_test_id("select-catalog-license").select_option("FULL_COMPILED_CATALOG")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("architect-prompt-input").fill("medieval cog ship with mast")
        rev_before_j2 = page.get_by_test_id("header-scene-revision").inner_text()
        page.get_by_test_id("btn-generate-build").click()

        page.wait_for_function(
            f"""() => {{
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                const rev = document.querySelector('[data-testid="header-scene-revision"]');
                return el && el.textContent !== 'RUNNING' && rev && rev.textContent !== '{rev_before_j2}';
            }}""",
            timeout=120_000,
        )
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() == "SUCCEEDED"
        rev_cog_base = page.get_by_test_id("header-scene-revision").inner_text()

        # Select the mast submodel in SubmodelTreePanel (Inspect tab) and re-prompt ONLY that submodel while locking hull siblings
        page.get_by_test_id("workspace-tab-inspect").click()
        submodel_btns = page.locator('[data-testid^="btn-select-submodel-"]')
        assert submodel_btns.count() >= 1, "Expected child submodel in .mpd hierarchy for cog ship"
        submodel_btns.nth(0).click()

        page.get_by_test_id("submodel-reprompt-input").fill("tall lookout tower mast")
        page.get_by_test_id("btn-reprompt-submodel").click()

        page.get_by_test_id("diff-review-banner").wait_for(state="visible", timeout=90_000)
        rev_cog_edited = page.get_by_test_id("header-scene-revision").inner_text()
        assert rev_cog_edited != rev_cog_base

        # Revert via 3D Diff `Revert (Cmd+Z)` and confirm exact base revision restored!
        page.get_by_test_id("btn-revert-diff").click()
        assert page.get_by_test_id("header-scene-revision").inner_text() == rev_cog_base

        # ------------------------------------------------------------------
        # Journey 3: Extended-3 (Photo Upload + Live MPS De-Lighting/BiRefNet/Depth + Camera-Locked Split-View)
        # ------------------------------------------------------------------
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-locality-policy").select_option("LOCAL_ONLY")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("input-upload-photo").set_input_files(str(photo_path))
        page.get_by_test_id("photo-split-view").wait_for(state="visible", timeout=10_000)
        page.get_by_test_id("badge-camera-locked").wait_for(state="visible", timeout=5_000)

        page.get_by_test_id("architect-prompt-input").fill("stepped shrine")
        rev_before_j2 = page.get_by_test_id("header-scene-revision").inner_text()
        page.get_by_test_id("btn-generate-build").click()

        page.wait_for_function(
            f"""() => {{
                const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                const rev = document.querySelector('[data-testid="header-scene-revision"]');
                return el && el.textContent !== 'RUNNING' && rev && rev.textContent !== '{rev_before_j2}';
            }}""",
            timeout=120_000,
        )
        assert page.get_by_test_id("badge-job-terminal-status").inner_text() == "SUCCEEDED"
        iou_txt = page.get_by_test_id("metric-silhouette-iou").inner_text()
        assert "%" in iou_txt
        de_txt = page.get_by_test_id("metric-delta-e00").inner_text()
        assert float(de_txt) >= 0.0

        # Unlock 360° Tabletop Orbit
        page.get_by_test_id("btn-toggle-camera-lock").click()
        assert page.get_by_test_id("badge-camera-locked").count() == 0

        assert page_errors == [], f"Expected 0 uncaught browser pageerrors, got: {page_errors}"
        browser.close()
