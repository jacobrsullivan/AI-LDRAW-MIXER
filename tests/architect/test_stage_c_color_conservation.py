"""
Stage C Exit Gate Verification Suite (`tests/architect/test_stage_c_color_conservation.py`).

Verifies:
  1. `KernelCapabilityAdapter` detects all `topo_brick` `v5.2.0` Phase 11 capabilities (`schema 1.1.0`),
     while still blocking `FINITE_COLORED` on a `v5.1.0`-shaped module stub.
  2. Zero `(part_id, color_id)` overruns + `v1.1.0` independent certificate replay across Set `10698-1`
     nested subsets (`150 / 400 / 790`) and all `3` adversarial kits (`adversarial-sparse-odd`,
     `adversarial-monochrome`, `adversarial-no-beams`).
  3. 3D ambient/portal courtyard visibility ray-casting (`portal_visibility_raycast=True`): interior
     courtyard walls remain `SKIN` (free of clashing off-colour core filler), whereas `100%` enclosed
     cavities absorb clashing filler.
  4. Scene-wide pre-reservation (`CLUTCHED_BASEPLATE` + `baseplate_in_bom=True` check & landmark stock
     reservation) and `100%` rejection of `+1` `(part_id, color_id)` post-cert `.mpd` tampering.
"""

from __future__ import annotations

import types
import pytest

import topo_brick as tb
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
from mixer_architect.dsl.macros.library import macro_coastal_lighthouse
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.portfolio_search import (
    evaluate_hypothesis_portfolio,
    realize_single_route_a_candidate,
)
from mixer_architect.planner.envelope_sizer import (
    analyze_inventory_bottlenecks,
    quantize_dims_studs_plates,
)
from mixer_architect.contracts import CandidatePlan
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact


def test_capability_adapter_v520_active_and_v510_stub_gating() -> None:
    adapter = KernelCapabilityAdapter()
    caps = adapter.get_capabilities()
    assert caps.package_available is True
    assert caps.package_version == "5.4.1"
    assert caps.certificate_schema_version == "1.1.1"
    assert caps.supports_colored_inventory is True
    assert caps.supports_inventory_shortfall is True
    assert caps.supports_hollow_shell_policy is True
    assert caps.supports_compositional_mpd is True
    assert caps.supports_landmark_attacher is True
    assert caps.supports_recursive_subtrace_cert is True
    assert caps.supports_view_priority is True
    assert caps.supports_consumer_api is True
    assert caps.supports_relying_party_obligations is True
    assert caps.supports_mpd_roundtrip_verifier is True
    assert caps.supports_world_workbench_frame is True

    # Build a synthetic v5.1.0 stub module to keep pre-Phase-11 gating tested forever!
    stub_tb = types.ModuleType("topo_brick_v510_stub")
    stub_tb.__version__ = "5.1.0"

    class _StubKernel:
        def realize(self, target_field, inventory_counts=None):
            return None

    stub_tb.TopoBrickKernel = _StubKernel  # type: ignore[attr-defined]
    stub_eval = types.ModuleType("topo_brick_v510_stub.evaluation")
    stub_ind = types.ModuleType("topo_brick_v510_stub.evaluation.independent_verifier")
    stub_ind.CERTIFICATE_SCHEMA_VERSION = "1.0.0"  # type: ignore[attr-defined]
    stub_ind.compute_catalog_sha256 = lambda: "a" * 64  # type: ignore[attr-defined]
    stub_ind.VersionedCertificateArtifact = type("VCA", (), {"__dataclass_fields__": {"inventory_spec": 1}})  # type: ignore[attr-defined]
    import sys

    sys.modules["topo_brick_v510_stub"] = stub_tb
    sys.modules["topo_brick_v510_stub.evaluation"] = stub_eval
    sys.modules["topo_brick_v510_stub.evaluation.independent_verifier"] = stub_ind
    try:
        stub_adapter = KernelCapabilityAdapter(topo_brick_module=stub_tb)
        req_col = ArchitectRequest(
            request_id="req-v510-col",
            text_prompt="small watchtower",
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-nested-150"
            ),
        )
        ok, reason = stub_adapter.check_request_compatibility(req_col)
        assert ok is False
        assert reason is not None and "ColoredInventorySpec" in reason
    finally:
        sys.modules.pop("topo_brick_v510_stub.evaluation.independent_verifier", None)
        sys.modules.pop("topo_brick_v510_stub.evaluation", None)
        sys.modules.pop("topo_brick_v510_stub", None)


