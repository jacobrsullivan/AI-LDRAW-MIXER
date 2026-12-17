"""
Open-Catalog `Route B` Photo-to-Brick Chromatic Salience Recolorer, Bare-SNOT Filter,
Target-Gradient Curved-Slope Resurfacer & Focal Spot/Eye Decorator (`perception/route_b_sculptor.py`).

Operates strictly in `mixer_architect` (`0` edits inside `vendor/topo_brick/`) on `OPEN_CATALOG`
`Route B` single-image realizations:
  1. Excludes bare unmated lateral-stud SNOT bricks/brackets from base volumetric retrieval so
     ceramic vessels, trophies, and animals never sprout stray uncapped sideways studs (`PB-05`).
  2. Projects placed bricks back into the de-lighted source photograph (`source_photo_rgb` &
     `source_photo_fg_mask`), preserving high-contrast minority focal accents (beaks, eyes, spots,
     stripes, dark pedestals, terracotta pots) and mapping across the verified retail `LDConfig.ldr`
     solid palette (plus `Trans-Clear 47` when translucent glass cues are active, `PB-04`).
  3. Detects compact circular high-contrast focal spots/eyes in the foreground image (`0` prompt
     shortcuts) and seats `1x1` round plates (`4073`) / tiles (`3070b`) on exposed dome studs or
     symmetric capped `87087 + 4073` lateral head eyes (`PB-03`).
  4. Resurfaces stepped top-unmated bricks/plates along the conditioned 3D target mesh's local
     downhill gradient into curved/angled slopes (`11477`, `15068`, `24309`, `85984`, `54200`)
     with full `-Z` monotone insertion and `<= 0.5 LDU` `.dat` joint verification (`PB-05`).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import numpy as np
from scipy.ndimage import binary_dilation, binary_erosion, label as nd_label

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.inventory_ledger import load_color_crosswalk
from mixer_architect.perception.chromatic_refiner import (
    canonicalize_monotone_assembly_and_trace,
    harmonize_open_catalog_support_colors,
)
from mixer_architect.planner.aircraft_sculpting import (
    _all_smooth_tile_decompositions,
    _find_mold_pose_on_footprint,
    _find_plain_plate_for_rect,
    _get_top_unmated_plain_parts,
    _tile_rect_with_slopes_16,
    _try_atomic_swap,
)
from mixer_architect.verification.color_metrics import ciede2000_delta_e, srgb_to_cielab
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    get_calibrated_open_catalog_part_ids,
    get_quarantined_mold_ids,
    verify_delivered_mpd_dat_and_joints,
)

# Pure geometric sculptural mold whitelist (`~92` official LDraw bricks, plates, round cylinders/cones/domes,
# arches, curved/pitched/inverted slopes, wedges, and smooth tiles). Excludes architectural windows/doors,
# fences, vehicle tyres/windscreens, hinges/clips, Technic gears/beams, brick separators, and bare SNOT bricks
# so organic/tabletop photo sculptures never embed gothic lattice windows (`30046`) or spaceship cockpits!
_PURE_SCULPTURAL_GEOMETRY_MOLD_IDS: frozenset[str] = frozenset(
    {
        # Standard & corner/round bricks
        "2357", "2456", "3001", "3002", "3003", "3004", "3005", "3006", "3007",
        "3008", "3009", "3010", "3062b", "3065", "3622", "3941", "6111", "85080", "87081",
        # Standard & round/corner plates
        "11212", "15397", "2420", "2445", "3020", "3021", "3022", "3023", "3023b", "3024",
        "3028", "3029", "3031", "3032", "3033", "3034", "3035", "30357", "3036", "30565",
        "3460", "3623", "3666", "3710", "3795", "3832", "3958", "4032a", "4073", "4477",
        "60479", "6141",
        # Smooth directional organic curved slopes & underside corbel inverted slopes (exclude flat 31-deg roof cheese peaks 85984/54200!)
        "11477", "24309", "3660", "3660a", "3665", "3665a",
        "50950", "6081", "6091", "61678", "6191",
        # Domes & cones (exclude hollow-underside doorway arches 3659/3308/15254 so solid vases never get fake windows!)
        "30151b", "30367c", "3942c", "59900",
        # Smooth studless tiles
        "14719", "14769", "2431", "26603", "3068b", "3069b", "3070b", "4162", "63864",
        "6636", "69729", "87079",
    }
)

# Bare lateral-stud SNOT bricks & exposed side-stud brackets excluded from base volumetric tiling
_BARE_LATERAL_SNOT_MOLD_IDS: frozenset[str] = frozenset(
    {
        "11211",
        "87087",
        "30414",
        "4733",
        "4070",
        "22885",
        "32952",
        "36840",
        "36841",
        "44728",
        "99207",
        "99780",
        "99781",
    }
)

# Verified opaque retail LDConfig.ldr palette spanning saturated, earth, ceramic, metallic-gold, and neutral tones
_ROUTE_B_CLEAN_OPAQUE_COLOR_IDS: Tuple[int, ...] = (
    0,    # Black
    1,    # Blue
    2,    # Green
    3,    # Dark Turquoise
    4,    # Red
    5,    # Dark Pink
    6,    # Brown
    10,   # Bright Green
    11,   # Light Turquoise
    13,   # Pink
    14,   # Yellow
    15,   # White
    19,   # Tan
    25,   # Orange
    26,   # Magenta
    27,   # Lime
    28,   # Dark Tan
    29,   # Bright Pink
    31,   # Lavender
    68,   # Very Light Orange
    70,   # Reddish Brown
    71,   # Light Bluish Grey
    72,   # Dark Bluish Grey
    73,   # Medium Blue
    77,   # Light Pink
    78,   # Light Nougat
    84,   # Medium Nougat
    85,   # Medium Lilac
    191,  # Bright Light Orange
    212,  # Bright Light Blue
    226,  # Bright Light Yellow
    272,  # Dark Blue
    288,  # Dark Green
    308,  # Dark Brown
    320,  # Dark Red
    321,  # Dark Azure
    322,  # Medium Azure
    323,  # Light Aqua
    353,  # Coral
    378,  # Sand Green
    379,  # Sand Blue
    484,  # Dark Orange
)


def get_route_b_open_catalog_part_ids(license_filter: str = "all") -> Tuple[str, ...]:
    """Return `.dat`-verified pure geometric sculptural `OPEN_CATALOG` part IDs (zero windows/doors/greebles/bare-SNOT)."""
    base_ids = get_calibrated_open_catalog_part_ids(license_filter)
    sculpt_only = tuple(
        pid
        for pid in base_ids
        if pid.lower() in _PURE_SCULPTURAL_GEOMETRY_MOLD_IDS
        and pid.lower() not in _BARE_LATERAL_SNOT_MOLD_IDS
    )
    if len(sculpt_only) >= 24:
        return sculpt_only
    filtered = tuple(pid for pid in base_ids if pid.lower() not in _BARE_LATERAL_SNOT_MOLD_IDS)
    return filtered if filtered else base_ids


def should_enable_clear_glass_translucency(
    *,
    explicit_flag: bool,
    text_prompt: Optional[str],
    source_photo_rgb: Optional[np.ndarray],
    source_photo_fg_mask: Optional[np.ndarray],
) -> bool:
    """Enable `Trans-Clear (47)` only on explicit opt-in or clear-glass prompt + low-chroma bright glass photo."""
    if explicit_flag:
        return True
    if source_photo_rgb is None or source_photo_fg_mask is None:
        return False
    p_low = (text_prompt or "").lower()
    has_glass_cue = any(w in p_low for w in ("glass", "clear", "transparent", "crystal", "ice"))
    if not has_glass_cue:
        return False
    fg = np.asarray(source_photo_fg_mask, dtype=bool)
    if not np.any(fg):
        return False
    fg_rgb = np.asarray(source_photo_rgb, dtype=np.float64)[fg]
    fg_lab = srgb_to_cielab(fg_rgb)
    chroma = np.hypot(fg_lab[:, 1], fg_lab[:, 2])
    return float(np.percentile(chroma, 75.0)) <= 12.0 and float(np.median(fg_lab[:, 0])) >= 55.0


def _build_ldraw_palette_lookup(
    include_trans_clear: bool = False,
) -> Tuple[List[int], np.ndarray]:
    by_code, _, _, _ = load_color_crosswalk()
    cids = [cid for cid in _ROUTE_B_CLEAN_OPAQUE_COLOR_IDS if cid in by_code and int(by_code[cid].alpha) >= 252]
    if include_trans_clear and 47 in by_code:
        cids.append(47)
    srgb = np.array([by_code[cid].srgb for cid in cids], dtype=np.float64)
    labs = srgb_to_cielab(srgb)
    return cids, labs


def _match_lab_to_palette(target_lab: np.ndarray, cids: Sequence[int], cand_labs: np.ndarray) -> int:
    de = ciede2000_delta_e(np.broadcast_to(target_lab, cand_labs.shape), cand_labs)
    return int(cids[int(np.argmin(de))])


def recolor_route_b_open_catalog_from_source_photo(
    assembly: Any,
    *,
    source_photo_rgb: Optional[np.ndarray],
    source_photo_fg_mask: Optional[np.ndarray],
    crop_box_xyxy: Optional[Tuple[int, int, int, int]],
    verts_ldu: Optional[np.ndarray],
    vertex_colors_rgb: Optional[np.ndarray],
    enable_translucent_glass: bool = False,
    protected_iids: Set[int] = frozenset(),
) -> None:
    """
    Assign `OPEN_CATALOG` brick colors directly from camera-projected foreground regions of the
    de-lighted source photograph while preserving minority high-contrast focal accents (`ΔE_00 >= 18`)
    such as orange beaks, dark pedestals, eyes, stripes, and white spots.
    """
    if (
        assembly is None
        or assembly.num_parts == 0
        or source_photo_rgb is None
        or source_photo_fg_mask is None
    ):
        harmonize_open_catalog_support_colors(assembly, verts_ldu, vertex_colors_rgb)
        return

    fg_full = np.asarray(source_photo_fg_mask, dtype=bool)
    rgb_full = np.asarray(source_photo_rgb, dtype=np.float64)
    if not np.any(fg_full):
        return

    h_im, w_im = fg_full.shape[:2]
    if crop_box_xyxy is not None:
        cx0, cy0, cx1, cy1 = crop_box_xyxy
        cx0 = max(0, min(w_im - 1, int(cx0)))
        cy0 = max(0, min(h_im - 1, int(cy0)))
        cx1 = max(cx0 + 1, min(w_im, int(cx1)))
        cy1 = max(cy0 + 1, min(h_im, int(cy1)))
    else:
        ys_a, xs_a = np.nonzero(fg_full)
        cx0, cx1 = int(np.min(xs_a)), int(np.max(xs_a)) + 1
        cy0, cy1 = int(np.min(ys_a)), int(np.max(ys_a)) + 1

    fg_crop = fg_full[cy0:cy1, cx0:cx1]
    rgb_crop = rgb_full[cy0:cy1, cx0:cx1]
    ch, cw = fg_crop.shape[:2]
    if ch < 4 or cw < 4 or not np.any(fg_crop):
        return

    all_boxes = [b for pl in assembly.placed_parts.values() for b in pl.world_boxes]
    if not all_boxes:
        return
    ax0 = float(min(b.xmin for b in all_boxes))
    ax1 = float(max(b.xmax for b in all_boxes))
    ay0 = float(min(b.ymin for b in all_boxes))
    ay1 = float(max(b.ymax for b in all_boxes))
    az0 = float(min(b.zmin for b in all_boxes))
    az1 = float(max(b.zmax for b in all_boxes))
    span_x = max(20.0, ax1 - ax0)
    span_z = max(24.0, az1 - az0)

    fg_interior = binary_erosion(fg_crop, iterations=max(2, min(ch, cw) // 36))
    eval_fg_mask = fg_interior if int(np.count_nonzero(fg_interior)) >= 32 else fg_crop
    fg_pixels = rgb_crop[eval_fg_mask]
    if fg_pixels.shape[0] > 4096:
        fg_pixels = fg_pixels[:: max(1, fg_pixels.shape[0] // 4096)]
    fg_labs = srgb_to_cielab(fg_pixels)
    dominant_body_lab = np.median(fg_labs, axis=0)

    # Check if the interior subject is warm monochrome ceramic/stone so neutral grey/white matte-halo fringe is avoided
    dom_chroma = float(np.hypot(dominant_body_lab[1], dominant_body_lab[2]))
    de_from_dom = ciede2000_delta_e(fg_labs, np.broadcast_to(dominant_body_lab, fg_labs.shape))
    is_single_tone_warm_subject = (
        dom_chroma >= 12.5
        and float(np.percentile(de_from_dom, 88.0)) <= 20.5
        and not enable_translucent_glass
    )

    cids, cand_labs = _build_ldraw_palette_lookup(include_trans_clear=enable_translucent_glass)
    if is_single_tone_warm_subject:
        keep_idx = [i for i, c in enumerate(cids) if c not in {15, 71, 72}]
        if keep_idx:
            cids = [cids[i] for i in keep_idx]
            cand_labs = cand_labs[keep_idx]

    cid_to_idx = {int(c): idx_c for idx_c, c in enumerate(cids)}
    dom_cid = _match_lab_to_palette(dominant_body_lab, cids, cand_labs)
    dom_cid_lab = cand_labs[cid_to_idx[dom_cid]]

    # Detect metallic gold/brass specular surfaces over non-dark pixels (so black pedestals do not dilute ratio!)
    # Mapped to WebGL-bright ABS gold tones (`191 Bright Light Orange`, `14 Yellow`, `226 Bright Light Yellow`)
    non_dark_labs = fg_labs[fg_labs[:, 0] >= 34.0]
    if non_dark_labs.shape[0] >= 32:
        gold_hue_nd = (
            (non_dark_labs[:, 2] >= 12.0)
            & (non_dark_labs[:, 1] >= -6.0)
            & (non_dark_labs[:, 1] <= 18.0)
            & (non_dark_labs[:, 2] >= 1.35 * np.abs(non_dark_labs[:, 1]))
        )
        gold_nd_c = np.hypot(non_dark_labs[gold_hue_nd, 1], non_dark_labs[gold_hue_nd, 2]) if np.any(gold_hue_nd) else np.zeros(1)
        med_nd_a = float(np.median(non_dark_labs[gold_hue_nd, 1])) if np.any(gold_hue_nd) else 99.0
        is_metallic_gold_subject = (
            float(np.mean(gold_hue_nd)) >= 0.42
            and (float(np.percentile(non_dark_labs[gold_hue_nd, 0], 94.0)) - float(np.percentile(non_dark_labs[gold_hue_nd, 0], 8.0))) >= 20.0
            and 15.0 <= float(np.median(gold_nd_c)) <= 52.0
            and med_nd_a <= 13.0
            and not is_single_tone_warm_subject
        )
    else:
        is_metallic_gold_subject = False

    # Detect overhanging chromatic dome canopy above narrower stalk/base (e.g. toadstool mushroom cap, lampshade)
    row_w_fg = np.sum(fg_crop, axis=1).astype(np.float64)
    upper_half_w = float(np.percentile(row_w_fg[: max(2, ch // 2)], 88.0))
    lower_stalk_w = max(1.0, float(np.percentile(row_w_fg[max(1, int(0.55 * ch)) : max(2, int(0.88 * ch))], 50.0)))
    has_overhanging_canopy = (upper_half_w >= 1.48 * lower_stalk_w) and (ch >= 24)
    canopy_cap_labs: Optional[np.ndarray] = None
    if has_overhanging_canopy:
        top_cap_mask = fg_interior[: max(2, int(0.42 * ch)), :]
        if int(np.count_nonzero(top_cap_mask)) >= 16:
            cap_px = rgb_crop[: max(2, int(0.42 * ch)), :][top_cap_mask]
            cap_l = srgb_to_cielab(cap_px[:: max(1, cap_px.shape[0] // 512)])
            cap_c = np.hypot(cap_l[:, 1], cap_l[:, 2])
            if float(np.percentile(cap_c, 75.0)) >= 34.0:
                canopy_cap_labs = cap_l[cap_c >= 34.0]

    saved_protected_colors: Dict[int, int] = {
        int(piid): int(assembly.placed_parts[piid].color_id)
        for piid in protected_iids
        if piid in assembly.placed_parts
    }

    for iid, pl in sorted(assembly.placed_parts.items()):
        if int(iid) in protected_iids:
            continue
        bx0 = float(min(b.xmin for b in pl.world_boxes))
        bx1 = float(max(b.xmax for b in pl.world_boxes))
        by0 = float(min(b.ymin for b in pl.world_boxes))
        bz0 = float(min(b.zmin for b in pl.world_boxes))
        bz1 = float(max(b.zmax for b in pl.world_boxes))
        v_norm_mid = (0.5 * (bz0 + bz1) - az0) / span_z
        part_vol = sum(
            max(1.0, float((b.xmax - b.xmin) * (b.ymax - b.ymin) * (b.zmax - b.zmin)))
            for b in pl.world_boxes
        )

        u0 = max(0, min(cw - 1, int(math.floor(((bx0 - ax0) / span_x) * cw))))
        u1 = max(u0 + 1, min(cw, int(math.ceil(((bx1 - ax0) / span_x) * cw))))
        v0 = max(0, min(ch - 1, int(math.floor((1.0 - (bz1 - az0) / span_z) * ch))))
        v1 = max(v0 + 1, min(ch, int(math.ceil((1.0 - (bz0 - az0) / span_z) * ch))))
        # Trim bottom 3% tabletop contact-shadow fringe on bright/colored bodies so base bricks don't turn dark brown
        if bz0 <= az0 + 8.0 and v1 > max(v0 + 2, int(0.96 * ch)) and float(dominant_body_lab[0]) >= 50.0:
            trim_v1 = max(v0 + 1, int(0.95 * ch))
            if np.any(fg_interior[v0:trim_v1, u0:u1]):
                v1 = trim_v1

        sub_fg_int = fg_interior[v0:v1, u0:u1]
        sub_fg = fg_crop[v0:v1, u0:u1]
        sub_rgb = rgb_crop[v0:v1, u0:u1]
        if int(np.count_nonzero(sub_fg_int)) >= 4:
            win_rgb = sub_rgb[sub_fg_int]
        elif np.any(sub_fg):
            win_rgb = sub_rgb[sub_fg]
        else:
            pad_u = max(3, cw // 16)
            pad_v = max(3, ch // 16)
            eu0, eu1 = max(0, u0 - pad_u), min(cw, u1 + pad_u)
            ev0, ev1 = max(0, v0 - pad_v), min(ch, v1 + pad_v)
            efg = fg_interior[ev0:ev1, eu0:eu1]
            if not np.any(efg):
                efg = fg_crop[ev0:ev1, eu0:eu1]
            win_rgb = rgb_crop[ev0:ev1, eu0:eu1][efg] if np.any(efg) else fg_pixels

        if win_rgb.shape[0] > 96:
            win_rgb = win_rgb[:: max(1, win_rgb.shape[0] // 96)]
        win_labs = srgb_to_cielab(win_rgb)

        if enable_translucent_glass:
            med_lab = np.median(win_labs, axis=0)
            if float(np.hypot(med_lab[1], med_lab[2])) <= 11.5 and float(med_lab[0]) >= 52.0:
                assembly.set_part_color(int(iid), 47)
                continue

        # Overhanging dome canopy outer wall protection: prevent recessed cream underside gill shadow
        # from turning outer red cap skirt bricks (`v_norm_mid >= 0.45`) into Tan (19)
        if canopy_cap_labs is not None and v_norm_mid >= 0.45:
            x_center = 0.5 * (ax0 + ax1)
            y_center = 0.5 * (ay0 + ay1)
            brick_rad_xy = math.hypot(0.5 * (bx0 + bx1) - x_center, 0.5 * (by0 + float(max(b.ymax for b in pl.world_boxes))) - y_center)
            stalk_rad_ldu = 0.5 * (lower_stalk_w / float(max(1, cw))) * span_x
            if brick_rad_xy >= stalk_rad_ldu + 12.0 or v_norm_mid >= 0.54:
                win_c_chk = np.hypot(win_labs[:, 1], win_labs[:, 2])
                if np.any(win_c_chk >= 34.0):
                    win_labs = win_labs[win_c_chk >= 34.0]
                else:
                    win_labs = canopy_cap_labs

        # Specular softbox de-glaring & eye-dot stain prevention:
        # When >= 25% of pixels in `win_labs` are distinctly chromatic (`C* >= 26`), strip washed-out
        # softbox specular glare and small dark eye flecks so yellow heads, red caps, orange beaks,
        # green cacti, and terracotta pots never wash out into `19 Tan` or stain `308 Dark Brown`!
        px_chroma = np.hypot(win_labs[:, 1], win_labs[:, 2])
        if win_labs.shape[0] >= 4 and float(np.mean(px_chroma >= 26.0)) >= 0.25 and not is_metallic_gold_subject:
            c_cut = max(22.0, 0.62 * float(np.percentile(px_chroma, 78.0)))
            vivid_mask = px_chroma >= c_cut
            if int(np.count_nonzero(vivid_mask)) >= 2:
                win_labs = win_labs[vivid_mask]
        elif win_labs.shape[0] >= 4 and v_norm_mid >= 0.48 and part_vol >= 9600.0:
            # Exclude tiny dark eye pupils (`L* < 38`) from staining `>= 1x1` head bricks dark brown
            non_pupil = win_labs[:, 0] >= 38.0
            if float(np.mean(non_pupil)) >= 0.42:
                win_labs = win_labs[non_pupil]

        # Keep dark achromatic pedestals crisp Black (0) without pale grey highlight trim
        if is_metallic_gold_subject and v_norm_mid <= 0.25 and float(np.median(win_labs[:, 0])) <= 42.0 and float(np.median(px_chroma)) <= 16.0:
            assembly.set_part_color(int(iid), 0)
            continue

        # Vectorized Per-Pixel Palette Voting (`IT2-B`):
        n_px = win_labs.shape[0]
        n_pal = cand_labs.shape[0]
        de_grid = np.zeros((n_px, n_pal), dtype=np.float64)
        orange_px = (win_labs[:, 1] >= 17.0) & (win_labs[:, 2] >= 32.0) & (win_labs[:, 0] >= 44.0)
        for p_idx in range(n_pal):
            de_grid[:, p_idx] = ciede2000_delta_e(win_labs, np.broadcast_to(cand_labs[p_idx], win_labs.shape))
            if is_metallic_gold_subject:
                gold_px = (win_labs[:, 2] >= 9.0) & (win_labs[:, 0] >= 32.0)
                if cids[p_idx] in (191, 14, 226):
                    de_grid[gold_px, p_idx] -= 14.0
                elif cids[p_idx] in (19, 28, 71, 78, 84):
                    de_grid[gold_px, p_idx] += 16.0
            elif cids[p_idx] == 25 and np.any(orange_px):
                de_grid[orange_px, p_idx] -= 6.5

        pixel_votes = np.argmin(de_grid, axis=1)
        vote_counts = np.bincount(pixel_votes, minlength=n_pal)
        plurality_idx = int(np.argmax(vote_counts))
        best_cid = int(cids[plurality_idx])

        # On small visible parts (`<= 1x2` brick or `<= 2x2` plate/slope) above the base contact shadow,
        # preserve vivid chromatic focal accents (e.g. orange beak, red cherry, white stripe) with >= 25% pixel vote.
        if part_vol <= 25_600.0 and v_norm_mid >= 0.20:
            for cand_i in np.argsort(-vote_counts):
                frac_v = float(vote_counts[cand_i]) / float(max(1, n_px))
                if frac_v < 0.25:
                    break
                c_lab_i = cand_labs[cand_i]
                c_chroma_i = float(np.hypot(c_lab_i[1], c_lab_i[2]))
                de_vs_dom = float(ciede2000_delta_e(c_lab_i[None, :], dom_cid_lab[None, :])[0])
                if de_vs_dom >= 20.0 and (c_chroma_i >= 24.0 or float(c_lab_i[0]) >= 86.0):
                    best_cid = int(cids[int(cand_i)])
                    break

        assembly.set_part_color(int(iid), best_cid)

    for piid, pcid in saved_protected_colors.items():
        if piid in assembly.placed_parts:
            assembly.set_part_color(piid, pcid)


def _detect_focal_circular_spots_and_eyes(
    source_photo_rgb: np.ndarray,
    source_photo_fg_mask: np.ndarray,
    crop_box_xyxy: Optional[Tuple[int, int, int, int]],
) -> List[Dict[str, Any]]:
    """
    Purely image-driven detector for compact high-contrast circular/oval focal landmarks:
      - `kind="dome_spot"`: bright white/light circular spots on a saturated cap/body (e.g. toadstool spots)
      - `kind="profile_eye"`: dark circular eyes inside the upper head region of a figure/animal
    """
    fg_full = np.asarray(source_photo_fg_mask, dtype=bool)
    rgb_full = np.asarray(source_photo_rgb, dtype=np.float64)
    if not np.any(fg_full):
        return []
    h_im, w_im = fg_full.shape[:2]
    if crop_box_xyxy is not None:
        cx0, cy0, cx1, cy1 = crop_box_xyxy
        cx0, cy0 = max(0, int(cx0)), max(0, int(cy0))
        cx1, cy1 = min(w_im, max(cx0 + 1, int(cx1))), min(h_im, max(cy0 + 1, int(cy1)))
    else:
        ys_a, xs_a = np.nonzero(fg_full)
        cx0, cx1 = int(np.min(xs_a)), int(np.max(xs_a)) + 1
        cy0, cy1 = int(np.min(ys_a)), int(np.max(ys_a)) + 1

    fg_c = fg_full[cy0:cy1, cx0:cx1]
    rgb_c = rgb_full[cy0:cy1, cx0:cx1]
    ch, cw = fg_c.shape[:2]
    fg_area = int(np.count_nonzero(fg_c))
    if ch < 24 or cw < 24 or fg_area < 200:
        return []

    interior_fg = binary_erosion(fg_c, iterations=max(2, min(ch, cw) // 48))
    lum = np.max(rgb_c, axis=2)
    sat = (lum - np.min(rgb_c, axis=2)) / np.maximum(1.0, lum)
    cids, cand_labs = _build_ldraw_palette_lookup(include_trans_clear=False)

    detections: List[Dict[str, Any]] = []

    # 1. Bright spots on a strongly chromatic surround (e.g. white polka dots on red mushroom cap;
    # requires >= 2 spots and high surround chroma >= 24 so glossy ceramic glaze flecks never misfire)
    dome_spot_cands: List[Dict[str, Any]] = []
    bright_cand = interior_fg & (lum >= 190.0) & (sat <= 0.24)
    if np.any(bright_cand):
        lbl_b, n_b = nd_label(bright_cand)
        for cid_i in range(1, int(n_b) + 1):
            comp = lbl_b == cid_i
            area = int(np.count_nonzero(comp))
            if area < max(8, int(0.0005 * fg_area)) or area > int(0.036 * fg_area):
                continue
            ys, xs = np.nonzero(comp)
            bw = int(np.max(xs) - np.min(xs) + 1)
            bh = int(np.max(ys) - np.min(ys) + 1)
            fill_r = float(area) / float(max(1, bw * bh))
            asp = float(bw) / float(max(1, bh))
            if fill_r < 0.36 or not (0.38 <= asp <= 2.5):
                continue
            v_norm = 1.0 - (float(np.mean(ys)) / float(max(1, ch)))
            if v_norm < 0.42:
                continue
            ring = (binary_dilation(comp, iterations=max(2, min(ch, cw) // 56)) ^ comp) & fg_c
            if int(np.count_nonzero(ring)) < 6:
                continue
            comp_lab = srgb_to_cielab(np.median(rgb_c[comp], axis=0)[None, :])[0]
            ring_px = rgb_c[ring]
            ring_labs_all = srgb_to_cielab(ring_px)
            ring_c_all = np.hypot(ring_labs_all[:, 1], ring_labs_all[:, 2])
            ring_chroma = float(np.percentile(ring_c_all, 75.0))
            ring_lab = np.median(ring_labs_all, axis=0)
            de_ring = float(ciede2000_delta_e(comp_lab[None, :], ring_lab[None, :])[0])
            if ring_chroma >= 24.0 and de_ring >= 25.0:
                spot_cid = 15 if float(comp_lab[0]) >= 75.0 else _match_lab_to_palette(comp_lab, cids, cand_labs)
                dome_spot_cands.append({
                    "kind": "dome_spot",
                    "u": float(np.mean(xs)) / float(max(1, cw)),
                    "v": v_norm,
                    "area": area,
                    "color_id": spot_cid,
                })
    if len(dome_spot_cands) >= 2:
        detections.extend(dome_spot_cands)

    # 2. Dark circular eyes inside upper head region (`v >= 0.50`) surrounded by bright/colored head
    dark_cand = interior_fg & (lum <= 72.0) & (sat <= 0.36)
    if np.any(dark_cand):
        lbl_d, n_d = nd_label(dark_cand)
        for cid_i in range(1, int(n_d) + 1):
            comp = lbl_d == cid_i
            area = int(np.count_nonzero(comp))
            if area < max(6, int(0.0004 * fg_area)) or area > int(0.016 * fg_area):
                continue
            ys, xs = np.nonzero(comp)
            bw = int(np.max(xs) - np.min(xs) + 1)
            bh = int(np.max(ys) - np.min(ys) + 1)
            fill_r = float(area) / float(max(1, bw * bh))
            asp = float(bw) / float(max(1, bh))
            v_norm = 1.0 - (float(np.mean(ys)) / float(max(1, ch)))
            if fill_r < 0.42 or not (0.48 <= asp <= 2.0) or v_norm < 0.50:
                continue
            ring = (binary_dilation(comp, iterations=max(2, min(ch, cw) // 64)) ^ comp) & fg_c
            if int(np.count_nonzero(ring)) < 6:
                continue
            comp_lab = srgb_to_cielab(np.median(rgb_c[comp], axis=0)[None, :])[0]
            ring_lab = srgb_to_cielab(np.median(rgb_c[ring], axis=0)[None, :])[0]
            de_ring = float(ciede2000_delta_e(comp_lab[None, :], ring_lab[None, :])[0])
            if de_ring >= 26.0 and float(ring_lab[0]) >= 45.0:
                detections.append({
                    "kind": "profile_eye",
                    "u": float(np.mean(xs)) / float(max(1, cw)),
                    "v": v_norm,
                    "area": area,
                    "color_id": 0,  # Crisp LDraw Black eye
                })

    detections.sort(key=lambda d: (-int(d["area"]), -float(d["v"])))
    return detections


def _try_place_cap_on_exposed_stud(
    assembly: Any,
    ep: Any,
    color_id: int,
    allowed_molds: Set[str],
) -> Optional[Tuple[Any, int]]:
    """Mate `6141` (`1x1` round plate, CC-BY-4.0) or `3070b` (`1x1` smooth tile) onto `ep` with 0 collision & 1 clutch component."""
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import are_connectors_compatible

    for cap_pid in ("6141", "4073", "3070b"):
        if cap_pid not in allowed_molds:
            continue
        prim = tb.get_brick_primitive(cap_pid)
        compat_ports = [
            p for p in prim.ports if are_connectors_compatible(ep.connector_type, ep.polarity, p.connector_type, p.polarity)
        ]
        if not compat_ports:
            continue
        ps = compat_ports[0]
        for r_cand in range(24):
            cand_f = LDUFrame(int(r_cand), (0, 0, 0))
            ps_rot = cand_f.compose(ps.local_frame)
            # For lateral studs, orient tile/plate anti-stud axis parallel to stud outward axis
            if ps_rot.z_axis != ep.world_frame.z_axis:
                continue
            pw = LDUFrame(
                int(r_cand),
                (
                    int(ep.world_frame.pos[0] - ps_rot.pos[0]),
                    int(ep.world_frame.pos[1] - ps_rot.pos[1]),
                    int(ep.world_frame.pos[2] - ps_rot.pos[2]),
                ),
            )
            wbs = tuple(b.transform(pw) for b in prim.hull_boxes)
            if min(b.zmin for b in wbs) < 4 or assembly.check_boxes_collision(wbs):
                continue
            trial = assembly.clone_cold_rebuild()
            try:
                tok = trial.push_trial_part(cap_pid, pw, is_grounded=False)
                n_adj = len(tok.added_adj_other_insts)
                trial.pop_trial_part(tok)
                if n_adj < 1:
                    continue
                nid = trial.place_root_part(cap_pid, pw, is_grounded=False, color_id=int(color_id))
            except ValueError:
                continue
            if compute_mechanical_clutch_components(trial)[0] == 1:
                return trial, int(nid)
    return None


def _tile_remaining_brick_cells_24(
    rem_cells: Set[Tuple[int, int]],
    z0: int,
    color_id: int,
    allowed_molds: Set[str],
) -> Optional[List[Tuple[str, Any, bool, int, int]]]:
    """Greedily tile a set of `20x20` stud cells at height `z0..z0+24` with plain bricks (`3003`, `3004`, `3005`)."""
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame

    pending = set(rem_cells)
    out: List[Tuple[str, Any, bool, int, int]] = []
    # 1. Try 2x2 (`3003`)
    if "3003" in allowed_molds:
        p03 = tb.get_brick_primitive("3003")
        rb03 = p03.hull_boxes[0]
        for cx, cy in sorted(pending):
            quad = {(cx, cy), (cx + 20, cy), (cx, cy + 20), (cx + 20, cy + 20)}
            if quad.issubset(pending):
                out.append(("3003", LDUFrame(0, (int(cx - rb03.xmin), int(cy - rb03.ymin), int(z0))), False, color_id, 1))
                pending -= quad
    # 2. Try 1x2 (`3004`) along X or Y
    if "3004" in allowed_molds and pending:
        for cx, cy in sorted(list(pending)):
            if (cx, cy) not in pending:
                continue
            for dx, dy in ((20, 0), (0, 20)):
                if (cx + dx, cy + dy) in pending:
                    pose04 = _find_mold_pose_on_footprint("3004", cx, cy, z0, cx + 20 + dx, cy + 20 + dy)
                    if pose04 is not None:
                        out.append(("3004", pose04, False, color_id, 1))
                        pending.remove((cx, cy))
                        pending.remove((cx + dx, cy + dy))
                        break
    # 3. Fill remaining singletons with 1x1 (`3005`)
    if pending:
        if "3005" not in allowed_molds:
            return None
        p05 = tb.get_brick_primitive("3005")
        rb05 = p05.hull_boxes[0]
        for cx, cy in sorted(pending):
            out.append(("3005", LDUFrame(0, (int(cx - rb05.xmin), int(cy - rb05.ymin), int(z0))), False, color_id, 1))
    return out


def _part_bbox6(pl: Any) -> Tuple[int, int, int, int, int, int]:
    return (
        min(int(b.xmin) for b in pl.world_boxes),
        min(int(b.ymin) for b in pl.world_boxes),
        min(int(b.zmin) for b in pl.world_boxes),
        max(int(b.xmax) for b in pl.world_boxes),
        max(int(b.ymax) for b in pl.world_boxes),
        max(int(b.zmax) for b in pl.world_boxes),
    )


def _seat_dome_spots(
    assembly: Any,
    dome_spots: Sequence[Dict[str, Any]],
    allowed_molds: Set[str],
    existing_protected_box_colors: Dict[Tuple[int, int, int, int, int, int], int],
    existing_protected_boxes: List[Tuple[int, int, int, int, int, int]],
) -> Tuple[Any, Dict[Tuple[int, int, int, int, int, int], int], List[Tuple[int, int, int, int, int, int]]]:
    """Seat `6141` (`1x1` round plate) polka-dot studs across both `-Y` and `+Y` dome hemispheres."""
    from topo_brick.interface.port_manifold import PortPolarity

    work_asm = assembly
    protected_box_colors = dict(existing_protected_box_colors)
    protected_boxes = list(existing_protected_boxes)
    if not dome_spots or work_asm.num_parts == 0:
        return work_asm, protected_box_colors, protected_boxes

    all_b = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    ax0, ax1 = float(min(b.xmin for b in all_b)), float(max(b.xmax for b in all_b))
    ay0, ay1 = float(min(b.ymin for b in all_b)), float(max(b.ymax for b in all_b))
    az0, az1 = float(min(b.zmin for b in all_b)), float(max(b.zmax for b in all_b))
    span_x = max(20.0, ax1 - ax0)
    span_z = max(24.0, az1 - az0)
    y_mid = 0.5 * (ay0 + ay1)

    used_stud_xy: List[Tuple[int, int]] = []
    for sp in list(dome_spots)[:8]:
        tx = ax0 + float(sp["u"]) * span_x
        tz = az0 + float(sp["v"]) * span_z
        spot_cid = int(sp["color_id"])
        for y_sign in (-1.0, 1.0):
            fr = work_asm.get_active_frontier()
            up_studs = [
                ep
                for ep in fr.ports
                if ep.polarity == PortPolarity.STUD
                and ep.world_frame.z_axis == (0, 0, 1)
                and float(ep.world_frame.pos[2]) >= az0 + 0.46 * span_z
                and abs(float(ep.world_frame.pos[0]) - tx) <= 44.0
                and abs(float(ep.world_frame.pos[2]) - tz) <= 68.0
                and ((float(ep.world_frame.pos[1]) <= y_mid + 12.0) if y_sign < 0 else (float(ep.world_frame.pos[1]) >= y_mid - 12.0))
                and all(
                    math.hypot(ep.world_frame.pos[0] - ux, ep.world_frame.pos[1] - uy) >= 24.0
                    for ux, uy in used_stud_xy
                )
            ]
            if not up_studs:
                continue
            up_studs.sort(
                key=lambda ep: (
                    abs(float(ep.world_frame.pos[0]) - tx)
                    + 0.65 * abs(float(ep.world_frame.pos[2]) - tz)
                    + 0.35 * abs(float(ep.world_frame.pos[1]) - (y_mid + y_sign * 30.0))
                )
            )
            placed_spot = _try_place_cap_on_exposed_stud(work_asm, up_studs[0], spot_cid, allowed_molds)
            if placed_spot is not None:
                work_asm, nid = placed_spot
                protected_box_colors[_part_bbox6(work_asm.placed_parts[nid])] = spot_cid
                sx_p, sy_p, sz_p = up_studs[0].world_frame.pos
                used_stud_xy.append((int(sx_p), int(sy_p)))
                protected_boxes.append((int(sx_p - 12), int(sy_p - 12), int(sz_p - 24), int(sx_p + 12), int(sy_p + 12), int(sz_p + 12)))
    return work_asm, protected_box_colors, protected_boxes


def _seat_profile_eyes(
    assembly: Any,
    eye_spots: Sequence[Dict[str, Any]],
    allowed_molds: Set[str],
) -> Tuple[Any, Dict[Tuple[int, int, int, int, int, int], int], List[Tuple[int, int, int, int, int, int]]]:
    """
    Seat bilateral `-Y` and `+Y` profile eyes (`87087 + Black 6141` or flush 3-plate eyelid+pupil)
    by decomposing any plain `24-LDU` rectangular head brick on both cheeks!
    """
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import PortPolarity

    work_asm = assembly
    protected_box_colors: Dict[Tuple[int, int, int, int, int, int], int] = {}
    protected_boxes: List[Tuple[int, int, int, int, int, int]] = []
    if not eye_spots or work_asm.num_parts == 0 or "87087" not in allowed_molds:
        return work_asm, protected_box_colors, protected_boxes

    all_b = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    ax0, ax1 = float(min(b.xmin for b in all_b)), float(max(b.xmax for b in all_b))
    ay0, ay1 = float(min(b.ymin for b in all_b)), float(max(b.ymax for b in all_b))
    az0, az1 = float(min(b.zmin for b in all_b)), float(max(b.zmax for b in all_b))
    span_x = max(20.0, ax1 - ax0)
    span_z = max(24.0, az1 - az0)
    y_mid = 0.5 * (ay0 + ay1)

    ey = eye_spots[0]
    ex_t = ax0 + float(ey["u"]) * span_x
    ez_t = az0 + float(ey["v"]) * span_z
    p87 = tb.get_brick_primitive("87087")
    decomposable_head_bricks = {"3001", "3002", "3003", "3004", "3005", "3010", "3622"}

    # Determine dominant upper-head color (excluding dark brown/black eye stain)
    head_cids = [
        int(pl_c.color_id)
        for pl_c in work_asm.placed_parts.values()
        if min(b.zmin for b in pl_c.world_boxes) >= az0 + 0.50 * span_z
        and int(pl_c.color_id) not in {0, 6, 70, 308}
    ]
    clean_head_cid: Optional[int] = max(set(head_cids), key=head_cids.count) if head_cids else None

    for side_y in (-1, 1):
        cands_head: List[Tuple[float, int, Tuple[int, int, int, int, int, int]]] = []
        for iid_h, pl_h in sorted(work_asm.placed_parts.items()):
            if pl_h.part_id not in decomposable_head_bricks or len(pl_h.world_boxes) != 1:
                continue
            hb = pl_h.world_boxes[0]
            if int(hb.zmax - hb.zmin) != 24 or int(hb.zmin) < 24:
                continue
            if (int(hb.xmax - hb.xmin) % 20) != 0 or (int(hb.ymax - hb.ymin) % 20) != 0:
                continue
            hcx = 0.5 * float(hb.xmin + hb.xmax)
            hcz = 0.5 * float(hb.zmin + hb.zmax)
            if not (float(hb.xmin) - 24.0 <= ex_t <= float(hb.xmax) + 24.0) or abs(hcz - ez_t) > 36.0:
                continue
            if side_y < 0 and float(hb.ymin) > y_mid - 5.0:
                continue
            if side_y > 0 and float(hb.ymax) < y_mid + 5.0:
                continue
            outer_gap = float(hb.ymin - ay0) if side_y < 0 else float(ay1 - hb.ymax)
            dist_e = 1.2 * abs(hcz - ez_t) + 0.8 * outer_gap + 0.4 * abs(hcx - ex_t)
            cands_head.append((dist_e, int(iid_h), (int(hb.xmin), int(hb.ymin), int(hb.zmin), int(hb.xmax), int(hb.ymax), int(hb.zmax))))
        cands_head.sort(key=lambda item: item[0])

        mounted_side_eye = False
        for _sc, target_iid, (hx0, hy0, hz0, hx1, hy1, hz1) in cands_head[:6]:
            if target_iid not in work_asm.placed_parts:
                continue
            raw_hcid = int(work_asm.placed_parts[target_iid].color_id)
            head_cid = clean_head_cid if (clean_head_cid is not None and raw_hcid in {0, 6, 70, 308}) else raw_hcid
            all_cells: Set[Tuple[int, int]] = {
                (cx, cy)
                for cx in range(hx0, hx1, 20)
                for cy in range(hy0, hy1, 20)
            }
            flank_cy = hy0 if side_y < 0 else (hy1 - 20)
            flank_cells = sorted([c for c in all_cells if c[1] == flank_cy], key=lambda cxy: abs((cxy[0] + 10) - ex_t))
            if not flank_cells:
                continue
            eye_cx, eye_cy = flank_cells[0]
            pose_87: Optional[Any] = None
            for r in tb.C4_Z_ROT_IDS:
                f0 = LDUFrame(int(r), (0, 0, 0))
                if f0.compose(p87.ports[2].local_frame).z_axis != (0, side_y, 0):
                    continue
                rb = p87.hull_boxes[0].transform(f0)
                pose_87 = LDUFrame(int(r), (int(eye_cx - rb.xmin), int(eye_cy - rb.ymin), int(hz0)))
                break
            if pose_87 is None:
                continue
            # Only place protruding lateral `87087 + 6141` when no upper brick overhangs the lateral cap's `-Z` insertion corridor!
            cap_y0 = (eye_cy - 8) if side_y < 0 else (eye_cy + 20)
            cap_y1 = eye_cy if side_y < 0 else (eye_cy + 28)
            corridor_blocked = any(
                int(ub.zmin) >= hz1
                and int(ub.xmin) < eye_cx + 20
                and int(ub.xmax) > eye_cx
                and int(ub.ymin) < cap_y1
                and int(ub.ymax) > cap_y0
                for upl in work_asm.placed_parts.values()
                for ub in upl.world_boxes
            )
            rem_cells = all_cells - {(eye_cx, eye_cy)}
            fillers = _tile_remaining_brick_cells_24(rem_cells, hz0, head_cid, allowed_molds)
            if fillers is None:
                continue
            if not corridor_blocked and pose_87 is not None:
                repl_parts: List[Tuple[str, Any, bool, int, int]] = [("87087", pose_87, False, head_cid, 1)] + fillers
                swapped = _try_atomic_swap(work_asm, {target_iid}, repl_parts)
                if swapped is not None:
                    fr_s = swapped.get_active_frontier()
                    lat_eps = [
                        ep
                        for ep in fr_s.ports
                        if ep.polarity == PortPolarity.STUD
                        and ep.world_frame.z_axis == (0, side_y, 0)
                        and eye_cx <= ep.world_frame.pos[0] <= eye_cx + 20
                        and hz0 <= ep.world_frame.pos[2] <= hz1
                    ]
                    if lat_eps:
                        capped = _try_place_cap_on_exposed_stud(swapped, lat_eps[0], 0, allowed_molds)
                        if capped is not None:
                            work_asm, eye_nid = capped
                            protected_box_colors[_part_bbox6(work_asm.placed_parts[eye_nid])] = 0
                            protected_boxes.append((eye_cx - 8, eye_cy - 12, hz0, eye_cx + 28, eye_cy + 32, hz1 + 8))
                            mounted_side_eye = True
                            break

            # Full-height 1x1 eye brick (`Black 0` `3062b` 1x1 Round Brick or `3005` 1x1 Brick, 20x24 LDU):
            # 100% `-Z` monotone insertable under brow overhangs, bold 1:1 eye scale, and zero bare lateral SNOT studs!
            eye_brick_pid = "3062b" if "3062b" in allowed_molds else ("3005" if "3005" in allowed_molds else None)
            if eye_brick_pid is not None:
                p_eb = tb.get_brick_primitive(eye_brick_pid).hull_boxes[0]
                full_eye_parts: List[Tuple[str, Any, bool, int, int]] = [
                    (eye_brick_pid, LDUFrame(0, (int(eye_cx - p_eb.xmin), int(eye_cy - p_eb.ymin), int(hz0))), False, 0, 1),
                ] + fillers
                swapped_eb = _try_atomic_swap(work_asm, {target_iid}, full_eye_parts)
                if swapped_eb is not None:
                    protected_box_colors[(int(eye_cx), int(eye_cy), int(hz0), int(eye_cx + 20), int(eye_cy + 20), int(hz0 + 24))] = 0
                    work_asm = swapped_eb
                    protected_boxes.append((eye_cx - 4, eye_cy - 4, hz0, eye_cx + 24, eye_cy + 24, hz1 + 8))
                    mounted_side_eye = True
                    break

        # Plate-stack cheek fallback: if head cheeks were tiled with 8-LDU plates (`3020`..`3795`),
        # split the nearest cheek plate at `(ex_t, ez_t)` to embed a crisp `Black (0)` `1x1` eye (`3024`)!
        if not mounted_side_eye and "3024" in allowed_molds:
            decomposable_plates = {"3020", "3021", "3022", "3023", "3024", "3460", "3623", "3710", "3795"}
            plate_cands: List[Tuple[float, int, Tuple[int, int, int, int, int, int]]] = []
            for iid_p, pl_p in sorted(work_asm.placed_parts.items()):
                if pl_p.part_id not in decomposable_plates or len(pl_p.world_boxes) != 1:
                    continue
                pb = pl_p.world_boxes[0]
                if int(pb.zmax - pb.zmin) != 8 or int(pb.zmin) < 24:
                    continue
                if (int(pb.xmax - pb.xmin) % 20) != 0 or (int(pb.ymax - pb.ymin) % 20) != 0:
                    continue
                pcx = 0.5 * float(pb.xmin + pb.xmax)
                pcz = 0.5 * float(pb.zmin + pb.zmax)
                if not (float(pb.xmin) - 24.0 <= ex_t <= float(pb.xmax) + 24.0) or abs(pcz - ez_t) > 28.0:
                    continue
                if side_y < 0 and float(pb.ymin) > y_mid - 5.0:
                    continue
                if side_y > 0 and float(pb.ymax) < y_mid + 5.0:
                    continue
                ogap = float(pb.ymin - ay0) if side_y < 0 else float(ay1 - pb.ymax)
                plate_cands.append((1.2 * abs(pcz - ez_t) + 0.8 * ogap + 0.4 * abs(pcx - ex_t), int(iid_p), (int(pb.xmin), int(pb.ymin), int(pb.zmin), int(pb.xmax), int(pb.ymax), int(pb.zmax))))
            plate_cands.sort(key=lambda item: item[0])
            p24 = tb.get_brick_primitive("3024")
            rb24 = p24.hull_boxes[0]
            for _psc, p_iid, (px0, py0, pz0, px1, py1, pz1) in plate_cands[:4]:
                if p_iid not in work_asm.placed_parts:
                    continue
                raw_pcid = int(work_asm.placed_parts[p_iid].color_id)
                h_cid = clean_head_cid if (clean_head_cid is not None and raw_pcid in {0, 6, 70, 308}) else raw_pcid
                p_cells = {(cx, cy) for cx in range(px0, px1, 20) for cy in range(py0, py1, 20)}
                f_cy = py0 if side_y < 0 else (py1 - 20)
                f_cells = sorted([c for c in p_cells if c[1] == f_cy], key=lambda cxy: abs((cxy[0] + 10) - ex_t))
                if not f_cells:
                    continue
                ecx, ecy = f_cells[0]
                p_repl: List[Tuple[str, Any, bool, int, int]] = [
                    ("3024", LDUFrame(0, (int(ecx - rb24.xmin), int(ecy - rb24.ymin), int(pz0))), False, 0, 1)
                ]
                for rcx, rcy in sorted(p_cells - {(ecx, ecy)}):
                    p_repl.append(("3024", LDUFrame(0, (int(rcx - rb24.xmin), int(rcy - rb24.ymin), int(pz0))), False, h_cid, 1))
                p_swapped = _try_atomic_swap(work_asm, {p_iid}, p_repl)
                if p_swapped is not None:
                    protected_box_colors[(int(ecx), int(ecy), int(pz0), int(ecx + 20), int(ecy + 20), int(pz1))] = 0
                    work_asm = p_swapped
                    protected_boxes.append((ecx - 4, ecy - 4, pz0, ecx + 24, ecy + 24, pz1 + 8))
                    break

    return work_asm, protected_box_colors, protected_boxes


def _compute_mesh_downhill_dir(
    bbox: Tuple[int, int, int, int, int, int],
    verts_shifted_ldu: np.ndarray,
    bounds_all: Tuple[int, int, int, int, int, int],
) -> Optional[Tuple[float, float]]:
    """
    Estimate local downhill `(dx, dy)` slope orientation on `(x0..x1, y0..y1)` from `verts_shifted_ldu`.
    Returns `None` when the target surface across `bbox` is horizontal/flat (e.g. cup rim or pedestal top).
    """
    x0, y0, z0, x1, y1, z1 = bbox
    xmin_a, ymin_a, _zmin_a, xmax_a, ymax_a, zmax_a = bounds_all
    cx = 0.5 * float(x0 + x1)
    cy = 0.5 * float(y0 + y1)

    near = (
        (verts_shifted_ldu[:, 0] >= float(x0 - 12))
        & (verts_shifted_ldu[:, 0] <= float(x1 + 12))
        & (verts_shifted_ldu[:, 1] >= float(y0 - 12))
        & (verts_shifted_ldu[:, 1] <= float(y1 + 12))
        & (verts_shifted_ldu[:, 2] >= float(z0 - 8))
    )
    pts = verts_shifted_ldu[near]
    if pts.shape[0] >= 6:
        left_pts = pts[pts[:, 0] <= cx]
        right_pts = pts[pts[:, 0] >= cx]
        front_pts = pts[pts[:, 1] <= cy]
        back_pts = pts[pts[:, 1] >= cy]
        z_l = float(np.percentile(left_pts[:, 2], 85.0)) if left_pts.shape[0] > 0 else float(z1)
        z_r = float(np.percentile(right_pts[:, 2], 85.0)) if right_pts.shape[0] > 0 else float(z1)
        z_f = float(np.percentile(front_pts[:, 2], 85.0)) if front_pts.shape[0] > 0 else float(z1)
        z_b = float(np.percentile(back_pts[:, 2], 85.0)) if back_pts.shape[0] > 0 else float(z1)
        gx = z_l - z_r  # positive if right is lower (+X downhill)
        gy = z_f - z_b  # positive if back is lower (+Y downhill)
        drop = max(abs(gx), abs(gy))
        if drop >= 5.0:
            mag = max(1e-6, math.hypot(gx, gy))
            return (gx / mag, gy / mag)

    # Exterior upper-shoulder perimeter fallback (`z1 >= zmax_a - 48`): slope strictly along the true outward boundary normal
    # so `-Y/+Y` vessel/animal flanks slope outward along `-Y/+Y` rather than placing sideways `X` arches on vertical walls!
    if z0 >= 24 and z1 >= zmax_a - 48:
        nx_r = (-1.0 if x0 <= xmin_a + 20 else 0.0) + (1.0 if x1 >= xmax_a - 20 else 0.0)
        ny_r = (-1.0 if y0 <= ymin_a + 20 else 0.0) + (1.0 if y1 >= ymax_a - 20 else 0.0)
        mag = math.hypot(nx_r, ny_r)
        if mag > 0.5:
            return (nx_r / mag, ny_r / mag)
    return None


def sculpt_and_decorate_route_b_open_catalog(
    assembly: Any,
    *,
    verts_shifted_ldu: np.ndarray,
    vertex_colors_rgb: Optional[np.ndarray],
    source_photo_rgb: Optional[np.ndarray],
    source_photo_fg_mask: Optional[np.ndarray],
    crop_box_xyxy: Optional[Tuple[int, int, int, int]],
    lic_arg: str,
    kernel: Any,
    foundation_policy: FoundationPolicySpec,
    enable_translucent_glass: bool = False,
) -> Optional[Tuple[Any, Any]]:
    """
    Execute full-crosswalk photo recoloring, focal `4073` eye/spot seating, and target-gradient
    curved-slope resurfacing on an `OPEN_CATALOG` `Route B` assembly.
    Returns certified `(new_assembly, new_certificates)` if all mechanical, monotone-insertion,
    and `.dat` joint gates pass, else `None` (caller keeps original assembly safely).
    """
    if assembly is None or assembly.num_parts == 0:
        return None

    quarantined = {m.lower() for m in get_quarantined_mold_ids()}
    full_allowed_molds = {
        m for m in get_calibrated_open_catalog_part_ids(lic_arg) if m.lower() not in quarantined
    }
    sculpt_allowed_molds = {
        m
        for m in full_allowed_molds
        if m.lower() in _PURE_SCULPTURAL_GEOMETRY_MOLD_IDS
        and m.lower() not in _BARE_LATERAL_SNOT_MOLD_IDS
    }

    work_asm = assembly.clone_cold_rebuild()
    recolor_route_b_open_catalog_from_source_photo(
        work_asm,
        source_photo_rgb=source_photo_rgb,
        source_photo_fg_mask=source_photo_fg_mask,
        crop_box_xyxy=crop_box_xyxy,
        verts_ldu=verts_shifted_ldu,
        vertex_colors_rgb=vertex_colors_rgb,
        enable_translucent_glass=enable_translucent_glass,
    )

    protected_box_colors: Dict[Tuple[int, int, int, int, int, int], int] = {}
    protected_boxes: List[Tuple[int, int, int, int, int, int]] = []
    detections: List[Dict[str, Any]] = []
    dome_spots: List[Dict[str, Any]] = []
    if source_photo_rgb is not None and source_photo_fg_mask is not None and not enable_translucent_glass:
        detections = _detect_focal_circular_spots_and_eyes(
            source_photo_rgb,
            source_photo_fg_mask,
            crop_box_xyxy,
        )
        eye_spots = [d for d in detections if d["kind"] == "profile_eye"][:1]
        dome_spots = [d for d in detections if d["kind"] == "dome_spot"][:8]
        if eye_spots:
            work_asm, protected_box_colors, protected_boxes = _seat_profile_eyes(
                work_asm,
                eye_spots,
                full_allowed_molds,
            )
        if dome_spots:
            # Seat initial dome polka-dots on exposed `+Z` dome studs BEFORE slope sculpting so those stud columns stay studded!
            work_asm, protected_box_colors, protected_boxes = _seat_dome_spots(
                work_asm,
                dome_spots,
                full_allowed_molds,
                protected_box_colors,
                protected_boxes,
            )

    all_boxes = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    if all_boxes:
        bounds_all = (
            min(int(b.xmin) for b in all_boxes),
            min(int(b.ymin) for b in all_boxes),
            min(int(b.zmin) for b in all_boxes),
            max(int(b.xmax) for b in all_boxes),
            max(int(b.ymax) for b in all_boxes),
            max(int(b.zmax) for b in all_boxes),
        )
        zmax_all = bounds_all[5]
        x_mid_all = 0.5 * float(bounds_all[0] + bounds_all[3])
        y_mid_all = 0.5 * float(bounds_all[1] + bounds_all[4])
        # Detect open-vessel hollow top rim (center `(x_mid_all, y_mid_all)` at `z >= zmax_all - 16` is unoccupied!)
        center_has_top_brick = any(
            float(b.xmin) <= x_mid_all <= float(b.xmax)
            and float(b.ymin) <= y_mid_all <= float(b.ymax)
            and int(b.zmax) >= zmax_all - 16
            for b in all_boxes
        )
        has_hollow_top_rim = not center_has_top_brick

        def _overlaps_protected(bb: Tuple[int, int, int, int, int, int]) -> bool:
            x0, y0, z0, x1, y1, z1 = bb
            for px0, py0, pz0, px1, py1, pz1 in protected_boxes:
                if x0 < px1 and x1 > px0 and y0 < py1 and y1 > py0 and z0 < pz1 and z1 > pz0:
                    return True
            return False

        def _find_live_iid(asm_cur: Any, target_bb: Tuple[int, int, int, int, int, int]) -> Optional[int]:
            for cid_i, cpl in asm_cur.placed_parts.items():
                if len(cpl.world_boxes) == 1:
                    cb = cpl.world_boxes[0]
                    if (int(cb.xmin), int(cb.ymin), int(cb.zmin), int(cb.xmax), int(cb.ymax), int(cb.zmax)) == target_bb:
                        return int(cid_i)
            return None

        top_bboxes = sorted(
            _get_top_unmated_plain_parts(work_asm).values(),
            key=lambda bb: (-bb[5], bb[1], bb[0]),
        )[:96]
        for bbox in top_bboxes:
            if _overlaps_protected(bbox):
                continue
            x0, y0, z0, x1, y1, z1 = bbox
            if z0 < 16:
                continue
            live_iid = _find_live_iid(work_asm, bbox)
            if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
                continue
            cid = int(work_asm.placed_parts[live_iid].color_id)
            used_molds = {pl.part_id for pl in work_asm.placed_parts.values()}
            dz = z1 - z0

            # Preserve crisp flat open-vessel mouth rims (e.g. cylinder vase, mug, trophy cup) instead of sloped roofs!
            if has_hollow_top_rim and z1 >= zmax_all - 8:
                if dz == 8:
                    for tile_decomp in _all_smooth_tile_decompositions(
                        x0, y0, z0, x1, y1, color_id=cid, allowed_molds=sculpt_allowed_molds, used_molds=used_molds, allow_1x1=False
                    ):
                        trial = _try_atomic_swap(work_asm, {live_iid}, tile_decomp)
                        if trial is not None:
                            work_asm = trial
                            break
                continue

            # Local target mesh height check: shave 24-LDU chimney overshoots (e.g. teapot lid spire) down to 8/16 LDU!
            near_v = verts_shifted_ldu[
                (verts_shifted_ldu[:, 0] >= float(x0 - 6))
                & (verts_shifted_ldu[:, 0] <= float(x1 + 6))
                & (verts_shifted_ldu[:, 1] >= float(y0 - 6))
                & (verts_shifted_ldu[:, 1] <= float(y1 + 6))
            ]
            z_mesh_top = float(np.percentile(near_v[:, 2], 90.0)) if near_v.shape[0] >= 3 else float(z1)

            low_dir = _compute_mesh_downhill_dir(bbox, verts_shifted_ldu, bounds_all)
            if dz == 24 and z_mesh_top <= float(z0) + 11.0:
                base_pl_shave = _find_plain_plate_for_rect(
                    x0, y0, z0, x1, y1, color_id=cid, allowed_molds=sculpt_allowed_molds
                )
                if base_pl_shave is not None:
                    trial_sh = _try_atomic_swap(work_asm, {live_iid}, [base_pl_shave])
                    if trial_sh is not None:
                        work_asm = trial_sh
                        continue
            if low_dir is None:
                # Smooth flat horizontal top ledges (`dz == 8`) with studless tiles so organic backs/rims don't look like castle battlements!
                if dz == 8 and not dome_spots:
                    for tile_decomp in _all_smooth_tile_decompositions(
                        x0, y0, z0, x1, y1, color_id=cid, allowed_molds=sculpt_allowed_molds, used_molds=used_molds, allow_1x1=False
                    ):
                        trial_fl = _try_atomic_swap(work_asm, {live_iid}, tile_decomp)
                        if trial_fl is not None:
                            work_asm = trial_fl
                            break
                continue

            if dz == 24:
                swapped = False
                if z_mesh_top <= float(z0) + 19.0:
                    s16_low = _tile_rect_with_slopes_16(
                        x0, y0, z0, x1, y1, color_id=cid, low_dir_xy=low_dir, allowed_molds=sculpt_allowed_molds, used_molds=used_molds
                    )
                    if s16_low is not None:
                        trial = _try_atomic_swap(work_asm, {live_iid}, s16_low)
                        if trial is not None:
                            work_asm = trial
                            swapped = True
                if not swapped:
                    base_pl = _find_plain_plate_for_rect(
                        x0, y0, z0, x1, y1, color_id=cid, allowed_molds=sculpt_allowed_molds
                    )
                    s16_top = _tile_rect_with_slopes_16(
                        x0,
                        y0,
                        z0 + 8,
                        x1,
                        y1,
                        color_id=cid,
                        low_dir_xy=low_dir,
                        allowed_molds=sculpt_allowed_molds,
                        used_molds=used_molds,
                    )
                    if base_pl is not None and s16_top is not None:
                        trial = _try_atomic_swap(work_asm, {live_iid}, [base_pl] + s16_top)
                        if trial is not None:
                            work_asm = trial
                            swapped = True
            elif dz == 8:
                s16 = _tile_rect_with_slopes_16(
                    x0,
                    y0,
                    z0,
                    x1,
                    y1,
                    color_id=cid,
                    low_dir_xy=low_dir,
                    allowed_molds=sculpt_allowed_molds,
                    used_molds=used_molds,
                )
                if s16 is not None:
                    trial = _try_atomic_swap(work_asm, {live_iid}, s16)
                    if trial is not None:
                        work_asm = trial
                else:
                    for tile_decomp in _all_smooth_tile_decompositions(
                        x0,
                        y0,
                        z0,
                        x1,
                        y1,
                        color_id=cid,
                        allowed_molds=sculpt_allowed_molds,
                        used_molds=used_molds,
                        allow_1x1=False,
                    ):
                        trial = _try_atomic_swap(work_asm, {live_iid}, tile_decomp)
                        if trial is not None:
                            work_asm = trial
                            break

    # Resolve live `protected_iids` by exact world bounding box so `_try_atomic_swap` re-indexing never loses eyes/spots!
    live_protected_iids: Set[int] = set()
    for liid, lpl in work_asm.placed_parts.items():
        b6 = _part_bbox6(lpl)
        if b6 in protected_box_colors:
            work_asm.set_part_color(int(liid), int(protected_box_colors[b6]))
            live_protected_iids.add(int(liid))

    # Refresh colors on any newly split slope/plate replacements while protecting explicit spot/eye caps
    recolor_route_b_open_catalog_from_source_photo(
        work_asm,
        source_photo_rgb=source_photo_rgb,
        source_photo_fg_mask=source_photo_fg_mask,
        crop_box_xyxy=crop_box_xyxy,
        verts_ldu=verts_shifted_ldu,
        vertex_colors_rgb=vertex_colors_rgb,
        enable_translucent_glass=enable_translucent_glass,
        protected_iids=live_protected_iids,
    )

    # Also top-up any additional exposed `+Z` dome studs created by plate shaving with `dome_spots`
    if dome_spots and len(live_protected_iids) < 6:
        work_asm, protected_box_colors, protected_boxes = _seat_dome_spots(
            work_asm,
            dome_spots,
            full_allowed_molds,
            protected_box_colors,
            protected_boxes,
        )
        for liid, lpl in work_asm.placed_parts.items():
            b6 = _part_bbox6(lpl)
            if b6 in protected_box_colors:
                work_asm.set_part_color(int(liid), int(protected_box_colors[b6]))

    # Final canonical monotone-insertion + prefix equilibrium + official .dat joint verification
    fp_str = foundation_policy.to_kernel_value()
    canon_pair = canonicalize_monotone_assembly_and_trace(work_asm, kernel, fp_str)
    if canon_pair is None:
        return None
    canon_asm, canon_tr = canon_pair
    if canon_asm.num_parts < max(1, int(0.92 * assembly.num_parts)):
        return None
    certs = kernel.certify(
        canon_asm,
        verify_prefix=True,
        verify_insertion=True,
        execution_trace=canon_tr,
        foundation_policy=fp_str,
    )
    if not (
        certs.geometry.status.value == "PASS"
        and certs.static_mechanics.is_stable
        and certs.prefix_mechanics.status.value == "PASS"
        and certs.insertion.status.value == "PASS"
    ):
        return None
    dat_rep = verify_delivered_mpd_dat_and_joints(
        canon_asm.to_ldraw_mpd(model_name="routeb_sculpt_check.ldr"),
        require_full_dat_coverage=True,
        enforce_single_clutch_component=True,
    )
    if not dat_rep.passed:
        return None
    return canon_asm, certs
