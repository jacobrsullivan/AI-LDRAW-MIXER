"""
Milestone M2 Exit Gate (`Gate M2`) — SSE Framing/Resume, Neural Route A (`use_local_mlx`) & Thread-Safe Warm Physics.

Covers findings `F11`, `F12`, and `F13` from `assessment-20Nov.md`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from types import SimpleNamespace
from typing import Any, Dict, List

from fastapi.testclient import TestClient
import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    JobBudget,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_studio_server.app import create_studio_server_app
from mixer_studio_server.ws_session import ConstrainSnapRequest


def test_f11_public_route_a_wires_local_mlx_macro_selection_and_discloses_providers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """
    `F11`: Public Route A with `LOCAL_ONLY` passes `use_local_mlx=True`, honors LLM-selected `macro_id`
    (changing realized geometry vs rule-router default!), uses `max_tokens=768`, and records `active_providers`.
    """
    import hashlib
    import sys
    import mixer_architect.dsl.llm_synthesizer as ls
    from mixer_architect.runtime.provider_registry import ProviderCapabilityDescriptor

    # Create mock cached model hub directory at the exact pinned revision + mocked config_sha256
    fake_data = tmp_path / "mixer_data"
    pinned_qwen_sha = "defcdea7cc7a4b0858fea563cbbce171d328e457"
    snap_q = (
        fake_data
        / "models/hub/models--mlx-community--Qwen3-VL-8B-Instruct-4bit/snapshots"
        / pinned_qwen_sha
    )
    snap_q.mkdir(parents=True, exist_ok=True)
    mock_cfg_bytes = b'{"mock_qwen3_vl_config": true}'
    (snap_q / "config.json").write_bytes(mock_cfg_bytes)
    mock_cfg_sha = hashlib.sha256(mock_cfg_bytes).hexdigest()
    monkeypatch.delenv("AI_LDRAW_MIXER_DATA_DIR", raising=False)
    monkeypatch.setenv("MIXER_DATA_DIR", str(fake_data))
    monkeypatch.setattr(
        ProviderCapabilityDescriptor,
        "get_asset_pin",
        lambda self, repo_id: (self.primary_pinned_revision, mock_cfg_sha),
    )
    monkeypatch.setattr(
        ProviderCapabilityDescriptor,
        "primary_config_sha256",
        property(lambda self: mock_cfg_sha),
    )

    observed_max_tokens: List[int] = []

    # Mock `mlx_vlm` so this test verifies exact orchestration & macro-selection wiring deterministically
    # on both Apple Silicon and x86_64 Linux without requiring Metal GPU access in sandboxed runners.
    fake_mlx_vlm = SimpleNamespace(
        generate=lambda model, proc, prompt, max_tokens=160, temp=0.0, verbose=False: (
            observed_max_tokens.append(int(max_tokens))
            or SimpleNamespace(
                text=json.dumps(
                    {
                        "mode": "macro",
                        "macro_id": "stepped_ziggurat",
                        "has_entrance": True,
                    }
                )
            )
        ),
        load=lambda path: (SimpleNamespace(config={}), SimpleNamespace()),
    )
    fake_prompt_utils = SimpleNamespace(
        apply_chat_template=lambda proc, cfg, msg, num_images=0: msg,
    )
    monkeypatch.setitem(sys.modules, "mlx_vlm", fake_mlx_vlm)
    monkeypatch.setitem(sys.modules, "mlx_vlm.prompt_utils", fake_prompt_utils)
    ls._MLX_MODEL_CACHE.clear()

    # Prompt intentionally omits regex keywords like "ziggurat" so rule-based OFFLINE selects `walled_courtyard`,
    # whereas `LOCAL_ONLY` uses the MLX LLM's `"macro_id": "stepped_ziggurat"` selection!
    prompt = "Build an ancient ceremonial sanctuary"

    req_offline = ArchitectRequest(
        request_id="req-f11-offline",
        text_prompt=prompt,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_wall_clock_s=60.0, max_kernel_realizations=2, max_refinement_iterations=1),
    )
    res_offline = execute_architect_pipeline(JobExecutionContext(job_id="job-f11-off", request=req_offline))
    assert res_offline.terminal_status == TerminalStatus.SUCCEEDED
    assert res_offline.active_providers.get("intent_and_dsl") == "rule_based_offline_dsl"

    # Now submit via public HTTP `POST /api/architect/jobs` with `locality_policy="LOCAL_ONLY"` (in-process for sys.modules mock)
    app = create_studio_server_app(
        coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_f11", supervise_in_subprocess=False)
    )
    with TestClient(app) as client:
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "req-f11-local-mlx",
                "text_prompt": prompt,
                "locality_policy": "LOCAL_ONLY",
                "budget": {
                    "max_wall_clock_s": 60.0,
                    "max_kernel_realizations": 2,
                    "max_refinement_iterations": 1,
                    "max_total_llm_vlm_calls": 4,
                },
            },
        )
        assert sub.status_code == 200
        job_id = sub.json()["job_id"]

        deadline = time.time() + 60.0
        res_local: Dict[str, Any] = {}
        while time.time() < deadline:
            jr = client.get(f"/api/architect/jobs/{job_id}").json()
            if jr["state"] == "TERMINAL":
                res_local = jr["result"]
                break
            time.sleep(0.05)

    assert res_local["terminal_status"] == "SUCCEEDED"
    assert res_local["active_providers"]["intent_and_dsl"] == "qwen3_vl_8b_mlx"
    assert 768 in observed_max_tokens
    # Realized MPD geometry differs from rule-based `walled_courtyard` because `stepped_ziggurat` was instantiated!
    assert res_local["mpd_text"] != res_offline.mpd_text


def test_f12_sse_default_message_frames_and_last_event_id_resume(tmp_path: Path) -> None:
    """`F12`: SSE endpoint emits default `message` frames (`EventSource.onmessage`) + honors `Last-Event-ID`."""
    app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_f12"))
    with TestClient(app) as client:
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "req-f12-sse",
                "text_prompt": "Build a small stone cottage with a red gable roof",
                "locality_policy": "OFFLINE",
                "budget": {"max_wall_clock_s": 20.0, "max_kernel_realizations": 2, "max_refinement_iterations": 1},
            },
        )
        job_id = sub.json()["job_id"]

        # Wait until terminal so event log has multiple stages (ADMITTED, ROUTING, PORTFOLIO_REALIZING, TERMINAL)
        deadline = time.time() + 15.0
        while time.time() < deadline:
            if client.get(f"/api/architect/jobs/{job_id}").json()["state"] == "TERMINAL":
                break
            time.sleep(0.05)

        raw_sse = client.get(f"/api/architect/jobs/{job_id}/events").text
        # Must include unnamed default event frames (`id:` + `data:` without custom `event:`) AND `event: stage_event`
        assert "event: stage_event" in raw_sse
        blocks = [b.strip() for b in raw_sse.replace("\r\n", "\n").split("\n\n") if b.strip()]
        unnamed_payloads = [
            json.loads(next(ln[5:].strip() for ln in blk.splitlines() if ln.startswith("data:")))
            for blk in blocks
            if not any(ln.startswith("event:") for ln in blk.splitlines())
            and any(ln.startswith("data:") for ln in blk.splitlines())
        ]
        stages_seen = [p["stage"] for p in unnamed_payloads]
        assert "ADMITTED" in stages_seen
        assert "TERMINAL" in stages_seen
        assert len(unnamed_payloads) >= 3

        # Reconnect with `Last-Event-ID: 2` and verify only events with `seq > 2` are replayed!
        resumed_sse = client.get(
            f"/api/architect/jobs/{job_id}/events",
            headers={"Last-Event-ID": "2"},
        ).text
        resumed_blocks = [b.strip() for b in resumed_sse.replace("\r\n", "\n").split("\n\n") if b.strip()]
        resumed_seqs = [
            json.loads(next(ln[5:].strip() for ln in blk.splitlines() if ln.startswith("data:")))["seq"]
            for blk in resumed_blocks
            if any(ln.startswith("data:") for ln in blk.splitlines())
        ]
        assert all(seq > 2 for seq in resumed_seqs)


def test_f13_honest_peak_utilization_and_thread_safe_concurrent_constrain_trials(tmp_path: Path) -> None:
    """`F13`: Warm session reads genuine `peak_utilization` and guards concurrent `constrain` trials safely."""
    app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_f13"))
    mgr = app.state.session_manager

    # Build a cantilevered 4-course 2-stud-stepped overhang (X = 0, 40, 80, 120) so overturning tension is strictly > 0
    cantilever_mpd = (
        "0 FILE cantilever.ldr\n"
        "0 !MIXER_INST c0\n"
        "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 !MIXER_INST c1\n"
        "1 71 40 -48 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 !MIXER_INST c2\n"
        "1 71 80 -72 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 !MIXER_INST c3\n"
        "1 4 120 -96 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n"
    )
    cert = mgr.sync_scene(
        "s-cantilever",
        cantilever_mpd,
        FoundationPolicySpec.CLUTCHED_BASEPLATE,
        expected_base_revision="EXPECT_SCENE_ABSENT",
    )
    assert cert["reconstruction_valid"] is True
    assert cert["is_stable"] is True
    assert cert["utilization_available"] is True
    assert cert["peak_utilization"] > 0.0

    # Fire 16 concurrent `constrain_snap_candidates` calls across threads on the same `s-cantilever` session
    def _trial_worker(idx: int) -> Dict[str, Any]:
        req = ConstrainSnapRequest(
            part_id="3003",
            color_id=14,
            near_pos_ldu=(float((idx % 3) * 20), 0.0, 72.0),
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            require_solver_eval=True,
            max_candidates=2,
        )
        return mgr.constrain_snap_candidates("s-cantilever", req)

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_trial_worker, range(16)))

    assert len(outcomes) == 16
    for out in outcomes:
        assert out["base_scene_valid"] is True
        assert isinstance(out["candidates"], list)
        for cand in out["candidates"]:
            assert cand["validation_mode"] in ("SOLVER_CERTIFIED", "GEOMETRIC_EXACT")

    # Confirm trial placements left exact original `num_parts == 4` with zero leaked trial bricks!
    sess_after = mgr._sessions["s-cantilever"]
    assert int(sess_after.assembly.num_parts) == 4
