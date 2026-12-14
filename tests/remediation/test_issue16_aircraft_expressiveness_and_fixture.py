"""
Issue #16 Verification Suite (`tests/remediation/test_issue16_aircraft_expressiveness_and_fixture.py`):

Verifies `Phases A0–A4` of `issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md` (`Rev 2`):
  1. `test_a0_biplane_and_delta_jet_wingspan_aspect_at_least_5_to_1`:
     `check_bilateral_wingspan_aspect >= 5.0` on `biplane_aircraft` & `delta_jet_aircraft` (`>= 5.5`
     on `swept_wing_airliner`, `>= 6.0` on `sailplane_glider`), plus `check_aft_tail_empennage` passing
     on all 4 archetypes.
  2. `test_a0_open_catalog_aircraft_sculpted_fraction_and_studded_area`:
     Across all 4 aircraft archetypes under both `FULL_COMPILED_CATALOG` and `ATTRIBUTION_ONLY_CATALOG`:
       - `rectangular_box_fraction <= 0.72`
       - `sculpted_slope_wedge_tile_fraction >= 0.22`
       - `sculpted_nontile_slope_wedge_count >= 8`
       - `exposed_upward_studded_area_fraction <= 0.45`
       - `distinct_mold_count >= 18`
       - `0` `3957b` parts attached above `top_wing` (`z >= 96 LDU`)
       - `clutch_component_count == 1` and `.dat` `max_joint_gap_ldu <= 0.5`.
  3. `test_a0_post_stitch_wing_thickness_and_finite_kit_compatibility`:
     - Under `OPEN_CATALOG`: post-stitch `wing_outbound_thickness_ldu <= 16.0` across all 4 archetypes.
     - Under `10698-nested-400` (`FINITE_COLORED`): `TerminalStatus.SUCCEEDED`, `clutch_component_count == 1`,
       and `0` inventory overruns via mode-conditional `height_plates = 3` brick-backed wings.
  4. `test_a0_snot_propeller_and_underslung_kernel_spike`:
     Codifies the 3 deterministic `TopoBrickKernel` spike invariants (`87087 + 2479` side-stud mate,
     `4617a` `BAR_3_18MM` hub port incompatibility with `87087` / `3700`, and `-Z` canonicalization
     pruning of ungrounded underslung overhang bricks).
  5. `test_a3_calibrated_aircraft_fixture_v2_catalogue_and_side_by_side_comparison`:
     Verifies frozen `airplane_v082_calibrated/airplane_calibrated_tabletop.mpd`, untouched legacy
     `airplane_tabletop_87.mpd` + `scenarios.v1.json`, `scenarios.v2.json` (`open.calibrated-aircraft-and-fit`),
     added `upgraded_v082_sculpted_biplane` blinded study arm alongside `v060_baseline_biplane`, and
     side-by-side human visual comparison PNG generation.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import threading

import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    DatAlignmentStatus,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.perception.chromatic_refiner import canonicalize_monotone_assembly_and_trace
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.expressiveness_telemetry import (
    extract_silhouette_and_catalog_telemetry,
)
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    verify_delivered_mpd_dat_and_joints,
)
from mixer_architect.verification.semantic_checks import (
    check_aft_tail_empennage,
    check_bilateral_wingspan_aspect,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"

AIRCRAFT_ARCHETYPE_PROMPTS = (
    ("biplane_aircraft", "biplane", 5.0),
    ("delta_jet_aircraft", "fighter jet", 5.0),
    ("swept_wing_airliner", "commercial airliner", 5.5),
    ("sailplane_glider", "sailplane glider", 6.0),
)


@pytest.fixture(scope="module")
def realized_open_catalog_aircraft():
    """Realize all 4 aircraft archetypes once under both open-catalog license policies."""
    import os

    old_mlx = os.environ.get("MIXER_DISABLE_MLX")
    os.environ["MIXER_DISABLE_MLX"] = "1"
    cache = {}
    try:
        for pol in (
            CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        ):
            for arch_id, prompt, _min_span in AIRCRAFT_ARCHETYPE_PROMPTS:
                req = ArchitectRequest(
                    request_id=f"i16-{pol.value[:4].lower()}-{arch_id[:10]}",
                    text_prompt=prompt,
                    foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
                    catalog_license_policy=pol,
                    locality_policy=LocalityPolicy.OFFLINE,
                    scale_preset="CALIBRATED",
                )
                res = execute_architect_pipeline(
                    JobExecutionContext(req, f"job-{pol.value[:4]}-{arch_id}", threading.Event())
                )
                assert res.mpd_text is not None
                asm = reconstruct_assembly_from_mpd_strict(res.mpd_text).assembly
                tel = extract_silhouette_and_catalog_telemetry(
                    res.mpd_text,
                    subject_domain="VEHICLE_AIRCRAFT",
                )
                cache[(pol, arch_id)] = (res, asm, tel)
    finally:
        if old_mlx is None:
            os.environ.pop("MIXER_DISABLE_MLX", None)
        else:
            os.environ["MIXER_DISABLE_MLX"] = old_mlx
    return cache


def test_a0_biplane_and_delta_jet_wingspan_aspect_at_least_5_to_1(realized_open_catalog_aircraft) -> None:
    for pol in (
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    ):
        for arch_id, _prompt, min_span in AIRCRAFT_ARCHETYPE_PROMPTS:
            res, asm, _tel = realized_open_catalog_aircraft[(pol, arch_id)]
            assert res.terminal_status == TerminalStatus.SUCCEEDED, (pol.value, arch_id, res.unmet_predicates)
            ok_span, msg_span, ratio = check_bilateral_wingspan_aspect(asm)
            assert ok_span and ratio >= min_span, f"{pol.value}/{arch_id}: {ratio} < {min_span} ({msg_span})"
            ok_tail, msg_tail, fin_rise = check_aft_tail_empennage(asm)
            assert ok_tail and fin_rise >= 20.0, f"{pol.value}/{arch_id} tail failed: {msg_tail}"


def test_a0_open_catalog_aircraft_sculpted_fraction_and_studded_area(realized_open_catalog_aircraft) -> None:
    for pol in (
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    ):
        for arch_id, _prompt, _min_span in AIRCRAFT_ARCHETYPE_PROMPTS:
            res, asm, tel = realized_open_catalog_aircraft[(pol, arch_id)]
            tag = f"{pol.value}/{arch_id}"
            assert res.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS, tag
            assert res.dat_alignment_diagnostics.get("max_joint_gap_ldu", 99.0) <= 0.5, tag
            cc_cnt, _ = compute_mechanical_clutch_components(asm)
            assert cc_cnt == 1, f"{tag} split into {cc_cnt} clutch components"

            assert tel["rectangular_box_fraction"] <= 0.72, f"{tag} rect={tel['rectangular_box_fraction']}"
            assert tel["sculpted_slope_wedge_tile_fraction"] >= 0.22, (
                f"{tag} sculpt={tel['sculpted_slope_wedge_tile_fraction']}"
            )
            assert tel["sculpted_nontile_slope_wedge_count"] >= 8, (
                f"{tag} nontile={tel['sculpted_nontile_slope_wedge_count']}"
            )
            assert tel["exposed_upward_studded_area_fraction"] <= 0.45, (
                f"{tag} stud_area={tel['exposed_upward_studded_area_fraction']}"
            )
            assert tel["distinct_mold_count"] >= 18, f"{tag} distinct_molds={tel['distinct_mold_count']}"
            assert not tel["open_catalog_blockiness_flagged"], f"{tag} still flagged blocky"

            # Zero 3957b antenna parts above upper wing (z >= 96 LDU)
            high_antennas = [
                pl.part_id
                for pl in asm.placed_parts.values()
                if pl.part_id.lower() == "3957b" and max(b.zmax for b in pl.world_boxes) >= 96
            ]
            assert high_antennas == [], f"{tag} still attached upper-wing 3957b mast"


def test_a0_post_stitch_wing_thickness_and_finite_kit_compatibility(
    realized_open_catalog_aircraft, monkeypatch
) -> None:
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    for pol in (
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    ):
        for arch_id, _prompt, _min_span in AIRCRAFT_ARCHETYPE_PROMPTS:
            _res, _asm, tel = realized_open_catalog_aircraft[(pol, arch_id)]
            assert tel["wing_outbound_thickness_ldu"] is not None
            assert tel["wing_outbound_thickness_ldu"] <= 16.0, (
                f"{pol.value}/{arch_id} wing thickness {tel['wing_outbound_thickness_ldu']} > 16.0 LDU"
            )

    # Finite colored kit `10698-nested-400` (`~15` rectangular plates total) must succeed cleanly
    req_kit = ArchitectRequest(
        request_id="i16-10698-biplane",
        text_prompt="biplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        scale_preset="CALIBRATED",
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="PRESET_SET",
            preset_id="10698-nested-400",
            is_total_stock=True,
            allow_mold_alias_substitution=True,
        ),
    )
    res_kit = execute_architect_pipeline(JobExecutionContext(req_kit, "job-i16-kit", threading.Event()))
    assert res_kit.terminal_status == TerminalStatus.SUCCEEDED, res_kit.unmet_predicates
    assert res_kit.mpd_text is not None
    assert res_kit.inventory_ledger is not None
    assert not res_kit.inventory_ledger.has_overrun and res_kit.inventory_ledger.is_conserved
    asm_kit = reconstruct_assembly_from_mpd_strict(res_kit.mpd_text).assembly
    assert compute_mechanical_clutch_components(asm_kit)[0] == 1


def test_a0_snot_propeller_and_underslung_kernel_spike() -> None:
    import topo_brick as tb

    kernel = tb.TopoBrickKernel()

    # 1. `2479` (FULL_COMPILED_CATALOG) mates sideways onto `87087` and survives `-Z` canonicalization
    asm_prop = tb.AssemblyState()
    asm_prop.place_root_part("3001", tb.LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    asm_prop.place_root_part("3001", tb.LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    asm_prop.place_root_part("3001", tb.LDUFrame(0, (0, 0, 48)), is_grounded=False, color_id=4)
    asm_prop.place_root_part("87087", tb.LDUFrame(0, (0, 0, 72)), is_grounded=False, color_id=72)
    asm_prop.place_root_part("2479", tb.LDUFrame(17, (14, 0, 128)), is_grounded=False, color_id=72)
    assert compute_mechanical_clutch_components(asm_prop)[0] == 1
    dchk = verify_delivered_mpd_dat_and_joints(asm_prop.to_ldraw_mpd("spike_2479.ldr"), assembly=asm_prop)
    assert dchk.passed and dchk.max_joint_gap_ldu <= 0.5
    canon_prop = canonicalize_monotone_assembly_and_trace(asm_prop, kernel, "table_friction_only")
    assert canon_prop is not None and canon_prop[0].num_parts == 5

    # 2. `4617a` (CC-BY-4.0) exposes male `BAR_3_18MM` (`connector_type == 4`) buried in its hub and cannot mate to `87087`
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG

    sp_4617a = COMBINED_BRICK_CATALOG.get("4617a")
    assert sp_4617a is not None and len(sp_4617a.ports) == 1
    assert int(sp_4617a.ports[0].connector_type) == 4 and int(sp_4617a.ports[0].polarity) == 1
    asm_87 = tb.AssemblyState()
    asm_87.place_root_part("87087", tb.LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=72)
    assert len(asm_87.generate_candidate_pool(allowed_part_ids=["4617a"]).candidates) == 0

    # 3. Ungrounded underslung brick (`zmin > 0` hanging beneath a wing overhang) is pruned by `-Z` canonicalization
    asm_under = tb.AssemblyState()
    asm_under.place_root_part("3001", tb.LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    asm_under.place_root_part("3001", tb.LDUFrame(0, (0, 0, 24)), is_grounded=False, color_id=4)
    # Overhanging wing plate at z=48..56 projecting to x=40..80
    asm_under.place_root_part("3020", tb.LDUFrame(1, (20, 0, 48)), is_grounded=False, color_id=15)
    # Underslung ungrounded brick hanging beneath the wing overhang at z=24..48, x=60
    asm_under.place_root_part("3005", tb.LDUFrame(0, (60, 0, 24)), is_grounded=False, color_id=72)
    assert asm_under.num_parts == 4
    canon_under = canonicalize_monotone_assembly_and_trace(asm_under, kernel, "table_friction_only")
    assert canon_under is None or canon_under[0].num_parts < 4


def test_a3_calibrated_aircraft_fixture_v2_catalogue_and_side_by_side_comparison(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    if str(UAT_DIR) not in sys.path:
        sys.path.insert(0, str(UAT_DIR))
    from uat_harness.catalogue import DEFAULT_CATALOGUE_PATH, V2_CATALOGUE_PATH, load_scenario_catalogue

    # 1. Legacy `scenarios.v1.json` and `airplane_tabletop_87.mpd` stay intact
    cat_v1 = load_scenario_catalogue(DEFAULT_CATALOGUE_PATH)
    assert cat_v1.catalogue_version == "1.0"
    assert "open.pinned-87-and-fit" in cat_v1.by_id

    # 2. `scenarios.v2.json` introduces `open.calibrated-aircraft-and-fit`
    cat_v2 = load_scenario_catalogue(V2_CATALOGUE_PATH)
    assert cat_v2.catalogue_version == "2.0"
    assert "open.calibrated-aircraft-and-fit" in cat_v2.by_id
    assert "open.pinned-87-and-fit" not in cat_v2.by_id

    # 3. Frozen `airplane_v082_calibrated` passes single-clutch & .dat checks + #19a telemetry
    cal_dir = REPO_ROOT / "tests" / "fixtures" / "airplane_v082_calibrated"
    cal_mpd = cal_dir / "airplane_calibrated_tabletop.mpd"
    cal_man = json.loads((cal_dir / "manifest.json").read_text(encoding="utf-8"))
    assert cal_mpd.is_file()
    mpd_txt = cal_mpd.read_text(encoding="utf-8")
    rec = reconstruct_assembly_from_mpd_strict(mpd_txt)
    assert len(rec.leaves) == cal_man["leaf_piece_count"]
    assert compute_mechanical_clutch_components(rec.assembly)[0] == 1
    dchk = verify_delivered_mpd_dat_and_joints(mpd_txt, assembly=rec.assembly)
    assert dchk.passed and dchk.max_joint_gap_ldu <= 0.5

    # 4. Side-by-side comparison PNG renders cleanly
    spec_comp = importlib.util.spec_from_file_location(
        "render_aircraft_side_by_side_comparison",
        REPO_ROOT / "scripts" / "render_aircraft_side_by_side_comparison.py",
    )
    assert spec_comp and spec_comp.loader
    mod_comp = importlib.util.module_from_spec(spec_comp)
    spec_comp.loader.exec_module(mod_comp)
    out_png = tmp_path / "comparison.png"
    old_mpd = (
        REPO_ROOT
        / "tests"
        / "fixtures"
        / "airplane_v081_touching_unclutched_94"
        / "airplane_touching_unclutched_94.mpd"
    ).read_text(encoding="utf-8")
    mod_comp.render_side_by_side_aircraft_comparison_png(
        old_mpd_text=old_mpd,
        new_mpd_text=mpd_txt,
        out_path=out_png,
        panel_size=120,
    )
    assert out_png.is_file() and out_png.stat().st_size > 5000

    # 5. Blinded recognition pack retains `v060_baseline_biplane` AND adds `upgraded_v082_sculpted_biplane`
    spec_pack = importlib.util.spec_from_file_location(
        "build_blinded_recognition_pack",
        REPO_ROOT / "scripts" / "build_blinded_recognition_pack.py",
    )
    assert spec_pack and spec_pack.loader
    mod_pack = importlib.util.module_from_spec(spec_pack)
    spec_pack.loader.exec_module(mod_pack)
    pack_summary = mod_pack.build_blinded_recognition_pack(tmp_path / "pack", seed=20261213)
    assert pack_summary["human_recognition_status"] == "UNMEASURED"
    key_data = json.loads(Path(pack_summary["secret_key_path"]).read_text(encoding="utf-8"))
    arch_ids = {t["archetype_id"] for t in key_data["trials"].values()}
    assert "v060_baseline_biplane" in arch_ids
    assert "upgraded_v082_sculpted_biplane" in arch_ids
