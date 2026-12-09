"""
Milestone M1 Exit Gate (`Gate M1`) — Fail-Closed Certification, Scene Integrity & Atomic Revision Authority.

Covers findings `F01`, `F02`, `F03`, `F04`, `F05`, `F07`, `F09`, and §3.3 from `assessment-20Nov.md`.
"""

from __future__ import annotations

import asyncio
import copy
from pathlib import Path
import time
from typing import Any, Dict

from fastapi.testclient import TestClient
import pytest

import topo_brick as tb
from topo_brick.interface.ldu_frames import LDUFrame
from topo_brick.interface.port_manifold import AssemblyState

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CatalogLicensePolicy,
    CertificationProfile,
    EditScopeSpec,
    FoundationPolicySpec,
    InventoryLedgerReport,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import (
    ArchitectJobCoordinator,
    JobExecutionContext,
    JobQueueFullError,
)
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import (
    parse_mpd_world_instances,
    stamp_persistent_instance_tags,
)
from mixer_architect.verification.final_artifact_gate import (
    FinalArtifactGateOutcome,
    verify_and_seal_final_artifact,
)
from mixer_studio_server.app import create_studio_server_app


def test_f01_warm_sync_and_certify_fail_closed_on_collisions_unknown_parts_and_off_grid(tmp_path: Path) -> None:
    """`F01`: Coincident bricks, unknown parts, fractional poses, and empty scenes NEVER return `is_stable=True`."""
    app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs"))
    with TestClient(app) as client:
        # 1. Two coincident 3001.dat bricks at (0, 0, 0)
        coincident_mpd = (
            "0 FILE collision.ldr\n"
            "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "1 14 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "0 NOFILE\n"
        )
        r_sync = client.post(
            "/api/session/s-col/sync",
            json={"mpd_text": coincident_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        assert r_sync.status_code == 200
        d_sync = r_sync.json()
        assert d_sync["reconstruction_valid"] is False
        assert d_sync["collision_skips"] == 1
        assert len(d_sync["colliding_leaf_ids"]) == 1

        r_cert = client.post("/api/session/s-col/certify", json={"foundation_policy": "CLUTCHED_BASEPLATE"})
        assert r_cert.status_code == 200
        d_cert = r_cert.json()
        assert d_cert["is_stable"] is False
        assert d_cert["certification_state"] == "INVALID_SCENE_GEOMETRY"

        # 2. Unknown mold ID (`999999.dat`)
        unknown_mpd = "0 FILE unk.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 999999.dat\n0 NOFILE\n"
        client.post(
            "/api/session/s-unk/sync",
            json={"mpd_text": unknown_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        d_unk = client.post("/api/session/s-unk/certify", json={}).json()
        assert d_unk["is_stable"] is False
        assert d_unk["certification_state"] == "INVALID_SCENE_GEOMETRY"
        assert len(d_unk["omitted_leaf_ids"]) == 1

        # 3. Fractional off-grid position (`x = 7.4`) and non-cubic rotation (`45 deg`)
        offgrid_mpd = "0 FILE off.ldr\n1 4 7.4 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
        client.post(
            "/api/session/s-off/sync",
            json={"mpd_text": offgrid_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        d_off = client.post("/api/session/s-off/certify", json={}).json()
        assert d_off["is_stable"] is False
        assert d_off["certification_state"] == "INVALID_SCENE_GEOMETRY"
        assert len(d_off["pose_warnings"]) >= 1

        rot45_mpd = "0 FILE rot45.ldr\n1 4 0 0 0 0.7071 0 0.7071 0 1 0 -0.7071 0 0.7071 3001.dat\n0 NOFILE\n"
        client.post(
            "/api/session/s-rot45/sync",
            json={"mpd_text": rot45_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        d_rot = client.post("/api/session/s-rot45/certify", json={}).json()
        assert d_rot["is_stable"] is False
        assert d_rot["certification_state"] == "INVALID_SCENE_GEOMETRY"
        assert len(d_rot["pose_warnings"]) >= 1

        # 4. Empty scene (`0 bricks`)
        empty_mpd = "0 FILE empty.ldr\n0 NOFILE\n"
        client.post(
            "/api/session/s-emp/sync",
            json={"mpd_text": empty_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        d_emp = client.post("/api/session/s-emp/certify", json={}).json()
        assert d_emp["is_stable"] is False
        assert d_emp["certification_state"] == "EMPTY_SCENE"


def test_f02_final_artifact_gate_rejects_mismatched_certificate_override() -> None:
    """`F02`: Red 3001 certificate paired with Yellow 3001 assembly/MPD fails with `CERTIFICATE_ASSEMBLY_MISMATCH`."""
    kernel = tb.TopoBrickKernel()
    asm_red = AssemblyState()
    asm_red.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    certs_red = kernel.certify(asm_red, foundation_policy="clutched_baseplate")
    from topo_brick.evaluation.independent_verifier import export_certificate_artifact

    cert_red_json = export_certificate_artifact(
        assembly=asm_red,
        certificates=certs_red,
        validator=kernel.validator,
    ).to_json_dict()

    # Now build a Yellow 3001 (`color_id = 14`) assembly and matching Yellow MPD
    asm_yellow = AssemblyState()
    asm_yellow.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=14)
    yellow_mpd = "0 FILE yellow.ldr\n0 !MIXER_INST b0\n1 14 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
    ledger = InventoryLedgerReport(
        mode="OPEN_CATALOG",
        is_total_stock=False,
        supplied={},
        usable_under_policy={},
        reserved={},
        used={},
        remaining={},
    )

    gate_mismatch = verify_and_seal_final_artifact(
        assembly=asm_yellow,
        exported_mpd_text=yellow_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        inventory_ledger_report=ledger,
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        certificate_override_json=copy.deepcopy(cert_red_json),
    )
    assert gate_mismatch.passed is False
    assert any("CERTIFICATE_ASSEMBLY_MISMATCH" in r for r in gate_mismatch.reasons)


def test_f03_route_a_blocks_delivery_when_final_gate_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """`F03`: Fault-injecting `gate_final.passed = False` blocks `SUCCEEDED` and withholds `mpd_text`."""
    import mixer_architect.full_orchestrator as fo

    def _always_fail_gate(*args: Any, **kwargs: Any) -> FinalArtifactGateOutcome:
        return FinalArtifactGateOutcome(
            passed=False,
            reasons=("FAULT_INJECTED_FINAL_GATE_FAILURE",),
            stamped_mpd_text="",
            instance_sidecar_json={},
            certificate_json={},
            mandatory_cert_statuses={"geometry": "FAIL"},
            provenance_manifest=None,
        )

    monkeypatch.setattr(fo, "verify_and_seal_final_artifact", _always_fail_gate)
    req = ArchitectRequest(
        request_id="req-f03",
        text_prompt="Build a small stone cottage with a red gable roof",
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_wall_clock_s=15.0, max_kernel_realizations=2, max_refinement_iterations=1),
    )
    ctx = JobExecutionContext(job_id="job-f03", request=req)
    res = execute_architect_pipeline(ctx)
    assert res.terminal_status == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
    assert res.mpd_text is None
    assert "FAULT_INJECTED_FINAL_GATE_FAILURE" in res.stopping_reason


def test_f04_scene_revision_store_cas_blocks_concurrent_edit_overwrite(tmp_path: Path) -> None:
    """`F04`: Modifying a tab's scene while an async job is running returns `STALE_REVISION_CONFLICT`."""
    initial_mpd = "0 FILE base.ldr\n0 !MIXER_INST b0\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
    edited_mpd = "0 FILE base.ldr\n0 !MIXER_INST b0\n1 14 20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"

    def _slow_edit_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
        from mixer_architect.contracts import VerifiedConstraintContext

        time.sleep(0.18)
        return ArchitectResult(
            request_id=ctx.request.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.SUCCEEDED,
            stopping_reason="Completed slow edit",
            cert_profile=ctx.request.required_cert_profile,
            new_scene_revision="rev_from_slow_job",
            mpd_text="0 FILE base.ldr\n0 !MIXER_INST b0\n1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n",
            **VerifiedConstraintContext.result_fields_from_request(ctx.request),
        )

    app = create_studio_server_app(
        coordinator=ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_cas",
            pipeline_fn=_slow_edit_pipeline,
            supervise_in_subprocess=False,
        )
    )
    with TestClient(app) as client:
        r0 = client.post(
            "/api/session/tab-iso-1/sync",
            json={"mpd_text": initial_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        ).json()
        rev0 = r0["scene_revision"]

        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "req-cas-1",
                "scene_id": "tab-iso-1",
                "text_prompt": "Add a brick on top",
                "existing_mpd_text": initial_mpd,
                "base_scene_revision": rev0,
                "locality_policy": "OFFLINE",
            },
        )
        assert sub.status_code in (200, 202)
        job_id = sub.json()["job_id"]

        # User edits scene in `tab-iso-1` BEFORE slow job finishes!
        time.sleep(0.04)
        r1 = client.post(
            "/api/session/tab-iso-1/sync",
            json={"mpd_text": edited_mpd, "expected_base_revision": rev0},
        ).json()
        rev1 = r1["scene_revision"]
        assert rev1 != rev0

        # Wait for job completion
        deadline = time.time() + 4.0
        final_res: Dict[str, Any] = {}
        while time.time() < deadline:
            jr = client.get(f"/api/architect/jobs/{job_id}").json()
            if jr["state"] == "TERMINAL":
                final_res = jr["result"]
                break
            time.sleep(0.05)

        assert final_res["terminal_status"] == "STALE_REVISION_CONFLICT"
        assert final_res["mpd_text"] is None
        assert app.state.coordinator.revision_store.get_current_revision("tab-iso-1") == rev1


def test_f05_submodel_reprompt_respects_finite_total_stock_and_attribution_policy() -> None:
    """`F05`: Submodel re-prompt enforces `FINITE_COLORED` (`is_total_stock=True`) and `ATTRIBUTION_ONLY_CATALOG`."""
    multi_mpd = (
        "0 FILE castle_root.ldr\n"
        "0 !MIXER_INST sub_wall\n"
        "1 16 0 0 0 1 0 0 0 1 0 0 0 1 wall_base.ldr\n"
        "0 !MIXER_INST sub_tower\n"
        "1 16 0 -24 0 1 0 0 0 1 0 0 0 1 turret.ldr\n"
        "0 NOFILE\n\n"
        "0 FILE wall_base.ldr\n"
        "0 !MIXER_INST w0\n"
        "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n\n"
        "0 FILE turret.ldr\n"
        "0 !MIXER_INST t0\n"
        "1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3003.dat\n"
        "0 NOFILE\n"
    )
    # Total stock has exact room for retained `3001:71` + `2` bricks of `3003:4`
    req = ArchitectRequest(
        request_id="req-f05",
        text_prompt="Make turret taller in red",
        existing_mpd_text=multi_mpd,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            is_total_stock=True,
            colored_counts={"3001:71": 1, "3003:4": 2},
        ),
        edit_scope=EditScopeSpec(
            target_submodel_instance_ids=("turret.ldr",),
        ),
    )
    ctx = JobExecutionContext(job_id="job-f05", request=req)
    res = execute_architect_pipeline(ctx)
    assert res.terminal_status == TerminalStatus.SUCCEEDED
    assert res.inventory_ledger is not None
    assert res.inventory_ledger.mode == "FINITE_COLORED"
    assert res.inventory_ledger.has_overrun is False
    for k, rem in res.inventory_ledger.remaining.items():
        assert rem >= 0, f"Finite stock overrun on {k}: {rem}"


def test_f07_python_stamper_avoids_existing_mixer_inst_id_collisions() -> None:
    """`F07`: Pre-tagged `inst_00000` + untagged Type-1 brick receives `inst_00001` with 0 duplicate errors."""
    mixed_mpd = (
        "0 FILE mixed.ldr\n"
        "0 !MIXER_INST inst_00000\n"
        "1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "1 14 40 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n"
    )
    stamped, sidecar = stamp_persistent_instance_tags(mixed_mpd, prefix="inst")
    leaves, _ = parse_mpd_world_instances(stamped)
    assert [lf.brick_instance_id for lf in leaves] == ["inst_00000", "inst_00001"]
    assert sidecar["leaf_count"] == 2


def test_f09_post_execution_deadline_and_bounded_queue_admission(tmp_path: Path) -> None:
    """`F09`: Overrunning `max_wall_clock_s` inside `to_thread` never commits `SUCCEEDED`; excess queue raises `JobQueueFullError`."""

    async def _run_checks() -> None:
        def _sleepy_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
            from mixer_architect.contracts import VerifiedConstraintContext

            time.sleep(0.12)
            return ArchitectResult(
                request_id=ctx.request.request_id,
                job_id=ctx.job_id,
                terminal_status=TerminalStatus.SUCCEEDED,
                stopping_reason="Should be blocked by post-execution wall-clock deadline!",
                cert_profile=ctx.request.required_cert_profile,
                mpd_text="0 FILE late.ldr\n0 NOFILE\n",
                **VerifiedConstraintContext.result_fields_from_request(ctx.request),
            )

        coord = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_f09",
            pipeline_fn=_sleepy_pipeline,
            max_concurrent_jobs=1,
            max_queued_jobs=2,
            supervise_in_subprocess=False,
        )
        req_tight = ArchitectRequest(
            request_id="req-tight-deadline",
            text_prompt="Test wall-clock enforcement",
            budget=JobBudget(max_wall_clock_s=0.01),
        )
        rec = coord.submit_job(req_tight)
        res_tight = await coord.wait_for_result(rec.job_id, timeout_s=5.0)
        assert res_tight.terminal_status == TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET
        assert res_tight.mpd_text is None

        # Submit 1 running + 2 queued jobs (saturating max_queued_jobs=2), then verify the 4th raises JobQueueFullError!
        r_run = coord.submit_job(ArchitectRequest(request_id="req-q0", text_prompt="run job"))
        await asyncio.sleep(0)  # let r_run acquire semaphore and enter ADMITTED
        r_a = coord.submit_job(ArchitectRequest(request_id="req-q1", text_prompt="queued a"))
        r_b = coord.submit_job(ArchitectRequest(request_id="req-q2", text_prompt="queued b"))
        with pytest.raises(JobQueueFullError):
            coord.submit_job(ArchitectRequest(request_id="req-q3", text_prompt="overflow c"))
        for r_item in (r_run, r_a, r_b):
            await coord.wait_for_result(r_item.job_id, timeout_s=5.0)

    asyncio.run(_run_checks())
