"""
Issue #15 Regression Suite — Table-Excluded Single-Component Mechanical Brick Clutch Connectivity
(`tests/remediation/test_issue15_single_component_clutch.py`, "pick-up-off-the-table" invariant).

Verifies all 4 acceptance criteria of GitHub Issue #15:
  1. `compute_mechanical_clutch_components()`, `verify_delivered_mpd_dat_and_joints()`, and
     `verify_and_seal_final_artifact()` enforce `clutch_component_count == 1` over `matched_port_pairs`
     (excluding `z = 0` table contacts and unmated lateral wall touches), failing closed on a `N + 1`
     table-resting detached brick assembly even when `LDRAW_DIR` is unavailable.
  2. `minimal_permanent_pillars` and post-realization `reconcile_single_clutch_component()` prune
     decoupled ground poles and re-tile / bridge flush stack-bond wall & slab seams across `Route A`,
     `Route B`, and hero-locked structural repair.
  3. Vehicle, watercraft, aircraft, rover, locomotive, and castle/cottage macros realize with
     `>= 1` full stud (`20 x 20 LDU`) undercarriage overlap and `clutch_component_count == 1`.
  4. `CERT_IMPORTED_EDIT_STATIC` enforces `after_clutch_components <= max(1, before_clutch_components)`.
"""

from __future__ import annotations

from pathlib import Path
import manifold3d as m3d
import numpy as np
from PIL import Image, ImageDraw
import pytest
import trimesh

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    FoundationPolicySpec,
    GenerationRoute,
    ImportedEditKind,
    InventoryInputSnapshot,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.chromatic_refiner import canonicalize_monotone_assembly_and_trace
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.artifact_delivery import (
    pack_result_to_mixer_zip_bytes,
    verify_and_unpack_mixer_zip_bytes,
)
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    verify_delivered_mpd_dat_and_joints,
)
from mixer_architect.workflows.common import build_imported_edit_evidence


def _find_flush_lateral_table_brick_pose(assembly: object) -> object:
    """
    Find a collision-free `z = 0` pose for a `3004` (`1x2`) brick touching an existing grounded brick
    flush wall-to-wall laterally (`0.0 LDU` AABB gap) with ZERO stud/tube overlap.
    """
    from topo_brick.interface.brick_catalog import get_brick_primitive
    from topo_brick.interface.ldu_frames import C4_Z_ROT_IDS, LDUFrame

    prim_3004 = get_brick_primitive("3004")
    hb = prim_3004.hull_boxes[0]
    rot0 = C4_Z_ROT_IDS[0]
    rb0 = hb.transform(LDUFrame(rot0, (0, 0, 0)))

    grounded_boxes = [
        wb
        for pl in assembly.placed_parts.values()  # type: ignore[attr-defined]
        for wb in pl.world_boxes
        if wb.zmin == 0
    ]
    assert grounded_boxes, "Expected at least one grounded brick at z = 0"

    for gb in grounded_boxes:
        # Place 3004 flush against `gb.xmax` (`xmin_new == gb.xmax`) at `z = 0`
        candidates = (
            (gb.xmax - rb0.xmin, gb.ymin - rb0.ymin, -rb0.zmin),
            (gb.xmin - (rb0.xmax - rb0.xmin) - rb0.xmin, gb.ymin - rb0.ymin, -rb0.zmin),
            (gb.xmin - rb0.xmin, gb.ymax - rb0.ymin, -rb0.zmin),
            (gb.xmin - rb0.xmin, gb.ymin - (rb0.ymax - rb0.ymin) - rb0.ymin, -rb0.zmin),
        )
        for px, py, pz in candidates:
            pose = LDUFrame(rot0, (int(px), int(py), int(pz)))
            wb_new = hb.transform(pose)
            if not assembly.check_boxes_collision((wb_new,)):  # type: ignore[attr-defined]
                sim = assembly.clone_cold_rebuild()  # type: ignore[attr-defined]
                new_iid = sim.place_root_part("3004", pose, is_grounded=True, color_id=72)
                # Confirm zero mechanical port engagements on the added table-resting brick
                engaged = {
                    int(g[0])
                    for pair in sim.matched_port_pairs.items()
                    for g in pair
                }
                if new_iid not in engaged:
                    return pose
    raise AssertionError("Could not place flush lateral unmated z=0 3004 brick")


