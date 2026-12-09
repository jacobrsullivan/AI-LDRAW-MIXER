"""
Gate Y5 Live Restart E2E — Absent-Confirmed Resynchronization on Unedited & Edited Tabs +
Competing-Revision Conflict Stop (`Phase Y5.3`, `ARCH-05B`, `App. A Y5`).

Runs real `uvicorn` subprocess restarts on the **exact same port** and **exact same `MIXER_DATA_DIR`**
against a live Chromium Studio session:
  1. Journey A (Immediate Post-Restart Build With Zero Intervening Edits):
     - Build `job_1` (`SUCCEEDED`) -> kill & restart `uvicorn` on the same port -> verify `GET /api/architect/jobs/{job_1}`
       is `200` recoverable on disk while `GET /api/session/{scene_id}/state` reports `exists: false` ->
       **immediately click Build with zero edits** -> assert `/state` confirms absence, `/sync` re-seeds via
       `EXPECT_SCENE_ABSENT`, **exactly `1`** `POST /api/architect/jobs` request is sent, and `job_2` succeeds!
  2. Journey B (Local Edits While Server Restarts Retained & Re-Seeded):
     - Kill `uvicorn` -> edit scene locally in Studio (`updateBrickTransformOrColor` to yellow `14`) ->
       restart `uvicorn` on the same port -> click Build -> assert local edit (`1 14 `) is re-seeded onto the
       restarted server via `EXPECT_SCENE_ABSENT` and **exactly `1`** build job succeeds!
  3. Journey C (Competing-Revision Stop Without Overwriting):
     - Kill & restart `uvicorn` on the same port -> externally seed a competing revision (`rev-competing`) on
       the restarted server for `scene_id` -> click Build in Studio -> assert Studio stops cleanly with
       `STALE_REVISION_CONFLICT` (`0` `POST /api/architect/jobs` requests sent, competing server scene untouched!).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
from typing import Any, Dict, List



REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_json(url: str, *, method: str = "GET", payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _start_uvicorn_subprocess(port: int, data_dir: Path, ldraw_dir: Path) -> subprocess.Popen[str]:
    env = dict(os.environ)
    env["MIXER_DATA_DIR"] = str(data_dir)
    env["LDRAW_DIR"] = str(ldraw_dir)
    env["MIXER_DISABLE_MLX"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    env.pop("WEB_CONCURRENCY", None)
    env.pop("UVICORN_WORKERS", None)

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
            "--workers",
            "1",
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(f"uvicorn exited prematurely ({proc.returncode}):\n{out}")
        try:
            health = _http_json(f"http://127.0.0.1:{port}/api/health")
            if health.get("status") == "ok":
                return proc
        except Exception:
            time.sleep(0.1)
    proc.kill()
    out = proc.stdout.read() if proc.stdout else ""
    raise RuntimeError(f"uvicorn did not pass /api/health within 15s:\n{out}")


def _stop_uvicorn_subprocess(proc: subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3.0)


def test_y5_live_restart_unedited_build_edited_reseed_and_competing_conflict(
    tmp_path: Path, official_ldraw_dir: Path
) -> None:
    from playwright.sync_api import sync_playwright

    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None and (ldraw_dir / "parts").is_dir()
    data_dir = tmp_path / "y5_restart_data"
    data_dir.mkdir(parents=True, exist_ok=True)

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc: subprocess.Popen[str] | None = None

    try:
        proc = _start_uvicorn_subprocess(port, data_dir, ldraw_dir)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            captured_requests: List[Dict[str, Any]] = []

            def _on_request(req_ev: Any) -> None:
                if "/api/" in req_ev.url:
                    body_txt = req_ev.post_data or ""
                    captured_requests.append(
                        {
                            "method": req_ev.method,
                            "url": req_ev.url,
                            "body": body_txt,
                        }
                    )

            page.on("request", _on_request)
            page.goto(base_url, wait_until="domcontentloaded")
            page.wait_for_function(
                "() => Boolean(window.__MIXER_STUDIO_STORE__) && !window.__MIXER_STUDIO_STORE__.getState().sceneRevision.startsWith('rev-local-')",
                timeout=10_000,
            )

            # Configure deterministic CALIBRATED Open-Parts biplane build (`job_1`)
            page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  st.setWorkflowMode('EXTENDED_2');
                  st.setScalePreset('CALIBRATED');
                  st.setPromptText('biplane');
                }"""
            )
            page.get_by_test_id("btn-generate-build").click()
            page.wait_for_function(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return (
                    st.lastTerminalJob?.terminalStatus === 'SUCCEEDED' &&
                    st.activeJobId === null &&
                    st.sessionSyncState === 'SYNCED'
                  );
                }""",
                timeout=45_000,
            )

            pre_restart_info = page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return {
                    sceneId: st.sceneId,
                    sceneRevision: st.sceneRevision,
                    lastKnownServerRevision: st.lastKnownServerRevision,
                    job1Id: st.lastTerminalJob?.jobId,
                  };
                }"""
            )
            scene_id = str(pre_restart_info["sceneId"])
            job_1_id = str(pre_restart_info["job1Id"])
            assert job_1_id.startswith("job-")
            assert not str(pre_restart_info["sceneRevision"]).startswith("rev-local-")

            # ------------------------------------------------------------------
            # Journey A: Kill & restart uvicorn on SAME port -> ZERO edits -> immediate Build!
            # ------------------------------------------------------------------
            _stop_uvicorn_subprocess(proc)
            proc = _start_uvicorn_subprocess(port, data_dir, ldraw_dir)

            # Confirm server-side disk persistence of job_1 AND empty in-memory SceneRevisionStore!
            recovered_job_1 = _http_json(f"{base_url}/api/architect/jobs/{job_1_id}")
            assert recovered_job_1["state"] == "TERMINAL"
            assert recovered_job_1["result"]["terminal_status"] == "SUCCEEDED"

            post_restart_state = _http_json(f"{base_url}/api/session/{scene_id}/state")
            assert post_restart_state["exists"] is False
            assert post_restart_state["scene_revision"] in ("__SCENE_ABSENT__", "EXPECT_SCENE_ABSENT", "SCENE_NOT_FOUND")

            captured_requests.clear()
            # Immediately click Build with ZERO intervening edits!
            page.get_by_test_id("btn-generate-build").click()
            page.wait_for_function(
                """(prevJobId) => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return (
                    st.activeJobId === null &&
                    st.lastTerminalJob !== null &&
                    st.lastTerminalJob.jobId !== prevJobId &&
                    st.sessionSyncState === 'SYNCED'
                  );
                }""",
                arg=job_1_id,
                timeout=45_000,
            )

            journey_a_info = page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return {
                    terminalStatus: st.lastTerminalJob?.terminalStatus,
                    job2Id: st.lastTerminalJob?.jobId,
                    sessionSyncState: st.sessionSyncState,
                    sceneRevision: st.sceneRevision,
                  };
                }"""
            )
            assert journey_a_info["terminalStatus"] == "SUCCEEDED", f"Journey A failed: {journey_a_info}"
            assert journey_a_info["sessionSyncState"] == "SYNCED"
            job_2_id = str(journey_a_info["job2Id"])
            assert job_2_id != job_1_id

            state_probes_a = [
                r for r in captured_requests if r["method"] == "GET" and f"/api/session/{scene_id}/state" in r["url"]
            ]
            absent_reseeds_a = [
                r
                for r in captured_requests
                if r["method"] == "POST"
                and f"/api/session/{scene_id}/sync" in r["url"]
                and '"expected_base_revision":"EXPECT_SCENE_ABSENT"' in r["body"].replace(" ", "")
            ]
            job_posts_a = [
                r for r in captured_requests if r["method"] == "POST" and r["url"].endswith("/api/architect/jobs")
            ]
            assert len(state_probes_a) >= 1, f"Expected /state absence probe before reseed, got {captured_requests}"
            assert len(absent_reseeds_a) == 1, f"Expected 1 EXPECT_SCENE_ABSENT reseed, got {absent_reseeds_a}"
            assert len(job_posts_a) == 1, f"Expected EXACTLY 1 POST /api/architect/jobs, got {job_posts_a}"

            # Prior job_1 remains recoverable after job_2!
            still_ok_job_1 = _http_json(f"{base_url}/api/architect/jobs/{job_1_id}")
            assert still_ok_job_1["result"]["terminal_status"] == "SUCCEEDED"

            # ------------------------------------------------------------------
            # Journey B: Edit locally WHILE server is down -> restart -> click Build!
            # ------------------------------------------------------------------
            _stop_uvicorn_subprocess(proc)
            proc = None

            # Perform local edit while server is stopped (`colorId: 14` bright yellow on first leaf)
            edited_leaf_info = page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  const firstId = st.parsedDoc.leaves[0].brickInstanceId;
                  const ok = st.updateBrickTransformOrColor(firstId, { colorId: 14 }, 'Local offline edit');
                  const after = window.__MIXER_STUDIO_STORE__.getState();
                  return {
                    ok,
                    firstId,
                    sceneRevision: after.sceneRevision,
                    mpdHasYellow: after.mpdText.includes('1 14 '),
                  };
                }"""
            )
            assert edited_leaf_info["ok"] is True
            assert str(edited_leaf_info["sceneRevision"]).startswith("rev-local-")
            assert edited_leaf_info["mpdHasYellow"] is True
            # Wait briefly so background StudioApp sync while server is down finishes failing cleanly
            page.wait_for_timeout(300)

            proc = _start_uvicorn_subprocess(port, data_dir, ldraw_dir)
            captured_requests.clear()

            # Intercept `/sync` to verify the re-seeded MPD uploaded to the restarted server carries the local yellow edit!
            page.get_by_test_id("btn-generate-build").click()
            page.wait_for_function(
                """(prevJobId) => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return (
                    st.activeJobId === null &&
                    st.lastTerminalJob !== null &&
                    st.lastTerminalJob.jobId !== prevJobId &&
                    st.sessionSyncState === 'SYNCED'
                  );
                }""",
                arg=job_2_id,
                timeout=45_000,
            )

            journey_b_info = page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return {
                    terminalStatus: st.lastTerminalJob?.terminalStatus,
                    job3Id: st.lastTerminalJob?.jobId,
                    sessionSyncState: st.sessionSyncState,
                  };
                }"""
            )
            assert journey_b_info["terminalStatus"] == "SUCCEEDED", f"Journey B failed: {journey_b_info}"
            absent_reseeds_b = [
                r
                for r in captured_requests
                if r["method"] == "POST"
                and f"/api/session/{scene_id}/sync" in r["url"]
                and '"expected_base_revision":"EXPECT_SCENE_ABSENT"' in r["body"].replace(" ", "")
            ]
            job_posts_b = [
                r for r in captured_requests if r["method"] == "POST" and r["url"].endswith("/api/architect/jobs")
            ]
            assert len(absent_reseeds_b) == 1, f"Expected 1 EXPECT_SCENE_ABSENT reseed on edited tab, got {absent_reseeds_b}"
            assert "1 14 " in absent_reseeds_b[0]["body"], "Expected local yellow color edit preserved in reseeded MPD!"
            assert len(job_posts_b) == 1, f"Expected EXACTLY 1 POST /api/architect/jobs in Journey B, got {job_posts_b}"

            # ------------------------------------------------------------------
            # Journey C: Restart server + seed competing revision -> Studio stops cleanly!
            # ------------------------------------------------------------------
            _stop_uvicorn_subprocess(proc)
            proc = _start_uvicorn_subprocess(port, data_dir, ldraw_dir)

            competing_mpd = (
                "0 FILE competing_external.ldr\n"
                "0 !MIXER_INST ext_inst_1\n"
                "1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
                "0 NOFILE\n"
            )
            seeded_competing = _http_json(
                f"{base_url}/api/session/{scene_id}/sync",
                method="POST",
                payload={
                    "mpd_text": competing_mpd,
                    "foundation_policy": "TABLE_FRICTION_ONLY",
                    "expected_base_revision": "EXPECT_SCENE_ABSENT",
                },
            )
            competing_rev = str(seeded_competing["scene_revision"])
            assert competing_rev and not competing_rev.startswith("rev-local-")

            captured_requests.clear()
            page.get_by_test_id("btn-generate-build").click()
            page.wait_for_function(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return st.sessionSyncState === 'CONFLICT' && Boolean(st.staleResultNotice);
                }""",
                timeout=10_000,
            )

            conflict_info = page.evaluate(
                """() => {
                  const st = window.__MIXER_STUDIO_STORE__.getState();
                  return {
                    sessionSyncState: st.sessionSyncState,
                    staleResultNotice: st.staleResultNotice,
                    terminalStatus: st.lastTerminalJob?.terminalStatus,
                    localMpdStillIntact: !st.mpdText.includes('competing_external.ldr'),
                  };
                }"""
            )
            assert conflict_info["sessionSyncState"] == "CONFLICT"
            assert conflict_info["terminalStatus"] == "STALE_REVISION_CONFLICT"
            assert competing_rev in str(conflict_info["staleResultNotice"])
            assert conflict_info["localMpdStillIntact"] is True

            job_posts_c = [
                r for r in captured_requests if r["method"] == "POST" and r["url"].endswith("/api/architect/jobs")
            ]
            assert len(job_posts_c) == 0, f"Expected 0 job submissions on competing revision, got {job_posts_c}"

            # Verify competing server scene was NOT overwritten!
            after_conflict_server = _http_json(f"{base_url}/api/session/{scene_id}/state")
            assert after_conflict_server["exists"] is True
            assert after_conflict_server["scene_revision"] == competing_rev

            browser.close()
    finally:
        _stop_uvicorn_subprocess(proc)
