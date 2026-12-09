#!/usr/bin/env python3
"""
Phase Y0 Pre-Change Baseline Fixture Capture (`scripts/capture_kernel_contract_fixtures.py`).

Captures deterministic `topo_brick` `v5.2.1` golden parity snapshots BEFORE `Phases Y1-Y4` modify
first-party code, pairing `(brick_instance_id, submodel_instance_path, part_id, resolved_color_id,
world_R_rounded, world_t_rounded)` per leaf brick alongside 5-bucket inventory ledgers, execution
operations, ground-plane datum, and mandatory `100%` official `.dat` + signed joint-seating evidence
(`VERIFIED_OFFICIAL_DAT_AND_JOINTS`, rejecting `MISSING_DAT_LIBRARY` non-evidence).

Also freezes a genuine `bundle_version == "3.0"` `.mixer.zip` and loose companion triad under
`tests/fixtures/bundles_v30_baseline/` for cross-version `Phase Y3` verification.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List
import numpy as np
from PIL import Image, ImageDraw
import trimesh

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from mixer_architect.contracts import (  # noqa: E402
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    EditScopeSpec,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext  # noqa: E402
from mixer_architect.default_pipeline import execute_architect_pipeline  # noqa: E402
from mixer_architect.identity_and_locks import parse_mpd_world_instances  # noqa: E402
from mixer_architect.verification.artifact_delivery import (  # noqa: E402
    pack_persisted_bundle_to_mixer_zip,
    verify_and_unpack_mixer_zip_bytes,
    verify_persisted_artifact_bundle,
    write_persisted_artifact_bundle,
)
from mixer_architect.verification.ldraw_datum_guard import (  # noqa: E402
    resolve_ldraw_library_dir,
    verify_delivered_mpd_dat_and_joints,
)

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


def build_paired_instance_snapshot(mpd_text: str) -> List[Dict[str, Any]]:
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


def capture_all_fixtures(
    *,
    out_subdir: str = "kernel_contract_v541",
    topo_brick_version: str = "5.4.1",
    baseline_commit: str = "b530b63",
    capture_v30_baseline: bool = False,
) -> Dict[str, Any]:
    os.environ["MIXER_DISABLE_MLX"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"

    ldraw_dir = resolve_ldraw_library_dir()
    if ldraw_dir is None or not (ldraw_dir / "parts").is_dir():
        raise RuntimeError(
            "Fixture capture requires an official LDraw library (`LDRAW_DIR`) so 100% .dat alignment and "
            "joint seating are verified (`MISSING_DAT_LIBRARY` is forbidden)."
        )

    out_dir = REPO_ROOT / "tests" / "fixtures" / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    v30_dir = REPO_ROOT / "tests" / "fixtures" / "bundles_v30_baseline"
    if capture_v30_baseline:
        v30_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="y0_inputs_") as td:
        td_path = Path(td)
        mesh_path = _write_synthetic_mesh_stl(td_path / "stepped_plinth.stl")
        photo_path = _write_synthetic_photo_png(td_path / "shrine_photo.png")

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

        manifest: Dict[str, Any] = {
            "schema_version": "1.0",
            "baseline_commit": baseline_commit,
            "topo_brick_version": topo_brick_version,
            "fixtures": {},
        }

        for case_id, req in requests.items():
            ctx = JobExecutionContext(f"job-{case_id}", req)
            res = execute_architect_pipeline(ctx)
            if res.terminal_status not in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL):
                raise RuntimeError(
                    f"Fixture {case_id} failed with {res.terminal_status}: {res.stopping_reason}"
                )
            assert res.mpd_text is not None
            assert res.certificate_json is not None
            assert res.inventory_ledger is not None

            dat_rep = verify_delivered_mpd_dat_and_joints(
                res.mpd_text,
                ldraw_dir_override=ldraw_dir,
                require_full_dat_coverage=True,
            )
            if dat_rep.status != DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS:
                raise RuntimeError(
                    f"Fixture {case_id} did not achieve 100% official .dat alignment: "
                    f"{dat_rep.status} ({dat_rep.reasons})"
                )
            if dat_rep.resolved_dat_leaves <= 0 or dat_rep.resolved_dat_leaves != dat_rep.total_leaves:
                raise RuntimeError(
                    f"Fixture {case_id} incomplete .dat leaf coverage: "
                    f"{dat_rep.resolved_dat_leaves}/{dat_rep.total_leaves}"
                )

            paired_instances = build_paired_instance_snapshot(res.mpd_text)
            assert len(paired_instances) == dat_rep.total_leaves
            paired_json = json.dumps(paired_instances, sort_keys=True, separators=(",", ":"))
            paired_sha256 = hashlib.sha256(paired_json.encode("utf-8")).hexdigest()

            exec_ops = res.certificate_json.get("execution_operations", [])
            ops_sha256 = hashlib.sha256(
                json.dumps(exec_ops, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()

            case_payload = {
                "case_id": case_id,
                "cert_profile": res.cert_profile.value,
                "terminal_status": res.terminal_status.value,
                "num_parts": len(paired_instances),
                "mpd_sha256": hashlib.sha256(res.mpd_text.encode("utf-8")).hexdigest(),
                "paired_instances_sha256": paired_sha256,
                "paired_instances": paired_instances,
                "inventory_ledger": res.inventory_ledger.model_dump(mode="json"),
                "certificate_schema_version": res.certificate_json.get("schema_version"),
                "ground_plane_z_ldu": res.certificate_json.get("ground_plane_z_ldu", 0.0),
                "execution_operations_count": len(exec_ops),
                "execution_operations_sha256": ops_sha256,
                "requested_dims_studs_plates": list(res.requested_dims_studs_plates)
                if res.requested_dims_studs_plates
                else None,
                "achieved_dims_studs_plates": list(res.achieved_dims_studs_plates)
                if res.achieved_dims_studs_plates
                else None,
                "dat_alignment_status": dat_rep.status.value,
                "resolved_dat_leaves": dat_rep.resolved_dat_leaves,
                "total_leaves": dat_rep.total_leaves,
                "max_envelope_err_ldu": round(float(dat_rep.max_envelope_err_ldu), 4),
                "max_joint_gap_ldu": round(float(dat_rep.max_joint_gap_ldu), 4),
                "joint_gap_tolerance_ldu": round(max(0.05, float(dat_rep.max_joint_gap_ldu) + 0.05), 4),
                "mpd_text": res.mpd_text,
            }
            case_file = out_dir / f"{case_id}.json"
            case_file.write_text(json.dumps(case_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

            manifest["fixtures"][case_id] = {
                "file": case_file.name,
                "num_parts": len(paired_instances),
                "paired_instances_sha256": paired_sha256,
                "execution_operations_sha256": ops_sha256,
                "dat_alignment_status": dat_rep.status.value,
                "resolved_dat_leaves": dat_rep.resolved_dat_leaves,
                "max_joint_gap_ldu": case_payload["max_joint_gap_ldu"],
            }

            if capture_v30_baseline and case_id == "route_a_biplane_open":
                v30_mpd = v30_dir / "v30_biplane.mpd"
                write_persisted_artifact_bundle(v30_mpd, req, res)
                b_json = json.loads(v30_mpd.with_suffix(".bundle.json").read_text(encoding="utf-8"))
                assert b_json["bundle_version"] == "3.0"
                ok_v30, sum_v30 = verify_persisted_artifact_bundle(v30_mpd)
                assert ok_v30, f"v3.0 baseline bundle failed verify: {sum_v30}"
                zip_bytes = pack_persisted_bundle_to_mixer_zip(v30_mpd)
                (v30_dir / "v30_biplane.mixer.zip").write_bytes(zip_bytes)
                ok_zip, sum_zip = verify_and_unpack_mixer_zip_bytes(zip_bytes)
                assert ok_zip, f"v3.0 baseline .mixer.zip failed verify: {sum_zip}"

        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return manifest


if __name__ == "__main__":
    summary = capture_all_fixtures()
    print(json.dumps(summary, indent=2, sort_keys=True))
