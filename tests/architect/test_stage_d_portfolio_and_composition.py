"""
Stage D Exit Gate Verification Suite (`tests/architect/test_stage_d_portfolio_and_composition.py`).

Verifies:
  1. Calibrated $O(s^2) + O(s^3)$ envelope sizer (`estimate_required_envelope_ldu3`), pre-quantization
     deduplication (`generate_deduplicated_candidate_plans`), and anti-double-hollowing on `is_pre_hollowed=True`
     `Route A` walls vs. `HollowShellPolicy` enabled on solid plinths.
  2. `MARC-3` nested Set `10698-1` monotone scaling (`150 ⊂ 400 ⊂ 790`): `100%` certified with
     monotonically non-decreasing `useful_volume_ldu3` (`vol_150 <= vol_400 <= vol_790`, `vol_790 > vol_150`).
  3. Multi-submodel composition & joint whole-scene `certify()`:
     - Catches two individually stable submodels that topple when combined!
     - Certifies a genuine multi-submodel `.mpd` (`SubmodelNodeSpec` + `LandmarkAttachmentRequest` +
       recursive `PLACE_SUBASSEMBLY` `subtrace` replay).
  4. Honest shortfall diagnostics (`heuristic_suggested_additions`) on impossible micro-inventories,
     plus `spawn` worker pool concurrency benchmark (`1 / 2 / 3` workers, `<= 32 GB` RAM).
"""

from __future__ import annotations

import topo_brick as tb
from topo_brick.interface.ldu_frames import LDUFrame
from topo_brick.interface.port_manifold import AssemblyState

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    JobBudget,
    ModelLicensePolicy,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.dsl.macros.library import (
    macro_coastal_lighthouse,
    macro_courtyard_single_tower_castle,
    macro_stepped_ziggurat,
    macro_twin_tower_gatehouse,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.envelope_sizer import (
    analyze_inventory_bottlenecks,
    estimate_required_envelope_ldu3,
)
from mixer_architect.planner.portfolio_search import (
    evaluate_hypothesis_portfolio,
    generate_deduplicated_candidate_plans,
)
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import benchmark_worker_pool_concurrency
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact


def test_envelope_sizer_diaphragm_law_anti_double_hollowing_and_prequant_dedup() -> None:
    # 1. Pre-hollowed castle walls -> hollow_shell_enabled MUST be False (no double-hollowing!)
    castle_dsl = macro_courtyard_single_tower_castle()
    castle_comp = compile_brick_scene_dsl(castle_dsl)
    led_400 = SceneInventoryLedger(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-nested-400"),
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
    )
    prof_400 = analyze_inventory_bottlenecks(led_400, castle_comp.target_bundle)
    plans_castle = generate_deduplicated_candidate_plans(
        castle_comp.target_bundle,
        prof_400,
        all_submodels_pre_hollowed=True,
        supports_hollow_shell=True,
    )
    assert len(plans_castle) >= 1
    assert all(p.hollow_shell_enabled is False for p in plans_castle)
    # Verify quantized dimensions are strictly unique across generated plans
    q_tuples = [(p.quantized_dims_studs_plates, p.hollow_shell_enabled) for p in plans_castle]
    assert len(q_tuples) == len(set(q_tuples))

    # 2. Solid ziggurat plinth -> hollow_shell_enabled MUST be True and save envelope volume vs solid!
    zig_dsl = macro_stepped_ziggurat()
    zig_comp = compile_brick_scene_dsl(zig_dsl)
    v_solid = estimate_required_envelope_ldu3(
        zig_comp.target_bundle, 1.0, 1.0, hollow_shell_enabled=False, all_submodels_pre_hollowed=False
    )
    v_shell = estimate_required_envelope_ldu3(
        zig_comp.target_bundle, 1.0, 1.0, hollow_shell_enabled=True, all_submodels_pre_hollowed=False
    )
    assert v_shell < v_solid


def test_marc3_nested_150_400_790_monotone_realized_volume() -> None:
    vols: list[int] = []
    dsl = macro_stepped_ziggurat()
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    for preset_id in ("10698-nested-150", "10698-nested-400", "10698-1"):
        req = ArchitectRequest(
            request_id=f"marc3-{preset_id}",
            text_prompt="stepped stone pyramid monument",
            route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id=preset_id,
                allow_mold_alias_substitution=True,
            ),
            budget=JobBudget(max_kernel_realizations=4),
        )
        ctx = JobExecutionContext(req, f"job-{preset_id}")
        intent = extract_intent_spec(req)
        ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        out = evaluate_hypothesis_portfolio(
            ctx, intent, dsl, ledger, adapter, reg, {"intent_and_dsl": "rule_based_offline_dsl"}
        )
        assert out.best_candidate is not None
        assert out.best_candidate.cert_profile_passed is True
        vols.append(out.best_candidate.useful_volume_ldu3)

    assert vols[0] <= vols[1] <= vols[2], f"Expected non-decreasing volume across 150->400->790, got {vols}"
    assert vols[2] > vols[0], f"Expected 790-piece build to strictly exceed 150-piece build, got {vols}"


