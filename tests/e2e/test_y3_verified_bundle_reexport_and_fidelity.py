"""
Gate Y3 Live Chromium E2E Suite (`tests/e2e/test_y3_verified_bundle_reexport_and_fidelity.py`).

Exercises in headless Chromium against a live `uvicorn` Studio server:
  1. **Independent Loose-Companion Re-Export (Custom Finite CSV Kit + Locked Imported Edit, `job_id` Absent):**
     - Produces a certified `3.1` bundle with a custom Rebrickable CSV finite kit + `locked_instance_ids`,
       ensures zero `job-*` directories exist on the server, opens the 4 loose companion files in a fresh
       browser context, verifies `Verified`, `Save MPD` / `Download MPD`, `Save MPD As…`,
       `Download verified bundle`, restored custom finite kit + `locked-instances-summary` in `Inspect`,
       re-exports `.mixer.zip` via `/api/architect/pack-bundle`, and passes standalone `ai-ldraw-mixer verify`.
  2. **`Route B` `"Recorded at build time (source media not bundled)"` & Historical `3.0` Re-Export:**
     - Opens a `Route B` `.mixer.zip` and verifies `Inspect` explicitly labels target fidelity as
       `"Recorded at build time (source media not bundled)"`.
     - Opens the frozen `v3.0` `.mixer.zip`, verifies `"Historical v3.0 bundle (not recorded)"`, re-exports
       `.mixer.zip`, and confirms `bundle_version == "3.0"` (`COMPLETE_V3_BUNDLE`, zero synthetic `3.1` fields).
  3. **Edit/Undo Continuity & Delayed `/api/architect/verify-bundle` Async Race Protection:**
     - Edits the verified scene -> `Verified` & `Download verified bundle` immediately disappear -> clicks
       `btn-undo` -> `Verified` & `Download verified bundle` return on the exact verified revision!
     - Holds `/api/architect/verify-bundle` in flight while opening a second unverified `.mpd`, editing it,
       and clicking `btn-undo`, then releases the delayed old verification response -> proves the old archive
       NEVER becomes exportable or `Verified` for the second document!
"""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Generator
import urllib.request
from PIL import Image, ImageDraw
import pytest
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.verification.artifact_delivery import (
    pack_persisted_bundle_to_mixer_zip,
    verify_and_unpack_mixer_zip_bytes,
    write_persisted_artifact_bundle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def live_y3_studio(tmp_path: Path, official_ldraw_dir: Path) -> Generator[tuple[str, Path], None, None]:
    packaged_index = REPO_ROOT / "src" / "mixer_studio_server" / "static_ui" / "index.html"
    dist_index = REPO_ROOT / "frontend" / "dist" / "index.html"
    assert packaged_index.is_file() or dist_index.is_file(), (
        f"Missing production frontend bundle at {packaged_index} or {dist_index}"
    )

    port = _find_free_port()
    data_dir = tmp_path / "y3_server_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["MIXER_DISABLE_MLX"] = "1"
    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None
    env["LDRAW_DIR"] = str(ldraw_dir)
    env["MIXER_DATA_DIR"] = str(data_dir)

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
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    ready = False
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/auth/status", timeout=1.0) as r:
                if r.status == 200:
                    ready = True
                    break
        except Exception:
            time.sleep(0.1)
    if not ready:
        proc.terminate()
        raise RuntimeError("Studio server failed to start for Gate Y3")

    try:
        yield url, data_dir
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except Exception:
            proc.kill()


def test_y3_browser_loose_companions_custom_kit_locks_reexport_and_delayed_verify_race(
    live_y3_studio: tuple[str, Path], tmp_path: Path
) -> None:
    from playwright.sync_api import sync_playwright

    studio_url, server_data_dir = live_y3_studio
    runner = CliRunner()

    # 1. Produce a certified 3.1 bundle with CUSTOM FINITE CSV INVENTORY + LOCKED IMPORTED EDIT
    custom_csv = "part_num,color_id,quantity\n3001,71,2\n3001,4,4\n3003,4,4\n"
    base_mpd = (
        "0 FILE locked_keep.ldr\n"
        "0 !MIXER_INST inst_lock_base\n"
        "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 STEP\n"
        "0 NOFILE\n"
    )
    req_custom_edit = ArchitectRequest(
        request_id="y3-custom-csv-locked",
        text_prompt="extend the east wall with red bricks",
        existing_mpd_text=base_mpd,
        locked_instance_ids=("inst_lock_base",),
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="REBRICKABLE_CSV",
            raw_payload=custom_csv,
            is_total_stock=True,
            allow_mold_alias_substitution=True,
        ),
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_custom_edit = execute_architect_pipeline(JobExecutionContext("job-ephemeral-deleted", req_custom_edit))
    assert res_custom_edit.terminal_status == TerminalStatus.SUCCEEDED
    expected_ctx_sha = res_custom_edit.constraint_context_sha256
    assert expected_ctx_sha is not None

    loose_dir = tmp_path / "loose_companions"
    loose_mpd = loose_dir / "custom_locked_wall.mpd"
    write_persisted_artifact_bundle(loose_mpd, req_custom_edit, res_custom_edit)
    loose_files = [
        str(loose_mpd),
        str(loose_mpd.with_suffix(".cert.json")),
        str(loose_mpd.with_suffix(".sidecar.json")),
        str(loose_mpd.with_suffix(".bundle.json")),
    ]

    # Ensure zero job directories exist on the live server!
    jobs_dir = server_data_dir / "jobs"
    if jobs_dir.is_dir():
        for child in jobs_dir.iterdir():
            if child.is_dir() and child.name.startswith("job"):
                shutil.rmtree(child)

    # Also prepare a Route B photo .mixer.zip and grab the frozen v3.0 .mixer.zip
    rgba = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.polygon([(64, 16), (108, 56), (96, 112), (32, 112), (20, 56)], fill=(200, 48, 42, 255))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    b64_png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    req_rb = ArchitectRequest(
        request_id="y3-e2e-photo",
        text_prompt="",
        image_base64=b64_png,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    res_rb = execute_architect_pipeline(JobExecutionContext("job-y3-e2e-rb", req_rb))
    rb_mpd = tmp_path / "rb_pkg" / "photo_relief.mpd"
    write_persisted_artifact_bundle(rb_mpd, req_rb, res_rb)
    rb_zip_path = tmp_path / "photo_relief.mixer.zip"
    rb_zip_path.write_bytes(pack_persisted_bundle_to_mixer_zip(rb_mpd))

    v30_zip_path = REPO_ROOT / "tests" / "fixtures" / "bundles_v30_baseline" / "v30_biplane.mixer.zip"
    unverified_mpd_path = tmp_path / "second_unverified.mpd"
    unverified_mpd_path.write_text(
        "0 FILE second_unverified.ldr\n0 !MIXER_INST u_01\n1 14 0 -24 0 1 0 0 0 1 0 0 0 1 3003.dat\n0 NOFILE\n",
        encoding="utf-8",
    )

    page_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # Journey 1: Fresh Session Loose-Companion Open -> Custom CSV + Lock Restore -> Re-Export -> CLI Verify
        #            + Edit Revokes -> Undo Restores!
        # ------------------------------------------------------------------
        ctx1 = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 900})
        page1 = ctx1.new_page()
        page1.on("pageerror", lambda err: page_errors.append(str(err)))
        page1.goto(studio_url, wait_until="networkidle")

        assert page1.get_by_test_id("btn-save-as-model").inner_text() == "Save MPD As…"
        assert page1.get_by_test_id("btn-save-model").inner_text() in ("Save MPD", "Download MPD")

        page1.get_by_test_id("input-open-model-files").set_input_files(loose_files)
        page1.wait_for_function(
            "() => document.querySelector('[data-testid=\"doc-verified-pill\"]')?.textContent === 'Verified'",
            timeout=15000,
        )
        assert page1.get_by_test_id("btn-download-verified-bundle").is_visible()

        # Switch to Inspect -> verify bundle v3.1, IMPORTED_SCENE_EDIT, Not applicable target fidelity,
        # conserved finite ledger, AND restored locked instance `inst_lock_base`!
        page1.get_by_test_id("workspace-tab-inspect").click()
        assert page1.get_by_test_id("inspect-bundle-version-badge").inner_text() == "bundle v3.1"
        assert page1.get_by_test_id("inspect-match-status").inner_text() == "IMPORTED_SCENE_EDIT"
        assert "Not applicable" in page1.get_by_test_id("inspect-target-fidelity-badge").inner_text()
        assert "inst_lock_base" in page1.get_by_test_id("locked-instances-summary").inner_text()

        # Re-export .mixer.zip with original job_id completely absent on server, then verify via CLI!
        with page1.expect_download(timeout=15000) as dl_info:
            page1.get_by_test_id("btn-download-verified-bundle").click()
        dl_zip_1 = tmp_path / "reexported_custom_locked.mixer.zip"
        dl_info.value.save_as(str(dl_zip_1))

        cli_ver_1 = runner.invoke(cli_app, ["verify", str(dl_zip_1)])
        assert cli_ver_1.exit_code == 0, cli_ver_1.output
        ver_json_1 = json.loads(cli_ver_1.stdout)
        assert ver_json_1["verification_level"] == "COMPLETE_V3_1_BUNDLE"
        assert ver_json_1["constraint_context_sha256"] == expected_ctx_sha
        ok_unp, sum_unp = verify_and_unpack_mixer_zip_bytes(dl_zip_1.read_bytes())
        assert ok_unp is True
        assert sum_unp["bundle_json"]["inventory_input_snapshot"]["format_kind"] == "REBRICKABLE_CSV"
        assert sum_unp["bundle_json"]["inventory_input_snapshot"]["raw_payload"] == custom_csv
        assert sum_unp["bundle_json"]["locked_instance_ids"] == ["inst_lock_base"]

        # Edit scene in Monaco textarea -> Verified & Download verified bundle immediately revoked!
        cur_mpd = page1.get_by_test_id("mpd-raw-textarea").input_value()
        edited_mpd = cur_mpd.replace("0 NOFILE", "0 !MIXER_INST user_edit_99\n1 14 60 -24 0 1 0 0 0 1 0 0 0 1 3005.dat\n0 NOFILE", 1)
        page1.get_by_test_id("mpd-raw-textarea").fill(edited_mpd)
        assert page1.get_by_test_id("doc-verified-pill").inner_text() == "Unverified"
        assert page1.get_by_test_id("btn-download-verified-bundle").count() == 0

        # Click Undo -> restores exact verified revision + Verified badge + Download verified bundle!
        page1.get_by_test_id("btn-undo").click()
        assert page1.get_by_test_id("doc-verified-pill").inner_text() == "Verified"
        assert page1.get_by_test_id("btn-download-verified-bundle").is_visible()
        ctx1.close()

        # ------------------------------------------------------------------
        # Journey 2: Route B "Recorded at build time" Label, Historical 3.0 Re-Export, & Delayed Verify Race
        # ------------------------------------------------------------------
        ctx2 = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 900})
        page2 = ctx2.new_page()
        page2.on("pageerror", lambda err: page_errors.append(str(err)))
        page2.goto(studio_url, wait_until="networkidle")

        # Open Route B .mixer.zip -> Inspect displays "Recorded at build time (source media not bundled)"
        page2.get_by_test_id("input-open-model-files").set_input_files([str(rb_zip_path)])
        page2.wait_for_function(
            "() => document.querySelector('[data-testid=\"doc-verified-pill\"]')?.textContent === 'Verified'",
            timeout=15000,
        )
        page2.get_by_test_id("workspace-tab-inspect").click()
        assert (
            page2.get_by_test_id("inspect-target-fidelity-badge").inner_text()
            == "Recorded at build time (source media not bundled)"
        )

        # Open frozen v3.0 .mixer.zip -> Inspect shows historical v3.0 status -> re-export preserves v3.0!
        page2.get_by_test_id("input-open-model-files").set_input_files([str(v30_zip_path)])
        page2.wait_for_function(
            "() => document.querySelector('[data-testid=\"inspect-bundle-version-badge\"]')?.textContent === 'bundle v3.0'",
            timeout=15000,
        )
        assert (
            page2.get_by_test_id("inspect-target-fidelity-badge").inner_text()
            == "Historical v3.0 bundle (not recorded)"
        )
        with page2.expect_download(timeout=15000) as dl_30_info:
            page2.get_by_test_id("btn-download-verified-bundle").click()
        dl_zip_30 = tmp_path / "reexported_v30_browser.mixer.zip"
        dl_30_info.value.save_as(str(dl_zip_30))
        ok_z30, sum_z30 = verify_and_unpack_mixer_zip_bytes(dl_zip_30.read_bytes())
        assert ok_z30 is True
        assert sum_z30["verification_level"] == "COMPLETE_V3_BUNDLE"
        assert sum_z30["bundle_json"]["bundle_version"] == "3.0"
        assert "intent_interpretation" not in sum_z30["bundle_json"]

        # Delayed /api/architect/verify-bundle race:
        # Hold verify-bundle in flight -> open second_unverified.mpd -> edit -> Undo ->
        # release delayed verify-bundle -> old archive MUST NEVER become Verified or exportable!
        page2.evaluate(
            """() => {
              const origFetch = window.fetch.bind(window);
              window.__verifyEnteredCount = 0;
              window.__verifyDeliveredCount = 0;
              let releaseFn = null;
              const gatePromise = new Promise((resolve) => { releaseFn = resolve; });
              window.__releaseHeldVerifyBundle = () => { if (releaseFn) releaseFn(); };
              window.fetch = async (input, init) => {
                const url = typeof input === 'string'
                  ? input
                  : (input instanceof URL ? input.toString() : input.url);
                if (url.includes('/api/architect/verify-bundle')) {
                  window.__verifyEnteredCount += 1;
                  const resp = await origFetch(input, init);
                  await gatePromise;
                  window.__verifyDeliveredCount += 1;
                  return resp;
                }
                return origFetch(input, init);
              };
            }"""
        )
        page2.get_by_test_id("input-open-model-files").set_input_files([str(rb_zip_path)])
        page2.wait_for_function("() => window.__verifyEnteredCount === 1", timeout=5000)

        # While verify-bundle is still held in flight, open second_unverified.mpd!
        page2.get_by_test_id("input-open-model-files").set_input_files([str(unverified_mpd_path)])
        page2.wait_for_function(
            "() => document.querySelector('[data-testid=\"doc-filename-badge\"]')?.textContent?.includes('second_unverified.mpd')",
            timeout=5000,
        )
        assert page2.get_by_test_id("doc-verified-pill").inner_text() == "Unverified"

        # Edit second_unverified.mpd and click Undo!
        sec_mpd = page2.get_by_test_id("mpd-raw-textarea").input_value()
        page2.get_by_test_id("mpd-raw-textarea").fill(
            sec_mpd.replace("3003.dat", "3001.dat")
        )
        page2.get_by_test_id("btn-undo").click()
        assert "3003.dat" in page2.get_by_test_id("mpd-raw-textarea").input_value()

        # Now release the delayed verify-bundle response from rb_zip_path and wait for delivery + microtask flush!
        page2.evaluate("() => window.__releaseHeldVerifyBundle()")
        page2.wait_for_function("() => window.__verifyDeliveredCount === 1", timeout=5000)
        page2.wait_for_timeout(150)

        assert "second_unverified.mpd" in page2.get_by_test_id("doc-filename-badge").inner_text()
        assert page2.get_by_test_id("doc-verified-pill").inner_text() == "Unverified"
        assert page2.get_by_test_id("btn-download-verified-bundle").count() == 0
        assert "second_unverified.ldr" in page2.get_by_test_id("mpd-raw-textarea").input_value()

        ctx2.close()
        browser.close()

    assert page_errors == [], f"Unexpected browser page errors: {page_errors}"
