"""
Phase R0 -> R4 Behavioral Backend & Study Reproducers (`tests/remediation/test_r0_uat_rc2_reproducers.py`).

Uses only existing `v0.8.1-rc1` public APIs and scripts so `Gate R0` compiles cleanly and fails strictly
on behavioral `AssertionError`s before `Phases R1–R4` land:
  1. `UAT-007`: Blinded rotatable WebGL starting view and static starting view must match Studio's exact
     Three.js (`LDrawTransforms` `S = diag(1, -1, 1)`) handedness (`sign(x_red - x_white)` on an asymmetric
     chiral LDraw assembly) and render unbadged perspective starting views (zero `"FRONT (+Y->-Y)"` header).
  2. `UAT-005`: Teapot (`marc4c_01_teapot.jpg`) under `OPEN_CATALOG` must exhibit both a co-located
     handle through-hole (`realized_interior_void_px >= 12` & spatial overlap with source handle hole,
     zero outer-bbox fallback) AND `>= 40 LDU` (`>= 2` full studs) of 3D front-to-back belly-vs-limb rounding.
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
import sys
import numpy as np
from PIL import Image
from scipy.ndimage import binary_fill_holes

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.intent_interpretation import resolve_request_interpretation
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.field_adapters import (
    _extract_loop_aperture_holes,
    execute_route_b_orchestration,
)
from mixer_architect.perception.segmentation import extract_foreground_coverage_matte
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.dual_renderer import (
    compute_studio_threejs_camera_fit,
    evaluate_source_photo_reprojection,
    extract_mpd_world_triangles,
    render_unbadged_studio_starting_view,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_blinded_pack_module():
    spec = importlib.util.spec_from_file_location(
        "build_blinded_recognition_pack",
        REPO_ROOT / "scripts" / "build_blinded_recognition_pack.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_blinded_recognition_pack"] = mod
    spec.loader.exec_module(mod)
    return mod


def _studio_threejs_screen_x_sign(pt_tb: tuple[float, float, float]) -> float:
    """
    Exact screen-horizontal sign in Studio (`LDrawTransforms.ts` `S = diag(1, -1, 1)` + `SceneManager.ts`
    `azimuthDeg = 215, elevationDeg = 28`):
      `V_LDraw = (X_tb, -Z_tb, Y_tb)` -> `V_Three = (X_tb, +Z_tb, +Y_tb)`.
      `dir_3js = (sin 215° cos 28°, sin 28°, cos 215° cos 28°)`.
      `forward = -dir_3js`, `worldUp = (0, 1, 0)`, `right = normalize(forward x worldUp)`.
    """
    az = math.radians(215.0)
    el = math.radians(28.0)
    dir_3 = np.array([math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)], dtype=np.float64)
    fwd_3 = -dir_3
    up_3 = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    right_3 = np.cross(fwd_3, up_3)
    right_3 /= np.linalg.norm(right_3)
    v_three = np.array([pt_tb[0], pt_tb[2], pt_tb[1]], dtype=np.float64)
    return float(np.dot(v_three, right_3))


def test_r0_uat007_blinded_trial_starting_view_matches_studio_chirality_and_unbadged_static_view(
    tmp_path: Path, official_ldraw_dir
) -> None:
    from playwright.sync_api import sync_playwright
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    mod = _load_blinded_pack_module()

    # Build chiral assembly: tall white tower (`color 15`) at (0, 0, z) + red arm (`color 4`) at (+80, 0, 0)
    asm = AssemblyState()
    for z_lvl in (0, 24, 48, 72):
        asm.place_root_part("3001", LDUFrame(0, (0, 0, z_lvl)), is_grounded=(z_lvl == 0), color_id=15)
    asm.place_root_part("3001", LDUFrame(0, (80, 0, 0)), is_grounded=True, color_id=4)
    chiral_mpd = asm.to_ldraw_mpd("chiral_probe.ldr")

    # Studio places (+80, 0, 0) relative to (0, 0, 36) with horizontal offset:
    expected_dx_studio = _studio_threejs_screen_x_sign((80.0, 0.0, 12.0)) - _studio_threejs_screen_x_sign(
        (0.0, 0.0, 48.0)
    )
    assert expected_dx_studio < 0.0  # In Studio, +X_tb projects to the LEFT of the central tower at az=215°!

    clean_mpd = mod.scrub_mpd_semantic_identifiers(chiral_mpd, "r_chiral")
    trial_html = tmp_path / "R-01-chiral.html"
    trial_html.write_text(mod._build_interactive_trial_html("R-01-chiral", clean_mpd, "tower"), encoding="utf-8")

    shot_png = tmp_path / "trial_start.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(trial_html.resolve().as_uri(), wait_until="load")
            page.locator("#gl").screenshot(path=shot_png)
        finally:
            browser.close()

    arr = np.asarray(Image.open(shot_png).convert("RGB"), dtype=np.int32)
    red_mask = (arr[:, :, 0] >= 145) & (arr[:, :, 0] - arr[:, :, 1] >= 75) & (arr[:, :, 0] - arr[:, :, 2] >= 75)
    white_mask = (arr[:, :, 0] >= 175) & (arr[:, :, 1] >= 175) & (arr[:, :, 2] >= 175)
    assert int(np.count_nonzero(red_mask)) >= 50 and int(np.count_nonzero(white_mask)) >= 100

    red_mean_x = float(np.mean(np.where(red_mask)[1]))
    white_mean_x = float(np.mean(np.where(white_mask)[1]))
    trial_dx = red_mean_x - white_mean_x

    # Trial starting view MUST have the exact same left/right chirality sign as Studio!
    assert (trial_dx < 0.0) == (expected_dx_studio < 0.0), (
        f"Trial starting view mirrored relative to Studio: trial_dx={trial_dx:.2f}, studio_dx={expected_dx_studio:.2f}"
    )

    # Static starting view MUST ALSO be unbadged (#0f172a border, 0 FRONT header) and share identical chirality!
    static_img = render_unbadged_studio_starting_view(clean_mpd, width=720, height=540)
    static_arr = np.asarray(static_img, dtype=np.int32)
    assert tuple(int(v) for v in static_arr[12, 20]) == (15, 23, 42)
    s_red = (static_arr[:, :, 0] >= 145) & (static_arr[:, :, 0] - static_arr[:, :, 1] >= 75)
    s_wht = (static_arr[:, :, 0] >= 175) & (static_arr[:, :, 1] >= 175) & (static_arr[:, :, 2] >= 175)
    assert (float(np.mean(np.where(s_red)[1])) - float(np.mean(np.where(s_wht)[1])) < 0.0) == (
        expected_dx_studio < 0.0
    )

    # Also verify asymmetric `airplane_tabletop_87.mpd` wing-slope & tail-vs-3957b-mast NDC parity!
    airplane_mpd = (
        REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"
    ).read_text(encoding="utf-8")
    tris_tb, _, _ = extract_mpd_world_triangles(airplane_mpd)
    tris_3js = tris_tb[:, [0, 2, 1], :][:, :, [0, 2, 1]]
    pts_3 = tris_3js.reshape(-1, 3)
    bmin_3, bmax_3 = np.min(pts_3, axis=0), np.max(pts_3, axis=0)
    cam = compute_studio_threejs_camera_fit(bmin_3, bmax_3, aspect=1280.0 / 800.0)

    def _proj_studio_ndc(pt_3js: tuple[float, float, float]) -> tuple[float, float]:
        rel = np.asarray(pt_3js, dtype=np.float64) - cam["eye"]
        z_d = float(np.dot(rel, cam["forward"]))
        nx = float(np.dot(rel, cam["right"])) / (z_d * cam["tan_half_h"])
        ny = float(np.dot(rel, cam["up"])) / (z_d * cam["tan_half_v"])
        return nx, ny

    clean_air = mod.scrub_mpd_semantic_identifiers(airplane_mpd, "r_air87")
    air_html = tmp_path / "R-02-air87.html"
    air_html.write_text(mod._build_interactive_trial_html("R-02-air87", clean_air, "airplane"), encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(air_html.resolve().as_uri(), wait_until="load")
            trial_proj = page.evaluate(
                """(pts) => {
                  const m = buildMvpMatrix(1280.0 / 800.0);
                  const c = GEOM.center;
                  return pts.map(([wx, wy, wz]) => {
                    const x = wx - c[0], y = wy - c[1], z = wz - c[2];
                    const cx = m[0]*x + m[4]*y + m[8]*z + m[12];
                    const cy = m[1]*x + m[5]*y + m[9]*z + m[13];
                    const cw = m[3]*x + m[7]*y + m[11]*z + m[15];
                    return [cx / cw, cy / cw];
                  });
                }""",
                [[30.0, 104.0, 100.0], [250.0, 104.0, 100.0], [140.0, 112.0, 250.0], [110.0, 216.0, 70.0]],
            )
        finally:
            browser.close()

    st_pts = [
        _proj_studio_ndc((30.0, 104.0, 100.0)),
        _proj_studio_ndc((250.0, 104.0, 100.0)),
        _proj_studio_ndc((140.0, 112.0, 250.0)),
        _proj_studio_ndc((110.0, 216.0, 70.0)),
    ]
    for (sx, sy), (tx, ty) in zip(st_pts, trial_proj):
        assert abs(sx - tx) <= 1e-3 and abs(sy - ty) <= 1e-3, f"Studio vs Trial NDC mismatch: {(sx, sy)} vs {(tx, ty)}"


def test_r0_uat005_teapot_co_located_handle_hole_and_belly_depth_taper() -> None:
    teapot_jpg = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_01_teapot.jpg"
    raw_img = Image.open(teapot_jpg).convert("RGB")
    raw_rgb = np.asarray(raw_img, dtype=np.uint8)
    seg = extract_foreground_coverage_matte(raw_img, use_birefnet_mps=False, locality_policy=LocalityPolicy.OFFLINE)
    fg_mask = seg.hard_foreground_mask
    x0, y0, x1, y1 = seg.crop_box_xyxy
    src_hole_crop, _ = _extract_loop_aperture_holes(fg_mask[y0:y1, x0:x1])
    assert int(np.sum(src_hole_crop)) >= 48

    req = ArchitectRequest(
        request_id="r0-teapot-open",
        text_prompt="teapot",
        image_path=str(teapot_jpg),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    ctx = JobExecutionContext(job_id="job-r0-teapot", request=req)
    intent = resolve_request_interpretation(req)
    ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
    res = execute_route_b_orchestration(
        ctx, intent, ledger, KernelCapabilityAdapter(), ProviderRegistry(), {}
    )
    assert res.mpd_text is not None
    asm = reconstruct_assembly_from_mpd_strict(res.mpd_text).assembly

    # 1. Strict co-located interior through-hole check (NO outer-bbox empty-space fallback!)
    expected_handle_hole = np.zeros_like(fg_mask, dtype=bool)
    expected_handle_hole[y0:y1, x0:x1] = src_hole_crop
    ev = evaluate_source_photo_reprojection(asm, raw_rgb, fg_mask, azimuth_deg=180.0, elevation_deg=0.0)
    ev_fg = np.asarray(ev.foreground_mask, dtype=bool)
    realized_interior_void_px = int(np.sum(binary_fill_holes(ev_fg) & (~ev_fg)))
    co_located_void_px = int(np.sum((~ev_fg) & expected_handle_hole))
    assert realized_interior_void_px >= 12, f"Expected true interior loop hole, got {realized_interior_void_px} px"
    assert co_located_void_px >= int(0.25 * int(np.sum(expected_handle_hole))), (
        f"Expected co-located handle through-hole overlap, got {co_located_void_px}"
    )

    # 2. 3D sculptural belly rounding: central belly Y-depth must exceed handle/spout limb Y-depth by >= 40 LDU (2 studs)!
    upper_boxes = [b for p in asm.placed_parts.values() for b in p.world_boxes if b.zmin >= 24]
    xmin, xmax = min(b.xmin for b in upper_boxes), max(b.xmax for b in upper_boxes)
    col_yspans = []
    for cx in range(xmin, xmax, 20):
        cb = [b for b in upper_boxes if b.xmin < cx + 20 and b.xmax > cx]
        if cb:
            col_yspans.append(max(b.ymax for b in cb) - min(b.ymin for b in cb))
    belly_max_y = max(col_yspans)
    limb_min_y = min(col_yspans[0], col_yspans[-1])
    assert (belly_max_y - limb_min_y) >= 40, (
        f"Expected >= 40 LDU (2 studs) of 3D belly-to-limb depth rounding, got belly={belly_max_y}, limb={limb_min_y} ({col_yspans})"
    )
