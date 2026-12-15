"""
P0 Document Ownership, Save Races, Starter/Competing Sync Barriers, and Real Service Restart Journeys
(`UAT/uat_harness/journeys/p0_document_persistence.py`).

Uses `AssertionRecorder` + `uat_harness.oracles` exclusively (zero bare Python `assert` statements!).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from typing import Any, Dict
import urllib.request

from playwright.sync_api import expect

from mixer_architect.identity_and_locks import stamp_persistent_instance_tags

from ..expressiveness_checks import record_mpd_expressiveness_telemetry
from ..oracles import (
    extract_mpd_signature,
    verify_mpd_document_identity_oracle,
    verify_studio_screenshot_asymmetric_landmarks_oracle,
)
from ..runner import AttemptExecutionContext, IsolatedStudioService, safe_display_path
from ..schema import canonical_mpd_sha256_from_bytes, sha256_bytes
from .helpers import (
    AIRPLANE_87_FIXTURE,
    AIRPLANE_CALIBRATED_FIXTURE,
    AIRPLANE_PRE_ISSUE16_BOXY_FIXTURE,
    REPO_ROOT,
    assert_mpd_mechanical_clutch_and_dat_integrity,
    build_recolored_87_mpd,
    build_restart_94_mpd,
    extract_mpd_from_bundle_zip,
    new_download_context,
    new_opfs_or_handle_picker_context,
    open_file_via_chooser,
    wait_loaded_bricks,
)


def run_open_pinned_87_and_fit(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    input_copy = ctx_exec.att_dir / "airplane_tabletop_87.mpd"
    input_copy.write_bytes(AIRPLANE_87_FIXTURE.read_bytes())
    ctx_exec.register_artifact("input_mpd", input_copy, producing_step="prepare_fixture")

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        open_file_via_chooser(page, input_copy)
        cnt = wait_loaded_bricks(page, 87)
        ctx_exec.transition_proof.settled_piece_count = cnt
        ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        badge = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.recorder.check_true("filename_matches_opened_mpd", "airplane_tabletop_87.mpd" in badge, observed=badge)
        ctx_exec.recorder.check_eq("settled_drawable_87_of_87", cnt, 87)

        # Capture untouched viewport canvas BEFORE Inspect or Fit!
        vp_loc = page.get_by_test_id("studio-3d-viewport")
        p_unattended = ctx_exec.take_screenshot(vp_loc, "screenshot_unattended", "01_opened_87_unattended_viewport.png")
        ctx_exec.capture_six_view_contact_sheet(
            page,
            label="opened_pinned_87",
            enforce_single_island=False,
        )
        frame_check = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_unattended, min_border_margin_px=4, strip_studio_hud=True
        )
        ctx_exec.recorder.check_true(
            "unattended_frame_unclipped",
            frame_check["passed"],
            expected="unclipped 87-pc airplane",
            observed=frame_check,
        )

        clocks = ctx_exec.capture_inspect_four_clocks(page, return_to_build=False)
        ctx_exec.take_screenshot(page, "screenshot_inspect", "02_opened_87_inspect.png")
        page.get_by_test_id("workspace-tab-build").click()
        clocks_ok = (
            clocks.get("clock-state-viewport-asset") == "LOADED_COMPLETE"
            and clocks.get("diag-clock-failed-instances") == "0"
            and str(clocks.get("diag-clock-drawable-counts", "")).startswith("87 / 87")
        )
        ctx_exec.recorder.check_true("four_clocks_healthy", clocks_ok, observed=clocks)

        # Orbit camera then press Fit model and verify full bounds recover
        box = page.locator("canvas").first.bounding_box()
        if box:
            cx, cy = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 120, cy + 45, steps=8)
            page.mouse.up()
        fit_before = int(vp_loc.get_attribute("data-fit-nonce") or "0")
        page.get_by_test_id("btn-fit-model").click()
        expect(vp_loc).not_to_have_attribute("data-fit-nonce", str(fit_before), timeout=5000)
        p_after_fit = ctx_exec.take_screenshot(vp_loc, "screenshot_after_fit", "03_after_orbit_and_fit.png")
        fit_check = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_after_fit, min_border_margin_px=4, strip_studio_hud=True
        )
        ctx_exec.recorder.check_true("fit_after_orbit_recovers_bounds", fit_check["passed"], observed=fit_check)

        return ctx_exec.finalize(
            "PASS",
            expected_summary="airplane_tabletop_87.mpd renders 87/87 unclipped before camera touch, 4 clocks healthy, Fit recovers bounds",
            observed_summary=f"drawable={cnt}/87, margins={frame_check['margins_px']}, fit_recovered={fit_check['passed']}",
        )


def run_open_calibrated_aircraft_and_fit(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `open.calibrated-aircraft-and-fit` (`scenarios.v2.json`, Issue #16 `Phase A3`):
    Opens `airplane_calibrated_tabletop.mpd` (`clutch_component_count == 1`, `0` floating antenna/slope parts),
    verifies exact settled piece count, unattended framing, single-island 6-view contact sheet, 4 clocks,
    orbit, and Fit recovery.
    """
    raw_bytes = AIRPLANE_CALIBRATED_FIXTURE.read_bytes()
    raw_txt = raw_bytes.decode("utf-8")
    expected_cnt = int(extract_mpd_signature(raw_txt)["piece_count"])
    input_copy = ctx_exec.att_dir / "airplane_calibrated_tabletop.mpd"
    input_copy.write_bytes(raw_bytes)
    ctx_exec.register_artifact("input_mpd", input_copy, producing_step="prepare_calibrated_fixture")
    assert_mpd_mechanical_clutch_and_dat_integrity(
        ctx_exec,
        raw_txt,
        label="calibrated_aircraft_fixture",
        expected_max_components=1,
    )
    record_mpd_expressiveness_telemetry(
        ctx_exec,
        raw_txt,
        label="calibrated_aircraft_fixture",
        inventory_mode="OPEN_CATALOG",
        subject_domain="VEHICLE_AIRCRAFT",
        prompt="biplane",
    )

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        open_file_via_chooser(page, input_copy)
        cnt = wait_loaded_bricks(page, expected_cnt)
        ctx_exec.transition_proof.settled_piece_count = cnt
        ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        badge = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.recorder.check_true(
            "filename_matches_opened_mpd", "airplane_calibrated_tabletop.mpd" in badge, observed=badge
        )
        ctx_exec.recorder.check_eq("settled_drawable_calibrated_aircraft", cnt, expected_cnt)

        vp_loc = page.get_by_test_id("studio-3d-viewport")
        p_unattended = ctx_exec.take_screenshot(
            vp_loc, "screenshot_unattended", "01_opened_calibrated_unattended_viewport.png"
        )
        ctx_exec.capture_six_view_contact_sheet(
            page,
            label="opened_calibrated_aircraft",
            enforce_single_island=True,
        )
        frame_check = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_unattended, min_border_margin_px=4, strip_studio_hud=True
        )
        ctx_exec.recorder.check_true(
            "unattended_frame_unclipped",
            frame_check["passed"],
            expected=f"unclipped {expected_cnt}-pc calibrated airplane",
            observed=frame_check,
        )

        clocks = ctx_exec.capture_inspect_four_clocks(page, return_to_build=False)
        ctx_exec.take_screenshot(page, "screenshot_inspect", "02_opened_calibrated_inspect.png")
        page.get_by_test_id("workspace-tab-build").click()
        clocks_ok = (
            clocks.get("clock-state-viewport-asset") == "LOADED_COMPLETE"
            and clocks.get("diag-clock-failed-instances") == "0"
            and str(clocks.get("diag-clock-drawable-counts", "")).startswith(f"{expected_cnt} / {expected_cnt}")
        )
        ctx_exec.recorder.check_true("four_clocks_healthy", clocks_ok, observed=clocks)

        box = page.locator("canvas").first.bounding_box()
        if box:
            cx, cy = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 120, cy + 45, steps=8)
            page.mouse.up()
        fit_before = int(vp_loc.get_attribute("data-fit-nonce") or "0")
        page.get_by_test_id("btn-fit-model").click()
        expect(vp_loc).not_to_have_attribute("data-fit-nonce", str(fit_before), timeout=5000)
        p_after_fit = ctx_exec.take_screenshot(vp_loc, "screenshot_after_fit", "03_after_orbit_and_fit.png")
        fit_check = verify_studio_screenshot_asymmetric_landmarks_oracle(
            p_after_fit, min_border_margin_px=4, strip_studio_hud=True
        )
        ctx_exec.recorder.check_true("fit_after_orbit_recovers_bounds", fit_check["passed"], observed=fit_check)

        return ctx_exec.finalize(
            "PASS",
            expected_summary=(
                f"airplane_calibrated_tabletop.mpd renders {expected_cnt}/{expected_cnt} unclipped, "
                "single-island 6-view sheet verified, 4 clocks healthy, Fit recovers bounds"
            ),
            observed_summary=(
                f"drawable={cnt}/{expected_cnt}, margins={frame_check['margins_px']}, fit_recovered={fit_check['passed']}"
            ),
        )


