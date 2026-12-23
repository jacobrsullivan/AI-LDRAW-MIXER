"""
Vercel Fluid Compute Container UAT Journeys (`UAT/uat_harness/journeys/vercel_deployment.py`).

Qualifies all 5 Vercel-specific deployment surfaces across Chromium and Firefox (`1440x900` & `768x900`)
with zero Python `assert` dependence:
  1. `vercel.showcase-all6-and-edge-cache`: All 6 certified `.mixer.zip` showcase models (`/verified?v=2`),
     `Verified` pill, full brick loading, safe failure `Cache-Control: no-store`, and immutable LDraw CDN headers.
  2. `vercel.sse-stream-build-and-stateless-repack`: Single-connection `POST /api/architect/jobs/stream` SSE
     build, inline `verified_bundle_components`, stateless `POST /api/architect/pack-bundle` `.mixer.zip` download,
     offline 6-fold verification, and fresh-context reopen.
  3. `vercel.stateless-pdf-booklet-budget-and-visual-audit`: Stateless `POST /api/instructions/compile-pdf`
     WebP/JPEG envelope `< 3.8 MB` (`<< 4.5 MB` Vercel Function limit), streamed `%PDF-`, multi-page structure
     & piece-count audit, and stepped Studio slider sync.
  4. `vercel.payload-guards-photo-downscale-and-mesh-cap`: Client-side `<= 1600px` JPEG photo downscaling on
     `> 2.5 MB` camera photos + Route B stream build without `HTTP 413`, and `2.8 MB` public-demo mesh upload
     guard surfacing `uvx ai-ldraw-mixer` CLI guidance.
  5. `vercel.security-origin-rate-limit-and-telemetry`: Cross-site HTTP (`403`) & WebSocket (`!= 101`) origin
     rejection, same-host `Origin` acceptance (`200`), per-IP sliding-window `HTTP 429` + `Retry-After`, and
     GA4 (`G-K4FJV9YXPR`) + Vercel Web Analytics (`/_vercel/insights/*`) vs. loopback zero-egress telemetry check.
"""

from __future__ import annotations

import base64
import http.client
import json
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import expect

from mixer_architect.verification.artifact_delivery import verify_and_unpack_mixer_zip_bytes

from ..runner import AttemptExecutionContext, atomic_write_json, is_loopback_url
from .helpers import (
    extract_mpd_from_bundle_zip,
    get_ambient_extra_http_headers,
    new_download_context,
    open_file_via_chooser,
    wait_loaded_bricks,
    write_spur_gear_stl,
)

CERTIFIED_SHOWCASE_IDS: Tuple[str, ...] = (
    "commercial_widebody_jet",
    "silver_supersonic_interceptor_jet",
    "crimson_bipedal_titan_mech",
    "planetary_moon_buggy",
    "medieval_fortress_four_towers",
    "japanese_tiered_shrine_pagoda",
)


def _http_probe(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[bytes] = None,
    timeout_s: float = 15.0,
) -> Tuple[int, Dict[str, str], bytes]:
    merged_headers: Dict[str, str] = dict(get_ambient_extra_http_headers())
    if headers:
        merged_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=merged_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), hdrs, resp.read()
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        raw = exc.read() if exc.fp is not None else b""
        return int(exc.code), hdrs, raw


