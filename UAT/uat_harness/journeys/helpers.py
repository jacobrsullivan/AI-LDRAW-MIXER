"""
Shared Playwright Context, Picker Shim, Fixture Builder, and Render Wait Helpers
(`UAT/uat_harness/journeys/helpers.py`).
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import Any, Dict, Optional
import zipfile
import manifold3d as m3d
import numpy as np
from PIL import Image
import trimesh

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

AIRPLANE_87_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"
AIRPLANE_CALIBRATED_FIXTURE = (
    REPO_ROOT / "tests" / "fixtures" / "airplane_v082_calibrated" / "airplane_calibrated_tabletop.mpd"
)
AIRPLANE_PRE_ISSUE16_BOXY_FIXTURE = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v081_touching_unclutched_94"
    / "airplane_touching_unclutched_94.mpd"
)
V30_BIPLANE_ZIP_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "bundles_v30_baseline" / "v30_biplane.mixer.zip"
V30_BIPLANE_BUNDLE_JSON = REPO_ROOT / "tests" / "fixtures" / "bundles_v30_baseline" / "v30_biplane.bundle.json"
TEAPOT_PHOTO_FIXTURE = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_01_teapot.jpg"
HIPPO_PHOTO_FIXTURE = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_05_hippo.jpg"


_AMBIENT_EXTRA_HTTP_HEADERS: Dict[str, str] = {}


def set_ambient_extra_http_headers(headers: Optional[Dict[str, str]]) -> None:
    _AMBIENT_EXTRA_HTTP_HEADERS.clear()
    if headers:
        _AMBIENT_EXTRA_HTTP_HEADERS.update(headers)


def get_ambient_extra_http_headers() -> Dict[str, str]:
    return dict(_AMBIENT_EXTRA_HTTP_HEADERS)


def new_download_context(
    browser: Any,
    width: int,
    *,
    extra_http_headers: Optional[Dict[str, str]] = None,
) -> Any:
    """Create a fresh browser context forcing universal browser download fallback (`showSaveFilePicker` deleted)."""
    merged = dict(_AMBIENT_EXTRA_HTTP_HEADERS)
    if extra_http_headers:
        merged.update(extra_http_headers)
    kwargs: Dict[str, Any] = {"viewport": {"width": width, "height": 900}, "accept_downloads": True}
    if merged:
        kwargs["extra_http_headers"] = merged
    ctx = browser.new_context(**kwargs)
    ctx.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    return ctx


def new_opfs_or_handle_picker_context(browser: Any, width: int, *, method: str) -> Any:
    """
    Create a fresh browser context exposing `window.showSaveFilePicker` backed by real Chromium OPFS
    (`navigator.storage.getDirectory()`) when supported, or deterministic writable-handle shim on Firefox,
    with controllable `holdNextClose` and `abortNextPicker` hooks (`UAT-013`).
    """
    if method not in ("chromium_opfs", "writable_handle_shim"):
        raise ValueError(f"Unexpected picker evidence method: {method}")
    kwargs: Dict[str, Any] = {"viewport": {"width": width, "height": 900}, "accept_downloads": True}
    if _AMBIENT_EXTRA_HTTP_HEADERS:
        kwargs["extra_http_headers"] = dict(_AMBIENT_EXTRA_HTTP_HEADERS)
    ctx = browser.new_context(**kwargs)
    ctx.add_init_script(
        """
        window.__UAT013_RACE__ = {
          backend: 'UNINITIALIZED',
          pickerCalls: [],
          nextNames: [],
          holdNextClose: false,
          holdNextWrite: false,
          abortNextPicker: false,
          pendingCloseResolvers: [],
          pendingWriteResolvers: [],
          events: [],
          memFiles: {},
          releaseAllCloses() {
            const wlist = this.pendingWriteResolvers.splice(0);
            for (const fn of wlist) fn();
            const list = this.pendingCloseResolvers.splice(0);
            for (const fn of list) fn();
          },
          async readSavedText(name) {
            if (this.backend === 'OPFS_FILESYSTEM_FILE_HANDLE') {
              const root = await navigator.storage.getDirectory();
              const fh = await root.getFileHandle(name, { create: false });
              const f = await fh.getFile();
              return await f.text();
            }
            return Object.prototype.hasOwnProperty.call(this.memFiles, name) ? this.memFiles[name] : null;
          }
        };
        window.showSaveFilePicker = async (opts) => {
          const race = window.__UAT013_RACE__;
          if (race.abortNextPicker) {
            race.abortNextPicker = false;
            race.events.push('picker_aborted');
            throw new DOMException('The user aborted a request.', 'AbortError');
          }
          const chosenName = race.nextNames.shift() || (opts && opts.suggestedName) || 'saved.mpd';
          race.pickerCalls.push(chosenName);
          race.events.push('picker_opened:' + chosenName);
          let realOpfsHandle = null;
          try {
            if (USE_OPFS && navigator.storage && typeof navigator.storage.getDirectory === 'function') {
              const root = await navigator.storage.getDirectory();
              const cand = await root.getFileHandle(chosenName, { create: true });
              if (cand && typeof cand.createWritable === 'function') {
                realOpfsHandle = cand;
                race.backend = 'OPFS_FILESYSTEM_FILE_HANDLE';
              }
            }
          } catch (_e) {}
          if (!realOpfsHandle) {
            race.backend = 'WRITABLE_HANDLE_SHIM';
          }
          return {
            name: chosenName,
            getFile: async () => {
              if (realOpfsHandle) return await realOpfsHandle.getFile();
              return new File([race.memFiles[chosenName] || ''], chosenName, { type: 'text/plain' });
            },
            createWritable: async () => {
              const shouldHoldClose = race.holdNextClose;
              const shouldHoldWrite = race.holdNextWrite;
              race.holdNextClose = false;
              race.holdNextWrite = false;
              if (realOpfsHandle) {
                const stream = await realOpfsHandle.createWritable();
                return {
                  write: async (d) => {
                    if (shouldHoldWrite) {
                      race.events.push('holding_write:' + chosenName);
                      await new Promise((res) => race.pendingWriteResolvers.push(res));
                    }
                    await stream.write(d);
                  },
                  close: async () => {
                    if (shouldHoldClose) {
                      race.events.push('holding_close:' + chosenName);
                      await new Promise((res) => race.pendingCloseResolvers.push(res));
                    }
                    await stream.close();
                    race.events.push('closed:' + chosenName);
                  }
                };
              }
              let buf = '';
              return {
                write: async (d) => {
                  if (shouldHoldWrite) {
                    race.events.push('holding_write:' + chosenName);
                    await new Promise((res) => race.pendingWriteResolvers.push(res));
                  }
                  buf = typeof d === 'string' ? d : await d.text();
                },
                close: async () => {
                  if (shouldHoldClose) {
                    race.events.push('holding_close:' + chosenName);
                    await new Promise((res) => race.pendingCloseResolvers.push(res));
                  }
                  race.memFiles[chosenName] = buf;
                  race.events.push('closed:' + chosenName);
                }
              };
            }
          };
        };
        """.replace("USE_OPFS", "true" if method == "chromium_opfs" else "false")
    )
    return ctx


def open_file_via_chooser(page: Any, file_path: Path, *, discard_dirty: bool = False) -> None:
    from playwright.sync_api import expect

    page.wait_for_load_state("load")
    btn = page.get_by_test_id("btn-open-model")
    expect(btn).to_be_visible(timeout=15000)
    expect(page.get_by_test_id("input-open-model-files")).to_be_attached(timeout=10000)
    if discard_dirty:
        btn.click()
        expect(page.get_by_test_id("unsaved-changes-guard")).to_be_visible(timeout=5000)
        with page.expect_file_chooser(timeout=10000) as chooser:
            page.get_by_test_id("btn-guard-discard").click()
        chooser.value.set_files(str(file_path))
        return
    with page.expect_file_chooser(timeout=10000) as chooser:
        btn.click()
    chooser.value.set_files(str(file_path))


def wait_loaded_bricks(page: Any, expected_count: Optional[int] = None, timeout_ms: int = 45000) -> int:
    from playwright.sync_api import expect

    pill = page.get_by_test_id("viewport-load-status-pill")
    pat = (
        re.compile(rf"^Loaded ({expected_count}) of {expected_count}$")
        if expected_count is not None
        else re.compile(r"^Loaded ([1-9]\d*) of \1$")
    )
    for _ in range(3):
        expect(pill).to_have_text(pat, timeout=timeout_ms)
        m = pat.match(pill.inner_text().strip())
        if m is not None:
            return int(m.group(1))
    expect(pill).to_have_text(pat, timeout=timeout_ms)
    m_final = pat.match(pill.inner_text().strip())
    if m_final is None:
        raise RuntimeError(f"Viewport load pill did not settle on Loaded N of N: {pill.inner_text()!r}")
    return int(m_final.group(1))


def build_restart_94_mpd() -> str:
    lines = ["0 FILE restart_original_94.ldr"]
    for idx in range(94):
        lines.append(f"0 !MIXER_INST inst_b94_{idx + 1:03d}")
        lines.append(f"1 15 {(idx % 10) * 20} -{((idx // 10) + 1) * 24} 0 1 0 0 0 1 0 0 0 1 3001.dat")
    lines.append("0 NOFILE")
    return "\n".join(lines) + "\n"


def build_recolored_87_mpd(stamped_airplane_87: str) -> str:
    """Produce an 87-piece model with identical geometry/poses to `airplane_tabletop_87.mpd` but distinct colors (`71->1`, `15->14`)."""
    out = stamped_airplane_87.replace("\n1 71 ", "\n1 1 ").replace("\n1 15 ", "\n1 14 ")
    return out


def build_multisubmodel_stepped_mpd() -> str:
    """
    Supported multi-submodel MPD (`twin_turret_keep.ldr`) with TWO shared instances of `turret_unit.ldr`,
    a grounded baseplate course, and 2 `0 STEP` markers for editing/CoW/lock/scrubber tests.
    """
    return "\n".join(
        [
            "0 FILE twin_turret_keep.ldr",
            "0 !MIXER_INST base_west",
            "1 71 -40 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 !MIXER_INST base_east",
            "1 71 60 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 STEP",
            "0 !MIXER_INST sub_turret_west",
            "1 16 -40 -48 0 1 0 0 0 1 0 0 0 1 turret_unit.ldr",
            "0 !MIXER_INST sub_turret_east",
            "1 16 60 -48 0 1 0 0 0 1 0 0 0 1 turret_unit.ldr",
            "0 STEP",
            "0 NOFILE",
            "0 FILE turret_unit.ldr",
            "0 !MIXER_INST tur_b1",
            "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3003.dat",
            "0 !MIXER_INST tur_b2",
            "1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3003.dat",
            "0 NOFILE",
            "",
        ]
    )


def write_test_plinth_stl(out_path: Path) -> Path:
    c0 = m3d.Manifold.cube((80.0, 80.0, 24.0), False)
    c1 = m3d.Manifold.cube((40.0, 40.0, 24.0), False).translate((20.0, 20.0, 24.0))
    mesh = m3d.Manifold.batch_boolean([c0, c1], m3d.OpType.Add).to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.asarray(mesh.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(mesh.tri_verts, dtype=np.int32),
        process=False,
    )
    tm.export(str(out_path))
    return out_path


def write_spur_gear_stl(out_path: Path) -> Path:
    """Watertight 12-tooth spur gear sculpture on a display plinth (`UAT-009`)."""
    plinth = m3d.Manifold.cube((120.0, 80.0, 16.0), False)
    pedestal = m3d.Manifold.cube((48.0, 40.0, 32.0), False).translate((36.0, 20.0, 12.0))
    hub = (
        m3d.Manifold.cylinder(36.0, 42.0, 42.0, 24, False)
        .rotate((90.0, 0.0, 0.0))
        .translate((60.0, 58.0, 80.0))
    )
    parts = [plinth, pedestal, hub]
    for k in range(12):
        ang_deg = float(k) * 30.0
        tooth = (
            m3d.Manifold.cube((14.0, 36.0, 18.0), True)
            .translate((0.0, 0.0, 47.0))
            .rotate((0.0, ang_deg, 0.0))
            .translate((60.0, 40.0, 80.0))
        )
        parts.append(tooth)
    mesh = m3d.Manifold.batch_boolean(parts, m3d.OpType.Add).to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.asarray(mesh.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(mesh.tri_verts, dtype=np.int32),
        process=False,
    )
    tm.export(str(out_path))
    return out_path


def write_occluded_marker_mpd(out_path: Path) -> Path:
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    for z_lvl in (0, 24, 48, 72):
        asm.place_root_part("3001", LDUFrame(0, (0, 0, z_lvl)), is_grounded=(z_lvl == 0), color_id=15)
        asm.place_root_part("3001", LDUFrame(0, (80, 0, z_lvl)), is_grounded=(z_lvl == 0), color_id=15)
    asm.place_root_part("3003", LDUFrame(0, (40, 40, 0)), is_grounded=True, color_id=4)
    out_path.write_text(asm.to_ldraw_mpd("occluded_study_probe.ldr"), encoding="utf-8")
    return out_path


def write_asymmetric_chiral_probe_mpd(out_path: Path) -> Path:
    """Asymmetric model: tall white central tower (`color 15`) at `(0,0,z)` + bright red arm (`color 4`) at `(+80,0,0)`."""
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    for z_lvl in (0, 24, 48, 72):
        asm.place_root_part("3001", LDUFrame(0, (0, 0, z_lvl)), is_grounded=(z_lvl == 0), color_id=15)
    asm.place_root_part("3001", LDUFrame(0, (80, 0, 0)), is_grounded=True, color_id=4)
    asm.place_root_part("3001", LDUFrame(0, (80, 0, 24)), is_grounded=False, color_id=4)
    out_path.write_text(asm.to_ldraw_mpd("chiral_landmark_probe.ldr"), encoding="utf-8")
    return out_path


def count_red_pixels_in_png(png_path: Path) -> int:
    arr = np.asarray(Image.open(png_path).convert("RGB"), dtype=np.int32)
    red_mask = (arr[:, :, 0] >= 145) & (arr[:, :, 0] - arr[:, :, 1] >= 75) & (arr[:, :, 0] - arr[:, :, 2] >= 75)
    return int(np.count_nonzero(red_mask))


def extract_mpd_from_bundle_zip(bundle_zip_path: Path) -> str:
    """Read the primary `.mpd` / `.ldr` member from a persisted `.mixer.zip` bundle."""
    with zipfile.ZipFile(bundle_zip_path, "r") as zf:
        for name in sorted(zf.namelist()):
            low = name.lower()
            if low.endswith((".mpd", ".ldr")) and not low.endswith(".sidecar.json"):
                return zf.read(name).decode("utf-8")
    raise ValueError(f"No .mpd/.ldr payload found inside {bundle_zip_path}")


def assert_mpd_mechanical_clutch_and_dat_integrity(
    ctx_exec: Any,
    mpd_text: str,
    *,
    label: str,
    expected_max_components: int = 1,
    gap_threshold_ldu: float = 0.5,
    require_full_dat_coverage: bool = False,
) -> Dict[str, Any]:
    """
    Shared UAT Python clutch & `.dat` joint-gap gate (`Issue #18a`, `Phase F3a`, zero `ast.Assert`).
    Automatically records `mpd_text` on `ctx_exec`, evaluates `verify_delivered_mpd_dat_and_joints`,
    and emits + stamps + registers `clutch_isolation_overlay_<label>.png` whenever a fault occurs.
    """
    from mixer_architect.verification.clutch_overlay_renderer import (
        render_clutch_isolation_overlay_png,
        should_emit_clutch_isolation_overlay,
    )
    from mixer_architect.verification.ldraw_datum_guard import verify_delivered_mpd_dat_and_joints
    from ..verifier import stamp_png_provenance

    safe_label = re.sub(r"[^a-zA-Z0-9_-]+", "_", label).strip("_") or "mpd"
    ctx_exec.record_active_mpd(mpd_text, safe_label)

    dat_report = verify_delivered_mpd_dat_and_joints(
        mpd_text,
        max_clutch_components=expected_max_components,
        require_full_dat_coverage=require_full_dat_coverage,
    )
    emit_overlay = should_emit_clutch_isolation_overlay(
        dat_report,
        gap_threshold_ldu=gap_threshold_ldu,
        max_allowed_clutch_components=expected_max_components,
    )
    overlay_rel_name: Optional[str] = None
    overlay_meta: Optional[Dict[str, Any]] = None
    if emit_overlay:
        overlay_path = ctx_exec.att_dir / f"clutch_isolation_overlay_{safe_label}.png"
        _, overlay_meta = render_clutch_isolation_overlay_png(
            mpd_text,
            out_path=overlay_path,
            dat_report=dat_report,
            max_clutch_components=expected_max_components,
            gap_threshold_ldu=gap_threshold_ldu,
        )
        stamp_png_provenance(
            overlay_path,
            attempt_id=ctx_exec.attempt_id,
            candidate_digest=ctx_exec.environment_proof.candidate_digest,
            step=f"clutch_isolation_overlay:{safe_label}",
        )
        ctx_exec.register_artifact(
            "clutch_isolation_overlay",
            overlay_path,
            producing_step=f"clutch_dat_gate:{safe_label}",
            media_type="image/png",
        )
        overlay_rel_name = overlay_path.name

    gate_ok = (
        bool(dat_report.passed)
        and int(dat_report.clutch_component_count) <= int(expected_max_components)
        and float(dat_report.max_joint_gap_ldu) <= float(gap_threshold_ldu)
        and not emit_overlay
    )
    observed_payload: Dict[str, Any] = {
        "passed": gate_ok,
        "dat_status": dat_report.status.value,
        "clutch_component_count": int(dat_report.clutch_component_count),
        "max_joint_gap_ldu": float(dat_report.max_joint_gap_ldu),
        "reasons": list(dat_report.reasons),
        "overlay_artifact": overlay_rel_name,
    }
    if overlay_meta is not None:
        observed_payload["highlighted_offenders_count"] = len(overlay_meta.get("highlighted_offenders", ()))
    ctx_exec.recorder.check_true(
        f"{safe_label}_single_clutch_and_dat_integrity",
        gate_ok,
        expected={
            "max_clutch_components": int(expected_max_components),
            "max_joint_gap_ldu": f"<= {gap_threshold_ldu}",
        },
        observed=observed_payload,
        detail=(
            f"Emitted diagnostic overlay {overlay_rel_name}" if overlay_rel_name else ""
        ),
    )
    return observed_payload