def _derive_expected_prompt_stem(prompt_text: str) -> str:
    from mixer_architect.contracts import ArchitectRequest
    from mixer_architect.intent_interpretation import resolve_request_interpretation

    spec = resolve_request_interpretation(ArchitectRequest(request_id="uat-stem", text_prompt=prompt_text.strip()))
    interp = spec.interpretation
    candidate_raw = (
        (interp.recognized_subject_span.strip() if interp and interp.recognized_subject_span else "")
        or prompt_text.strip()
        or (interp.accepted_archetype_id.strip() if interp and interp.accepted_archetype_id else "")
        or "generated_model"
    )
    stop_words = {"a", "an", "the", "build", "make", "create", "generate", "model", "of", "with"}
    tokens = [t for t in re.sub(r"[^a-z0-9]+", " ", candidate_raw.lower()).split() if t]
    filtered = [t for t in tokens if t not in stop_words]
    chosen = "_".join((filtered if filtered else tokens)[:5])
    return chosen[:48].strip("_") or "generated_model"


def run_airplane_generate_bundle_reopen(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    aircraft_prompt: str = "airplane",
) -> Dict[str, Any]:
    """
    `UAT-001` / `airplane.generate-bundle-reopen`:
      1. Fresh Studio session (`courtyard_keep.ldr` starter) -> `All parts` (`EXTENDED_2`), Standard size
         -> build `"airplane"` -> verify document badge becomes `airplane.mpd` and bundle downloads as
         `airplane.mixer.zip` passing standalone CLI `verify` -> reopen `airplane.mixer.zip` in a fresh
         browser session confirming `Verified` and identical piece arrangement & colors (`UAT-001` closure steps).
      2. Open `prior_airplane.mpd` (`87/87`) with an in-flight `/api/session/*/sync` response delay and
         immediately build `"gable cottage"` (`MINI`) -> verify `SUCCEEDED` (`0` `STALE_REVISION_CONFLICT`),
         document badge updates to `gable_cottage.mpd`, and `prior_airplane.mpd` on disk is untouched (`27 Nov` follow-up).
    """
    orig_bytes = AIRPLANE_87_FIXTURE.read_bytes()
    orig_sha = sha256_bytes(orig_bytes)
    opened_disk = ctx_exec.att_dir / "prior_airplane.mpd"
    opened_disk.write_bytes(orig_bytes)
    ctx_exec.register_artifact("prior_disk_mpd", opened_disk, producing_step="prepare_prior_mpd")

    eff_prompt = (aircraft_prompt or "airplane").strip() or "airplane"
    expected_stem = _derive_expected_prompt_stem(eff_prompt)
    expected_mpd_name = f"{expected_stem}.mpd"
    expected_zip_name = f"{expected_stem}.mixer.zip"

    # Part 1: Fresh Studio session -> All parts -> Standard `eff_prompt` -> `<stem>.mixer.zip` -> CLI verify -> fresh reopen
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_fresh:
        p_fresh = bctx_fresh.new_page()
        ctx_exec.bind_active_page(p_fresh)
        p_fresh.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_fresh, 5)
        ctx_exec.transition_proof.starting_document = p_fresh.get_by_test_id("doc-filename-badge").inner_text().strip()
        prev_rev = p_fresh.get_by_test_id("header-scene-revision").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = prev_rev

        p_fresh.get_by_test_id("mode-tab-EXTENDED_2").click()
        p_fresh.get_by_test_id("architect-prompt-input").fill(eff_prompt)
        ctx_exec.checkpoint("click_build_fresh_airplane")
        p_fresh.get_by_test_id("btn-generate-build").click()
        expect(p_fresh.get_by_test_id("badge-job-terminal-status")).to_have_text("SUCCEEDED", timeout=90000)
        term = p_fresh.get_by_test_id("badge-job-terminal-status").inner_text().strip()
        ctx_exec.transition_proof.terminal_status = term
        air_cnt = wait_loaded_bricks(p_fresh)
        ctx_exec.transition_proof.settled_piece_count = air_cnt
        new_rev = p_fresh.get_by_test_id("header-scene-revision").inner_text().strip()
        ctx_exec.transition_proof.new_revision = new_rev

        air_badge_txt = p_fresh.get_by_test_id("doc-filename-badge").inner_text().strip()
        p_gen = ctx_exec.take_screenshot(p_fresh, "screenshot_generated", "01_generated_airplane_named.png")
        ctx_exec.capture_six_view_contact_sheet(
            p_fresh,
            label="generated_airplane",
            enforce_single_island=True,
        )
        ctx_exec.capture_construction_filmstrip(
            p_fresh,
            label="generated_airplane",
            enforce_checks=True,
        )
        built_clocks = ctx_exec.capture_inspect_four_clocks(p_fresh, return_to_build=False)
        ctx_exec.transition_proof.admitted_job_id = built_clocks.get("diag-clock-job-id")
        built_air_sig = extract_mpd_signature(p_fresh.get_by_test_id("mpd-raw-textarea").input_value())
        p_fresh.get_by_test_id("workspace-tab-build").click()

        with p_fresh.expect_download(timeout=20000) as dl_bun:
            p_fresh.get_by_test_id("btn-download-verified-bundle").click()
        sug_name = dl_bun.value.suggested_filename
        bun_path = ctx_exec.att_dir / sug_name
        dl_bun.value.save_as(bun_path)
        ctx_exec.register_artifact("saved_bundle_zip", bun_path, producing_step="download_verified_bundle")
        air_mpd_txt = extract_mpd_from_bundle_zip(bun_path)
        assert_mpd_mechanical_clutch_and_dat_integrity(
            ctx_exec,
            air_mpd_txt,
            label="generated_airplane",
            expected_max_components=1,
        )
        record_mpd_expressiveness_telemetry(
            ctx_exec,
            air_mpd_txt,
            label="generated_airplane",
            inventory_mode="OPEN_CATALOG",
            subject_domain="VEHICLE_AIRCRAFT",
            prompt=eff_prompt,
        )
        if AIRPLANE_PRE_ISSUE16_BOXY_FIXTURE.is_file():
            import importlib.util
            from ..verifier import stamp_png_provenance

            comp_spec = importlib.util.spec_from_file_location(
                "render_aircraft_side_by_side_comparison",
                REPO_ROOT / "scripts" / "render_aircraft_side_by_side_comparison.py",
            )
            if comp_spec is not None and comp_spec.loader is not None:
                comp_mod = importlib.util.module_from_spec(comp_spec)
                comp_spec.loader.exec_module(comp_mod)
                comp_png = ctx_exec.att_dir / "03_side_by_side_pre_vs_rev2_airplane.png"
                comp_mod.render_side_by_side_aircraft_comparison_png(
                    old_mpd_text=AIRPLANE_PRE_ISSUE16_BOXY_FIXTURE.read_text(encoding="utf-8"),
                    new_mpd_text=air_mpd_txt,
                    out_path=comp_png,
                )
                stamp_png_provenance(
                    comp_png,
                    attempt_id=ctx_exec.attempt_id,
                    candidate_digest=ctx_exec.environment_proof.candidate_digest,
                    step="side_by_side_aircraft_comparison",
                )
                ctx_exec.register_artifact(
                    "screenshot_side_by_side_comparison",
                    comp_png,
                    producing_step="side_by_side_aircraft_comparison",
                )

        v_run = subprocess.run(
            [sys.executable, "-m", "mixer_architect.cli", "verify", "--mpd", str(bun_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        cli_ok = v_run.returncode == 0 and '"passed": true' in v_run.stdout.lower()
        ctx_exec.recorder.check_true("standalone_cli_verify_passed", cli_ok, observed=v_run.stdout[-300:])

    # Reopen `airplane.mixer.zip` in a completely fresh browser context and verify arrangement & colors match!
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_re:
        p_re = bctx_re.new_page()
        ctx_exec.bind_active_page(p_re)
        p_re.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_re, 5)
        open_file_via_chooser(p_re, bun_path)
        expect(p_re.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=35000)
        re_cnt = wait_loaded_bricks(p_re, air_cnt)
        p_re.get_by_test_id("workspace-tab-inspect").click()
        re_air_sig = extract_mpd_signature(p_re.get_by_test_id("mpd-raw-textarea").input_value())
        p_re.get_by_test_id("workspace-tab-build").click()
        p_re_shot = ctx_exec.take_screenshot(p_re, "screenshot_reopened", "02_reopened_airplane_bundle_fresh_context.png")
        reopen_ok = (re_cnt == air_cnt) and (re_air_sig == built_air_sig)
        ctx_exec.recorder.check_true(
            "reopened_bundle_verified_and_settled",
            reopen_ok,
            expected={"pieces": air_cnt, "colors_match": True},
            observed={"pieces": re_cnt, "colors_match": re_air_sig == built_air_sig},
        )

    # Part 2 (`27 Nov` follow-up): Open `prior_airplane.mpd` with an in-flight `/sync` delay and build `"gable cottage"`!
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_open:
        page = bctx_open.new_page()
        ctx_exec.bind_active_page(page)
        page.add_init_script(
            """
            const origFetch = window.fetch.bind(window);
            let delayedOpenSyncOnce = false;
            window.fetch = async (input, init) => {
              const resp = await origFetch(input, init);
              const url = typeof input === 'string' ? input : input.url;
              if (!delayedOpenSyncOnce && init?.method === 'POST' && new URL(input, location.href).pathname.endsWith('/sync')) {
                const bodyTxt = String(init?.body || '');
                if (!bodyTxt.includes('0 FILE courtyard_keep.ldr')) {
                  delayedOpenSyncOnce = true;
                  const buf = new Response(await resp.arrayBuffer(), { status: resp.status, headers: resp.headers });
                  await new Promise((r) => setTimeout(r, 260));
                  return buf;
                }
              }
              return resp;
            };
            """
        )
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, opened_disk)
        wait_loaded_bricks(page, 87)

        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("btn-settings-back-to-build").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        ctx_exec.checkpoint("click_build_gable_cottage_after_open")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text("SUCCEEDED", timeout=90000)
        cottage_cnt = wait_loaded_bricks(page)
        cottage_badge_txt = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        p_after_open = ctx_exec.take_screenshot(
            page, "screenshot_build_after_open", "03_build_after_open_gable_cottage.png"
        )
        with page.expect_download(timeout=20000) as dl_cot:
            page.get_by_test_id("btn-download-verified-bundle").click()
        cottage_sug = dl_cot.value.suggested_filename
        cottage_bun = ctx_exec.att_dir / cottage_sug
        dl_cot.value.save_as(cottage_bun)
        ctx_exec.register_artifact(
            "saved_bundle_after_open_zip", cottage_bun, producing_step="download_after_open_bundle"
        )
        assert_mpd_mechanical_clutch_and_dat_integrity(
            ctx_exec,
            extract_mpd_from_bundle_zip(cottage_bun),
            label="generated_gable_cottage_after_open",
            expected_max_components=1,
        )

        titles_ok = (
            expected_mpd_name in air_badge_txt
            and "courtyard_keep" not in air_badge_txt
            and "gable_cottage.mpd" in cottage_badge_txt
            and "prior_airplane" not in cottage_badge_txt
        )
        ctx_exec.recorder.check_true(
            "document_title_updated_from_prior",
            titles_ok,
            expected={"fresh_build": expected_mpd_name, "after_open_build": "gable_cottage.mpd"},
            observed={"fresh_build": air_badge_txt, "after_open_build": cottage_badge_txt},
        )
        ctx_exec.recorder.check_true(
            "bundle_stem_matches_generated_subject",
            sug_name == expected_zip_name and cottage_sug == "gable_cottage.mixer.zip",
            expected={"fresh_bundle": expected_zip_name, "after_open_bundle": "gable_cottage.mixer.zip"},
            observed={"fresh_bundle": sug_name, "after_open_bundle": cottage_sug},
        )
        ctx_exec.recorder.check_true(
            "post_open_inflight_sync_build_succeeded_without_conflict",
            cottage_cnt > 0 and page.get_by_test_id("banner-competing-sync-conflict").count() == 0,
            observed={"cottage_pieces": cottage_cnt, "badge": cottage_badge_txt},
        )

        after_disk_sha = sha256_bytes(opened_disk.read_bytes())
        ctx_exec.recorder.check_eq("prior_disk_file_untouched_sha256", after_disk_sha, orig_sha)

    return ctx_exec.finalize(
        "PASS",
        expected_summary=(
            f"Fresh {eff_prompt} -> {expected_mpd_name} & {expected_zip_name} (CLI verify + reopen); "
            "build after prior_airplane.mpd -> gable_cottage.mpd with 0 sync conflict & disk untouched"
        ),
        observed_summary=(
            f"airplane_badge={air_badge_txt!r} ({air_cnt} pcs, {sug_name}), "
            f"post_open_badge={cottage_badge_txt!r} ({cottage_cnt} pcs, {cottage_sug}), cli_verify=PASS, reopen_match=True"
        ),
        byte_check_sha256={"prior_disk_sha256": after_disk_sha},
        extra_fields={"legacy_evidence_paths": [p_gen, bun_path, p_re_shot, p_after_open]},
    )


def run_settings_compact_estimate_tabs_orbit(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        prev_rev = page.get_by_test_id("header-scene-revision").inner_text().strip()

        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        expect(page.get_by_test_id("scale-preset-MINI")).to_contain_text("st", timeout=10000)
        est_txt = page.get_by_test_id("scale-preset-MINI").inner_text().strip()
        ctx_exec.recorder.check_true("compact_estimate_displayed", "st" in est_txt and "p)" in est_txt, observed=est_txt)
        ctx_exec.take_screenshot(page, "screenshot_settings", "01_compact_settings_estimate.png")

        page.get_by_test_id("btn-settings-back-to-build").click()
        summary_txt = page.get_by_test_id("compact-settings-summary").inner_text().strip()
        prompt_val = page.get_by_test_id("architect-prompt-input").input_value()
        ctx_exec.recorder.check_true(
            "prompt_and_summary_preserved_across_tabs",
            "Compact" in summary_txt and prompt_val == "gable cottage",
            observed={"summary": summary_txt, "prompt": prompt_val},
        )

        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("banner-running-job")).to_be_visible(timeout=10000)
        active_jid = page.get_by_test_id("banner-active-job-id").inner_text().strip()
        seen_jids = []
        for tab in ("settings", "inspect", "build"):
            page.get_by_test_id(f"workspace-tab-{tab}").click()
            seen_jids.append(page.get_by_test_id("banner-active-job-id").inner_text().strip())
        ctx_exec.take_screenshot(page, "screenshot_running_tab", "02_running_banner_consistent.png")
        ctx_exec.recorder.check_true(
            "active_job_id_consistent_across_three_tabs",
            all(j == active_jid for j in seen_jids) and active_jid.startswith("job-"),
            observed=seen_jids,
        )

        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        ctx_exec.transition_proof.terminal_status = page.get_by_test_id("badge-job-terminal-status").inner_text().strip()
        cnt = wait_loaded_bricks(page)
        new_rev = page.get_by_test_id("header-scene-revision").inner_text().strip()
        ctx_exec.recorder.check_ne("new_scene_revision_settled", new_rev, prev_rev)
        ctx_exec.take_screenshot(page, "screenshot_generated", "03_generated_compact.png")

        box = page.locator("canvas").first.bounding_box()
        if box:
            cx, cy = box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 85, cy + 30, steps=8)
            page.mouse.up()
        ctx_exec.take_screenshot(page, "screenshot_after_orbit", "04_after_orbit.png")

        return ctx_exec.finalize(
            "PASS",
            expected_summary="Compact estimate displayed, job_id consistent across 3 tabs, new scene revision settled & orbited",
            observed_summary=f"job_id={active_jid}, pieces={cnt}, rev={new_rev}",
        )


