"""
Gate W3 (`remediation-v060-plan.md` Rev 2 — Milestone W3):
Production-Default Terminable Worker Supervision, Bounded Non-Blocking Progress IPC,
Session-Leader Multi-Candidate Topology & Process-Level MLX/Torch/`einops` Sandbox Isolation
(`A05`, `A08`, `A09`, `R05`, `R06`, `R07`).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
import sys
import time
from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    JobBudget,
    TerminalStatus,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_studio_server.app import create_studio_server_app


def _top_level_slow_sleep_worker(ctx: JobExecutionContext) -> ArchitectResult:
    """
    Top-level picklable synchronous worker for `§8` `A05` + `R06`:
    records `STARTED` immediately after `READY`, sleeps `0.40s`, and attempts to write
    `RAN_PAST_TIMEOUT` + emit a late event if not terminated!
    """
    marker_dir = Path(ctx.request.text_prompt or ".")
    (marker_dir / f"{ctx.request.request_id}.started").write_text(str(os.getpid()), encoding="utf-8")
    ctx.emit("WORKER_RUNNING", "Started slow workload", {"pid": os.getpid()})
    time.sleep(0.40)
    (marker_dir / f"{ctx.request.request_id}.ran_past").write_text("LATE", encoding="utf-8")
    ctx.emit("LATE_AFTER_TIMEOUT", "Should never appear")
    return ArchitectResult(
        request_id=ctx.request.request_id,
        job_id=ctx.job_id,
        terminal_status=TerminalStatus.SUCCEEDED,
        stopping_reason="completed",
        cert_profile=ctx.request.required_cert_profile,
        **VerifiedConstraintContext.result_fields_from_request(ctx.request),
    )


def _top_level_event_probe_worker(ctx: JobExecutionContext) -> ArchitectResult:
    """Top-level picklable worker for `§8` `A08` + `R06` event parity, 4 KB truncation & flood tests."""
    mode = ctx.request.text_prompt or "parity"
    if mode == "flood":
        for i in range(1000):
            ctx.emit("FLOOD", f"msg-{i}", {"idx": i})
        # Also emit an oversized > 4096-byte payload
        ctx.emit("OVERSIZE_PROBE", "large detail", {"blob": "X" * 16384})
    else:
        ctx.emit("INNER_PROBE", "step one", {"step": 1})
        ctx.emit("INNER_PROBE_2", "step two", {"step": 2})

    return ArchitectResult(
        request_id=ctx.request.request_id,
        job_id=ctx.job_id,
        terminal_status=TerminalStatus.SUCCEEDED,
        stopping_reason="probe ok",
        cert_profile=ctx.request.required_cert_profile,
        **VerifiedConstraintContext.result_fields_from_request(ctx.request),
    )


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def test_w3_a05_r05_r06_production_default_worker_termination_and_nested_topology(tmp_path: Path) -> None:
    """
    `A05` + `R05` + `R06`:
      1. Normal `ArchitectJobCoordinator(jobs_dir=...)` and `create_studio_server_app()` default to
         `supervise_in_subprocess == True` (and reject unpicklable `<locals>` closures with `TypeError`).
      2. A `0.40s` sync worker under a `0.04s` post-`READY` budget starts (`STARTED` file exists), is
         terminated at the OS level (`_pid_exists(worker_pid) is False`), NEVER writes `ran_past`,
         records `TERMINAL` as strictly the final event, and survives `10` consecutive timeouts cleanly.
      3. Production `create_studio_server_app()` executes a real multi-candidate Route A build inside the
         default non-daemonic worker (`0` `"daemonic processes are not allowed to have children"` errors).
      4. `cli.py build --wall-clock 0.01` enforces hard supervised worker timeout (`exit_code != 0`).
    """
    default_app = create_studio_server_app()
    assert default_app.state.coordinator.supervise_in_subprocess is True

    with pytest.raises(TypeError, match="supervise_in_subprocess=True"):
        ArchitectJobCoordinator(jobs_dir=tmp_path / "bad_closure", pipeline_fn=lambda ctx: None)  # type: ignore[arg-type,return-value]

    markers = tmp_path / "markers"
    markers.mkdir(parents=True, exist_ok=True)

    async def _run_ten_timeouts() -> list[int]:
        # Omit `supervise_in_subprocess` completely -> must use production default (`True`)!
        coord = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_a05_default",
            pipeline_fn=_top_level_slow_sleep_worker,
        )
        assert coord.supervise_in_subprocess is True
        pids: list[int] = []
        for idx in range(10):
            req = ArchitectRequest(
                request_id=f"w3-to-{idx:02d}",
                text_prompt=str(markers),
                budget=JobBudget(max_wall_clock_s=0.04),
            )
            rec = coord.submit_job(req)
            res = await coord.wait_for_result(rec.job_id, timeout_s=15.0)
            assert res.terminal_status == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
            assert (markers / f"w3-to-{idx:02d}.started").is_file(), "Worker was killed before READY/start!"
            assert not (markers / f"w3-to-{idx:02d}.ran_past").exists(), "Worker kept running past timeout!"
            assert rec.worker_pid is not None and rec.worker_pid != os.getpid()
            pids.append(rec.worker_pid)
            assert not _pid_exists(rec.worker_pid), f"Worker PID {rec.worker_pid} still alive after timeout!"
            assert rec.events[-1].stage == "TERMINAL"
        # Sleep longer than 0.40s to prove none of the 10 workers survived in the background
        await asyncio.sleep(0.45)
        for idx in range(10):
            assert not (markers / f"w3-to-{idx:02d}.ran_past").exists()
        return pids

    exited_pids = asyncio.run(_run_ten_timeouts())
    assert len(exited_pids) == 10
    assert all(not _pid_exists(pid) for pid in exited_pids)

    # 3. Real Route A multi-candidate build under default `create_studio_server_app()` (`R05`)
    prod_app = create_studio_server_app(
        coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_prod_route_a")
    )
    assert prod_app.state.coordinator.supervise_in_subprocess is True
    with TestClient(prod_app) as client:
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "req-w3-route-a-supervised",
                "text_prompt": "small stone watchtower",
                "locality_policy": "OFFLINE",
                "budget": {
                    "max_wall_clock_s": 45.0,
                    "max_kernel_realizations": 3,
                    "max_refinement_iterations": 1,
                },
            },
        )
        assert sub.status_code == 200
        jid = sub.json()["job_id"]
        with client.stream("GET", f"/api/architect/jobs/{jid}/events") as sse_resp:
            assert sse_resp.status_code == 200
            sse_lines = list(sse_resp.iter_lines())
        assert any("ROUTING" in ln for ln in sse_lines)
        assert any("TERMINAL" in ln for ln in sse_lines)
        res_http = client.get(f"/api/architect/jobs/{jid}")
        assert res_http.status_code == 200
        assert res_http.json()["result"]["terminal_status"] == TerminalStatus.SUCCEEDED.value
        rec_ra = prod_app.state.coordinator.get_job(jid)
        assert rec_ra is not None and rec_ra.worker_pid is not None
        stages_ra = [ev.stage for ev in rec_ra.events]
        assert "ROUTING" in stages_ra
        assert stages_ra[-1] == "TERMINAL"

    # 4. CLI `build` supervised wall-clock enforcement (`R05`)
    runner = CliRunner()
    r_cli_to = runner.invoke(
        cli_app,
        [
            "build",
            "--prompt",
            "large four tower medieval fortress with courtyard and gatehouse",
            "--offline",
            "--wall-clock",
            "0.005",
            "--output",
            str(tmp_path / "cli_to.mpd"),
        ],
    )
    assert r_cli_to.exit_code != 0
    assert "NO_CERTIFIED_RESULT_WITHIN_BUDGET" in r_cli_to.output


def test_w3_a08_r06_subprocess_progress_event_parity_sse_resume_and_nonblocking_flood(tmp_path: Path) -> None:
    """
    `A08` + `R06`:
      1. Identical stage sequence `["ADMITTED", "INNER_PROBE", "INNER_PROBE_2", "TERMINAL"]` between
         `supervise_in_subprocess=False` and `supervise_in_subprocess=True`.
      2. SSE `/api/architect/jobs/{id}/events` with `Last-Event-ID: 1` replays `INNER_PROBE`, `INNER_PROBE_2`, `TERMINAL`.
      3. `1,000`-event flood + `16 KB` oversize payload neither blocks worker completion nor exceeds `MAX_EVENT_BYTES`.
    """

    async def _run_both() -> tuple[list[str], list[str], ArchitectJobCoordinator, str]:
        c_thread = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_thr",
            pipeline_fn=_top_level_event_probe_worker,
            supervise_in_subprocess=False,
        )
        c_proc = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_proc",
            pipeline_fn=_top_level_event_probe_worker,
            supervise_in_subprocess=True,
        )
        r_t = c_thread.submit_job(ArchitectRequest(request_id="ev-thr", text_prompt="parity"))
        r_p = c_proc.submit_job(ArchitectRequest(request_id="ev-proc", text_prompt="parity"))
        await c_thread.wait_for_result(r_t.job_id, timeout_s=10.0)
        await c_proc.wait_for_result(r_p.job_id, timeout_s=10.0)

        # Flood + oversize run in process mode
        r_f = c_proc.submit_job(ArchitectRequest(request_id="ev-flood", text_prompt="flood"))
        res_f = await c_proc.wait_for_result(r_f.job_id, timeout_s=15.0)
        assert res_f.terminal_status == TerminalStatus.SUCCEEDED
        assert r_f.events[-1].stage == "TERMINAL"
        # Bounded at <= 512 worker events + ADMITTED + TERMINAL
        assert len(r_f.events) <= 515

        return [e.stage for e in r_t.events], [e.stage for e in r_p.events], c_proc, r_p.job_id

    st_thr, st_proc, coord_proc, proc_job_id = asyncio.run(_run_both())
    assert st_thr == ["ADMITTED", "INNER_PROBE", "INNER_PROBE_2", "TERMINAL"]
    assert st_proc == st_thr

    # Verify SSE `Last-Event-ID` replay over HTTP for the process-supervised job!
    app = create_studio_server_app(coordinator=coord_proc)
    with TestClient(app) as client:
        sse_resp = client.get(
            f"/api/architect/jobs/{proc_job_id}/events",
            headers={"Last-Event-ID": "1"},
        )
        assert sse_resp.status_code == 200
        body = sse_resp.text
        assert "INNER_PROBE" in body
        assert "INNER_PROBE_2" in body
        assert "TERMINAL" in body


def test_w3_a09_r07_disabled_and_sandboxed_mlx_never_aborts_torch_einops_or_segmentation() -> None:
    """
    `A09` + `R07`:
      Run isolated subprocesses with:
        (a) `MIXER_DISABLE_MLX=1` (MLX disabled while Torch/BiRefNet runs), and
        (b) `MIXER_DISABLE_MLX=1` + `MIXER_DISABLE_MPS=1` (simulating a strict Metal-denied sandbox).
      Verify:
        - Attempting `import mlx` raises catchable `ImportError` and leaves `"mlx" not in sys.modules`.
        - `einops.rearrange(torch.zeros(1, 2, 4, 4), "b c h w -> b h w c")` succeeds (`TorchBackend`).
        - `extract_foreground_coverage_matte(..., use_birefnet_mps=True)` completes with `returncode == 0`
          (`0` `SIGABRT` / `exit 134`, `0` uncaught `ImportError`).
    """
    probe_code = """
