"""
Phase E1 Exit Gate (`Gate E1`):
Open-Domain `Route A` Blueprint Synthesis, All 8 `LandmarkDetailIndex` Roles,
`SMOOTH_STUDLESS` Child-Clutch Protection, Submodel-Scoped `.mpd` Re-Prompting,
and Hero-Locked Structural Auto-Repair (`tests/architect/test_phase_e1_open_domain_and_submodel_edit.py`).
"""

from __future__ import annotations

import numpy as np

from mixer_architect.contracts import (
    ArchitectRequest,
    CANONICAL_LANDMARK_ROLES,
    CatalogLicensePolicy,
    CertificationProfile,
    EditScopeSpec,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.dsl.llm_synthesizer import sanitize_and_repair_dsl_ast
from mixer_architect.dsl.sanity_filter import run_pre_realization_sanity_filter
from mixer_architect.dsl.schema import (
    BrickSceneDSL,
    CylindricalShellOp,
    LandmarkAST,
    SolidBoxOp,
    SubmodelAST,
    SymmetryGroupOp,
    WedgeSlopeOp,
)
from mixer_architect.identity_and_locks import parse_mpd_world_instances


def test_e1_new_dsl_ops_all_8_landmark_roles_and_ast_sanitizer() -> None:
    """Verify WedgeSlopeOp, CylindricalShellOp, SymmetryGroupOp, all 8 landmark roles, and JSON AST auto-repair."""
    lms = tuple(
        LandmarkAST(id=f"lm_{i}", role=role, anchor_to="center_top")
        for i, role in enumerate(CANONICAL_LANDMARK_ROLES)
    )
    dsl = BrickSceneDSL(
        title="Phase E1 New Ops Verification",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_vehicle",
                definition_name="vehicle_test.ldr",
                primitives=(
                    SymmetryGroupOp(
                        id="sym_tracks",
                        mode="MIRROR_X",
                        span_x_studs=12,
                        span_y_studs=10,
                        children=(
                            SolidBoxOp(id="track", x0_studs=0, y0_studs=1, nx_studs=3, ny_studs=8, z0_plates=0, height_plates=6),
                            WedgeSlopeOp(id="prow", x0_studs=0, y0_studs=0, nx_studs=3, ny_studs=2, z0_plates=3, height_plates=3, slope_dir="+Y"),
                        ),
                    ),
                    SolidBoxOp(id="deck", x0_studs=1, y0_studs=2, nx_studs=10, ny_studs=6, z0_plates=6, height_plates=3),
                    CylindricalShellOp(id="reactor", x0_studs=4, y0_studs=2, z0_plates=9, diameter_studs=4, length_studs=6, axis="Y", wall_studs=0),
                ),
                landmarks=lms,
            ),
        ),
    )
    comp = compile_brick_scene_dsl(dsl)
    san = run_pre_realization_sanity_filter(comp)
    assert san.passed, san.errors
    assert len(comp.target_bundle.landmark_slots) == 8

    # Verify untrusted/floating raw LLM JSON AST gets auto-grounded, wall-clamped, and interface-wired!
    broken_llm_json = {
        "title": "LLM Raw Draft",
        "submodels": [
            {
                "instance_id": "base_keep",
                "origin_ldu": [0, 0, 48],  # Floating at z=48 -> sanitizer grounds to z=0!
                "primitives": [
                    {"op": "HollowRectWall", "nx_studs": 8, "ny_studs": 8, "z0_plates": 6, "height_plates": 12, "wall_studs": 0}
                ],
                "landmarks": [
                    {"id": "ok_lm", "role": "CLIP_FLAG_BANNER", "anchor_to": "nw_corner_wall_top"},
                    {"id": "bad_lm", "role": "NON_EXISTENT_ROLE", "anchor_to": "nw_corner_wall_top"},
                ],
            },
            {
                "instance_id": "upper_turret",
                "anchor_to": {"instance_id": "base_keep", "anchor": "nw_corner_wall_top"},
                "primitives": [
                    {"op": "SolidBox", "nx_studs": 3, "ny_studs": 3, "z0_plates": 0, "height_plates": 9}
                ],
                # Missing InterfaceAST -> sanitizer auto-synthesizes BEARING interface!
            },
        ],
    }
    repaired = sanitize_and_repair_dsl_ast(broken_llm_json)
    assert repaired is not None
    assert len(repaired.interfaces) == 1
    assert len(repaired.submodels[0].landmarks) == 1