def run_save_switch_document_during_write(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    order_variant: int = 0,
) -> Dict[str, Any]:
    """
    `UAT-013` / `save.switch-document-during-write`:
      1. Delayed `Save MPD As…` on 87-pc Document A while opening 94-pc Document B (`holdNextClose` vs `holdNextWrite` by `order_variant`).
      2. Equal-piece-count (`87` pcs) different-color Document B2 (`71->1`, `15->14`) cross-document Save As check.
      3. Same-document edit-during-save retaining BOTH first and second `.mpd` writes on disk with raw + canonical SHA-256s!
      4. Save picker cancellation (`AbortError`) preserving dirty `*` indicator and unsaved edits.
      5. Fresh browser context reopen verifying distinguishing part, color, and pose on saved outputs.
    """
    stamped_airplane_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    restart_94_raw = build_restart_94_mpd()
    stamped_94, _ = stamp_persistent_instance_tags(restart_94_raw)
    recolored_87_raw = build_recolored_87_mpd(stamped_airplane_87)
    stamped_recolored_87, _ = stamp_persistent_instance_tags(recolored_87_raw)

    restart_94_path = ctx_exec.att_dir / "restart-original-94.mpd"
    restart_94_path.write_text(restart_94_raw, encoding="utf-8")
    ctx_exec.register_artifact("input_doc_b_94_mpd", restart_94_path, producing_step="prepare_inputs")

    recolored_87_path = ctx_exec.att_dir / "recolored-control-87.mpd"
    recolored_87_path.write_text(recolored_87_raw, encoding="utf-8")
    ctx_exec.register_artifact("input_doc_b2_same_count_mpd", recolored_87_path, producing_step="prepare_inputs")

    hold_write_stage = (order_variant % 2) == 1
    with ctx_exec.browser_context(new_opfs_or_handle_picker_context(browser, width, method=ctx_exec.planned_cell.cell_key.evidence_method)) as ctx13:
        p13 = ctx13.new_page()
        ctx_exec.bind_active_page(p13)
        p13.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p13, 5)

        # Subcase 1: Open 87-pc A -> Save MPD As (held at write or close) -> Open 94-pc B -> release A -> Save B
        open_file_via_chooser(p13, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(p13, 87)
        p13.evaluate(
            """({ holdWrite }) => {
              window.__UAT013_RACE__.nextNames = ['original-copy.mpd', 'doc-b-saved.mpd'];
              window.__UAT013_RACE__.holdNextWrite = Boolean(holdWrite);
              window.__UAT013_RACE__.holdNextClose = !Boolean(holdWrite);
            }""",
            {"holdWrite": hold_write_stage},
        )
        p13.get_by_test_id("btn-save-as-model").click()
        p13.wait_for_function(
            "() => (window.__UAT013_RACE__.pendingCloseResolvers.length + window.__UAT013_RACE__.pendingWriteResolvers.length) === 1",
            timeout=10000,
        )
        ctx_exec.checkpoint("save_as_a_held_barrier", stage="write" if hold_write_stage else "close")

        open_file_via_chooser(p13, restart_94_path)
        wait_loaded_bricks(p13, 94)
        if (order_variant % 3) == 2:
            p13.get_by_test_id("workspace-tab-inspect").click()
            p13.get_by_test_id("workspace-tab-build").click()

        p13.evaluate("() => window.__UAT013_RACE__.releaseAllCloses()")
        p13.wait_for_function(
            "() => window.__UAT013_RACE__.events.includes('closed:original-copy.mpd')",
            timeout=10000,
        )
        events = p13.evaluate("() => window.__UAT013_RACE__.events")
        held = ("holding_write:" if hold_write_stage else "holding_close:") + "original-copy.mpd"
        ctx_exec.recorder.check_true("held_save_released_after_competing_open",
                                    held in events and events.index(held) < events.index("closed:original-copy.mpd"),
                                    observed=events)
        ctx_exec.checkpoint("save_as_a_released_after_open_b")

        badge_after_a_close = p13.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.recorder.check_eq("doc_b_badge_preserved_on_late_save_as", badge_after_a_close, "restart-original-94.mpd")
        expect(p13.get_by_test_id("doc-dirty-indicator")).to_have_count(0)
        p13_race = ctx_exec.take_screenshot(p13, "screenshot_doc_b_unaffected", "01_doc_b_unaffected_after_late_save_as_a.png")

        p13.get_by_test_id("btn-save-model").click()
        expect(p13.get_by_test_id("doc-filename-badge")).to_have_text("doc-b-saved.mpd", timeout=10000)

        saved_a_txt = p13.evaluate("() => window.__UAT013_RACE__.readSavedText('original-copy.mpd')")
        saved_b_txt = p13.evaluate("() => window.__UAT013_RACE__.readSavedText('doc-b-saved.mpd')")
        saved_a_out = ctx_exec.att_dir / "original-copy.mpd"
        saved_b_out = ctx_exec.att_dir / "doc-b-saved.mpd"
        saved_a_out.write_bytes(str(saved_a_txt).encode("utf-8"))
        saved_b_out.write_bytes(str(saved_b_txt).encode("utf-8"))
        ctx_exec.register_artifact("saved_mpd_doc_a", saved_a_out, producing_step="save_as_doc_a")
        ctx_exec.register_artifact("saved_mpd_doc_b", saved_b_out, producing_step="save_doc_b")

        or_a = verify_mpd_document_identity_oracle(saved_a_out, stamped_airplane_87, label="doc_a")
        or_b = verify_mpd_document_identity_oracle(saved_b_out, stamped_94, label="doc_b")
        ctx_exec.recorder.check_true("doc_a_copy_matches_airplane_87", or_a["passed"], observed=or_a)
        ctx_exec.recorder.check_true("doc_b_saved_matches_doc_b_not_a", or_b["passed"], observed=or_b)

        # Subcase 2: Equal-count (87-pc) different-color pair (`color-a.mpd` vs `color-b2.mpd`)
        open_file_via_chooser(p13, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(p13, 87)
        p13.evaluate(
            """() => {
              window.__UAT013_RACE__.nextNames = ['color-a-87.mpd', 'color-b2-87.mpd'];
              window.__UAT013_RACE__.holdNextClose = true;
            }"""
        )
        p13.get_by_test_id("btn-save-as-model").click()
        p13.wait_for_function("() => window.__UAT013_RACE__.pendingCloseResolvers.length === 1", timeout=10000)
        open_file_via_chooser(p13, recolored_87_path)
        wait_loaded_bricks(p13, 87)
        p13.evaluate("() => window.__UAT013_RACE__.releaseAllCloses()")
        p13.wait_for_function("() => window.__UAT013_RACE__.events.includes('closed:color-a-87.mpd')", timeout=10000)
        p13.get_by_test_id("btn-save-model").click()
        expect(p13.get_by_test_id("doc-filename-badge")).to_have_text("color-b2-87.mpd", timeout=10000)

        col_a_out = ctx_exec.att_dir / "color-a-87.mpd"
        col_b2_out = ctx_exec.att_dir / "color-b2-87.mpd"
        col_a_out.write_bytes(str(p13.evaluate("() => window.__UAT013_RACE__.readSavedText('color-a-87.mpd')")).encode("utf-8"))
        col_b2_out.write_bytes(str(p13.evaluate("() => window.__UAT013_RACE__.readSavedText('color-b2-87.mpd')")).encode("utf-8"))
        ctx_exec.register_artifact("saved_mpd_same_count_a", col_a_out, producing_step="same_count_color_race")
        ctx_exec.register_artifact("saved_mpd_same_count_b2", col_b2_out, producing_step="same_count_color_race")

        or_col_a = verify_mpd_document_identity_oracle(col_a_out, stamped_airplane_87, label="same_count_a")
        or_col_b2 = verify_mpd_document_identity_oracle(col_b2_out, stamped_recolored_87, label="same_count_b2")
        cross_check_b2_vs_a = verify_mpd_document_identity_oracle(col_b2_out, stamped_airplane_87, label="neg_check")
        ctx_exec.recorder.check_true(
            "same_count_color_variant_distinguished",
            or_col_a["passed"] and or_col_b2["passed"] and (not cross_check_b2_vs_a["passed"]),
            observed={"a_ok": or_col_a["passed"], "b2_ok": or_col_b2["passed"], "cross_mismatch": cross_check_b2_vs_a["mismatch_kind"]},
        )

        # Subcase 3: Same-document edit-during-save -> retain BOTH first write AND second write MPDs!
        open_file_via_chooser(p13, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(p13, 87)
        p13.evaluate(
            """() => {
              window.__UAT013_RACE__.nextNames = ['same-doc-edit.mpd'];
              window.__UAT013_RACE__.holdNextClose = true;
            }"""
        )
        p13.get_by_test_id("btn-save-model").click()
        p13.wait_for_function("() => window.__UAT013_RACE__.pendingCloseResolvers.length === 1", timeout=10000)

        edited_same_doc = stamped_airplane_87.replace("\n1 71 ", "\n1 14 ", 1)
        p13.get_by_test_id("workspace-tab-inspect").click()
        p13.get_by_test_id("mpd-raw-textarea").fill(edited_same_doc)
        p13.get_by_test_id("workspace-tab-build").click()

        p13.evaluate("() => window.__UAT013_RACE__.releaseAllCloses()")
        p13.wait_for_function("() => window.__UAT013_RACE__.events.includes('closed:same-doc-edit.mpd')", timeout=10000)
        expect(p13.get_by_test_id("doc-dirty-indicator")).to_be_visible()

        first_same_txt = str(p13.evaluate("() => window.__UAT013_RACE__.readSavedText('same-doc-edit.mpd')"))
        first_same_out = ctx_exec.att_dir / "same-doc-first-write.mpd"
        first_same_out.write_bytes(first_same_txt.encode("utf-8"))
        ctx_exec.register_artifact("saved_mpd_same_doc_first", first_same_out, producing_step="same_doc_first_save")

        # Subcase 4: Cancel save picker (`AbortError`) on dirty copy -> dirty indicator & edit survive!
        p13.evaluate("() => { window.__UAT013_RACE__.abortNextPicker = true; }")
        p13.get_by_test_id("btn-save-as-model").click()
        p13.wait_for_function("() => window.__UAT013_RACE__.events.includes('picker_aborted')", timeout=5000)
        dirty_survived_cancel = p13.get_by_test_id("doc-dirty-indicator").is_visible()
        err_banner_count = p13.get_by_test_id("file-error-banner").count()
        ctx_exec.recorder.check_true(
            "cancelled_picker_preserves_dirty_work",
            dirty_survived_cancel and err_banner_count == 0,
            observed={"dirty_visible": dirty_survived_cancel, "error_banners": err_banner_count},
        )

        # Complete second Save on `same-doc-edit.mpd` reusing active handle without opening picker!
        calls_before = int(p13.evaluate("() => window.__UAT013_RACE__.pickerCalls.length"))
        p13.get_by_test_id("btn-save-model").click()
        expect(p13.get_by_test_id("doc-dirty-indicator")).to_have_count(0, timeout=10000)
        calls_after = int(p13.evaluate("() => window.__UAT013_RACE__.pickerCalls.length"))
        second_same_txt = str(p13.evaluate("() => window.__UAT013_RACE__.readSavedText('same-doc-edit.mpd')"))
        second_same_out = ctx_exec.att_dir / "same-doc-second-write.mpd"
        second_same_out.write_bytes(second_same_txt.encode("utf-8"))
        ctx_exec.register_artifact("saved_mpd_same_doc_second", second_same_out, producing_step="same_doc_second_save")

        or_first = verify_mpd_document_identity_oracle(first_same_out, stamped_airplane_87, label="same_doc_first")
        or_second = verify_mpd_document_identity_oracle(second_same_out, edited_same_doc, label="same_doc_second")
        ctx_exec.recorder.check_true(
            "same_doc_first_and_second_writes_retained_and_distinct",
            or_first["passed"]
            and or_second["passed"]
            and (or_first["canonical_mpd_sha256"] != or_second["canonical_mpd_sha256"])
            and (calls_after == calls_before),
            observed={
                "first_ok": or_first["passed"],
                "second_ok": or_second["passed"],
                "reused_handle": calls_after == calls_before,
            },
        )
        backend_used = str(p13.evaluate("() => window.__UAT013_RACE__.backend"))
        ctx_exec.environment_proof.observed_picker_backend = backend_used
        expected_backend = ("OPFS_FILESYSTEM_FILE_HANDLE" if ctx_exec.planned_cell.cell_key.evidence_method == "chromium_opfs"
                            else "WRITABLE_HANDLE_SHIM")
        ctx_exec.recorder.check_eq("observed_picker_backend_matches_plan", backend_used, expected_backend)
        p13_edit = ctx_exec.take_screenshot(p13, "screenshot_same_doc_resaved", "02_same_doc_edit_resaved_clean.png")

    # Subcase 5: Reopen saved files in a fresh session and check distinguishing part, color, and pose!
    with ctx_exec.browser_context(new_download_context(browser, width)) as ctx_re:
        p_re = ctx_re.new_page()
        ctx_exec.bind_active_page(p_re)
        p_re.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_re, 5)
        open_file_via_chooser(p_re, saved_a_out)
        wait_loaded_bricks(p_re, 87)
        p_re.get_by_test_id("workspace-tab-inspect").click()
        re_a_sig = extract_mpd_signature(p_re.get_by_test_id("mpd-raw-textarea").input_value())
        p_re.get_by_test_id("workspace-tab-build").click()

        open_file_via_chooser(p_re, second_same_out)
        wait_loaded_bricks(p_re, 87)
        p_re.get_by_test_id("workspace-tab-inspect").click()
        re_s2_sig = extract_mpd_signature(p_re.get_by_test_id("mpd-raw-textarea").input_value())

        reopen_ok = (re_a_sig == extract_mpd_signature(stamped_airplane_87)) and (
            re_s2_sig == extract_mpd_signature(edited_same_doc)
        )
        ctx_exec.recorder.check_true(
            "reopened_files_match_distinguishing_part_color_pose",
            reopen_ok,
            observed={"a_match": re_a_sig == extract_mpd_signature(stamped_airplane_87), "s2_match": re_s2_sig == extract_mpd_signature(edited_same_doc)},
        )

    # Record BOTH exact raw file SHA-256s AND canonical_mpd_sha256s (`P0` finding #4 + `test_z5` compatibility)!
    a_raw_b = saved_a_out.read_bytes()
    b_raw_b = saved_b_out.read_bytes()
    s1_raw_b = first_same_out.read_bytes()
    s2_raw_b = second_same_out.read_bytes()
    byte_checks = {
        "doc_a_copy_raw_sha256": sha256_bytes(a_raw_b),
        "doc_b_saved_raw_sha256": sha256_bytes(b_raw_b),
        "same_doc_first_raw_sha256": sha256_bytes(s1_raw_b),
        "same_doc_second_raw_sha256": sha256_bytes(s2_raw_b),
        "doc_a_copy_sha256": canonical_mpd_sha256_from_bytes(a_raw_b) or "",
        "expected_airplane_87_sha256": canonical_mpd_sha256_from_bytes(stamped_airplane_87.encode("utf-8")) or "",
        "doc_b_saved_sha256": canonical_mpd_sha256_from_bytes(b_raw_b) or "",
        "expected_restart_94_sha256": canonical_mpd_sha256_from_bytes(stamped_94.encode("utf-8")) or "",
        "same_doc_resaved_sha256": canonical_mpd_sha256_from_bytes(s2_raw_b) or "",
        "expected_same_doc_edited_sha256": canonical_mpd_sha256_from_bytes(edited_same_doc.encode("utf-8")) or "",
    }
    return ctx_exec.finalize(
        "PASS",
        expected_summary="A copy retains 87-pc SHA, B & same-count B2 save to own handles, both same-doc writes retained, cancel keeps *",
        observed_summary=(
            f"backend={backend_used}, a_raw={byte_checks['doc_a_copy_raw_sha256'][:12]}, "
            f"b_raw={byte_checks['doc_b_saved_raw_sha256'][:12]}, same_doc_dirty_preserved=True, picker_cancel_safe=True"
        ),
        byte_check_sha256=byte_checks,
        extra_fields={"legacy_evidence_paths": [p13_race, p13_edit, saved_a_out, saved_b_out, first_same_out, second_same_out]},
    )


def run_save_rejected_open_clean_and_dirty(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    orig_bytes = AIRPLANE_87_FIXTURE.read_bytes()
    orig_sha = sha256_bytes(orig_bytes)
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    stamped_87_sha = sha256_bytes(stamped_87.encode("utf-8"))

    disk_copy = ctx_exec.att_dir / "airplane_disk_copy.mpd"
    disk_copy.write_bytes(orig_bytes)
    ctx_exec.register_artifact("input_disk_copy_mpd", disk_copy, producing_step="prepare_inputs")

    bad_ldr = ctx_exec.att_dir / "malformed_open.ldr"
    bad_ldr.write_text("1 15 0 0 0 1 0\nmalformed_rejected_line\n", encoding="utf-8")
    ctx_exec.register_artifact("input_malformed_ldr", bad_ldr, producing_step="prepare_inputs")

    bad_zip = ctx_exec.att_dir / "corrupt.mixer.zip"
    bad_zip.write_bytes(b"NOT_A_VALID_ZIP_ARCHIVE")
    ctx_exec.register_artifact("input_corrupt_zip", bad_zip, producing_step="prepare_inputs")

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, disk_copy)
        wait_loaded_bricks(page, 87)

        # Clean rejected Open (.ldr + .mixer.zip) -> Save MPD
        open_file_via_chooser(page, bad_ldr)
        expect(page.get_by_test_id("file-error-banner")).to_be_visible(timeout=10000)
        p_err = ctx_exec.take_screenshot(page, "screenshot_rejected_open_banner", "01_rejected_ldr_banner.png")
        page.get_by_test_id("btn-dismiss-error").click()

        open_file_via_chooser(page, bad_zip)
        expect(page.get_by_test_id("file-error-banner")).to_be_visible(timeout=10000)
        page.get_by_test_id("btn-dismiss-error").click()

        with page.expect_download(timeout=15000) as dl_clean:
            page.get_by_test_id("btn-save-model").click()
        saved_clean = ctx_exec.att_dir / "saved_after_clean_rejected_open.mpd"
        dl_clean.value.save_as(saved_clean)
        ctx_exec.register_artifact("saved_mpd_clean_after_reject", saved_clean, producing_step="save_clean_after_reject")

        clean_saved_sha = sha256_bytes(saved_clean.read_bytes())
        disk_after_sha = sha256_bytes(disk_copy.read_bytes())
        ctx_exec.recorder.check_eq("clean_saved_raw_sha256_matches_stamped_airplane", clean_saved_sha, stamped_87_sha)
        ctx_exec.recorder.check_eq("original_disk_copy_untouched_sha256", disk_after_sha, orig_sha)

        # Dirty edited model + rejected Open -> Save MPD
        dirty_mpd_expected = stamped_87.replace("\n1 71 ", "\n1 14 ", 1)
        dirty_expected_sha = sha256_bytes(dirty_mpd_expected.encode("utf-8"))
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(dirty_mpd_expected)
        expect(page.get_by_test_id("doc-dirty-indicator")).to_be_visible()
        page.get_by_test_id("workspace-tab-build").click()

        open_file_via_chooser(page, bad_ldr, discard_dirty=True)
        expect(page.get_by_test_id("file-error-banner")).to_be_visible(timeout=10000)
        page.get_by_test_id("btn-dismiss-error").click()
        expect(page.get_by_test_id("doc-dirty-indicator")).to_be_visible()

        with page.expect_download(timeout=15000) as dl_dirty:
            page.get_by_test_id("btn-save-model").click()
        saved_dirty = ctx_exec.att_dir / "saved_after_dirty_rejected_open.mpd"
        dl_dirty.value.save_as(saved_dirty)
        ctx_exec.register_artifact("saved_mpd_dirty_after_reject", saved_dirty, producing_step="save_dirty_after_reject")

        dirty_saved_sha = sha256_bytes(saved_dirty.read_bytes())
        ctx_exec.recorder.check_eq("dirty_saved_raw_sha256_matches_edited_airplane", dirty_saved_sha, dirty_expected_sha)
        no_leak = ("malformed_rejected_line" not in saved_clean.read_text(encoding="utf-8")) and (
            "malformed_rejected_line" not in saved_dirty.read_text(encoding="utf-8")
        )
        ctx_exec.recorder.check_true("zero_rejected_text_leakage", no_leak)

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_re:
        page_re = bctx_re.new_page()
        ctx_exec.bind_active_page(page_re)
        page_re.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page_re, 5)
        open_file_via_chooser(page_re, saved_clean)
        wait_loaded_bricks(page_re, 87)
        open_file_via_chooser(page_re, saved_dirty)
        reopened_cnt = wait_loaded_bricks(page_re, 87)
        page_re.get_by_test_id("workspace-tab-inspect").click()
        re_dirty_sig = extract_mpd_signature(page_re.get_by_test_id("mpd-raw-textarea").input_value())
        page_re.get_by_test_id("workspace-tab-build").click()
        p_re = ctx_exec.take_screenshot(page_re, "screenshot_reopened_fresh_context", "02_reopened_fresh_context_87.png")
        ctx_exec.recorder.check_eq(
            "fresh_context_reopen_verifies_part_color_pose",
            re_dirty_sig,
            extract_mpd_signature(dirty_mpd_expected),
        )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Clean & dirty saved MPDs match pre-Open SHA-256s 100%, disk copy untouched, fresh reopen verifies part/color/pose",
        observed_summary=f"clean_sha={clean_saved_sha[:12]}==expected, dirty_sha={dirty_saved_sha[:12]}==expected, reopened={reopened_cnt}/87",
        byte_check_sha256={
            "saved_after_rejected_open_sha256": clean_saved_sha,
            "expected_stamped_airplane_sha256": stamped_87_sha,
            "saved_dirty_after_rejected_open_sha256": dirty_saved_sha,
            "expected_dirty_airplane_sha256": dirty_expected_sha,
            "original_disk_fixture_sha256": disk_after_sha,
        },
        extra_fields={"legacy_evidence_paths": [p_err, saved_clean, saved_dirty, p_re]},
    )


