"""
Stage 2 Exit Gate Suite (`tests/remediation/test_uat27_stage2_isolation_and_oracles.py`).

Verifies all Stage 2 deliverables from `docs/plans/archive/enhancement-UAT-capabilities-27Nov.md`:
  1. `/api/health` exposes candidate build/UI/kernel/library identity (`candidate_digest`,
     `static_ui_index_sha256`, `static_ui_bundle_sha256`, `kernel_version`, `ldraw_library_available`).
  2. `IsolatedStudioService` sets BOTH `AI_LDRAW_MIXER_DATA_DIR` and `MIXER_DATA_DIR` to the disposable
     per-execution store even when `AI_LDRAW_MIXER_DATA_DIR` is inherited in `os.environ`, and
     `validate_no_unintended_mixed_origins` blocks mixed external+local URL pairs.
  3. Fault-survival run: in one planned run, (a) interrupt cell 1 mid-write (`INCOMPLETE`),
     (b) fail browser launch for cell 2 (`BLOCKED`), and (c) complete independent cell 3 (`PASS`).
     Verify the report shows all 3 outcomes (`INCOMPLETE`, `BLOCKED`, `PASS`), and rerunning on the
     same requested `--output-dir` creates a linked rerun directory preserving all original files!
  4. Two-browser preflight detects either missing engine (`chromium` or `firefox`) cleanly.
  5. Paired known-good & known-bad oracles (`Prove the oracle`) catch:
     - 5-piece starter wrong save (`PIECE_COUNT_MISMATCH`),
     - rejected malformed LDraw text (`REJECTED_TEXT_LEAKED`),
     - same-count (`87`-pc) wrong-color MPD (`SAME_COUNT_COLOR_OR_PART_MISMATCH`),
     - mutated BrickLink XML lot with identical total piece count (`BRICKLINK_LOT_PART_OR_COLOR_SUBSTITUTION_SAME_TOTAL`),
     - displaced enclosed opening away from expected teapot handle (`DISPLACED_ENCLOSED_VOID_AWAY_FROM_HANDLE`),
     - mirrored and viewport-clipped Studio images (`MIRRORED_ASYMMETRIC_LANDMARKS`, `VIEWPORT_EDGE_CLIPPING`),
     while preserving every observed bad artifact on disk.
  6. `UAT/scripts/run_browser.py` refuses `python -O`, and `uat_harness.oracles` rejects wrong-file
     fixtures under both normal Python and `python -O`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw, ImageOps
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UAT_DIR = REPO_ROOT / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from mixer_architect.identity_and_locks import stamp_persistent_instance_tags  # noqa: E402
from mixer_studio_server.app import create_studio_server_app  # noqa: E402
from uat_harness.catalogue import load_scenario_catalogue  # noqa: E402
from uat_harness.oracles import (  # noqa: E402
    compute_expected_bricklink_lots_from_mpd,
    verify_bricklink_xml_and_5bucket_oracle,
    verify_colocated_handle_void_oracle,
    verify_mpd_document_identity_oracle,
    verify_studio_screenshot_asymmetric_landmarks_oracle,
)
from uat_harness.runner import (  # noqa: E402
    AttemptExecutionContext,
    IsolatedStudioService,
    SimulatedMidWriteInterruption,
    finalize_planned_ledger_and_v2_summary,
    make_environment_proof,
    preflight_browser_engines,
    prepare_exclusive_run_directory,
    validate_no_unintended_mixed_origins,
)
from uat_harness.schema import build_planned_cells  # noqa: E402
from uat_harness.verifier import stamp_png_provenance, verify_run_directory  # noqa: E402

AIRPLANE_87 = REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"


def test_stage2_health_identity_dual_data_dir_isolation_and_mixed_origin_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, official_ldraw_dir
) -> None:
    app = create_studio_server_app()
    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["version"] == "0.8.1"
    assert health["kernel_version"] == "5.4.1"
    assert len(health["static_ui_index_sha256"]) == 64
    assert len(health["static_ui_bundle_sha256"]) == 64
    assert health["candidate_digest"].startswith("v0.8.1-kernel5.4.1-ui")
    assert isinstance(health["ldraw_library_available"], bool)

    # Mixed local + external origins are forbidden unless explicitly opted in
    with pytest.raises(ValueError, match="MIXED_TARGET_ORIGINS_FORBIDDEN"):
        validate_no_unintended_mixed_origins("https://staging.example.com", None)
    with pytest.raises(ValueError, match="MIXED_TARGET_ORIGINS_FORBIDDEN"):
        validate_no_unintended_mixed_origins("https://staging.example.com", "http://127.0.0.1:9001")
    validate_no_unintended_mixed_origins("http://127.0.0.1:8765", "http://127.0.0.1:8766")

    # Inherited `AI_LDRAW_MIXER_DATA_DIR` MUST NOT leak into an isolated local Studio spawn!
    poisoned_shared_dir = tmp_path / "inherited_poisoned_store"
    poisoned_shared_dir.mkdir()
    monkeypatch.setenv("AI_LDRAW_MIXER_DATA_DIR", str(poisoned_shared_dir))

    isolated_store = tmp_path / "disposable_cell_store"
    srv = IsolatedStudioService(data_dir=isolated_store, auth_token="secret-stage2-tok")
    try:
        live_h = srv.start()
        assert live_h["auth_required"] is True
        assert live_h["candidate_digest"] == health["candidate_digest"]
        assert (isolated_store / "serve_stdout.log").is_file()
        assert list(poisoned_shared_dir.iterdir()) == [], (
            "Inherited AI_LDRAW_MIXER_DATA_DIR leaked files instead of using disposable store!"
        )
        # Verify token redaction in log tail helper
        assert "secret-stage2-tok" not in srv.read_log_tail()
    finally:
        srv.stop()


def test_stage2_interrupted_blocked_and_passing_cells_survive_and_rerun_links_without_clobber(
    tmp_path: Path,
) -> None:
    cat = load_scenario_catalogue()
    # Plan 3 cells across 2 engines:
    # - Cell 0 (chromium):save.dirty-refresh-and-guard -> interrupted mid-write (`INCOMPLETE`)
    # - Cell 1 (chromium):recovery.auth-valid-and-invalid-first -> succeeds (`PASS`)
    # - Cell 2 (webkit_missing):save.dirty-refresh-and-guard -> missing browser engine (`BLOCKED`)
    s_save = cat.by_id["save.dirty-refresh-and-guard"]
    s_auth = cat.by_id["recovery.auth-valid-and-invalid-first"]
    cand = "v0.8.1-kernel5.4.1-uistage2"

    cells_chrom = build_planned_cells(
        candidate_digest=cand,
        profile="pr",
        browsers=["chromium"],
        widths=[1440],
        scenarios_override=[s_save, s_auth],
        catalogue=cat,
    )
    cells_missing_eng = build_planned_cells(
        candidate_digest=cand,
        profile="pr",
        browsers=["firefox"],
        widths=[1440],
        scenarios_override=[s_save],
        catalogue=cat,
    )
    planned = [*cells_chrom, *cells_missing_eng]

    requested_out = tmp_path / "stage2_matrix_out"
    run_dir, prior_dir, _ = prepare_exclusive_run_directory(requested_out)
    assert run_dir == requested_out.resolve()
    assert prior_dir is None

    def _persist_ledger() -> None:
        finalize_planned_ledger_and_v2_summary(
            run_dir,
            planned,
            candidate_digest=cand,
            profile="pr",
            requested_selectors=["UAT-011", "UAT-012"],
            catalogue=cat,
        )

    _persist_ledger()

    # Two-browser preflight detects missing/simulated-broken engine cleanly
    class _FakePW:
        class chromium:
            @staticmethod
            def launch(headless: bool = True):
                class _B:
                    version = "159.0"

                    def close(self) -> None:
                        pass

                return _B()

    launched, blocked_engines = preflight_browser_engines(
        _FakePW(), ["chromium", "firefox"], simulated_broken_browsers=["firefox"]
    )
    assert "chromium" in launched and "firefox" in blocked_engines
    launched["chromium"].close()

    # Also verify missing chromium is detected if chromium fails
    launched_2, blocked_2 = preflight_browser_engines(
        _FakePW(), ["chromium", "firefox"], simulated_broken_browsers=["chromium"]
    )
    assert "chromium" in blocked_2 and "firefox" in blocked_2

    base_env = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={"status": "ok", "version": "0.8.1", "kernel_version": "5.4.1", "candidate_digest": cand, "static_ui_index_sha256": "a" * 64},
        browser_family="chromium",
        browser_version="Chromium 159.0",
        width=1440,
        context_temperature="COLD_FRESH_CONTEXT",
        service_store_temperature="COLD_DISPOSABLE_STORE",
        parts_model_cache_state="COLD",
        data_dir=tmp_path / "store1",
        runner_file=Path(__file__),
    )

    # Cell 0: Interrupted mid-write!
    ctx0 = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=planned[0],
        attempt_id="att-00-interrupted",
        environment_proof=base_env,
        on_persist_ledger=_persist_ledger,
    )
    ctx0.write_start_record()
    partial_shot = ctx0.att_dir / "01_partial_before_crash.png"
    Image.new("RGB", (24, 24), (20, 40, 60)).save(partial_shot, format="PNG")
    stamp_png_provenance(partial_shot, attempt_id=ctx0.attempt_id, candidate_digest=cand, step="partial")
    ctx0.register_artifact("screenshot_after_reload_dirty", partial_shot, producing_step="reload")
    try:
        ctx0.checkpoint("writing_saved_mpd")
        raise SimulatedMidWriteInterruption("Simulated abrupt process interruption mid-write")
    except SimulatedMidWriteInterruption:
        pass  # Intentionally leaves `start.json` without `result.json` -> `INCOMPLETE`!

    # Cell 2 (firefox): Blocked by engine preflight!
    env_ff = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={"status": "ok", "version": "0.8.1", "kernel_version": "5.4.1", "candidate_digest": cand, "static_ui_index_sha256": "a" * 64},
        browser_family="firefox",
        browser_version="UNAVAILABLE",
        width=1440,
        context_temperature="COLD_FRESH_CONTEXT",
        service_store_temperature="COLD_DISPOSABLE_STORE",
        parts_model_cache_state="COLD",
        data_dir=tmp_path / "store2",
        runner_file=Path(__file__),
    )
    ctx2 = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=planned[2],
        attempt_id="att-02-blocked-firefox",
        environment_proof=env_ff,
        on_persist_ledger=_persist_ledger,
    )
    ctx2.write_start_record()
    ctx2.finalize(
        "BLOCKED",
        expected_summary="Firefox launch",
        observed_summary=blocked_engines["firefox"],
        error_message=blocked_engines["firefox"],
    )

    # Cell 1 (chromium independent cell): Succeeds cleanly!
    ctx1 = AttemptExecutionContext(
        run_dir=run_dir,
        planned_cell=planned[1],
        attempt_id="att-01-passing-auth",
        environment_proof=base_env,
        on_persist_ledger=_persist_ledger,
    )
    ctx1.write_start_record()
    for role_name, fname, col in (
        ("screenshot_auth_modal", "01_modal.png", (15, 23, 42)),
        ("screenshot_invalid_token_error", "02_err.png", (110, 30, 30)),
        ("screenshot_post_login_airplane_87", "03_ok.png", (30, 110, 50)),
    ):
        p = ctx1.att_dir / fname
        Image.new("RGB", (28, 28), col).save(p, format="PNG")
        stamp_png_provenance(p, attempt_id=ctx1.attempt_id, candidate_digest=cand, step=role_name)
        ctx1.register_artifact(role_name, p, producing_step=role_name)
    for req_a in planned[1].required_assertions:
        ctx1.recorder.check_true(req_a, True)
    ctx1.finalize(
        "PASS",
        expected_summary="0 pre-login leaks + post-login 87/87",
        observed_summary="0 leaks, 87/87 rendered",
    )

    v2_sum = finalize_planned_ledger_and_v2_summary(
        run_dir,
        planned,
        candidate_digest=cand,
        profile="pr",
        requested_selectors=["UAT-011", "UAT-012"],
        catalogue=cat,
    )
    assert v2_sum["disposition_counts"]["INCOMPLETE"] == 1
    assert v2_sum["disposition_counts"]["BLOCKED"] == 1
    assert v2_sum["disposition_counts"]["PASS"] == 1
    assert v2_sum["all_planned_cells_satisfied"] is False

    # Snapshot hashes of every file in `run_dir` before rerun!
    orig_files_hashes = {
        p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(run_dir.rglob("*"))
        if p.is_file()
    }

    # Rerun pointing at the EXACT SAME `requested_out` -> allocates exclusive linked rerun dir & preserves original!
    rerun_dir, linked_prior, prior_cell_map = prepare_exclusive_run_directory(requested_out)
    assert rerun_dir != run_dir
    assert linked_prior == run_dir
    assert prior_cell_map[planned[0].cell_key.key_string()] == "att-00-interrupted"
    assert prior_cell_map[planned[2].cell_key.key_string()] == "att-02-blocked-firefox"

    after_files_hashes = {
        p.relative_to(run_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(run_dir.rglob("*"))
        if p.is_file()
    }
    assert orig_files_hashes == after_files_hashes, "Rerun mutated or clobbered original run directory files!"


def test_stage2_paired_good_and_bad_oracles_and_optimized_python_enforcement(tmp_path: Path) -> None:
    stamped_87, _ = stamp_persistent_instance_tags(AIRPLANE_87.read_text(encoding="utf-8"))

    # --- Oracle 1: MPD Document Identity (Good vs 5-pc starter vs Rejected LDraw vs 87-pc Wrong Color) ---
    good_87 = tmp_path / "good_airplane_87.mpd"
    good_87.write_text(stamped_87, encoding="utf-8")
    assert verify_mpd_document_identity_oracle(good_87, stamped_87, require_exact_raw_bytes=True)["passed"] is True

    bad_starter_5pc = tmp_path / "bad_starter_5pc.mpd"
    bad_starter_5pc.write_text(
        "\n".join(
            [
                "0 FILE courtyard_keep.ldr",
                *[f"1 71 {i * 20} -24 0 1 0 0 0 1 0 0 0 1 3001.dat" for i in range(5)],
                "0 NOFILE\n",
            ]
        ),
        encoding="utf-8",
    )
    res_5pc = verify_mpd_document_identity_oracle(bad_starter_5pc, stamped_87)
    assert res_5pc["passed"] is False and res_5pc["mismatch_kind"] == "PIECE_COUNT_MISMATCH"
    assert bad_starter_5pc.is_file()  # Observed bad artifact preserved

    bad_rejected = tmp_path / "bad_rejected.ldr"
    bad_rejected.write_text("1 15 0 0 0 1 0\nmalformed_rejected_line\n", encoding="utf-8")
    res_rej = verify_mpd_document_identity_oracle(bad_rejected, stamped_87)
    assert res_rej["passed"] is False and res_rej["mismatch_kind"] == "REJECTED_TEXT_LEAKED"
    assert bad_rejected.is_file()

    # Exact 87 pieces & identical poses, but grey (`color 71`) changed to yellow (`color 14`)!
    wrong_color_txt = stamped_87.replace("\n1 71 ", "\n1 14 ")
    assert wrong_color_txt != stamped_87
    bad_same_cnt_color = tmp_path / "bad_same_count_87_wrong_color.mpd"
    bad_same_cnt_color.write_text(wrong_color_txt, encoding="utf-8")
    res_col = verify_mpd_document_identity_oracle(bad_same_cnt_color, stamped_87)
    assert res_col["passed"] is False
    assert res_col["observed_piece_count"] == 87 == res_col["expected_piece_count"]
    assert res_col["mismatch_kind"] == "SAME_COUNT_COLOR_OR_PART_MISMATCH"

    # --- Oracle 2: BrickLink XML Exact Lot + Mapped Color + 5-Bucket Conservation ---
    exp_lots = compute_expected_bricklink_lots_from_mpd(stamped_87)
    good_xml = tmp_path / "good_wanted.xml"
    xml_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<INVENTORY>"]
    for (pid, bl_col), qty in exp_lots.items():
        xml_lines.extend(
            [
                "  <ITEM>",
                "    <ITEMTYPE>P</ITEMTYPE>",
                f"    <ITEMID>{pid}</ITEMID>",
                f"    <COLOR>{bl_col}</COLOR>",
                f"    <MINQTY>{qty}</MINQTY>",
                "  </ITEM>",
            ]
        )
    xml_lines.append("</INVENTORY>\n")
    good_xml.write_text("\n".join(xml_lines), encoding="utf-8")
    good_buckets = {"supplied": 400, "exterior_skin": 70, "hidden_core": 17, "reserved": 0, "remaining": 313}
    assert (
        verify_bricklink_xml_and_5bucket_oracle(
            good_xml, stamped_87, observed_buckets=good_buckets, expected_supplied_total=400
        )["passed"]
        is True
    )

    # Mutate first lot's color while keeping `sum(MINQTY)` == 87!
    first_pid, first_col = next(iter(exp_lots.keys()))
    bad_xml = tmp_path / "bad_swapped_color_same_total.xml"
    bad_xml.write_text(
        good_xml.read_text(encoding="utf-8").replace(
            f"<ITEMID>{first_pid}</ITEMID>\n    <COLOR>{first_col}</COLOR>",
            f"<ITEMID>{first_pid}</ITEMID>\n    <COLOR>{first_col + 77}</COLOR>",
            1,
        ),
        encoding="utf-8",
    )
    res_xml_bad = verify_bricklink_xml_and_5bucket_oracle(
        bad_xml, stamped_87, observed_buckets=good_buckets, expected_supplied_total=400
    )
    assert res_xml_bad["passed"] is False
    assert res_xml_bad["observed_total_qty"] == 87 == res_xml_bad["expected_total_qty"]
    assert res_xml_bad["mismatch_kind"] == "BRICKLINK_LOT_PART_OR_COLOR_SUBSTITUTION_SAME_TOTAL"

    # --- Oracle 3: Teapot Co-Located Enclosed Handle Void ---
    src_hole = np.zeros((96, 96), dtype=bool)
    src_hole[32:56, 14:30] = True  # Expected left handle aperture (384 px)

    good_fg = np.zeros((96, 96), dtype=bool)
    good_fg[20:76, 8:80] = True
    good_fg[34:54, 16:28] = False  # Enclosed opening right inside the expected handle!
    assert verify_colocated_handle_void_oracle(good_fg, src_hole)["passed"] is True

    # Displaced hole: enclosed hole is on the RIGHT (cols 58..72), while left handle is open background (unenclosed)!
    displaced_fg = np.zeros((96, 96), dtype=bool)
    displaced_fg[20:76, 32:84] = True
    displaced_fg[34:54, 58:72] = False  # 280 px enclosed void, but AWAY from `src_hole`!
    res_disp = verify_colocated_handle_void_oracle(displaced_fg, src_hole)
    assert res_disp["total_enclosed_void_px"] >= 200
    assert res_disp["unenclosed_bg_at_handle_px"] >= 300
    assert res_disp["colocated_enclosed_void_px"] == 0
    assert res_disp["passed"] is False
    assert res_disp["mismatch_kind"] == "DISPLACED_ENCLOSED_VOID_AWAY_FROM_HANDLE"

    # --- Oracle 4: Studio Untouched Image Asymmetric Landmarks & Edge Clipping ---
    good_img = Image.new("RGB", (320, 220), (15, 23, 42))
    draw = ImageDraw.Draw(good_img)
    draw.rectangle([70, 80, 120, 150], fill=(205, 35, 35))   # Red wing/arm on LEFT
    draw.rectangle([155, 60, 215, 155], fill=(235, 238, 242))  # White body on RIGHT
    good_png = tmp_path / "good_studio.png"
    good_img.save(good_png, format="PNG")
    assert (
        verify_studio_screenshot_asymmetric_landmarks_oracle(
            good_png, good_png, expected_red_minus_white_dx_sign=-1
        )["passed"]
        is True
    )

    mirrored_png = tmp_path / "bad_mirrored_studio.png"
    ImageOps.mirror(good_img).save(mirrored_png, format="PNG")
    res_mir = verify_studio_screenshot_asymmetric_landmarks_oracle(
        mirrored_png, good_png, expected_red_minus_white_dx_sign=-1
    )
    assert res_mir["passed"] is False
    assert res_mir["mismatch_kind"] == "MIRRORED_ASYMMETRIC_LANDMARKS"

    clipped_img = Image.new("RGB", (320, 220), (15, 23, 42))
    draw_c = ImageDraw.Draw(clipped_img)
    draw_c.rectangle([0, 80, 120, 150], fill=(205, 35, 35))  # Clipped against x=0 border!
    draw_c.rectangle([155, 60, 215, 155], fill=(235, 238, 242))
    clipped_png = tmp_path / "bad_clipped_studio.png"
    clipped_img.save(clipped_png, format="PNG")
    res_clip = verify_studio_screenshot_asymmetric_landmarks_oracle(
        clipped_png, good_png, expected_red_minus_white_dx_sign=-1
    )
    assert res_clip["passed"] is False
    assert res_clip["mismatch_kind"] == "VIEWPORT_EDGE_CLIPPING"

    # --- Optimized Python (`python -O`) Refusal on `run_browser.py` + Oracle Rejection under `-O` ---
    opt_browser = subprocess.run(
        [sys.executable, "-O", str(UAT_DIR / "scripts" / "run_browser.py"), "open", "--target-build", "test"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert opt_browser.returncode != 0
    assert "OptimizedPythonBlockedError" in (opt_browser.stderr + opt_browser.stdout)

    opt_oracle = subprocess.run(
        [
            sys.executable,
            "-O",
            "-c",
            (
                "import sys; from pathlib import Path; sys.path.insert(0, 'UAT'); "
                "from uat_harness.oracles import verify_mpd_document_identity_oracle; "
                f"r = verify_mpd_document_identity_oracle(Path({str(bad_starter_5pc)!r}), Path({str(good_87)!r}).read_text()); "
                "sys.exit(0 if (not __debug__ and r['passed'] is False and r['mismatch_kind'] == 'PIECE_COUNT_MISMATCH') else 1)"
            ),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert opt_oracle.returncode == 0, opt_oracle.stderr


def test_stage2_verifier_accepts_partial_run_pack_cleanly(tmp_path: Path) -> None:
    # Verify our Stage 2 partial pack structure passes mechanical integrity checks in `verify_run_directory`
    cat = load_scenario_catalogue()
    s_auth = cat.by_id["recovery.auth-valid-and-invalid-first"]
    cand = "v0.8.1-stage2-ver"
    planned = build_planned_cells(
        candidate_digest=cand, profile="pr", browsers=["chromium"], widths=[1440], scenarios_override=[s_auth]
    )
    rdir, _, _ = prepare_exclusive_run_directory(tmp_path / "clean_v2_pack")
    env = make_environment_proof(
        requested_target="http://127.0.0.1:8765",
        observed_origin="http://127.0.0.1:8765",
        health={"status": "ok", "version": "0.8.1", "kernel_version": "5.4.1", "candidate_digest": cand, "static_ui_index_sha256": "b" * 64},
        browser_family="chromium",
        browser_version="Chromium 159",
        width=1440,
        context_temperature="COLD_FRESH_CONTEXT",
        service_store_temperature="COLD_DISPOSABLE_STORE",
        parts_model_cache_state="COLD",
        data_dir=tmp_path / "d",
        runner_file=Path(__file__),
    )
    ctx = AttemptExecutionContext(run_dir=rdir, planned_cell=planned[0], attempt_id="att-s2-ok", environment_proof=env)
    ctx.write_start_record()
    for role_name, fname in (
        ("screenshot_auth_modal", "1.png"),
        ("screenshot_invalid_token_error", "2.png"),
        ("screenshot_post_login_airplane_87", "3.png"),
    ):
        p = ctx.att_dir / fname
        Image.new("RGB", (20, 20), (40, 50, 60)).save(p, format="PNG")
        stamp_png_provenance(p, attempt_id=ctx.attempt_id, candidate_digest=cand, step=role_name)
        ctx.register_artifact(role_name, p)
    for req_a in planned[0].required_assertions:
        ctx.recorder.check_true(req_a, True)
    ctx.finalize("PASS", expected_summary="ok", observed_summary="ok")
    finalize_planned_ledger_and_v2_summary(rdir, planned, candidate_digest=cand, profile="pr", requested_selectors=["UAT-012"])
    ver = verify_run_directory(rdir, expected_candidate_digest=cand, require_all_planned_satisfied=True)
    assert ver["passed"] is True, ver["violations"]

def test_backend_digest_changes_with_shipped_backend_code(tmp_path: Path) -> None:
    from mixer_studio_server.app import _backend_digest

    package = tmp_path / "mixer_architect"
    package.mkdir()
    module = package / "coordinator.py"
    module.write_bytes(b"revision = 1")
    initial = _backend_digest([package])
    cache = package / "__pycache__"
    cache.mkdir()
    (cache / "coordinator.pyc").write_bytes(b"cache")
    assert _backend_digest([package]) == initial
    module.write_bytes(b"revision = 2")
    assert _backend_digest([package]) != initial