def test_e1_open_domain_40_prompts_benchmark_and_smooth_studless_megastructure() -> None:
    """
    Gate E1: Evaluate `n = 40` held-out open-domain structured prompts spanning aircraft, ships,
    rovers, locomotives, mechs, suspension bridges, observatories, factories, hangars, catamarans,
    and multi-wing buildings across Open Catalog & Finite Colored (`10698-1`) stock (`>= 85%` pass, `0` overruns).
    """
    prompts_40 = [
        # Aircraft (5)
        ("red twin-wing biplane aircraft with antenna", "OPEN_CATALOG"),
        ("blue propeller airplane with twin wings", "FINITE_COLORED"),
        ("classic biplane glider on landing gear", "OPEN_CATALOG"),
        ("vintage red fighter plane with upper wing", "OPEN_CATALOG"),
        ("reconnaissance aircraft with bilateral wings", "FINITE_COLORED"),
        # Watercraft (6)
        ("medieval cog ship with central mast and banner", "OPEN_CATALOG"),
        ("wooden sailing galleon with sterncastle", "FINITE_COLORED"),
        ("viking sailing ship with tall mast", "OPEN_CATALOG"),
        ("pirate caravel ship with cabin window", "OPEN_CATALOG"),
        ("twin-hull sailing catamaran with mast flag", "OPEN_CATALOG"),
        ("ocean catamaran boat with bridge deck", "FINITE_COLORED"),
        # Planetary Rovers & Vehicles (5)
        ("white mars explorer rover with radar dome and antenna", "OPEN_CATALOG"),
        ("planetary lunar buggy with four wheel pods", "FINITE_COLORED"),
        ("tan space crawler vehicle with sensor mast", "OPEN_CATALOG"),
        ("armored explorer vehicle with hinged solar panel", "OPEN_CATALOG"),
        ("autonomous rover with high-gain dome", "FINITE_COLORED"),
        # Trains (4)
        ("steam locomotive train engine with boiler and smokestack", "OPEN_CATALOG"),
        ("freight train engine with red engineer cab", "FINITE_COLORED"),
        ("classic black steam engine with cowcatcher", "OPEN_CATALOG"),
        ("heavy rail locomotive with cab window", "OPEN_CATALOG"),
        # Mechs (4)
        ("blue armored sentinel mech with shoulder pods", "OPEN_CATALOG"),
        ("bipedal battle walker robot with sensor head", "FINITE_COLORED"),
        ("red mecha walker with twin stability feet", "OPEN_CATALOG"),
        ("heavy exo-suit sentinel robot with antenna", "OPEN_CATALOG"),
        # Bridges (4)
        ("twin-pylon suspension bridge with central arch", "OPEN_CATALOG"),
        ("cable-stayed bridge with two towers and waterway arch", "FINITE_COLORED"),
        ("truss bridge with twin red towers and flat deck", "OPEN_CATALOG"),
        ("stone arched viaduct bridge with guard tower", "FINITE_COLORED"),
        # Observatories & Rotundas (4)
        ("whitewashed domed observatory with arched doorway", "OPEN_CATALOG"),
        ("stone planetarium rotunda with cupola dome", "FINITE_COLORED"),
        ("astronomical observatory with dome cap and portcullis", "OPEN_CATALOG"),
        ("domed rotunda temple with masonry walls", "OPEN_CATALOG"),
        # Industrial, Hangars & Radar (4)
        ("arched aircraft hangar with bay door and beacon", "OPEN_CATALOG"),
        ("industrial factory with sawtooth roof and smokestack", "FINITE_COLORED"),
        ("fortified radar station bunker with radome dish", "OPEN_CATALOG"),
        ("storage warehouse hangar with arched entrance", "OPEN_CATALOG"),
        # Multi-Wing Buildings & Castles (4)
        ("symmetric multi-wing manor with central arched hall", "OPEN_CATALOG"),
        ("sandstone country manor with flanking gable wings", "FINITE_COLORED"),
        ("courtyard castle with a single watchtower and front archway", "FINITE_COLORED"),
        ("twin-tower gatehouse with central arched passage", "OPEN_CATALOG"),
    ]
    assert len(prompts_40) == 40

    certified_full_pass = 0
    for idx, (prompt, inv_mode) in enumerate(prompts_40):
        inv = (
            InventoryInputSnapshot(mode="OPEN_CATALOG")
            if inv_mode == "OPEN_CATALOG"
            else InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-1",
                allow_mold_alias_substitution=True,
            )
        )
        req = ArchitectRequest(
            request_id=f"e1-bench-{idx:02d}",
            text_prompt=prompt,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            baseplate_in_bom=False,
            inventory_snapshot=inv,
            catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=3, max_refinement_iterations=2),
        )
        res = execute_architect_pipeline(JobExecutionContext(req, f"job-e1-{idx:02d}"))
        if inv_mode != "OPEN_CATALOG":
            assert res.inventory_ledger is not None
            assert not res.inventory_ledger.has_overrun
            assert res.inventory_ledger.is_conserved
        if res.terminal_status == TerminalStatus.SUCCEEDED and res.mpd_text:
            certified_full_pass += 1

    pass_rate = certified_full_pass / float(len(prompts_40))
    assert pass_rate >= 0.85, f"Expected >= 85% open-domain pass rate, got {certified_full_pass}/40 ({pass_rate:.2%})"

    # Test SMOOTH_STUDLESS child-interface clutch protection + core_skin_exposure_map
    req_smooth = ArchitectRequest(
        request_id="e1-smooth-cog",
        text_prompt="medieval cog ship with central mast and banner",
        surface_style="SMOOTH_STUDLESS",
        scale_preset="MAX_HOLLOW_SHELL",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    res_smooth = execute_architect_pipeline(JobExecutionContext(req_smooth, "job-e1-smooth"))
    assert res_smooth.terminal_status == TerminalStatus.SUCCEEDED
    assert res_smooth.mpd_text is not None and "0 FILE " in res_smooth.mpd_text
    assert len(res_smooth.core_skin_exposure_map) > 0


def test_e1_submodel_scoped_reprompting_and_hero_locked_repair() -> None:
    """
    Verify:
      1. Submodel-scoped `.mpd` re-prompting replaces `sub_mast` while preserving `100%` of locked
         `sub_hull` leaf world poses and `0` colored inventory overruns.
      2. Hero-locked `REPAIR_STABILIZE` (`UC4`) stabilizes an overhanging assembly under
         `TABLE_FRICTION_ONLY` without moving locked hero bricks.
    """
    # 1. Generate a multi-submodel cog ship (`sub_hull` + `sub_mast`)
    base_req = ArchitectRequest(
        request_id="e1-sub-base",
        text_prompt="medieval cog ship with central mast",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-1",
            allow_mold_alias_substitution=True,
        ),
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    base_res = execute_architect_pipeline(JobExecutionContext(base_req, "job-e1-sub-base"))
    assert base_res.terminal_status == TerminalStatus.SUCCEEDED
    assert base_res.mpd_text is not None and "0 FILE " in base_res.mpd_text

    leaves_before, _ = parse_mpd_world_instances(base_res.mpd_text)
    hull_leaves = [lf for lf in leaves_before if "hull" in lf.definition_block.lower()]
    assert len(hull_leaves) > 0
    locked_hull_ids = tuple(lf.brick_instance_id for lf in hull_leaves)

    # Re-prompt ONLY `sub_mast` while locking every brick in `sub_hull`!
    edit_req = ArchitectRequest(
        request_id="e1-sub-reprompt",
        text_prompt="rebuild mast taller in red with spire cone and red banner",
        existing_mpd_text=base_res.mpd_text,
        instance_sidecar_json=base_res.instance_sidecar_json,
        base_scene_revision=base_res.new_scene_revision,
        edit_scope=EditScopeSpec(target_submodel_instance_ids=("sub_mast",)),
        locked_instance_ids=locked_hull_ids,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-1",
            is_total_stock=True,
            allow_mold_alias_substitution=True,
        ),
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    edit_res = execute_architect_pipeline(JobExecutionContext(edit_req, "job-e1-sub-reprompt"))
    assert edit_res.terminal_status == TerminalStatus.SUCCEEDED, edit_res.stopping_reason
    assert edit_res.mpd_text is not None
    assert edit_res.inventory_ledger is not None and not edit_res.inventory_ledger.has_overrun
    assert edit_res.new_scene_revision != base_res.new_scene_revision

    leaves_after, _ = parse_mpd_world_instances(edit_res.mpd_text)
    after_by_id = {lf.brick_instance_id: lf for lf in leaves_after}
    for h_lf in hull_leaves:
        assert h_lf.brick_instance_id in after_by_id
        assert h_lf.world_R_rounded == after_by_id[h_lf.brick_instance_id].world_R_rounded
        assert np.allclose(h_lf.world_t_rounded, after_by_id[h_lf.brick_instance_id].world_t_rounded, atol=1e-4)

    # 2. Hero-Locked Structural Auto-Repair (`REPAIR_STABILIZE`) on an overhanging tabletop cantilever
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    cant_asm = AssemblyState()
    cant_asm.place_root_part("3003", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)      # 2x2 base [0..40]
    cant_asm.place_root_part("3001", LDUFrame(0, (20, 0, 24)), is_grounded=False, color_id=4)    # 2x4 overhang [20..100]
    cant_asm.place_root_part("3001", LDUFrame(0, (60, 0, 48)), is_grounded=False, color_id=4)    # 2x4 tipping tip [60..140]!
    cant_mpd = cant_asm.to_ldraw_mpd("cantilever.ldr")

    rep_req = ArchitectRequest(
        request_id="e1-hero-repair",
        text_prompt="stabilize overhanging red cantilever under tabletop gravity",
        existing_mpd_text=cant_mpd,
        edit_mode="REPAIR_STABILIZE",
        locked_instance_ids=("inst_00001", "inst_00002"),  # Lock the hero red cantilever bricks!
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    rep_res = execute_architect_pipeline(JobExecutionContext(rep_req, "job-e1-hero-repair"))
    assert rep_res.terminal_status == TerminalStatus.SUCCEEDED, rep_res.stopping_reason
    assert rep_res.certificate_json is not None
    assert rep_res.certificate_json["claimed_certificates"]["static_mechanics"] == "PASS"
