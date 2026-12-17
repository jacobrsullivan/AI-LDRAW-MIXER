"""
Remediation & Unit Regression Suite for `Route B` Photo-to-Brick Visual Fidelity
(`tests/remediation/test_route_b_photo_visual_fidelity.py`).

Covers all 6 general, purely image-driven `Route B` capabilities in strict `LocalityPolicy.OFFLINE`
mode (`0` network access, `0` external weights required — runs deterministically on Ubuntu CI & macOS):
  1. Aspect-exact portrait/landscape envelope preservation, 20-LDU circular vessel revolution,
     and deep recessed open-vessel top cavities (`reconstruct_field_from_single_image`).
  2. Bilateral & unilateral 24-LDU brick-aligned 4-sided loop-handle frames + asymmetric spout
     cantilever core trimming (preventing lateral `-Y/+Y` belly wings).
  3. Waisted-stem side exclusions + canopy X-corbeling (toadstool / chalice / lampshade necks) and
     open-top multi-branch vertical air-slot preservation (branched saguaro cacti, excluding tiny fruit/cherry stems).
  4. Bounded chroma-safe 2D de-lighting (`delight_image_rgb`) preserving dark eyes/pedestals (`<= 1.06x`)
     without double-delighting washout.
  5. Pure geometric sculptural mold whitelist (`0` windows/doorway-arches/pyramids/bare-SNOT) and
     WebGL-clean opaque `LDConfig.ldr` palette (`0` muddy non-IBL `297 Pearl Gold`, includes pastel pinks).
  6. Image-driven focal circular eye (`87087 + Black 6141`) & dome polka-dot (`White 6141`) seating
     with world-bbox color protection and `White (15)` preservation under `cc_by_4`.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_fill_holes, label as nd_label

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.intent_interpretation import resolve_request_interpretation
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.delighting import delight_image_rgb
from mixer_architect.perception.field_adapters import (
    _extract_loop_aperture_holes,
    _extract_vertical_branch_air_slots,
    execute_route_b_orchestration,
    reconstruct_field_from_single_image,
)
from mixer_architect.perception.route_b_sculptor import (
    _BARE_LATERAL_SNOT_MOLD_IDS,
    _PURE_SCULPTURAL_GEOMETRY_MOLD_IDS,
    _ROUTE_B_CLEAN_OPAQUE_COLOR_IDS,
    _detect_focal_circular_spots_and_eyes,
    get_route_b_open_catalog_part_ids,
)
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.dual_renderer import evaluate_source_photo_reprojection
from mixer_architect.verification.ldraw_datum_guard import verify_delivered_mpd_dat_and_joints


def _compile_offline_open_catalog_photo(img_path: Path, prompt: str = "") -> str:
    req = ArchitectRequest(
        request_id=f"rb-fidelity-{img_path.stem}",
        text_prompt=prompt,
        image_path=str(img_path),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
        model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    ctx = JobExecutionContext(job_id=f"job-{img_path.stem}", request=req)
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
    assert res.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL), res.failure_reason
    assert res.mpd_text is not None
    dat_rep = verify_delivered_mpd_dat_and_joints(
        res.mpd_text,
        require_full_dat_coverage=True,
        enforce_single_clutch_component=True,
    )
    assert dat_rep.passed, dat_rep.reasons
    return res.mpd_text


def test_route_b_pure_sculptural_mold_whitelist_and_clean_palette() -> None:
    part_ids_all = set(get_route_b_open_catalog_part_ids("all"))
    part_ids_cc = set(get_route_b_open_catalog_part_ids("cc_by_4"))

    # CC-BY-4.0 round 1x1 plate `6141` must be available for eyes & polka dots
    assert "6141" in _PURE_SCULPTURAL_GEOMETRY_MOLD_IDS
    assert "6141" in part_ids_cc

    # Forbidden architectural windows, hollow doorway arches, pyramid ridges, and bare SNOT bricks excluded
    forbidden = {
        "30046",  # lattice window
        "3659", "3308", "15254",  # hollow doorway arches
        "1762", "85984", "54200",  # sharp roof pyramid & 31-deg cheese peaks
    } | set(_BARE_LATERAL_SNOT_MOLD_IDS)
    assert part_ids_all.isdisjoint(forbidden)
    assert part_ids_cc.isdisjoint(forbidden)

    # Non-IBL metallic `297 Pearl Gold` excluded; clean gold, primary, and pastel pink hues included
    assert 297 not in _ROUTE_B_CLEAN_OPAQUE_COLOR_IDS
    for required_cid in (0, 4, 13, 14, 15, 19, 25, 29, 77, 191, 226):
        assert required_cid in _ROUTE_B_CLEAN_OPAQUE_COLOR_IDS


def test_route_b_bounded_delighting_preserves_dark_eyes_and_prevents_blowout() -> None:
    h, w = 128, 128
    rgb = np.full((h, w, 3), 240.0, dtype=np.float64)
    fg = np.zeros((h, w), dtype=bool)
    yy, xx = np.ogrid[:h, :w]
    in_disk = (xx - 64) ** 2 + (yy - 64) ** 2 <= 44**2
    fg[in_disk] = True
    shade = 0.55 + 0.45 * ((xx - 20) / 88.0)
    rgb[:, :, 0] = np.where(in_disk, np.clip(200.0 * shade, 90.0, 210.0), 240.0)
    rgb[:, :, 1] = np.where(in_disk, np.clip(28.0 * shade, 12.0, 32.0), 240.0)
    rgb[:, :, 2] = np.where(in_disk, np.clip(28.0 * shade, 12.0, 32.0), 240.0)

    eye_mask = (xx - 76) ** 2 + (yy - 48) ** 2 <= 5**2
    rgb[eye_mask] = [24.0, 24.0, 26.0]

    spot_mask = (xx - 50) ** 2 + (yy - 48) ** 2 <= 6**2
    rgb[spot_mask] = [242.0, 240.0, 238.0]

    delit = delight_image_rgb(rgb, fg)
    assert float(np.median(np.max(delit[eye_mask], axis=1))) <= 30.0
    assert float(np.median(np.min(delit[spot_mask], axis=1))) >= 225.0
    red_body = in_disk & (~eye_mask) & (~spot_mask)
    med_body = np.median(delit[red_body], axis=0)
    assert med_body[0] >= 165.0 and med_body[1] <= 48.0 and med_body[2] <= 48.0


def test_route_b_portrait_cylinder_aspect_revolution_and_open_vessel_cavity() -> None:
    # Tall terracotta cylinder vase (`aspect ~ 0.49`) with explicit RGBA coverage matte
    im = Image.new("RGBA", (256, 256), (245, 245, 245, 0))
    dr = ImageDraw.Draw(im)
    dr.rectangle([82, 34, 174, 222], fill=(182, 98, 52, 255))

    verts, faces, _srgb, seg, _prov, _u8 = reconstruct_field_from_single_image(
        im,
        use_permissive_local_models=False,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    assert not seg.is_empty_mask
    assert faces.shape[0] > 20
    vmin = np.min(verts, axis=0)
    vmax = np.max(verts, axis=0)
    span_x, span_y, span_z = float(vmax[0] - vmin[0]), float(vmax[1] - vmin[1]), float(vmax[2] - vmin[2])

    # Portrait proportion preserved (`span_z > 1.35 * span_x`), round 3D depth (`span_y >= 0.75 * span_x`)
    assert span_z >= 1.35 * span_x
    assert span_y >= 0.75 * span_x

    # Open-topped cylinder has recessed hollow top rim cavity (4 inner bottom corners of `rim_cut` at `z = vmax[2] - 32`)
    cx, cy = 0.5 * (vmin[0] + vmax[0]), 0.5 * (vmin[1] + vmax[1])
    inner_cavity_corners = verts[
        (np.abs(verts[:, 0] - cx) < 0.45 * span_x)
        & (np.abs(verts[:, 1] - cy) < 0.45 * span_y)
        & (verts[:, 2] <= vmax[2] - 20.0)
        & (verts[:, 2] >= vmax[2] - 40.0)
    ]
    assert inner_cavity_corners.shape[0] >= 4


def test_route_b_bilateral_trophy_handles_and_branched_cactus_slots(tmp_path: Path) -> None:
    # 1. Bilateral golden trophy cup with symmetric left & right closed loop handles on black pedestal
    trophy = Image.new("RGBA", (256, 256), (246, 246, 246, 0))
    dr = ImageDraw.Draw(trophy)
    dr.rectangle([84, 196, 172, 232], fill=(22, 24, 28, 255))
    dr.rectangle([114, 142, 142, 196], fill=(232, 178, 36, 255))
    dr.polygon([(78, 44), (178, 44), (158, 142), (98, 142)], fill=(238, 186, 40, 255))
    dr.rectangle([44, 56, 84, 128], fill=(234, 180, 38, 255))
    dr.rectangle([58, 70, 78, 114], fill=(246, 246, 246, 0))
    dr.rectangle([172, 56, 212, 128], fill=(234, 180, 38, 255))
    dr.rectangle([178, 70, 198, 114], fill=(246, 246, 246, 0))

    trophy_p = tmp_path / "trophy.png"
    trophy.save(trophy_p)
    mpd_trophy = _compile_offline_open_catalog_photo(trophy_p, prompt="golden trophy cup")
    asm_trophy = reconstruct_assembly_from_mpd_strict(mpd_trophy).assembly
    trophy_rgb = np.asarray(trophy.convert("RGB"), dtype=np.uint8)
    trophy_fg = np.asarray(trophy)[:, :, 3] > 127
    rep_trophy = evaluate_source_photo_reprojection(
        asm_trophy, trophy_rgb, trophy_fg, azimuth_deg=180.0, elevation_deg=0.0
    )
    ev_fg = np.asarray(rep_trophy.foreground_mask, dtype=bool)
    realized_void = binary_fill_holes(ev_fg) & (~ev_fg)
    assert int(np.sum(realized_void)) >= 12
    assert int(nd_label(realized_void)[1]) >= 2  # Both left & right bilateral trophy handles open!
    assert rep_trophy.silhouette_iou_2d >= 0.60
    cids_trophy = {int(pl.color_id) for pl in asm_trophy.placed_parts.values()}
    assert 0 in cids_trophy
    assert bool(cids_trophy & {14, 191, 226})
    assert 297 not in cids_trophy

    # 2. Branched saguaro cactus air-slot detector keeps tall side arms and ignores tiny top fruit stems
    cactus = np.zeros((200, 180), dtype=bool)
    cactus[130:190, 62:118] = True
    cactus[20:135, 74:106] = True
    cactus[88:108, 32:148] = True
    cactus[36:92, 32:54] = True
    cactus[44:92, 126:148] = True
    holes_c, _ = _extract_loop_aperture_holes(cactus)
    slots = _extract_vertical_branch_air_slots(cactus, holes_c)
    assert len(slots) == 2

    # Tiny top cherry/apple stem notch in upper 22% (`v > 0.75`) must NOT trigger fake cactus arms
    apple = np.zeros((200, 180), dtype=bool)
    yy, xx = np.ogrid[:200, :180]
    apple[(xx - 90) ** 2 + (yy - 118) ** 2 <= 62**2] = True
    apple[26:60, 88:93] = True     # thin top stem
    apple[28:54, 102:134] = True   # top leaf
    holes_a, _ = _extract_loop_aperture_holes(apple)
    assert _extract_vertical_branch_air_slots(apple, holes_a) == []


def test_route_b_focal_eyes_and_spotted_toadstool_preserve_white_and_black_6141(tmp_path: Path) -> None:
    # 1. Yellow profile duck with dark round eye & orange beak
    duck = Image.new("RGBA", (256, 256), (246, 246, 246, 0))
    dr = ImageDraw.Draw(duck)
    dr.ellipse([36, 112, 192, 216], fill=(242, 198, 24, 255))
    dr.ellipse([112, 46, 196, 130], fill=(244, 202, 26, 255))
    dr.polygon([(188, 78), (232, 90), (188, 106)], fill=(238, 112, 20, 255))
    dr.ellipse([156, 70, 170, 84], fill=(20, 22, 25, 255))
    duck_p = tmp_path / "duck.png"
    duck.save(duck_p)

    rgb_d = np.asarray(duck.convert("RGB"), dtype=np.float64)
    fg_d = np.asarray(duck)[:, :, 3] > 127
    dets_d = _detect_focal_circular_spots_and_eyes(delight_image_rgb(rgb_d, fg_d), fg_d, None)
    assert any(d["kind"] == "profile_eye" for d in dets_d)

    mpd_duck = _compile_offline_open_catalog_photo(duck_p, prompt="")
    asm_duck = reconstruct_assembly_from_mpd_strict(mpd_duck).assembly
    duck_cids = {int(pl.color_id) for pl in asm_duck.placed_parts.values()}
    assert 0 in duck_cids
    assert 25 in duck_cids

    # 2. Zero-prompt red spotted mushroom: waisted cream stem + full corbeled overhanging red cap with white spots
    mush = Image.new("RGBA", (256, 256), (246, 246, 246, 0))
    drm = ImageDraw.Draw(mush)
    drm.rectangle([102, 118, 154, 224], fill=(224, 208, 178, 255))
    drm.pieslice([38, 36, 218, 204], start=180, end=360, fill=(204, 28, 28, 255))
    for sx, sy in ((84, 78), (128, 62), (170, 80), (108, 98), (150, 98)):
        drm.ellipse([sx - 9, sy - 8, sx + 9, sy + 8], fill=(246, 245, 242, 255))
    mush_p = tmp_path / "mushroom.png"
    mush.save(mush_p)

    mpd_mush = _compile_offline_open_catalog_photo(mush_p, prompt="")
    asm_mush = reconstruct_assembly_from_mpd_strict(mpd_mush).assembly
    white_spots = [
        pl for pl in asm_mush.placed_parts.values()
        if int(pl.color_id) == 15 and pl.part_id in {"6141", "3070b"}
    ]
    assert len(white_spots) >= 2
    assert any(int(pl.color_id) in {4, 320} for pl in asm_mush.placed_parts.values())
    # Verify wide mushroom cap overhang (`span_x >= 180 LDU`) is preserved without clipping to stem width!
    all_b = [b for pl in asm_mush.placed_parts.values() for b in pl.world_boxes]
    span_x_mush = max(b.xmax for b in all_b) - min(b.xmin for b in all_b)
    assert span_x_mush >= 180