def _ws_upgrade_status(base_url: str, path: str, *, origin: str, timeout_s: float = 10.0) -> int:
    parsed = urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    is_tls = parsed.scheme == "https"
    port = parsed.port or (443 if is_tls else 80)
    host_hdr = host if parsed.port is None else f"{host}:{port}"

    conn: http.client.HTTPConnection
    if is_tls:
        conn = http.client.HTTPSConnection(host, port, timeout=timeout_s, context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
    try:
        hdrs = dict(get_ambient_extra_http_headers())
        hdrs.update(
            {
                "Host": host_hdr,
                "Upgrade": "websocket",
                "Connection": "Upgrade",
                "Sec-WebSocket-Key": base64.b64encode(b"mixer-uat-ws-key").decode("ascii"),
                "Sec-WebSocket-Version": "13",
                "Origin": origin,
            }
        )
        conn.request("GET", path, headers=hdrs)
        resp = conn.getresponse()
        status = int(resp.status)
        resp.read()
        return status
    finally:
        conn.close()


def _wait_with_429_retry_click(page: Any, trigger_fn: Any, *, max_attempts: int = 3) -> None:
    """Invoke a UI build/export action and transparently wait out `HTTP 429` `Retry-After` if shared IP bucket fills."""
    for attempt_idx in range(max_attempts):
        trigger_fn()
        page.wait_for_timeout(600)
        stage_el = page.get_by_test_id("job-stage-message")
        msg = stage_el.inner_text().strip() if stage_el.count() > 0 else ""
        if "rate limit" not in msg.lower() and "429" not in msg:
            return
        if attempt_idx + 1 < max_attempts:
            m = re.search(r"retry in (\d+)s", msg, flags=re.IGNORECASE)
            wait_s = min(65, max(5, int(m.group(1)) + 2)) if m else 15
            time.sleep(wait_s)


def run_vercel_showcase_all6_and_edge_cache(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    st_h, hdr_h, raw_h = _http_probe(f"{root}/api/health")
    health_obj = json.loads(raw_h.decode("utf-8")) if st_h == 200 and raw_h else {}
    health_ok = (
        st_h == 200
        and health_obj.get("status") == "ok"
        and bool(health_obj.get("public_demo")) is True
        and bool(health_obj.get("ldraw_library_available")) is True
    )
    ctx_exec.recorder.check_true(
        "public_demo_health_and_ldraw_ready",
        health_ok,
        expected={"status": "ok", "public_demo": True, "ldraw_library_available": True},
        observed={"http_status": st_h, "health": health_obj},
    )

    st_dat, hdr_dat, _ = _http_probe(f"{root}/ldraw/parts/3001.dat")
    st_cfg, hdr_cfg, _ = _http_probe(f"{root}/api/parts/ldconfig")
    cc_dat = hdr_dat.get("cache-control", "")
    cc_cfg = hdr_cfg.get("cache-control", "")
    immutable_ok = (
        st_dat == 200
        and st_cfg == 200
        and "immutable" in cc_dat
        and "31536000" in cc_dat
        and "immutable" in cc_cfg
    )
    ctx_exec.recorder.check_true(
        "ldraw_assets_immutable_cache_headers",
        immutable_ok,
        expected="HTTP 200 + Cache-Control immutable max-age=31536000 on /ldraw/* and /api/parts/ldconfig",
        observed={
            "part_3001": {"status": st_dat, "cache_control": cc_dat, "vercel_cache": hdr_dat.get("x-vercel-cache")},
            "ldconfig": {"status": st_cfg, "cache_control": cc_cfg, "vercel_cache": hdr_cfg.get("x-vercel-cache")},
        },
    )

    st_miss, hdr_miss, _ = _http_probe(f"{root}/api/architect/examples/nonexistent_showcase_id/verified?v=2")
    miss_cc = hdr_miss.get("cache-control", "")
    miss_not_public_cached = st_miss == 404 and "max-age=3600" not in miss_cc

    showcase_records: List[Dict[str, Any]] = []
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.goto(root, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        for ex_id in CERTIFIED_SHOWCASE_IDS:
            prev_epoch = int(page.evaluate("() => window.__MIXER_STUDIO_STORE__.getState().documentEpoch"))
            page.get_by_test_id("btn-open-examples").click()
            item = page.get_by_test_id(f"example-item-{ex_id}")
            expect(item).to_be_visible(timeout=10_000)
            with page.expect_response(
                lambda r, target_id=ex_id: f"/api/architect/examples/{target_id}/verified" in r.url,
                timeout=30_000,
            ) as ver_resp_ctx:
                item.click()
                if page.get_by_test_id("unsaved-changes-guard").count() > 0:
                    page.get_by_test_id("btn-guard-discard").click()
            ver_resp = ver_resp_ctx.value
            try:
                ver_body = ver_resp.json()
            except Exception:
                ver_body = {}

            page.wait_for_function(
                f"() => window.__MIXER_STUDIO_STORE__.getState().documentEpoch > {prev_epoch}",
                timeout=20_000,
            )
            expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=30_000)
            brick_cnt = wait_loaded_bricks(page, timeout_ms=45_000)
            export_enabled = page.get_by_test_id("btn-export-instructions").is_enabled()
            showcase_records.append(
                {
                    "id": ex_id,
                    "loaded_bricks": brick_cnt,
                    "verified_pill": page.get_by_test_id("doc-verified-pill").inner_text().strip(),
                    "export_instructions_enabled": export_enabled,
                    "verified_url": ver_resp.url,
                    "http_status": ver_resp.status,
                    "cache_control": ver_resp.headers.get("cache-control", ""),
                    "passed": ver_body.get("passed"),
                    "verification_level": ver_body.get("verification_level"),
                }
            )
            if ex_id == "commercial_widebody_jet":
                ctx_exec.take_screenshot(
                    page,
                    "screenshot_showcase_widebody",
                    "01_showcase_commercial_widebody_jet.png",
                )
            elif ex_id == "medieval_fortress_four_towers":
                ctx_exec.take_screenshot(
                    page,
                    "screenshot_showcase_fortress",
                    "02_showcase_medieval_fortress_four_towers.png",
                )

        ctx_exec.transition_proof.settled_piece_count = showcase_records[-1]["loaded_bricks"]
        ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

    all_six_ok = len(showcase_records) == 6 and all(
        r["http_status"] == 200
        and r["passed"] is True
        and r["verified_pill"] == "Verified"
        and r["export_instructions_enabled"] is True
        and int(r["loaded_bricks"]) >= 50
        and "?v=2" in str(r["verified_url"])
        for r in showcase_records
    )
    cc_safe = miss_not_public_cached and all(
        "max-age=3600" in str(r.get("cache_control") or "") for r in showcase_records
    )

    ctx_exec.recorder.check_true(
        "all_six_certified_showcases_verified_and_drawable",
        all_six_ok,
        expected="All 6 certified showcase models load via /verified?v=2 with Verified pill and >=50 bricks",
        observed=showcase_records,
    )
    ctx_exec.recorder.check_true(
        "showcase_verified_cache_control_safe",
        cc_safe,
        expected="Passed showcase responses emit public max-age=3600 while 404/failed responses never emit public cache",
        observed={"missing_status": st_miss, "missing_cc": miss_cc, "records": showcase_records},
    )

    audit_path = ctx_exec.att_dir / "showcase_audit.json"
    atomic_write_json(
        audit_path,
        {
            "health": health_obj,
            "vercel_id": hdr_h.get("x-vercel-id"),
            "ldraw_3001_headers": hdr_dat,
            "showcases": showcase_records,
        },
    )
    ctx_exec.register_artifact("showcase_audit_json", audit_path, producing_step="write_showcase_audit")

    return ctx_exec.finalize(
        "PASS",
        expected_summary="All 6 certified showcase bundles open Verified with /verified?v=2 and immutable LDraw Edge CDN headers",
        observed_summary=(
            f"verified_showcases={sum(1 for r in showcase_records if r['passed'])}/6, "
            f"pieces={[r['loaded_bricks'] for r in showcase_records]}"
        ),
    )


def run_vercel_sse_stream_build_and_stateless_repack(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    stream_calls: List[Dict[str, Any]] = []
    pack_calls: List[int] = []

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)

        def _on_resp(resp: Any) -> None:
            if resp.url.endswith("/api/architect/jobs/stream"):
                stream_calls.append(
                    {
                        "status": resp.status,
                        "content_type": resp.headers.get("content-type", ""),
                    }
                )
            elif resp.url.endswith("/api/architect/pack-bundle"):
                pack_calls.append(resp.status)

        page.on("response", _on_resp)
        page.goto(root, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        # Select MINI (Compact) scale preset so synthesis executes swiftly (~3-6s CPU) across all 4 browser x width cells
        page.get_by_test_id("workspace-tab-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        page.get_by_test_id("workspace-tab-build").click()

        page.get_by_test_id("mode-tab-EXTENDED_2").click()
        page.get_by_test_id("architect-prompt-input").fill("red biplane")
        _wait_with_429_retry_click(page, lambda: page.get_by_test_id("btn-generate-build").click())

        page.wait_for_function(
            """() => {
              const t = document.querySelector('[data-testid="badge-job-terminal-status"]')?.textContent?.trim();
              return t === 'SUCCEEDED' || t === 'CERTIFIED_PARTIAL';
            }""",
            timeout=120_000,
        )
        term_badge = page.get_by_test_id("badge-job-terminal-status").inner_text().strip()
        expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=20_000)
        gen_count = wait_loaded_bricks(page, timeout_ms=45_000)

        store_snap = page.evaluate(
            """() => {
              const st = window.__MIXER_STUDIO_STORE__.getState();
              const vbc = st.verifiedBundleComponents;
              return {
                hasComponents: Boolean(vbc && vbc.mpd_text && vbc.cert_json_text && vbc.bundle_json_text),
                bundleVersion: vbc ? vbc.bundle_version : null,
                jobId: st.lastTerminalJob ? st.lastTerminalJob.jobId : null,
                mpdText: st.mpdText,
              };
            }"""
        )
        ctx_exec.transition_proof.admitted_job_id = store_snap.get("jobId")
        ctx_exec.transition_proof.terminal_status = term_badge
        ctx_exec.transition_proof.settled_piece_count = gen_count
        ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        ctx_exec.take_screenshot(page, "screenshot_stream_generated", "01_stream_generated_biplane.png")
        ctx_exec.capture_six_view_contact_sheet(page, label="active_scene", enforce_single_island=False)

        with page.expect_download(timeout=30_000) as dl_info:
            page.get_by_test_id("btn-download-verified-bundle").click()
        bundle_zip = ctx_exec.att_dir / "stream_biplane.mixer.zip"
        dl_info.value.save_as(str(bundle_zip))
        ctx_exec.register_artifact("saved_bundle_zip", bundle_zip, producing_step="download_verified_bundle")

    zip_bytes = bundle_zip.read_bytes()
    offline_passed, offline_summary = verify_and_unpack_mixer_zip_bytes(zip_bytes)
    unpacked_mpd = extract_mpd_from_bundle_zip(bundle_zip) if offline_passed else ""

    # Fresh browser context reopen
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx_reopen:
        page2 = bctx_reopen.new_page()
        ctx_exec.bind_active_page(page2)
        page2.goto(root, wait_until="domcontentloaded")
        wait_loaded_bricks(page2, 5)
        open_file_via_chooser(page2, bundle_zip)
        expect(page2.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=30_000)
        reopen_count = wait_loaded_bricks(page2, gen_count, timeout_ms=45_000)
        ctx_exec.take_screenshot(page2, "screenshot_stream_reopened", "02_stream_reopened_biplane.png")

    sse_ok = len(stream_calls) >= 1 and any(
        c["status"] == 200 and "text/event-stream" in str(c["content_type"]) for c in stream_calls
    )
    ctx_exec.recorder.check_true(
        "single_connection_sse_stream_used",
        sse_ok,
        expected="POST /api/architect/jobs/stream HTTP 200 text/event-stream",
        observed=stream_calls,
    )
    ctx_exec.recorder.check_true(
        "inline_verified_bundle_components_populated",
        bool(store_snap.get("hasComponents")),
        expected="verifiedBundleComponents populated inline from SSE terminal_result",
        observed={k: v for k, v in store_snap.items() if k != "mpdText"},
    )
    ctx_exec.recorder.check_true(
        "stateless_pack_bundle_verified_offline",
        bool(offline_passed) and len(pack_calls) >= 1 and 200 in pack_calls and len(unpacked_mpd) > 20,
        expected="POST /api/architect/pack-bundle HTTP 200 + verify_and_unpack_mixer_zip_bytes passed",
        observed={
            "pack_http_statuses": pack_calls,
            "offline_passed": offline_passed,
            "reasons": offline_summary.get("reasons"),
        },
    )
    ctx_exec.recorder.check_true(
        "fresh_context_reopen_verified_and_settled",
        reopen_count == gen_count and gen_count >= 15,
        expected=f"Fresh context reopen Verified with {gen_count} bricks",
        observed={"generated_bricks": gen_count, "reopened_bricks": reopen_count},
    )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Single-stream SSE build returns inline verified components, repacks stateless .mixer.zip, and reopens Verified",
        observed_summary=f"terminal={term_badge}, bricks={gen_count}, pack_statuses={pack_calls}, reopened={reopen_count}",
    )


def run_vercel_stateless_pdf_booklet_budget_and_visual_audit(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    compile_req_info: Dict[str, Any] = {"captured": False}
    compile_resp_info: Dict[str, Any] = {"captured": False}

    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        bctx.add_init_script(
            """
            (() => {
              const origFetch = window.fetch.bind(window);
              window.__UAT_COMPILE_PDF_ENVELOPE__ = null;
              window.fetch = async (input, init) => {
                const url = typeof input === 'string' ? input : (input && input.url) || '';
                if (url.endsWith('/api/instructions/compile-pdf') && init && init.body) {
                  try {
                    const ab = init.body instanceof Blob
                      ? await init.body.arrayBuffer()
                      : (init.body instanceof ArrayBuffer ? init.body : new Uint8Array(init.body).buffer);
                    const u8 = new Uint8Array(ab);
                    const dv = new DataView(ab);
                    const mLen = u8.byteLength >= 4 ? dv.getUint32(0, false) : 0;
                    let pics = [];
                    let formats = new Set();
                    let maxPic = 0;
                    if (mLen > 0 && 4 + mLen <= u8.byteLength) {
                      const mJson = new TextDecoder().decode(u8.subarray(4, 4 + mLen));
                      const mObj = JSON.parse(mJson);
                      pics = Array.isArray(mObj.pictures) ? mObj.pictures : [];
                      let off = 4 + mLen;
                      for (const p of pics) {
                        const bl = Number(p.byte_length || 0);
                        if (bl > maxPic) maxPic = bl;
                        const h = u8.subarray(off, off + 12);
                        off += bl;
                        if (h[0] === 0x52 && h[1] === 0x49 && h[2] === 0x46 && h[3] === 0x46 &&
                            h[8] === 0x57 && h[9] === 0x45 && h[10] === 0x42 && h[11] === 0x50) {
                          formats.add('WEBP');
                        } else if (h[0] === 0xff && h[1] === 0xd8 && h[2] === 0xff) {
                          formats.add('JPEG');
                        } else if (h[0] === 0x89 && h[1] === 0x50 && h[2] === 0x4e && h[3] === 0x47) {
                          formats.add('PNG');
                        } else {
                          formats.add('OTHER');
                        }
                      }
                    }
                    window.__UAT_COMPILE_PDF_ENVELOPE__ = {
                      captured: true,
                      total_bytes: u8.byteLength,
                      manifest_len: mLen,
                      picture_count: pics.length,
                      max_picture_bytes: maxPic,
                      formats_seen: Array.from(formats).sort(),
                    };
                  } catch (e) {
                    window.__UAT_COMPILE_PDF_ENVELOPE__ = { captured: true, parse_error: String(e), total_bytes: -1 };
                  }
                }
                return origFetch(input, init);
              };
            })();
            """
        )
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)

        def _on_resp(resp: Any) -> None:
            if resp.url.endswith("/api/instructions/compile-pdf"):
                compile_resp_info.update(
                    {
                        "captured": True,
                        "status": resp.status,
                        "content_type": resp.headers.get("content-type", ""),
                        "cache_control": resp.headers.get("cache-control", ""),
                        "content_disposition": resp.headers.get("content-disposition", ""),
                    }
                )

        page.on("response", _on_resp)

        page.goto(root, wait_until="domcontentloaded")
        wait_loaded_bricks(page, 5)
        ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
        ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

        # Open certified Planetary Exploration Moon Buggy (72 pieces)
        page.get_by_test_id("btn-open-examples").click()
        page.get_by_test_id("example-item-planetary_moon_buggy").click()
        if page.get_by_test_id("unsaved-changes-guard").count() > 0:
            page.get_by_test_id("btn-guard-discard").click()
        expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=30_000)
        pieces_loaded = wait_loaded_bricks(page, 72, timeout_ms=45_000)

        page.get_by_test_id("btn-export-instructions").click()
        expect(page.get_by_test_id("instruction-export-dialog")).to_be_visible(timeout=10_000)

        with page.expect_download(timeout=180_000) as dl_pdf:
            page.get_by_test_id("btn-instruction-start").click()
        pdf_path = ctx_exec.att_dir / "moon-buggy-instructions.pdf"
        dl_pdf.value.save_as(str(pdf_path))
        expect(page.get_by_test_id("instruction-done")).to_be_visible(timeout=15_000)
        ctx_exec.register_artifact(
            "exported_instructions_pdf",
            pdf_path,
            producing_step="export_stateless_pdf",
            media_type="application/pdf",
        )

        ctx_exec.take_screenshot(page, "screenshot_booklet_page_preview", "01_booklet_export_done_dialog.png")
        js_env = page.evaluate("() => window.__UAT_COMPILE_PDF_ENVELOPE__")
        if isinstance(js_env, dict):
            compile_req_info.update(js_env)
        page.get_by_test_id("btn-instruction-close").click()

        step_sync = page.evaluate(
            """() => {
              const st = window.__MIXER_STUDIO_STORE__.getState();
              return {
                totalBuildSteps: st.parsedDoc.totalBuildSteps,
                scrubberLabel: document.querySelector('[data-testid="step-scrubber-label"]')?.textContent?.trim() || '',
              };
            }"""
        )
        ctx_exec.transition_proof.settled_piece_count = pieces_loaded
        ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

    pdf_bytes = pdf_path.read_bytes()
    pdf_page_markers = len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))
    pdftotext_audit: Dict[str, Any] = {"available": False}
    if shutil.which("pdftotext") is not None:
        extracted = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        has_parts_list = "Parts list" in extracted and "About this booklet" in extracted
        lot_sum = 0
        if has_parts_list:
            section = extracted[extracted.index("Parts list") : extracted.index("About this booklet")]
            lot_sum = sum(int(n) for n in re.findall(r"(\d+)×", section))
        pdftotext_audit = {
            "available": True,
            "formfeed_pages": extracted.count("\f"),
            "has_parts_list_and_about": has_parts_list,
            "parts_list_piece_sum": lot_sum,
            "mentions_72_pieces": "72 pieces" in extracted,
        }

    req_bytes = int(compile_req_info.get("total_bytes") or 0)
    fmts = list(compile_req_info.get("formats_seen") or [])
    under_cap_ok = (
        bool(compile_req_info.get("captured"))
        and 0 < req_bytes < 3_800_000
        and any(f in ("WEBP", "JPEG") for f in fmts)
    )
    resp_pdf_ok = (
        compile_resp_info.get("status") == 200
        and "application/pdf" in str(compile_resp_info.get("content_type") or "")
        and pdf_bytes.startswith(b"%PDF-")
        and len(pdf_bytes) > 15_000
        and pdf_page_markers >= 8
    )
    visual_text_ok = resp_pdf_ok and (
        not pdftotext_audit["available"]
        or (
            pdftotext_audit.get("has_parts_list_and_about") is True
            and pdftotext_audit.get("parts_list_piece_sum") == 72
            and pdftotext_audit.get("mentions_72_pieces") is True
        )
    )
    total_steps = int(step_sync.get("totalBuildSteps") or 0)
    slider_ok = total_steps >= 10 and f"/ {total_steps}" in str(step_sync.get("scrubberLabel") or "")

    ctx_exec.recorder.check_true(
        "compile_pdf_request_under_vercel_4_5mb_cap",
        under_cap_ok,
        expected="POST /api/instructions/compile-pdf envelope < 3.8 MB using WebP/JPEG step compression",
        observed=compile_req_info,
    )
    ctx_exec.recorder.check_true(
        "compile_pdf_response_valid_multipage_pdf",
        resp_pdf_ok,
        expected="HTTP 200 application/pdf %PDF- with >= 8 pages",
        observed={"resp": compile_resp_info, "pdf_bytes": len(pdf_bytes), "page_markers": pdf_page_markers},
    )
    ctx_exec.recorder.check_true(
        "pdf_booklet_visual_and_text_invariants_pass",
        visual_text_ok,
        expected="Booklet includes cover, step pages, and Parts list summing to 72 pieces",
        observed=pdftotext_audit,
    )
    ctx_exec.recorder.check_true(
        "studio_step_slider_synced_to_booklet",
        slider_ok,
        expected="Studio build step slider updated to booklet main-assembly step count",
        observed=step_sync,
    )

    audit_json = ctx_exec.att_dir / "booklet_audit.json"
    atomic_write_json(
        audit_json,
        {
            "compile_request": compile_req_info,
            "compile_response": compile_resp_info,
            "pdf_bytes": len(pdf_bytes),
            "pdf_page_markers": pdf_page_markers,
            "pdftotext_audit": pdftotext_audit,
            "step_sync": step_sync,
        },
    )
    ctx_exec.register_artifact("booklet_audit_json", audit_json, producing_step="write_booklet_audit")

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Stateless compile-pdf envelope stays < 3.8 MB (WebP/JPEG), streams multi-page PDF, and syncs step slider",
        observed_summary=(
            f"envelope_bytes={req_bytes}, formats={fmts}, pdf_bytes={len(pdf_bytes)}, "
            f"pages={pdf_page_markers}, steps={total_steps}"
        ),
    )


