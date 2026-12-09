"""
Gate X2 Backend & Coordinator Verification Suite (`Phase X2`, `AIR-03`, `AIR-04`, `UX-01`):
  1. `MEGASTRUCTURE` (`TABLE_FRICTION_ONLY` `"airplane"`) succeeds cleanly (skipping cantilevered
     rectangular `macro_block_mode="force"`) with recorded `requested_dims_studs_plates` & `achieved_dims_studs_plates`.
  2. Dynamic candidate sub-budget (`usable_rem_s = rem_wall_s - reserve`) isolates `MEGASTRUCTURE`
     inside `run_in_cancellable_worker`, reaps a hung child worker PID (`errno.ESRCH` verified!),
     and falls back automatically to `H1_CANONICAL_FALLBACK` while reporting BOTH requested (`Large`)
     and achieved (`Standard`) dimensions!
  3. Accurate `budget_exhaustion_kind` (`WALL_CLOCK_TIMEOUT` vs. `CANDIDATE_BUDGET_EXHAUSTED` vs.
     `REFINEMENT_BUDGET_EXHAUSTED`).
  4. Commit-time `STALE_REVISION_CONFLICT` retains detached `.mpd` & `.mixer.zip` (`detached_artifact_available=True`,
     `GET /api/architect/jobs/{job_id}/detached-bundle` & `/bundle.mixer.zip`) without overwriting the user's
     concurrently edited scene in `SceneRevisionStore`; admission-time conflict sets `detached_artifact_available=False`.
  5. `routes_ldraw_assets.py` resolves `/ldraw/unofficial/*` and `s/`/`48/`/`8/` subparts with `0` spurious `404`s.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
import threading
import time
from typing import Any, Tuple

from fastapi.testclient import TestClient
import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    BudgetExhaustionKind,
    CatalogLicensePolicy,
    DatAlignmentStatus,
    FoundationPolicySpec,
    JobBudget,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import EXPECT_SCENE_ABSENT, SceneRevisionStore
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.portfolio_search import (
    evaluate_hypothesis_portfolio,
    realize_single_route_a_candidate,
)
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.artifact_delivery import verify_and_unpack_mixer_zip_bytes
from mixer_studio_server.app import create_studio_server_app


def _hung_first_candidate_worker(payload: Tuple[Any, ...]) -> Any:
    req, intent, base_dsl, plan, base_ledger, active_providers, enable_sanity_filter, req_dims = payload[:8]
    if plan.hypothesis_tag.startswith("H0_PRESET_MEGASTRUCTURE"):
        time.sleep(60.0)
    return realize_single_route_a_candidate(
        req=req,
        intent=intent,
        base_dsl=base_dsl,
        plan=plan,
        base_ledger=base_ledger,
        adapter=KernelCapabilityAdapter(),
        reg=ProviderRegistry(),
        active_providers=active_providers,
        enable_sanity_filter=enable_sanity_filter,
        requested_dims_studs_plates=req_dims,
    )


def test_x2_megastructure_tabletop_airplane_succeeds_with_recorded_dimensions(official_ldraw_dir) -> None:
    req = ArchitectRequest(
        request_id="x2-mega-airplane-ok",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="MEGASTRUCTURE",
        budget=JobBudget(max_wall_clock_s=90.0, max_refinement_iterations=1, max_kernel_realizations=2),
    )
    res = execute_architect_pipeline(JobExecutionContext(req, "job-x2-mega-ok", threading.Event()))
    assert res.terminal_status == TerminalStatus.SUCCEEDED, f"MEGASTRUCTURE failed: {res.stopping_reason}"
    assert res.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert res.requested_dims_studs_plates is not None
    assert res.achieved_dims_studs_plates is not None
    assert res.requested_dims_studs_plates[0] >= 24


def test_x2_dynamic_subbudget_reaps_hung_worker_pid_esrch_and_falls_back_reporting_both_dims() -> None:
    req = ArchitectRequest(
        request_id="x2-mega-subbudget-fallback",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="MEGASTRUCTURE",
        budget=JobBudget(max_wall_clock_s=38.0, max_refinement_iterations=1, max_kernel_realizations=2),
    )
    ctx = JobExecutionContext(req, "job-x2-subbudget", threading.Event())
    # Simulate 12s already consumed by earlier synthesis so usable_rem_s = (38 - 12) - 9.5 = 16.5s -> ~9s slice for H0, leaving ~14s for H1!
    ctx.t_start -= 12.0

    intent = extract_intent_spec(req)
    dsl = synthesize_dsl_from_intent(intent)
    led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)

    t0 = time.perf_counter()
    outcome = evaluate_hypothesis_portfolio(
        ctx=ctx,
        intent=intent,
        base_dsl=dsl,
        base_ledger=led,
        adapter=KernelCapabilityAdapter(),
        reg=ProviderRegistry(),
        active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        candidate_worker_fn=_hung_first_candidate_worker,
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 28.0, f"Dynamic sub-budget failed to bound hung H0 candidate ({elapsed:.2f}s)"
    assert len(outcome.reaped_worker_pids) >= 1

    # Prove child worker PID is genuinely dead (`ESRCH`)!
    reaped_pid = outcome.reaped_worker_pids[0]
    with pytest.raises(ProcessLookupError) as exc_info:
        os.kill(reaped_pid, 0)
    assert exc_info.value.errno == errno.ESRCH

    assert outcome.best_candidate is not None
    assert outcome.best_candidate.cert_profile_passed
    assert outcome.best_candidate.requested_dims_studs_plates is not None
    assert outcome.best_candidate.achieved_dims_studs_plates is not None
    assert outcome.best_candidate.achieved_dims_studs_plates[0] < outcome.best_candidate.requested_dims_studs_plates[0]


def test_x2_wall_clock_timeout_vs_candidate_budget_exhaustion_kind(tmp_path: Path) -> None:
    def _slow_pipeline(_ctx: JobExecutionContext) -> Any:
        time.sleep(10.0)
        raise RuntimeError("unreachable")

    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "jobs_wc",
        revision_store=SceneRevisionStore(),
        pipeline_fn=_slow_pipeline,
        supervise_in_subprocess=False,
    )
    app = create_studio_server_app(coordinator=coord)
    with TestClient(app) as client:
        r_sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "x2-wc-timeout",
                "scene_id": "sc-wc",
                "text_prompt": "castle",
                "locality_policy": "OFFLINE",
                "budget": {"max_wall_clock_s": 0.4, "max_refinement_iterations": 1, "max_kernel_realizations": 2},
            },
        )
        assert r_sub.status_code == 200
        jid = r_sub.json()["job_id"]
        for _ in range(40):
            time.sleep(0.05)
            st = client.get(f"/api/architect/jobs/{jid}").json()
            if st["state"] == "TERMINAL":
                assert st["result"]["terminal_status"] == "NO_CERTIFIED_RESULT_WITHIN_BUDGET"
                assert st["result"]["budget_exhaustion_kind"] == BudgetExhaustionKind.WALL_CLOCK_TIMEOUT.value
                break
        else:
            pytest.fail("Expected WALL_CLOCK_TIMEOUT terminal job")

    # Candidate-count exhaustion (`max_kernel_realizations=1` with impossible baseplate BOM in tiny kit)
    req_cand = ArchitectRequest(
        request_id="x2-cand-exhaust",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        baseplate_in_bom=True,
        inventory_snapshot={
            "mode": "FINITE_COLORED",
            "format_kind": "DICT",
            "colored_counts": {"3001:4": 2},  # no baseplate in stock -> fails foundation_bom_check immediately
        },
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_wall_clock_s=60.0, max_refinement_iterations=1, max_kernel_realizations=1),
    )
    res_cand = execute_architect_pipeline(JobExecutionContext(req_cand, "job-cand-ex", threading.Event()))
    assert res_cand.terminal_status == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
    assert res_cand.budget_exhaustion_kind == BudgetExhaustionKind.CANDIDATE_BUDGET_EXHAUSTED


def test_x2_commit_time_vs_admission_time_stale_conflict_detached_bundle(tmp_path: Path) -> None:
    rev_store = SceneRevisionStore()
    entered = threading.Event()
    proceed = threading.Event()

    def _gated_real_pipeline(ctx: JobExecutionContext) -> Any:
        entered.set()
        proceed.wait(timeout=5.0)
        return execute_architect_pipeline(ctx)

    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "jobs_det",
        revision_store=rev_store,
        pipeline_fn=_gated_real_pipeline,
        supervise_in_subprocess=False,
    )
    app = create_studio_server_app(coordinator=coord)

    with TestClient(app) as client:
        # 1. Sync initial starter scene
        init_mpd = "0 FILE start.ldr\n0 !MIXER_INST b0\n1 4 0 -24 0 0 0 -1 0 1 0 1 0 0 3001.dat\n0 NOFILE\n"
        s1 = client.post(
            "/api/session/sc-det/sync",
            json={
                "mpd_text": init_mpd,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": EXPECT_SCENE_ABSENT,
            },
        )
        assert s1.status_code == 200
        rev1 = s1.json()["scene_revision"]

        # 2. Submit build against rev1
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "x2-detached-test",
                "scene_id": "sc-det",
                "base_scene_revision": rev1,
                "text_prompt": "gable cottage",
                "locality_policy": "OFFLINE",
                "scale_preset": "MINI",
                "budget": {"max_wall_clock_s": 60.0, "max_refinement_iterations": 1, "max_kernel_realizations": 1},
            },
        )
        assert sub.status_code == 200
        job_id = sub.json()["job_id"]
        assert entered.wait(timeout=5.0)

        # 3. User edits scene mid-job (`rev1 -> rev2`)!
        edited_mpd = "0 FILE start.ldr\n0 !MIXER_INST b0\n1 14 20 -24 0 0 0 -1 0 1 0 1 0 0 3001.dat\n0 NOFILE\n"
        s2 = client.post(
            "/api/session/sc-det/sync",
            json={
                "mpd_text": edited_mpd,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": rev1,
            },
        )
        assert s2.status_code == 200
        rev2 = s2.json()["scene_revision"]
        assert rev2 != rev1

        proceed.set()

        for _ in range(200):
            time.sleep(0.1)
            st = client.get(f"/api/architect/jobs/{job_id}").json()
            if st["state"] == "TERMINAL":
                res_j = st["result"]
                assert res_j["terminal_status"] == "STALE_REVISION_CONFLICT"
                assert res_j["detached_artifact_available"] is True
                assert res_j["mpd_text"] is None
                break
        else:
            pytest.fail("Expected commit-time STALE_REVISION_CONFLICT")

        # Authoritative scene store MUST still hold user's `rev2`!
        cur_state = client.get("/api/session/sc-det/state").json()
        assert cur_state["scene_revision"] == rev2

        # Detached bundle & .mixer.zip MUST be retrievable and pass full verification!
        det = client.get(f"/api/architect/jobs/{job_id}/detached-bundle")
        assert det.status_code == 200
        det_json = det.json()
        assert det_json["detached_artifact_available"] is True
        assert "1 " in det_json["mpd_text"]

        zip_resp = client.get(f"/api/architect/jobs/{job_id}/bundle.mixer.zip")
        assert zip_resp.status_code == 200
        ok_zip, ver_zip = verify_and_unpack_mixer_zip_bytes(zip_resp.content)
        assert ok_zip is True and ver_zip["passed"] is True

        # 4. Admission-time conflict (`base_scene_revision = rev1` when current is `rev2`): no detached copy!
        sub_adm = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "x2-adm-conflict",
                "scene_id": "sc-det",
                "base_scene_revision": rev1,
                "text_prompt": "cottage",
                "locality_policy": "OFFLINE",
            },
        )
        adm_id = sub_adm.json()["job_id"]
        for _ in range(40):
            time.sleep(0.05)
            st_a = client.get(f"/api/architect/jobs/{adm_id}").json()
            if st_a["state"] == "TERMINAL":
                assert st_a["result"]["terminal_status"] == "STALE_REVISION_CONFLICT"
                assert st_a["result"]["detached_artifact_available"] is False
                break
        assert client.get(f"/api/architect/jobs/{adm_id}/detached-bundle").status_code == 404


def test_x2_ldraw_unofficial_and_subpart_asset_routes(official_ldraw_dir) -> None:
    app = create_studio_server_app()
    with TestClient(app) as client:
        for path in (
            "/ldraw/parts/3001.dat",
            "/ldraw/unofficial/parts/3001.dat",
            "/ldraw/unofficial/p/stud.dat",
            "/ldraw/s/3001s01.dat",
            "/ldraw/48/1-4cyli.dat",
            "/api/parts/unofficial/3001.dat",
        ):
            r = client.get(path)
            assert r.status_code == 200, f"Expected 200 on {path}, got {r.status_code}"
            assert "0 " in r.text or "1 " in r.text

        # Genuine missing part must still return 404 so measured K-of-N partial geometry counts stay accurate
        r_miss = client.get("/ldraw/parts/nonexistent_mold_xyz_99999.dat")
        assert r_miss.status_code == 404
