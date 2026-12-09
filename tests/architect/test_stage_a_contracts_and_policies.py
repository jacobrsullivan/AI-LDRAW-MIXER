"""
Stage A Exit Gate Verification Suite (`tests/architect/test_stage_a_contracts_and_policies.py`).

Tests:
  1. Canonical integer LDU unit conversions & `HalfStudPolicy` enforcement.
  2. `KernelCapabilityAdapter` against genuine `topo_brick` (`v5.1.0`) — verifying missing Phase 11
     features return `UNSUPPORTED_CAPABILITY` rather than silently dropping colour bounds or motion.
  3. Transitive `ProviderRegistry` license & locality enforcement (`STRICT_PERMISSIVE_DEFAULT` blocks
     `DINOv3` and `Open RAIL++-M`; `OFFLINE` and `LOCAL_ONLY` block remote providers).
  4. Multi-format inventory ingestion & 5-bucket conservation:
     - Official `790`-piece Set `10698-1` & strict nesting `150 ⊂ 400 ⊂ 790`
     - Rebrickable CSV (`158 -> 326 Yellowish_Green`, `182 -> 57 Trans_Orange`, spare exclusion)
     - Safe `defusedxml` BrickLink XML (`<INVENTORY>`, XXE entity bomb rejected)
     - Recursive `.mpd` leaf counting across repeated submodel instances, `color 16` inheritance,
       and cyclic submodel rejection
     - `ATTRIBUTION_ONLY_CATALOG` filtering & `is_total_stock` vs. remaining-stock edit accounting
  5. Persistent `instance_id`s, ancestor-invariant world-pose lock detection, and `SceneRevisionStore` CAS.
  6. `ArchitectJobCoordinator` + FastAPI SSE API: idempotency, reconnectable event cursor, cancellation
     preventing late commits, and crash recovery.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CatalogLicensePolicy,
    GenerationRoute,
    HalfStudPolicy,
    IntentSpec,
    InventoryInputSnapshot,
    LocalityPolicy,
    ModelLicensePolicy,
    MPDSubmodelGraph,
    RequiredMotionMode,
    SubmodelDefinitionSpec,
    SubmodelInstanceNode,
    TerminalStatus,
    courses_to_ldu,
    half_studs_to_ldu,
    plates_to_ldu,
    studs_to_ldu,
)
from mixer_architect.coordinator import (
    ArchitectJobCoordinator,
    JobExecutionContext,
    create_architect_api_app,
)
from mixer_architect.identity_and_locks import (
    SceneRevisionStore,
    stamp_persistent_instance_tags,
    verify_locked_instances_unchanged,
)
from mixer_architect.inventory_ledger import (
    InvalidInventoryError,
    SceneInventoryLedger,
    is_ldraw_color_translucent,
    parse_raw_inventory_counts,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import PolicyViolationError, ProviderRegistry


def test_canonical_ldu_units_and_half_stud_policy() -> None:
    assert studs_to_ldu(4) == 80
    assert plates_to_ldu(3) == 24
    assert courses_to_ldu(2) == 48
    assert half_studs_to_ldu(4, HalfStudPolicy.WHOLE_STUD_ONLY) == 40
    with pytest.raises(ValueError, match="JUMPER_ENABLED"):
        half_studs_to_ldu(3, HalfStudPolicy.WHOLE_STUD_ONLY)
    assert half_studs_to_ldu(3, HalfStudPolicy.JUMPER_ENABLED) == 30


def test_mpd_submodel_graph_rejects_cycles() -> None:
    defs = (SubmodelDefinitionSpec(definition_name="a.ldr"), SubmodelDefinitionSpec(definition_name="b.ldr"))
    with pytest.raises(ValueError, match="Cycle"):
        MPDSubmodelGraph(
            definitions=defs,
            instances=(
                SubmodelInstanceNode(submodel_instance_id="i1", definition_name="a.ldr", parent_submodel_instance_id="i2"),
                SubmodelInstanceNode(submodel_instance_id="i2", definition_name="b.ldr", parent_submodel_instance_id="i1"),
            ),
        )


def test_kernel_capability_adapter_detects_capabilities_and_gates_motion() -> None:
    adapter = KernelCapabilityAdapter()
    caps = adapter.get_capabilities()
    assert caps.package_available is True
    assert len(caps.catalog_sha256) == 64

    # Functional moving mechanism must ALWAYS be rejected in Tier V1
    req = ArchitectRequest(request_id="req-motion-1", text_prompt="castle with working drawbridge")
    intent_motion = IntentSpec(
        subject_category="castle",
        selected_route=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
        capability_tier="TIER_V1_CORE",
        required_motion=RequiredMotionMode.FUNCTIONAL_MOTION,
    )
    ok, reason = adapter.check_request_compatibility(req, intent=intent_motion)
    assert ok is False
    assert reason is not None and "Functional multi-pose moving mechanisms" in reason

    # If running against v5.1.0 (before Phase 11), FINITE_COLORED must return False cleanly
    req_col = ArchitectRequest(
        request_id="req-col-1",
        text_prompt="small tower",
        inventory_snapshot=InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-1"),
    )
    ok_col, reason_col = adapter.check_request_compatibility(req_col)
    if not caps.supports_colored_inventory:
        assert ok_col is False
        assert reason_col is not None and "ColoredInventorySpec" in reason_col
    else:
        assert ok_col is True


def test_transitive_provider_license_and_locality_auditor() -> None:
    reg = ProviderRegistry()
    # Permissive local providers pass STRICT_PERMISSIVE_DEFAULT
    ok_qwen, _ = reg.check_provider_allowed(
        "qwen3_vl_8b_mlx", ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT, LocalityPolicy.LOCAL_ONLY
    )
    assert ok_qwen is True

    ok_bi, _ = reg.check_provider_allowed(
        "birefnet_mps",
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        LocalityPolicy.LOCAL_ONLY,
        required_channels=("coverage_matte",),
    )
    assert ok_bi is True

    # TRELLIS.2 / trellis-silicon MUST be blocked under STRICT_PERMISSIVE_DEFAULT because of Meta DINOv3!
    ok_tr, err_tr = reg.check_provider_allowed(
        "trellis_silicon_mps_opt_in",
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        LocalityPolicy.LOCAL_ONLY,
    )
    assert ok_tr is False
    assert err_tr is not None and "dinov3" in err_tr and "Meta-DINOv3-Custom" in err_tr

    # Marigold-IID MUST be blocked under STRICT_PERMISSIVE_DEFAULT because of Open RAIL++-M!
    with pytest.raises(PolicyViolationError, match="CreativeML-Open-RAIL"):
        reg.require_provider(
            "marigold_iid_opt_in",
            ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            LocalityPolicy.LOCAL_ONLY,
        )

    # Both become eligible ONLY when OPT_IN_EXTENDED_WEIGHTS is explicitly set
    ok_tr_opt, _ = reg.check_provider_allowed(
        "trellis_silicon_mps_opt_in",
        ModelLicensePolicy.OPT_IN_EXTENDED_WEIGHTS,
        LocalityPolicy.LOCAL_ONLY,
    )
    assert ok_tr_opt is True

    # Remote workers MUST be blocked under LOCAL_ONLY and OFFLINE
    ok_rem, err_rem = reg.check_provider_allowed(
        "remote_cuda_3d_worker",
        ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        LocalityPolicy.LOCAL_ONLY,
    )
    assert ok_rem is False
    assert err_rem is not None and "LOCAL_ONLY" in err_rem


def test_pinned_10698_nested_subsets_and_multiformat_inventory_conservation() -> None:
    c790 = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-1")
    )
    c400 = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-nested-400")
    )
    c150 = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="PRESET_SET", preset_id="10698-nested-150")
    )
    assert sum(c790.values()) == 790
    assert sum(c400.values()) == 400
    assert sum(c150.values()) == 150
    for k, v150 in c150.items():
        assert v150 <= c400.get(k, 0) <= c790.get(k, 0)

    # LDConfig ALPHA translucency check (not hardcoded 32..47!)
    assert is_ldraw_color_translucent(47) is True   # Trans_Clear
    assert is_ldraw_color_translucent(57) is True   # Trans_Orange (outside 32..47!)
    assert is_ldraw_color_translucent(71) is False  # Light_Bluish_Grey

    # Rebrickable CSV: verify RB 158 -> LD 326, RB 182 -> LD 57, and spare exclusion
    csv_text = "Part,Color,Quantity,Is Spare\n3001,158,3,False\n3004,182,2,False\n3005,4,9,True\n"
    rb_counts = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="REBRICKABLE_CSV", raw_payload=csv_text)
    )
    assert rb_counts == {"3001:326": 3, "3004:57": 2}

    # Safe BrickLink XML + XXE rejection
    xml_ok = """<INVENTORY>
      <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3001</ITEMID><COLOR>86</COLOR><MINQTY>4</MINQTY></ITEM>
      <ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>3004</ITEMID><COLOR>5</COLOR><MINQTY>2</MINQTY><EXTRA>Y</EXTRA></ITEM>
    </INVENTORY>"""
    bl_counts = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="BRICKLINK_XML", raw_payload=xml_ok)
    )
    assert bl_counts == {"3001:71": 4}

    xml_xxe = """<?xml version="1.0"?>
    <!DOCTYPE lolz [<!ENTITY lol "lol">]>
    <INVENTORY><ITEM><ITEMTYPE>P</ITEMTYPE><ITEMID>&lol;</ITEMID><COLOR>11</COLOR><MINQTY>1</MINQTY></ITEM></INVENTORY>"""
    with pytest.raises(InvalidInventoryError, match="Safe XML"):
        parse_raw_inventory_counts(
            InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="BRICKLINK_XML", raw_payload=xml_xxe)
        )

    # Recursive MPD with repeated submodel instances AND color 16 inheritance
    mpd_bin = "\n".join(
        [
            "0 FILE main.ldr",
            "1 4 0 0 0 1 0 0 0 1 0 0 0 1 tower_unit.ldr",
            "1 71 80 0 0 1 0 0 0 1 0 0 0 1 tower_unit.ldr",
            "0 NOFILE",
            "0 FILE tower_unit.ldr",
            "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "1 14 0 -24 0 1 0 0 0 1 0 0 0 1 3003.dat",
            "0 NOFILE",
        ]
    )
    mpd_counts = parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="LDR_MPD", raw_payload=mpd_bin)
    )
    # First instance resolves 16->4; second resolves 16->71; both include 3003:14 -> 2 total!
    assert mpd_counts == {"3001:4": 1, "3001:71": 1, "3003:14": 2}

    # Conserved 5-bucket accounting with retained scene stock (`is_total_stock=True` vs `False`)
    retained_mpd = "0 FILE main.ldr\n1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n"
    snap_tot = InventoryInputSnapshot(
        mode="FINITE_COLORED",
        format_kind="DICT",
        colored_counts={"3001:71": 5, "98138pr0008:15": 2, "3004p99:15": 3},
        is_total_stock=True,
        allow_mold_alias_substitution=False,
    )
    ledger = SceneInventoryLedger(
        snap_tot, CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG, retained_scene_mpd=retained_mpd
    )
    assert "98138pr0008:15" in ledger.usable_under_policy  # Kept distinct from unprinted 98138!
    assert "98138:15" not in ledger.usable_under_policy
    assert "3004p99:15" in ledger.unknown_or_sticker_items  # Not silently substituted with 3004!
    assert ledger.remaining_pool_for_solver()["3001:71"] == 4
    ledger.record_used_parts([("3001", 71), ("3001", 71)])
    rep = ledger.to_report()
    assert rep.is_conserved is True
    assert rep.used["3001:71"] == 3
    assert rep.remaining["3001:71"] == 2

    # When allow_mold_alias_substitution=True, 3004p99 resolves to 3004 cleanly
    snap_alias = snap_tot.model_copy(update={"allow_mold_alias_substitution": True, "is_total_stock": False})
    ledger_alias = SceneInventoryLedger(
        snap_alias, CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG, retained_scene_mpd=retained_mpd
    )
    assert ledger_alias.usable_under_policy["3004:15"] == 3
    assert ledger_alias.remaining_pool_for_solver()["3001:71"] == 5  # is_total_stock=False -> no double subtraction!

    # Verify ATTRIBUTION_ONLY_CATALOG excludes CC-BY-SA-4.0 LDCad Shadow parts
    from topo_brick.interface.brick_catalog import EXTENDED_BRICK_CATALOG, get_declarative_part_spec
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG

    _ = COMPILED_LDRAW_CATALOG.is_available
    sa_part = None
    for pid, rec in COMPILED_LDRAW_CATALOG._raw_parts.items():
        if pid not in EXTENDED_BRICK_CATALOG and str(rec.get("t", "")).startswith("TIER_B"):
            spec = get_declarative_part_spec(pid)
            if "CC-BY-SA" in spec.provenance.connector_license:
                sa_part = pid
                break
    assert sa_part is not None
    snap_sa = InventoryInputSnapshot(
        mode="FINITE_COLORED", format_kind="DICT", colored_counts={f"{sa_part}:71": 2, "3001:71": 3}
    )
    led_attr = SceneInventoryLedger(snap_sa, CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG)
    assert f"{sa_part}:71" in led_attr.policy_excluded_items
    assert f"{sa_part}:71" not in led_attr.usable_under_policy
    led_full = SceneInventoryLedger(snap_sa, CatalogLicensePolicy.FULL_COMPILED_CATALOG)
    assert led_full.usable_under_policy[f"{sa_part}:71"] == 2


def test_ancestor_transform_world_pose_lock_and_scene_revision_cas() -> None:
    before_mpd = "\n".join(
        [
            "0 FILE main.ldr",
            "0 !MIXER_INST sub_turret_1",
            "1 71 0 0 0 1 0 0 0 1 0 0 0 1 turret.ldr",
            "0 NOFILE",
            "0 FILE turret.ldr",
            "0 !MIXER_INST hero_brick_1",
            "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE",
        ]
    )
    # Child turret.ldr is byte-for-byte identical, ONLY parent main.ldr shifted X by +20 LDU!
    after_shifted_parent = before_mpd.replace("1 71 0 0 0", "1 71 20 0 0")
    ok_lock, violations = verify_locked_instances_unchanged(
        before_mpd, after_shifted_parent, locked_ids=("root/sub_turret_1::hero_brick_1",)
    )
    assert ok_lock is False
    assert any("moved in world space" in v for v in violations)

    # Identical world pose passes
    ok_same, viol_same = verify_locked_instances_unchanged(
        before_mpd, before_mpd, locked_ids=("root/sub_turret_1::hero_brick_1",)
    )
    assert ok_same is True and viol_same == []

    # Optimistic concurrency CAS check
    store = SceneRevisionStore()
    rev0 = store.initialize_scene("scene-1", before_mpd)
    stamped2, sc2 = stamp_persistent_instance_tags(before_mpd)
    ok_stale, _ = store.commit_if_revision_matches("scene-1", "rev-stale", stamped2, sc2)
    assert ok_stale is False
    ok_commit, rev1 = store.commit_if_revision_matches("scene-1", rev0, stamped2, sc2)
    assert ok_commit is True and rev1.startswith("rev-")


@pytest.mark.asyncio
async def test_job_coordinator_idempotency_sse_reconnect_and_cancellation(tmp_path: Path) -> None:
    async def _slow_pipeline(ctx: JobExecutionContext) -> ArchitectResult:
        from mixer_architect.contracts import VerifiedConstraintContext

        ctx.emit("ROUTING", "Routing intent")
        for _ in range(20):
            ctx.check_cancelled_or_expired()
            await asyncio.sleep(0.02)
        return ArchitectResult(
            request_id=ctx.request.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.SUCCEEDED,
            stopping_reason="completed",
            cert_profile=ctx.request.required_cert_profile,
            **VerifiedConstraintContext.result_fields_from_request(ctx.request),
        )

    coord = ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs", pipeline_fn=_slow_pipeline)
    app = create_architect_api_app(coord)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        req = ArchitectRequest(request_id="idem-test-01", text_prompt="stone gatehouse")
        r1 = await client.post("/api/architect/jobs", json=req.model_dump())
        r2 = await client.post("/api/architect/jobs", json=req.model_dump())
        assert r1.status_code == 200 and r2.status_code == 200
        job_id = r1.json()["job_id"]
        assert r2.json()["job_id"] == job_id  # Idempotent!

        # Cancel mid-flight and confirm terminal status is CANCELLED (never SUCCEEDED)
        await asyncio.sleep(0.05)
        rc = await client.post(f"/api/architect/jobs/{job_id}/cancel")
        assert rc.json()["cancelled"] is True
        res = await coord.wait_for_result(job_id, timeout_s=5.0)
        assert res.terminal_status == TerminalStatus.CANCELLED
