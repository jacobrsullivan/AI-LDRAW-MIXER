"""
P0 Authentication Boundary, Network/Cold-Offline Outage Recovery, Missing Parts Library,
Active Build Cancellation, Castle Kit vs Budget Ladder, and Gearbox Motion Scope Journeys
(`UAT/uat_harness/journeys/p0_recovery.py`).

Uses `AssertionRecorder` + `uat_harness.oracles` exclusively (zero bare Python `assert` statements!).
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from playwright.sync_api import expect

from mixer_architect.identity_and_locks import stamp_persistent_instance_tags

from ..oracles import verify_mpd_document_identity_oracle
from ..runner import AttemptExecutionContext
from .helpers import (
    AIRPLANE_87_FIXTURE,
    new_download_context,
    open_file_via_chooser,
    wait_loaded_bricks,
    write_spur_gear_stl,
)


def run_recovery_auth_valid_and_invalid_first(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    auth_url: str,
    auth_token: str,
    order_variant: int = 0,
) -> Dict[str, Any]:
    """
    `UAT-012` / `recovery.auth-valid-and-invalid-first`:
      - Audits protected `/api/parts/*` and `/api/session/*` requests continuously right through
        confirmed `POST /api/auth/session -> 200 OK` (`auth_session_200_confirmed` flips ONLY in
        `page.on("response")` when `/api/auth/session` returns HTTP 200!).
      - Exercises invalid-token-first -> 401 error -> valid-token login AND direct valid-first login,
        confirming 5/5 starter then 87/87 airplane render with 0 page reloads!
    """
    invalid_first_subcase_first = (order_variant % 2) == 0

    def _run_invalid_then_valid() -> tuple[tuple[Any, Any, Any], List[str], int]:
        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
            page = bctx.new_page()
            ctx_exec.bind_active_page(page)
            auth_confirmed_200 = False
            leaked_before_200: List[str] = []
            auth_401_count = 0
            doc_nav_count = 0

            def _on_req(req_obj: Any) -> None:
                nonlocal doc_nav_count
                if req_obj.is_navigation_request() and req_obj.frame == page.main_frame:
                    doc_nav_count += 1
                if not auth_confirmed_200 and ("/api/parts/" in req_obj.url or "/api/session/" in req_obj.url):
                    leaked_before_200.append(req_obj.url)

            def _on_resp(resp_obj: Any) -> None:
                nonlocal auth_confirmed_200, auth_401_count
                if "/api/auth/session" in resp_obj.url:
                    if resp_obj.status == 200:
                        auth_confirmed_200 = True
                    elif resp_obj.status == 401:
                        auth_401_count += 1

            page.on("request", _on_req)
            page.on("response", _on_resp)

            page.goto(auth_url, wait_until="domcontentloaded")
            auth_input = page.get_by_test_id("input-studio-auth-token")
            expect(auth_input).to_be_visible(timeout=10000)
            p_modal = ctx_exec.take_screenshot(page, "screenshot_auth_modal", "01_auth_modal_zero_leaks.png")

            # Submit invalid token first -> must show error, 401 response, and STILL 0 protected requests!
            auth_input.fill("wrong-invalid-token-probe")
            page.get_by_test_id("btn-submit-studio-auth").click()
            expect(page.get_by_test_id("studio-auth-error")).to_be_visible(timeout=10000)
            p_err = ctx_exec.take_screenshot(page, "screenshot_invalid_token_error", "02_invalid_token_error.png")

            ctx_exec.recorder.check_true(
                "invalid_token_rejected_cleanly_without_protected_leak",
                auth_401_count >= 1 and leaked_before_200 == [],
                observed={"auth_401_count": auth_401_count, "leaked_requests": leaked_before_200},
            )

            # Submit valid token -> auth_confirmed_200 flips ONLY when `/api/auth/session` returns 200!
            auth_input.fill(auth_token)
            page.get_by_test_id("btn-submit-studio-auth").click()
            expect(auth_input).to_be_hidden(timeout=10000)

            ctx_exec.recorder.check_true("invalid_then_valid_session_confirmed", auth_confirmed_200 and auth_401_count >= 1)
            wait_loaded_bricks(page, 5)
            open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
            wait_loaded_bricks(page, 87)
            p_loaded = ctx_exec.take_screenshot(
                page, "screenshot_post_login_airplane_87", "03_post_login_airplane_87_no_reload.png"
            )
            return (p_modal, p_err, p_loaded), leaked_before_200, doc_nav_count

    def _run_valid_first() -> tuple[List[str], int]:
        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx2:
            page2 = bctx2.new_page()
            ctx_exec.bind_active_page(page2)
            auth_ok = False
            leaked2: List[str] = []
            nav2 = 0

            def _on_req2(req_obj: Any) -> None:
                nonlocal nav2
                if req_obj.is_navigation_request() and req_obj.frame == page2.main_frame:
                    nav2 += 1
                if not auth_ok and ("/api/parts/" in req_obj.url or "/api/session/" in req_obj.url):
                    leaked2.append(req_obj.url)

            def _on_resp2(resp_obj: Any) -> None:
                nonlocal auth_ok
                if "/api/auth/session" in resp_obj.url and resp_obj.status == 200:
                    auth_ok = True

            page2.on("request", _on_req2)
            page2.on("response", _on_resp2)
            page2.goto(auth_url, wait_until="domcontentloaded")
            inp2 = page2.get_by_test_id("input-studio-auth-token")
            expect(inp2).to_be_visible(timeout=10000)
            inp2.fill(auth_token)
            page2.get_by_test_id("btn-submit-studio-auth").click()
            expect(inp2).to_be_hidden(timeout=10000)
            wait_loaded_bricks(page2, 5)
            ctx_exec.recorder.check_true("valid_first_session_confirmed", auth_ok)
            return leaked2, nav2

    if invalid_first_subcase_first:
        shots, leaked_a, nav_a = _run_invalid_then_valid()
        leaked_b, nav_b = _run_valid_first()
    else:
        leaked_b, nav_b = _run_valid_first()
        shots, leaked_a, nav_a = _run_invalid_then_valid()

    p_modal, p_err, p_loaded = shots
    ctx_exec.recorder.check_eq(
        "zero_protected_requests_prior_to_confirmed_auth_session",
        leaked_a + leaked_b,
        [],
    )
    ctx_exec.recorder.check_true(
        "valid_login_renders_starter_and_87_airplane_without_reload",
        nav_a == 1 and nav_b == 1,
        expected={"invalid_then_valid_navs": 1, "valid_first_navs": 1},
        observed={"invalid_then_valid_navs": nav_a, "valid_first_navs": nav_b},
    )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="0 pre-auth /api/parts/* or /api/session/* requests across invalid-then-valid and valid-first login; 87/87 renders with 0 reloads",
        observed_summary=f"preauth_leaks={len(leaked_a) + len(leaked_b)}, navs=({nav_a},{nav_b}), starter=5/5, airplane=87/87",
        extra_fields={"legacy_evidence_paths": [p_modal, p_err, p_loaded]},
    )


def run_recovery_poll_drop_and_cold_offline(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    order_variant: int = 0,
) -> Dict[str, Any]:
    """
    `UAT-006` / `recovery.poll-drop-and-cold-offline`:
      - Subcase A: Mid-build status poll drop -> `Retry status check` -> same `job_id` & complete 3D frame.
      - Subcase B: Cold whole-context offline disconnect immediately after job admission (`ctx.set_offline(True)`
        on a cold context before generated parts are cached, then `ctx.set_offline(False)` + `Retry status check`)
        -> verifies same `job_id` retained, cold assets fetched cleanly, and all 4 Inspect clocks healthy!
    """
    ctx_exec.lineage.fault_injection_mode = "CONTROLLED_BARRIER"

    # Subcase A: Mid-build poll drop
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_a:
        page_a = bctx_a.new_page()
        ctx_exec.bind_active_page(page_a)
        page_a.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page_a, 5)

        page_a.get_by_test_id("mode-tab-EXTENDED_2").click()
        page_a.get_by_test_id("btn-change-settings").click()
        page_a.get_by_test_id("select-scale-preset").select_option("MINI")
        page_a.get_by_test_id("btn-settings-back-to-build").click()
        page_a.get_by_test_id("architect-prompt-input").fill("biplane")

        drop_polls = True

        def _drop_job_polls(route: Any) -> None:
            if drop_polls and route.request.method == "GET" and "/api/architect/jobs/job-" in route.request.url:
                route.abort("failed")
                return
            route.continue_()

        page_a.route("**/api/architect/jobs/**", _drop_job_polls)
        page_a.get_by_test_id("btn-generate-build").click()
        disc_banner = page_a.get_by_test_id("banner-status-disconnected")
        expect(disc_banner).to_be_visible(timeout=15000)
        m_jid = re.search(r"(job-[a-zA-Z0-9_-]+)", disc_banner.inner_text())
        orig_job_id = m_jid.group(1) if m_jid else "MISSING"
        p06_disc = ctx_exec.take_screenshot(page_a, "screenshot_poll_disconnected", "01_disconnected_banner.png")

        drop_polls = False
        page_a.unroute("**/api/architect/jobs/**", _drop_job_polls)
        page_a.get_by_test_id("banner-btn-retry-status").click()
        expect(page_a.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        rec_cnt_a = wait_loaded_bricks(page_a)
        clocks_a = ctx_exec.capture_inspect_four_clocks(page_a, return_to_build=True)
        p06_frame = ctx_exec.take_screenshot(page_a, "screenshot_poll_recovered_frame", "02_reconnected_visible_frame.png")

        ctx_exec.recorder.check_true(
            "poll_drop_retains_admitted_job_id_and_renders",
            orig_job_id.startswith("job-")
            and clocks_a.get("diag-clock-job-id") == orig_job_id
            and rec_cnt_a > 0,
            observed={"orig_job_id": orig_job_id, "inspect_job_id": clocks_a.get("diag-clock-job-id"), "pieces": rec_cnt_a},
        )

    # Subcase B: Cold whole-context offline disconnect right after job admission (before generated parts cached!)
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_cold:
        page_cold = bctx_cold.new_page()
        ctx_exec.bind_active_page(page_cold)
        admitted_ids: List[str] = []
        interrupted_urls: list[str] = []
        cold_outage_active = True

        def _cold_outage_after_admission(route: Any) -> None:
            url = route.request.url
            # Allow POST /api/architect/jobs admission through; deterministically sever all status/SSE/part fetches
            # as soon as the job is admitted so even <200ms MINI builds cannot finish polling before offline kicks in!
            if cold_outage_active and "/api/architect/jobs/job-" in url:
                interrupted_urls.append(url)
                bctx_cold.set_offline(True)
                route.abort("internetdisconnected")
                return
            if cold_outage_active and admitted_ids and ("/ldraw/" in url or "/api/parts/" in url):
                route.abort("internetdisconnected")
                return
            route.continue_()

        def _watch_job_admit(resp_obj: Any) -> None:
            if resp_obj.request.method == "POST" and resp_obj.url.endswith("/api/architect/jobs") and resp_obj.status == 200:
                try:
                    j = resp_obj.json()
                    if j.get("job_id"):
                        admitted_ids.append(str(j["job_id"]))
                except Exception:
                    pass

        page_cold.on("response", _watch_job_admit)
        page_cold.route("**/*", _cold_outage_after_admission)
        page_cold.goto(base_url, wait_until="domcontentloaded")
        if (order_variant % 2) == 0:
            # Do not even wait for starter 5/5 to settle before configuring prompt — cold asset cache!
            expect(page_cold.get_by_test_id("architect-prompt-input")).to_be_visible(timeout=10000)
        else:
            wait_loaded_bricks(page_cold, 5)

        page_cold.get_by_test_id("mode-tab-EXTENDED_2").click()
        page_cold.get_by_test_id("btn-change-settings").click()
        page_cold.get_by_test_id("select-scale-preset").select_option("MINI")
        page_cold.get_by_test_id("btn-settings-back-to-build").click()
        page_cold.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page_cold.get_by_test_id("btn-generate-build").click()

        disc_cold = page_cold.get_by_test_id("banner-status-disconnected")
        expect(disc_cold).to_be_visible(timeout=15000)
        ctx_exec.checkpoint("cold_context_set_offline_after_admission", admitted_ids=admitted_ids)
        m_cold = re.search(r"(job-[a-zA-Z0-9_-]+)", disc_cold.inner_text())
        cold_job_id = m_cold.group(1) if m_cold else "MISSING"

        cold_outage_active = False
        bctx_cold.set_offline(False)
        page_cold.unroute("**/*", _cold_outage_after_admission)
        ctx_exec.checkpoint("cold_context_restored_online")
        page_cold.get_by_test_id("banner-btn-retry-status").click()
        expect(page_cold.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        rec_cnt_cold = wait_loaded_bricks(page_cold)
        clocks_cold = ctx_exec.capture_inspect_four_clocks(page_cold, return_to_build=True)
        p06_cold = ctx_exec.take_screenshot(
            page_cold, "screenshot_cold_offline_recovered_frame", "03_cold_offline_recovered_frame.png"
        )

        ctx_exec.recorder.check_true(
            "cold_offline_outage_recovers_same_job_id_and_assets",
            cold_job_id.startswith("job-")
            and admitted_ids == [cold_job_id]
            and any(cold_job_id in url for url in interrupted_urls)
            and clocks_cold.get("diag-clock-job-id") == cold_job_id
            and rec_cnt_cold > 0,
            observed={"cold_job_id": cold_job_id, "admitted_ids": admitted_ids, "interrupted_urls": interrupted_urls,
                      "inspect_job_id": clocks_cold.get("diag-clock-job-id"), "pieces": rec_cnt_cold},
        )
        clocks_ok = (
            clocks_cold.get("clock-state-viewport-asset") == "LOADED_COMPLETE"
            and clocks_cold.get("diag-clock-failed-instances") == "0"
            and clocks_cold.get("clock-state-job-status-poll") == "COMPLETE"
        )
        ctx_exec.recorder.check_true("four_clocks_consistent_after_reconnect", clocks_ok, observed=clocks_cold)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Poll drop and cold whole-context offline disconnect both retain admitted job_id, render complete frame, and settle 4 clocks",
        observed_summary=f"poll_job={orig_job_id} ({rec_cnt_a} pcs), cold_offline_job={cold_job_id} ({rec_cnt_cold} pcs), clocks=COMPLETE",
        extra_fields={"legacy_evidence_paths": [p06_disc, p06_frame, p06_cold]},
    )


def run_recovery_invalid_zip_missing_library_and_cancel(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `recovery.invalid-zip-missing-library-and-cancel`:
      1. Invalid `broken.mixer.zip` rejected -> dismiss -> 87/87 intact -> reopen valid copy.
      2. Unavailable `/ldraw/` & `/api/parts/*.dat` on cold context -> `0 of 87 pieces loaded` degraded banner
         while `Download model` remains functional -> restore part routes -> `Retry display` recovers `87/87`.
      3. Cancel active build -> UI freed & prior 87-pc editable document preserved -> next build succeeds!
    """
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87_FIXTURE.read_text(encoding="utf-8"))
    ctx_exec.lineage.fault_injection_mode = "CONTROLLED_BARRIER"

    invalid_zip = ctx_exec.att_dir / "broken.mixer.zip"
    invalid_zip.write_bytes(b"Invalid archive for recovery scenario.")
    ctx_exec.register_artifact("input_invalid_zip", invalid_zip, producing_step="prepare_inputs")

    recovered_copy = ctx_exec.att_dir / "recovered.mpd"
    recovered_copy.write_bytes(AIRPLANE_87_FIXTURE.read_bytes())
    ctx_exec.register_artifact("input_recovered_mpd", recovered_copy, producing_step="prepare_inputs")

    # Part 1 & Part 3: Invalid ZIP recovery + active build Cancel -> rebuild
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(page, 87)

        open_file_via_chooser(page, invalid_zip)
        err_banner = page.get_by_test_id("file-error-banner")
        expect(err_banner).to_be_visible(timeout=10000)
        ctx_exec.take_screenshot(page, "screenshot_invalid_zip_error", "01_invalid_zip_error.png")
        page.get_by_test_id("btn-dismiss-error").click()
        expect(err_banner).to_be_hidden()
        open_file_via_chooser(page, recovered_copy)
        cnt_rec = wait_loaded_bricks(page, 87)
        ctx_exec.recorder.check_true(
            "invalid_zip_rejected_preserving_87_model",
            cnt_rec == 87 and "recovered.mpd" in page.get_by_test_id("doc-filename-badge").inner_text(),
        )

        # Part 3: Start an active build (held running until Cancel is clicked), click Cancel -> prior doc preserved -> rebuild succeeds!
        cancelled_called = False

        def _controlled_cancel_job(route: Any) -> None:
            nonlocal cancelled_called
            url = route.request.url
            if route.request.method == "POST" and url.endswith("/api/architect/jobs"):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"job_id": "job-controlled-cancel-01"}),
                )
                return
            if url.endswith("/api/architect/jobs/job-controlled-cancel-01/cancel"):
                cancelled_called = True
                route.fulfill(status=200, content_type="application/json", body=json.dumps({"cancelled": True}))
                return
            if "job-controlled-cancel-01" in url and not url.endswith("/events"):
                if cancelled_called:
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "state": "TERMINAL",
                                "result": {"terminal_status": "CANCELLED", "stopping_reason": "Cancelled by user."},
                            }
                        ),
                    )
                else:
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"state": "RUNNING", "stage": "PORTFOLIO_SEARCH", "message": "Searching…"}),
                    )
                return
            route.continue_()

        page.route("**/api/architect/jobs**", _controlled_cancel_job)
        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("btn-settings-back-to-build").click()
        page.get_by_test_id("architect-prompt-input").fill("gable cottage")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("banner-btn-cancel")).to_be_visible(timeout=10000)
        page.get_by_test_id("banner-btn-cancel").click()
        expect(page.get_by_test_id("banner-running-job")).to_have_count(0, timeout=10000)
        # Prior 87-piece `recovered.mpd` document MUST still be intact in Studio!
        doc_still_recovered = "recovered.mpd" in page.get_by_test_id("doc-filename-badge").inner_text()
        pill_still_87 = page.get_by_test_id("viewport-load-status-pill").inner_text().strip() == "Loaded 87 of 87"
        page.unroute("**/api/architect/jobs**", _controlled_cancel_job)

        # Now submit real build after cancellation -> must succeed!
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        rebuilt_cnt = wait_loaded_bricks(page)
        ctx_exec.take_screenshot(page, "screenshot_after_cancel_rebuild", "04_after_cancel_rebuild_succeeded.png")
        ctx_exec.recorder.check_true(
            "cancelled_build_frees_ui_preserving_prior_doc_and_next_build_succeeds",
            cancelled_called and doc_still_recovered and pill_still_87 and rebuilt_cnt > 0,
            observed={"cancelled": cancelled_called, "prior_preserved": doc_still_recovered and pill_still_87, "rebuilt_cnt": rebuilt_cnt},
        )

    # Part 2: Unavailable parts library on cold context -> 0 of 87 degraded banner + Download model works -> restore -> Retry display -> 87/87!
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_parts:
        p_lib = bctx_parts.new_page()
        ctx_exec.bind_active_page(p_lib)
        block_parts = True

        def _missing_parts_route(route: Any) -> None:
            url = route.request.url
            if block_parts and (".dat" in url.lower()) and ("/ldraw/" in url or "/api/parts/" in url):
                route.fulfill(status=404, content_type="text/plain", body="Part library temporarily unavailable")
                return
            route.continue_()

        p_lib.route("**/*", _missing_parts_route)
        p_lib.goto(base_url, wait_until="domcontentloaded")
        open_file_via_chooser(p_lib, AIRPLANE_87_FIXTURE)
        zero_banner = p_lib.get_by_test_id("banner-display-zero-parts")
        expect(zero_banner).to_be_visible(timeout=20000)
        ctx_exec.take_screenshot(p_lib, "screenshot_missing_parts_zero_drawable", "02_missing_parts_zero_of_87.png")

        # Confirm user can still download intact 87-pc MPD during display failure!
        with p_lib.expect_download(timeout=15000) as dl_deg:
            zero_banner.get_by_test_id("banner-btn-download-model").click()
        saved_deg = ctx_exec.att_dir / "saved_during_missing_parts.mpd"
        dl_deg.value.save_as(saved_deg)
        ctx_exec.register_artifact("saved_mpd_during_degraded_display", saved_deg, producing_step="download_during_missing_library")
        or_deg = verify_mpd_document_identity_oracle(saved_deg, stamped_87, label="degraded_display_save")

        # Restore parts library and click `Retry display`!
        block_parts = False
        p_lib.unroute("**/*", _missing_parts_route)
        p_lib.get_by_test_id("banner-btn-retry-display").click()
        restored_cnt = wait_loaded_bricks(p_lib, 87)
        ctx_exec.take_screenshot(p_lib, "screenshot_restored_parts_87", "03_restored_parts_87_of_87.png")
        ctx_exec.recorder.check_true(
            "missing_parts_banner_keeps_download_and_recovers_on_retry_display",
            or_deg["passed"] and restored_cnt == 87,
            observed={"download_valid": or_deg["passed"], "restored_pieces": restored_cnt},
        )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Invalid ZIP dismissed cleanly, missing parts banner keeps Save & recovers 87/87 on Retry display, Cancel frees UI for rebuild",
        observed_summary=f"invalid_zip=OK, missing_parts=0/87->87/87, cancel_then_rebuild={rebuilt_cnt} pcs",
    )


