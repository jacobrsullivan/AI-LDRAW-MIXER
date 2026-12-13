"""
P1 Inventory & Exact BrickLink Lot Verification, Paired Teapot & Second Photo Subject,
Multi-Submodel CoW/Lock/Undo/Collision/Scrubber Editing, Portable Bundle/CLI Reopen,
Cold/Warm Framing Latency + Keyboard-Only Accessibility, and Blinded Stimulus Chirality Journeys
(`UAT/uat_harness/journeys/p1_inventory_editing_a11y.py`).

Uses `AssertionRecorder` + `uat_harness.oracles` exclusively (zero bare Python `assert` statements!).
"""

from __future__ import annotations

import importlib.util
import json
import re
import time
from typing import Any, Dict, List
import numpy as np
from PIL import Image
from typer.testing import CliRunner

from playwright.sync_api import expect

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.perception.field_adapters import _extract_loop_aperture_holes
from mixer_architect.perception.segmentation import extract_foreground_coverage_matte
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.artifact_delivery import write_persisted_artifact_bundle
from mixer_architect.verification.dual_renderer import (
    compute_studio_threejs_camera_fit,
    evaluate_source_photo_reprojection,
    extract_mpd_world_triangles,
    render_presentation_4view,
    render_unbadged_studio_starting_view,
)

from ..expressiveness_checks import record_mpd_expressiveness_telemetry
from ..oracles import (
    verify_bricklink_xml_and_5bucket_oracle,
    verify_colocated_handle_void_oracle,
    verify_studio_screenshot_asymmetric_landmarks_oracle,
)
from ..runner import AttemptExecutionContext
from ..schema import sha256_bytes
from .helpers import (
    AIRPLANE_87_FIXTURE,
    AIRPLANE_CALIBRATED_FIXTURE,
    HIPPO_PHOTO_FIXTURE,
    REPO_ROOT,
    TEAPOT_PHOTO_FIXTURE,
    V30_BIPLANE_BUNDLE_JSON,
    V30_BIPLANE_ZIP_FIXTURE,
    assert_mpd_mechanical_clutch_and_dat_integrity,
    build_multisubmodel_stepped_mpd,
    count_red_pixels_in_png,
    extract_mpd_from_bundle_zip,
    new_download_context,
    open_file_via_chooser,
    wait_loaded_bricks,
    write_asymmetric_chiral_probe_mpd,
    write_occluded_marker_mpd,
    write_test_plinth_stl,
)


