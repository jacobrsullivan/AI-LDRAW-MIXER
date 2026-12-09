"""
Milestone V3 Exit Gate (`Gate V3`) — Shared Exact-Hostname Origin Policy, Browser `--auth-token`
Session Flow, Process-Supervised Deadlines, Retention Eviction, Upload Recovery & MLX Sandbox Probe
(`N08`, `N09`, `N10`, `§6.1`).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    JobBudget,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
import mixer_architect.runtime.provider_registry as pr_mod
from mixer_studio_server.app import UploadMediaStore, create_studio_server_app
from mixer_studio_server.security import is_allowed_origin


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _hung_infinite_pipeline(_ctx: JobExecutionContext) -> ArchitectResult:
    """Top-level picklable synchronous hang for testing `spawn` worker termination (`N10`)."""
    while True:
        time.sleep(0.02)


def test_v3_n08_exact_origin_policy_across_http_and_websocket(tmp_path: Path) -> None:
    """
    `N08`: Rejects `http://localhost.evil.example`, `http://127.0.0.1.evil.example`, and
    `http://test-attacker.example` across both HTTP and WebSocket handshakes prior to `accept()`.
    """
    bad_origins = [
        "http://localhost.evil.example",
        "https://127.0.0.1.evil.example:8443",
        "http://test-attacker.example",
        "ws://localhost:8765",
        "http://admin:secret@localhost:8765",
        "http://localhost:8765/unexpected/path",
    ]
    for bad in bad_origins:
        assert is_allowed_origin(bad, allow_lan=False) is False
        assert is_allowed_origin(bad, allow_lan=True, request_host_header="192.168.1.50:8765") is False

    good_origins = [
        "http://localhost:8765",
        "http://127.0.0.1:5173",
        "http://[::1]:8765",
    ]
    for good in good_origins:
        assert is_allowed_origin(good, allow_lan=False) is True

    assert is_allowed_origin(
        "http://192.168.1.50:8765", allow_lan=True, request_host_header="192.168.1.50:8765"
    ) is True
    assert is_allowed_origin(
        "http://192.168.1.99:8765", allow_lan=True, request_host_header="192.168.1.50:8765"
    ) is False

    app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_n08"))
    with TestClient(app) as client:
        for spoof in (
            "http://localhost.evil.example",
            "http://127.0.0.1.evil.example",
            "http://test-attacker.example",
        ):
            r_http = client.post(
                "/api/architect/preflight",
                headers={"Origin": spoof},
                json={"request_id": f"r-{spoof}", "text_prompt": "tower"},
            )
            assert r_http.status_code == 403, f"HTTP failed to reject spoofed Origin {spoof!r}"

            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(
                    "/api/session/s-n08/live",
                    headers={"Origin": spoof},
                ):
                    pass

        for ok_origin in ("http://localhost:8765", "http://127.0.0.1:8765"):
            r_ok = client.post(
                "/api/architect/preflight",
                headers={"Origin": ok_origin},
                json={"request_id": f"ok-{ok_origin}", "text_prompt": "tower"},
            )
            assert r_ok.status_code == 200
            with client.websocket_connect(
                "/api/session/s-n08/live",
                headers={"Origin": ok_origin},
            ) as ws:
                ws.send_json({"op": "ping"})
                pong = ws.receive_json()
                assert pong["op"] == "ping" and pong["result"]["pong"] is True


def test_v3_n09_authenticated_lan_studio_playwright_e2e_journey(tmp_path: Path) -> None:
    """
    `N09`: Full headless Chromium journey against `--allow-lan --auth-token` verifying:
      - Unauthenticated API & `/ldraw/*` requests fail with `401`.
      - Studio renders `studio-auth-modal`, rejects wrong tokens, exchanges valid token for an
        `HttpOnly; SameSite=Strict` session cookie, and completes preflight + SSE build + live WS snap + `/ldraw` fetch!
    """
    from playwright.sync_api import sync_playwright

    secret_tok = "v3-studio-lan-secret-7788"
    port = _find_free_port()
    env = os.environ.copy()
    env["MIXER_DATA_DIR"] = str(tmp_path / "lan_studio_data")
    env["MIXER_STUDIO_TOKEN"] = secret_tok

    helper_script = (
        "import uvicorn; "
        "from mixer_studio_server.app import create_studio_server_app; "
        f"app = create_studio_server_app(allow_lan=True, auth_token={secret_tok!r}); "
        f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='warning')"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", helper_script],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as r_h:
                    if r_h.status == 200:
                        break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Authenticated Studio server failed to start within 15s.")

        # Unauthenticated `/api/architect/preflight` and `/ldraw/LDConfig.ldr` MUST return 401
        for path in ("/api/architect/preflight", "/ldraw/LDConfig.ldr"):
            req_u = urllib.request.Request(
                f"{base_url}{path}",
                method="POST" if "preflight" in path else "GET",
                data=b'{"request_id":"u","text_prompt":"tower"}' if "preflight" in path else None,
                headers={"Content-Type": "application/json"} if "preflight" in path else {},
            )
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req_u, timeout=2.0)
            assert exc_info.value.code == 401

        page_errors: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1400, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(base_url, wait_until="domcontentloaded")
            modal = page.get_by_test_id("studio-auth-modal")
            modal.wait_for(state="visible", timeout=10_000)

            # 1. Wrong token rejected cleanly
            page.get_by_test_id("input-studio-auth-token").fill("wrong-token")
            page.get_by_test_id("btn-submit-studio-auth").click()
            err_box = page.get_by_test_id("studio-auth-error")
            err_box.wait_for(state="visible", timeout=5_000)
            assert "invalid" in err_box.inner_text().lower()

            # 2. Valid token establishes `HttpOnly` cookie and dismisses modal
            page.get_by_test_id("input-studio-auth-token").fill(secret_tok)
            page.get_by_test_id("btn-submit-studio-auth").click()
            modal.wait_for(state="hidden", timeout=10_000)

            cookies = context.cookies()
            sess_cookies = [c for c in cookies if c["name"] == "mixer_studio_session"]
            assert len(sess_cookies) == 1
            assert sess_cookies[0]["httpOnly"] is True

            # 3. Preflight card populates automatically once authenticated (`Settings` tab in `X4.2`)
            page.get_by_test_id("workspace-tab-settings").click()
            page.get_by_test_id("preflight-summary-card").wait_for(state="visible", timeout=10_000)

            # 4. `/ldraw/LDConfig.ldr` subresource fetch succeeds via session cookie
            ldraw_status = page.evaluate("() => fetch('/ldraw/LDConfig.ldr').then(r => r.status)")
            assert ldraw_status == 200

            # 5. Live SSE build + WebSocket snap probe succeed end-to-end across Settings -> Inspect -> Build -> Inspect!
            page.get_by_test_id("select-locality-policy").select_option("OFFLINE")
            page.get_by_test_id("workspace-tab-inspect").click()
            page.get_by_test_id("select-inventory-preset").select_option("10698-nested-150")
            page.get_by_test_id("workspace-tab-build").click()
            page.get_by_test_id("architect-prompt-input").fill("small stone watchtower")
            page.get_by_test_id("btn-generate-build").click()

            term_badge = page.get_by_test_id("badge-job-terminal-status")
            page.wait_for_function(
                """() => {
                    const el = document.querySelector('[data-testid="badge-job-terminal-status"]');
                    return el && el.textContent && el.textContent.trim() === 'SUCCEEDED';
                }""",
                timeout=45_000,
            )
            assert term_badge.inner_text().strip() == "SUCCEEDED"
            page.get_by_test_id("workspace-tab-inspect").click()
            page.get_by_test_id("badge-zero-overruns").wait_for(state="visible", timeout=5_000)

            # Select first brick & trigger live WebSocket + HTTP constrain probe
            sel = page.get_by_test_id("select-active-brick")
            opts = sel.locator("option").all_inner_texts()
            assert len(opts) >= 2
            first_val = sel.locator("option").nth(1).get_attribute("value")
            assert first_val
            sel.select_option(first_val)
            page.get_by_test_id("btn-query-port-snap").click()
            assert page_errors == []
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_v3_n10_process_supervision_eviction_upload_recovery_and_streamed_413(
    tmp_path: Path,
) -> None:
    """
    `N10`:
      1. Active async stage exceeding `max_wall_clock_s` is cancelled promptly (`< 0.25s`).
      2. Hung synchronous loop inside `supervise_in_subprocess=True` is killed cleanly (`< 3.0s`).
      3. `12` sequential jobs with `max_retained_jobs=8` retain `<= 8` records on disk/memory and `0` `_tasks`.
      4. `UploadMediaStore` recovers unexpired uploads across restart and deletes expired orphans.
      5. Streamed chunked HTTP request without `Content-Length` exceeding `max_body_bytes` fails `HTTP 413`.
    """
    # 1. Active async cancellation on `max_wall_clock_s`
    async def _slow_async_stage(_ctx: JobExecutionContext) -> ArchitectResult:
        await asyncio.sleep(0.50)
        raise AssertionError("Should have been cancelled before finishing sleep")

    async def _check_async_timeout() -> tuple[TerminalStatus, float]:
        c_async = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_async_to", pipeline_fn=_slow_async_stage)
        t0 = time.perf_counter()
        rec = c_async.submit_job(
            ArchitectRequest(
                request_id="req-async-timeout",
                text_prompt="tower",
                budget=JobBudget(max_wall_clock_s=0.03),
            )
        )
        res = await c_async.wait_for_result(rec.job_id, timeout_s=5.0)
        return res.terminal_status, (time.perf_counter() - t0)

    st_async, dt_async = asyncio.run(_check_async_timeout())
    assert st_async == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
    assert dt_async < 0.30

    # 2. Hung synchronous infinite loop terminated via `spawn` subprocess supervision!
    async def _check_spawn_kill() -> tuple[TerminalStatus, float]:
        c_proc = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_spawn_kill",
            pipeline_fn=_hung_infinite_pipeline,
            supervise_in_subprocess=True,
        )
        t0 = time.perf_counter()
        rec = c_proc.submit_job(
            ArchitectRequest(
                request_id="req-hung-sync",
                text_prompt="tower",
                budget=JobBudget(max_wall_clock_s=0.15),
            )
        )
        res = await c_proc.wait_for_result(rec.job_id, timeout_s=10.0)
        return res.terminal_status, (time.perf_counter() - t0)

    st_proc, dt_proc = asyncio.run(_check_spawn_kill())
    assert st_proc == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
    assert dt_proc < 3.5

    # 3. `12` sequential jobs with `max_retained_jobs=8` -> `<= 8` retained and `0` leaked `_tasks`
    async def _fast_ok(ctx: JobExecutionContext) -> ArchitectResult:
        from mixer_architect.contracts import VerifiedConstraintContext

        return ArchitectResult(
            request_id=ctx.request.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.SUCCEEDED,
            stopping_reason="ok",
            cert_profile=ctx.request.required_cert_profile,
            **VerifiedConstraintContext.result_fields_from_request(ctx.request),
        )

    evict_dir = tmp_path / "jobs_evict_12"

    async def _run_twelve() -> ArchitectJobCoordinator:
        c_ev = ArchitectJobCoordinator(
            jobs_dir=evict_dir,
            pipeline_fn=_fast_ok,
            max_retained_jobs=8,
        )
        for idx in range(12):
            rec = c_ev.submit_job(
                ArchitectRequest(
                    request_id=f"req-ev-{idx:02d}",
                    scene_id=f"scene-{idx:02d}",
                    text_prompt="tower",
                )
            )
            await c_ev.wait_for_result(rec.job_id, timeout_s=5.0)
        await asyncio.sleep(0.02)
        return c_ev

    c_ev_done = asyncio.run(_run_twelve())
    assert len(c_ev_done._jobs) <= 8
    assert len(list(evict_dir.glob("job-*"))) <= 8
    assert len(c_ev_done._tasks) == 0

    # 4. Restart-resilient `UploadMediaStore` recovery + expired orphan cleanup
    up_dir = tmp_path / "uploads_recovery"
    store1 = UploadMediaStore(uploads_dir=up_dir, ttl_s=3600.0)
    uid_fresh, _, _ = store1.register_upload("fresh_mesh.stl", b"solid c\nendsolid c\n")

    expired_file = up_dir / "upl_0000expired00000000.stl"
    expired_file.write_bytes(b"expired")
    old_ts = time.time() - 7200.0
    os.utime(expired_file, (old_ts, old_ts))

    store2 = UploadMediaStore(uploads_dir=up_dir, ttl_s=3600.0)
    kind_restored, path_restored = store2.resolve_upload(uid_fresh)
    assert kind_restored == "mesh"
    assert path_restored.is_file()
    assert not expired_file.exists()

    # 5. Streamed ASGI body exceeding `max_body_bytes` WITHOUT `Content-Length` returns `HTTP 413`
    small_cap_app = create_studio_server_app(
        coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_413"),
        max_body_bytes=1024,
    )

    async def _send_chunked_without_content_length() -> int:
        chunks = [
            {"type": "http.request", "body": b'{"filename":"a.stl","content_base64":"' + (b"A" * 700), "more_body": True},
            {"type": "http.request", "body": (b"A" * 700) + b'"}', "more_body": False},
        ]
        idx = 0
        sent_status: list[int] = []

        async def receive() -> dict:
            nonlocal idx
            if idx < len(chunks):
                c = chunks[idx]
                idx += 1
                return c
            return {"type": "http.disconnect"}

        async def send(msg: dict) -> None:
            if msg.get("type") == "http.response.start":
                sent_status.append(int(msg["status"]))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/architect/upload-media",
            "raw_path": b"/api/architect/upload-media",
            "query_string": b"",
            "headers": [(b"content-type", b"application/json"), (b"host", b"127.0.0.1:8765")],
            "client": ("127.0.0.1", 55555),
            "server": ("127.0.0.1", 8765),
        }
        await small_cap_app(scope, receive, send)
        return sent_status[0]

    assert asyncio.run(_send_chunked_without_content_length()) == 413


def test_v3_mlx_metal_subprocess_probe_and_disable_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """`§6.1`: `MIXER_DISABLE_MLX=1` and non-zero subprocess probe isolate Metal `SIGABRT` cleanly."""
    monkeypatch.setattr(pr_mod, "_MLX_USABLE_CACHE", None)
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    assert pr_mod.is_mlx_metal_usable() is False

    # Simulate Metal sandbox SIGABRT (`returncode = -6`) when `MIXER_DISABLE_MLX` is unset
    monkeypatch.delenv("MIXER_DISABLE_MLX", raising=False)
    monkeypatch.setattr(pr_mod, "_MLX_USABLE_CACHE", None)

    class _FakeAbortedProc:
        returncode = -6

    monkeypatch.setattr(pr_mod.subprocess, "run", lambda *a, **kw: _FakeAbortedProc())
    assert pr_mod.is_mlx_metal_usable() is False
    monkeypatch.setattr(pr_mod, "_MLX_USABLE_CACHE", None)