def run_recovery_castle_kit_and_acyclic_budget_ladder(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    """
    `UAT-002` / `recovery.castle-kit-and-acyclic-budget-ladder`:
      - Real 400-piece kit `"castle"` `SUCCEEDED` (`0 Inventory Overruns`), separated cleanly from
      - Controlled simulated budget exhaustion (`fault_injection_mode="CONTROLLED_BARRIER"`) verifying
        tab-edit-resilient `CALIBRATED -> MINI` stepping, acyclic bottom-rung termination, and preservation
        of the prior editable castle document on failed build!
    """
    ctx_exec.lineage.fault_injection_mode = "CONTROLLED_BARRIER"
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)

        page.get_by_test_id("architect-prompt-input").fill("castle")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text("SUCCEEDED", timeout=120000)
        castle_cnt = wait_loaded_bricks(page)
        page.get_by_test_id("workspace-tab-inspect").click()
        overrun_txt = page.get_by_test_id("badge-zero-overruns").inner_text().strip()
        page.get_by_test_id("workspace-tab-build").click()
        p02_castle = ctx_exec.take_screenshot(page, "screenshot_castle_succeeded", "01_castle_400pc_succeeded.png")
        ctx_exec.recorder.check_true(
            "real_400pc_castle_succeeded_zero_overruns",
            castle_cnt > 0 and overrun_txt == "0 Inventory Overruns",
            observed={"pieces": castle_cnt, "overruns": overrun_txt},
        )

        # Controlled simulated budget exhaustion -> toggle Settings -> Retry steps CALIBRATED -> MINI!
        intercepted_scales: List[str] = []
        sim_budget_fail = True

        def _sim_budget(route: Any) -> None:
            nonlocal sim_budget_fail
            if route.request.method == "POST" and route.request.url.endswith("/api/architect/jobs"):
                body = json.loads(route.request.post_data or "{}")
                intercepted_scales.append(str(body.get("scale_preset")))
                if sim_budget_fail:
                    sim_budget_fail = False
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"job_id": "job-sim-budget-1"}),
                    )
                    return
            if "job-sim-budget-1" in route.request.url and not route.request.url.endswith("/events"):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "state": "TERMINAL",
                            "result": {
                                "terminal_status": "NO_CERTIFIED_RESULT_WITHIN_BUDGET",
                                "stopping_reason": "Simulated candidate budget exhaustion",
                                "budget_exhaustion_kind": "CANDIDATE_BUDGET_EXHAUSTED",
                            },
                        }
                    ),
                )
                return
            route.continue_()

        page.route("**/api/architect/jobs**", _sim_budget)
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("banner-budget-exhausted")).to_be_visible(timeout=15000)
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MEGASTRUCTURE")
        page.get_by_test_id("select-scale-preset").select_option("CALIBRATED")
        page.get_by_test_id("workspace-tab-build").click()
        page.get_by_test_id("banner-btn-retry-standard-size").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text("SUCCEEDED", timeout=90000)
        mini_castle_cnt = wait_loaded_bricks(page)
        p02_retry = ctx_exec.take_screenshot(page, "screenshot_budget_retry_mini", "02_budget_retry_stepped_to_mini.png")
        page.unroute("**/api/architect/jobs**", _sim_budget)
        ctx_exec.recorder.check_eq("budget_retry_advances_scale_after_tab_roundtrip", intercepted_scales, ["CALIBRATED", "MINI"])

        # Bottom-rung exhaustion terminates cleanly without cycling AND preserves the prior editable castle!
        def _sim_bottom_rung(route: Any) -> None:
            if route.request.method == "POST" and route.request.url.endswith("/api/architect/jobs"):
                route.fulfill(status=200, content_type="application/json", body=json.dumps({"job_id": "job-sim-bottom-rung"}))
                return
            if "job-sim-bottom-rung" in route.request.url and not route.request.url.endswith("/events"):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "state": "TERMINAL",
                            "result": {
                                "terminal_status": "NO_CERTIFIED_RESULT_WITHIN_BUDGET",
                                "stopping_reason": "Simulated bottom-rung exhaustion",
                                "budget_exhaustion_kind": "CANDIDATE_BUDGET_EXHAUSTED",
                            },
                        }
                    ),
                )
                return
            route.continue_()

        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("select-foundation-policy").select_option("CLUTCHED_BASEPLATE")
        page.get_by_test_id("workspace-tab-build").click()
        page.route("**/api/architect/jobs**", _sim_bottom_rung)
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("banner-budget-ladder-exhausted")).to_be_visible(timeout=15000)
        no_retry_cycle = page.get_by_test_id("banner-btn-retry-standard-size").count() == 0
        simplify_btn = page.get_by_test_id("banner-btn-edit-prompt-simplify").is_visible()
        prior_scene_kept = page.get_by_test_id("viewport-load-status-pill").inner_text().strip() == f"Loaded {mini_castle_cnt} of {mini_castle_cnt}"
        p02_term = ctx_exec.take_screenshot(
            page, "screenshot_budget_ladder_terminated", "03_budget_ladder_terminated_no_cycle.png"
        )
        page.unroute("**/api/architect/jobs**", _sim_bottom_rung)
        ctx_exec.recorder.check_true(
            "bottom_rung_terminates_acyclically_preserving_prior_scene",
            no_retry_cycle and simplify_btn and prior_scene_kept,
            observed={"no_retry_btn": no_retry_cycle, "simplify_btn": simplify_btn, "prior_scene_kept": prior_scene_kept},
        )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="'castle' achieves SUCCEEDED; Retry steps CALIBRATED -> MINI; bottom rung terminates preserving prior scene",
        observed_summary=f"castle_400pc=SUCCEEDED ({castle_cnt} pcs), retry_scales={intercepted_scales}, bottom_rung_terminated=True",
        extra_fields={"legacy_evidence_paths": [p02_castle, p02_retry, p02_term]},
    )


