"""
Mask-Driven 2D Connected-Component Floating-Island Detector
(`UAT/uat_harness/pixel_island_detector.py`).

Implements Issue `#17` (`Phase C2`, `Rev 2`, zero `ast.Assert` statements):
  - Operates on the unlit white-on-black `contact_sheet_ortho_masks.png` (`1280 x 1280`,
    `2 x 2` grid of `640 x 640` single-sample `THREE.MeshBasicMaterial(0xffffff)` orthographic
    silhouette tiles: `FRONT`, `RIGHT_SIDE`, `TOP_PLANFORM`, `BOTTOM_UNDERCARRIAGE`), making
    detection `100%` invariant to LDraw Black, Dark Blue, translucent canopies, lighting, and sRGB tone mapping.
  - Reports per-tile `ldu_per_px`, `min_resolvable_gap_ldu`, `pixel_island_count`, primary island area/bbox,
    and secondary island areas, pixel bounding boxes, and normalized bounding boxes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
from PIL import Image
from scipy.ndimage import binary_closing, label as ndimage_label

DEFAULT_ORTHO_MASK_VIEW_ORDER: Tuple[Tuple[str, int, int], ...] = (
    ("FRONT", 0, 0),
    ("RIGHT_SIDE", 1, 0),
    ("TOP_PLANFORM", 0, 1),
    ("BOTTOM_UNDERCARRIAGE", 1, 1),
)


def analyze_single_binary_mask_tile(
    tile_gray: np.ndarray,
    *,
    view_id: str,
    tile_rect_px: Sequence[int],
    ldu_per_px: Optional[float] = None,
    min_resolvable_gap_ldu: Optional[float] = None,
    min_island_area_px: int = 8,
) -> Dict[str, Any]:
    """Label 8-connected components in a single binary orthographic mask tile after 1-px seam closing."""
    th, tw = int(tile_gray.shape[0]), int(tile_gray.shape[1])
    raw_fg = tile_gray > 127
    if np.any(raw_fg):
        closed_fg = binary_closing(raw_fg, structure=np.ones((3, 3), dtype=bool), iterations=1)
    else:
        closed_fg = raw_fg

    fg_px = int(np.count_nonzero(closed_fg))
    if fg_px == 0:
        return {
            "view_id": view_id,
            "tile_rect_px": [int(v) for v in tile_rect_px],
            "ldu_per_px": ldu_per_px,
            "min_resolvable_gap_ldu": min_resolvable_gap_ldu,
            "foreground_px": 0,
            "pixel_island_count": 0,
            "primary_island_px": 0,
            "primary_bbox_xyxy": None,
            "primary_bbox_norm": None,
            "secondary_islands": [],
        }

    struct_8 = np.ones((3, 3), dtype=np.int32)
    labeled, num_raw = ndimage_label(closed_fg, structure=struct_8)
    islands: List[Dict[str, Any]] = []
    for comp_id in range(1, int(num_raw) + 1):
        ys, xs = np.nonzero(labeled == comp_id)
        area = int(xs.size)
        if area < int(min_island_area_px):
            continue
        x0, x1 = int(np.min(xs)), int(np.max(xs)) + 1
        y0, y1 = int(np.min(ys)), int(np.max(ys)) + 1
        cx = round(float(np.mean(xs)), 2)
        cy = round(float(np.mean(ys)), 2)
        islands.append(
            {
                "area_px": area,
                "bbox_xyxy": [x0, y0, x1, y1],
                "bbox_norm": [
                    round(x0 / float(max(1, tw)), 4),
                    round(y0 / float(max(1, th)), 4),
                    round(x1 / float(max(1, tw)), 4),
                    round(y1 / float(max(1, th)), 4),
                ],
                "centroid_xy": [cx, cy],
                "centroid_norm": [
                    round(cx / float(max(1, tw)), 4),
                    round(cy / float(max(1, th)), 4),
                ],
            }
        )

    islands.sort(key=lambda item: (-int(item["area_px"]), item["bbox_xyxy"][1], item["bbox_xyxy"][0]))
    if not islands:
        return {
            "view_id": view_id,
            "tile_rect_px": [int(v) for v in tile_rect_px],
            "ldu_per_px": ldu_per_px,
            "min_resolvable_gap_ldu": min_resolvable_gap_ldu,
            "foreground_px": fg_px,
            "pixel_island_count": 0,
            "primary_island_px": 0,
            "primary_bbox_xyxy": None,
            "primary_bbox_norm": None,
            "secondary_islands": [],
        }

    primary = islands[0]
    return {
        "view_id": view_id,
        "tile_rect_px": [int(v) for v in tile_rect_px],
        "ldu_per_px": ldu_per_px,
        "min_resolvable_gap_ldu": min_resolvable_gap_ldu,
        "foreground_px": fg_px,
        "pixel_island_count": len(islands),
        "primary_island_px": int(primary["area_px"]),
        "primary_bbox_xyxy": list(primary["bbox_xyxy"]),
        "primary_bbox_norm": list(primary["bbox_norm"]),
        "secondary_islands": islands[1:],
    }


def analyze_ortho_mask_pixel_islands(
    ortho_mask_png_path: Path,
    tiles_metadata: Optional[Sequence[Dict[str, Any]]] = None,
    *,
    min_island_area_px: int = 8,
) -> Dict[str, Any]:
    """
    Analyze all orthographic tiles in `contact_sheet_ortho_masks.png` and return structured
    per-view island diagnostics (`FRONT`, `RIGHT_SIDE`, `TOP_PLANFORM`, `BOTTOM_UNDERCARRIAGE`).
    """
    with Image.open(ortho_mask_png_path) as im:
        gray = np.asarray(im.convert("L"), dtype=np.uint8)

    full_h, full_w = int(gray.shape[0]), int(gray.shape[1])
    tile_specs: List[Tuple[str, Tuple[int, int, int, int], Optional[float], Optional[float]]] = []

    if tiles_metadata:
        for t in tiles_metadata:
            mrect = t.get("maskRectPx") or t.get("mask_rect_px")
            if isinstance(mrect, (list, tuple)) and len(mrect) == 4:
                vid = str(t.get("viewId") or t.get("view_id") or "UNKNOWN")
                ldu_px = t.get("lduPerPx") if t.get("lduPerPx") is not None else t.get("ldu_per_px")
                min_gap = (
                    t.get("minResolvableGapLdu")
                    if t.get("minResolvableGapLdu") is not None
                    else t.get("min_resolvable_gap_ldu")
                )
                tile_specs.append(
                    (
                        vid,
                        (int(mrect[0]), int(mrect[1]), int(mrect[2]), int(mrect[3])),
                        float(ldu_px) if ldu_px is not None else None,
                        float(min_gap) if min_gap is not None else None,
                    )
                )

    if not tile_specs:
        tw = full_w // 2
        th = full_h // 2
        for vid, col, row in DEFAULT_ORTHO_MASK_VIEW_ORDER:
            tile_specs.append((vid, (col * tw, row * th, tw, th), None, None))

    views_out: Dict[str, Dict[str, Any]] = {}
    for vid, (mx, my, mw, mh), ldu_px, min_gap in tile_specs:
        crop = gray[my : my + mh, mx : mx + mw]
        views_out[vid] = analyze_single_binary_mask_tile(
            crop,
            view_id=vid,
            tile_rect_px=(mx, my, mw, mh),
            ldu_per_px=ldu_px,
            min_resolvable_gap_ldu=min_gap,
            min_island_area_px=min_island_area_px,
        )

    checked_views = ("FRONT", "RIGHT_SIDE", "TOP_PLANFORM")
    multi_island_views = [
        v for v in checked_views if v in views_out and int(views_out[v]["pixel_island_count"]) > 1
    ]
    empty_views = [
        v for v in checked_views if v in views_out and int(views_out[v]["pixel_island_count"]) == 0
    ]

    return {
        "mask_width_px": full_w,
        "mask_height_px": full_h,
        "min_island_area_px": int(min_island_area_px),
        "single_island_across_checked_views": len(multi_island_views) == 0 and len(empty_views) == 0,
        "multi_island_views": multi_island_views,
        "empty_views": empty_views,
        "views": views_out,
    }
