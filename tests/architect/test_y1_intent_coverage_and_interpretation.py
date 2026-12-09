"""
Gate Y1 Automated Verification Suite (`tests/architect/test_y1_intent_coverage_and_interpretation.py`).

Verifies `Phase Y1` (`ARCH-01` & `Appendix A Y1`):
  1. Single shared `IntentInterpretation` parity across `POST /api/architect/preflight`,
     `POST /api/architect/jobs`, and `ai-ldraw-mixer build` / `edit` for:
       (a) exact archetype (`"biplane"`),
       (b) synonym (`"plane"` -> `biplane_aircraft` carried through export),
       (c) unsupported noun (`"violin"` -> `compatible=False` without courtyard compilation; `UNSUPPORTED_CAPABILITY` in build),
       (d) text-only organic (`"owl"` sculptural concept anchor with `macro_template_id=None`, plus `"giraffe"` -> `ORGANIC_TEXT_REQUIRES_MEDIA` / `compatible=False`),
       (e) mesh-only with empty prompt (`CONDITIONED_MEDIA_INPUT` / `UPLOADED_MESH`),
       (f) action-verb imported edit (`IMPORTED_SCENE_EDIT` / `IMPORTED_MPD_ACTION`),
       (g) functional motion (`"biplane with a working winch"` -> `compatible=False` / `UNSUPPORTED_CAPABILITY`, static partial ONLY with `accept_static_pose_substitute=True`),
       (h) static unchecked modifier (`"biplane with cabin seats"` -> `CERTIFIED_PARTIAL` naming `"cabin seats"`).
  2. Registry validation for `accepted_archetype_override` (`422` / `INVALID_INPUT` on unknown IDs)
     and distinct `accepted_archetype_id` vs. post-synthesis `executed_target_id`.
  3. Coverage of all 50 `MARC-2` prompts + all 23 procedural archetypes (`>= 1` hard predicate) +
     malformed negative geometry fixtures for `COURTYARD_PERIMETER_ENCLOSURE`,
     `LONGITUDINAL_VEHICLE_ASPECT`, and `STRUCTURAL_FOOTPRINT_ASPECT`.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from fastapi.testclient import TestClient
import manifold3d as m3d
import numpy as np
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    SUPPORTED_PROCEDURAL_ARCHETYPE_IDS,
    ArchitectRequest,
    FoundationPolicySpec,
    IntentEvidenceSource,
    IntentMatchStatus,
    JobBudget,
    LocalityPolicy,
    PredicateKind,
    SemanticPredicate,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.macros.library import macro_gable_cottage
from mixer_architect.router import extract_intent_spec
from mixer_architect.verification.semantic_checks import (
    check_courtyard_perimeter_enclosure,
    check_longitudinal_vehicle_aspect,
    check_structural_footprint_aspect,
)
from mixer_studio_server.app import create_studio_server_app


def _write_binary_stl(path: Path, verts: np.ndarray, faces: np.ndarray) -> bytes:
    import struct

    tri_count = int(faces.shape[0])
    chunks = [b"MIXER_TEST_STL".ljust(80, b"\0"), struct.pack("<I", tri_count)]
    for f in faces:
        v0, v1, v2 = verts[int(f[0])], verts[int(f[1])], verts[int(f[2])]
        n = np.cross(v1 - v0, v2 - v0)
        norm = float(np.linalg.norm(n))
        if norm > 1e-9:
            n = n / norm
        chunks.append(
            struct.pack(
                "<12fH",
                float(n[0]),
                float(n[1]),
                float(n[2]),
                float(v0[0]),
                float(v0[1]),
                float(v0[2]),
                float(v1[0]),
                float(v1[1]),
                float(v1[2]),
                float(v2[0]),
                float(v2[1]),
                float(v2[2]),
                0,
            )
        )
    raw = b"".join(chunks)
    path.write_bytes(raw)
    return raw


def _wait_http_job(client: TestClient, job_id: str) -> dict:
    import time

    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        r = client.get(f"/api/architect/jobs/{job_id}")
        assert r.status_code == 200
        body = r.json()
        if body["state"] == "TERMINAL" and body["result"] is not None:
            return body["result"]
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish within timeout")


def test_y1_unified_interpretation_parity_across_preflight_jobs_and_cli(tmp_path: Path, monkeypatch) -> None:
    coord = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs")
    srv = create_studio_server_app(coordinator=coord)
    runner = CliRunner()
    budget_fast = {"max_kernel_realizations": 2, "max_refinement_iterations": 1, "max_wall_clock_s": 60.0}

    # Spy on compile_brick_scene_dsl inside routes_preflight to prove "violin" & "giraffe" NEVER compile a courtyard!
    import mixer_studio_server.routes_preflight as rp_mod

    compiled_titles: list[str] = []
    orig_compile = rp_mod.compile_brick_scene_dsl

    def _spy_compile(dsl, *args, **kwargs):
        compiled_titles.append(dsl.title)
        return orig_compile(dsl, *args, **kwargs)

    monkeypatch.setattr(rp_mod, "compile_brick_scene_dsl", _spy_compile)

    with TestClient(srv, base_url="http://127.0.0.1:8765") as client:
        # (a) Exact archetype: "biplane"
        pf_bi = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-biplane", "text_prompt": "biplane", "locality_policy": "OFFLINE"},
        ).json()
        assert pf_bi["compatible"] is True
        assert pf_bi["macro_template_id"] == "biplane_aircraft"
        assert pf_bi["intent_interpretation"]["match_status"] == "EXACT_ARCHETYPE_MATCH"
        assert pf_bi["intent_interpretation"]["accepted_archetype_id"] == "biplane_aircraft"

        # (b) Synonym: "plane" -> biplane_aircraft across preflight, HTTP job, and CLI build
        pf_pl = client.post(
            "/api/architect/preflight",
            json={
                "request_id": "pf-plane",
                "text_prompt": "plane",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "locality_policy": "OFFLINE",
            },
        ).json()
        assert pf_pl["compatible"] is True
        assert pf_pl["macro_template_id"] == "biplane_aircraft"
        assert pf_pl["intent_interpretation"]["match_status"] == "SYNONYM_ARCHETYPE_MATCH"
        assert pf_pl["intent_interpretation"]["accepted_archetype_id"] == "biplane_aircraft"

        sub_pl = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "job-plane",
                "text_prompt": "plane",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "baseplate_in_bom": False,
                "locality_policy": "OFFLINE",
                "budget": budget_fast,
            },
        )
        assert sub_pl.status_code == 200
        res_pl = _wait_http_job(client, sub_pl.json()["job_id"])
        assert res_pl["terminal_status"] == "SUCCEEDED"
        assert res_pl["intent_interpretation"]["match_status"] == "SYNONYM_ARCHETYPE_MATCH"
        assert res_pl["intent_interpretation"]["accepted_archetype_id"] == "biplane_aircraft"
        assert res_pl["intent_interpretation"]["executed_target_id"] == "biplane_aircraft"

        cli_pl_mpd = tmp_path / "plane_cli.mpd"
        r_cli_pl = runner.invoke(
            cli_app,
            [
                "build",
                "--prompt",
                "plane",
                "--foundation",
                "TABLE_FRICTION_ONLY",
                "--offline",
                "--output",
                str(cli_pl_mpd),
            ],
        )
        assert r_cli_pl.exit_code == 0, r_cli_pl.output
        cli_pl_json = json.loads(r_cli_pl.stdout)
        assert cli_pl_json["intent_interpretation"]["match_status"] == "SYNONYM_ARCHETYPE_MATCH"
        assert cli_pl_json["intent_interpretation"]["accepted_archetype_id"] == "biplane_aircraft"
        assert cli_pl_json["intent_interpretation"]["executed_target_id"] == "biplane_aircraft"

        # (c) Unsupported noun: "violin" -> compatible=False with ZERO courtyard compilation!
        compiled_titles.clear()
        pf_vi = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-violin", "text_prompt": "violin", "locality_policy": "OFFLINE"},
        ).json()
        assert pf_vi["compatible"] is False
        assert pf_vi["subject_category"] is None
        assert pf_vi["macro_template_id"] is None
        assert pf_vi["proposed_studs_xy"] is None
        assert pf_vi["scale_presets"] == []
        assert len(pf_vi["proposed_alternatives"]) >= 2
        assert pf_vi["intent_interpretation"]["match_status"] == "UNSUPPORTED_SUBJECT"
        assert compiled_titles == [], f"Preflight must NOT compile a courtyard for 'violin': {compiled_titles}"

        sub_vi = client.post(
            "/api/architect/jobs",
            json={"request_id": "job-violin", "text_prompt": "violin", "locality_policy": "OFFLINE"},
        )
        res_vi = _wait_http_job(client, sub_vi.json()["job_id"])
        assert res_vi["terminal_status"] == "UNSUPPORTED_CAPABILITY"
        assert res_vi["infeasibility_domain"] == "UNRECOGNIZED_PROMPT_SUBJECT"
        assert res_vi["intent_interpretation"]["match_status"] == "UNSUPPORTED_SUBJECT"

        r_cli_vi = runner.invoke(
            cli_app,
            ["build", "--prompt", "violin", "--offline", "--output", str(tmp_path / "violin.mpd")],
        )
        assert r_cli_vi.exit_code == 1
        cli_vi_json = json.loads(r_cli_vi.stdout)
        assert cli_vi_json["terminal_status"] == "UNSUPPORTED_CAPABILITY"
        assert cli_vi_json["infeasibility_domain"] == "UNRECOGNIZED_PROMPT_SUBJECT"
        assert cli_vi_json["intent_interpretation"]["match_status"] == "UNSUPPORTED_SUBJECT"

        # (d) Text-only organic:
        #   - "owl" -> supported sculptural concept anchor, NEVER carries walled_courtyard!
        pf_owl = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-owl", "text_prompt": "owl", "locality_policy": "OFFLINE"},
        ).json()
        assert pf_owl["compatible"] is True
        assert pf_owl["macro_template_id"] is None
        assert pf_owl["subject_category"] == "organic_owl"
        assert pf_owl["intent_interpretation"]["match_status"] == "ORGANIC_CONCEPT_ANCHOR"
        assert pf_owl["intent_interpretation"]["evidence_source"] == "ORGANIC_2D_3D_CONCEPT_ANCHOR"
        assert "courtyard" not in pf_owl["human_summary"].lower()

        sub_owl = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "job-owl",
                "text_prompt": "owl",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "baseplate_in_bom": False,
                "locality_policy": "OFFLINE",
                "budget": budget_fast,
            },
        )
        res_owl = _wait_http_job(client, sub_owl.json()["job_id"])
        assert res_owl["terminal_status"] == "SUCCEEDED"
        assert res_owl["intent_interpretation"]["match_status"] == "ORGANIC_CONCEPT_ANCHOR"
        assert res_owl["intent_interpretation"]["executed_target_id"] == "organic_2d_3d_concept_anchor:owl"

        #   - "giraffe" with no media -> ORGANIC_TEXT_REQUIRES_MEDIA, compatible=False, macro_template_id=None!
        compiled_titles.clear()
        pf_gir = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-giraffe", "text_prompt": "giraffe", "locality_policy": "OFFLINE"},
        ).json()
        assert pf_gir["compatible"] is False
        assert pf_gir["macro_template_id"] is None
        assert pf_gir["subject_category"] is None
        assert pf_gir["intent_interpretation"]["match_status"] == "ORGANIC_TEXT_REQUIRES_MEDIA"
        assert compiled_titles == []

        r_cli_gir = runner.invoke(
            cli_app,
            ["build", "--prompt", "giraffe", "--offline", "--output", str(tmp_path / "giraffe.mpd")],
        )
        assert r_cli_gir.exit_code == 1
        assert json.loads(r_cli_gir.stdout)["intent_interpretation"]["match_status"] == "ORGANIC_TEXT_REQUIRES_MEDIA"

        # (e) Mesh-only with empty prompt ("") across upload_id preflight, HTTP job, and CLI --mesh
        cube_m = m3d.Manifold.cube((80.0, 80.0, 72.0), False).to_mesh()
        stl_path = tmp_path / "block.stl"
        stl_bytes = _write_binary_stl(
            stl_path,
            np.asarray(cube_m.vert_properties[:, :3], dtype=np.float64),
            np.asarray(cube_m.tri_verts, dtype=np.int32),
        )
        up_res = client.post(
            "/api/architect/upload-media",
            json={"filename": "block.stl", "content_base64": base64.b64encode(stl_bytes).decode("ascii")},
        )
        assert up_res.status_code == 200
        upl_id = up_res.json()["upload_id"]

        pf_mesh = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-mesh", "text_prompt": "", "upload_id": upl_id, "locality_policy": "OFFLINE"},
        ).json()
        assert pf_mesh["compatible"] is True
        assert pf_mesh["macro_template_id"] is None
        assert pf_mesh["intent_interpretation"]["match_status"] == "CONDITIONED_MEDIA_INPUT"
        assert pf_mesh["intent_interpretation"]["evidence_source"] == "UPLOADED_MESH"

        sub_mesh = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "job-mesh",
                "text_prompt": "",
                "upload_id": upl_id,
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "baseplate_in_bom": False,
                "locality_policy": "OFFLINE",
                "budget": budget_fast,
            },
        )
        res_mesh = _wait_http_job(client, sub_mesh.json()["job_id"])
        assert res_mesh["terminal_status"] == "SUCCEEDED"
        assert res_mesh["intent_interpretation"]["match_status"] == "CONDITIONED_MEDIA_INPUT"
        assert res_mesh["intent_interpretation"]["evidence_source"] == "UPLOADED_MESH"

        r_cli_mesh = runner.invoke(
            cli_app,
            [
                "build",
                "--mesh",
                str(stl_path),
                "--foundation",
                "TABLE_FRICTION_ONLY",
                "--offline",
                "--output",
                str(tmp_path / "mesh_cli.mpd"),
            ],
        )
        assert r_cli_mesh.exit_code == 0, r_cli_mesh.output
        assert json.loads(r_cli_mesh.stdout)["intent_interpretation"]["evidence_source"] == "UPLOADED_MESH"

        # (f) Action-verb imported edit ("extend the east wall" — no object noun required!)
        base_mpd = (
            "0 FILE base.ldr\n"
            "0 !MIXER_INST inst_0000\n"
            "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "0 STEP\n"
            "0 NOFILE\n"
        )
        base_mpd_path = tmp_path / "base_edit.mpd"
        base_mpd_path.write_text(base_mpd, encoding="utf-8")

        pf_edit = client.post(
            "/api/architect/preflight",
            json={
                "request_id": "pf-edit",
                "text_prompt": "extend the east wall",
                "existing_mpd_text": base_mpd,
                "required_cert_profile": "CERT_IMPORTED_EDIT_STATIC",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "locality_policy": "OFFLINE",
            },
        ).json()
        assert pf_edit["compatible"] is True
        assert pf_edit["macro_template_id"] is None
        assert pf_edit["intent_interpretation"]["match_status"] == "IMPORTED_SCENE_EDIT"
        assert pf_edit["intent_interpretation"]["evidence_source"] == "IMPORTED_MPD_ACTION"
        assert pf_edit["intent_interpretation"]["edit_action_summary"] == "extend the east wall"

        r_cli_ed = runner.invoke(
            cli_app,
            [
                "edit",
                "--mpd",
                str(base_mpd_path),
                "--prompt",
                "extend the east wall",
                "--open-catalog",
                "--foundation",
                "TABLE_FRICTION_ONLY",
                "--offline",
                "--output",
                str(tmp_path / "edited_wall.mpd"),
            ],
        )
        assert r_cli_ed.exit_code == 0, r_cli_ed.output
        ed_json = json.loads(r_cli_ed.stdout)
        assert ed_json["intent_interpretation"]["match_status"] == "IMPORTED_SCENE_EDIT"
        assert ed_json["intent_interpretation"]["executed_target_id"] == "imported_edit:frontier_addition"

        # (g) Functional motion ("biplane with a working winch") preserved fail-closed;
        #     static CERTIFIED_PARTIAL allowed ONLY when accept_static_pose_substitute=True!
        pf_mot = client.post(
            "/api/architect/preflight",
            json={
                "request_id": "pf-winch",
                "text_prompt": "biplane with a working winch",
                "locality_policy": "OFFLINE",
            },
        ).json()
        assert pf_mot["compatible"] is False
        assert pf_mot["intent_interpretation"]["match_status"] == "FUNCTIONAL_MOTION_UNSUPPORTED"

        r_cli_mot_block = runner.invoke(
            cli_app,
            [
                "build",
                "--prompt",
                "biplane with a working winch",
                "--offline",
                "--output",
                str(tmp_path / "winch_blocked.mpd"),
            ],
        )
        assert r_cli_mot_block.exit_code == 1
        assert json.loads(r_cli_mot_block.stdout)["terminal_status"] == "UNSUPPORTED_CAPABILITY"

        r_cli_mot_static = runner.invoke(
            cli_app,
            [
                "build",
                "--prompt",
                "biplane with a working winch",
                "--accept-static-pose",
                "--foundation",
                "TABLE_FRICTION_ONLY",
                "--offline",
                "--output",
                str(tmp_path / "winch_static.mpd"),
            ],
        )
        assert r_cli_mot_static.exit_code == 0, r_cli_mot_static.output
        mot_st_json = json.loads(r_cli_mot_static.stdout)
        assert mot_st_json["terminal_status"] == "CERTIFIED_PARTIAL"
        assert mot_st_json["intent_interpretation"]["requested_motion"] == "FUNCTIONAL_MOTION"
        assert mot_st_json["intent_interpretation"]["accepted_static_interpretation"] is True
        assert any("functional_motion_substituted_by_static_pose" in u for u in mot_st_json["unmet_predicates"])

        # (h) Static unchecked modifier ("biplane with cabin seats") -> CERTIFIED_PARTIAL naming "cabin seats"
        req_seats = ArchitectRequest(
            request_id="y1-cabin-seats",
            text_prompt="biplane with cabin seats",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            baseplate_in_bom=False,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
        )
        res_seats = execute_architect_pipeline(JobExecutionContext("job-seats", req_seats))
        assert res_seats.terminal_status == TerminalStatus.CERTIFIED_PARTIAL
        assert "cabin seats" in res_seats.stopping_reason.lower()

        # Override validation: invalid archetype -> HTTP 422 & CLI INVALID_INPUT exit 1
        r_bad_ov = client.post(
            "/api/architect/preflight",
            json={"request_id": "pf-bad-ov", "accepted_archetype_override": "flying_toaster"},
        )
        assert r_bad_ov.status_code == 422

        r_cli_bad_ov = runner.invoke(
            cli_app,
            [
                "build",
                "--prompt",
                "toaster",
                "--archetype",
                "flying_toaster",
                "--offline",
                "--output",
                str(tmp_path / "bad_ov.mpd"),
            ],
        )
        assert r_cli_bad_ov.exit_code == 1
        assert json.loads(r_cli_bad_ov.stdout)["terminal_status"] == "INVALID_INPUT"


def test_y1_override_vs_executed_target_and_marc2_and_negative_predicates(monkeypatch) -> None:
    # 1. Simulate model-assisted DSL synthesizer emitting a different template after explicit override:
    #    both accepted_archetype_id AND post-synthesis executed_target_id must be recorded!
    import mixer_architect.workflows.route_a_workflow as ra_mod

    custom_dsl = macro_gable_cottage()
    monkeypatch.setattr(
        ra_mod,
        "synthesize_initial_dsl",
        lambda req, intent, reg, **kw: (custom_dsl, "qwen3_vl_8b_mlx", False, 1),
    )
    req_ov = ArchitectRequest(
        request_id="y1-ov-diverge",
        text_prompt="custom experimental structure",
        accepted_archetype_override="walled_courtyard",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    res_ov = execute_architect_pipeline(JobExecutionContext("job-ov-diverge", req_ov))
    assert res_ov.intent_interpretation is not None
    assert res_ov.intent_interpretation.match_status == IntentMatchStatus.EXPLICIT_ARCHETYPE_OVERRIDE
    assert res_ov.intent_interpretation.evidence_source == IntentEvidenceSource.USER_ARCHETYPE_OVERRIDE
    assert res_ov.intent_interpretation.accepted_archetype_id == "walled_courtyard"
    assert res_ov.intent_interpretation.executed_target_id is not None
    assert res_ov.intent_interpretation.executed_target_id.startswith("qwen3_vl_8b_mlx:")
    assert res_ov.intent_interpretation.executed_target_id != "walled_courtyard"

    # 2. Every MARC-2 prompt + every supported procedural archetype has >= 1 hard predicate
    repo_root = Path(__file__).resolve().parents[2]
    m2 = json.loads((repo_root / "benchmarks" / "fixtures" / "marc2_heldout_50_prompts.json").read_text("utf-8"))
    for it in m2["items"]:
        intent_m2 = extract_intent_spec(
            ArchitectRequest(request_id=f"m2-{it['item_id']}", text_prompt=it["prompt"], locality_policy=LocalityPolicy.OFFLINE)
        )
        assert intent_m2.interpretation is not None
        assert intent_m2.interpretation.match_status != IntentMatchStatus.UNSUPPORTED_SUBJECT, it["prompt"]
        assert len(intent_m2.hard_predicates) >= 1, it["prompt"]

    for arch_id in SUPPORTED_PROCEDURAL_ARCHETYPE_IDS:
        intent_arch = extract_intent_spec(
            ArchitectRequest(
                request_id=f"arch-{arch_id}",
                accepted_archetype_override=arch_id,
                locality_policy=LocalityPolicy.OFFLINE,
            )
        )
        assert len(intent_arch.hard_predicates) >= 1, arch_id

    # 3. Positive & malformed negative geometry fixtures for EVERY new predicate family
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    pred_court = SemanticPredicate(
        predicate_id="P_COURT",
        kind=PredicateKind.COURTYARD_PERIMETER_ENCLOSURE,
        is_hard=True,
        prompt_span="walled courtyard",
        expected_int=1,
    )
    # Positive closed 8x8 stud hollow perimeter (2 courses high, open 4x4 interior court)
    asm_court_ok = AssemblyState()
    for z_ldu in (0, 24):
        for ix in range(4):
            for iy in range(4):
                if ix in (0, 3) or iy in (0, 3):
                    asm_court_ok.place_root_part("3003", LDUFrame(0, (ix * 40, iy * 40, z_ldu)), is_grounded=(z_ldu == 0))
    assert check_courtyard_perimeter_enclosure(asm_court_ok)[0] is True

    # Negative 1: broken single straight wall (not enclosed on 4 sides)
    asm_wall_only = AssemblyState()
    for z_ldu in (0, 24):
        for ix in range(4):
            asm_wall_only.place_root_part("3003", LDUFrame(0, (ix * 40, 0, z_ldu)), is_grounded=(z_ldu == 0))
    assert check_courtyard_perimeter_enclosure(asm_wall_only)[0] is False

    # Negative 2: completely solid filled block with zero interior courtyard void
    asm_solid_block = AssemblyState()
    for z_ldu in (0, 24):
        for ix in range(4):
            for iy in range(4):
                asm_solid_block.place_root_part("3003", LDUFrame(0, (ix * 40, iy * 40, z_ldu)), is_grounded=(z_ldu == 0))
    assert check_courtyard_perimeter_enclosure(asm_solid_block)[0] is False
    _ = pred_court

    # LONGITUDINAL_VEHICLE_ASPECT: positive elongated 12x2 stud hull vs negative 1:1 4x4 squat square box
    pred_long = SemanticPredicate(
        predicate_id="P_LONG",
        kind=PredicateKind.LONGITUDINAL_VEHICLE_ASPECT,
        is_hard=True,
        prompt_span="locomotive",
        expected_int=1,
    )
    asm_long_ok = AssemblyState()
    for ix in range(6):
        asm_long_ok.place_root_part("3003", LDUFrame(0, (ix * 40, 0, 0)), is_grounded=True)
    assert check_longitudinal_vehicle_aspect(asm_long_ok)[0] is True

    asm_squat_bad = AssemblyState()
    for z_ldu in (0, 24):
        for ix in range(2):
            for iy in range(2):
                asm_squat_bad.place_root_part("3003", LDUFrame(0, (ix * 40, iy * 40, z_ldu)), is_grounded=(z_ldu == 0))
    assert check_longitudinal_vehicle_aspect(asm_squat_bad)[0] is False
    _ = pred_long

    # STRUCTURAL_FOOTPRINT_ASPECT: positive multi-stud 2-course footprint vs negative degenerate 1x1 column
    pred_fp = SemanticPredicate(
        predicate_id="P_FP",
        kind=PredicateKind.STRUCTURAL_FOOTPRINT_ASPECT,
        is_hard=True,
        prompt_span="pavilion",
        expected_int=1,
    )
    assert check_structural_footprint_aspect(asm_squat_bad)[0] is True
    asm_tiny_col = AssemblyState()
    asm_tiny_col.place_root_part("3005", LDUFrame(0, (0, 0, 0)), is_grounded=True)
    assert check_structural_footprint_aspect(asm_tiny_col)[0] is False
    _ = pred_fp