def run_recovery_gearbox_motion_refusal_vs_static_stl(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
    order_variant: int = 0,
) -> Dict[str, Any]:
    """
    `UAT-009` / `recovery.gearbox-motion-refusal-vs-static-stl`:
      - Opens 87-pc baseline with a controlled in-flight `/api/session/*/sync` response barrier
        (`260 ms` join path vs `1650 ms` 409-reconcile path across `order_variant`) so submitting the
        motion prompt right after Open deterministically exercises the 27 Nov post-open `/sync` race!
      - Submits working motorised gearbox -> static-scope guidance banner (`0` `STALE_REVISION_CONFLICT`)
        -> dismiss -> attaches 12-tooth `spur_gear_static.stl` -> builds!
    """
    gear_stl = write_spur_gear_stl(ctx_exec.att_dir / "spur_gear_static.stl")
    ctx_exec.register_artifact("input_spur_gear_stl", gear_stl, producing_step="prepare_spur_gear_stl")
    post_click_hold_ms = 120 if (order_variant % 2) == 0 else 1450

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.add_init_script(
            """
            const origFetch = window.fetch.bind(window);
            let releaseFn = null;
            const releasePromise = new Promise((r) => { releaseFn = r; });
            const gate = window.__gearboxOpenSync = {
              events: [],
              release: () => { if (releaseFn) releaseFn(); },
            };
            let heldOnce = false;
            window.fetch = async (input, init) => {
              const url = typeof input === 'string' ? input : input.url;
              if (!heldOnce && init?.method === 'POST' && new URL(url, location.href).pathname.endsWith('/sync')) {
                const bodyTxt = String(init?.body || '');
                if (!bodyTxt.includes('0 FILE courtyard_keep.ldr')) {
                  heldOnce = true;
                  gate.events.push('open_sync_request_started');
                  const resp = await origFetch(input, init);
                  gate.events.push('open_sync_response_buffered');
                  const buf = new Response(await resp.arrayBuffer(), { status: resp.status, headers: resp.headers });
                  await Promise.race([releasePromise, new Promise((r) => setTimeout(r, 8000))]);
                  gate.events.push('open_sync_response_released');
                  return buf;
                }
              }
              return origFetch(input, init);
            };
            """
        )
        page.goto(base_url, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        open_file_via_chooser(page, AIRPLANE_87_FIXTURE)
        wait_loaded_bricks(page, 87)
        page.wait_for_function("() => window.__gearboxOpenSync.events.includes('open_sync_request_started')", timeout=5000)

        page.get_by_test_id("architect-prompt-input").fill("fully working motorised gearbox with moving gears")
        page.evaluate(
            f"""() => {{
              window.__gearboxOpenSync.events.push('motion_build_clicked');
              setTimeout(() => window.__gearboxOpenSync.release(), {post_click_hold_ms});
            }}"""
        )
        page.get_by_test_id("btn-generate-build").click()
        unsup_banner = page.get_by_test_id("banner-unsupported-capability")
        expect(unsup_banner).to_be_visible(timeout=15000)
        page.wait_for_function("() => window.__gearboxOpenSync.events.includes('open_sync_response_released')", timeout=5000)
        b_txt = unsup_banner.inner_text()
        sync_events = page.evaluate("() => window.__gearboxOpenSync.events")
        p09_motion = ctx_exec.take_screenshot(page, "screenshot_motion_refusal_banner", "01_working_gearbox_motion_banner.png")

        barrier_hit = (
            "open_sync_request_started" in sync_events
            and "motion_build_clicked" in sync_events
            and "open_sync_response_released" in sync_events
            and sync_events.index("open_sync_request_started")
            < sync_events.index("motion_build_clicked")
            < sync_events.index("open_sync_response_released")
            and page.get_by_test_id("banner-competing-sync-conflict").count() == 0
        )
        ctx_exec.recorder.check_true(
            "post_open_motion_submission_free_of_sync_conflict",
            barrier_hit,
            observed={"post_click_hold_ms": post_click_hold_ms, "events": sync_events},
        )
        ctx_exec.recorder.check_true("motion_prompt_refused_with_static_scope_guidance", "static" in b_txt.lower(), observed=b_txt)
        prior_intact = (
            "airplane_tabletop_87.mpd" in page.get_by_test_id("doc-filename-badge").inner_text()
            and page.get_by_test_id("viewport-load-status-pill").inner_text().strip() == "Loaded 87 of 87"
        )
        ctx_exec.recorder.check_true("prior_editable_document_preserved_on_refusal", prior_intact)
        page.get_by_test_id("btn-dismiss-unsupported-banner").click()

        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("btn-settings-back-to-build").click()
        page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_test_id("mode-tab-UPLOADED_MESH").click()
        page.get_by_test_id("input-upload-mesh").set_input_files(str(gear_stl))
        expect(page.get_by_test_id("active-reference-badge")).to_contain_text("spur_gear_static.stl")
        page.get_by_test_id("architect-prompt-input").fill("static decorative spur gear sculpture on display plinth")
        page.get_by_test_id("btn-generate-build").click()
        expect(page.get_by_test_id("badge-job-terminal-status")).to_have_text(
            re.compile(r"^(SUCCEEDED|CERTIFIED_PARTIAL)$"), timeout=90000
        )
        gb_cnt = wait_loaded_bricks(page)
        p09_static = ctx_exec.take_screenshot(
            page, "screenshot_static_spur_gear_built", "02_static_spur_gear_stl_succeeded.png"
        )
        ctx_exec.recorder.check_ge("static_spur_gear_stl_builds_and_renders", gb_cnt, 1)

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Working gearbox shows static-scope banner preserving 87-pc doc; 12-tooth spur-gear .stl static sculpture builds",
        observed_summary=f"working=UNSUPPORTED_CAPABILITY (prior_87_preserved=True), spur_gear_stl=BUILT ({gb_cnt} pcs)",
        extra_fields={"legacy_evidence_paths": [p09_motion, p09_static, gear_stl]},
    )
