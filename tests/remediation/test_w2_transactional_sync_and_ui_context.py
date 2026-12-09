"""
Gate W2 (`remediation-v060-plan.md` Rev 2 — Milestone W2):
Transactional Scene + Warm-Physics Publication & Coordinator Lockstep Invalidation (`A03`, `§6.1`).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from fastapi.testclient import TestClient
import pytest

from mixer_architect.contracts import (
    ArchitectResult,
    FoundationPolicySpec,
    TerminalStatus,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.identity_and_locks import EXPECT_SCENE_ABSENT, SceneRevisionStore
import mixer_studio_server.ws_session as ws_mod
from mixer_studio_server.app import create_studio_server_app
from mixer_studio_server.ws_session import StudioPhysicsSessionManager


def _single_brick_mpd(x_ldu: int) -> str:
    return (
        "0 FILE probe.ldr\n"
        "0 !MIXER_INST p_0000\n"
        f"1 4 {x_ldu} 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n"
    )


def test_w2_a03_mandatory_sync_cas_blocks_unconditional_rollback(tmp_path: Path) -> None:
    """
    `A03` Part 1:
      1. Omitting `expected_base_revision` on `POST /api/session/{id}/sync` returns `HTTP 422`.
      2. Syncing `X=0` (`EXPECT_SCENE_ABSENT`) -> `X=80` (`rev0`), then re-sending `X=0` with
         omitted, `"EXPECT_SCENE_ABSENT"`, or stale revision fails (`422` / `409`) and leaves BOTH
         `SceneRevisionStore` and `StudioPhysicsSessionManager` at `X=80`!
    """
    coord = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_w2_cas", supervise_in_subprocess=False)
    app = create_studio_server_app(coordinator=coord)

    mpd_0 = _single_brick_mpd(0)
    mpd_80 = _single_brick_mpd(80)

    with TestClient(app) as client:
        # 1. Missing `expected_base_revision` -> 422
        r_missing = client.post("/api/session/s-a03/sync", json={"mpd_text": mpd_0})
        assert r_missing.status_code == 422

        # 2. Initial sync at X=0 with EXPECT_SCENE_ABSENT -> 200
        r0 = client.post(
            "/api/session/s-a03/sync",
            json={
                "mpd_text": mpd_0,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": EXPECT_SCENE_ABSENT,
            },
        )
        assert r0.status_code == 200
        rev0 = r0.json()["scene_revision"]

        # 3. Advance to X=80 with expected_base_revision=rev0 -> 200
        r80 = client.post(
            "/api/session/s-a03/sync",
            json={
                "mpd_text": mpd_80,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": rev0,
            },
        )
        assert r80.status_code == 200
        rev80 = r80.json()["scene_revision"]
        assert rev80 != rev0

        # 4. Late older X=0 arriving without revision (422), with EXPECT_SCENE_ABSENT (409), or with rev0 (409)
        assert client.post("/api/session/s-a03/sync", json={"mpd_text": mpd_0}).status_code == 422

        r_dup_absent = client.post(
            "/api/session/s-a03/sync",
            json={
                "mpd_text": mpd_0,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": EXPECT_SCENE_ABSENT,
            },
        )
        assert r_dup_absent.status_code == 409
        assert r_dup_absent.json()["detail"]["current_scene_revision"] == rev80

        r_late_old = client.post(
            "/api/session/s-a03/sync",
            json={
                "mpd_text": mpd_0,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": rev0,
            },
        )
        assert r_late_old.status_code == 409

        # Authoritative revision, warm session, GET /state, and /certify ALL remain at X=80 (`rev80`)!
        assert coord.revision_store.get_current_revision("s-a03") == rev80
        warm = app.state.session_manager.get_session("s-a03")
        assert warm is not None and warm.scene_revision == rev80
        assert "1 4 80 0 0" in warm.stamped_mpd_text

        st = client.get("/api/session/s-a03/state").json()
        assert st["exists"] is True and st["scene_revision"] == rev80
        cert = client.post("/api/session/s-a03/certify", json={"foundation_policy": "TABLE_FRICTION_ONLY"}).json()
        assert cert["scene_revision"] == rev80


def test_w2_a03_interleaved_exposure_pause_eliminates_split_publication(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Exact `§8` `A03` split-publication reproduction probe:
      - Seed `X=0` -> `rev0`.
      - Pause Sync A (`X=80`, `expected_base_revision=rev0`) inside `compute_core_skin_exposure_map`.
      - While Sync A is paused, run Sync B (`X=160`, `expected_base_revision=rev0`) to completion (`rev160`).
      - Release Sync A (`X=80`): Sync A MUST fail CAS (`409`) and MUST NOT overwrite `_sessions[scene_id]`.
      - Both `SceneRevisionStore` and `StudioPhysicsSessionManager` equal `rev160` (`X=160`).
    """
    rev_store = SceneRevisionStore()
    mgr = StudioPhysicsSessionManager(revision_store=rev_store)

    mpd_0 = _single_brick_mpd(0)
    mpd_80 = _single_brick_mpd(80)
    mpd_160 = _single_brick_mpd(160)

    s0 = mgr.sync_scene("s-split", mpd_0, FoundationPolicySpec.TABLE_FRICTION_ONLY, EXPECT_SCENE_ABSENT)
    rev0 = s0["scene_revision"]

    orig_exposure = ws_mod.compute_core_skin_exposure_map
    entered_x80 = threading.Event()
    release_x80 = threading.Event()

    def _hooked_exposure(assembly: object, stamped_mpd_text: str) -> dict[str, str]:
        if "1 4 80 0 0" in stamped_mpd_text and not entered_x80.is_set():
            entered_x80.set()
            assert release_x80.wait(timeout=5.0)
        return orig_exposure(assembly, stamped_mpd_text)

    monkeypatch.setattr(ws_mod, "compute_core_skin_exposure_map", _hooked_exposure)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_80 = pool.submit(
            mgr.sync_scene, "s-split", mpd_80, FoundationPolicySpec.TABLE_FRICTION_ONLY, rev0
        )
        assert entered_x80.wait(timeout=5.0)

        # While X=80 is paused in Phase 1, X=160 commits rev0 -> rev160!
        res_160 = mgr.sync_scene("s-split", mpd_160, FoundationPolicySpec.TABLE_FRICTION_ONLY, rev0)
        rev160 = res_160["scene_revision"]
        assert rev160 != rev0

        release_x80.set()
        with pytest.raises(Exception) as exc_info:
            fut_80.result(timeout=5.0)
        assert getattr(exc_info.value, "status_code", None) == 409

    # Zero split publication: authoritative store, warm session, and certify_scene all report rev160 (X=160)!
    assert rev_store.get_current_revision("s-split") == rev160
    warm_after = mgr.get_session("s-split")
    assert warm_after is not None
    assert warm_after.scene_revision == rev160
    assert "1 4 160 0 0" in warm_after.stamped_mpd_text
    cert_after = mgr.certify_scene("s-split", FoundationPolicySpec.TABLE_FRICTION_ONLY)
    assert cert_after["scene_revision"] == rev160


