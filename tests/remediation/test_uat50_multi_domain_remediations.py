"""
Regression Suite for 50-Variation Multi-Domain UAT Remediations (`F-01` through `F-07`)
(`tests/remediation/test_uat50_multi_domain_remediations.py`).
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import time
import zipfile

from fastapi.testclient import TestClient
import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    FoundationPolicySpec,
    IntentMatchStatus,
    JobBudget,
    LocalityPolicy,
    PredicateKind,
    TerminalStatus,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.intent_interpretation import resolve_request_interpretation
from mixer_architect.verification.artifact_delivery import (
    pack_result_to_mixer_zip_bytes,
    verify_and_unpack_mixer_zip_bytes,
)
from mixer_architect.verification.expressiveness_telemetry import (
    extract_silhouette_and_catalog_telemetry,
)
from mixer_architect.verification.ldraw_datum_guard import (
    expand_official_ldraw_alias_candidates,
    resolve_ldraw_library_dir,
    verify_delivered_mpd_dat_and_joints,
)
from mixer_studio_server.app import create_studio_server_app


def _build_offline(prompt: str, req_id: str):
    req = ArchitectRequest(
        request_id=req_id,
        text_prompt=prompt,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res = execute_architect_pipeline(JobExecutionContext(job_id=req_id, request=req))
    return req, res


def test_f01_ldraw_filename_aliases_http_serving_and_full_catalog_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert expand_official_ldraw_alias_candidates("4085d.dat") == ("4085d.dat", "4085c.dat")
    assert expand_official_ldraw_alias_candidates("parts/98138pr0008.dat") == (
        "parts/98138pr0008.dat",
        "parts/98138.dat",
    )

    # Synthetic minimal LDraw tree containing 4085c.dat & 98138.dat (without 4085d.dat / 98138pr*.dat)
    fake_ldraw = tmp_path / "fake_ldraw"
    (fake_ldraw / "parts").mkdir(parents=True)
    (fake_ldraw / "p").mkdir(parents=True)
    (fake_ldraw / "LDConfig.ldr").write_text("0 !LDRAW_ORG Configuration\n", encoding="utf-8")
    (fake_ldraw / "parts" / "4085c.dat").write_text("0 Plate 1 x 1 with Clip\n", encoding="utf-8")
    (fake_ldraw / "parts" / "98138.dat").write_text("0 Tile 1 x 1 Round\n", encoding="utf-8")

    with monkeypatch.context() as m:
        m.setenv("LDRAW_DIR", str(fake_ldraw))
        app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs"))
        with TestClient(app) as client:
            r1 = client.get("/api/parts/4085d.dat")
            r2 = client.get("/api/parts/98138pr0008.dat")
            r3 = client.get("/ldraw/parts/98138pr0026.dat")
            assert r1.status_code == 200 and "Plate 1 x 1 with Clip" in r1.text
            assert r2.status_code == 200 and "Tile 1 x 1 Round" in r2.text
            assert r3.status_code == 200 and "Tile 1 x 1 Round" in r3.text

    # When complete official LDraw library is installed, verify 100% combined catalog resolution + ship build
    real_ldraw = resolve_ldraw_library_dir()
    if real_ldraw is not None and (real_ldraw / "parts" / "4085c.dat").is_file():
        from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
        from mixer_architect.verification.ldraw_datum_guard import _resolve_dat_subfile_cached

        missing = [
            pid
            for pid in COMBINED_BRICK_CATALOG
            if _resolve_dat_subfile_cached(str(real_ldraw), f"{pid}.dat") is None
        ]
        assert missing == [], f"Catalog IDs missing official .dat resolution: {missing[:10]}"

        _req_s, res_s = _build_offline("wooden sailing galleon ship", "test-f01-ship")
        assert res_s.terminal_status == TerminalStatus.SUCCEEDED
        assert res_s.mpd_text is not None
        drep = verify_delivered_mpd_dat_and_joints(
            res_s.mpd_text, require_full_dat_coverage=True, enforce_single_clutch_component=True
        )
        assert drep.passed, drep.reasons
        assert drep.missing_dat_part_ids == ()
        assert drep.clutch_component_count == 1


def test_f02_compound_head_noun_disambiguation_and_negative_controls() -> None:
    # 1. Architectural facility head-nouns win over vehicle modifier prefixes
    for prompt, exp_macro in (
        ("aircraft hangar", "arched_aircraft_hangar"),
        ("airfield aviation hangar", "arched_aircraft_hangar"),
        ("bus depot", "arched_aircraft_hangar"),
        ("car garage", "arched_aircraft_hangar"),
        ("train station", "gable_cottage"),
        ("airplane museum", "colonnade_pavilion"),
    ):
        spec = resolve_request_interpretation(ArchitectRequest(request_id="f02-fac", text_prompt=prompt))
        assert spec.macro_template_id == exp_macro, (prompt, spec.macro_template_id)
        pred_kinds = {p.kind for p in spec.hard_predicates}
        assert PredicateKind.BILATERAL_WINGSPAN_ASPECT not in pred_kinds
        assert PredicateKind.AFT_TAIL_EMPENNAGE not in pred_kinds

    # 2. Specific animal/plant nouns win over generic "figurine" / "statue" / "bust" / "totem"
    for prompt, exp_target in (
        ("owl figurine", "organic_2d_3d_concept_anchor:owl"),
        ("perched snow owl statue", "organic_2d_3d_concept_anchor:owl"),
        ("bonsai tree", "organic_2d_3d_concept_anchor:bonsai_tree"),
    ):
        spec = resolve_request_interpretation(ArchitectRequest(request_id="f02-org", text_prompt=prompt))
        assert spec.interpretation is not None
        assert spec.interpretation.match_status == IntentMatchStatus.ORGANIC_CONCEPT_ANCHOR
        assert spec.interpretation.executed_target_id == exp_target

    # 3. Robot/mech head-nouns win over animal modifier prefixes
    for prompt in ("four-legged spider robot", "crimson crab walker robot", "robot dog"):
        spec = resolve_request_interpretation(ArchitectRequest(request_id="f02-rob", text_prompt=prompt))
        assert spec.macro_template_id == "quadruped_walker_bot", (prompt, spec.macro_template_id)
        assert spec.interpretation is not None
        assert spec.interpretation.match_status in (
            IntentMatchStatus.EXACT_ARCHETYPE_MATCH,
            IntentMatchStatus.SYNONYM_ARCHETYPE_MATCH,
        )

    # 4. Mandatory negative controls remain strictly fail-closed
    sp_violin = resolve_request_interpretation(ArchitectRequest(request_id="neg-v", text_prompt="violin"))
    assert sp_violin.interpretation is not None
    assert sp_violin.interpretation.match_status == IntentMatchStatus.UNSUPPORTED_SUBJECT

    sp_giraffe = resolve_request_interpretation(ArchitectRequest(request_id="neg-g", text_prompt="giraffe"))
    assert sp_giraffe.interpretation is not None
    assert sp_giraffe.interpretation.match_status == IntentMatchStatus.ORGANIC_TEXT_REQUIRES_MEDIA

    for mot_p in ("clockwork walking robot", "wind-up walking robot with moving gears"):
        sp_mot = resolve_request_interpretation(ArchitectRequest(request_id="neg-m", text_prompt=mot_p))
        assert sp_mot.interpretation is not None
        assert sp_mot.interpretation.match_status == IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED


def test_f03_large_castle_bundle_verify_deduplication_and_tamper_rejection() -> None:
    req, res = _build_offline("medieval castle with arched gate", "test-f03-castle")
    assert res.terminal_status == TerminalStatus.SUCCEEDED
    assert res.certificate_json is not None
    assert len(res.certificate_json.get("placed_parts", [])) >= 200

    zip_bytes = pack_result_to_mixer_zip_bytes("castle", req, res)
    t0 = time.perf_counter()
    passed, summary = verify_and_unpack_mixer_zip_bytes(zip_bytes)
    dt_s = time.perf_counter() - t0
    assert passed is True, summary.get("reasons")
    assert summary.get("verification_level") == "COMPLETE_V3_1_BUNDLE"
    castle_ceiling_s = 30.0 if os.environ.get("GITHUB_ACTIONS") == "true" else 15.0
    assert dt_s < castle_ceiling_s, (
        f"Expected 270+-piece castle bundle verify < {castle_ceiling_s:.0f}s, took {dt_s:.2f}s"
    )

    # Tamper with embedded .mpd inside .mixer.zip and ensure fail-closed rejection
    tampered_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zin, zipfile.ZipFile(tampered_buf, "w") as zout:
        for nm in zin.namelist():
            data = zin.read(nm)
            if nm.endswith(".mpd"):
                data = data + b"\n0 TAMPERED_COMMENT\n"
            zout.writestr(nm, data)
    ok_bad, sum_bad = verify_and_unpack_mixer_zip_bytes(tampered_buf.getvalue())
    assert ok_bad is False
    assert any("SHA256" in r or "REVISION" in r for r in sum_bad.get("reasons", []))


@pytest.mark.parametrize(
    "prompt,expected_macro",
    [
        ("mars explorer rover", "mars_explorer_rover"),
        ("red sports car", "roadster_sports_car"),
        ("blue convertible roadster", "roadster_sports_car"),
        ("yellow pickup truck", "utility_pickup_truck"),
        ("red transit city bus", "transit_city_bus"),
        ("armored sentinel mech", "armored_sentinel_mech"),
        ("humanoid service robot", "humanoid_android_robot"),
        ("wheeled delivery droid", "wheeled_rover_droid"),
        ("four-legged spider robot", "quadruped_walker_bot"),
        ("aircraft hangar", "arched_aircraft_hangar"),
        ("whitewashed gable cottage", "gable_cottage"),
        ("domed planetarium observatory", "domed_observatory_temple"),
        ("wooden dining chair", "high_back_chair"),
        ("oak dining table", "trestle_table_desk"),
        ("tall wooden bookshelf", "tiered_bookshelf_cabinet"),
        ("modern living room sofa", "upholstered_sofa_bench"),
        ("four-poster canopy bed", "headboard_bed_frame"),
        ("ceramic teapot", "sculpted_teapot_vessel"),
        ("pirate treasure chest", "banded_treasure_chest"),
        ("wooden grandfather clock", "tall_grandfather_clock"),
        ("black grand piano", "grand_keyboard_piano"),
        ("brass table lamp", "table_lantern_lamp"),
    ],
)
def test_f04_f05_f06_multi_domain_open_catalog_synthesis_and_sculpting(
    prompt: str, expected_macro: str
) -> None:
    _req, res = _build_offline(prompt, f"test-md-{expected_macro}")
    assert res.terminal_status == TerminalStatus.SUCCEEDED, (prompt, res.stopping_reason)
    assert res.intent_interpretation is not None
    assert res.intent_interpretation.executed_target_id == expected_macro
    assert res.mpd_text is not None

    drep = verify_delivered_mpd_dat_and_joints(res.mpd_text, enforce_single_clutch_component=True)
    assert drep.passed, (prompt, drep.reasons)
    assert drep.clutch_component_count == 1
    assert drep.max_joint_gap_ldu <= 0.5

    telem = extract_silhouette_and_catalog_telemetry(
        res.mpd_text, inventory_mode="OPEN_CATALOG", prompt=prompt
    )
    assert telem["open_catalog_blockiness_flagged"] is False, (prompt, telem)
    assert telem["rectangular_box_fraction"] <= 0.78, (prompt, telem["rectangular_box_fraction"])


def test_f07_monoplane_aircraft_bilateral_symmetry_and_clean_accent_colors() -> None:
    for prompt, min_sym in (
        ("commercial passenger airliner", 0.95),
        ("supersonic delta jet", 0.90),
    ):
        _req, res = _build_offline(prompt, "test-f07-sym")
        assert res.terminal_status == TerminalStatus.SUCCEEDED
        assert res.mpd_text is not None
        telem = extract_silhouette_and_catalog_telemetry(
            res.mpd_text, inventory_mode="OPEN_CATALOG", prompt=prompt
        )
        assert telem["bilateral_symmetry_iou_3d_xy"] >= min_sym, (prompt, telem["bilateral_symmetry_iou_3d_xy"])
        assert res.certificate_json is not None
        placed_colors = {int(p.get("color_id", 15)) for p in res.certificate_json.get("placed_parts", [])}
        assert not (placed_colors & {12, 77, 84}), f"Unexpected salmon/pink boundary colors in {prompt}: {placed_colors}"


def test_followup1_quadruped_walker_studio_interactive_calibrated_budget() -> None:
    """
    Follow-Up 1 (`RB2-07`): `"crimson crab walker robot"` must converge on iteration 1 (`1` candidate)
    under Studio UI's exact `EXTENDED_2` settings (`scale_preset="CALIBRATED"`, `TABLE_FRICTION_ONLY`,
    `max_refinement_iterations=2`, `max_kernel_realizations=3`) with upright `3957b.dat` antenna seated.
    """
    req = ArchitectRequest(
        request_id="test-fu1-crab-walker",
        text_prompt="crimson crab walker robot",
        scale_preset="CALIBRATED",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_wall_clock_s=90.0, max_refinement_iterations=2, max_kernel_realizations=3),
    )
    res = execute_architect_pipeline(JobExecutionContext(request=req, job_id="job-fu1-crab"))
    assert res.terminal_status == TerminalStatus.SUCCEEDED, res.stopping_reason
    assert res.candidates_evaluated == 1
    assert res.refinement_iterations_used == 1
    assert res.mpd_text is not None and "3957b.dat" in res.mpd_text.lower()
    drep = verify_delivered_mpd_dat_and_joints(res.mpd_text, enforce_single_clutch_component=True)
    assert drep.passed and drep.clutch_component_count == 1 and drep.max_joint_gap_ldu <= 0.5


def test_followup2_wheeled_vehicles_attach_lateral_snot_circular_tires_and_hubcaps() -> None:
    """
    Follow-Up 2 (`AU2-01..08`): Wheeled automobiles, pickup trucks, transit buses, and rovers attach
    symmetric left/right pairs of lateral SNOT bricks (`11211.dat`) with vertical circular tires
    (`4032a.dat` or `3941.dat`) and circular hubcaps (`14769.dat`) at `0.0 LDU` joint gap and `1`
    mechanical clutch component under both `ATTRIBUTION_ONLY_CATALOG` and `FULL_COMPILED_CATALOG`.
    """
    for lic_pol in (
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    ):
        for prompt, min_hubcaps in (
            ("blue aerodynamic supercar", 4),
            ("red flatbed pickup truck", 4),
            ("yellow school bus", 4),
            ("silver all-terrain rover", 4),
        ):
            req = ArchitectRequest(
                request_id=f"test-fu2-{prompt.split()[0]}",
                text_prompt=prompt,
                scale_preset="CALIBRATED",
                foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
                catalog_license_policy=lic_pol,
                locality_policy=LocalityPolicy.OFFLINE,
            )
            res = execute_architect_pipeline(JobExecutionContext(request=req, job_id=f"job-fu2-{prompt.split()[0]}"))
            assert res.terminal_status == TerminalStatus.SUCCEEDED, (prompt, lic_pol, res.stopping_reason)
            assert res.mpd_text is not None
            low_mpd = res.mpd_text.lower()
            hub_cnt = low_mpd.count("14769.dat")
            assert low_mpd.count("11211.dat") >= min_hubcaps, f"Expected >={min_hubcaps} SNOT axles on {prompt} ({lic_pol})"
            assert hub_cnt >= min_hubcaps and hub_cnt % 2 == 0, f"Expected symmetric >={min_hubcaps} hubcaps on {prompt} ({lic_pol}), got {hub_cnt}"
            assert ("4032a.dat" in low_mpd) or ("3941.dat" in low_mpd), f"Expected round tire mold on {prompt} ({lic_pol})"
            drep = verify_delivered_mpd_dat_and_joints(
                res.mpd_text, require_full_dat_coverage=True, enforce_single_clutch_component=True
            )
            assert drep.passed and drep.clutch_component_count == 1 and drep.max_joint_gap_ldu <= 0.5

