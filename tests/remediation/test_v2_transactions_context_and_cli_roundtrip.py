"""
Milestone V2 Exit Gate (`Gate V2`) — Unified Scene + Constraint Transactions & CLI Round-Trips
(`N04`, `N06`, `N07`).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.identity_and_locks import EXPECT_SCENE_ABSENT, SceneRevisionStore
from mixer_studio_server.app import create_studio_server_app


VALID_TWO_BRICK_MPD = """0 FILE base_two.ldr
0 !MIXER_INST b_left
1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 !MIXER_INST b_right
1 71 80 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
"""

COLLIDING_TWO_BRICK_MPD = """0 FILE colliding_two.ldr
0 !MIXER_INST b_left
1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 !MIXER_INST b_right
1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
0 NOFILE
"""


def _parse_cli_json(stdout: str) -> dict:
    idx = stdout.find("{")
    assert idx >= 0, f"Expected JSON payload in CLI output, got: {stdout!r}"
    return json.loads(stdout[idx:])


def test_v2_n04_concurrent_absent_scene_first_create_cas_and_non_mutating_trial(
    tmp_path: Path,
) -> None:
    """
    `N04`:
      1. `EXPECT_SCENE_ABSENT` allows at most ONE initial scene creation; two concurrent first builds
         on an absent `scene_id` commit exactly one winner (`SUCCEEDED`) and reject the second (`STALE_REVISION_CONFLICT`).
      2. Syncing an empty `0`-brick scene advances `SceneRevisionStore` to the empty scene's revision.
      3. `/api/session/{scene_id}/validate-trial` evaluates candidate MPDs with zero mutation to
         `WarmKernelSession` or `SceneRevisionStore`, while stale `expected_base_revision` on `/sync` returns `HTTP 409`.
    """
    rev_store = SceneRevisionStore()
    ok1, rev1 = rev_store.commit_if_revision_matches(
        scene_id="absent-probe",
        expected_base_revision=EXPECT_SCENE_ABSENT,
        new_mpd_text=VALID_TWO_BRICK_MPD,
        new_sidecar_json={"leaf_count": 2},
    )
    ok2, rev2 = rev_store.commit_if_revision_matches(
        scene_id="absent-probe",
        expected_base_revision=EXPECT_SCENE_ABSENT,
        new_mpd_text=VALID_TWO_BRICK_MPD.replace("80 0 0", "100 0 0"),
        new_sidecar_json={"leaf_count": 2},
    )
    assert ok1 is True
    assert ok2 is False
    assert rev2 == rev1

    # Concurrent first-build race on a brand-new `scene_id`
    async def _run_concurrent_first_builds() -> list[TerminalStatus]:
        both_running = asyncio.Event()
        arrived = 0

        async def _overlapping_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
            nonlocal arrived
            arrived += 1
            if arrived >= 2:
                both_running.set()
            await asyncio.wait_for(both_running.wait(), timeout=5.0)
            offset_x = 80 if ctx.request.request_id.endswith("a") else 120
            mpd = VALID_TWO_BRICK_MPD.replace("80 0 0", f"{offset_x} 0 0")
            from mixer_architect.contracts import VerifiedConstraintContext

            return ArchitectResult(
                request_id=ctx.request.request_id,
                job_id=ctx.job_id,
                terminal_status=TerminalStatus.SUCCEEDED,
                stopping_reason="certified",
                cert_profile=ctx.request.required_cert_profile,
                mpd_text=mpd,
                **VerifiedConstraintContext.result_fields_from_request(ctx.request),
            )

        coord = ArchitectJobCoordinator(
            jobs_dir=tmp_path / "jobs_race",
            pipeline_fn=_overlapping_pipeline,
            max_concurrent_jobs=2,
        )
        r_a = coord.submit_job(
            ArchitectRequest(request_id="race-first-a", scene_id="brand-new-scene", text_prompt="tower a")
        )
        r_b = coord.submit_job(
            ArchitectRequest(request_id="race-first-b", scene_id="brand-new-scene", text_prompt="tower b")
        )
        res_a, res_b = await asyncio.gather(
            coord.wait_for_result(r_a.job_id, timeout_s=10.0),
            coord.wait_for_result(r_b.job_id, timeout_s=10.0),
        )
        return [res_a.terminal_status, res_b.terminal_status]

    statuses = asyncio.run(_run_concurrent_first_builds())
    assert sorted(s.value for s in statuses) == [
        TerminalStatus.STALE_REVISION_CONFLICT.value,
        TerminalStatus.SUCCEEDED.value,
    ]

    # Server `/sync` empty-scene revision update + non-mutating `/validate-trial` + `409` CAS check
    coord_srv = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_srv")
    app = create_studio_server_app(coordinator=coord_srv)
    with TestClient(app) as client:
        r_pop = client.post(
            "/api/session/s-v2/sync",
            json={
                "mpd_text": VALID_TWO_BRICK_MPD,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": "EXPECT_SCENE_ABSENT",
            },
        )
        assert r_pop.status_code == 200
        rev_pop = r_pop.json()["scene_revision"]
        assert coord_srv.revision_store.get_current_revision("s-v2") == rev_pop

        # Syncing an empty 0-brick scene MUST update authoritative SceneRevisionStore (`N04`)
        empty_mpd = "0 FILE empty.ldr\n0 NOFILE\n"
        r_emp = client.post(
            "/api/session/s-v2/sync",
            json={
                "mpd_text": empty_mpd,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": rev_pop,
            },
        )
        assert r_emp.status_code == 200
        assert r_emp.json()["certification_state"] == "EMPTY_SCENE"
        rev_emp = r_emp.json()["scene_revision"]
        assert rev_emp and rev_emp != rev_pop
        assert coord_srv.revision_store.get_current_revision("s-v2") == rev_emp

        # Restore valid 2-brick scene with explicit CAS matching `rev_emp`
        r_restore = client.post(
            "/api/session/s-v2/sync",
            json={
                "mpd_text": VALID_TWO_BRICK_MPD,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": rev_emp,
            },
        )
        assert r_restore.status_code == 200
        rev_valid = r_restore.json()["scene_revision"]
        warm_before = app.state.session_manager.get_session("s-v2").stamped_mpd_text

        # Stale `expected_base_revision` on `/sync` MUST fail with 409 without mutating warm session
        r_stale = client.post(
            "/api/session/s-v2/sync",
            json={
                "mpd_text": empty_mpd,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "expected_base_revision": "rev-stale-mismatch",
            },
        )
        assert r_stale.status_code == 409
        assert coord_srv.revision_store.get_current_revision("s-v2") == rev_valid

        # `/validate-trial` evaluates colliding and valid poses with ZERO mutation to server state!
        r_trial_bad = client.post(
            "/api/session/s-v2/validate-trial",
            json={"mpd_text": COLLIDING_TWO_BRICK_MPD, "foundation_policy": "TABLE_FRICTION_ONLY"},
        )
        assert r_trial_bad.status_code == 200
        assert r_trial_bad.json()["certification_state"] == "INVALID_SCENE_GEOMETRY"
        assert r_trial_bad.json()["collision_skips"] >= 1
        assert coord_srv.revision_store.get_current_revision("s-v2") == rev_valid
        assert app.state.session_manager.get_session("s-v2").stamped_mpd_text == warm_before


def test_v2_n06_cli_finite_inventory_inheritance_and_open_catalog_override(
    tmp_path: Path, monkeypatch
) -> None:
    """
    `N06`: `ai-ldraw-mixer build` with `--inventory-preset` or `--inventory-file` persists
    `inventory_input_snapshot` in `.bundle.json`; subsequent `ai-ldraw-mixer edit` WITHOUT repeating
    inventory flags inherits `FINITE_COLORED` bounds automatically, unless `--open-catalog` is passed.
    """
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data_n06"))
    runner = CliRunner()

    built_mpd = tmp_path / "finite_cottage.mpd"
    res_build = runner.invoke(
        cli_app,
        [
            "build",
            "--prompt",
            "Build a small stone cottage with a red gable roof",
            "--inventory-preset",
            "10698-nested-150",
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--catalog-policy",
            "ATTRIBUTION_ONLY_CATALOG",
            "--offline",
            "--output",
            str(built_mpd),
        ],
    )
    assert res_build.exit_code == 0, res_build.stdout
    build_bundle = json.loads(built_mpd.with_suffix(".bundle.json").read_text(encoding="utf-8"))
    assert build_bundle["inventory_input_snapshot"]["mode"] == "FINITE_COLORED"
    assert build_bundle["inventory_input_snapshot"]["preset_id"] == "10698-nested-150"

    # Run `edit` WITHOUT `--inventory-preset` -> MUST inherit `FINITE_COLORED` (`10698-nested-150`)!
    edited_mpd = tmp_path / "finite_cottage_edited.mpd"
    res_edit = runner.invoke(
        cli_app,
        [
            "edit",
            "--mpd",
            str(built_mpd),
            "--prompt",
            "Add a turret brick on top",
            "--offline",
            "--output",
            str(edited_mpd),
        ],
    )
    assert res_edit.exit_code == 0, res_edit.stdout
    edit_bundle = json.loads(edited_mpd.with_suffix(".bundle.json").read_text(encoding="utf-8"))
    assert edit_bundle["inventory_input_snapshot"]["mode"] == "FINITE_COLORED"
    assert edit_bundle["inventory_ledger"]["mode"] == "FINITE_COLORED"

    res_ver = runner.invoke(cli_app, ["verify", str(edited_mpd)])
    assert res_ver.exit_code == 0, res_ver.stdout
    assert _parse_cli_json(res_ver.stdout)["passed"] is True

    # Passing `--open-catalog` explicitly switches edit to OPEN_CATALOG
    open_mpd = tmp_path / "open_cottage_edited.mpd"
    res_open = runner.invoke(
        cli_app,
        [
            "edit",
            "--mpd",
            str(built_mpd),
            "--prompt",
            "Add a spire on top",
            "--open-catalog",
            "--offline",
            "--output",
            str(open_mpd),
        ],
    )
    assert res_open.exit_code == 0, res_open.stdout
    open_bundle = json.loads(open_mpd.with_suffix(".bundle.json").read_text(encoding="utf-8"))
    assert open_bundle["inventory_ledger"]["mode"] == "OPEN_CATALOG"


def test_v2_n07_cli_spare_bin_edit_roundtrip_and_tamper_rejection(
    tmp_path: Path, monkeypatch
) -> None:
    """
    `N07`: Spare-only (`is_total_stock=False`, `--spare-stock`) CLI edit on an imported MPD whose
    existing bricks are NOT in the spare bin succeeds, passes standalone `ai-ldraw-mixer verify`,
    and fails closed if `imported_edit_evidence.before_mpd_text` is tampered with or stripped.
    """
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data_n07"))
    runner = CliRunner()

    base_mpd = tmp_path / "imported_base.mpd"
    base_mpd.write_text(VALID_TWO_BRICK_MPD, encoding="utf-8")

    # Spare bin has ONLY 4 red 1x2 bricks (`3004:4`) and ZERO `3001:71` bricks!
    spare_json = tmp_path / "spare_parts.json"
    spare_json.write_text(json.dumps({"colored_counts": {"3004:4": 4}}), encoding="utf-8")

    out_mpd = tmp_path / "spare_edited.mpd"
    res_edit = runner.invoke(
        cli_app,
        [
            "edit",
            "--mpd",
            str(base_mpd),
            "--prompt",
            "Add a red brick on top",
            "--inventory-file",
            str(spare_json),
            "--spare-stock",
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--offline",
            "--output",
            str(out_mpd),
        ],
    )
    assert res_edit.exit_code == 0, res_edit.stdout

    bundle_path = out_mpd.with_suffix(".bundle.json")
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert bundle["inventory_ledger"]["is_total_stock"] is False
    assert bundle["imported_edit_evidence"] is not None

    # Standalone `verify` succeeds in fresh invocation (`N07`)!
    res_ver = runner.invoke(cli_app, ["verify", str(out_mpd)])
    assert res_ver.exit_code == 0, res_ver.stdout
    assert _parse_cli_json(res_ver.stdout)["passed"] is True

    # Tamper with `before_mpd_text` inside `imported_edit_evidence` -> `verify` MUST fail closed!
    tampered = json.loads(bundle_path.read_text(encoding="utf-8"))
    tampered["imported_edit_evidence"]["before_mpd_text"] = VALID_TWO_BRICK_MPD + "0 // tampered\n"
    bundle_path.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    res_tamper = runner.invoke(cli_app, ["verify", str(out_mpd)])
    assert res_tamper.exit_code != 0
