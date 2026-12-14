"""Record one Studio journey through its production browser UI."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

UAT = Path(__file__).resolve().parents[1]
if str(UAT) not in sys.path:
    sys.path.insert(0, str(UAT))

from uat_harness.assertions import refuse_optimized_python_if_enabled  # noqa: E402
from uat_harness.oracles import verify_bricklink_xml_and_5bucket_oracle  # noqa: E402
from uat_harness.runner import INSPECT_CLOCK_TEST_IDS, query_studio_health, redact_secrets  # noqa: E402
from uat_harness.schema import canonical_mpd_sha256_from_bytes, sha256_bytes  # noqa: E402
from uat_harness.verifier import stamp_png_provenance  # noqa: E402

FIXTURE = UAT.parent / "tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd"
CALIBRATED_FIXTURE = UAT.parent / "tests/fixtures/airplane_v082_calibrated/airplane_calibrated_tabletop.mpd"
CLOCKS = INSPECT_CLOCK_TEST_IDS


def run(args):
    refuse_optimized_python_if_enabled()
    started = datetime.now(timezone.utc)
    run_id = f"{started:%Y%m%dT%H%M%SZ}-{args.case}-{uuid4().hex[:8]}"
    folder = UAT / "runs" / run_id
    folder.mkdir(parents=True)
    print(folder, flush=True)
    clock = time.monotonic()

    health_info = query_studio_health(args.url, timeout_s=3.0) or {}
    cand_digest = str(health_info.get("candidate_digest") or args.target_build)

    result = {
        "schema_version": "2.0",
        "id": run_id,
        "attempt_id": run_id,
        "scenario": args.case,
        "started_utc": started.isoformat(),
        "url": args.url,
        "target_build": args.target_build,
        "candidate_digest": cand_digest,
        "observed_health": health_info,
        "viewport": [args.width, 900],
        "headed": args.headed,
        "os": platform.platform(),
        "automation": "INCOMPLETE",
        "automation_outcome": "INCOMPLETE",
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "budgets_seconds": {"build": args.build_seconds, "render": args.render_seconds},
        "events": [],
        "page_errors": [],
        "harness_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=UAT, text=True).strip(),
    }
    output = folder / "result.json"
    manifest_items = []

    def safe_error(error):
        return redact_secrets(str(error), [os.environ.get("UAT_STUDIO_TOKEN")])

    def persist():
        tmp = output.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        tmp.replace(output)

    def index_file(role: str, fpath: Path, step: str) -> None:
        raw_b = fpath.read_bytes()
        manifest_items.append(
            {
                "attempt_id": run_id,
                "role": role,
                "rel_path": fpath.name,
                "bytes": len(raw_b),
                "raw_sha256": sha256_bytes(raw_b),
                "canonical_mpd_sha256": (
                    canonical_mpd_sha256_from_bytes(raw_b) if fpath.suffix.lower() in (".mpd", ".ldr") else None
                ),
                "producing_step": step,
            }
        )
        (folder / "artifact_manifest.json").write_text(
            json.dumps({"attempt_id": run_id, "candidate_digest": cand_digest, "artifacts": manifest_items}, indent=2)
            + "\n",
            encoding="utf-8",
        )

    def event(label, **values):
        result["events"].append({"s": round(time.monotonic() - clock, 2), "step": label, **values})
        persist()

    def take(page, name, role="screenshot"):
        out_png = folder / f"{name}.png"
        page.screenshot(path=out_png, timeout=8000)
        stamp_png_provenance(out_png, attempt_id=run_id, candidate_digest=cand_digest, step=name)
        index_file(role, out_png, name)
        event(name)

    def open_file(page, path):
        with page.expect_file_chooser(timeout=8000) as chooser:
            page.get_by_role("button", name="Open model…").click()
        chooser.value.set_files(path)

    def inspect(page):
        page.get_by_test_id("workspace-tab-inspect").click(timeout=4000)
        fields = {key: page.get_by_test_id(key).inner_text(timeout=2500) for key in CLOCKS}
        event("Inspect", **fields)
        return fields

    def rendered(page, label, expected=None):
        pill = page.get_by_test_id("viewport-load-status-pill")
        if expected is None:
            pattern = re.compile(r"^Loaded ([1-9]\d*) of \1$")
        else:
            pattern = re.compile(rf"^Loaded {expected} of {expected}$")
        count = 0
        for _ in range(3):
            expect(pill).to_have_text(pattern, timeout=args.render_seconds * 1000)
            m = pattern.match(pill.inner_text().strip())
            if m is not None:
                count = int(expected) if expected is not None else int(m.group(1))
                break
        else:
            raise ValueError(
                f"Viewport load status pill did not settle on {pattern.pattern!r}: {pill.inner_text()!r}"
            )
        expect(page.locator("canvas").first).to_be_visible()
        take(page, f"{label}-unattended", role="screenshot_unattended")
        fields = inspect(page)
        if (
            fields["clock-state-viewport-asset"] != "LOADED_COMPLETE"
            or fields["diag-clock-failed-instances"] != "0"
            or not fields["diag-clock-first-frame-ms"].endswith(" ms")
            or not fields["diag-clock-drawable-counts"].startswith(f"{count} / {count} ")
        ):
            raise ValueError(f"Incomplete rendered result: {fields}")
        take(page, f"{label}-inspect", role="screenshot_inspect")
        page.get_by_test_id("workspace-tab-build").click()
        return count

    def settings(page):
        page.get_by_test_id("btn-change-settings").click()
        page.get_by_test_id("select-scale-preset").select_option("MINI")
        expect(page.get_by_test_id("scale-preset-MINI")).to_contain_text("st")
        event("compact estimate", text=page.get_by_test_id("scale-preset-MINI").inner_text())
        take(page, "compact-settings", role="screenshot_settings")
        page.get_by_role("button", name="Back to Build").click()
        expect(page.get_by_test_id("compact-settings-summary")).to_contain_text("Compact")
        expect(page.get_by_test_id("architect-prompt-input")).to_have_value("airplane")

    def select_kit(page):
        page.get_by_test_id("mode-tab-EXTENDED_1").click()
        page.get_by_test_id("btn-choose-kit-inspect").click()
        page.get_by_test_id("select-inventory-preset").select_option("10698-nested-400")
        page.get_by_test_id("workspace-tab-build").click()
        expect(page.get_by_test_id("mode-tab-EXTENDED_1")).to_contain_text("400")

    def check_kit(page):
        page.get_by_test_id("workspace-tab-inspect").click()
        expect(page.get_by_test_id("badge-zero-overruns")).to_have_text("0 Inventory Overruns")
        expect(page.get_by_test_id("bucket-supplied")).to_have_text("400")
        return {
            "supplied": int(page.get_by_test_id("bucket-supplied").inner_text()),
            "exterior_skin": int(page.get_by_test_id("bucket-exterior-skin").inner_text()),
            "hidden_core": int(page.get_by_test_id("bucket-hidden-core").inner_text()),
            "reserved": int(page.get_by_test_id("bucket-reserved").inner_text()),
            "remaining": int(page.get_by_test_id("bucket-remaining").inner_text()),
        }

    def photo(page):
        path = UAT.parent / "benchmarks/fixtures/marc4c_real_photos/marc4c_01_teapot.jpg"
        page.get_by_test_id("btn-toggle-reference").click()
        page.get_by_role("button", name="Photo Reference").click()
        with page.expect_file_chooser() as chooser:
            page.get_by_test_id("input-upload-photo").click()
        chooser.value.set_files(path)
        expect(page.get_by_role("img", name="Uploaded reference subject")).to_be_visible()
        take(page, "reference-preview", role="screenshot_reference_preview")

    def recovery(page):
        open_file(page, FIXTURE)
        rendered(page, "known-good", 87)
        invalid = folder / "broken.mixer.zip"
        invalid.write_bytes(b"Invalid archive for the Studio file-open scenario.")
        index_file("input_invalid_zip", invalid, "write_invalid_zip")
        open_file(page, invalid)
        error = page.get_by_test_id("file-error-banner")
        expect(error).to_be_visible(timeout=15000)
        event("rejected invalid ZIP", message=error.inner_text())
        take(page, "file-open-error", role="screenshot_invalid_zip_error")
        page.get_by_test_id("btn-dismiss-error").click()
        expect(error).to_be_hidden()
        expect(page.get_by_test_id("doc-filename-badge")).to_contain_text(FIXTURE.name)
        expect(page.get_by_test_id("viewport-load-status-pill")).to_have_text("Loaded 87 of 87")
        copy_path = folder / "recovered.mpd"
        copy_path.write_bytes(FIXTURE.read_bytes())
        index_file("input_recovered_mpd", copy_path, "write_recovered_copy")
        open_file(page, copy_path)
        expect(page.get_by_test_id("doc-filename-badge")).to_contain_text(copy_path.name)
        rendered(page, "recovered", 87)

    def visit(browser):
        context = browser.new_context(viewport={"width": args.width, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda error: result["page_errors"].append(safe_error(error)))
        return page

    persist()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not args.headed)
            result["browser"] = f"Chromium {browser.version}"
            page = visit(browser)
            stage = "environment"
            try:

                def navigate(page):
                    nonlocal stage
                    stage = "environment"
                    response = page.goto(args.url, wait_until="domcontentloaded", timeout=20000)
                    if response is None or not response.ok:
                        raise RuntimeError("Studio entry URL did not serve a successful response")
                    if os.environ.get("UAT_STUDIO_TOKEN"):
                        token = page.get_by_test_id("input-studio-auth-token")
                        token.wait_for(state="visible", timeout=10000)
                        if urlsplit(page.url)[:2] != urlsplit(args.url)[:2]:
                            raise ValueError("Studio login redirected to a different origin")
                        token.fill(os.environ["UAT_STUDIO_TOKEN"])
                        page.get_by_role("button", name="Unlock Studio").click()
                        expect(token).to_be_hidden()
                    stage = "journey"
                    expect(page.get_by_role("button", name="Open model…")).to_be_visible(timeout=15000)

                navigate(page)
                take(page, "01-entry", role="screenshot_entry")
                if args.case == "open":
                    open_target = CALIBRATED_FIXTURE if CALIBRATED_FIXTURE.is_file() else FIXTURE
                    expected_bricks = 111 if open_target == CALIBRATED_FIXTURE else 87
                    open_file(page, open_target)
                    expect(page.get_by_test_id("doc-filename-badge")).to_contain_text(open_target.name)
                    rendered(page, "02-opened", expected_bricks)
                    page.get_by_role("button", name="Fit model").click()
                    take(page, "03-after-fit", role="screenshot_after_fit")
                elif args.case == "recovery":
                    recovery(page)
                else:
                    prompt = {"kit": args.kit_prompt, "reference": "teapot"}.get(args.case, "airplane")
                    page.get_by_test_id("architect-prompt-input").fill(prompt)
                    if args.case == "kit":
                        select_kit(page)
                    elif args.case == "reference":
                        photo(page)
                    else:
                        page.get_by_role("button", name="All parts", exact=True).click()
                        if args.case == "settings":
                            settings(page)
                    revision = page.get_by_test_id("header-scene-revision")
                    previous_revision = revision.inner_text()
                    event("submit " + prompt, settings=page.get_by_test_id("compact-settings-summary").inner_text())
                    page.get_by_test_id("btn-generate-build").click()
                    expect(page.get_by_test_id("banner-running-job")).to_be_visible(timeout=10000)
                    event("job visible", banner=page.get_by_test_id("banner-running-job").inner_text())
                    take(page, "02-progress", role="screenshot_progress")
                    if args.case == "settings":
                        job = page.get_by_test_id("banner-active-job-id").inner_text()
                        for tab in ("settings", "inspect", "build"):
                            page.get_by_test_id(f"workspace-tab-{tab}").click()
                            expect(page.get_by_test_id("banner-active-job-id")).to_have_text(job)
                            take(page, f"running-{tab}", role="screenshot_running_tab")
                    badge = page.get_by_test_id("badge-job-terminal-status")
                    expect(badge).to_have_text(re.compile(r"^(?!RUNNING$).+$"), timeout=args.build_seconds * 1000)
                    terminal = badge.inner_text()
                    partial_allowed = args.case in ("settings", "kit") and terminal == "CERTIFIED_PARTIAL"
                    event("Studio build outcome", terminal=terminal)
                    if terminal != "SUCCEEDED" and not partial_allowed:
                        raise ValueError(f"Studio build status: {terminal}")
                    expect(revision).not_to_have_text(previous_revision)
                    event("new model revision", revision=revision.inner_text())
                    count = rendered(page, "03-generated")
                    if args.case == "settings":
                        area = page.locator("canvas").first.bounding_box()
                        x = area["x"] + area["width"] / 2
                        y = area["y"] + area["height"] / 2
                        page.mouse.move(x, y)
                        page.mouse.down()
                        page.mouse.move(x + 80, y + 30, steps=10)
                        page.mouse.up()
                        take(page, "after-orbit", role="screenshot_after_orbit")
                    if args.case == "kit":
                        buckets = check_kit(page)
                        active_mpd_txt = page.get_by_test_id("mpd-raw-textarea").input_value()
                        with page.expect_download() as wanted:
                            page.get_by_test_id("btn-export-bricklink-xml").click()
                        xml = folder / "wanted.xml"
                        wanted.value.save_as(xml)
                        index_file("exported_bricklink_xml", xml, "export_bricklink_xml")
                        lot_check = verify_bricklink_xml_and_5bucket_oracle(
                            xml,
                            active_mpd_txt,
                            observed_buckets=buckets,
                            expected_supplied_total=400,
                        )
                        if not lot_check["passed"]:
                            raise ValueError(
                                f"Exported BrickLink XML / 5-bucket ledger mismatch: {lot_check['mismatch_kind']} ({lot_check})"
                            )
                        event("verified exact XML lots and 5 buckets", lot_count=lot_check["observed_lot_count"])
                        take(page, "inventory-export", role="screenshot_inventory_export")
                        page.get_by_test_id("workspace-tab-build").click()
                    elif args.case == "reference":
                        metric = page.get_by_test_id("metric-silhouette-iou")
                        expect(metric).to_have_text(re.compile(r"^[\d.]+%$"))
                        event("photo comparison", silhouette=metric.inner_text())
                        take(page, "reference-comparison", role="screenshot_reference_comparison")
                    with page.expect_download(timeout=20000) as download:
                        page.get_by_role("button", name="Download verified bundle").click()
                    bundle = folder / "saved.mixer.zip"
                    download.value.save_as(bundle)
                    index_file("saved_bundle_zip", bundle, "download_verified_bundle")
                    event(
                        "downloaded",
                        suggested_filename=download.value.suggested_filename,
                        bytes=bundle.stat().st_size,
                        sha256=hashlib.sha256(bundle.read_bytes()).hexdigest(),
                    )
                    page.context.close()
                    page = visit(browser)
                    navigate(page)
                    open_file(page, bundle)
                    expect(page.get_by_test_id("doc-verified-pill")).to_have_text("Verified", timeout=20000)
                    rendered(page, "04-reopened", count)
                    if args.case == "kit":
                        check_kit(page)
                        take(page, "reopened-kit", role="screenshot_reopened_kit")
                if result["page_errors"]:
                    raise ValueError("Uncaught browser exception during the journey")
                result["automation"] = "PASS"
                result["automation_outcome"] = "PASS"
            except Exception as exc:
                outcome = "BLOCKED" if stage == "environment" else "FAIL"
                result["automation"] = outcome
                result["automation_outcome"] = outcome
                result["error"] = safe_error(exc)
                for capture in (lambda: take(page, "failure", role="screenshot_failure"), lambda: inspect(page)):
                    try:
                        capture()
                    except Exception as capture_error:
                        event("diagnostic unavailable", reason=safe_error(capture_error))
            finally:
                browser.close()
    except Exception as exc:
        result["automation"] = "BLOCKED"
        result["automation_outcome"] = "BLOCKED"
        result["error"] = safe_error(exc)
    event("end")
    print(result["automation"], result.get("error", "visual review pending"))
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[result["automation"]]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=["open", "airplane", "settings", "recovery", "kit", "reference"])
    p.add_argument("--url", default="http://127.0.0.1:8765")
    p.add_argument("--target-build", required=True, help="Build identifier supplied by the operator")
    p.add_argument("--width", type=int, choices=[768, 1440], default=1440)
    p.add_argument("--build-seconds", type=int, default=120)
    p.add_argument("--render-seconds", type=int, default=45)
    p.add_argument("--kit-prompt", default="medieval watchtower with spire", help="Prompt for the finite-kit journey")
    p.add_argument("--headed", action="store_true")
    args = p.parse_args()
    address = urlsplit(args.url)
    if (
        address.scheme not in ("http", "https")
        or not address.hostname
        or address.username is not None
        or address.query
        or address.fragment
    ):
        p.error("use an HTTP(S) Studio URL without credentials, query or fragment")
    if min(args.build_seconds, args.render_seconds) < 1:
        p.error("time budgets must be positive")
    sys.exit(run(args))