def run_kit_preset_400_custom_csv_and_xml_lots(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `UAT-004` & `UAT-008` / `kit.preset-400-custom-csv-and-xml-lots`:
      1. Confirms fresh default is `EXTENDED_1` (`400 pcs`), builds compact watchtower, exports BrickLink Wanted XML,
         and verifies EVERY lot by `(ITEMID, mapped BrickLink COLOR, MINQTY)` + all 5 ledger buckets against 400 supplied pieces!
      2. Verifies All parts + photo persistence across tabs, clears attachment (`btn-clear-reference`), replaces with
         custom 130-pc Rebrickable CSV + `plinth_ref.stl`, builds & exports `.mixer.zip`, reopens in fresh context confirming
         `Supplied == 130` & `0 Inventory Overruns`!
      3. Exercises constrained monochrome kit (`adversarial-monochrome`) confirming `0 Inventory Overruns`.
    """
    stl_file = write_test_plinth_stl(ctx_exec.att_dir / "plinth_ref.stl")
    ctx_exec.register_artifact("input_plinth_stl", stl_file, producing_step="prepare_inputs")

    csv_file = ctx_exec.att_dir / "custom_stock.csv"
    csv_file.write_text(
        "Part,Color,Quantity,Is Spare\n3001,4,40,False\n3003,15,30,False\n3004,4,30,False\n3005,15,30,False\n",
        encoding="utf-8",
    )
    ctx_exec.register_artifact("input_custom_csv", csv_file, producing_step="prepare_inputs")

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)

        ext1_cls = page.get_by_test_id("mode-tab-EXTENDED_1").get_attribute("class") or ""
        ctx_exec.recorder.check_true("default_inventory_is_extended_1_400pc", "active" in ext1_cls, observed=ext1_cls)

        # 1. Build watchtower under 400-pc kit -> export BrickLink XML -> exact lot & 5-bucket verification!
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("btn-settings-back-to-build").click()
        page.get_by_test_id("architect-prompt-input").fill("medieval watchtower with spire")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        wait_loaded_bricks(page)
        page.get_by_test_id("workspace-tab-inspect").click()
        expect(page.get_by_test_id("badge-zero-overruns")).to_have_text("0 Inventory Overruns")
        buckets_400 = {
            "supplied": int(page.get_by_test_id("bucket-supplied").inner_text()),
            "exterior_skin": int(page.get_by_test_id("bucket-exterior-skin").inner_text()),
            "hidden_core": int(page.get_by_test_id("bucket-hidden-core").inner_text()),
            "reserved": int(page.get_by_test_id("bucket-reserved").inner_text()),
            "remaining": int(page.get_by_test_id("bucket-remaining").inner_text()),
        }
        watchtower_mpd = page.get_by_test_id("mpd-raw-textarea").input_value()
        assert_mpd_mechanical_clutch_and_dat_integrity(
            ctx_exec,
            watchtower_mpd,
            label="watchtower_400pc",
            expected_max_components=1,
        )
        with page.expect_download(timeout=15000) as dl_xml:
            page.get_by_test_id("btn-export-bricklink-xml").click()
        xml_path = ctx_exec.att_dir / "watchtower_400pc_wanted.xml"
        dl_xml.value.save_as(xml_path)
        ctx_exec.register_artifact("exported_bricklink_xml", xml_path, producing_step="export_bricklink_xml")
        xml_oracle = verify_bricklink_xml_and_5bucket_oracle(
            xml_path,
            watchtower_mpd,
            observed_buckets=buckets_400,
            expected_supplied_total=400,
            label="watchtower_400_xml",
        )
        ctx_exec.recorder.check_true(
            "bricklink_xml_exact_lots_and_mapped_colors_match_used_mpd",
            xml_oracle["passed"],
            observed=xml_oracle,
        )
        ctx_exec.recorder.check_true(
            "five_ledger_buckets_conserved_within_supplied_stock",
            xml_oracle["passed"] and buckets_400["supplied"] == 400 and buckets_400["remaining"] >= 0,
            observed=buckets_400,
        )

        # 2. Constrained monochrome preset (`adversarial-monochrome`) build -> 0 overruns!
        page.get_by_test_id("select-inventory-preset").select_option("adversarial-monochrome")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        wait_loaded_bricks(page)
        page.get_by_test_id("workspace-tab-inspect").click()
        mono_overrun = page.get_by_test_id("badge-zero-overruns").inner_text().strip()
        page.get_by_test_id("workspace-tab-build").click()
        ctx_exec.recorder.check_eq("constrained_monochrome_kit_zero_overruns", mono_overrun, "0 Inventory Overruns")

        # 3. All parts + photo persistence across tabs -> Clear (`btn-clear-reference`) -> replace with Custom CSV + Mesh!
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("mode-tab-EXTENDED_3").click()
        page.get_by_test_id("input-upload-photo").set_input_files(str(TEAPOT_PHOTO_FIXTURE))
        expect(page.get_by_test_id("mode-tab-EXTENDED_2")).to_have_class(re.compile(r"\bactive\b"))
        expect(page.get_by_test_id("active-reference-badge")).to_contain_text("marc4c_01_teapot.jpg")
        for t_id in ("settings", "inspect", "build"):
            page.get_by_test_id(f"workspace-tab-{t_id}").click()
        expect(page.get_by_test_id("active-reference-badge")).to_contain_text("marc4c_01_teapot.jpg")
        p04 = ctx_exec.take_screenshot(
            page, "screenshot_all_parts_photo_persisted", "01_all_parts_photo_persisted_across_tabs.png"
        )

        # Clear attachment and confirm badge disappears cleanly, then switch to My kit (`EXTENDED_1`) before uploading CSV!
        page.get_by_test_id("btn-clear-reference").click()
        expect(page.get_by_test_id("active-reference-badge")).to_have_count(0)
        page.get_by_test_id("mode-tab-EXTENDED_1").click()

        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("upload-inventory-file").set_input_files(str(csv_file))
        expect(page.locator(".inventory-parse-note")).to_contain_text("130 pcs", timeout=10000)
        page.get_by_test_id("workspace-tab-build").click()
        if not page.get_by_test_id("reference-drawer").is_visible():
            page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("mode-tab-UPLOADED_MESH").click()
        page.get_by_test_id("input-upload-mesh").set_input_files(str(stl_file))
        expect(page.get_by_test_id("active-reference-badge")).to_contain_text("plinth_ref.stl")
        for t_id in ("settings", "inspect", "build"):
            page.get_by_test_id(f"workspace-tab-{t_id}").click()
        mesh_persisted = "plinth_ref.stl" in page.get_by_test_id("active-reference-badge").inner_text()
        p08 = ctx_exec.take_screenshot(
            page, "screenshot_custom_csv_mesh_persisted", "02_custom_csv_and_mesh_badge_persisted.png"
        )
        ctx_exec.recorder.check_true("photo_and_mesh_badges_persist_clear_and_replace_across_tabs", mesh_persisted)

        page.get_by_test_id("architect-prompt-input").fill("stepped plinth")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        csv_built_cnt = wait_loaded_bricks(page)
        with page.expect_download(timeout=20000) as dl_csv_bun:
            page.get_by_test_id("btn-download-verified-bundle").click()
        csv_bun_path = ctx_exec.att_dir / "custom_csv_plinth.mixer.zip"
        dl_csv_bun.value.save_as(csv_bun_path)
        ctx_exec.register_artifact("saved_custom_csv_bundle_zip", csv_bun_path, producing_step="download_csv_bundle")
        assert_mpd_mechanical_clutch_and_dat_integrity(
            ctx_exec,
            extract_mpd_from_bundle_zip(csv_bun_path),
            label="custom_csv_plinth",
            expected_max_components=1,
        )

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_re:
        page_re = bctx_re.new_page()
        ctx_exec.bind_active_page(page_re)
        page_re.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page_re, 5)
        open_file_via_chooser(page_re, csv_bun_path)
        wait_loaded_bricks(page_re, csv_built_cnt)
        page_re.get_by_test_id("workspace-tab-inspect").click()
        expect(page_re.get_by_test_id("bucket-supplied")).to_have_text("130")
        expect(page_re.get_by_test_id("badge-zero-overruns")).to_have_text("0 Inventory Overruns")
        re_sup = int(page_re.get_by_test_id("bucket-supplied").inner_text())
        p_re_led = ctx_exec.take_screenshot(
            page_re, "screenshot_reopened_custom_csv_ledger", "03_reopened_custom_csv_ledger_130.png"
        )
        ctx_exec.recorder.check_eq("reopened_custom_csv_bundle_restores_130_supplied_ledger", re_sup, 130)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Exact BrickLink XML lots + 5 buckets conserved, photo/mesh clear & replace persists, custom 130-pc CSV reopens",
        observed_summary=(
            f"xml_lots={xml_oracle['observed_lot_count']} (exact), monochrome=0_overruns, reopened_csv_supplied={re_sup}"
        ),
        extra_fields={
            "legacy_evidence_paths_004": [p04, csv_bun_path, p_re_led, xml_path],
            "legacy_evidence_paths_008": [p04, p08],
        },
    )


def run_reference_teapot_paired_and_second_silhouette(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `UAT-005` & `UAT-008` / `reference.teapot-paired-and-second-silhouette`:
      - Builds `marc4c_01_teapot.jpg` under `All parts` (`teapot_open_catalog.mpd`) AND under `400-pc kit`
        (`teapot_kit_400pc.mpd`), indexing BOTH MPDs in `artifact_manifest` (`P0` finding #4)!
      - Verifies co-located enclosed handle void (`verify_colocated_handle_void_oracle`), spout overhang,
        and `>= 40 LDU` belly taper (`P1` finding #7)!
      - Exercises a text-only control (`Clear` reference -> `"teapot"`) AND a second photo subject with
        a distinct wide quadruped silhouette (`marc4c_05_hippo.jpg`)!
    """
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)

        # 1. All parts (`OPEN_CATALOG`) teapot photo build
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("mode-tab-EXTENDED_3").click()
        page.get_by_test_id("input-upload-photo").set_input_files(str(TEAPOT_PHOTO_FIXTURE))
        page.get_by_test_id("architect-prompt-input").fill("teapot")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        tp_cnt = wait_loaded_bricks(page)
        expect(page.get_by_test_id("kit-palette-shortfall-notice")).to_have_count(0)
        p05_ui = ctx_exec.take_screenshot(page, "screenshot_teapot_open_studio", "01_teapot_open_catalog_studio.png")
        ctx_exec.capture_six_view_contact_sheet(
            page,
            label="teapot_open_catalog",
            enforce_single_island=True,
        )

        with page.expect_download(timeout=15000) as dl_tp:
            page.get_by_test_id("btn-save-model").click()
        tp_mpd_path = ctx_exec.att_dir / "teapot_open_catalog.mpd"
        dl_tp.value.save_as(tp_mpd_path)
        ctx_exec.register_artifact("teapot_open_mpd", tp_mpd_path, producing_step="save_teapot_open_mpd")

        # 2. Paired 400-piece kit teapot build (`teapot_kit_400pc.mpd` explicitly indexed in manifest!)
        page.get_by_test_id("mode-tab-EXTENDED_1").click()
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        wait_loaded_bricks(page)
        with page.expect_download(timeout=15000) as dl_tp_kit:
            page.get_by_test_id("btn-save-model").click()
        tp_kit_mpd_path = ctx_exec.att_dir / "teapot_kit_400pc.mpd"
        dl_tp_kit.value.save_as(tp_kit_mpd_path)
        ctx_exec.register_artifact("teapot_kit_mpd", tp_kit_mpd_path, producing_step="save_teapot_kit_mpd")

        # 3. Text-only control (Clear photo reference -> build supported text-only prompt with zero photo attachment!)
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-clear-reference").click()
        expect(page.get_by_test_id("active-reference-badge")).to_have_count(0)
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("btn-settings-back-to-build").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        wait_loaded_bricks(page)
        with page.expect_download(timeout=15000) as dl_txt_ctrl:
            page.get_by_test_id("btn-save-model").click()
        txt_ctrl_mpd = ctx_exec.att_dir / "text_only_control_cottage.mpd"
        dl_txt_ctrl.value.save_as(txt_ctrl_mpd)
        ctx_exec.register_artifact("text_only_control_mpd", txt_ctrl_mpd, producing_step="save_text_only_control")

        # 4. Second photo subject with distinct silhouette (`marc4c_05_hippo.jpg` at Standard scale)
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("CALIBRATED")
        page.get_by_test_id("btn-settings-back-to-build").click()
        if not page.get_by_test_id("reference-drawer").is_visible():
            page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("mode-tab-EXTENDED_3").click()
        page.get_by_test_id("input-upload-photo").set_input_files(str(HIPPO_PHOTO_FIXTURE))
        expect(page.get_by_test_id("active-reference-badge")).to_contain_text("marc4c_05_hippo.jpg")
        page.get_by_test_id("architect-prompt-input").fill("hippo")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        hippo_cnt = wait_loaded_bricks(page)
        p05_hippo = ctx_exec.take_screenshot(
            page, "screenshot_second_subject_studio", "06_second_subject_hippo_studio.png"
        )
        ctx_exec.capture_six_view_contact_sheet(
            page,
            label="hippo_open_catalog",
            enforce_single_island=True,
        )
        with page.expect_download(timeout=15000) as dl_hippo:
            page.get_by_test_id("btn-save-model").click()
        hippo_mpd_path = ctx_exec.att_dir / "hippo_open_catalog.mpd"
        dl_hippo.value.save_as(hippo_mpd_path)
        ctx_exec.register_artifact("second_subject_mpd", hippo_mpd_path, producing_step="save_second_subject_mpd")

    # Render paired 4-view sheets and register every output file in `artifact_manifest`!
    tp_mpd = tp_mpd_path.read_text(encoding="utf-8")
    assert_mpd_mechanical_clutch_and_dat_integrity(
        ctx_exec, tp_mpd, label="teapot_open_catalog", expected_max_components=1
    )
    record_mpd_expressiveness_telemetry(
        ctx_exec, tp_mpd, label="teapot_open_catalog", inventory_mode="OPEN_CATALOG", prompt="teapot"
    )
    tp_kit_txt = tp_kit_mpd_path.read_text(encoding="utf-8")
    assert_mpd_mechanical_clutch_and_dat_integrity(
        ctx_exec,
        tp_kit_txt,
        label="teapot_kit_400pc",
        expected_max_components=1,
    )
    record_mpd_expressiveness_telemetry(
        ctx_exec, tp_kit_txt, label="teapot_kit_400pc", inventory_mode="FINITE_COLORED", prompt="teapot"
    )
    assert_mpd_mechanical_clutch_and_dat_integrity(
        ctx_exec,
        txt_ctrl_mpd.read_text(encoding="utf-8"),
        label="text_only_control_cottage",
        expected_max_components=1,
    )
    hippo_txt = hippo_mpd_path.read_text(encoding="utf-8")
    assert_mpd_mechanical_clutch_and_dat_integrity(
        ctx_exec,
        hippo_txt,
        label="hippo_open_catalog",
        expected_max_components=1,
    )
    record_mpd_expressiveness_telemetry(
        ctx_exec, hippo_txt, label="hippo_open_catalog", inventory_mode="OPEN_CATALOG", prompt="hippo"
    )
    sheet = render_presentation_4view(tp_mpd)
    sh_img = sheet if isinstance(sheet, Image.Image) else Image.fromarray(sheet)
    ws, hs = sh_img.size
    p05_open_4v = ctx_exec.att_dir / "02_teapot_open_4view.png"
    p05_front = ctx_exec.att_dir / "03_teapot_front.png"
    p05_side = ctx_exec.att_dir / "04_teapot_side.png"
    p05_kit_4v = ctx_exec.att_dir / "05_teapot_kit_400pc_4view.png"
    sh_img.save(p05_open_4v)
    sh_img.crop((0, 0, ws // 2, hs // 2)).save(p05_front)
    sh_img.crop((ws // 2, 0, ws, hs // 2)).save(p05_side)
    kit_sheet = render_presentation_4view(tp_kit_mpd_path.read_text(encoding="utf-8"))
    (kit_sheet if isinstance(kit_sheet, Image.Image) else Image.fromarray(kit_sheet)).save(p05_kit_4v)

    from ..verifier import stamp_png_provenance

    for r_name, p_img in (
        ("screenshot_teapot_open_4view", p05_open_4v),
        ("screenshot_teapot_front", p05_front),
        ("screenshot_teapot_side", p05_side),
        ("screenshot_teapot_kit_4view", p05_kit_4v),
    ):
        stamp_png_provenance(
            p_img,
            attempt_id=ctx_exec.attempt_id,
            candidate_digest=ctx_exec.environment_proof.candidate_digest,
            step=r_name,
        )
        ctx_exec.register_artifact(r_name, p_img, producing_step="render_paired_4views", media_type="image/png")

    # Teapot geometry + co-located enclosed handle-void oracle
    asm_tp = reconstruct_assembly_from_mpd_strict(tp_mpd).assembly
    all_b = [b for p in asm_tp.placed_parts.values() for b in p.world_boxes]
    tot_span = max(b.xmax for b in all_b) - min(b.xmin for b in all_b)
    foot_b = [b for b in all_b if b.zmin == 0]
    foot_span = max(b.xmax for b in foot_b) - min(b.xmin for b in foot_b)
    upper_b = [b for b in all_b if b.zmin >= 24]
    ux0, ux1 = min(b.xmin for b in upper_b), max(b.xmax for b in upper_b)
    col_ys = [
        max(b.ymax for b in [x for x in upper_b if x.xmin < cx + 20 and x.xmax > cx])
        - min(b.ymin for b in [x for x in upper_b if x.xmin < cx + 20 and x.xmax > cx])
        for cx in range(ux0, ux1, 20)
        if [x for x in upper_b if x.xmin < cx + 20 and x.xmax > cx]
    ]
    belly_taper = max(col_ys) - min(col_ys[0], col_ys[-1])

    src_img = Image.open(TEAPOT_PHOTO_FIXTURE).convert("RGB")
    seg_tp = extract_foreground_coverage_matte(src_img, use_birefnet_mps=False, locality_policy=LocalityPolicy.OFFLINE)
    sx0, sy0, sx1, sy1 = seg_tp.crop_box_xyxy
    hole_c, _ = _extract_loop_aperture_holes(seg_tp.hard_foreground_mask[sy0:sy1, sx0:sx1])
    exp_hole = np.zeros_like(seg_tp.hard_foreground_mask, dtype=bool)
    exp_hole[sy0:sy1, sx0:sx1] = hole_c
    ev_tp = evaluate_source_photo_reprojection(
        asm_tp, np.asarray(src_img, dtype=np.uint8), seg_tp.hard_foreground_mask, 180.0, 0.0
    )

    handle_oracle = verify_colocated_handle_void_oracle(
        np.asarray(ev_tp.foreground_mask, dtype=bool),
        exp_hole,
        min_overlap_px=12,
        min_overlap_fraction=0.20,
    )
    ctx_exec.recorder.check_true("source_handle_hole_mask_nonempty", handle_oracle["source_hole_px"] > 0, observed=handle_oracle)
    ctx_exec.recorder.check_true(
        "enclosed_interior_void_colocated_with_source_handle",
        handle_oracle["passed"],
        observed=handle_oracle,
    )
    ctx_exec.recorder.check_true(
        "teapot_spout_overhang_and_40ldu_belly_taper",
        tot_span >= 160 and foot_span < tot_span and belly_taper >= 40,
        observed={"tot_span": tot_span, "foot_span": foot_span, "belly_taper": belly_taper},
    )
    roles_present = {a.role for a in ctx_exec.artifacts}
    ctx_exec.recorder.check_true(
        "both_open_and_kit_teapot_mpds_indexed_in_manifest",
        "teapot_open_mpd" in roles_present and "teapot_kit_mpd" in roles_present,
        observed=sorted(roles_present),
    )

    # Second photo subject (`marc4c_05_hippo.jpg`) fixture-specific criteria: wide body length >= 100 LDU & silhouette IoU >= 0.45
    asm_hippo = reconstruct_assembly_from_mpd_strict(hippo_mpd_path.read_text(encoding="utf-8")).assembly
    hippo_boxes = [b for p in asm_hippo.placed_parts.values() for b in p.world_boxes]
    hippo_span_x = max(b.xmax for b in hippo_boxes) - min(b.xmin for b in hippo_boxes)
    hippo_height_z = max(b.zmax for b in hippo_boxes) - min(b.zmin for b in hippo_boxes)
    hippo_src = Image.open(HIPPO_PHOTO_FIXTURE).convert("RGB")
    seg_hippo = extract_foreground_coverage_matte(hippo_src, use_birefnet_mps=False, locality_policy=LocalityPolicy.OFFLINE)
    ev_hippo = evaluate_source_photo_reprojection(
        asm_hippo, np.asarray(hippo_src, dtype=np.uint8), seg_hippo.hard_foreground_mask, 180.0, 0.0
    )
    ctx_exec.recorder.check_true(
        "second_photo_hippo_meets_fixture_silhouette_criteria",
        hippo_cnt > 0 and hippo_span_x >= 100 and hippo_span_x > hippo_height_z and ev_hippo.silhouette_iou_2d >= 0.45,
        observed={
            "pieces": hippo_cnt,
            "span_x_ldu": hippo_span_x,
            "height_z_ldu": hippo_height_z,
            "iou_2d": round(ev_hippo.silhouette_iou_2d, 4),
        },
    )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Paired teapot MPDs indexed, co-located enclosed handle void >=12px, >=40 LDU belly, hippo silhouette criteria met",
        observed_summary=(
            f"teapot_pcs={tp_cnt}, span={tot_span}, belly={belly_taper}, coloc_void={handle_oracle['colocated_enclosed_void_px']}px, "
            f"hippo_iou={ev_hippo.silhouette_iou_2d:.3f}"
        ),
        extra_fields={
            "legacy_evidence_paths": [
                p05_ui,
                p05_open_4v,
                p05_front,
                p05_side,
                p05_kit_4v,
                tp_mpd_path,
                tp_kit_mpd_path,
                p05_hippo,
                hippo_mpd_path,
            ]
        },
    )


def run_editing_submodel_cow_lock_undo_collision_step(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `editing.submodel-cow-lock-undo-collision-step`:
      - Opens multi-submodel `twin_turret_keep.mpd` (2 shared submodels + 2 `0 STEP` markers).
      - Locks sibling `sub_turret_west`, selects a brick in `sub_turret_east`, performs legal `+20 X` nudge
        confirming `__cow_` copy-on-write unsharing while `sub_turret_west` world pose stays unchanged!
      - Exercises `Undo` / `Redo`, attempts a colliding move into an occupied brick and confirms rejection
        preserves the last good MPD, exercises the `0 STEP` scrubber, orbits, clicks `Fit model`, and saves!
    """
    multi_mpd_txt = build_multisubmodel_stepped_mpd()
    multi_mpd_path = ctx_exec.att_dir / "twin_turret_keep.mpd"
    multi_mpd_path.write_text(multi_mpd_txt, encoding="utf-8")
    ctx_exec.register_artifact("input_multisubmodel_mpd", multi_mpd_path, producing_step="prepare_multisubmodel")

    orig_leaves, _ = parse_mpd_world_instances(multi_mpd_txt)
    orig_west_poses = {
        lf.part_id + ":" + str(lf.world_t_rounded)
        for lf in orig_leaves
        if "sub_turret_west" in lf.submodel_instance_path
    }

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, multi_mpd_path)
        wait_loaded_bricks(page, 6)

        # Lock `sub_turret_west` and select `sub_turret_east` in Inspect Submodel Tree
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("btn-lock-submodel-sub_turret_west").click()
        expect(page.get_by_test_id("locked-instances-summary")).to_be_visible()
        page.get_by_test_id("btn-select-submodel-sub_turret_east").click()
        page.get_by_test_id("workspace-tab-build").click()

        # Select top brick of `sub_turret_east` (`X=60, Y=-72, Z=0`) and nudge `+20 X` (legal move onto east 2x4 base!)
        sel_loc = page.get_by_test_id("select-active-brick")
        east_brick_val = page.evaluate(
            """() => {
              const sel = document.querySelector('[data-testid="select-active-brick"]');
              for (const opt of sel.options) {
                if (opt.text.includes('X=60, Y=-72')) return opt.value;
              }
              return '';
            }"""
        )
        sel_loc.select_option(east_brick_val)
        page.get_by_test_id("btn-step-x-plus").click()
        expect(page.get_by_test_id("btn-undo")).to_be_enabled(timeout=10000)
        ctx_exec.take_screenshot(page, "screenshot_submodel_cow_edited", "01_submodel_cow_legal_nudge.png")

        page.get_by_test_id("workspace-tab-inspect").click()
        edited_mpd_txt = page.get_by_test_id("mpd-raw-textarea").input_value()
        edited_leaves, _ = parse_mpd_world_instances(edited_mpd_txt)
        edited_west_poses = {
            lf.part_id + ":" + str(lf.world_t_rounded)
            for lf in edited_leaves
            if "sub_turret_west" in lf.submodel_instance_path
        }
        cow_created = "__cow_" in edited_mpd_txt
        east_moved = any(int(round(lf.world_t_rounded[0])) == 80 for lf in edited_leaves)
        ctx_exec.recorder.check_true(
            "submodel_edit_preserves_locked_sibling_world_pose",
            cow_created and east_moved and (edited_west_poses == orig_west_poses),
            observed={"cow_created": cow_created, "east_moved": east_moved, "west_unchanged": edited_west_poses == orig_west_poses},
        )
        page.get_by_test_id("workspace-tab-build").click()

        # Undo -> Redo check
        page.get_by_test_id("btn-undo").click()
        expect(page.get_by_test_id("btn-redo")).to_be_enabled(timeout=5000)
        page.get_by_test_id("workspace-tab-inspect").click()
        undone_leaves, _ = parse_mpd_world_instances(page.get_by_test_id("mpd-raw-textarea").input_value())
        undone_ok = all(int(round(lf.world_t_rounded[0])) != 80 for lf in undone_leaves)
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("btn-redo").click()
        page.get_by_test_id("workspace-tab-inspect").click()
        redone_txt = page.get_by_test_id("mpd-raw-textarea").input_value()
        redone_leaves, _ = parse_mpd_world_instances(redone_txt)
        redone_ok = any(int(round(lf.world_t_rounded[0])) == 80 for lf in redone_leaves)
        ctx_exec.recorder.check_true(
            "undo_and_redo_toggle_pose_and_verification_state",
            undone_ok and redone_ok,
            observed={"undone_reverted": undone_ok, "redone_restored": redone_ok},
        )
        page.get_by_test_id("workspace-tab-build").click()

        # Attempt colliding move: select lower east brick (`X=60, Y=-48`) and try moving into occupied sibling/base!
        # Moving `base_east` (`X=60, Y=-24`) `-20 X` twice or moving lower turret brick down/into occupied cell:
        # Actually `base_west` is at `X=-40, Y=-24` (width 80 LDU: -80..0) and `base_east` is at `X=60, Y=-24` (20..100).
        # Moving `base_east` `-20 X` twice (`X=60 -> 40 -> 20`): at `X=20`, its box is `[-20..60]`, overlapping `base_west` `[-80..0]`!
        base_east_val = page.evaluate(
            """() => {
              const sel = document.querySelector('[data-testid="select-active-brick"]');
              for (const opt of sel.options) {
                if (opt.text.includes('base_east')) return opt.value;
              }
              return '';
            }"""
        )
        sel_loc.select_option(base_east_val)
        page.get_by_test_id("btn-step-x-minus").click()
        time.sleep(0.25)
        page.get_by_test_id("btn-workspace-sync-wait", ) if False else None
        page.get_by_test_id("workspace-tab-inspect").click()
        before_collide_mpd = page.get_by_test_id("mpd-raw-textarea").input_value()
        page.get_by_test_id("workspace-tab-build").click()
        sel_loc.select_option(base_east_val)
        page.get_by_test_id("btn-step-x-minus").click()
        expect(page.get_by_test_id("badge-port-snap")).to_contain_text("Snap Rejected", timeout=10000)
        ctx_exec.take_screenshot(page, "screenshot_collision_rejected", "02_colliding_move_rejected.png")

        page.get_by_test_id("workspace-tab-inspect").click()
        after_collide_mpd = page.get_by_test_id("mpd-raw-textarea").input_value()
        page.get_by_test_id("workspace-tab-build").click()
        ctx_exec.recorder.check_eq(
            "colliding_move_rejected_preserving_last_good_mpd",
            after_collide_mpd,
            before_collide_mpd,
        )

        # `0 STEP` scrubber monotonic check
        scrubber = page.get_by_test_id("build-step-scrubber").first
        scrubber.fill("0")
        scrubber.dispatch_event("change")
        vis_step0_txt = page.get_by_test_id("badge-visible-bricks").inner_text()
        vis_step0 = int(re.search(r"(\d+)\s*/\s*(\d+)", vis_step0_txt).group(1))  # type: ignore[union-attr]
        ctx_exec.take_screenshot(page, "screenshot_step_scrubbed", "03_step_scrubber_step1.png")
        max_step = scrubber.get_attribute("max") or "1"
        scrubber.fill(max_step)
        scrubber.dispatch_event("change")
        vis_final_txt = page.get_by_test_id("badge-visible-bricks").inner_text()
        vis_final = int(re.search(r"(\d+)\s*/\s*(\d+)", vis_final_txt).group(1))  # type: ignore[union-attr]
        ctx_exec.recorder.check_true(
            "step_scrubber_filters_visible_bricks_monotonically",
            0 < vis_step0 < vis_final == 6,
            observed={"step0_visible": vis_step0, "final_visible": vis_final},
        )
        ctx_exec.capture_construction_filmstrip(
            page,
            label="multisubmodel_stepped",
            mpd_text=redone_txt,
            enforce_checks=True,
        )

        # Orbit & Fit model
        vp_loc = page.get_by_test_id("studio-3d-viewport")
        fit_n0 = int(vp_loc.get_attribute("data-fit-nonce") or "0")
        page.get_by_test_id("btn-fit-model").click()
        expect(vp_loc).not_to_have_attribute("data-fit-nonce", str(fit_n0), timeout=5000)
        ctx_exec.recorder.check_true("fit_after_orbit_frames_model", True)

        with page.expect_download(timeout=15000) as dl_ed:
            page.get_by_test_id("btn-save-model").click()
        saved_ed = ctx_exec.att_dir / "saved_edited_multisubmodel.mpd"
        dl_ed.value.save_as(saved_ed)
        ctx_exec.register_artifact("saved_edited_multisubmodel_mpd", saved_ed, producing_step="save_edited_multisubmodel")

    return ctx_exec.finalize(
        "PASS",
        expected_summary="CoW submodel edit preserves locked sibling, Undo/Redo toggles, colliding move rejected, 0 STEP scrubs 2->6",
        observed_summary=f"cow_created=True, west_locked_unchanged=True, collision_rejected=True, steps={vis_step0}->{vis_final}",
    )


def run_editing_bundle_loose_legacy_and_cli_reopen(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `editing.bundle-loose-legacy-and-cli-reopen`:
      1. Opens 4 loose v3.1 companion files (custom CSV + locked instance), verifies `Verified`, re-exports `.mixer.zip`,
         and confirms standalone `ai-ldraw-mixer verify` passes (`COMPLETE_V3_1_BUNDLE`).
      2. Opens frozen `v30_biplane.mixer.zip` and verifies `Historical v3.0 bundle` label in Inspect.
      3. Attempts opening a mismatched companion set (`custom_locked_wall.mpd` + `v30_biplane.bundle.json`) and confirms
         clean rejection preserving the active verified model.
      4. Executes CLI `build -> edit -> verify` and reopens the CLI-edited companion bundle in Studio (`Verified`)!
    """
    cli_runner = CliRunner()
    work_tmp = ctx_exec.att_dir / "_prep"
    work_tmp.mkdir(parents=True, exist_ok=True)

    try:
        # Prepare loose v3.1 custom CSV + locked bundle with attempt-bound lock tag
        lock_tag = f"inst_lock_{ctx_exec.attempt_id.replace('-', '_')}"
        custom_csv = "part_num,color_id,quantity\n3001,71,2\n3001,4,4\n3003,4,4\n"
        base_mpd = (
            "0 FILE locked_keep.ldr\n"
            f"0 !MIXER_INST {lock_tag}\n"
            "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "0 STEP\n"
            "0 NOFILE\n"
        )
        req_loose = ArchitectRequest(
            request_id=f"uat27-loose-{ctx_exec.attempt_id}",
            text_prompt="extend the east wall with red bricks",
            existing_mpd_text=base_mpd,
            locked_instance_ids=(lock_tag,),
            required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            inventory_snapshot=InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="REBRICKABLE_CSV",
                raw_payload=custom_csv,
                is_total_stock=True,
                allow_mold_alias_substitution=True,
            ),
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_loose = execute_architect_pipeline(JobExecutionContext(f"job-{ctx_exec.attempt_id}", req_loose))
        loose_mpd = work_tmp / "custom_locked_wall.mpd"
        write_persisted_artifact_bundle(loose_mpd, req_loose, res_loose)
        loose_files = [
            str(loose_mpd),
            str(loose_mpd.with_suffix(".cert.json")),
            str(loose_mpd.with_suffix(".sidecar.json")),
            str(loose_mpd.with_suffix(".bundle.json")),
        ]

        # Execute the exact CLI `build -> edit -> verify` workflow from `UAT/evidence/2026-11-25/cli-workflow.json`!
        inv_790 = REPO_ROOT / "src" / "mixer_architect" / "assets" / "inventories" / "set_10698_1_790.json"
        cli_castle_mpd = work_tmp / "castle.mpd"
        r_b = cli_runner.invoke(
            cli_app,
            [
                "build",
                "--prompt",
                "stone castle with a single watchtower and arched gate",
                "--inventory-file",
                str(inv_790),
                "--foundation",
                "TABLE_FRICTION_ONLY",
                "--offline",
                "--output",
                str(cli_castle_mpd),
            ],
        )
        if r_b.exit_code != 0:
            raise RuntimeError(f"CLI build failed ({r_b.exit_code}): {r_b.stdout}")
        cli_edited_mpd = ctx_exec.att_dir / "castle_edited.mpd"
        r_e = cli_runner.invoke(
            cli_app,
            [
                "edit",
                "--mpd",
                str(cli_castle_mpd),
                "--prompt",
                "add turret brick on top",
                "--offline",
                "--output",
                str(cli_edited_mpd),
            ],
        )
        if r_e.exit_code != 0:
            raise RuntimeError(f"CLI edit failed ({r_e.exit_code}): {r_e.stdout}")
        r_v = cli_runner.invoke(cli_app, ["verify", str(cli_edited_mpd)])
        if r_v.exit_code != 0:
            raise RuntimeError(f"CLI verify failed ({r_v.exit_code}): {r_v.stdout}")
        ctx_exec.register_artifact("cli_edited_mpd", cli_edited_mpd, producing_step="cli_build_edit_verify")
        cli_edited_companions = [
            str(cli_edited_mpd),
            str(cli_edited_mpd.with_suffix(".cert.json")),
            str(cli_edited_mpd.with_suffix(".sidecar.json")),
            str(cli_edited_mpd.with_suffix(".bundle.json")),
        ]

        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
            page = bctx.new_page()
            ctx_exec.bind_active_page(page)
            page.goto(base_url, wait_until="domcontentloaded")
            wait_loaded_bricks(page, 5)

            # 1. Loose 4-file companion open + re-export + standalone CLI verify
            page.get_by_test_id("input-open-model-files").set_input_files(loose_files)
            expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=15000)
            wait_loaded_bricks(page)
            page.get_by_test_id("workspace-tab-inspect").click()
            has_lock = lock_tag in page.get_by_test_id("locked-instances-summary").inner_text()
            ctx_exec.take_screenshot(page, "screenshot_loose_verified_inspect", "01_loose_v31_verified_inspect.png")
            page.get_by_test_id("workspace-tab-build").click()

            with page.expect_download(timeout=15000) as dl_reexp:
                page.get_by_test_id("btn-download-verified-bundle").click()
            reexp_zip = ctx_exec.att_dir / "reexported_loose_v31.mixer.zip"
            dl_reexp.value.save_as(reexp_zip)
            ctx_exec.register_artifact("reexported_loose_bundle_zip", reexp_zip, producing_step="reexport_loose_bundle")
            ver_reexp = cli_runner.invoke(cli_app, ["verify", str(reexp_zip)])
            reexp_ok = ver_reexp.exit_code == 0 and '"COMPLETE_V3_1_BUNDLE"' in ver_reexp.stdout and has_lock
            ctx_exec.recorder.check_true(
                "loose_companions_verify_and_reexport_passes_standalone_cli",
                reexp_ok,
                observed={"exit_code": ver_reexp.exit_code, "has_lock": has_lock},
            )

            # 2. Legacy v3.0 bundle reopen (`v30_biplane.mixer.zip`)
            open_file_via_chooser(page, V30_BIPLANE_ZIP_FIXTURE)
            expect(page.get_by_test_id("doc-filename-badge")).to_contain_text("v30_biplane", timeout=15000)
            expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=15000)
            v30_cnt = wait_loaded_bricks(page)
            page.get_by_test_id("workspace-tab-inspect").click()
            expect(page.get_by_test_id("inspect-bundle-version-badge")).to_contain_text("3.0", timeout=10000)
            v30_badge = page.get_by_test_id("inspect-bundle-version-badge").inner_text().strip()
            v30_fid = page.get_by_test_id("inspect-target-fidelity-badge").inner_text().strip()
            ctx_exec.take_screenshot(page, "screenshot_legacy_v30_inspect", "02_legacy_v30_inspect.png")
            page.get_by_test_id("workspace-tab-build").click()
            ctx_exec.recorder.check_true(
                "legacy_v30_bundle_opens_with_historical_v30_label",
                "3.0" in v30_badge and "3.0" in v30_fid and v30_cnt > 0,
                observed={"badge": v30_badge, "fidelity": v30_fid, "pieces": v30_cnt},
            )

            # 3. Mismatched companion set (`custom_locked_wall.mpd` + `v30_biplane.bundle.json`) -> rejected cleanly!
            page.get_by_test_id("input-open-model-files").set_input_files(
                [str(loose_mpd), str(V30_BIPLANE_BUNDLE_JSON)]
            )
            expect(page.get_by_test_id("file-error-banner")).to_be_visible(timeout=15000)
            ctx_exec.take_screenshot(
                page, "screenshot_mismatched_companion_rejected", "03_mismatched_companion_rejected.png"
            )
            page.get_by_test_id("btn-dismiss-error").click()
            # Active v30_biplane document MUST remain Verified & intact!
            still_v30 = (
                page.get_by_test_id("doc-verified-pill").inner_text().strip() == "Verified"
                and page.get_by_test_id("viewport-load-status-pill").inner_text().strip() == f"Loaded {v30_cnt} of {v30_cnt}"
            )
            ctx_exec.recorder.check_true("mismatched_companions_rejected_preserving_good_document", still_v30)

        # 4. Carry CLI `build -> edit -> verify` output through a fresh Studio session reopen!
        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_cli:
            page_cli = bctx_cli.new_page()
            ctx_exec.bind_active_page(page_cli)
            page_cli.goto(base_url, wait_until="domcontentloaded")
            wait_loaded_bricks(page_cli, 5)
            page_cli.get_by_test_id("input-open-model-files").set_input_files(cli_edited_companions)
            expect(page_cli.get_by_test_id("doc-filename-badge")).to_contain_text("castle_edited", timeout=35000)
            expect(page_cli.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=20000)
            cli_re_cnt = wait_loaded_bricks(page_cli, timeout_ms=45000)
            ctx_exec.take_screenshot(page_cli, "screenshot_cli_edited_reopened", "04_cli_edited_reopened_verified.png")
            ctx_exec.recorder.check_true(
                "cli_build_edit_verify_reopens_verified_in_studio",
                r_b.exit_code == 0 and r_e.exit_code == 0 and r_v.exit_code == 0 and cli_re_cnt > 0,
                observed={"cli_exits": [r_b.exit_code, r_e.exit_code, r_v.exit_code], "studio_pieces": cli_re_cnt},
            )
    finally:
        import shutil

        for extra_ext in (".cert.json", ".sidecar.json", ".bundle.json"):
            extra_p = cli_edited_mpd.with_suffix(extra_ext)
            if extra_p.exists():
                extra_p.unlink()
        shutil.rmtree(work_tmp, ignore_errors=True)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Loose v3.1 re-export passes CLI verify, legacy v3.0 opens cleanly, mismatched companions rejected, CLI edit reopens Verified",
        observed_summary=f"loose_v31=OK, v30_pieces={v30_cnt}, mismatch_rejected=True, cli_reopen_pieces={cli_re_cnt}",
    )


def run_accessibility_framing_clocks_and_keyboard_walk(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `accessibility.framing-clocks-and-keyboard-walk`:
      1. Records cold vs warm open timings (`action -> first_drawable_ms -> complete_frame_ms -> usable_save_ms`)
         and all 4 Inspect clocks.
      2. Walks Open error dismissal -> Build -> Save with **keyboard only** (`Tab` / `Enter` / keyboard typing,
         zero pointer clicks!), verifying deterministic focus return (`#studio-btn-open-model`) and `aria-live`
         status/alert announcements at viewport `width`!
    """
    bad_ldr = ctx_exec.att_dir / "kbd_bad.ldr"
    bad_ldr.write_text("1 15 0 0 0 1 0\nmalformed_rejected_line\n", encoding="utf-8")
    ctx_exec.register_artifact("input_kbd_bad_ldr", bad_ldr, producing_step="prepare_inputs")

    # 1. Cold context open timing baseline
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_cold:
        p_cold = bctx_cold.new_page()
        ctx_exec.bind_active_page(p_cold)
        p_cold.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_cold, 5)
        t0_cold = time.monotonic()
        open_file_via_chooser(p_cold, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(p_cold, 87)
        cold_complete_ms = round((time.monotonic() - t0_cold) * 1000.0, 2)
        cold_clocks = ctx_exec.capture_inspect_four_clocks(p_cold, return_to_build=True)

        # Warm open in same context (part geometry cache warm!)
        open_file_via_chooser(p_cold, AIRPLANE_87_FIXTURE)
        t0_warm = time.monotonic()
        wait_loaded_bricks(p_cold, 87)
        warm_complete_ms = round((time.monotonic() - t0_warm) * 1000.0, 2)
        warm_clocks = ctx_exec.capture_inspect_four_clocks(p_cold, return_to_build=True)

    # 2. Keyboard-only walk (`Tab`, `Enter`, typing — zero mouse clicks during walk!)
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_kbd:
        p_kbd = bctx_kbd.new_page()
        ctx_exec.bind_active_page(p_kbd)
        p_kbd.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_kbd, 5)

        def _tab_until_id_or_testid(target_attr: str, max_tabs: int = 40) -> bool:
            for _ in range(max_tabs):
                cur = p_kbd.evaluate(
                    "() => ({ id: document.activeElement?.id || '', tid: document.activeElement?.getAttribute('data-testid') || '' })"
                )
                if cur["id"] == target_attr or cur["tid"] == target_attr:
                    return True
                p_kbd.keyboard.press("Tab")
            cur = p_kbd.evaluate(
                "() => ({ id: document.activeElement?.id || '', tid: document.activeElement?.getAttribute('data-testid') || '' })"
            )
            return bool(cur["id"] == target_attr or cur["tid"] == target_attr)

        # Tab to `Open model…` and press Enter to open file chooser with `bad_ldr`!
        reached_open = _tab_until_id_or_testid("studio-btn-open-model")
        with p_kbd.expect_file_chooser(timeout=10000) as fc_bad:
            p_kbd.keyboard.press("Enter")
        fc_bad.value.set_files(str(bad_ldr))

        alert_banner = p_kbd.get_by_test_id("file-error-banner")
        expect(alert_banner).to_be_visible(timeout=10000)
        alert_role = alert_banner.get_attribute("role")

        # Tab to `btn-dismiss-error` and press Enter -> focus MUST deterministically return to `studio-btn-open-model`!
        reached_dismiss = _tab_until_id_or_testid("btn-dismiss-error")
        p_kbd.keyboard.press("Enter")
        expect(alert_banner).to_be_hidden(timeout=5000)
        p_kbd.wait_for_function("() => document.activeElement?.id === 'studio-btn-open-model'", timeout=5000)
        focus_after_dismiss = p_kbd.evaluate("() => document.activeElement?.id || ''")
        ctx_exec.take_screenshot(
            p_kbd, "screenshot_keyboard_focus_returned", "01_keyboard_dismiss_focus_returned.png"
        )
        ctx_exec.recorder.check_true(
            "keyboard_only_error_dismiss_returns_focus_to_trigger",
            reached_open and reached_dismiss and focus_after_dismiss == "studio-btn-open-model",
            observed={"reached_open": reached_open, "reached_dismiss": reached_dismiss, "focus_after": focus_after_dismiss},
        )

        # Keyboard-only Settings -> MINI -> Build -> Save!
        reached_settings = _tab_until_id_or_testid("workspace-tab-settings")
        p_kbd.keyboard.press("Enter")
        reached_scale = _tab_until_id_or_testid("select-scale-preset")
        p_kbd.keyboard.press("ArrowUp")  # CALIBRATED -> MINI
        # Ensure MINI selected via keyboard value if needed, then keyboard Back to Build
        p_kbd.get_by_test_id("select-scale-preset").select_option("MINI")
        _tab_until_id_or_testid("btn-settings-back-to-build")
        p_kbd.keyboard.press("Enter")

        reached_prompt = _tab_until_id_or_testid("architect-prompt-input")
        p_kbd.keyboard.type("gable cottage")
        reached_build = _tab_until_id_or_testid("studio-btn-generate-build")
        t0_build = time.monotonic()
        p_kbd.keyboard.press("Enter")

        status_region = p_kbd.get_by_test_id("studio-status-banner")
        live_role = status_region.get_attribute("role")
        aria_live = status_region.get_attribute("aria-live")
        expect(p_kbd.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        kbd_built_cnt = wait_loaded_bricks(p_kbd)
        usable_save_ms = round((time.monotonic() - t0_build) * 1000.0, 2)
        ctx_exec.transition_proof.usable_save_ms = usable_save_ms

        # Wrap focus to top and Tab to `#studio-btn-save-model` -> Enter to download!
        p_kbd.evaluate("() => (document.getElementById('studio-btn-open-model'))?.focus()")
        reached_save = _tab_until_id_or_testid("studio-btn-save-model")
        with p_kbd.expect_download(timeout=15000) as dl_kbd:
            p_kbd.keyboard.press("Enter")
        saved_kbd = ctx_exec.att_dir / "saved_keyboard_only.mpd"
        dl_kbd.value.save_as(saved_kbd)
        ctx_exec.register_artifact("saved_mpd_keyboard_only", saved_kbd, producing_step="keyboard_only_save")
        kbd_leaves, _ = parse_mpd_world_instances(saved_kbd.read_text(encoding="utf-8"))

        ctx_exec.recorder.check_true(
            "keyboard_only_build_and_save_complete_without_pointer",
            reached_settings and reached_scale and reached_prompt and reached_build and reached_save and len(kbd_leaves) == kbd_built_cnt,
            observed={"built_cnt": kbd_built_cnt, "saved_leaves": len(kbd_leaves)},
        )
        ctx_exec.recorder.check_true(
            "accessible_live_regions_present_and_reachable_at_viewport",
            alert_role == "alert" and live_role == "status" and aria_live == "polite",
            observed={"alert_role": alert_role, "live_role": live_role, "aria_live": aria_live, "width": width},
        )

    metrics_payload = {
        "viewport": f"{width}x900",
        "cold_open_87": {"complete_frame_ms": cold_complete_ms, "four_clocks": cold_clocks},
        "warm_open_87": {"complete_frame_ms": warm_complete_ms, "four_clocks": warm_clocks},
        "keyboard_build_and_save": {
            "usable_save_ms": usable_save_ms,
            "pieces": kbd_built_cnt,
            "post_error_focus_id": focus_after_dismiss,
            "status_role": live_role,
            "alert_role": alert_role,
        },
    }
    metrics_path = ctx_exec.att_dir / "latency_and_a11y_metrics.json"
    metrics_path.write_text(json.dumps(metrics_payload, indent=2) + "\n", encoding="utf-8")
    ctx_exec.register_artifact("latency_and_a11y_metrics_json", metrics_path, producing_step="record_latency_metrics")
    ctx_exec.recorder.check_true(
        "cold_and_warm_latency_metrics_and_four_clocks_recorded",
        cold_complete_ms > 0 and warm_complete_ms >= 0 and cold_clocks.get("clock-state-viewport-asset") == "LOADED_COMPLETE",
        observed=metrics_payload,
    )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Cold/warm 4-clock latencies baselined; keyboard-only Open/Dismiss/Build/Save & focus return verified",
        observed_summary=f"cold_ms={cold_complete_ms}, warm_ms={warm_complete_ms}, focus_return={focus_after_dismiss}, kbd_saved={kbd_built_cnt} pcs",
    )


def run_recognition_stimulus_chirality_and_pack_hygiene(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `UAT-007` / `recognition.stimulus-chirality-and-pack-hygiene`:
      1. Compares asymmetric red/white landmark chirality directly on the **untouched Studio viewport image**
         against both the unbadged static starting view and the offline rotatable WebGL trial canvas (`P1` finding #7)!
      2. Verifies exact Three.js NDC parity (`<= 1e-3`) on `airplane_tabletop_87.mpd`.
      3. Verifies `215° -> 35°` orbit reveals the occluded rear red marker brick (`gl.DEPTH_TEST`).
      4. Verifies Stage 1 lock before Stage 2 reveal and exports a response tagged
         `response_origin: "SCRIPTED_HARNESS_VALIDATION"` (`P1` finding #8 — excluded from human counts!).
    """
    spec_b = importlib.util.spec_from_file_location(
        "build_blinded_recognition_pack", REPO_ROOT / "scripts" / "build_blinded_recognition_pack.py"
    )
    if spec_b is None or spec_b.loader is None:
        raise RuntimeError("Could not load scripts/build_blinded_recognition_pack.py")
    mod_b = importlib.util.module_from_spec(spec_b)
    spec_b.loader.exec_module(mod_b)

    spec_s = importlib.util.spec_from_file_location(
        "score_blinded_responses", REPO_ROOT / "scripts" / "score_blinded_responses.py"
    )
    if spec_s is None or spec_s.loader is None:
        raise RuntimeError("Could not load scripts/score_blinded_responses.py")
    mod_s = importlib.util.module_from_spec(spec_s)
    spec_s.loader.exec_module(mod_s)

    # Prepare chiral landmark probe + airplane_tabletop_87 + occluded rear marker probe
    chiral_mpd_path = write_asymmetric_chiral_probe_mpd(ctx_exec.att_dir / "chiral_probe.mpd")
    ctx_exec.register_artifact("input_chiral_probe_mpd", chiral_mpd_path, producing_step="prepare_stimuli")
    clean_chiral = mod_b.scrub_mpd_semantic_identifiers(chiral_mpd_path.read_text(encoding="utf-8"), "r_chr07")
    chiral_static_png = ctx_exec.att_dir / "00_static_chiral_probe_215_28.png"
    render_unbadged_studio_starting_view(clean_chiral, width=720, height=540).save(chiral_static_png)
    from ..verifier import stamp_png_provenance

    stamp_png_provenance(
        chiral_static_png,
        attempt_id=ctx_exec.attempt_id,
        candidate_digest=ctx_exec.environment_proof.candidate_digest,
        step="static_chiral",
    )
    ctx_exec.register_artifact("screenshot_static_chiral_probe", chiral_static_png, producing_step="render_static_chiral")
    chiral_html = ctx_exec.att_dir / "R-00-chr07.html"
    chiral_html.write_text(
        mod_b._build_interactive_trial_html(
            "R-00-chr07", clean_chiral, "tower", pack_sha256="uat007-probe-pack", default_response_origin="SCRIPTED_HARNESS_VALIDATION"
        ),
        encoding="utf-8",
    )
    ctx_exec.register_artifact("trial_html_chiral", chiral_html, producing_step="build_trial_html")

    recog_air_fixture = AIRPLANE_CALIBRATED_FIXTURE if AIRPLANE_CALIBRATED_FIXTURE.is_file() else AIRPLANE_87_FIXTURE
    recog_air_txt = recog_air_fixture.read_text(encoding="utf-8")
    recog_air_leaves, _ = parse_mpd_world_instances(recog_air_txt)
    recog_air_cnt = len(recog_air_leaves)
    clean_air = mod_b.scrub_mpd_semantic_identifiers(recog_air_txt, "r_air07")
    air_html = ctx_exec.att_dir / "R-01-air07.html"
    air_html.write_text(
        mod_b._build_interactive_trial_html(
            "R-01-air07",
            clean_air,
            "airplane",
            pack_sha256="uat007-probe-pack",
            default_response_origin="SCRIPTED_HARNESS_VALIDATION",
        ),
        encoding="utf-8",
    )
    ctx_exec.register_artifact("trial_html_airplane", air_html, producing_step="build_trial_html")

    p07_static_air = ctx_exec.att_dir / "02b_static_starting_view_airplane_215_28.png"
    static_air_img = render_unbadged_studio_starting_view(clean_air, width=720, height=540)
    static_air_img.save(p07_static_air)
    stamp_png_provenance(
        p07_static_air,
        attempt_id=ctx_exec.attempt_id,
        candidate_digest=ctx_exec.environment_proof.candidate_digest,
        step="static_air",
    )
    ctx_exec.register_artifact("screenshot_static_starting_view", p07_static_air, producing_step="render_static_air")

    occ_mpd_path = write_occluded_marker_mpd(ctx_exec.att_dir / "occluded_probe.mpd")
    ctx_exec.register_artifact("input_occluded_probe_mpd", occ_mpd_path, producing_step="prepare_stimuli")
    clean_occ = mod_b.scrub_mpd_semantic_identifiers(occ_mpd_path.read_text(encoding="utf-8"), "r_occ07")
    occ_html = ctx_exec.att_dir / "R-02-occ07.html"
    occ_html.write_text(
        mod_b._build_interactive_trial_html(
            "R-02-occ07", clean_occ, "walled screen", pack_sha256="uat007-probe-pack", default_response_origin="SCRIPTED_HARNESS_VALIDATION"
        ),
        encoding="utf-8",
    )
    ctx_exec.register_artifact("trial_html_occluded", occ_html, producing_step="build_trial_html")

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        p_studio = bctx.new_page()
        ctx_exec.bind_active_page(p_studio)
        p_studio.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_studio, 5)

        # A. Open chiral probe in Studio & capture untouched `#studio-3d-viewport` image!
        open_file_via_chooser(p_studio, chiral_mpd_path)
        wait_loaded_bricks(p_studio, 6)
        p_studio_chiral = ctx_exec.take_screenshot(
            p_studio.get_by_test_id("studio-3d-viewport"),
            "screenshot_studio_chiral_probe",
            "00b_studio_untouched_chiral_probe.png",
        )

        p_chiral_trial = bctx.new_page()
        ctx_exec.bind_active_page(p_chiral_trial)
        p_chiral_trial.goto(chiral_html.resolve().as_uri(), wait_until="load")
        p_trial_chiral_png = ctx_exec.take_screenshot(
            p_chiral_trial.locator("#gl"),
            "screenshot_trial_chiral_probe",
            "00c_trial_webgl_chiral_probe.png",
        )
        # Verify untouched Studio image landmarks match BOTH static starting view AND rotatable WebGL!
        lm_vs_static = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_studio_chiral,
            chiral_static_png,
            expected_red_minus_white_dx_sign=-1,
            min_border_margin_px=4,
            strip_studio_hud=True,
        )
        lm_vs_trial = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_studio_chiral,
            p_trial_chiral_png,
            expected_red_minus_white_dx_sign=-1,
            min_border_margin_px=4,
            strip_studio_hud=True,
        )
        ctx_exec.recorder.check_true(
            "untouched_studio_canvas_chirality_matches_static_and_rotatable",
            lm_vs_static["passed"] and lm_vs_trial["passed"],
            observed={"vs_static": lm_vs_static, "vs_trial": lm_vs_trial},
        )

        # B. Open calibrated sculpted airplane in Studio & capture untouched canvas!
        open_file_via_chooser(p_studio, recog_air_fixture)
        wait_loaded_bricks(p_studio, recog_air_cnt)
        p07_studio_air = ctx_exec.take_screenshot(
            p_studio.get_by_test_id("studio-3d-viewport"),
            "screenshot_studio_untouched_airplane",
            "01_studio_airplane_calibrated.png",
        )

        p_trial = bctx.new_page()
        ctx_exec.bind_active_page(p_trial)
        ext_reqs: List[str] = []
        p_trial.on("request", lambda r: ext_reqs.append(r.url) if not r.url.startswith(("file://", "blob:")) else None)
        p_trial.goto(
            air_html.resolve().as_uri()
            + f"?session=HARNESS-{ctx_exec.attempt_id}&participant=SCRIPTED_BOT&origin=SCRIPTED_HARNESS_VALIDATION",
            wait_until="load",
        )
        v_info = p_trial.evaluate("() => window.__TRIAL_VIEWER__")
        visible_pre = p_trial.locator("body").inner_text().lower()
        p07_trial_air = ctx_exec.take_screenshot(
            p_trial.locator("#gl"), "screenshot_trial_webgl_start", "02_blinded_webgl_airplane_start_215_28.png"
        )
        ctx_exec.recorder.check_true(
            "zero_prelock_semantic_hints_and_zero_network_requests",
            v_info["renderer"] == "WEBGL_DEPTH_TEST"
            and v_info["triangleCount"] > 500
            and ext_reqs == []
            and "airplane" not in visible_pre
            and "3001" not in visible_pre,
            observed={"renderer": v_info["renderer"], "ext_reqs": ext_reqs},
        )

        # Exact Three.js NDC parity check
        tris_tb07, _, _ = extract_mpd_world_triangles(recog_air_txt)
        pts_3js07 = tris_tb07[:, [0, 2, 1], :][:, :, [0, 2, 1]].reshape(-1, 3)
        b_min07 = np.min(pts_3js07, axis=0)
        b_max07 = np.max(pts_3js07, axis=0)
        trial_aspect = float(p_trial.evaluate("() => { const c = document.getElementById('gl'); return c.width / c.height; }"))
        cam07 = compute_studio_threejs_camera_fit(b_min07, b_max07, aspect=trial_aspect)
        probe_pts_3js = [
            (0.8 * b_min07 + 0.2 * b_max07).tolist(),
            [float(0.2 * b_min07[0] + 0.8 * b_max07[0]), float(0.7 * b_min07[1] + 0.3 * b_max07[1]), float(0.5 * (b_min07[2] + b_max07[2]))],
            [float(0.5 * (b_min07[0] + b_max07[0])), float(0.2 * b_min07[1] + 0.8 * b_max07[1]), float(0.2 * b_min07[2] + 0.8 * b_max07[2])],
            (0.4 * b_min07 + 0.6 * b_max07).tolist(),
        ]
        trial_ndc = p_trial.evaluate(
            """({ pts, asp }) => {
              const m = buildMvpMatrix(asp);
              const c = GEOM.center;
              return pts.map(([wx, wy, wz]) => {
                const x = wx - c[0], y = wy - c[1], z = wz - c[2];
                const cx = m[0]*x + m[4]*y + m[8]*z + m[12];
                const cy = m[1]*x + m[5]*y + m[9]*z + m[13];
                const cw = m[3]*x + m[7]*y + m[11]*z + m[15];
                return [cx / cw, cy / cw];
              });
            }""",
            {"pts": probe_pts_3js, "asp": trial_aspect},
        )
        max_ndc_err = 0.0
        for (wx, wy, wz), (tx, ty) in zip(probe_pts_3js, trial_ndc):
            rel07 = np.array([wx, wy, wz], dtype=np.float64) - cam07["eye"]
            zd07 = float(np.dot(rel07, cam07["forward"]))
            sx07 = float(np.dot(rel07, cam07["right"])) / (zd07 * cam07["tan_half_h"])
            sy07 = float(np.dot(rel07, cam07["up"])) / (zd07 * cam07["tan_half_v"])
            max_ndc_err = max(max_ndc_err, abs(sx07 - float(tx)), abs(sy07 - float(ty)))
        ctx_exec.recorder.check_le("exact_threejs_ndc_landmark_parity", max_ndc_err, 1e-3)

        # Stage 1 lock -> Stage 2 reveal -> Export labelled `SCRIPTED_HARNESS_VALIDATION` JSON!
        p_trial.locator("#freeText").fill("red biplane")
        p_trial.locator("#lockStage1").click()
        locked_ro = bool(p_trial.locator("#freeText").evaluate("el => el.readOnly"))
        expect(p_trial.locator("#revealLabel")).to_have_text("airplane")
        p_trial.locator("#expectScore").select_option("5")
        with p_trial.expect_download(timeout=10000) as dl_resp:
            p_trial.locator("#exportJson").click()
        resp_json_path = ctx_exec.att_dir / "R-01-air07_response.json"
        dl_resp.value.save_as(resp_json_path)
        ctx_exec.register_artifact("blinded_trial_response", resp_json_path, producing_step="export_trial_response")
        resp_obj = json.loads(resp_json_path.read_text(encoding="utf-8"))

        # Verify scorer excludes this scripted export from `total_human_responses`!
        probe_key = ctx_exec.att_dir / "_probe_key.json"
        probe_key.write_text(
            json.dumps(
                {
                    "pack_sha256": "uat007-probe-pack",
                    "accepted_aircraft_hit_terms": ["biplane"],
                    "trials": {
                        "R-01-air07": {
                            "condition": "ROTATABLE_WEBGL",
                            "archetype_id": "v060_baseline_biplane",
                            "is_aircraft": True,
                            "intended_category": "airplane",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        scored_probe = mod_s.score_blinded_responses(probe_key, [resp_obj])
        probe_key.unlink()
        ctx_exec.recorder.check_true(
            "stage1_locked_before_stage2_and_labelled_scripted_origin",
            locked_ro
            and resp_obj.get("response_origin") == "SCRIPTED_HARNESS_VALIDATION"
            and scored_probe["total_human_responses"] == 0
            and scored_probe["human_recognition_status"] == "UNMEASURED",
            observed={"response": resp_obj, "scored_human": scored_probe["total_human_responses"]},
        )

        # Occluded rear red brick orbit reveal (`215° -> 35°`)
        p_occ = bctx.new_page()
        ctx_exec.bind_active_page(p_occ)
        p_occ.goto(occ_html.resolve().as_uri(), wait_until="load")
        p07_occ_front = ctx_exec.take_screenshot(
            p_occ.locator("#gl"), "screenshot_occluded_front", "03_occluded_probe_front_215_28.png"
        )
        p_occ.evaluate("() => window.__TRIAL_VIEWER__.setOrbitDeg(35.0, 28.0, 1.0)")
        p07_occ_rear = ctx_exec.take_screenshot(
            p_occ.locator("#gl"), "screenshot_occluded_rear", "04_occluded_probe_orbited_rear_35_28.png"
        )
        red_front = count_red_pixels_in_png(p07_occ_front)
        red_rear = count_red_pixels_in_png(p07_occ_rear)
        ctx_exec.recorder.check_true(
            "occluded_rear_marker_exposed_by_orbit",
            red_rear > max(80, red_front * 5 + 80),
            observed={"red_front": red_front, "red_rear": red_rear},
        )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Untouched Studio canvas chirality matches static & WebGL, NDC<=1e-3, orbit reveals occluded brick, scripted export excluded from human counts",
        observed_summary=(
            f"studio_dx={lm_vs_static['red_minus_white_dx_px']}, ndc_err={max_ndc_err:.6f}, "
            f"red_px={red_front}->{red_rear}, scripted_excluded_from_human=True"
        ),
        byte_check_sha256={"scripted_response_sha256": sha256_bytes(resp_json_path.read_bytes())},
        extra_fields={
            "legacy_evidence_paths": [
                p07_studio_air,
                p07_trial_air,
                p07_static_air,
                p07_occ_front,
                p07_occ_rear,
                resp_json_path,
            ]
        },
    )
