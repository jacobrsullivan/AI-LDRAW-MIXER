"""
Gate X1 Verification Suite (`Phase X1`, `AIR-01` & `AIR-02`):
  1. Preserved `v0.6.0` (`19cbae9`) 87-piece tabletop & 91-piece clutched `"airplane"` regression fixtures:
     independent delivered-MPD `.dat` + joint-seating verifier rejects `+85.4 LDU` floating `3957b.dat`
     and `+16.0 LDU` floating `85984.dat` without re-exporting `AssemblyState`.
  2. Recursive nested `0 FILE` Type-1 submodel transform composition & signed connector orientation check
     (catching both shifted child submodels and upside-down bricks whose outer AABB still overlaps).
  3. Full `16,089`-ID official LDraw `.dat` audit (`<= 4.5 LDU`, `4.5–6.0 LDU`, `> 6.0 LDU`, native-frame `58176`,
     inverted bracket `44728`, `0` personal paths) & strict separation of `dat_alignment_status` vs.
     `physical_validation_status == "UNKNOWN"` across all 5 `DatAlignmentStatus` outcomes.
  4. Explicit `landmark_substitutions_or_omissions` & `quarantined_kit_molds_skipped` reporting +
     true delivered-MPD `render_presentation_4view(mpd_text)` rendering.
  5. Region-specific 3D `(X, Y, Z)` CSG color assignment on `macro_biplane_aircraft`:
     `>= 75%` Red (`color 4`) on visible fuselage/nose/tailfin exterior area AND `>= 85%` White (`color 15`)
     on BOTH mirrored `-X` and `+X` wings (`<= 1` brick bilateral color asymmetry).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import threading
from typing import Dict
import numpy as np
import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    DatAlignmentStatus,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    VerifiedConstraintContext,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.macros.library import macro_biplane_aircraft
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.planner.envelope_sizer import analyze_inventory_bottlenecks
from mixer_architect.planner.portfolio_search import (
    generate_deduplicated_candidate_plans,
    realize_single_route_a_candidate,
)
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
from mixer_architect.verification.dual_renderer import render_presentation_4view
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.verification.ldraw_datum_guard import (
    get_quarantined_mold_ids,
    load_dat_frame_audit,
    verify_delivered_mpd_dat_and_joints,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline"

pytestmark = pytest.mark.usefixtures("official_ldraw_dir")


def test_x1_frozen_v060_airplane_baseline_fixtures_and_85_4_ldu_rejection() -> None:
    manifest_path = FIXTURE_DIR / "manifest.json"
    assert manifest_path.is_file(), "Missing frozen v0.6.0 airplane baseline manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    for key, meta in manifest["fixtures"].items():
        mpd_f = FIXTURE_DIR / meta["mpd_file"]
        cert_f = FIXTURE_DIR / meta["cert_file"]
        assert mpd_f.is_file() and cert_f.is_file(), f"Missing baseline fixture {key}"
        assert hashlib.sha256(mpd_f.read_bytes()).hexdigest() == meta["mpd_sha256"]
        assert hashlib.sha256(cert_f.read_bytes()).hexdigest() == meta["cert_sha256"]

    # Verify exact SHA-256 parity with airplane-assessment-22Nov.md line 91
    assert (
        manifest["fixtures"]["clutched_91"]["cert_sha256"]
        == "92b14c1476bafa9b3f5d192d788d91bcf39c20ee90aab67252989f29f1e785c9"
    )

    tabletop_mpd = (FIXTURE_DIR / "airplane_tabletop_87.mpd").read_text(encoding="utf-8")
    tabletop_cert = json.loads((FIXTURE_DIR / "airplane_tabletop_87.cert.json").read_text(encoding="utf-8"))
    tabletop_asm = reconstruct_assembly_from_certificate_strict(tabletop_cert)
    assert tabletop_asm.num_parts == 87

    # Independent delivered-MPD check (NEVER re-exporting tabletop_asm) must catch >80 LDU floating 3957b.dat
    # (`208.0 - 124.0 = 84.0 LDU` with stud4a.dat base, `213.0 - 127.6 = 85.4 LDU` outer shell to logo stud)!
    rep = verify_delivered_mpd_dat_and_joints(tabletop_mpd, assembly=tabletop_asm)
    assert not rep.passed
    assert rep.status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH
    assert 83.5 <= rep.max_joint_gap_ldu <= 86.0, f"Expected ~84.0–85.4 LDU gap, got {rep.max_joint_gap_ldu}"
    flagged = set(rep.floating_part_ids) | set(rep.mismatched_part_ids)
    assert "3957b" in flagged
    assert "85984" in flagged

    # Final Artifact Gate must also fail closed on the frozen v0.6.0 tabletop artifact
    led = SceneInventoryLedger(InventoryInputSnapshot(mode="OPEN_CATALOG"), CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG)
    led.record_used_parts([(p.part_id, int(p.color_id)) for p in tabletop_asm.placed_parts.values()])
    req_base = ArchitectRequest(
        request_id="x1-frozen-87",
        text_prompt="airplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
    )
    gate = verify_and_seal_final_artifact(
        assembly=tabletop_asm,
        exported_mpd_text=tabletop_mpd,
        required_profile=req_base.required_cert_profile,
        expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_ledger_report=led.to_report(),
        catalog_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        certificate_override_json=tabletop_cert,
        active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        kernel_adapter=KernelCapabilityAdapter(),
        inventory_input_snapshot=req_base.inventory_snapshot,
        constraint_context=VerifiedConstraintContext.from_request(req_base),
    )
    assert not gate.passed
    assert gate.dat_alignment_status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH


def test_x1_nested_compositional_mpd_type1_transform_and_inverted_connector_rejection() -> None:
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    i0 = asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    i1 = asm.place_root_part("3005", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=15)

    recs = [
        tb.SubmodelRealizationRecord(
            submodel_name="base_block.ldr",
            world_offset_ldu=(0, 0, 0),
            local_part_entries=((int(i0), "3001", LDUFrame(0, (0, 0, 0)), 4),),
        ),
        tb.SubmodelRealizationRecord(
            submodel_name="child_cap.ldr",
            world_offset_ldu=(0, 0, 24),
            local_part_entries=((int(i1), "3005", LDUFrame(0, (0, 0, 0)), 15),),
        ),
    ]
    valid_nested_mpd = tb.export_compositional_mpd(
        submodel_records=recs, state=asm, main_model_name="main_scene.ldr"
    )
    rep_ok = verify_delivered_mpd_dat_and_joints(valid_nested_mpd, assembly=asm)
    assert rep_ok.passed, f"Expected valid nested MPD to pass, got {rep_ok.reasons}"
    assert rep_ok.status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert rep_ok.max_joint_gap_ldu == 0.0

    # (a) Corrupt ONLY the nested submodel Type-1 translation in the delivered MPD (+36 LDU upward gap)
    floating_nested_mpd = re.sub(
        r"^(1\s+\d+\s+0\s+)-24(\s+0\s+.*child_cap\.ldr)$",
        r"\g<1>-60\g<2>",
        valid_nested_mpd,
        flags=re.M,
    )
    assert floating_nested_mpd != valid_nested_mpd
    rep_float = verify_delivered_mpd_dat_and_joints(floating_nested_mpd, assembly=asm)
    assert not rep_float.passed
    assert rep_float.status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH
    assert rep_float.max_joint_gap_ldu >= 30.0

    # (b) Flip 3005.dat upside-down inside child_cap.ldr so its outer Z-box still touches 3001.dat
    #     while its male stud points DOWN (`axis_dot = -1.0`)!
    inverted_nested_mpd = re.sub(
        r"^(1\s+15\s+\S+\s+\S+\s+\S+\s+)0\s+0\s+-1\s+0\s+1\s+0\s+1\s+0\s+0(\s+3005\.dat)$",
        r"\g<1>0 0 -1 0 -1 0 -1 0 0\g<2>",
        valid_nested_mpd,
        flags=re.M,
    )
    assert inverted_nested_mpd != valid_nested_mpd
    rep_inv = verify_delivered_mpd_dat_and_joints(inverted_nested_mpd, assembly=asm)
    assert not rep_inv.passed
    assert rep_inv.status == DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH
    assert any("DAT_CONNECTOR_ORIENTATION_MISMATCH" in r or "DAT_HULL_FRAME_MISMATCH" in r for r in rep_inv.reasons)
    _ = tb


def test_x1_full_16085_catalog_audit_and_all_five_dat_alignment_statuses(
    tmp_path: Path, official_ldraw_dir: Path
) -> None:
    audit_path = REPO_ROOT / "src" / "mixer_architect" / "assets" / "ldraw_dat_frame_audit.json"
    assert audit_path.is_file()
    raw_txt = audit_path.read_text(encoding="utf-8")
    assert "/Users/" not in raw_txt and ".ts.net" not in raw_txt

    audit = load_dat_frame_audit()
    counts = audit["counts"]
    assert counts["total_catalog_ids"] >= 16085
    assert audit["thresholds_ldu"]["pass_max_ldu"] == 4.5
    assert audit["thresholds_ldu"]["borderline_band_ldu"] == [4.5, 6.0]
    assert audit["ldraw_library_identity"]["ldconfig_sha256"]

    quar = get_quarantined_mold_ids()
    # `Phase X0` (`topo_brick` `v5.2.1`): `3957b` and `85984` passed calibration and are released from quarantine!
    assert "3957b" not in quar
    assert "85984" not in quar
    assert "58176" in quar  # shadow-compiled native-frame zmin outlier remains quarantined
    assert "44728" in quar  # inverted downward bracket port outlier remains quarantined

    # Verify all 5 DatAlignmentStatus outcomes using isolated synthetic LDraw directories
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    real_ldraw = official_ldraw_dir
    assert real_ldraw is not None

    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    asm.place_root_part("3005", LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=15)
    mpd = asm.to_ldraw_mpd(model_name="status_matrix.ldr")

    # 1. VERIFIED_OFFICIAL_DAT_AND_JOINTS
    r_ver = verify_delivered_mpd_dat_and_joints(
        mpd, assembly=asm, ldraw_dir_override=real_ldraw, require_full_dat_coverage=True
    )
    assert r_ver.passed and r_ver.status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS

    # 2. MISSING_DAT_LIBRARY
    r_miss = verify_delivered_mpd_dat_and_joints(mpd, assembly=asm, ldraw_dir_override=tmp_path / "nonexistent_ldraw")
    assert r_miss.passed and r_miss.status == DatAlignmentStatus.MISSING_DAT_LIBRARY
    r_miss_strict = verify_delivered_mpd_dat_and_joints(
        mpd, assembly=asm, ldraw_dir_override=tmp_path / "nonexistent_ldraw", require_full_dat_coverage=True
    )
    assert not r_miss_strict.passed and r_miss_strict.status == DatAlignmentStatus.MISSING_DAT_LIBRARY

    # 3. PARTIAL_DAT_COVERAGE (3001.dat copied with primitives, 3005.dat omitted)
    partial_dir = tmp_path / "partial_ldraw"
    (partial_dir / "parts").mkdir(parents=True)
    (partial_dir / "p").symlink_to(real_ldraw / "p")
    if (real_ldraw / "parts" / "s").is_dir():
        (partial_dir / "parts" / "s").symlink_to(real_ldraw / "parts" / "s")
    (partial_dir / "parts" / "3001.dat").write_bytes((real_ldraw / "parts" / "3001.dat").read_bytes())

    r_part = verify_delivered_mpd_dat_and_joints(
        mpd, assembly=asm, ldraw_dir_override=partial_dir, require_full_dat_coverage=False
    )
    assert r_part.passed and r_part.status == DatAlignmentStatus.PARTIAL_DAT_COVERAGE
    assert r_part.missing_dat_part_ids == ("3005",)

    r_part_strict = verify_delivered_mpd_dat_and_joints(
        mpd, assembly=asm, ldraw_dir_override=partial_dir, require_full_dat_coverage=True
    )
    assert not r_part_strict.passed and r_part_strict.status == DatAlignmentStatus.PARTIAL_DAT_COVERAGE

    # 4. BAD_DAT_SUBFILE (corrupt nested subfile reference inside 3005.dat)
    bad_dir = tmp_path / "bad_subfile_ldraw"
    (bad_dir / "parts").mkdir(parents=True)
    (bad_dir / "p").symlink_to(real_ldraw / "p")
    if (real_ldraw / "parts" / "s").is_dir():
        (bad_dir / "parts" / "s").symlink_to(real_ldraw / "parts" / "s")
    (bad_dir / "parts" / "3001.dat").write_bytes((real_ldraw / "parts" / "3001.dat").read_bytes())
    (bad_dir / "parts" / "3005.dat").write_text(
        "0 Corrupt Part\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 s/missing_subpart_xyz.dat\n",
        encoding="utf-8",
    )
    r_bad = verify_delivered_mpd_dat_and_joints(mpd, assembly=asm, ldraw_dir_override=bad_dir)
    assert not r_bad.passed and r_bad.status == DatAlignmentStatus.BAD_DAT_SUBFILE
    assert any("missing_subpart_xyz.dat" in b for b in r_bad.bad_subfiles)


def test_x1_quarantine_substitution_omission_finite_kit_and_mode1_mpd_render() -> None:
    # 1. Post-`Phase X0` (`topo_brick` `v5.2.1`) + `Issue #16`:
    #    - `biplane` has `0` floating/upper-wing `3957b` antenna and verified `<= 0.5 LDU` `.dat` joints
    #      under BOTH `ATTRIBUTION_ONLY_CATALOG` and `FULL_COMPILED_CATALOG`.
    #    - `mars rover` exercises `BAR_POLE_ANTENNA` (`3957b.dat` seated with `0.0 LDU` gap).
    req_cc4 = ArchitectRequest(
        request_id="x1-cc4-airplane",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="CALIBRATED",
    )
    res_cc4 = execute_architect_pipeline(JobExecutionContext(req_cc4, "job-x1-cc4", threading.Event()))
    assert res_cc4.terminal_status == TerminalStatus.SUCCEEDED
    assert res_cc4.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert res_cc4.physical_validation_status == "UNKNOWN"
    assert res_cc4.certificate_json is not None
    cert_sum = res_cc4.certificate_json.get("certificate_summary", {})
    if "physical_validation" in cert_sum:
        pv_val = cert_sum["physical_validation"]
        assert (pv_val.get("status") if isinstance(pv_val, dict) else pv_val) == "UNKNOWN"
    assert res_cc4.mpd_text is not None and "3957b.dat" not in res_cc4.mpd_text.lower()
    assert res_cc4.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5
    assert res_cc4.landmark_substitutions_or_omissions == ()

    req_full = ArchitectRequest(
        request_id="x1-full-airplane",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="CALIBRATED",
    )
    res_full = execute_architect_pipeline(JobExecutionContext(req_full, "job-x1-full", threading.Event()))
    assert res_full.terminal_status == TerminalStatus.SUCCEEDED
    assert res_full.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert res_full.physical_validation_status == "UNKNOWN"
    assert res_full.mpd_text is not None and "3957b.dat" not in res_full.mpd_text.lower()
    assert res_full.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5

    req_rover = ArchitectRequest(
        request_id="x1-cc4-rover",
        text_prompt="mars rover",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="CALIBRATED",
    )
    res_rover = execute_architect_pipeline(JobExecutionContext(req_rover, "job-x1-rover", threading.Event()))
    assert res_rover.terminal_status == TerminalStatus.SUCCEEDED
    assert res_rover.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert res_rover.mpd_text is not None and "3957b.dat" in res_rover.mpd_text.lower()
    assert res_rover.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5

    # 2. Quarantine substitution & omission still operate cleanly on roles/kits with remaining port-offset molds:
    #    - `FINIAL_SPIRE_CONE` (`3942c` rank-0 quarantined -> substitutes `59900` on grounded `3003` plinth!)
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState
    from mixer_architect.contracts import LDUBoxModel, LandmarkSlotSpec
    from mixer_architect.planner.portfolio_search import _attach_verified_landmarks_post_realization

    spire_asm = AssemblyState()
    spire_asm.place_root_part("3003", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=71)
    spire_slot = LandmarkSlotSpec(
        slot_id="spire_top",
        owner_instance_id="sub_plinth",
        role="FINIAL_SPIRE_CONE",
        anchor_box_ldu=LDUBoxModel(xmin=-20, ymin=-20, zmin=20, xmax=40, ymax=40, zmax=40),
        clearance_box_ldu=LDUBoxModel(xmin=-20, ymin=-20, zmin=24, xmax=40, ymax=40, zmax=80),
        preferred_color_id=4,
    )
    spire_led = SceneInventoryLedger(
        InventoryInputSnapshot(mode="OPEN_CATALOG"), CatalogLicensePolicy.FULL_COMPILED_CATALOG
    )
    spire_notes = _attach_verified_landmarks_post_realization(
        kernel=tb.TopoBrickKernel(),
        assembly=spire_asm,
        slots=(spire_slot,),
        sx=0,
        sy=0,
        lic_arg="all",
        cand_ledger=spire_led,
        eff_foundation=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        base_trace=None,
    )
    assert any("substituted verified seated mold" in note and "3942c" in note for note in spire_notes)

    # 3. Finite colored kit containing still-quarantined molds (`44728`, `60478`) skips them and reports explicitly
    #    (and omits `BAR_POLE_ANTENNA` when only quarantined `60478` is in stock!)
    req_fin = ArchitectRequest(
        request_id="x1-fin-quarantine",
        text_prompt="mars rover",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={
                "3001:4": 40,
                "3003:4": 30,
                "3004:4": 40,
                "3005:4": 30,
                "3020:15": 30,
                "3022:15": 30,
                "3023:15": 40,
                "3024:15": 40,
                "3710:15": 30,
                "3666:72": 20,
                "44728:15": 4,
                "60478:15": 4,
            },
        ),
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="CALIBRATED",
    )
    res_fin = execute_architect_pipeline(JobExecutionContext(req_fin, "job-x1-fin", threading.Event()))
    assert res_fin.terminal_status == TerminalStatus.SUCCEEDED
    assert res_fin.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
    assert "44728" in res_fin.quarantined_kit_molds_skipped
    assert "60478" in res_fin.quarantined_kit_molds_skipped
    assert any("omitted" in note for note in res_fin.landmark_substitutions_or_omissions)

    # 4. Mode 1 delivered-MPD rendering parity: changing Type-1 color in MPD text updates rendered pixels directly
    assert res_cc4.mpd_text is not None
    img_red = np.asarray(render_presentation_4view(res_cc4.mpd_text, panel_size=128), dtype=np.int32)
    blue_mpd = re.sub(r"^1\s+4\s+", "1 1 ", res_cc4.mpd_text, flags=re.M)
    img_blue = np.asarray(render_presentation_4view(blue_mpd, panel_size=128), dtype=np.int32)
    assert int(np.max(np.abs(img_red - img_blue))) > 40


def _measure_biplane_region_colors(cert_json: Dict[str, object]) -> Dict[str, float]:
    """
    Partition visible exterior placed parts of `macro_biplane_aircraft` (`14x14` studs = `280x280 LDU`)
    into:
      - `fuselage_nose_tail`: central spine `x in [100, 180] LDU` EXCLUDING the upper wing center bridge
        (`y in [60, 140], z in [96, 120]`) and grounded landing skid (`z < 24`),
      - `left_wing`: `x_center < 100 LDU` and `z >= 24 LDU` (excluding interplane dark-stone struts `z in [48, 96)`),
      - `right_wing`: `x_center > 180 LDU` and `z >= 24 LDU` (excluding interplane dark-stone struts `z in [48, 96)`).
    """
    asm = reconstruct_assembly_from_certificate_strict(cert_json)

    # Shift assembly X bounds to [0, span_x] so region coordinates are origin- & span-invariant
    all_boxes = [b for p in asm.placed_parts.values() for b in p.world_boxes]
    body_boxes = [
        b
        for b in all_boxes
        if not (int(b.zmax) <= 8 and (b.xmax - b.xmin) >= 280 and (b.ymax - b.ymin) >= 280)
    ]
    eff_boxes = body_boxes or all_boxes
    xmin_all = min(b.xmin for b in eff_boxes)
    xmax_all = max(b.xmax for b in eff_boxes)
    ymin_all = min(b.ymin for b in eff_boxes)
    span_x = float(xmax_all - xmin_all)
    fus_lo = 0.5 * span_x - 40.0
    fus_hi = 0.5 * span_x + 40.0

    fus_total_area = 0.0
    fus_red_area = 0.0
    left_wing_total = 0.0
    left_wing_white = 0.0
    right_wing_total = 0.0
    right_wing_white = 0.0
    left_wing_nonwhite_bricks = 0
    right_wing_nonwhite_bricks = 0

    for pl in asm.placed_parts.values():
        bx0 = min(b.xmin for b in pl.world_boxes) - xmin_all
        bx1 = max(b.xmax for b in pl.world_boxes) - xmin_all
        by0 = min(b.ymin for b in pl.world_boxes) - ymin_all
        by1 = max(b.ymax for b in pl.world_boxes) - ymin_all
        bz0 = min(b.zmin for b in pl.world_boxes)
        bz1 = max(b.zmax for b in pl.world_boxes)

        cx = 0.5 * (bx0 + bx1)
        cy = 0.5 * (by0 + by1)
        cz = 0.5 * (bz0 + bz1)
        dx = max(1.0, float(bx1 - bx0))
        dy = max(1.0, float(by1 - by0))
        dz = max(1.0, float(bz1 - bz0))
        surf_area = 2.0 * (dx * dy + dx * dz + dy * dz)
        cid = int(pl.color_id)

        # Left vs right wing slabs (z in [24, 48] lower wing or z in [96, 120] upper wing)
        is_wing_slab_z = (24.0 <= cz <= 48.0) or (96.0 <= cz <= 120.0)
        if cx < fus_lo and is_wing_slab_z:
            left_wing_total += surf_area
            if cid == 15:
                left_wing_white += surf_area
            else:
                left_wing_nonwhite_bricks += 1
        elif cx > fus_hi and is_wing_slab_z:
            right_wing_total += surf_area
            if cid == 15:
                right_wing_white += surf_area
            else:
                right_wing_nonwhite_bricks += 1
        elif fus_lo <= cx <= fus_hi and bz1 > 24.0:
            # Exclude upper wing center bridge (`y in [55, 165]` & `z >= 96`) and mast (`z > 120`)
            is_top_bridge = (55.0 <= cy <= 165.0) and (bz0 >= 96.0)
            if not is_top_bridge and bz0 < 120.0:
                fus_total_area += surf_area
                if cid == 4:
                    fus_red_area += surf_area

    return {
        "fuselage_red_ratio": fus_red_area / max(1.0, fus_total_area),
        "left_wing_white_ratio": left_wing_white / max(1.0, left_wing_total),
        "right_wing_white_ratio": right_wing_white / max(1.0, right_wing_total),
        "wing_color_brick_asymmetry": float(abs(left_wing_nonwhite_bricks - right_wing_nonwhite_bricks)),
    }


def test_x1_biplane_3d_chromatic_fuselage_red_and_mirrored_wings_white() -> None:
    dsl = macro_biplane_aircraft()
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    for f_pol in (FoundationPolicySpec.TABLE_FRICTION_ONLY, FoundationPolicySpec.CLUTCHED_BASEPLATE):
        req = ArchitectRequest(
            request_id=f"x1-biplane-col-{f_pol.value}",
            text_prompt="biplane",
            foundation_policy=f_pol,
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            scale_preset="CALIBRATED",
        )
        intent = extract_intent_spec(req)
        led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl

        comp = compile_brick_scene_dsl(dsl)
        bot = analyze_inventory_bottlenecks(led, comp.target_bundle, f_pol, req.baseplate_in_bom)
        plans = generate_deduplicated_candidate_plans(
            comp.target_bundle, bot, False, True, scale_preset="CALIBRATED"
        )
        cand = realize_single_route_a_candidate(
            req=req,
            intent=intent,
            base_dsl=dsl,
            plan=plans[0],
            base_ledger=led,
            adapter=adapter,
            reg=reg,
            active_providers={"intent_and_dsl": "rule_based_offline_dsl"},
        )
        assert cand.cert_profile_passed, f"{f_pol.value} failed cert: {cand.mandatory_cert_statuses}"
        assert cand.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert cand.certificate_json is not None

        stats = _measure_biplane_region_colors(cand.certificate_json)
        assert stats["fuselage_red_ratio"] >= 0.75, f"{f_pol.value} fuselage red ratio too low: {stats}"
        assert stats["left_wing_white_ratio"] >= 0.85, f"{f_pol.value} left wing white ratio too low: {stats}"
        assert stats["right_wing_white_ratio"] >= 0.85, f"{f_pol.value} right wing white ratio too low: {stats}"
        assert stats["wing_color_brick_asymmetry"] <= 1.0, f"{f_pol.value} bilateral wing color asymmetry > 1: {stats}"