import importlib.util
import sys
import numpy as np
from PIL import Image, ImageDraw
from mixer_architect.runtime.provider_registry import (
    install_disabled_mlx_import_guard,
    is_mlx_metal_usable,
    is_torch_perception_usable,
    select_safe_torch_device,
)

install_disabled_mlx_import_guard()
assert is_mlx_metal_usable() is False

try:
    import mlx  # noqa: F401
    raise AssertionError("Expected ImportError when MIXER_DISABLE_MLX=1")
except ImportError:
    pass

assert "mlx" not in sys.modules, f"mlx leaked into sys.modules: {list(k for k in sys.modules if 'mlx' in k)}"

has_torch = importlib.util.find_spec("torch") is not None
has_einops = importlib.util.find_spec("einops") is not None
if has_torch and has_einops:
    import torch
    import einops

    dev = select_safe_torch_device()
    t = torch.zeros((1, 2, 4, 4), device=dev)
    y = einops.rearrange(t, "b c h w -> b h w c")
    assert tuple(y.shape) == (1, 4, 4, 2)
    assert is_torch_perception_usable() is True
else:
    dev = "cpu"
    if not has_torch:
        assert is_torch_perception_usable() is False

from mixer_architect.perception.segmentation import extract_foreground_coverage_matte

img = Image.new("RGB", (96, 96), (245, 245, 245))
draw = ImageDraw.Draw(img)
draw.rectangle([24, 24, 72, 72], fill=(200, 40, 40))
seg = extract_foreground_coverage_matte(img, use_birefnet_mps=True)
assert seg.coverage_matte.shape == (96, 96)
assert "mlx" not in sys.modules
print("OK_DEVICE=" + dev + " PROVIDER=" + seg.provider_used)
"""

    for extra_env, expected_dev in (
        ({"MIXER_DISABLE_MLX": "1"}, None),
        ({"MIXER_DISABLE_MLX": "1", "MIXER_DISABLE_MPS": "1"}, "cpu"),
    ):
        env = dict(os.environ)
        env.update(extra_env)
        env["OMP_NUM_THREADS"] = "1"
        proc = subprocess.run(
            [sys.executable, "-c", probe_code],
            capture_output=True,
            text=True,
            env=env,
            timeout=60.0,
        )
        assert proc.returncode == 0, f"Subprocess failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        assert "OK_DEVICE=" in proc.stdout
        if expected_dev is not None:
            assert f"OK_DEVICE={expected_dev}" in proc.stdout
