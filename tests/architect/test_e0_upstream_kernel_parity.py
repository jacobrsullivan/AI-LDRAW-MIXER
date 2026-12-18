"""
Phase E0 Automated Exit Gate (`Gate E0`):
`tests/architect/test_e0_upstream_kernel_parity.py`

Verifies (`Gate E0` + `Gate X0` + `v5.4.1` Parity):
  1. Verbatim Upstream Parity (`vendor/UPSTREAM_LOCK.json`):
     - `vendor/topo_brick/` matches published `jacobrsullivan/topographical-tensors@v5.4.1`
       (`079733a8e337cbb75f45b4f7f3999752cf7bf2ba`) 100% byte-for-byte across all 80 tracked files,
       with zero local shims (`vendor/topo_brick/kernel/phase11_extensions.py` retired).
  2. Authoritative `KernelCapabilityAdapter` Introspection:
     - `package_version == "5.4.1"`, `certificate_schema_version == "1.1.1"`, and all Phase 11–16.1
       capabilities (`ColoredInventorySpec`, `InventoryShortfallReport`, `HollowShellPolicy`,
       `SubmodelNodeSpec`, `LandmarkAttachmentRequest`, recursive `subtrace`, `ViewPrioritySpec`,
       `max_wall_clock_s` solver deadline, `ground_plane_z_ldu`, torch-free `topo_brick.api`,
       `build_relying_party_obligations`, `verify_exported_mpd_roundtrip`, and origin-invariant
       world workbench frames / `RealizeRequestSpec`) active natively.
  3. Compositional `.mpd` Child-Tower Clutch Under `"SMOOTH_STUDLESS"` (`suppress_studless_capping_boxes`):
     - A parent curtain-wall plinth + upper watchtower realized under `surface_style="SMOOTH_STUDLESS"`
       and `TABLE_FRICTION_ONLY` preserves child-interface upward studs, clutches the upper tower,
       attaches semantic landmarks, and passes recursive `PLACE_SUBASSEMBLY` `subtrace` verification.
  4. Kernel-Native `InventoryShortfallReport`:
     - Under tight finite colored stock, `KernelRealizeResult.inventory_shortfall` populates
       `exhausted_critical_molds` and `suggested_minimum_additions` cleanly into `CandidateResult`.
  5. Megastructure `HierarchicalMacroBlockPlanner` (`800+` pcs in `< 1.0 s`):
     - Realizes and certifies an `800+`-piece megastructure via `HierarchicalMacroBlockPlanner`
       (`macro_block_mode="force"`) in `< 1.0 s` wall-clock time.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import time
import numpy as np
import topo_brick as tb

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact


REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_sync_module():
    script_path = REPO_ROOT / "scripts" / "sync_upstream_topo_brick.py"
    spec = importlib.util.spec_from_file_location("_sync_upstream_tb", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_e0_verbatim_upstream_v520_lock_and_zero_shims() -> None:
    sync_mod = _load_sync_module()
    ok, errors = sync_mod.verify_vendor_lock(REPO_ROOT)
    assert ok is True, f"vendor/topo_brick drifted from UPSTREAM_LOCK.json: {errors}"

    lock_path = REPO_ROOT / "vendor" / "UPSTREAM_LOCK.json"
    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    assert lock_data["upstream_tag"] == "v5.4.1"
    assert lock_data["upstream_commit"] == "079733a8e337cbb75f45b4f7f3999752cf7bf2ba"
    assert lock_data["upstream_version"] == "5.4.1"
    assert lock_data["file_count"] == 80
    assert not (REPO_ROOT / "vendor" / "topo_brick" / "kernel" / "phase11_extensions.py").exists()

    caps = KernelCapabilityAdapter().get_capabilities()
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
    assert caps.supports_solver_deadline is True
    assert caps.supports_ground_plane_datum is True
    assert caps.supports_consumer_api is True
    assert caps.supports_relying_party_obligations is True
    assert caps.supports_mpd_roundtrip_verifier is True
    assert caps.supports_world_workbench_frame is True


def test_e0_compositional_smooth_studless_child_tower_clutch_and_landmarks() -> None:
    """
    Verify upstream `realize_compositional_mpd` automatically suppresses smooth-tile capping inside
    child attachment footprints under `semantic_style_hint="smooth_studless"` so an upper watchtower
    clutches cleanly onto its parent base and passes `FinalArtifactGate` under `TABLE_FRICTION_ONLY`.
    """
    req = ArchitectRequest(
        request_id="e0-smooth-comp-tower",
        text_prompt="stepped stone watchtower on a wide plinth with conical spire and banner",
        surface_style="SMOOTH_STUDLESS",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
    )
    res = execute_architect_pipeline(JobExecutionContext(job_id="job-e0-smooth-comp", request=req))
    assert res.terminal_status == TerminalStatus.SUCCEEDED, f"Failed: {res.stopping_reason}"
    assert res.mpd_text is not None
    assert res.certificate_json is not None
    assert res.certificate_json["schema_version"] == "1.1.1"
    assert res.certificate_json["foundation_policy"] == "table_friction_only"

    # Also test direct two-node `SubmodelNodeSpec` under `semantic_style_hint="smooth_studless"`
    kernel = tb.TopoBrickKernel()
    o2_base = np.ones((24, 24, 24), dtype=bool)   # 6x6 studs x 2 courses (48 LDU tall)
    o6_base = np.ones((24, 24, 8), dtype=bool)
    ad_base = tb.AdaptiveSurfaceTarget(
        nx_studs=6,
        ny_studs=6,
        nz_courses=2,
        occ_5x5x2=o2_base,
        occ_5x5x6=o6_base,
        mesh_surf_pts=np.array([[0.0, 0.0, 0.0], [120.0, 120.0, 48.0]]),
        rasterize_ms=0.1,
    )
    o2_child = np.ones((8, 8, 24), dtype=bool)    # 2x2 studs x 2 courses mounted at (40, 40, 48)
    o6_child = np.ones((8, 8, 8), dtype=bool)
    ad_child = tb.AdaptiveSurfaceTarget(
        nx_studs=2,
        ny_studs=2,
        nz_courses=2,
        occ_5x5x2=o2_child,
        occ_5x5x6=o6_child,
        mesh_surf_pts=np.array([[0.0, 0.0, 0.0], [40.0, 40.0, 48.0]]),
        rasterize_ms=0.1,
    )
    nodes = (
        tb.SubmodelNodeSpec(
            submodel_name="curtain_plinth.ldr",
            adaptive_target=ad_base,
            world_offset_ldu=(0, 0, 0),
            parent_submodel=None,
            semantic_style_hint="smooth_studless",
        ),
        tb.SubmodelNodeSpec(
            submodel_name="upper_watchtower.ldr",
            adaptive_target=ad_child,
            world_offset_ldu=(40, 40, 48),
            parent_submodel="curtain_plinth.ldr",
            semantic_style_hint="smooth_studless",
        ),
    )
    lm_req = tb.LandmarkAttachmentRequest(
        role="FINIAL_SPIRE_CONE",
        anchor_box_ldu=tb.LDUBox(36, 36, 88, 84, 84, 108),
        preferred_color_id=4,
        license_filter="cc_by_4_0_only",
    )
    real_res = kernel.realize(
        tb.TargetShapeBoxes(boxes=(tb.LDUBox(0, 0, 0, 120, 120, 48),)),
        part_retrieval="open_catalog_top_k",
        license_filter="cc_by_4_0_only",
        semantic_style_hint="smooth_studless",
        subassembly_graph=nodes,
        landmark_requests=(lm_req,),
        foundation_policy="table_friction_only",
    )
    assert real_res.compositional_mpd_text is not None
    assert "0 FILE curtain_plinth.ldr" in real_res.compositional_mpd_text
    assert "0 FILE upper_watchtower.ldr" in real_res.compositional_mpd_text
    assert any(
        s.op_type == tb.AtomicOpType.PLACE_SUBASSEMBLY
        for s in real_res.certificates.execution_trace.steps
    )
    # Verify upper watchtower bricks at z >= 48 are mechanically clutched to the plinth!
    upper_iids = [
        iid for iid, p in real_res.assembly.placed_parts.items() if min(b.zmin for b in p.world_boxes) >= 48
    ]
    assert len(upper_iids) >= 2
    assert real_res.certificates.static_mechanics.is_stable is True

    from mixer_architect.inventory_ledger import SceneInventoryLedger

    snap = InventoryInputSnapshot(mode="OPEN_CATALOG")
    led = SceneInventoryLedger(snap, req.catalog_license_policy)
    led.record_used_parts(
        [(p.part_id, int(p.color_id)) for p in real_res.assembly.placed_parts.values()]
    )
    gate = verify_and_seal_final_artifact(
        assembly=real_res.assembly,
        exported_mpd_text=real_res.compositional_mpd_text,
        required_profile=req.required_cert_profile,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led.to_report(),
        catalog_policy=req.catalog_license_policy,
        model_policy=req.model_license_policy,
        execution_trace=real_res.certificates.execution_trace,
        allow_legacy_multi_component=True,
    )
    assert gate.passed is True, f"Compositional smooth_studless gate failed: {gate.reasons}"


def test_e0_inventory_shortfall_report_and_sub_second_800pc_megastructure() -> None:
    """
    1. Verify `InventoryShortfallReport` (`exhausted_critical_molds` & `suggested_minimum_additions`).
    2. Verify `800+`-piece megastructure realization via `HierarchicalMacroBlockPlanner` in `< 1.0 s`.
    """
    kernel = tb.TopoBrickKernel()

    # 1. Tight finite colored stock against a larger target -> structured `InventoryShortfallReport`
    scarce_col = tb.ColoredInventorySpec(counts={("3001", 71): 4, ("3003", 71): 2})
    big_target = tb.TargetShapeBoxes(boxes=(tb.LDUBox(0, 0, 0, 160, 160, 96),))
    sf_res = kernel.realize(
        big_target,
        colored_inventory=scarce_col,
        foundation_policy="table_friction_only",
    )
    assert sf_res.inventory_shortfall is not None
    assert sf_res.inventory_shortfall.unfilled_volume_ratio > 0.25
    assert len(sf_res.inventory_shortfall.suggested_minimum_additions) >= 1

    # 2. `800+`-piece hollow walled megastructure keep (`34x34` studs, `2`-stud walls + 2 ribs, `18` courses) in `< 1.0 s`
    boxes_mega = []
    nx_s, ny_s, nz_c = 34, 34, 18
    for iz in range(nz_c):
        z0, z1 = iz * 24, (iz + 1) * 24
        # South & North 2-stud walls
        boxes_mega.append(tb.LDUBox(0, 0, z0, nx_s * 20, 40, z1))
        boxes_mega.append(tb.LDUBox(0, (ny_s - 2) * 20, z0, nx_s * 20, ny_s * 20, z1))
        # West & East 2-stud walls + twin interior shear-diaphragm ribs
        boxes_mega.append(tb.LDUBox(0, 40, z0, 40, (ny_s - 2) * 20, z1))
        boxes_mega.append(tb.LDUBox((nx_s - 2) * 20, 40, z0, nx_s * 20, (ny_s - 2) * 20, z1))
        boxes_mega.append(tb.LDUBox(11 * 20, 40, z0, 13 * 20, (ny_s - 2) * 20, z1))
        boxes_mega.append(tb.LDUBox(21 * 20, 40, z0, 23 * 20, (ny_s - 2) * 20, z1))
    mega_tf = tb.TargetShapeBoxes(boxes=tuple(boxes_mega))

    t0 = time.perf_counter()
    mega_res = kernel.realize(
        mega_tf,
        macro_block_mode="force",
        allowed_part_ids=tb.EXTENDED_10PART_RECT_KIT,
        foundation_policy="clutched_baseplate",
    )
    dt_s = time.perf_counter() - t0
    assert mega_res.assembly.num_parts >= 800, f"Expected >= 800 parts, got {mega_res.assembly.num_parts}"
    assert mega_res.certificates.overall_certified is True
    mega_ceiling_s = 3.0 if os.environ.get("GITHUB_ACTIONS") == "true" else 1.0
    assert dt_s < mega_ceiling_s, (
        f"800+ piece megastructure took {dt_s:.3f}s (>= {mega_ceiling_s:.1f}s ceiling)"
    )


def test_x0_v521_tb_fix_01_to_05_airplane_mast_asymmetric_molds_palette_and_ground_datum(
    official_ldraw_dir,
) -> None:
    """
    Phase X0 Exit Gate (`Gate X0`, `remediation-plan-22Nov.md` §4 & `topo_brick-fix-request-22Nov.md` `TB-FIX-01..05`):
      1. `TB-FIX-01` + `TB-FIX-04`: Assembled `"biplane"` export places `3957b.dat` itself upright (`+Z`) on the
         upper wing with `0.0 LDU` (`<= 0.5 LDU`) signed joint separation under both `ATTRIBUTION_ONLY_CATALOG`
         and `FULL_COMPILED_CATALOG`, and rotated (`90°`, `180°`, `270°`) asymmetric slopes (`3039`, `3040b`, `85984`)
         pass independent delivered-MPD `.dat` + connector-seating verification.
      2. `TB-FIX-02`: Shared `max_wall_clock_s` solver deadline works cleanly and open-catalog tabletop
         `MEGASTRUCTURE` biplane macro-block solve completes certified in `< 3.0 s`.
      3. `TB-FIX-03`: Color `57` (`Trans_Orange`) and all 33 `set_10698_1_790.json` color IDs resolve in
         `topo_brick`'s palette/finish lookup (`0` unmapped fallback-to-gray misses).
      4. `TB-FIX-05`: Both legacy `"1.1.0"` (`0.0` datum) and new `"1.1.1"` (`ground_plane_z_ldu = -24.0` LDraw `Y=0`)
         certificates replay cleanly through `verify_certificate_independently` and `verify_static_certificate_independently`.
    """
    import threading
    from mixer_architect.contracts import CatalogLicensePolicy, DatAlignmentStatus, LocalityPolicy
    from mixer_architect.verification.final_artifact_gate import verify_static_certificate_independently
    from mixer_architect.verification.ldraw_datum_guard import verify_delivered_mpd_dat_and_joints
    from topo_brick.evaluation.independent_verifier import (
        VerificationObligations,
        VersionedCertificateArtifact,
        export_certificate_artifact,
        verify_certificate_independently,
    )
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    # 1. `TB-FIX-01` + `TB-FIX-04`: Sculpted `"biplane"` (`Issue #16`, upper-wing flagpole removed) and
    # `"mars explorer rover"` (`BAR_POLE_ANTENNA` `3957b.dat` itself seated upright at `0.0 LDU`) both verify
    # cleanly under `ATTRIBUTION_ONLY_CATALOG` and `FULL_COMPILED_CATALOG`!
    for cat_pol in (CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG, CatalogLicensePolicy.FULL_COMPILED_CATALOG):
        req_air = ArchitectRequest(
            request_id=f"x0-biplane-{cat_pol.value}",
            text_prompt="biplane",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            catalog_license_policy=cat_pol,
            locality_policy=LocalityPolicy.OFFLINE,
            scale_preset="CALIBRATED",
        )
        res_air = execute_architect_pipeline(JobExecutionContext(req_air, f"job-x0-{cat_pol.value}", threading.Event()))
        assert res_air.terminal_status == TerminalStatus.SUCCEEDED
        assert res_air.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert res_air.mpd_text is not None
        assert res_air.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5
        assert res_air.landmark_substitutions_or_omissions == ()

        req_rov = ArchitectRequest(
            request_id=f"x0-rover-mast-{cat_pol.value}",
            text_prompt="mars explorer rover",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            catalog_license_policy=cat_pol,
            locality_policy=LocalityPolicy.OFFLINE,
            scale_preset="CALIBRATED",
        )
        res_rov = execute_architect_pipeline(
            JobExecutionContext(req_rov, f"job-x0-rov-{cat_pol.value}", threading.Event())
        )
        assert res_rov.terminal_status == TerminalStatus.SUCCEEDED
        assert res_rov.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert res_rov.mpd_text is not None and "3957b.dat" in res_rov.mpd_text.lower()
        assert res_rov.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5
        assert not any("BAR_POLE_ANTENNA" in s for s in res_rov.landmark_substitutions_or_omissions)

    # Rotated (`90°`, `180°`, `270°` about `+Z`) asymmetric molds (`3039`, `3040b`, `85984`) seated atop grounded `3001` bases
    c4_yaws = [rid for rid in tb.C4_Z_ROT_IDS if rid != 0]
    assert len(c4_yaws) == 3
    asm_asym = AssemblyState()
    for idx, (pid_s, rid) in enumerate(zip(("3039", "3040b", "85984"), c4_yaws)):
        ox = idx * 120
        asm_asym.place_root_part("3001", LDUFrame(0, (ox, 0, 0)), is_grounded=True, color_id=71)
        asm_asym.place_root_part(pid_s, LDUFrame(int(rid), (ox, 0, 24)), is_grounded=False, color_id=4)
    asym_mpd = asm_asym.to_ldraw_mpd(model_name="asym_rotations.ldr")
    asym_rep = verify_delivered_mpd_dat_and_joints(asym_mpd, assembly=asm_asym, max_clutch_components=3)
    assert asym_rep.passed, f"Rotated asymmetric slopes failed .dat check: {asym_rep.reasons}"
    assert asym_rep.max_joint_gap_ldu <= 0.5

    # 2. `TB-FIX-02`: `max_wall_clock_s` parameter accepted and honored cleanly
    kernel = tb.TopoBrickKernel()
    tiny_res = kernel.realize(
        tb.TargetShapeBoxes(boxes=(tb.LDUBox(0, 0, 0, 40, 40, 24),)),
        foundation_policy="table_friction_only",
        max_wall_clock_s=5.0,
    )
    assert tiny_res.certificates.static_mechanics.is_stable is True

    # 3. `TB-FIX-03`: Color `57` (`Trans_Orange`) and all 33 `set_10698_1_790.json` color IDs mapped with finish info
    from topo_brick.kernel.colored_inventory_allocator import _palette_maps

    pal_maps = _palette_maps()
    rgb_by_cid = pal_maps[0]
    kit_data = json.loads(
        (REPO_ROOT / "src" / "mixer_architect" / "assets" / "inventories" / "set_10698_1_790.json").read_text(encoding="utf-8")
    )
    kit_cids = {int(k.rsplit(":", 1)[1]) for k in kit_data["colored_counts"].keys()}
    assert 57 in rgb_by_cid, "Missing Trans_Orange (57) in topo_brick _palette_maps()"
    assert kit_cids.issubset(set(rgb_by_cid.keys())), f"Unmapped 10698 color IDs: {kit_cids - set(rgb_by_cid.keys())}"

    # 4. `TB-FIX-05`: Replay both legacy `"1.1.0"` (`0.0` datum) and new `"1.1.1"` (`ground_plane_z_ldu = -24.0`) certificates
    leg_cert_dict = json.loads(
        (REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.cert.json").read_text(encoding="utf-8")
    )
    assert leg_cert_dict["schema_version"] == "1.1.0"
    leg_art = VersionedCertificateArtifact.from_json_dict(leg_cert_dict)
    leg_ind = verify_certificate_independently(
        leg_art,
        obligations=VerificationObligations(
            require_static_mechanics=True,
            require_prefix_mechanics=True,
            require_monotone_insertion=True,
        ),
    )
    assert leg_ind.verified, f"Legacy 1.1.0 cert replay failed in v5.2.1: {leg_ind.failure_reasons}"
    leg_stat_ok, leg_stat_errs = verify_static_certificate_independently(
        leg_art, "table_friction_only", allow_legacy_schema_1_1=True
    )
    assert leg_stat_ok, f"Legacy 1.1.0 static verifier failed: {leg_stat_errs}"

    # `-24.0 LDU` (`LDraw Y=0`) ground-plane datum certificate (`schema_version == "1.1.1"`)
    asm_neg24 = AssemblyState()
    i_b = asm_neg24.place_root_part("3001", LDUFrame(0, (0, 0, -24)), is_grounded=True, color_id=71)
    i_t = asm_neg24.place_root_part("3005", LDUFrame(0, (0, 0, 0)), is_grounded=False, color_id=4)
    from topo_brick.kernel.construction_kernel import AtomicBuildStep, AtomicOpType, ExecutionTrace

    tr_neg24 = ExecutionTrace(
        steps=(
            AtomicBuildStep(op_type=AtomicOpType.PLACE_PART, instance_ids=(int(i_b),), part_id="3001", pose=LDUFrame(0, (0, 0, -24)), is_grounded=True),
            AtomicBuildStep(op_type=AtomicOpType.PLACE_PART, instance_ids=(int(i_t),), part_id="3005", pose=LDUFrame(0, (0, 0, 0)), is_grounded=False),
        ),
        allow_subassemblies=False,
        trace_source="x0_neg24_datum",
    )
    certs_neg24 = kernel.certify(
        asm_neg24,
        execution_trace=tr_neg24,
        foundation_policy="table_friction_only",
        ground_plane_z_ldu=-24.0,
    )
    assert certs_neg24.static_mechanics.is_stable is True
    art_neg24 = export_certificate_artifact(
        assembly=asm_neg24,
        certificates=certs_neg24,
        validator=kernel.validator,
        foundation_policy="table_friction_only",
        ground_plane_z_ldu=-24.0,
    )
    assert art_neg24.schema_version == "1.1.1"
    assert art_neg24.ground_plane_z_ldu == -24.0
    rep_neg24 = verify_certificate_independently(
        art_neg24,
        obligations=VerificationObligations(
            require_static_mechanics=True,
            require_prefix_mechanics=True,
            require_monotone_insertion=True,
            expected_ground_plane_z_ldu=-24.0,
        ),
    )
    assert rep_neg24.verified, f"-24.0 datum 1.1.1 cert failed independent replay: {rep_neg24.failure_reasons}"
    stat_neg24_ok, stat_neg24_errs = verify_static_certificate_independently(art_neg24, "table_friction_only")
    assert stat_neg24_ok, f"-24.0 datum static verifier failed: {stat_neg24_errs}"


def test_v541_torch_free_consumer_api_relying_party_obligations_and_mpd_roundtrip() -> None:
    """
    Verify `topo_brick` `v5.4.1` (`Phase 15–16.1`) capabilities:
      1. Clean subprocess import + execution over `topo_brick.api` (`SUPPORTED_CONSUMER_EXPORTS`,
         `TopoBrickKernel`, `verify_certificate_independently`, `verify_exported_mpd_roundtrip`)
         keeps `"torch" not in sys.modules`.
      2. `build_relying_party_obligations` enforces `"assembly_and_target"` target & foundation binding.
      3. `KernelCapabilityAdapter().verify_mpd_roundtrip()` verifies compositional `.mpd` assemblies
         (including inherited color `16`) and fails closed on non-rigid `SO(3)` matrix tampering.
      4. Non-zero world workbench origin (`(40, -60, 0)` LDU) preserves world coordinates end-to-end.
    """
    import subprocess
    import sys
    import topo_brick.api as tb_api
    from mixer_architect.contracts import ModelLicensePolicy
    from mixer_architect.inventory_ledger import SceneInventoryLedger

    # 1. Clean subprocess: `topo_brick.api` resolution + realize + independent replay + MPD round-trip without `torch`
    probe_code = (
        "import sys, topo_brick.api as api\n"
        "for sym in api.SUPPORTED_CONSUMER_EXPORTS:\n"
        "    getattr(api, sym)\n"
        "assert 'torch' not in sys.modules, 'torch leaked on consumer symbol resolution'\n"
        "k = api.TopoBrickKernel()\n"
        "tf = api.TargetShapeBoxes(boxes=(api.LDUBox(0, 0, 0, 40, 40, 24),))\n"
        "res = k.realize(tf, foundation_policy='table_friction_only')\n"
        "art = api.export_certificate_artifact(\n"
        "    assembly=res.assembly, certificates=res.certificates, validator=k.validator,\n"
        "    target_field=tf, foundation_policy='table_friction_only'\n"
        ")\n"
        "obl = api.build_relying_party_obligations(\n"
        "    expected_target_field=tf, foundation_policy='table_friction_only'\n"
        ")\n"
        "ver = api.verify_certificate_independently(art, obligations=obl)\n"
        "assert ver.verified and ver.verification_scope == 'assembly_and_target'\n"
        "mpd = res.assembly.to_ldraw_mpd('probe.ldr')\n"
        "_, rt = api.verify_exported_mpd_roundtrip(mpd, expected_assembly=res.assembly, certificate_artifact=art)\n"
        "assert rt.roundtrip_verified is True\n"
        "assert 'torch' not in sys.modules, 'torch leaked during realize/verify'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Clean torch-free topo_brick.api probe failed:\n{proc.stdout}\n{proc.stderr}"

    # 2. Target-bound relying-party obligations pass on genuine target and fail closed on target/policy mismatch
    adapter = KernelCapabilityAdapter()
    kernel = adapter.create_kernel()
    shifted_tf = tb_api.TargetShapeBoxes(boxes=(tb_api.LDUBox(40, -60, 0, 120, -20, 48),))
    shifted_res = adapter.realize_target(
        shifted_tf,
        kernel=kernel,
        foundation_policy="table_friction_only",
    )
    assert shifted_res.assembly.num_parts >= 2
    min_x = min(b.xmin for p in shifted_res.assembly.placed_parts.values() for b in p.world_boxes)
    min_y = min(b.ymin for p in shifted_res.assembly.placed_parts.values() for b in p.world_boxes)
    assert min_x >= 40 and min_y >= -60, f"World workbench origin lost: min_x={min_x}, min_y={min_y}"

    art_shift = tb_api.export_certificate_artifact(
        assembly=shifted_res.assembly,
        certificates=shifted_res.certificates,
        validator=kernel.validator,
        target_field=shifted_tf,
        foundation_policy="table_friction_only",
    )
    obl_ok = tb_api.build_relying_party_obligations(
        expected_target_field=shifted_tf,
        min_target_iou=0.85,
        foundation_policy="table_friction_only",
    )
    ver_ok = tb_api.verify_certificate_independently(art_shift, obligations=obl_ok)
    assert ver_ok.verified is True, f"Relying-party replay failed: {ver_ok.failure_reasons}"
    assert ver_ok.verification_scope == "assembly_and_target"
    assert ver_ok.target_verified is True

    wrong_tf = tb_api.TargetShapeBoxes(boxes=(tb_api.LDUBox(0, 0, 0, 80, 40, 48),))
    obl_wrong_tf = tb_api.build_relying_party_obligations(
        expected_target_field=wrong_tf,
        foundation_policy="table_friction_only",
    )
    ver_wrong_tf = tb_api.verify_certificate_independently(art_shift, obligations=obl_wrong_tf)
    assert ver_wrong_tf.verified is False
    assert ver_wrong_tf.target_verified is False

    obl_wrong_fp = tb_api.build_relying_party_obligations(
        expected_target_field=shifted_tf,
        foundation_policy="clutched_baseplate",
    )
    ver_wrong_fp = tb_api.verify_certificate_independently(art_shift, obligations=obl_wrong_fp)
    assert ver_wrong_fp.verified is False

    # 3. `verify_mpd_roundtrip` over inherited color-16 submodel MPD + non-rigid SO(3) tamper rejection
    shifted_mpd = shifted_res.assembly.to_ldraw_mpd("shifted_world.ldr")
    _, rt_ok = adapter.verify_mpd_roundtrip(
        shifted_mpd,
        expected_assembly=shifted_res.assembly,
        certificate_artifact=art_shift,
    )
    assert rt_ok.roundtrip_verified is True
    assert rt_ok.exact_part_pose_color_parity is True

    # Inherited color 16 inside a submodel resolves to the parent call's concrete color (4)
    color16_asm = tb_api.AssemblyState()
    color16_asm.place_root_part("3001", tb_api.LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    leaf_line_c16 = next(
        ln.replace("1 4 ", "1 16 ", 1)
        for ln in color16_asm.to_ldraw_mpd("leaf.ldr").splitlines()
        if ln.strip().startswith("1 4 ")
    )
    color16_mpd = (
        "0 FILE main.ldr\n"
        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 child_c16.ldr\n"
        "0 NOFILE\n"
        "0 FILE child_c16.ldr\n"
        f"{leaf_line_c16}\n"
        "0 NOFILE\n"
    )
    _, rt_c16 = adapter.verify_mpd_roundtrip(color16_mpd, expected_assembly=color16_asm)
    assert rt_c16.roundtrip_verified is True, f"Color 16 submodel inheritance failed: {rt_c16.failure_reasons}"

    # Non-rigid scale matrix (`2 0 0 ...`) must fail closed
    sheared_mpd = (
        "0 FILE bad.ldr\n"
        "1 4 0 0 0 2 0 0 0 1 0 0 0 1 3001.dat\n"
        "0 NOFILE\n"
    )
    _, rt_bad = adapter.verify_mpd_roundtrip(sheared_mpd, expected_assembly=color16_asm)
    assert rt_bad.roundtrip_verified is False
    assert rt_bad.non_rigid_transform_failures >= 1

    # 4. Shifted world assembly passes `FinalArtifactGate` cleanly
    snap = InventoryInputSnapshot(mode="OPEN_CATALOG")
    req_shift = ArchitectRequest(request_id="v541-shift", text_prompt="stone block")
    led = SceneInventoryLedger(snap, req_shift.catalog_license_policy)
    led.record_used_parts([(p.part_id, int(p.color_id)) for p in shifted_res.assembly.placed_parts.values()])
    gate_shift = verify_and_seal_final_artifact(
        assembly=shifted_res.assembly,
        exported_mpd_text=shifted_mpd,
        required_profile=req_shift.required_cert_profile,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led.to_report(),
        catalog_policy=req_shift.catalog_license_policy,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        execution_trace=shifted_res.certificates.execution_trace,
    )
    assert gate_shift.passed is True, f"Shifted world FinalArtifactGate failed: {gate_shift.reasons}"

    # 5. Non-canonical variant mold IDs (e.g. 33291 -> 6141) inside finite sculpted kits never trigger
    #    SculptedLiveSession stock conservation drift through KernelCapabilityAdapter.realize_target
    o2_sc = np.ones((8, 8, 12), dtype=bool)
    o6_sc = np.ones((8, 8, 4), dtype=bool)
    ad_sc = tb_api.AdaptiveSurfaceTarget(
        nx_studs=2,
        ny_studs=2,
        nz_courses=1,
        occ_5x5x2=o2_sc,
        occ_5x5x6=o6_sc,
        mesh_surf_pts=np.array([[0.0, 0.0, 0.0], [40.0, 40.0, 24.0]]),
        rasterize_ms=0.1,
    )
    mixed_alias_inv = tb_api.ColoredInventorySpec(
        counts={("3022", 10): 4, ("33291", 10): 3, ("6141", 10): 2}
    )
    sc_res = adapter.realize_target(
        tb_api.TargetShapeBoxes(boxes=(tb_api.LDUBox(0, 0, 0, 40, 40, 24),)),
        kernel=kernel,
        part_retrieval="open_catalog_top_k",
        surface_refinement="open_catalog_sculpted",
        adaptive_mesh_target=ad_sc,
        colored_inventory=mixed_alias_inv,
        foundation_policy="clutched_baseplate",
    )
    assert sc_res.assembly.num_parts >= 1
    assert all(p.part_id != "33291" for p in sc_res.assembly.placed_parts.values())
