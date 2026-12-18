"""
Gate Y5 — Explicit `KernelBoundaryContract` Parity Against Pre-`Y1` `Gate Y0` Fixtures,
Non-Conflated Catalog Denominators, 4-Module LOC Ceilings, AST Import-Direction Guard &
Single-Authority Multi-Worker Rejection (`Phase Y5`, `ARCH-05A`, `ARCH-05B`, `App. A Y5`).
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
import pytest
import trimesh

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    EditScopeSpec,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    LocalityPolicy,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.verification.ldraw_datum_guard import (
    verify_delivered_mpd_dat_and_joints,
)
from mixer_studio_server.app import create_studio_server_app, enforce_single_worker_authority

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "kernel_contract_v541"

COURTYARD_KEEP_CALIBRATED_MPD = """0 FILE courtyard_keep.ldr
0 !MIXER_INST sub_walls_0
1 71 0 0 0 1 0 0 0 1 0 0 0 1 curtain_walls.ldr
0 !MIXER_INST sub_tower_0
1 72 20 -48 0 1 0 0 0 1 0 0 0 1 single_watchtower.ldr
0 NOFILE

0 FILE curtain_walls.ldr
0 !MIXER_INST inst_00001
1 71 10 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST inst_00002
1 71 50 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 STEP
0 !MIXER_INST inst_00003
1 71 30 -48 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 NOFILE