def test_w2_a03_coordinator_commit_atomically_invalidates_and_refreshes_warm_session(tmp_path: Path) -> None:
    """
    `A03` Part 3: When `ArchitectJobCoordinator` commits a certified build/edit revision onto `scene_id`,
    `StudioPhysicsSessionManager` never retains the stale pre-job `WarmSceneSession`.
    """
    mpd_0 = _single_brick_mpd(0)
    mpd_160 = _single_brick_mpd(160)

    def _job_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
        return ArchitectResult(
            request_id=ctx.request.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.SUCCEEDED,
            stopping_reason="built X=160",
            cert_profile=ctx.request.required_cert_profile,
            mpd_text=mpd_160,
            **VerifiedConstraintContext.result_fields_from_request(ctx.request),
        )

    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "jobs_w2_coord",
        pipeline_fn=_job_pipeline,
        supervise_in_subprocess=False,
    )
    app = create_studio_server_app(coordinator=coord)

    with TestClient(app) as client:
        r0 = client.post(
            "/api/session/s-coord/sync",
            json={
                "mpd_text": mpd_0,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": EXPECT_SCENE_ABSENT,
            },
        ).json()
        rev0 = r0["scene_revision"]
        assert app.state.session_manager.get_session("s-coord").scene_revision == rev0

        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "req-w2-coord-1",
                "scene_id": "s-coord",
                "text_prompt": "move brick to X=160",
                "base_scene_revision": rev0,
                "locality_policy": "OFFLINE",
            },
        )
        job_id = sub.json()["job_id"]

        import asyncio

        res_job = asyncio.run(coord.wait_for_result(job_id, timeout_s=5.0))
        assert res_job.terminal_status == TerminalStatus.SUCCEEDED
        new_rev = res_job.new_scene_revision
        assert new_rev and new_rev != rev0

        # Immediately—even BEFORE browser sends a follow-up /sync—warm session & /certify match `new_rev`!
        warm_now = app.state.session_manager.get_session("s-coord")
        assert warm_now is not None
        assert warm_now.scene_revision == new_rev
        assert "1 4 160 0 0" in warm_now.stamped_mpd_text

        cert_now = client.post("/api/session/s-coord/certify", json={"foundation_policy": "TABLE_FRICTION_ONLY"}).json()
        assert cert_now["scene_revision"] == new_rev