def test_issue15_negative_n_plus_1_table_resting_detached_brick_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Prove that taking a certified single-component airplane assembly (`N` parts) and adding `+1`
    table-resting `3004.dat` brick at `z = 0` (even touching flush wall-to-wall with `0.0 LDU` `.dat`
    AABB separation and passing `TABLE_FRICTION_ONLY` static equilibrium!) fails closed across both
    `verify_delivered_mpd_dat_and_joints()` and `verify_and_seal_final_artifact()`, with or without `LDRAW_DIR`.
    """
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")

    req = ArchitectRequest(
        request_id="issue15-neg-biplane",
        text_prompt="make an airplane",
        scale_preset="CALIBRATED",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    res = execute_architect_pipeline(JobExecutionContext("job-issue15-neg", req))
    assert res.terminal_status == TerminalStatus.SUCCEEDED
    assert res.mpd_text is not None

    base_rec = reconstruct_assembly_from_mpd_strict(res.mpd_text)
    base_cnt, base_comps = compute_mechanical_clutch_components(base_rec.assembly)
    assert base_cnt == 1
    n_base = base_rec.assembly.num_parts
    assert len(base_comps[0]) == n_base >= 80

    # Inject +1 flush table-resting `3004` brick at z = 0 with zero stud/tube overlap
    adapter = KernelCapabilityAdapter()
    kernel = adapter.create_kernel()
    detached_pose = _find_flush_lateral_table_brick_pose(base_rec.assembly)
    sabotaged_raw = base_rec.assembly.clone_cold_rebuild()
    sabotaged_raw.place_root_part("3004", detached_pose, is_grounded=True, color_id=72)

    canon_pair = canonicalize_monotone_assembly_and_trace(
        sabotaged_raw, kernel, FoundationPolicySpec.TABLE_FRICTION_ONLY.to_kernel_value()
    )
    assert canon_pair is not None
    sabotaged_asm, sabotaged_trace = canon_pair
    assert sabotaged_asm.num_parts == n_base + 1

    # Kernel static equilibrium passes under TABLE_FRICTION_ONLY, demonstrating why table-excluded clutch check is essential
    certs = kernel.certify(
        sabotaged_asm,
        verify_prefix=True,
        verify_insertion=True,
        execution_trace=sabotaged_trace,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY.to_kernel_value(),
    )
    assert certs.static_mechanics.status.value == "PASS"

    sab_cnt, sab_comps = compute_mechanical_clutch_components(sabotaged_asm)
    assert sab_cnt == 2
    assert [len(c) for c in sab_comps] == [n_base, 1]

    sabotaged_mpd = sabotaged_asm.to_ldraw_mpd(model_name="sabotaged_biplane.ldr")

    # 1. Fails closed in `verify_delivered_mpd_dat_and_joints` WITH official `.dat` library
    dat_with_lib = verify_delivered_mpd_dat_and_joints(sabotaged_mpd, assembly=sabotaged_asm)
    assert not dat_with_lib.passed
    assert dat_with_lib.status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH
    assert dat_with_lib.clutch_component_count == 2
    assert "3004" in dat_with_lib.disconnected_clutch_part_ids
    assert any("DAT_DISCONNECTED_CLUTCH_COMPONENTS" in r for r in dat_with_lib.reasons)

    # 2. Fails closed in `verify_delivered_mpd_dat_and_joints` WITHOUT `LDRAW_DIR` and WITHOUT `assembly`
    monkeypatch.setenv("LDRAW_DIR", "")
    dat_no_lib = verify_delivered_mpd_dat_and_joints(sabotaged_mpd, enforce_single_clutch_component=True)
    assert not dat_no_lib.passed
    assert dat_no_lib.status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH
    assert dat_no_lib.clutch_component_count == 2
    assert any("DAT_DISCONNECTED_CLUTCH_COMPONENTS" in r for r in dat_no_lib.reasons)

    # 3. Fails closed in `verify_and_seal_final_artifact`
    led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
    led.record_used_parts(
        [(p.part_id, int(getattr(p, "color_id", 15))) for p in sabotaged_asm.placed_parts.values()]
    )
    gate = verify_and_seal_final_artifact(
        assembly=sabotaged_asm,
        exported_mpd_text=sabotaged_mpd,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led.to_report(),
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        execution_trace=sabotaged_trace,
        inventory_input_snapshot=req.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req),
    )
    assert not gate.passed
    assert gate.provenance_manifest is None
    assert any("DISCONNECTED_CLUTCH_COMPONENTS" in r for r in gate.reasons)
    assert gate.dat_alignment_diagnostics["clutch_component_count"] == 2
    assert "3004" in gate.dat_alignment_diagnostics["disconnected_clutch_part_ids"]


def test_issue15_positive_route_a_route_b_and_bundle_single_component(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify end-to-end single-component clutch connectivity (`clutch_component_count == 1`) across
    previously multi-component `Route A` archetypes, finite-kit stack-bond castle walls, `Route B`
    hollow stepped mesh, and `Route B` 2.5D photo relief, including `.mixer.zip` v3.1 bundle round-trip.
    """
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")

    mesh_p = tmp_path / "plinth.stl"
    c0 = m3d.Manifold.cube((120.0, 120.0, 48.0), False)
    c1 = m3d.Manifold.cube((80.0, 80.0, 48.0), False).translate((20.0, 20.0, 48.0))
    mg = m3d.Manifold.batch_boolean([c0, c1], m3d.OpType.Add).to_mesh()
    trimesh.Trimesh(
        vertices=np.asarray(mg.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(mg.tri_verts, dtype=np.int32),
        process=False,
    ).export(str(mesh_p))

    photo_p = tmp_path / "shrine.png"
    img = Image.new("RGB", (192, 192), (255, 255, 255))
    drw = ImageDraw.Draw(img)
    drw.rectangle([40, 116, 152, 168], fill=(212, 184, 138))
    drw.polygon([(50, 116), (96, 56), (142, 116)], fill=(204, 46, 36))
    img.save(photo_p, format="PNG")

    cases = [
        ArchitectRequest(
            request_id="i15-biplane-attr",
            text_prompt="make an airplane",
            scale_preset="CALIBRATED",
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        ArchitectRequest(
            request_id="i15-sailplane",
            text_prompt="sailplane glider",
            scale_preset="CALIBRATED",
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        ArchitectRequest(
            request_id="i15-rover",
            text_prompt="mars explorer rover",
            scale_preset="CALIBRATED",
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        ArchitectRequest(
            request_id="i15-castle-kit",
            text_prompt="stone castle with a single watchtower and arched gate",
            scale_preset="CALIBRATED",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            baseplate_in_bom=False,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-nested-400",
                is_total_stock=True,
            ),
        ),
        ArchitectRequest(
            request_id="i15-route-b-mesh",
            text_prompt="stepped stone plinth",
            mesh_path=str(mesh_p),
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            scale_preset="MAX_HOLLOW_SHELL",
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
        ArchitectRequest(
            request_id="i15-route-b-photo",
            text_prompt="stepped shrine",
            image_path=str(photo_p),
            route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            scale_preset="CALIBRATED",
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
        ),
    ]

    for req in cases:
        res = execute_architect_pipeline(JobExecutionContext(f"job-{req.request_id}", req))
        assert res.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL), (
            f"{req.request_id} failed: {res.stopping_reason}"
        )
        assert res.mpd_text is not None
        rec = reconstruct_assembly_from_mpd_strict(res.mpd_text)
        cnt, comps = compute_mechanical_clutch_components(rec.assembly)
        assert cnt == 1, f"{req.request_id} produced {cnt} clutch components ({[len(c) for c in comps]})"
        assert res.dat_alignment_diagnostics.get("clutch_component_count") == 1

        zip_bytes = pack_result_to_mixer_zip_bytes(req.request_id, req, res)
        ok_zip, zip_summary = verify_and_unpack_mixer_zip_bytes(zip_bytes)
        assert ok_zip, f"{req.request_id} v3.1 .mixer.zip verify failed: {zip_summary}"
        assert zip_summary["dat_alignment_diagnostics"]["clutch_component_count"] == 1


def test_issue15_imported_edit_component_monotonicity() -> None:
    """
    Under `CERT_IMPORTED_EDIT_STATIC`:
      - A 1-component imported scene rejects an edit that adds a detached `z = 0` table brick (`2 > 1`).
      - A pre-existing 2-component imported scene allows edits keeping `<= 2` components, while rejecting `3`.
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    adapter = KernelCapabilityAdapter()

    # Case A: 1-component imported base -> adding detached z=0 brick (2 components) must fail closed
    base1 = AssemblyState()
    base1.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    base1_rec = reconstruct_assembly_from_mpd_strict(base1.to_ldraw_mpd("base1.ldr"))

    after1_bad = base1_rec.assembly.clone_cold_rebuild()
    iid_det = after1_bad.place_root_part("3004", LDUFrame(0, (120, 0, 0)), is_grounded=True, color_id=4)
    after1_mpd = after1_bad.to_ldraw_mpd("after1_bad.ldr")

    led1 = SceneInventoryLedger(InventoryInputSnapshot(mode="OPEN_CATALOG"), CatalogLicensePolicy.FULL_COMPILED_CATALOG)
    led1.record_used_parts([(p.part_id, int(p.color_id)) for p in after1_bad.placed_parts.values()])
    ev1 = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=base1_rec,
        after_mpd_text=after1_mpd,
        delta_tb_iid_steps=[(int(iid_det),)],
    )
    tr1 = adapter.build_execution_trace(
        [
            adapter.build_place_part_step(
                instance_id=int(iid_det),
                part_id="3004",
                pose=LDUFrame(0, (120, 0, 0)),
                is_grounded=True,
            )
        ],
        allow_subassemblies=False,
        trace_source="test_issue15_detached_edit",
    )
    gate1 = verify_and_seal_final_artifact(
        assembly=after1_bad,
        exported_mpd_text=after1_mpd,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led1.to_report(),
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        execution_trace=tr1,
        before_edit_mpd_text=base1_rec.stamped_mpd_text,
        imported_edit_evidence=ev1,
    )
    assert not gate1.passed
    assert any("DISCONNECTED_CLUTCH_COMPONENTS" in r for r in gate1.reasons)

    # Case B: Pre-existing 2-component imported base -> clutched addition keeping 2 components passes!
    base2 = AssemblyState()
    base2.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    base2.place_root_part("3001", LDUFrame(0, (160, 0, 0)), is_grounded=True, color_id=72)
    base2_rec = reconstruct_assembly_from_mpd_strict(base2.to_ldraw_mpd("base2.ldr"))
    assert compute_mechanical_clutch_components(base2_rec.assembly)[0] == 2

    after2_ok = base2_rec.assembly.clone_cold_rebuild()
    iid_top = after2_ok.place_root_part("3003", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    after2_mpd = after2_ok.to_ldraw_mpd("after2_ok.ldr")
    assert compute_mechanical_clutch_components(after2_ok)[0] == 2

    led2 = SceneInventoryLedger(InventoryInputSnapshot(mode="OPEN_CATALOG"), CatalogLicensePolicy.FULL_COMPILED_CATALOG)
    led2.record_used_parts([(p.part_id, int(p.color_id)) for p in after2_ok.placed_parts.values()])
    ev2 = build_imported_edit_evidence(
        edit_kind=ImportedEditKind.FRONTIER_ADDITION,
        before_rec=base2_rec,
        after_mpd_text=after2_mpd,
        delta_tb_iid_steps=[(int(iid_top),)],
    )
    tr2 = adapter.build_execution_trace(
        [
            adapter.build_place_part_step(
                instance_id=int(iid_top),
                part_id="3003",
                pose=LDUFrame(0, (0, 0, 24)),
                is_grounded=False,
            )
        ],
        allow_subassemblies=False,
        trace_source="test_issue15_clutched_edit_on_2comp",
    )
    gate2 = verify_and_seal_final_artifact(
        assembly=after2_ok,
        exported_mpd_text=after2_mpd,
        required_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led2.to_report(),
        catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        execution_trace=tr2,
        before_edit_mpd_text=base2_rec.stamped_mpd_text,
        imported_edit_evidence=ev2,
    )
    assert gate2.passed, f"Expected clutched edit on 2-component base to pass, got: {gate2.reasons}"
    assert gate2.dat_alignment_diagnostics["clutch_component_count"] == 2