def run_save_dirty_refresh_and_guard(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    edited_txt = stamped_87.replace("\n1 71 ", "\n1 14 ", 1)
    expected_sha = sha256_bytes(edited_txt.encode("utf-8"))

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(page, 87)

        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(edited_txt)
        page.get_by_test_id("workspace-tab-build").click()
        expect(page.get_by_test_id("doc-filename-badge")).to_contain_text("airplane_tabletop_87.mpd")
        expect(page.get_by_test_id("doc-dirty-indicator")).to_be_visible(timeout=5000)

        ctx_exec.checkpoint("browser_reload_f5")
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_test_id("doc-filename-badge")).to_contain_text("airplane_tabletop_87.mpd", timeout=10000)
        expect(page.get_by_test_id("doc-dirty-indicator")).to_be_visible(timeout=10000)
        ctx_exec.recorder.check_true(
            "filename_and_dirty_asterisk_survive_reload",
            page.get_by_test_id("doc-dirty-indicator").is_visible(),
        )
        p_reload = ctx_exec.take_screenshot(page, "screenshot_after_reload_dirty", "01_after_f5_reload_dirty_preserved.png")

        page.get_by_test_id("btn-open-model").click()
        expect(page.get_by_test_id("unsaved-changes-guard")).to_be_visible(timeout=5000)
        page.get_by_test_id("btn-guard-cancel").click()
        expect(page.get_by_test_id("unsaved-changes-guard")).to_be_hidden()
        ctx_exec.recorder.check_true(
            "unsaved_changes_guard_blocks_open_on_cancel",
            "airplane_tabletop_87.mpd" in page.get_by_test_id("doc-filename-badge").inner_text(),
        )

        with page.expect_download(timeout=15000) as dl11:
            page.get_by_test_id("btn-save-model").click()
        saved_11 = ctx_exec.att_dir / "saved_edited_after_refresh.mpd"
        dl11.value.save_as(saved_11)
        ctx_exec.register_artifact("saved_mpd_edited_after_refresh", saved_11, producing_step="save_after_refresh")
        sha_11 = sha256_bytes(saved_11.read_bytes())
        ctx_exec.recorder.check_eq("saved_edited_mpd_raw_sha256_matches_mutation", sha_11, expected_sha)

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_re:
        p_re = bctx_re.new_page()
        ctx_exec.bind_active_page(p_re)
        p_re.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(p_re, 5)
        open_file_via_chooser(p_re, saved_11)
        wait_loaded_bricks(p_re, 87)
        p_re.get_by_test_id("workspace-tab-inspect").click()
        re_sig = extract_mpd_signature(p_re.get_by_test_id("mpd-raw-textarea").input_value())
        ctx_exec.recorder.check_eq(
            "fresh_reopen_preserves_mutated_color_and_pose",
            re_sig,
            extract_mpd_signature(edited_txt),
        )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Filename airplane_tabletop_87.mpd and dirty * survive F5; guard blocks Open; Save writes edited bytes",
        observed_summary=f"post_reload_badge='airplane_tabletop_87.mpd *', guard_shown=True, edited_sha256={sha_11[:16]}",
        byte_check_sha256={"saved_edited_sha256": sha_11, "expected_edited_sha256": expected_sha},
        extra_fields={"legacy_evidence_paths": [p_reload, saved_11]},
    )


