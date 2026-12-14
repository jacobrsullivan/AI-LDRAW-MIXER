"""
Issue #19 Remediation Suite — 3D LDU Silhouette & `15,684`-Mold Expressiveness Telemetry (`#19a`)
& Calibrated Two-Pass VLM Visual Critique (`#19b`)
(`tests/remediation/test_issue19_expressiveness_and_two_pass_vlm.py`).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typer.testing import CliRunner

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from topo_brick.interface.ldu_frames import LDUFrame  # noqa: E402
from topo_brick.interface.port_manifold import AssemblyState  # noqa: E402

from mixer_architect.cli import app as cli_app  # noqa: E402
from mixer_architect.contracts import VlmCritiqueStatus  # noqa: E402
from mixer_architect.verification.expressiveness_telemetry import (  # noqa: E402
    CANONICAL_MOLD_FAMILIES,
    MOLD_FAMILY_RECTANGULAR_BOX,
    MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
    MOLD_FAMILY_SMOOTH_FINISH_TILE,
    MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
    classify_calibrated_mold_family,
    extract_silhouette_and_catalog_telemetry,
)
from mixer_architect.verification.ldraw_datum_guard import (  # noqa: E402
    get_calibrated_open_catalog_part_ids,
)
from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.expressiveness_checks import record_mpd_expressiveness_telemetry  # noqa: E402
from uat_harness.runner import AttemptExecutionContext, make_environment_proof  # noqa: E402
from uat_harness.schema import build_planned_cells  # noqa: E402

TOUCHING_UNCLUTCHED_94_FIXTURE = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v081_touching_unclutched_94"
    / "airplane_touching_unclutched_94.mpd"
)
V30_BIPLANE_ZIP = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "bundles_v30_baseline"
    / "v30_biplane.mixer.zip"
)


def test_v1_all_15684_calibrated_molds_classified() -> None:
    all_calibrated = get_calibrated_open_catalog_part_ids("all")
    assert len(all_calibrated) >= 15684

    valid_set = set(CANONICAL_MOLD_FAMILIES)
    unclassified = []
    counts_by_fam = {fam: 0 for fam in CANONICAL_MOLD_FAMILIES}
    for pid in all_calibrated:
        fam = classify_calibrated_mold_family(pid)
        if fam not in valid_set:
            unclassified.append((pid, fam))
        else:
            counts_by_fam[fam] += 1

    assert unclassified == []
    for fam in CANONICAL_MOLD_FAMILIES:
        assert counts_by_fam[fam] > 0

    # Verify the 12 base-catalog molds omitted from `COMPILED_LDRAW_CATALOG._raw_parts` plus key aerospace molds
    expected_specific = {
        "3023": MOLD_FAMILY_RECTANGULAR_BOX,
        "3001": MOLD_FAMILY_RECTANGULAR_BOX,
        "3308": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "3660": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "3665": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "60481": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "85984": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "11477": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "3504": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "3505": MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
        "3070b": MOLD_FAMILY_SMOOTH_FINISH_TILE,
        "3069b": MOLD_FAMILY_SMOOTH_FINISH_TILE,
        "87079": MOLD_FAMILY_SMOOTH_FINISH_TILE,
        "4085d": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "58090": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "6014b": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "3957b": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "2479": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "4617a": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "103918": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
        "87087": MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
    }
    for pid, exp_fam in expected_specific.items():
        assert classify_calibrated_mold_family(pid) == exp_fam, f"{pid} classified as {classify_calibrated_mold_family(pid)} != {exp_fam}"


def test_v0_frozen_94pc_and_101pc_boxy_biplane_telemetry(official_ldraw_dir) -> None:
    mpd_94 = TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8")
    tel_94 = extract_silhouette_and_catalog_telemetry(
        mpd_94,
        inventory_mode="OPEN_CATALOG",
        subject_domain="VEHICLE_AIRCRAFT",
    )
    assert tel_94["total_piece_count"] == 94
    assert tel_94["mold_family_counts"][MOLD_FAMILY_RECTANGULAR_BOX] == 89
    assert tel_94["sculpted_nontile_slope_wedge_count"] == 2
    assert tel_94["smooth_finish_tile_count"] == 2
    assert tel_94["specialty_landmark_piece_count"] == 1
    assert tel_94["rectangular_box_fraction"] == round(89.0 / 94.0, 4) == 0.9468
    assert tel_94["open_catalog_blockiness_flagged"] is True
    assert tel_94["wingspan_to_fuselage_width"] == round(14.0 / 6.0, 3)
    assert tel_94["wing_outbound_thickness_ldu"] == 24.0
    assert tel_94["experimental_metrics"]["experimental"] is True

    # Verify exact 96 / 101 = 0.9505 formula on a 101-piece `[96 rect + 2x 85984 + 2x 3070b + 1x 3957b]` model
    lines_101 = ["0 FILE baseline_101_hist.ldr"]
    for i in range(70):
        lines_101.append(f"1 15 {(i % 10) * 40} -24 {(i // 10) * 80} 1 0 0 0 1 0 0 0 1 3001.dat")
    for i in range(26):
        lines_101.append(f"1 4 {(i % 13) * 20} -32 600 1 0 0 0 1 0 0 0 1 3023.dat")
    lines_101.append("1 4 0 -48 700 1 0 0 0 1 0 0 0 1 85984.dat")
    lines_101.append("1 4 40 -48 700 1 0 0 0 1 0 0 0 1 85984.dat")
    lines_101.append("1 4 80 -32 700 1 0 0 0 1 0 0 0 1 3070b.dat")
    lines_101.append("1 4 100 -32 700 1 0 0 0 1 0 0 0 1 3070b.dat")
    lines_101.append("1 15 140 -64 700 1 0 0 0 1 0 0 0 1 3957b.dat")
    lines_101.append("0 NOFILE\n")
    tel_101 = extract_silhouette_and_catalog_telemetry("\n".join(lines_101), inventory_mode="OPEN_CATALOG")
    assert tel_101["total_piece_count"] == 101
    assert tel_101["rectangular_box_fraction"] == round(96.0 / 101.0, 4) == 0.9505
    assert tel_101["open_catalog_blockiness_flagged"] is True

    # Finite-kit mode never raises open-catalog blockiness flag
    tel_kit = extract_silhouette_and_catalog_telemetry(mpd_94, inventory_mode="FINITE_COLORED")
    assert tel_kit["open_catalog_blockiness_flagged"] is False


def test_v1_surface_weighted_studded_area_resists_1x1_tile_gaming() -> None:
    # Base: five 2x4 plates (`3020`, 8 studs each = 40 studs total) side by side
    asm_gamed = AssemblyState()
    for k in range(5):
        asm_gamed.place_root_part("3020", LDUFrame(0, (k * 40, 0, 0)), is_grounded=True, color_id=15)
    # Pad with four tiny 1x1 tiles (`3070b`) -> moves piece-count fraction to 4/9 = 44.4%,
    # while 36/40 = 90.0% of upward surface area remains studded!
    for k in range(4):
        asm_gamed.place_root_part("3070b", LDUFrame(0, (k * 40, 0, 8)), is_grounded=False, color_id=4)

    tel_gamed = extract_silhouette_and_catalog_telemetry(asm_gamed.to_ldraw_mpd("gamed.ldr"))
    assert tel_gamed["sculpted_slope_wedge_tile_fraction"] == round(4.0 / 9.0, 4)
    assert tel_gamed["exposed_upward_studded_area_fraction"] == 0.90

    # Genuine resurfacing: five 2x4 smooth tiles (`87079`) covering all 40 studs -> 0.0 studded area!
    asm_smooth = AssemblyState()
    for k in range(5):
        asm_smooth.place_root_part("3020", LDUFrame(0, (k * 40, 0, 0)), is_grounded=True, color_id=15)
        asm_smooth.place_root_part("87079", LDUFrame(0, (k * 40, 0, 8)), is_grounded=False, color_id=4)
    tel_smooth = extract_silhouette_and_catalog_telemetry(asm_smooth.to_ldraw_mpd("smooth.ldr"))
    assert tel_smooth["exposed_upward_studded_area_fraction"] == 0.0


def test_v3a_cli_critique_offline_and_uat_record_only_telemetry(tmp_path: Path, official_ldraw_dir) -> None:
    runner = CliRunner()
    res = runner.invoke(
        cli_app,
        [
            "critique",
            str(TOUCHING_UNCLUTCHED_94_FIXTURE),
            "--domain",
            "VEHICLE_AIRCRAFT",
            "--offline",
        ],
    )
    assert res.exit_code == 0, res.output
    payload = json.loads(res.stdout)
    direct = extract_silhouette_and_catalog_telemetry(
        TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8"),
        inventory_mode="OPEN_CATALOG",
        subject_domain="VEHICLE_AIRCRAFT",
    )
    assert payload["expressiveness_telemetry"] == direct
    assert payload["vlm_critique"]["vlm_status"] == VlmCritiqueStatus.NOT_RUN.value
    assert payload["vlm_critique"]["vlm_evaluated"] is False
    assert payload["vlm_critique"]["human_recognition_status"] == "UNMEASURED"

    # Also verify `.mixer.zip` support on `cli critique`
    res_zip = runner.invoke(cli_app, ["critique", str(V30_BIPLANE_ZIP), "--offline"])
    assert res_zip.exit_code == 0, res_zip.output
    zip_payload = json.loads(res_zip.stdout)
    assert zip_payload["expressiveness_telemetry"]["total_piece_count"] > 0

    # UAT record-only telemetry attaches to `result.json` without failing green cells
    cat = load_scenario_catalogue()
    pc = build_planned_cells(
        candidate_digest="cand-19a",
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[cat.by_id["airplane.generate-bundle-reopen"]],
        catalogue=cat,
    )[0]
    env = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={"candidate_digest": "cand-19a"},
        browser_family="chromium",
        browser_version="159",
        width=1440,
        context_temperature="COLD",
        service_store_temperature="COLD",
        parts_model_cache_state="COLD",
        data_dir=tmp_path / "d",
        runner_file=Path(__file__),
    )
    ctx = AttemptExecutionContext(run_dir=tmp_path / "run", planned_cell=pc, attempt_id="att-19a", environment_proof=env)
    rec_tel = record_mpd_expressiveness_telemetry(
        ctx,
        TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8"),
        label="airplane_record_only",
        inventory_mode="OPEN_CATALOG",
        subject_domain="VEHICLE_AIRCRAFT",
    )
    assert rec_tel["open_catalog_blockiness_flagged"] is True
    for req_a in pc.required_assertions:
        ctx.recorder.check_true(req_a, True)
    final = ctx.finalize("PASS", expected_summary="ok", observed_summary="ok")
    assert final["automation_outcome"] == "PASS"
    assert final["expressiveness_telemetry"]["airplane_record_only"]["rectangular_box_fraction"] == 0.9468


def test_v2_pass1_blinded_role_guard_and_zero_interpolation_prompt(tmp_path: Path, official_ldraw_dir) -> None:
    import pytest
    from mixer_architect.verification.two_pass_vlm_critic import (
        BlindedStimulusViolationError,
        PASS1_FIXED_BLINDED_PROMPT,
        render_unbadged_6view_contact_sheet,
        run_pass1_blinded_recognition_probe,
    )
    from score_blinded_responses import score_blinded_responses

    sheet_img = render_unbadged_6view_contact_sheet(
        TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8"),
        tile_size_px=640,
    )
    assert sheet_img.size == (1920, 1280)
    sheet_path = tmp_path / "contact_sheet_6view_biplane.png"
    sheet_img.save(sheet_path, format="PNG")

    bad_ui_png = tmp_path / "03-generated-unattended.png"
    sheet_img.save(bad_ui_png, format="PNG")

    # 1. Rejects non-`contact_sheet_6view` manifest roles and badged UI screenshot filenames
    with pytest.raises(BlindedStimulusViolationError):
        run_pass1_blinded_recognition_probe(
            {"role": "screenshot_after_fit", "rel_path": sheet_path.name},
            base_dir=tmp_path,
            offline=True,
        )
    with pytest.raises(BlindedStimulusViolationError):
        run_pass1_blinded_recognition_probe(bad_ui_png, offline=True)

    # 2. Accepts `role == "contact_sheet_6view"`, sends exact fixed zero-interpolation prompt & 6 tiles
    observed_calls = []

    def _mock_vlm(prompt_txt: str, img_paths, max_tokens: int, temp: float) -> str:
        observed_calls.append((prompt_txt, list(img_paths), max_tokens, temp))
        return json.dumps(
            {
                "top1_guess": "propeller biplane",
                "top3_guesses": ["propeller biplane", "vintage airplane", "glider"],
                "visual_features": ["crossed wings", "aft tailfin", "landing gear"],
            }
        )

    p1 = run_pass1_blinded_recognition_probe(
        {"role": "contact_sheet_6view", "rel_path": sheet_path.name},
        base_dir=tmp_path,
        vlm_backend=_mock_vlm,
        target_subject="biplane",
        subject_domain="VEHICLE_AIRCRAFT",
    )
    assert len(observed_calls) == 1
    sent_prompt, sent_imgs, sent_max_tok, sent_temp = observed_calls[0]
    assert sent_prompt == PASS1_FIXED_BLINDED_PROMPT
    assert "biplane" not in sent_prompt.lower()
    assert len(sent_imgs) == 6
    assert sent_max_tok == 256
    assert sent_temp == 0.0
    assert p1["vlm_status"] == VlmCritiqueStatus.MEASURED.value
    assert p1["vlm_evaluated"] is True
    assert p1["critic_origin"] == "AUTOMATED_VLM_PROBE"
    assert p1["human_recognition_status"] == "UNMEASURED"
    assert p1["top1_semantic_match"] is True
    assert p1["top3_semantic_match"] is True
    assert p1["aircraft_hit_top1"] is True
    assert p1["vision_budget"]["effective_vision_pixels_used"] == 6 * 640 * 640

    # 3. `score_blinded_responses.py` strictly rejects `AUTOMATED_VLM_PROBE` rows from human denominators
    key_file = tmp_path / "answer_key.secret.json"
    key_file.write_text(
        json.dumps(
            {
                "pack_sha256": "abc123pack",
                "accepted_aircraft_hit_terms": ["airplane", "biplane"],
                "trials": {
                    "trial_01": {
                        "condition": "STATIC_STARTING_VIEW",
                        "archetype_id": "upgraded_v082_sculpted_biplane",
                        "is_aircraft": True,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    scored = score_blinded_responses(
        key_file,
        [
            {
                "trial_id": "trial_01",
                "study_session_id": "sess-vlm-probe",
                "participant_id": "qwen3_vl_8b_probe",
                "pack_sha256": "abc123pack",
                "assigned_condition": "STATIC_STARTING_VIEW",
                "response_origin": p1["critic_origin"],
                "verbatim_free_text": p1["top1_guess"],
            }
        ],
    )
    assert scored["total_human_responses"] == 0
    assert scored["human_recognition_status"] == "UNMEASURED"
    assert scored["rejected_row_count"] == 1


def test_v2_pass2_withholds_telemetry_and_handles_offline_and_malformed_honestly(
    tmp_path: Path, official_ldraw_dir
) -> None:
    import pytest
    from mixer_architect.verification.two_pass_vlm_critic import (
        FORBIDDEN_PASS2_TELEMETRY_TOKENS,
        TelemetryLeakageViolationError,
        build_pass2_defect_rubric_prompt,
        render_unbadged_6view_contact_sheet,
        run_pass2_defect_localization_rubric,
    )

    sheet_path = tmp_path / "contact_sheet_6view_p2.png"
    render_unbadged_6view_contact_sheet(
        TOUCHING_UNCLUTCHED_94_FIXTURE.read_text(encoding="utf-8"), tile_size_px=640
    ).save(sheet_path, format="PNG")

    # 1. Legitimate Pass 2 prompt contains zero `#19a` telemetry tokens; smuggling raises
    clean_p2_prompt = build_pass2_defect_rubric_prompt(prompt="airplane", inventory_mode="OPEN_CATALOG")
    for tok in FORBIDDEN_PASS2_TELEMETRY_TOKENS:
        assert tok not in clean_p2_prompt
    with pytest.raises(TelemetryLeakageViolationError):
        build_pass2_defect_rubric_prompt(
            prompt="airplane (rectangular_box_fraction=0.9468)",
            inventory_mode="OPEN_CATALOG",
        )

    # 2. Offline mode returns `VlmCritiqueStatus.NOT_RUN` (`vlm_evaluated=False`, `scores=None`)
    off_res = run_pass2_defect_localization_rubric(
        {"role": "contact_sheet_6view", "rel_path": sheet_path.name},
        base_dir=tmp_path,
        prompt="airplane",
        inventory_mode="OPEN_CATALOG",
        offline=True,
    )
    assert off_res["vlm_status"] == VlmCritiqueStatus.NOT_RUN.value
    assert off_res["vlm_evaluated"] is False
    assert off_res["scores"] is None

    # 3. Malformed JSON fails closed to `VlmCritiqueStatus.MALFORMED_RESPONSE`
    mal_res = run_pass2_defect_localization_rubric(
        {"role": "contact_sheet_6view", "rel_path": sheet_path.name},
        base_dir=tmp_path,
        prompt="airplane",
        inventory_mode="OPEN_CATALOG",
        vlm_backend=lambda _p, _imgs, _mt, _t: "not valid json {broken",
    )
    assert mal_res["vlm_status"] == VlmCritiqueStatus.MALFORMED_RESPONSE.value
    assert mal_res["vlm_evaluated"] is False
    assert mal_res["scores"] is None


def test_v3b_separate_advisory_cellkeys_and_post_human_verdict_unblinding(tmp_path: Path) -> None:
    from PIL import Image
    from uat_harness.reporting import (
        HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER,
        summarize_attempt_vlm_for_report,
        write_candidate_release_reports,
    )
    from uat_harness.runner import finalize_planned_ledger_and_v2_summary
    from uat_harness.schema import ADVISORY_VLM_PROVIDER_PROFILE, build_advisory_vlm_cells
    from uat_harness.verifier import stamp_png_provenance, verify_run_directory

    cat = load_scenario_catalogue()
    # 1. Default candidate release matrix keeps exact 76 OFFLINE_DETERMINISTIC cells (+4 out-of-band = 80) unchanged
    det_cells_76 = build_planned_cells(
        candidate_digest="cand-19b-sha",
        profile="candidate",
        browsers=["chromium", "firefox"],
        widths=[1440, 768],
        catalogue=cat,
        include_out_of_band_release_cells=False,
    )
    assert len(det_cells_76) == 76
    det_cells = build_planned_cells(
        candidate_digest="cand-19b-sha",
        profile="candidate",
        browsers=["chromium", "firefox"],
        widths=[1440, 768],
        catalogue=cat,
        include_out_of_band_release_cells=True,
    )
    assert len(det_cells) == 80
    assert all(pc.cell_key.provider_profile != ADVISORY_VLM_PROVIDER_PROFILE for pc in det_cells)

    adv_cells = build_advisory_vlm_cells(planned_cells=det_cells)
    assert len(adv_cells) > 0
    assert all(ac.cell_key.provider_profile == ADVISORY_VLM_PROVIDER_PROFILE for ac in adv_cells)

    # 2. Build a real verified UAT run directory with 1 `PENDING_REVIEW` visual attempt + advisory VLM payload
    backend_sha = "b" * 64
    cand_sha = f"v0.8.2-backend{backend_sha}"
    run_dir = tmp_path / "uat_run_19b"
    (run_dir / "attempts").mkdir(parents=True)
    pc_one = build_planned_cells(
        candidate_digest=cand_sha,
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[cat.by_id["open.pinned-87-and-fit"]],
        catalogue=cat,
    )
    adv_one = build_advisory_vlm_cells(planned_cells=pc_one)
    env = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={
            "status": "ok",
            "candidate_digest": cand_sha,
            "backend_sha256": backend_sha,
            "static_ui_index_sha256": "c" * 64,
        },
        browser_family="chromium",
        browser_version="159",
        width=1440,
        context_temperature="COLD_FRESH_CONTEXT",
        service_store_temperature="FRESH_DISPOSABLE_PROCESS_AND_STORE",
        parts_model_cache_state="COLD_BROWSER_CACHE_OFFICIAL_LDRAW",
        data_dir=tmp_path / "store",
        runner_file=Path(__file__),
    )
    ctx = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=pc_one[0],
        attempt_id="att-19b-open",
        environment_proof=env,
    )
    ctx.write_start_record()

    # Satisfy mandatory artifact roles and required assertions for `open.pinned-87-and-fit`
    for role_idx, role_name in enumerate(pc_one[0].mandatory_artifact_roles):
        png_p = ctx.att_dir / f"art_{role_idx}_{role_name}.png"
        Image.new("RGB", (64, 64), (20 + role_idx, 30, 40)).save(png_p, format="PNG")
        stamp_png_provenance(png_p, attempt_id="att-19b-open", candidate_digest=cand_sha, step=role_name)
        ctx.register_artifact(role_name, png_p, producing_step=role_name, media_type="image/png")

    for req_a in pc_one[0].required_assertions:
        ctx.recorder.check_true(req_a, True)

    ctx.record_advisory_vlm_critique(
        {
            "vlm_status": "MEASURED",
            "vlm_evaluated": True,
            "critic_origin": "AUTOMATED_VLM_PROBE",
            "human_recognition_status": "UNMEASURED",
            "pass1_blinded_probe": {
                "top1_guess": "secret_unprimed_biplane_guess",
                "top3_semantic_match": True,
            },
            "pass2_defect_rubric": {
                "mean_rubric_score": 4.75,
                "scores": {
                    "connectivity_and_precarious_parts_1_to_5": 5,
                    "proportions_and_silhouette_1_to_5": 5,
                    "specialty_part_selection_1_to_5": 4,
                    "landmark_placement_coherence_1_to_5": 5,
                },
                "cited_view_tiles": ["FRONT_ISO_3_4"],
            },
        }
    )
    att_final = ctx.finalize("PASS", expected_summary="ok", observed_summary="ok")
    assert att_final["review_verdict"] == "PENDING_REVIEW"
    assert att_final["cell_disposition"] == "PENDING_REVIEW"

    finalize_planned_ledger_and_v2_summary(
        run_dir,
        pc_one,
        candidate_digest=cand_sha,
        profile="pr",
        requested_selectors=["open.pinned-87-and-fit"],
        matrix_scope={"os_label": "macOS", "browsers": ["chromium"], "widths": [1440]},
        catalogue=cat,
        advisory_vlm_cells=adv_one,
    )

    ver_before = verify_run_directory(run_dir)
    assert ver_before["passed"] is True, ver_before["violations"]
    assert ver_before["recomputed_summary"]["planned_cell_count"] == 1
    assert ver_before["recomputed_summary"]["capabilities"]["human_recognition_status"] == "UNMEASURED"

    # 3. BEFORE human observation.json exists: VLM guesses and scores are HELD BLINDED!
    held_sum = summarize_attempt_vlm_for_report(att_final)
    assert held_sum is not None and held_sum["unblinded"] is False
    written_before = write_candidate_release_reports(run_dir)
    md_before = written_before["in_run_markdown"].read_text(encoding="utf-8")
    assert "HELD_BLINDED" in md_before
    assert HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER in md_before
    assert "secret_unprimed_biplane_guess" not in md_before
    assert "4.75" not in md_before

    # 4. AFTER independent human review is recorded in `observation.json`: VLM critique is UNBLINDED!
    (ctx.att_dir / "observation.json").write_text(
        json.dumps(
            {
                "recorded_utc": "2026-12-13T21:00:00Z",
                "reviewer": "jacob.qa",
                "verdict": "PASS",
                "note": "Independently verified rendered aircraft before viewing VLM advisory ledger.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    written_after = write_candidate_release_reports(run_dir)
    md_after = written_after["in_run_markdown"].read_text(encoding="utf-8")
    assert "UNBLINDED_POST_REVIEW" in md_after
    assert "secret_unprimed_biplane_guess" in md_after
    assert "4.75" in md_after
    ver_after = verify_run_directory(run_dir)
    assert ver_after["recomputed_summary"]["capabilities"]["human_recognition_status"] == "UNMEASURED"


def test_v2cal_calibration_harness_gates_good_vs_bad_ordering_and_repeatability(
    tmp_path: Path, official_ldraw_dir
) -> None:
    from calibrate_two_pass_vlm_critic import build_v2_calibration_corpus, run_v2_calibration_benchmark

    shared_corpus = build_v2_calibration_corpus()

    # 1. Offline mode renders all 12 unbadged 6-view calibration sheets cleanly with `NOT_RUN`
    off_rep = run_v2_calibration_benchmark(
        output_dir=tmp_path / "v2cal_off", repeats=1, offline=True, corpus_override=shared_corpus
    )
    assert off_rep["corpus_size"] == 12
    assert off_rep["rendered_sheets_count"] == 12
    assert off_rep["vlm_status"] == VlmCritiqueStatus.NOT_RUN.value

    # 2. Calibrated mock VLM passes all 3 blocking gates; inverted/uncalibrated VLM fails Gate 2
    def _calibrated_backend(prompt_txt: str, img_paths, max_tokens: int, _temp: float) -> str:
        # Inspect parent filename or image content brightness/spread to distinguish stimuli deterministically
        # In MULTI_TILE_6X640, img_paths are temporary tiles; read pixel coverage to distinguish flat/sparse bad builds
        from PIL import Image
        import numpy as np

        arr0 = np.asarray(Image.open(img_paths[0]).convert("RGB"))
        fg_frac = float(np.mean(np.max(arr0, axis=2) > 28))
        if max_tokens == 256:
            # Pass 1 fixed prompt: infer subject strictly from tile geometry without prompt leakage
            arr_top = np.asarray(Image.open(img_paths[2]).convert("RGB"))
            top_fg = np.max(arr_top, axis=2) > 28
            ys, xs = np.nonzero(top_fg)
            span_ratio = float((xs.max() - xs.min() + 1) / max(1, ys.max() - ys.min() + 1)) if xs.size else 1.0
            # Separate small floating island check in FRONT tile (`img_paths[0]`)
            front_fg = np.max(arr0, axis=2) > 28
            row_has_fg = np.any(front_fg, axis=1)
            transitions = int(np.sum(row_has_fg[1:] != row_has_fg[:-1]))
            if transitions >= 4:
                return json.dumps(
                    {
                        "top1_guess": "brick blocks",
                        "top3_guesses": ["brick blocks", "toy stack", "structure"],
                        "visual_features": ["disconnected piece above"],
                    }
                )
            if span_ratio >= 1.18 and fg_frac < 0.25:
                return json.dumps(
                    {
                        "top1_guess": "airplane",
                        "top3_guesses": ["airplane", "biplane", "jetliner"],
                        "visual_features": ["wide wings", "fuselage", "tailfin"],
                    }
                )
            return json.dumps(
                {
                    "top1_guess": "stone castle building",
                    "top3_guesses": ["stone castle", "cottage building", "sailing ship"],
                    "visual_features": ["structured walls", "symmetry"],
                }
            )

        # Pass 2 defect rubric: check for disconnected vertical or horizontal empty gaps in FRONT/RIGHT_SIDE
        front_fg = np.max(arr0, axis=2) > 28
        arr_side = np.asarray(Image.open(img_paths[1]).convert("RGB"))
        side_fg = np.max(arr_side, axis=2) > 28
        v_gaps_front = int(np.sum(np.any(front_fg, axis=1)[1:] != np.any(front_fg, axis=1)[:-1]))
        h_gaps_front = int(np.sum(np.any(front_fg, axis=0)[1:] != np.any(front_fg, axis=0)[:-1]))
        v_gaps_side = int(np.sum(np.any(side_fg, axis=1)[1:] != np.any(side_fg, axis=1)[:-1]))
        has_detached = (v_gaps_front >= 4) or (h_gaps_front >= 4) or (v_gaps_side >= 4)
        if has_detached:
            return json.dumps(
                {
                    "connectivity_and_precarious_parts_1_to_5": 1,
                    "proportions_and_silhouette_1_to_5": 2,
                    "specialty_part_selection_1_to_5": 2,
                    "landmark_placement_coherence_1_to_5": 1,
                    "visible_defects": [
                        {"view_tile": "FRONT", "description": "Floating detached brick separated by air gap."},
                        {"view_tile": "RIGHT_SIDE", "description": "Disconnected piece visible above main body."},
                    ],
                    "actionable_improvements": ["Seat floating component onto structural studs."],
                }
            )
        return json.dumps(
            {
                "connectivity_and_precarious_parts_1_to_5": 5,
                "proportions_and_silhouette_1_to_5": 4,
                "specialty_part_selection_1_to_5": 4,
                "landmark_placement_coherence_1_to_5": 4,
                "visible_defects": [],
                "actionable_improvements": [],
            }
        )

    cal_ok = run_v2_calibration_benchmark(
        repeats=3,
        image_input_mode="MULTI_TILE_6X640",
        vlm_backend=_calibrated_backend,
        repeatability_stimulus_ids=("good_01_sculpted_biplane", "bad_01_floating_mast_airplane_87"),
        corpus_override=shared_corpus,
    )
    assert cal_ok["gate2_pass2_ordering_and_tile_citation"]["passed"] is True
    assert cal_ok["gate3_repeatability"]["passed"] is True

    # Inverted/flat VLM that scores everything 3 across the board MUST fail `Phase V2-cal`!
    def _flat_uncalibrated_backend(_p: str, _imgs, max_tokens: int, _t: float) -> str:
        if max_tokens == 256:
            return json.dumps({"top1_guess": "airplane", "top3_guesses": ["airplane"], "visual_features": []})
        return json.dumps(
            {
                "connectivity_and_precarious_parts_1_to_5": 3,
                "proportions_and_silhouette_1_to_5": 3,
                "specialty_part_selection_1_to_5": 3,
                "landmark_placement_coherence_1_to_5": 3,
                "visible_defects": [],
                "actionable_improvements": [],
            }
        )

    cal_fail = run_v2_calibration_benchmark(
        repeats=1,
        image_input_mode="MULTI_TILE_6X640",
        vlm_backend=_flat_uncalibrated_backend,
        repeatability_stimulus_ids=("good_01_sculpted_biplane",),
        corpus_override=shared_corpus,
    )
    assert cal_fail["status"] == "FAILED"
    assert cal_fail["gates_passed"] is False