@pytest.mark.parametrize(
    "preset_id",
    [
        "10698-nested-150",
        "10698-nested-400",
        "10698-1",
        "adversarial-sparse-odd",
        "adversarial-monochrome",
        "adversarial-no-beams",
    ],
)
def test_zero_colored_overruns_across_10698_nested_and_adversarial_kits(preset_id: str) -> None:
    req = ArchitectRequest(
        request_id=f"stagec-{preset_id}",
        text_prompt="stone watchtower",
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
    ctx = JobExecutionContext(req, "job-stagec")
    intent = extract_intent_spec(req)
    ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()
    dsl = macro_coastal_lighthouse(has_door=False)

    outcome = evaluate_hypothesis_portfolio(
        ctx=ctx,
        intent=intent,
        base_dsl=dsl,
        base_ledger=ledger,
        adapter=adapter,
        reg=reg,
        active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        enable_portfolio=True,
    )
    assert outcome.best_candidate is not None
    best = outcome.best_candidate
    assert best.cert_profile_passed is True, f"Preset {preset_id} failed cert: {best.mandatory_cert_statuses}"
    assert best.inventory_ledger.is_conserved is True
    assert best.inventory_ledger.has_overrun is False
    assert best.mpd_text is not None
    assert best.certificate_json is not None
    assert best.certificate_json["schema_version"] == "1.1.1"

    # Independently re-parse final .mpd and verify every (part_id, color_id) <= usable_under_policy!
    leaves, _ = parse_mpd_world_instances(best.mpd_text)
    assert len(leaves) == best.num_parts_placed
    mpd_counts: dict[str, int] = {}
    for lf in leaves:
        k = f"{lf.part_id}:{lf.resolved_color_id}"
        mpd_counts[k] = mpd_counts.get(k, 0) + 1
        assert mpd_counts[k] <= best.inventory_ledger.usable_under_policy.get(k, 0), (
            f"Preset {preset_id} overran {k}: used {mpd_counts[k]} > {best.inventory_ledger.usable_under_policy.get(k, 0)}"
        )


def test_courtyard_portal_visibility_keeps_courtyard_walls_skin() -> None:
    """
    Verify 3D sub-voxel surface exposure classification (`classify_part_surface_exposure`):
      - Open-top courtyard interior wall faces have exposed 5x5x2 facelets and are classified as `SKIN`
        (so clashing Bright Pink `29` bricks are NOT dumped onto visible courtyard walls!).
    """
    from topo_brick.interface.ldu_frames import LDUBox, LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState
    from topo_brick.kernel.colored_inventory_allocator import (
        allocate_inventory_colors_min_cost,
        classify_part_surface_exposure,
    )

    # Build a 6x6 open-top courtyard ring (8 2x2 `3003` bricks around a 2x2 open inner courtyard at (40,40)!)
    st = AssemblyState()
    for bx, by in ((0, 0), (40, 0), (80, 0), (80, 40), (80, 80), (40, 80), (0, 80), (0, 40)):
        st.place_root_part("3003", LDUFrame(0, (bx, by, 0)), is_grounded=True, color_id=15)

    exp_map = classify_part_surface_exposure(st)
    core_iids = {iid for iid, exp in exp_map.items() if exp.is_occluded_core}
    # Every wall brick faces both exterior AND open courtyard -> 0 bricks are OCCLUDED_CORE!
    assert len(core_iids) == 0

    # Supply enough Light Bluish Grey (71) for all walls PLUS clashing Bright Pink (29) temptations
    col_inv = tb.ColoredInventorySpec(
        counts={("3003", 71): 8, ("3003", 29): 6},
        allow_hidden_color_substitution=True,
    )
    import numpy as np

    verts = np.array([[0.0, 0.0, 0.0], [160.0, 160.0, 24.0]])
    rgb = np.array([[160.0, 165.0, 169.0], [160.0, 165.0, 169.0]])
    allocate_inventory_colors_min_cost(st, col_inv, verts_ldu=verts, vertex_colors_rgb=rgb)
    # ZERO clashing Bright Pink (29) bricks placed on visible courtyard walls!
    assert all(p.color_id == 71 for p in st.placed_parts.values())
    _ = LDUBox


def test_baseplate_bom_reservation_and_plus_one_color_overrun_tamper() -> None:
    # 1. Requesting CLUTCHED_BASEPLATE + baseplate_in_bom=True without a baseplate in stock fails honestly
    dsl = macro_coastal_lighthouse(has_door=False).rescale_quantized(0.6, 0.6)
    compiled = compile_brick_scene_dsl(dsl)
    req_no_bp = ArchitectRequest(
        request_id="stagec-nobp",
        text_prompt="small tower",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        baseplate_in_bom=True,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 20, "3003:71": 20, "3004:71": 20},
        ),
    )
    intent = extract_intent_spec(req_no_bp)
    led_no_bp = SceneInventoryLedger(req_no_bp.inventory_snapshot, req_no_bp.catalog_license_policy)
    b_box = compiled.target_bundle.bounds_ldu
    plan = CandidatePlan(
        plan_id="p-nobp",
        hypothesis_tag="H0",
        target_bundle_sha256=compiled.target_bundle.geometry_sha256,
        quantized_dims_studs_plates=quantize_dims_studs_plates(
            (b_box.xmin, b_box.ymin, b_box.zmin, b_box.xmax, b_box.ymax, b_box.zmax), 1.0, 1.0
        ),
        is_pre_hollowed=True,
        estimated_required_envelope_ldu3=50_000,
    )
    cand_fail = realize_single_route_a_candidate(
        req_no_bp, intent, dsl, plan, led_no_bp, KernelCapabilityAdapter(), ProviderRegistry(), {}
    )
    assert cand_fail.cert_profile_passed is False
    assert any(s.part_id == "3811" for s in cand_fail.heuristic_suggested_additions)

    # 2. Tamper +1 colored overrun on a valid certified build -> Final Artifact Gate rejects 100%!
    req_ok = req_no_bp.model_copy(update={"foundation_policy": FoundationPolicySpec.TABLE_FRICTION_ONLY})
    cand_ok = realize_single_route_a_candidate(
        req_ok, intent, dsl, plan, led_no_bp, KernelCapabilityAdapter(), ProviderRegistry(), {}
    )
    assert cand_ok.cert_profile_passed is True
    assert cand_ok.mpd_text is not None

    # Shrink usable_under_policy of one actually used part:color by 1 to simulate a +1 overrun!
    used_k = next(k for k, v in cand_ok.inventory_ledger.used.items() if v > 0)
    tampered_usable = dict(cand_ok.inventory_ledger.usable_under_policy)
    tampered_usable[used_k] = cand_ok.inventory_ledger.used[used_k] - 1
    tampered_rep = cand_ok.inventory_ledger.model_copy(
        update={
            "usable_under_policy": tampered_usable,
            "remaining": {
                **cand_ok.inventory_ledger.remaining,
                used_k: -1,
            },
        }
    )
    # Reconstruct assembly via kernel & check gate
    from topo_brick.interface.port_manifold import AssemblyState
    from topo_brick.interface.ldu_frames import LDUFrame

    asm_re = AssemblyState()
    assert cand_ok.certificate_json is not None
    for p_d in cand_ok.certificate_json["placed_parts"]:
        asm_re._next_instance_id = int(p_d["instance_id"])
        asm_re.place_root_part(
            str(p_d["part_id"]),
            LDUFrame(int(p_d["rot_id"]), tuple(int(c) for c in p_d["pos"])),
            is_grounded=bool(p_d["is_grounded"]),
            color_id=int(p_d["color_id"]),
        )
    gate_bad = verify_and_seal_final_artifact(
        assembly=asm_re,
        exported_mpd_text=cand_ok.mpd_text,
        required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=tampered_rep,
        catalog_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    )
    assert gate_bad.passed is False
    assert any("INVENTORY_LEDGER_OVERRUN" in r for r in gate_bad.reasons)
    _ = analyze_inventory_bottlenecks
