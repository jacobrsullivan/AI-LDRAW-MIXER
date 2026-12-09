"""
Gate Z3 — Three-Feature Teapot Photo Evaluation (`UAT-005` & `App. A Z3b`).

Compares identical `marc4c_01_teapot.jpg` source, crop, and camera views across `10698-nested-400`
and confirmed `OPEN_CATALOG`, saving front and side PNGs and scoring three features separately:
  1. Spout overhang (lateral protrusion above `z >= 16 LDU`, unbridged by any full-width plinth),
  2. Handle loop opening (non-zero open background void inside the handle cutout region of the
     realized brick assembly's front render — proving the handle is NOT filled solid),
  3. Ceramic colour fidelity (`source_photo_mean_delta_e00` & kit-vs-open oracle `ΔE_00`).
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_fill_holes

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
    TerminalStatus,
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
    evaluate_source_photo_reprojection,
    render_presentation_4view,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_z3_teapot_400pc_vs_open_catalog_front_side_and_three_separate_features(
    tmp_path: Path,
) -> None:
    teapot_jpg = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_01_teapot.jpg"
    raw_img = Image.open(teapot_jpg).convert("RGB")
    raw_rgb = np.asarray(raw_img, dtype=np.uint8)
    seg = extract_foreground_coverage_matte(raw_img, use_birefnet_mps=False, locality_policy=LocalityPolicy.OFFLINE)
    fg_mask = seg.hard_foreground_mask
    x0, y0, x1, y1 = seg.crop_box_xyxy
    src_hole_crop, _ = _extract_loop_aperture_holes(fg_mask[y0:y1, x0:x1])
    expected_handle_hole = np.zeros_like(fg_mask, dtype=bool)
    expected_handle_hole[y0:y1, x0:x1] = src_hole_crop
    expected_hole_px = int(np.sum(expected_handle_hole))
    assert expected_hole_px >= 400, f"Expected clear interior handle hole in source teapot matte, got {expected_hole_px}"

    results = {}
    for arm, snap in [
        ("open_catalog", InventoryInputSnapshot(mode="OPEN_CATALOG")),
        (
            "kit_400pc",
            InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-nested-400",
            ),
        ),
    ]:
        req = ArchitectRequest(
            request_id=f"z3-teapot-{arm}",
            text_prompt="teapot",
            image_path=str(teapot_jpg),
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            locality_policy=LocalityPolicy.OFFLINE,
            inventory_snapshot=snap,
        )
        ctx = JobExecutionContext(job_id=f"job-z3-teapot-{arm}", request=req)
        intent = resolve_request_interpretation(req)
        ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        res = execute_route_b_orchestration(
            ctx,
            intent,
            ledger,
            KernelCapabilityAdapter(),
            ProviderRegistry(),
            {},
        )
        assert res.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
        assert res.mpd_text is not None

        # Retain full 4-view sheet + true FRONT (`top-left`) and RIGHT (`top-right`) panels in tmp_path
        sheet = render_presentation_4view(res.mpd_text)
        sheet_img = sheet if isinstance(sheet, Image.Image) else Image.fromarray(sheet)
        w_s, h_s = sheet_img.size
        four_view_png = tmp_path / f"teapot_{arm}_4view.png"
        front_png = tmp_path / f"teapot_{arm}_front.png"
        side_png = tmp_path / f"teapot_{arm}_side.png"
        sheet_img.save(four_view_png)
        sheet_img.crop((0, 0, w_s // 2, h_s // 2)).save(front_png)
        sheet_img.crop((w_s // 2, 0, w_s, h_s // 2)).save(side_png)
        assert four_view_png.stat().st_size > 2000 and front_png.stat().st_size > 1000 and side_png.stat().st_size > 1000

        recon = reconstruct_assembly_from_mpd_strict(res.mpd_text)
        asm = recon.assembly

        # Feature 1: Spout & handle lateral overhang above z >= 16 LDU vs grounded foot width
        all_boxes = [b for p in asm.placed_parts.values() for b in p.world_boxes]
        total_xmin = min(b.xmin for b in all_boxes)
        total_xmax = max(b.xmax for b in all_boxes)
        total_span_x = total_xmax - total_xmin
        foot_boxes = [b for b in all_boxes if b.zmin == 0]
        foot_span_x = max(b.xmax for b in foot_boxes) - min(b.xmin for b in foot_boxes)

        # Feature 1b (`Phase R4`): 3D ceramic belly depth rounding (`belly_max_y - limb_min_y`)
        upper_boxes = [b for b in all_boxes if b.zmin >= 24]
        ux0, ux1 = min(b.xmin for b in upper_boxes), max(b.xmax for b in upper_boxes)
        col_yspans = []
        for cx in range(ux0, ux1, 20):
            cb = [b for b in upper_boxes if b.xmin < cx + 20 and b.xmax > cx]
            if cb:
                col_yspans.append(max(b.ymax for b in cb) - min(b.ymin for b in cb))
        belly_max_y = max(col_yspans)
        limb_min_y = min(col_yspans[0], col_yspans[-1])

        # Feature 2 (`Phase R4` strict gate): Co-located handle through-hole in front reprojection (NO outer-bbox bypass!)
        ev = evaluate_source_photo_reprojection(
            asm, raw_rgb, fg_mask, azimuth_deg=180.0, elevation_deg=0.0
        )
        ev_fg = np.asarray(ev.foreground_mask, dtype=bool)
        realized_interior_void = binary_fill_holes(ev_fg) & (~ev_fg)
        realized_interior_void_px = int(np.sum(realized_interior_void))
        co_located_void_px = int(np.sum((~ev_fg) & expected_handle_hole))
        co_located_interior_hole_px = int(
            np.sum(realized_interior_void & binary_dilation(expected_handle_hole, iterations=8))
        )

        results[arm] = {
            "res": res,
            "total_span_x": total_span_x,
            "foot_span_x": foot_span_x,
            "belly_depth_taper_ldu": belly_max_y - limb_min_y,
            "col_yspans": col_yspans,
            "realized_interior_void_px": realized_interior_void_px,
            "co_located_void_px": co_located_void_px,
            "co_located_interior_hole_px": co_located_interior_hole_px,
            "de00": float(res.reprojection_metrics["source_photo_mean_delta_e00"]),
            "kit_oracle_de00": float(res.reprojection_metrics["oracle_kit_palette_min_delta_e00"]),
            "open_oracle_de00": float(res.reprojection_metrics["open_catalog_oracle_min_delta_e00"]),
        }

    open_r = results["open_catalog"]
    kit_r = results["kit_400pc"]

    # 1. Spout/handle lateral span, unbridged underside overhang, and >= 40 LDU (2 studs) 3D belly rounding
    assert open_r["total_span_x"] >= 160, f"Expected >= 8-stud wide teapot, got {open_r['total_span_x']} LDU"
    assert open_r["foot_span_x"] < open_r["total_span_x"], (
        f"Base plinth bridged full width ({open_r['foot_span_x']} vs {open_r['total_span_x']} LDU)"
    )
    assert open_r["belly_depth_taper_ldu"] >= 40, (
        f"Expected >= 40 LDU (2 studs) of 3D belly-to-limb depth taper, got {open_r['belly_depth_taper_ldu']} ({open_r['col_yspans']})"
    )

    # 2. Strict co-located handle through-hole (ZERO outer-bbox empty-space bypass!)
    assert open_r["realized_interior_void_px"] >= 12, (
        f"Expected enclosed handle through-hole >= 12 px, got {open_r['realized_interior_void_px']}"
    )
    assert open_r["co_located_void_px"] >= int(0.25 * expected_hole_px), (
        f"Handle opening not co-located with source handle loop ({open_r['co_located_void_px']} vs {expected_hole_px})"
    )
    assert open_r["co_located_interior_hole_px"] >= 12, (
        f"Enclosed interior void did not overlap source handle loop ({open_r['co_located_interior_hole_px']} px)"
    )

    # 3. Ceramic colour accuracy, zero neutral support-pillar color clash, & oracle metrics
    open_cids = {int(getattr(p, "color_id", 15)) for p in reconstruct_assembly_from_mpd_strict(open_r["res"].mpd_text).assembly.placed_parts.values()}
    assert open_cids.isdisjoint({15, 71, 72}), (
        f"OPEN_CATALOG ceramic teapot retained neutral white/grey support bricks: {sorted(open_cids)}"
    )
    assert open_r["de00"] <= 12.5, f"OPEN_CATALOG ceramic ΔE_00 too high: {open_r['de00']}"
    assert open_r["de00"] < kit_r["de00"], (
        f"OPEN_CATALOG ({open_r['de00']}) should improve ceramic colour match over 400-pc kit ({kit_r['de00']})"
    )
    assert "open_catalog_oracle_min_delta_e00" in kit_r["res"].reprojection_metrics