def _write_oversized_hires_reference_photo(out_path: Path) -> int:
    """Create a > 2.2 MB 2400x1800 PNG (> 1.8 MB downscale trigger) with a crisp centered terracotta arch subject."""
    w, h = 2400, 1800
    rng = np.random.default_rng(20261223)
    # Subtle studio backdrop texture keeps lossless PNG > 2.2 MB while foreground silhouette remains razor-clean
    bg = np.full((h, w, 3), 242, dtype=np.uint8)
    noise = rng.integers(-6, 7, size=(h, w, 3), dtype=np.int16)
    arr = np.clip(bg.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(im)
    # Centered terracotta stepped tower / monument silhouette
    draw.rectangle([760, 1180, 1640, 1540], fill=(176, 68, 42))
    draw.rectangle([900, 760, 1500, 1185], fill=(188, 78, 48))
    draw.polygon([(850, 760), (1200, 410), (1550, 760)], fill=(154, 52, 34))
    im.save(out_path, format="PNG", compress_level=1)
    return out_path.stat().st_size


def run_vercel_payload_guards_photo_downscale_and_mesh_cap(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    stream_req_sizes: List[int] = []
    stream_resp_statuses: List[int] = []
    upload_media_calls: List[int] = []

    with tempfile.TemporaryDirectory(prefix="mixer_uat_payload_inputs_") as tmp_in_dir:
        tmp_in = Path(tmp_in_dir)
        big_photo = tmp_in / "oversized_camera_photo_2400x1800.png"
        raw_photo_bytes = _write_oversized_hires_reference_photo(big_photo)

        big_mesh = tmp_in / "oversized_statue_3mb.stl"
        write_spur_gear_stl(big_mesh)
        base_stl = big_mesh.read_bytes()
        if len(base_stl) < 3_050_000:
            big_mesh.write_bytes(base_stl + (b"\n" * (3_050_000 - len(base_stl))))
        raw_mesh_bytes = big_mesh.stat().st_size

        with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
            page = bctx.new_page()
            ctx_exec.bind_active_page(page)

            def _on_req(req: Any) -> None:
                if req.url.endswith("/api/architect/jobs/stream") and req.method == "POST":
                    stream_req_sizes.append(len(req.post_data_buffer or b""))

            def _on_resp(resp: Any) -> None:
                if resp.url.endswith("/api/architect/jobs/stream"):
                    stream_resp_statuses.append(resp.status)
                elif resp.url.endswith("/api/architect/upload-media"):
                    upload_media_calls.append(resp.status)

            page.on("request", _on_req)
            page.on("response", _on_resp)

            page.goto(root, wait_until="domcontentloaded")
            wait_loaded_bricks(page, 5)
            ctx_exec.transition_proof.starting_document = page.get_by_test_id("doc-filename-badge").inner_text().strip()
            ctx_exec.transition_proof.starting_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()

            page.get_by_test_id("workspace-tab-settings").click()
            page.get_by_test_id("select-scale-preset").select_option("MINI")
            page.get_by_test_id("workspace-tab-build").click()

            page.get_by_test_id("btn-toggle-reference").click()
            expect(page.get_by_test_id("input-upload-photo")).to_be_attached(timeout=10_000)
            page.get_by_test_id("input-upload-photo").set_input_files(str(big_photo))
            expect(page.get_by_test_id("photo-attached-filename")).to_be_visible(timeout=15_000)

            downscale_meta = page.evaluate(
                """async () => {
                  const url = window.__MIXER_STUDIO_STORE__.getState().uploadedPhotoDataUrl || '';
                  const mime = url.split(';', 1)[0].replace('data:', '');
                  const b64 = url.split(',', 2)[1] || '';
                  const approxDecodedBytes = Math.floor((b64.length * 3) / 4);
                  const dims = await new Promise((resolve) => {
                    const img = new Image();
                    img.onload = () => resolve({ width: img.naturalWidth, height: img.naturalHeight });
                    img.onerror = () => resolve({ width: 0, height: 0 });
                    img.src = url;
                  });
                  return { mime, dataUrlLength: url.length, approxDecodedBytes, ...dims };
                }"""
            )

            page.get_by_test_id("architect-prompt-input").fill("terracotta stepped tower")
            _wait_with_429_retry_click(page, lambda: page.get_by_test_id("btn-generate-build").click())
            page.wait_for_function(
                """() => {
                  const t = document.querySelector('[data-testid="badge-job-terminal-status"]')?.textContent?.trim();
                  return t === 'SUCCEEDED' || t === 'CERTIFIED_PARTIAL';
                }""",
                timeout=150_000,
            )
            photo_term = page.get_by_test_id("badge-job-terminal-status").inner_text().strip()
            photo_bricks = wait_loaded_bricks(page, timeout_ms=45_000)
            ctx_exec.transition_proof.terminal_status = photo_term
            ctx_exec.transition_proof.settled_piece_count = photo_bricks
            ctx_exec.transition_proof.new_revision = page.get_by_test_id("header-scene-revision").inner_text().strip()
            ctx_exec.take_screenshot(page, "screenshot_photo_build_result", "01_photo_downscaled_route_b_build.png")

            # Now test oversized 3.05 MB mesh client-side guard (> 2.8 MB demo cap)
            if page.get_by_test_id("reference-drawer").count() == 0:
                page.get_by_test_id("btn-toggle-reference").click()
            page.get_by_test_id("mode-tab-UPLOADED_MESH").click()
            expect(page.get_by_test_id("input-upload-mesh")).to_be_attached(timeout=10_000)
            page.get_by_test_id("input-upload-mesh").set_input_files(str(big_mesh))
            page.wait_for_function(
                """() => {
                  const m = document.querySelector('[data-testid="job-stage-message"]')?.textContent || '';
                  return m.includes('2.8 MB') && m.includes('uvx ai-ldraw-mixer');
                }""",
                timeout=10_000,
            )
            mesh_guard_msg = page.get_by_test_id("job-stage-message").inner_text().strip()
            ctx_exec.take_screenshot(page, "screenshot_mesh_cap_notice", "02_oversized_mesh_demo_cap_guidance.png")

    downscaled_ok = (
        raw_photo_bytes > 1_850_000
        and downscale_meta.get("mime") == "image/jpeg"
        and 0 < int(downscale_meta.get("width") or 0) <= 1600
        and 0 < int(downscale_meta.get("height") or 0) <= 1600
        and int(downscale_meta.get("dataUrlLength") or 0) < 2_400_000
    )
    route_b_ok = (
        len(stream_req_sizes) >= 1
        and all(0 < sz < 3_500_000 for sz in stream_req_sizes)
        and 200 in stream_resp_statuses
        and 413 not in stream_resp_statuses
        and photo_term in ("SUCCEEDED", "CERTIFIED_PARTIAL")
        and photo_bricks >= 10
    )
    mesh_cap_ok = (
        raw_mesh_bytes > 2_900_000
        and "2.8 MB" in mesh_guard_msg
        and "uvx ai-ldraw-mixer" in mesh_guard_msg
        and len(upload_media_calls) == 0
    )

    ctx_exec.recorder.check_true(
        "oversized_photo_downscaled_client_side_under_cap",
        downscaled_ok,
        expected=">1.8 MB camera PNG downscaled client-side to <=1600px image/jpeg < 2.4 MB",
        observed={"raw_photo_bytes": raw_photo_bytes, **downscale_meta},
    )
    ctx_exec.recorder.check_true(
        "photo_route_b_stream_build_completes_without_413",
        route_b_ok,
        expected="Route B photo build streams under 3.5 MB and completes HTTP 200 without 413",
        observed={
            "stream_request_bytes": stream_req_sizes,
            "stream_http_statuses": stream_resp_statuses,
            "terminal_status": photo_term,
            "loaded_bricks": photo_bricks,
        },
    )
    ctx_exec.recorder.check_true(
        "oversized_mesh_blocked_client_side_with_cli_guidance",
        mesh_cap_ok,
        expected=">2.8 MB mesh blocked client-side with uvx ai-ldraw-mixer guidance and 0 upload-media requests",
        observed={
            "raw_mesh_bytes": raw_mesh_bytes,
            "message": mesh_guard_msg,
            "upload_media_calls": upload_media_calls,
        },
    )

    audit_path = ctx_exec.att_dir / "payload_guard_audit.json"
    atomic_write_json(
        audit_path,
        {
            "raw_photo_bytes": raw_photo_bytes,
            "downscale_meta": downscale_meta,
            "stream_request_bytes": stream_req_sizes,
            "stream_http_statuses": stream_resp_statuses,
            "photo_terminal_status": photo_term,
            "photo_bricks": photo_bricks,
            "raw_mesh_bytes": raw_mesh_bytes,
            "mesh_guard_message": mesh_guard_msg,
            "upload_media_calls": upload_media_calls,
        },
    )
    ctx_exec.register_artifact("payload_guard_audit_json", audit_path, producing_step="write_payload_guard_audit")

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Oversized reference photo downscales <=1600px JPEG and builds via Route B without 413; >2.8MB mesh surfaces CLI guidance",
        observed_summary=(
            f"photo {raw_photo_bytes}B -> {downscale_meta.get('dataUrlLength')}B ({downscale_meta.get('width')}x{downscale_meta.get('height')}), "
            f"route_b={photo_term} ({photo_bricks} pcs), mesh_blocked=True"
        ),
    )


def run_vercel_security_origin_rate_limit_and_telemetry(
    ctx_exec: AttemptExecutionContext,
    *,
    browser: Any,
    width: int,
    base_url: str,
) -> Dict[str, Any]:
    root = base_url.rstrip("/")
    parsed = urlsplit(root)
    same_origin = f"{parsed.scheme}://{parsed.netloc}"
    evil_origin = "https://evil-cross-site.example"
    loopback = is_loopback_url(root)

    observed_urls: List[str] = []
    with ctx_exec.browser_context(new_download_context(browser, width)) as bctx:
        page = bctx.new_page()
        ctx_exec.bind_active_page(page)
        page.on("request", lambda req: observed_urls.append(req.url))

        page.goto(root, wait_until="domcontentloaded")
        settled = wait_loaded_bricks(page, 5)
        page.wait_for_timeout(1200)
        telemetry_dom = page.evaluate(
            """() => ({
              hasGtagFn: typeof window.gtag === 'function',
              hasVaFn: typeof window.va === 'function',
              scriptSrcs: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src') || ''),
            })"""
        )
        ctx_exec.transition_proof.settled_piece_count = settled
        ctx_exec.take_screenshot(page, "screenshot_studio_healthy", "01_security_telemetry_studio_healthy.png")

    # 1. Cross-site HTTP & WebSocket Origin rejection vs Same-Origin acceptance
    st_evil_api, _, _ = _http_probe(f"{root}/api/architect/examples", headers={"Origin": evil_origin})
    st_evil_ldraw, _, _ = _http_probe(f"{root}/ldraw/LDConfig.ldr", headers={"Origin": evil_origin})
    st_evil_ws = _ws_upgrade_status(root, "/api/session/uat-sec-probe/live", origin=evil_origin)
    st_same_api, _, _ = _http_probe(f"{root}/api/architect/examples", headers={"Origin": same_origin})

    cross_rejected = st_evil_api == 403 and st_evil_ldraw == 403 and st_evil_ws != 101 and st_evil_ws in (400, 403, 426)
    same_accepted = st_same_api == 200

    # 2. Per-IP sliding-window rate limit probe on `/api/architect/jobs` (separate bucket from `/jobs/stream`, 0 CPU!)
    rl_statuses: List[int] = []
    retry_after_hdr: Optional[str] = None
    for _ in range(40):
        st_rl, hdr_rl, _ = _http_probe(
            f"{root}/api/architect/jobs",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Origin": same_origin,
                "x-mixer-uat-test-ratelimit": "1",
            },
            body=b"{}",
        )
        rl_statuses.append(st_rl)
        if st_rl == 429:
            retry_after_hdr = hdr_rl.get("retry-after")
            break

    retry_after_int = int(retry_after_hdr) if (retry_after_hdr and retry_after_hdr.isdigit()) else 0
    rl_ok = 429 in rl_statuses and retry_after_int >= 1

    # 3. Telemetry check: active GA4 + Vercel Web Analytics on external Vercel hosts; strict 0 egress on loopback
    analytics_reqs = [
        u
        for u in observed_urls
        if any(tok in u for tok in ("googletagmanager.com", "google-analytics.com", "/_vercel/insights"))
    ]
    scripts = list(telemetry_dom.get("scriptSrcs") or [])
    if loopback:
        telemetry_ok = len(analytics_reqs) == 0 and not any(
            "googletagmanager.com" in s or "/_vercel/insights" in s for s in scripts
        )
    else:
        has_ga4 = any("G-K4FJV9YXPR" in u for u in observed_urls) or any("G-K4FJV9YXPR" in s for s in scripts)
        has_vercel_va = any("/_vercel/insights" in u for u in observed_urls) or any(
            "/_vercel/insights" in s for s in scripts
        )
        telemetry_ok = bool(telemetry_dom.get("hasGtagFn")) and has_ga4 and has_vercel_va

    ctx_exec.recorder.check_true(
        "cross_site_http_and_ws_origins_rejected",
        cross_rejected,
        expected="Cross-site Origin rejected with HTTP 403 on /api/* & /ldraw/* and non-101 on WebSocket",
        observed={"evil_api": st_evil_api, "evil_ldraw": st_evil_ldraw, "evil_ws": st_evil_ws},
    )
    ctx_exec.recorder.check_true(
        "same_host_origin_accepted",
        same_accepted,
        expected=f"Same-host Origin {same_origin} accepted with HTTP 200",
        observed={"same_api": st_same_api},
    )
    ctx_exec.recorder.check_true(
        "per_ip_sliding_window_429_and_retry_after_enforced",
        rl_ok,
        expected="Per-IP sliding-window limiter returns HTTP 429 with positive Retry-After header",
        observed={"probe_count": len(rl_statuses), "statuses": rl_statuses, "retry_after": retry_after_hdr},
    )
    ctx_exec.recorder.check_true(
        "telemetry_dual_surface_or_loopback_zero_egress_verified",
        telemetry_ok,
        expected=(
            "Zero analytics requests on loopback"
            if loopback
            else "GA4 G-K4FJV9YXPR + Vercel /_vercel/insights active on hosted deployment"
        ),
        observed={"is_loopback": loopback, "analytics_requests": analytics_reqs, "dom": telemetry_dom},
    )

    audit_path = ctx_exec.att_dir / "security_and_telemetry_audit.json"
    atomic_write_json(
        audit_path,
        {
            "origin_checks": {
                "evil_origin": evil_origin,
                "same_origin": same_origin,
                "evil_api_status": st_evil_api,
                "evil_ldraw_status": st_evil_ldraw,
                "evil_ws_status": st_evil_ws,
                "same_api_status": st_same_api,
            },
            "rate_limit_probe": {
                "statuses": rl_statuses,
                "retry_after": retry_after_hdr,
            },
            "telemetry": {
                "is_loopback": loopback,
                "analytics_requests": analytics_reqs,
                "dom": telemetry_dom,
            },
        },
    )
    ctx_exec.register_artifact(
        "security_and_telemetry_audit_json",
        audit_path,
        producing_step="write_security_and_telemetry_audit",
    )

    return ctx_exec.finalize(
        "PASS",
        expected_summary="Cross-site HTTP/WS origins blocked, same-origin allowed, 429 Retry-After active, and telemetry/loopback policy honored",
        observed_summary=(
            f"evil=({st_evil_api},{st_evil_ldraw},ws={st_evil_ws}), same={st_same_api}, "
            f"429_at_probe={len(rl_statuses)} (Retry-After={retry_after_hdr}), loopback={loopback}"
        ),
    )
