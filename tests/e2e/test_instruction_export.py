"""
Export a real booklet through the Studio in a real browser, then check the PDF against the model.

Also covers the two ways an export can end early: cancelling, and editing the model while it runs.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict

import pytest

from .test_y5_live_restart_recovery import (
    _find_free_port,
    _start_uvicorn_subprocess,
    _stop_uvicorn_subprocess,
)

BUNDLE = Path(__file__).resolve().parents[1] / "fixtures/instruction_corpus/38_mahogany_study_writing_desk.mixer.zip"
PIECES, KINDS, STEPS = 52, 14, 20


def _open_dialog(page: Any, base_url: str) -> None:
    page.goto(base_url, wait_until="domcontentloaded")
    page.wait_for_function("() => Boolean(window.__MIXER_STUDIO_STORE__)")
    assert page.get_by_test_id("btn-export-instructions").is_disabled(), "the starter scene is not verified"
    page.get_by_test_id("input-open-model-files").set_input_files(str(BUNDLE))
    page.wait_for_selector('[data-testid="doc-verified-pill"].verified', timeout=60_000)
    page.get_by_test_id("btn-export-instructions").click()


@pytest.mark.parametrize("engine", ["chromium", "firefox"])
def test_export_cancel_and_edit(engine: str, tmp_path: Path, official_ldraw_dir: Path) -> None:
    from playwright.sync_api import sync_playwright

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = _start_uvicorn_subprocess(port, tmp_path / "data", official_ldraw_dir)
    try:
        with sync_playwright() as p:
            headless = True
            if (
                engine == "firefox"
                and os.environ.get("MIXER_FIREFOX_USE_XVFB") == "1"
                and bool(os.environ.get("DISPLAY"))
            ):
                headless = False
            launch_kwargs: Dict[str, Any] = {"headless": headless}
            if engine == "chromium":
                launch_kwargs["args"] = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"]
            elif engine == "firefox":
                launch_kwargs["firefox_user_prefs"] = {
                    "dom.disable_open_during_load": False,
                    "webgl.force-enabled": True,
                    "webgl.disabled": False,
                    "gfx.webrender.all": True,
                }
            browser = getattr(p, engine).launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            downloads: list[Any] = []
            page.on("download", lambda d: downloads.append(d))
            _open_dialog(page, base_url)

            # 1. Cancelling leaves no file and no error.
            page.get_by_test_id("btn-instruction-start").click()
            page.wait_for_function(
                "() => /Drawing picture/.test(document.querySelector('[data-testid=instruction-progress]')?.textContent || '')",
                timeout=120_000,
            )
            page.get_by_test_id("btn-instruction-cancel").click()
            page.wait_for_timeout(800)
            assert page.get_by_test_id("instruction-progress").count() == 0
            assert page.get_by_test_id("instruction-error").count() == 0
            assert downloads == []

            # 2. A full export.
            with page.expect_download(timeout=300_000) as saved:
                page.get_by_test_id("btn-instruction-start").click()
            pdf = tmp_path / "booklet.pdf"
            saved.value.save_as(pdf)
            page.get_by_test_id("instruction-done").wait_for()
            assert page.evaluate("() => window.__MIXER_STUDIO_STORE__.getState().parsedDoc.totalBuildSteps") == STEPS

            # 3. Editing the model while a booklet is drawn stops the export.
            downloads.clear()
            page.get_by_test_id("btn-instruction-start").click()
            page.wait_for_function(
                "() => /Drawing picture/.test(document.querySelector('[data-testid=instruction-progress]')?.textContent || '')",
                timeout=120_000,
            )
            page.evaluate(
                "() => window.__MIXER_STUDIO_STORE__.getState().updateBrickTransformOrColor("
                "window.__MIXER_STUDIO_STORE__.getState().parsedDoc.leaves[0].brickInstanceId, { colorId: 14 })"
            )
            page.get_by_test_id("instruction-error").wait_for(timeout=30_000)
            assert "model changed" in page.get_by_test_id("instruction-error").inner_text()
            assert downloads == []
            browser.close()
    finally:
        _stop_uvicorn_subprocess(proc)

    data = pdf.read_bytes()
    assert data.startswith(b"%PDF-") and len(data) < 25_000_000
    if shutil.which("pdftotext") is None:
        return
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    assert f"{PIECES} pieces" in text and f"{KINDS} kinds" in text
    parts_list = text[text.index("Parts list") : text.index("About this booklet")]
    assert sum(int(n) for n in re.findall(r"(\d+)×", parts_list)) == PIECES
    pages = text.count("\f")
    assert pages >= 3 + STEPS // 2