0 FILE single_watchtower.ldr
0 !MIXER_INST inst_00004
1 72 10 -24 10 0 0 -1 0 1 0 1 0 0 3003.dat
0 STEP
0 !MIXER_INST inst_00005
1 4 0 -48 10 0 0 -1 0 1 0 1 0 0 3039.dat
0 NOFILE
"""


def _build_unstable_cantilever_mpd() -> str:
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    cant_asm = AssemblyState()
    cant_asm.place_root_part("3003", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    cant_asm.place_root_part("3001", LDUFrame(0, (20, 0, 24)), is_grounded=False, color_id=4)
    cant_asm.place_root_part("3001", LDUFrame(0, (60, 0, 48)), is_grounded=False, color_id=4)
    return cant_asm.to_ldraw_mpd("cantilever.ldr")


def _write_synthetic_mesh_stl(out_path: Path) -> Path:
    import manifold3d as m3d

    t0 = m3d.Manifold.cube((120.0, 120.0, 48.0), False)
    t1 = m3d.Manifold.cube((80.0, 80.0, 48.0), False).translate((20.0, 20.0, 48.0))
    m_gt = m3d.Manifold.batch_boolean([t0, t1], m3d.OpType.Add).to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.asarray(m_gt.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(m_gt.tri_verts, dtype=np.int32),
        process=False,
    )
    tm.export(str(out_path))
    return out_path


def _write_synthetic_photo_png(out_path: Path) -> Path:
    img = Image.new("RGB", (192, 192), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 116, 152, 168], fill=(212, 184, 138))
    draw.polygon([(50, 116), (96, 56), (142, 116)], fill=(204, 46, 36))
    img.save(out_path, format="PNG")
    return out_path


def _build_paired_instance_snapshot(mpd_text: str) -> List[Dict[str, Any]]:
    leaves, _meta = parse_mpd_world_instances(mpd_text)
    rows: List[Dict[str, Any]] = []
    for lf in leaves:
        rows.append(
            {
                "brick_instance_id": lf.brick_instance_id,
                "submodel_instance_path": list(lf.submodel_instance_path),
                "part_id": lf.part_id,
                "resolved_color_id": int(lf.resolved_color_id),
                "world_R_rounded": [list(r) for r in lf.world_R_rounded],
                "world_t_rounded": list(lf.world_t_rounded),
            }
        )
    rows.sort(key=lambda r: (r["brick_instance_id"], r["submodel_instance_path"]))
    return rows


def test_y5_pre_y1_golden_fixture_parity_all_8_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, official_ldraw_dir: Path
) -> None:
    """
    Re-runs all 8 pre-`Y1` `Gate Y0` fixtures through `KernelCapabilityAdapter` and the decomposed
    planner/verifier modules and asserts exact parity on paired `(instance_id, part_id, color_id,
    world_R, world_t)`, 5-bucket ledgers, execution traces, target frames, and `100%` `.dat` coverage.
    """
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")

    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None and (ldraw_dir / "parts").is_dir()

    mesh_path = _write_synthetic_mesh_stl(tmp_path / "stepped_plinth.stl")
    photo_path = _write_synthetic_photo_png(tmp_path / "shrine_photo.png")

    requests: Dict[str, ArchitectRequest] = {
        "route_a_biplane_open": ArchitectRequest(
            request_id="y0-route-a-biplane-open",
            text_prompt="biplane",
            scale_preset="CALIBRATED",
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "route_a_biplane_attribution": ArchitectRequest(
            request_id="y0-route-a-biplane-attr",
            text_prompt="biplane",
            scale_preset="CALIBRATED",
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "route_a_castle_10698_400": ArchitectRequest(
            request_id="y0-route-a-castle-kit",
            text_prompt="Build a small stone cottage with a red gable roof",
            scale_preset="CALIBRATED",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            baseplate_in_bom=False,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-nested-400",
                is_total_stock=True,
                allow_mold_alias_substitution=True,
            ),
        ),
        "route_b_mesh_hollow": ArchitectRequest(
            request_id="y0-route-b-mesh-hollow",
            text_prompt="stepped stone plinth",
            mesh_path=str(mesh_path),
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            scale_preset="MAX_HOLLOW_SHELL",
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "route_b_photo_relief": ArchitectRequest(
            request_id="y0-route-b-photo-relief",
            text_prompt="stepped shrine",
            image_path=str(photo_path),
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            scale_preset="CALIBRATED",
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "edit_frontier_addition": ArchitectRequest(
            request_id="y0-edit-frontier",
            text_prompt="add a flag on top of the watchtower",
            existing_mpd_text=COURTYARD_KEEP_CALIBRATED_MPD,
            edit_mode="ADD_OR_REPROMPT",
            required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "edit_submodel_replacement": ArchitectRequest(
            request_id="y0-edit-submodel",
            text_prompt="tall lookout tower",
            existing_mpd_text=COURTYARD_KEEP_CALIBRATED_MPD,
            edit_mode="ADD_OR_REPROMPT",
            edit_scope=EditScopeSpec(target_submodel_instance_ids=("sub_tower_0",)),
            locked_instance_ids=(
                "root/sub_walls_0::inst_00001",
                "root/sub_walls_0::inst_00002",
                "root/sub_walls_0::inst_00003",
            ),
            required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        "edit_structural_repair": ArchitectRequest(
            request_id="y0-edit-repair",
            text_prompt="stabilize overhanging red cantilever under tabletop gravity",
            existing_mpd_text=_build_unstable_cantilever_mpd(),
            edit_mode="REPAIR_STABILIZE",
            locked_instance_ids=("inst_00001", "inst_00002"),
            required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
    }

    manifest = json.loads((FIXTURES_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["topo_brick_version"] == "5.4.1"
    assert set(manifest["fixtures"].keys()) == set(requests.keys())

    for case_id, req in requests.items():
        golden = json.loads((FIXTURES_DIR / f"{case_id}.json").read_text(encoding="utf-8"))
        res = execute_architect_pipeline(JobExecutionContext(f"job-{case_id}", req))

        assert res.terminal_status.value == golden["terminal_status"], f"{case_id} terminal_status mismatch"
        assert res.cert_profile.value == golden["cert_profile"], f"{case_id} cert_profile mismatch"
        assert res.mpd_text is not None and res.certificate_json is not None and res.inventory_ledger is not None

        paired = _build_paired_instance_snapshot(res.mpd_text)
        paired_sha = hashlib.sha256(
            json.dumps(paired, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert len(paired) == golden["num_parts"], f"{case_id} part count mismatch"
        assert paired == golden["paired_instances"], f"{case_id} paired instance pose/mold/color mismatch"
        assert paired_sha == golden["paired_instances_sha256"], f"{case_id} paired SHA mismatch"

        assert res.inventory_ledger.model_dump(mode="json") == golden["inventory_ledger"], (
            f"{case_id} 5-bucket inventory ledger mismatch"
        )

        exec_ops = res.certificate_json.get("execution_operations", [])
        ops_sha = hashlib.sha256(
            json.dumps(exec_ops, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert len(exec_ops) == golden["execution_operations_count"], f"{case_id} exec ops count mismatch"
        assert ops_sha == golden["execution_operations_sha256"], f"{case_id} exec ops SHA mismatch"
        assert res.certificate_json.get("ground_plane_z_ldu", 0.0) == golden["ground_plane_z_ldu"]
        assert (
            list(res.requested_dims_studs_plates) if res.requested_dims_studs_plates else None
        ) == golden["requested_dims_studs_plates"]
        assert (
            list(res.achieved_dims_studs_plates) if res.achieved_dims_studs_plates else None
        ) == golden["achieved_dims_studs_plates"]

        dat_rep = verify_delivered_mpd_dat_and_joints(
            res.mpd_text,
            ldraw_dir_override=ldraw_dir,
            require_full_dat_coverage=True,
        )
        assert dat_rep.status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert dat_rep.resolved_dat_leaves == dat_rep.total_leaves == golden["num_parts"] > 0
        assert float(dat_rep.max_joint_gap_ldu) <= float(golden["joint_gap_tolerance_ldu"])


def test_y5_catalog_population_denominators_and_preflight_exposure() -> None:
    adapter = KernelCapabilityAdapter()
    full_pop = adapter.get_catalog_population_summary(CatalogLicensePolicy.FULL_COMPILED_CATALOG)
    attr_pop = adapter.get_catalog_population_summary(CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG)

    assert full_pop.combined_catalog_ids > full_pop.canonical_system_molds > full_pop.active_buildable_molds > 0
    assert full_pop.valid_sculptural_molds > 0
    assert full_pop.dat_quarantined_molds_total > 0
    assert 0 <= full_pop.dat_quarantined_active_buildable_molds <= full_pop.dat_quarantined_molds_total
    assert (
        full_pop.usable_active_buildable_molds
        == full_pop.active_buildable_molds - full_pop.dat_quarantined_active_buildable_molds
    )

    assert attr_pop.combined_catalog_ids == full_pop.combined_catalog_ids
    assert attr_pop.active_buildable_molds < full_pop.active_buildable_molds
    assert (
        attr_pop.usable_active_buildable_molds
        == attr_pop.active_buildable_molds - attr_pop.dat_quarantined_active_buildable_molds
    )

    client = TestClient(create_studio_server_app())
    pf_resp = client.post(
        "/api/architect/preflight",
        json={
            "request_id": "pf-y5-pop",
            "text_prompt": "biplane",
            "scale_preset": "CALIBRATED",
            "catalog_license_policy": "FULL_COMPILED_CATALOG",
            "inventory_snapshot": {"mode": "OPEN_CATALOG"},
        },
    )
    assert pf_resp.status_code == 200
    pf_pop = pf_resp.json()["catalog_population"]
    assert pf_pop == full_pop.to_dict()


def test_y5_four_module_loc_ceilings_and_ast_import_direction() -> None:
    loc_ceilings = {
        REPO_ROOT / "src/mixer_architect/planner/portfolio_search.py": 950,
        REPO_ROOT / "src/mixer_architect/verification/final_artifact_gate.py": 950,
        REPO_ROOT / "frontend/src/state/useStudioStore.ts": 800,
        REPO_ROOT / "frontend/src/panels/GenerativeArchitectPanel.tsx": 650,
    }
    for path, ceiling in loc_ceilings.items():
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        assert line_count <= ceiling, f"{path.relative_to(REPO_ROOT)} has {line_count} LOC (> {ceiling})"

    src_root = REPO_ROOT / "src"
    allowed_kernel_importers = {
        src_root / "mixer_architect/kernel_adapter.py",
        src_root / "mixer_architect/scene_reconstructor.py",
        src_root / "mixer_architect/verification/final_artifact_gate.py",
        src_root / "mixer_architect/verification/imported_edit_verifier.py",
    }
    verifier_files = {
        src_root / "mixer_architect/verification/clutch_overlay_renderer.py",
        src_root / "mixer_architect/verification/expressiveness_telemetry.py",
        src_root / "mixer_architect/verification/final_artifact_gate.py",
        src_root / "mixer_architect/verification/imported_edit_verifier.py",
        src_root / "mixer_architect/verification/instruction_plan_verifier.py",
        src_root / "mixer_architect/verification/ldraw_datum_guard.py",
        src_root / "mixer_architect/verification/two_pass_vlm_critic.py",
    }
    forbidden_in_verifiers = (
        "mixer_architect.planner",
        "mixer_architect.dsl.llm_synthesizer",
        "mixer_architect.workflows",
        "mixer_architect.kernel_adapter",
    )

    violations = []
    for py_file in sorted(src_root.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)

        if py_file in verifier_files:
            for mod in imports:
                if any(mod == fb or mod.startswith(fb + ".") for fb in forbidden_in_verifiers):
                    violations.append((str(py_file.relative_to(REPO_ROOT)), "verifier_import", mod))

        if py_file not in allowed_kernel_importers:
            for mod in imports:
                if mod.startswith("topo_brick.kernel") or mod.startswith("topo_brick.evaluation"):
                    violations.append((str(py_file.relative_to(REPO_ROOT)), "direct_kernel_import", mod))

    assert not violations, f"AST import-direction violations detected: {violations}"


def test_y5_single_authority_multi_worker_rejection() -> None:
    with pytest.raises(RuntimeError, match="SINGLE_AUTHORITY_VIOLATION"):
        enforce_single_worker_authority(explicit_workers=2, argv=["ai-ldraw-mixer"])

    with pytest.raises(RuntimeError, match="SINGLE_AUTHORITY_VIOLATION"):
        enforce_single_worker_authority(explicit_workers=1, argv=["uvicorn", "--workers", "3"])

    cli_bin = Path(sys.executable).parent / "ai-ldraw-mixer"
    cmds = [
        ([str(cli_bin), "serve", "--workers", "2"], {}),
        ([str(cli_bin), "serve"], {"WEB_CONCURRENCY": "2"}),
        (
            [
                sys.executable,
                "-m",
                "uvicorn",
                "mixer_studio_server.app:create_studio_server_app",
                "--factory",
                "--workers",
                "2",
                "--port",
                "18994",
            ],
            {},
        ),
        (
            [
                sys.executable,
                "-m",
                "uvicorn",
                "mixer_studio_server.app:create_studio_server_app",
                "--factory",
                "--port",
                "18993",
            ],
            {"WEB_CONCURRENCY": "2"},
        ),
    ]
    for cmd, extra_env in cmds:
        env = dict(os.environ)
        env.pop("WEB_CONCURRENCY", None)
        env.pop("UVICORN_WORKERS", None)
        env.update(extra_env)
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=10)
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        assert proc.returncode != 0, f"Expected non-zero exit for {cmd} ({extra_env}), got 0:\n{combined}"
        assert "SINGLE_AUTHORITY_VIOLATION" in combined, (
            f"Expected SINGLE_AUTHORITY_VIOLATION in output for {cmd}:\n{combined}"
        )