def run_restart_starter_sync_409_and_competing_writer(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    order_variant: int = 0,
) -> Dict[str, Any]:
    """
    `UAT-003` / `restart.starter-sync-409-and-competing-writer`:
      - Holds the genuine starter response in the browser until the competing document opens.
      - Holds initial starter `POST /api/session/*/sync`, observes competing Open (`Loaded 87 of 87`), releases
        the held starter sync, awaits `SYNCED` state on the 87-piece revision, and verifies saved bytes match 87-pc airplane!
      - Commits an external competing writer revision, edits locally, verifies conflict banner preserves remote
        revision AND clicks `Save local copy As…` (`banner-btn-save-conflict-copy`) to recover the local edit to its own copy!
    """
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    stamped_87_sha = sha256_bytes(stamped_87.encode("utf-8"))

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)

        # Hold the response in the browser. Blocking a synchronous Playwright route
        # handler also blocks the driver that must open the competing document.
        page.add_init_script("""
            const originalFetch = window.fetch.bind(window);
            const gate = window.__starterSync = {events: [], release: null};
            window.fetch = async (input, init) => {
                const response = await originalFetch(input, init);
                if (gate.release || init?.method !== 'POST' ||
                    !new URL(input, location.href).pathname.endsWith('/sync') ||
                    !JSON.parse(init.body).mpd_text?.includes('0 FILE courtyard_keep.ldr') ||
                    !response.ok) return response;
                // Buffer the genuine response before Open cancels the starter request.
                const buffered = new Response(await response.arrayBuffer(), {
                    status: response.status, headers: response.headers
                });
                await new Promise(resolve => {
                    gate.release = resolve;
                    gate.events.push('starter_response_held');
                });
                gate.events.push('starter_response_delivered');
                return buffered;
            };
        """)
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_function("() => window.__starterSync.release !== null", timeout=10000)
        ctx_exec.checkpoint("starter_sync_held_at_barrier")
        open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
        expect(page.get_by_test_id("doc-filename-badge")).to_contain_text(AIRPLANE_87_FIXTURE.name)
        if order_variant % 2 == 0:
            wait_loaded_bricks(page, 87)
        page.evaluate("""() => {
            const gate = window.__starterSync;
            gate.events.push('airplane_opened');
            gate.release();
        }""")
        page.wait_for_function("() => window.__starterSync.events.includes('starter_response_delivered')", timeout=5000)
        order = page.evaluate("() => window.__starterSync.events")
        ctx_exec.recorder.check_eq(
            "event_barrier_observed_open_before_starter_sync_release", order,
            ["starter_response_held", "airplane_opened", "starter_response_delivered"],
        )
        ctx_exec.checkpoint("starter_sync_released_after_open", order=order)
        loaded_03 = wait_loaded_bricks(page, 87)
        page.get_by_test_id("workspace-tab-inspect").click()
        expect(page.get_by_test_id("clock-state-session-sync")).to_have_text("SYNCED", timeout=10000)
        page.get_by_test_id("workspace-tab-build").click()
        expect(page.get_by_test_id("viewport-load-status-pill")).to_have_text("Loaded 87 of 87")

        with page.expect_download(timeout=15000) as dl03:
            page.get_by_test_id("btn-save-model").click()
        saved_03 = ctx_exec.att_dir / "saved_after_starter_sync_race.mpd"
        dl03.value.save_as(saved_03)
        ctx_exec.register_artifact("saved_mpd_after_starter_race", saved_03, producing_step="save_after_starter_race")
        saved_03_sha = sha256_bytes(saved_03.read_bytes())
        or_03 = verify_mpd_document_identity_oracle(saved_03, stamped_87, require_exact_raw_bytes=True, label="starter_race")
        ctx_exec.recorder.check_true("starter_race_saved_mpd_matches_87_airplane", or_03["passed"], observed=or_03)
        p03 = ctx_exec.take_screenshot(page, "screenshot_starter_race_preserved", "01_starter_race_preserved_87.png")

        # Part B: Genuine competing external writer `409` -> verify remote revision AND recover local edit via `Save local copy As…`!
        sid_03 = page.get_by_test_id("header-scene-id").inner_text().strip()
        st_json: Dict[str, Any] = {}
        for _ in range(30):
            st_raw = urllib.request.urlopen(f"{base_url}/api/session/{sid_03}/state", timeout=5).read()
            st_json = json.loads(st_raw.decode("utf-8"))
            if st_json.get("exists") is True:
                break
            time.sleep(0.05)

        ext_mpd = (
            "0 FILE external_writer.ldr\n"
            "0 !MIXER_INST ext1\n"
            "1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
            "0 NOFILE\n"
        )
        ext_req = urllib.request.Request(
            f"{base_url}/api/session/{sid_03}/sync",
            data=json.dumps(
                {
                    "mpd_text": ext_mpd,
                    "foundation_policy": "TABLE_FRICTION_ONLY",
                    "expected_base_revision": st_json["scene_revision"],
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        ext_sync_out = json.loads(urllib.request.urlopen(ext_req, timeout=5).read().decode("utf-8"))
        ext_rev = str(ext_sync_out["scene_revision"])

        local_edit_03 = stamped_87.replace("\n1 71 ", "\n1 14 ", 1)
        page.get_by_test_id("workspace-tab-inspect").click()
        page.get_by_test_id("mpd-raw-textarea").fill(local_edit_03)
        page.get_by_test_id("workspace-tab-build").click()
        expect(page.get_by_test_id("banner-competing-sync-conflict")).to_be_visible(timeout=10000)
        p03_conf = ctx_exec.take_screenshot(page, "screenshot_competing_conflict_banner", "02_competing_writer_conflict_banner.png")

        st_after = json.loads(urllib.request.urlopen(f"{base_url}/api/session/{sid_03}/state", timeout=5).read().decode("utf-8"))
        ctx_exec.recorder.check_eq("competing_writer_server_revision_preserved", st_after["scene_revision"], ext_rev)

        with page.expect_download(timeout=15000) as dl_conf_copy:
            page.get_by_test_id("banner-btn-save-conflict-copy").click()
        conflict_copy_path = ctx_exec.att_dir / "saved_conflict_local_copy.mpd"
        dl_conf_copy.value.save_as(conflict_copy_path)
        ctx_exec.register_artifact(
            "saved_mpd_conflict_local_copy", conflict_copy_path, producing_step="save_conflict_local_copy"
        )
        or_conf_copy = verify_mpd_document_identity_oracle(
            conflict_copy_path, local_edit_03, require_exact_raw_bytes=True, label="conflict_local_copy"
        )
        ctx_exec.recorder.check_true("local_conflict_copy_saved_with_user_edit", or_conf_copy["passed"], observed=or_conf_copy)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Held starter sync barrier preserves 87-pc airplane; competing writer preserves remote rev & recovers local copy",
        observed_summary=(
            f"rendered={loaded_03}/87, saved_bricks=87, competing_rev_preserved={ext_rev}, local_conflict_copy_verified=True"
        ),
        byte_check_sha256={
            "saved_resave_sha256": saved_03_sha,
            "expected_airplane_87_sha256": stamped_87_sha,
            "conflict_local_copy_sha256": sha256_bytes(conflict_copy_path.read_bytes()),
        },
        extra_fields={"legacy_evidence_paths": [p03, p03_conf, saved_03, conflict_copy_path]},
    )


def run_restart_same_store_service_restart(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
) -> Dict[str, Any]:
    """
    `restart.same-store-service-restart`:
      Spawns a dedicated `IsolatedStudioService`, opens 87-pc airplane, restarts the server process
      on the SAME port and `data_dir` while keeping the Studio browser tab open, edits brick color,
      saves `after-restart.mpd`, and reopens it in a fresh browser session checking distinguishing part,
      color, and pose (proving `after-restart.mpd` is NEVER the 5-piece starter!).
    """
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    edited_post_restart = stamped_87.replace("\n1 71 ", "\n1 4 ", 1)

    dedicated_store = ctx_exec.att_dir / "_restart_store"
    srv = IsolatedStudioService(data_dir=dedicated_store)
    try:
        health = srv.start()
        if health["candidate_digest"] != ctx_exec.environment_proof.candidate_digest:
            raise RuntimeError("Restart service candidate differs from the planned target")
        ctx_exec.environment_proof.observed_origin = srv.base_url
        ctx_exec.environment_proof.effective_ai_ldraw_data_dir = safe_display_path(dedicated_store)
        ctx_exec.environment_proof.effective_mixer_data_dir = safe_display_path(dedicated_store)
        ctx_exec.environment_proof.service_store_temperature = "FRESH_DISPOSABLE_PROCESS_AND_STORE"
        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
            page = bctx.new_page()
            ctx_exec.bind_active_page(page, service_log_reader=srv.read_log_tail)
            page.goto(srv.base_url, wait_until="domcontentloaded")
            wait_loaded_bricks(page, 5)
            open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
            wait_loaded_bricks(page, 87)
            page.get_by_test_id("workspace-tab-inspect").click()
            expect(page.get_by_test_id("clock-state-session-sync")).to_have_text("SYNCED", timeout=10000)
            rev_before = page.get_by_test_id("diag-clock-server-revision").inner_text().strip()
            page.get_by_test_id("workspace-tab-build").click()
            ctx_exec.take_screenshot(page, "screenshot_before_restart", "01_before_service_restart_87.png")

            # Restart ONLY the Studio server process with the exact same `data_dir` and port while tab stays open!
            ctx_exec.checkpoint("restarting_studio_service_same_store", data_dir=str(dedicated_store))
            uploads = dedicated_store / "jobs" / "uploads"
            store_before = uploads.stat()
            before_pid = srv.proc.pid
            before_origin = srv.base_url
            restarted_health = srv.restart_same_store()
            store_after = uploads.stat()
            ctx_exec.recorder.check_true(
                "service_restarted_on_same_data_dir",
                restarted_health.get("candidate_digest") == health["candidate_digest"]
                and srv.base_url == before_origin and srv.proc.pid != before_pid
                and (store_before.st_dev, store_before.st_ino) == (store_after.st_dev, store_after.st_ino),
                observed={"origin": srv.base_url, "pid_before": before_pid, "pid_after": srv.proc.pid,
                          "uploads_inode_before": store_before.st_ino, "uploads_inode_after": store_after.st_ino},
            )

            # Confirm open tab still displays 87-piece airplane (never replaced by 5-piece starter!)
            expect(page.get_by_test_id("viewport-load-status-pill")).to_have_text("Loaded 87 of 87")
            ctx_exec.recorder.check_eq(
                "open_tab_preserved_87_piece_scene_across_restart",
                page.get_by_test_id("viewport-load-status-pill").inner_text().strip(),
                "Loaded 87 of 87",
            )

            # Edit brick color, confirm session sync succeeds against restarted same-store service, then Save MPD!
            page.get_by_test_id("workspace-tab-inspect").click()
            page.get_by_test_id("mpd-raw-textarea").fill(edited_post_restart)
            expect(page.get_by_test_id("clock-state-session-sync")).to_have_text("SYNCED", timeout=10000)
            rev_after = page.get_by_test_id("diag-clock-server-revision").inner_text().strip()
            page.get_by_test_id("workspace-tab-build").click()
            ctx_exec.take_screenshot(page, "screenshot_after_restart_edited", "02_after_restart_edited_synced.png")

            with page.expect_download(timeout=15000) as dl_after:
                page.get_by_test_id("btn-save-model").click()
            after_mpd = ctx_exec.att_dir / "after-restart.mpd"
            dl_after.value.save_as(after_mpd)
            ctx_exec.register_artifact("saved_mpd_after_service_restart", after_mpd, producing_step="save_after_restart")

            or_after = verify_mpd_document_identity_oracle(
                after_mpd, edited_post_restart, require_exact_raw_bytes=True, label="after_restart_mpd"
            )
            ctx_exec.recorder.check_true("resaved_mpd_contains_post_restart_edit_not_starter", or_after["passed"], observed=or_after)

        # Reopen `after-restart.mpd` in a fresh browser session against the restarted service!
        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_re:
            p_re = bctx_re.new_page()
            ctx_exec.bind_active_page(p_re)
            p_re.goto(srv.base_url, wait_until="domcontentloaded")
            wait_loaded_bricks(p_re, 5)
            open_file_via_chooser(p_re, after_mpd)
            re_cnt = wait_loaded_bricks(p_re, 87)
            p_re.get_by_test_id("workspace-tab-inspect").click()
            re_sig = extract_mpd_signature(p_re.get_by_test_id("mpd-raw-textarea").input_value())
            p_re.get_by_test_id("workspace-tab-build").click()
            ctx_exec.take_screenshot(p_re, "screenshot_reopened_after_restart", "03_reopened_after_restart_87.png")
            ctx_exec.recorder.check_true(
                "fresh_reopen_verifies_87_pieces_and_edited_color",
                re_cnt == 87 and re_sig == extract_mpd_signature(edited_post_restart) and rev_after != rev_before,
                observed={"pieces": re_cnt, "rev_before": rev_before, "rev_after": rev_after},
            )
    finally:
        srv.stop()
        # Clean internal server directory so only indexed attempt artifacts remain in `ctx_exec.att_dir`!
        import shutil

        if dedicated_store.exists():
            shutil.rmtree(dedicated_store, ignore_errors=True)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Open tab survives real same-store service restart, syncs post-restart edit, and fresh reopen verifies 87-pc edit",
        observed_summary=f"rev={rev_before}->{rev_after}, after_restart_pieces=87, fresh_reopen_verified=True",
        byte_check_sha256={"after_restart_mpd_sha256": sha256_bytes(after_mpd.read_bytes())},
    )