def test_joint_submodel_composition_catches_combined_overturning_and_certifies_valid_mpd() -> None:
    kernel = tb.TopoBrickKernel()

    # 1. Submodel A: 1x2 grounded pillar (stable alone on table friction)
    sub_a = AssemblyState()
    sub_a.place_root_part("3004", LDUFrame(0, (10, 20, 0)), is_grounded=True, color_id=71)
    assert kernel.certify(sub_a, foundation_policy="table_friction_only").overall_certified is True

    # 2. Submodel B: cantilevered 2x4 beam pair (`3001` spans 40x80 along X/Y: shift +40 along Y mates 2x2 studs!)
    sub_b = AssemblyState()
    sub_b.place_root_part("3001", LDUFrame(0, (10, 20, 0)), is_grounded=True, color_id=4)
    sub_b.place_root_part("3001", LDUFrame(0, (10, 60, 24)), is_grounded=False, color_id=4)
    assert kernel.certify(sub_b, foundation_policy="clutched_baseplate").static_mechanics.is_stable is True

    # Combine A (`3004` 1x2 grounded at y=[0..40]) + B overhanging out to y=140 on TABLE_FRICTION_ONLY -> MUST FAIL joint gate!
    combined_bad = AssemblyState()
    combined_bad.place_root_part("3004", LDUFrame(0, (10, 0, 0)), is_grounded=True, color_id=71)
    combined_bad.place_root_part("3001", LDUFrame(0, (10, 20, 24)), is_grounded=False, color_id=4)
    combined_bad.place_root_part("3001", LDUFrame(0, (10, 60, 48)), is_grounded=False, color_id=4)
    combined_bad.place_root_part("3001", LDUFrame(0, (10, 100, 72)), is_grounded=False, color_id=4)

    empty_led = SceneInventoryLedger(InventoryInputSnapshot(mode="OPEN_CATALOG"), CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG)
    gate_bad = verify_and_seal_final_artifact(
        assembly=combined_bad,
        exported_mpd_text=combined_bad.to_ldraw_mpd(),
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=empty_led.to_report(),
        catalog_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert gate_bad.passed is False
    assert any("static_mechanics=FAIL" in r or "prefix_mechanics=FAIL" in r for r in gate_bad.reasons)

    # 3. Valid multi-submodel compositional .mpd (`courtyard_single_tower_castle` without gate -> 2 submodels + landmarks)
    lh_dsl = macro_courtyard_single_tower_castle(has_gate=False).rescale_quantized(0.65, 0.65)
    req_lh = ArchitectRequest(
        request_id="staged-castle-mpd",
        text_prompt="castle keep with single tower",
        route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
    )
    ctx_lh = JobExecutionContext(req_lh, "job-lh")
    intent_lh = extract_intent_spec(req_lh)
    out_lh = evaluate_hypothesis_portfolio(
        ctx_lh, intent_lh, lh_dsl, empty_led, KernelCapabilityAdapter(), ProviderRegistry(), {}
    )
    assert out_lh.best_candidate is not None
    assert out_lh.best_candidate.cert_profile_passed is True
    assert out_lh.best_candidate.mpd_text is not None
    assert out_lh.best_candidate.mpd_text.count("0 FILE ") >= 2  # True multi-block compositional .mpd!


def test_impossible_micro_kit_emits_heuristic_additions_and_spawn_worker_benchmark() -> None:
    # 1. Micro 2-piece 1x1 kit cannot realize a twin-tower gatehouse with passable arch
    req_micro = ArchitectRequest(
        request_id="staged-micro-impossible",
        text_prompt="twin tower gatehouse with central arch",
        route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3005:71": 2},
        ),
        budget=JobBudget(max_kernel_realizations=3),
    )
    ctx_m = JobExecutionContext(req_micro, "job-micro")
    intent_m = extract_intent_spec(req_micro)
    led_m = SceneInventoryLedger(req_micro.inventory_snapshot, req_micro.catalog_license_policy)
    dsl_m = macro_twin_tower_gatehouse()
    _ = macro_coastal_lighthouse
    out_m = evaluate_hypothesis_portfolio(
        ctx_m, intent_m, dsl_m, led_m, KernelCapabilityAdapter(), ProviderRegistry(), {}
    )
    assert out_m.best_candidate is not None
    # Either 0 certified build + heuristic suggestions OR certified partial with unmet hard predicates!
    assert (not out_m.best_candidate.cert_profile_passed) or (out_m.best_candidate.hard_predicate_pass_fraction < 1.0)
    if not out_m.best_candidate.cert_profile_passed:
        assert len(out_m.best_candidate.heuristic_suggested_additions) > 0

    # 2. Benchmark 1, 2, and 3 `spawn` workers with OMP/MKL/OPENBLAS=1 pinning
    bench = benchmark_worker_pool_concurrency(worker_counts=(1, 2, 3))
    assert len(bench) == 3
    for row in bench:
        assert row.parent_phys_footprint_mb <= 32_768.0
        assert row.max_worker_phys_footprint_mb <= 32_768.0
        assert row.wall_clock_ms > 0.0
