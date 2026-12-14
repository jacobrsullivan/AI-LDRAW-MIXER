"""
Pure-Python 3D LDU Silhouette & `15,684`-Mold Catalog Expressiveness Telemetry
(`mixer_architect/verification/expressiveness_telemetry.py`).

Implements Issue `#19` (`Track #19a`, `Rev 2`) and serves as the single metric authority
for Issue `#16`:
  1. 3-tier total mold classifier (`classify_calibrated_mold_family`) resolving
     `CATALOG_RETRIEVAL_INDEX` (`MOLD_TAXONOMY_CLASSES` when `is_structural_buildable`),
     `BRICK_CATALOG` / `EXTENDED_BRICK_CATALOG` (`BrickPrimitive.name` for base molds such as
     `3023`, `3660`, `3665`, `60481`), and `COMPILED_LDRAW_CATALOG._raw_parts` into 4 canonical
     families (`0` unclassified IDs across all `15,684` calibrated molds).
  2. Browser-free 3D LDU surface-weighted studded-area fraction (`topo_brick.count_exposed_upward_studs`),
     3D bounding-box / symmetry / planform ratios, domain-aware aircraft wingspan & outboard wing
     thickness (`check_bilateral_wingspan_aspect`), and experimental LDU height-profile step RMS.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
import math
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np

from mixer_architect.contracts import STUD_LDU
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.dual_renderer import extract_mpd_world_triangles
from mixer_architect.verification.semantic_checks import check_bilateral_wingspan_aspect

MOLD_FAMILY_RECTANGULAR_BOX = "RECTANGULAR_BOX"
MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE = "SCULPTED_SLOPE_CURVE_WEDGE"
MOLD_FAMILY_SMOOTH_FINISH_TILE = "SMOOTH_FINISH_TILE"
MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK = "SPECIALTY_FUNCTIONAL_LANDMARK"

CANONICAL_MOLD_FAMILIES: Tuple[str, ...] = (
    MOLD_FAMILY_RECTANGULAR_BOX,
    MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE,
    MOLD_FAMILY_SMOOTH_FINISH_TILE,
    MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK,
)

_SCULPTED_RETRIEVAL_CLASSES: Set[str] = {
    "CURVED_SLOPE",
    "PLANAR_SLOPE",
    "STEEP_SLOPE",
    "INVERTED_SLOPE",
    "XY_WEDGE_ROUND",
    "ARCH",
}

_SPECIALTY_RETRIEVAL_CLASSES: Set[str] = {
    "THIN_PANEL",
    "JUMPER_HALF_STUD",
    "SNOT_ANCHOR",
}

_SPECIALTY_TITLE_KEYWORDS: Tuple[str, ...] = (
    "windscreen",
    "windshield",
    "canopy",
    "cockpit glass",
    "visor",
    "wheel",
    "tyre",
    "tire",
    "propeller",
    "rotor",
    "antenna",
    "flag",
    "hinge",
    "technic",
    "turntable",
    "bracket",
    "clip",
    "hook",
    "bar ",
    " bar",
    "handle",
    "pin ",
    " pin",
    "pinhole",
    "axle",
    "ball ",
    "socket",
    "stud on",
    "studs on",
    "jumper",
    "door",
    "window",
    "fence",
    "ladder",
    "panel",
    "minifig",
    "weapon",
    "helmet",
    "electric",
    "motor",
    "train",
    "magnet",
)

_SCULPTED_TITLE_KEYWORDS: Tuple[str, ...] = (
    "slope",
    "wedge",
    "wing",
    "arch",
    "curve",
    "curved",
    "dome",
    "cone",
    "cylinder",
    "round",
    "dish",
    "facet",
    "without corner",
    "cut corner",
    "triangular",
    "quarter",
    "pentagon",
    "octagon",
    "macaroni",
    "boat",
    "hull",
    "tail",
    "fuselage",
    "nose",
    "mudguard",
)


@lru_cache(maxsize=32768)
def classify_calibrated_mold_family(part_id: str) -> str:
    """
    Classify any calibrated LDraw `part_id` into one of the 4 canonical mold families:
      - `RECTANGULAR_BOX`
      - `SCULPTED_SLOPE_CURVE_WEDGE`
      - `SMOOTH_FINISH_TILE`
      - `SPECIALTY_FUNCTIONAL_LANDMARK`
    """
    import topo_brick as tb
    from topo_brick.interface.brick_catalog import BRICK_CATALOG, EXTENDED_BRICK_CATALOG
    from topo_brick.interface.catalog_retrieval_index import CATALOG_RETRIEVAL_INDEX
    from topo_brick.interface.ldraw_shadow_catalog_compiler import (
        COMBINED_BRICK_CATALOG,
        COMPILED_LDRAW_CATALOG,
    )

    COMPILED_LDRAW_CATALOG._ensure_loaded()
    raw_pid = str(part_id).strip().lower()
    if raw_pid.endswith(".dat"):
        raw_pid = raw_pid[:-4]
    norm_pid = tb.normalize_ldraw_part_id(raw_pid, COMBINED_BRICK_CATALOG)

    # Tier 1: Canonical 3D shape retrieval taxonomy (`is_structural_buildable == True` or explicit specialty classes)
    for cand_id in (norm_pid, raw_pid):
        can_id = CATALOG_RETRIEVAL_INDEX.resolve_canonical_mold_id(cand_id) or cand_id
        ent = CATALOG_RETRIEVAL_INDEX.get_entry(can_id)
        if ent is not None:
            t_cls = str(ent.taxonomy_class)
            if t_cls in _SPECIALTY_RETRIEVAL_CLASSES:
                return MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK
            if ent.is_structural_buildable:
                if t_cls in ("CORE_BRICK", "CORE_PLATE"):
                    return MOLD_FAMILY_RECTANGULAR_BOX
                if t_cls in _SCULPTED_RETRIEVAL_CLASSES:
                    return MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE
                if t_cls == "SMOOTH_TILE":
                    return MOLD_FAMILY_SMOOTH_FINISH_TILE

    # Tier 2 & Tier 3: Base `BRICK_CATALOG` / `EXTENDED_BRICK_CATALOG` `BrickPrimitive.name`
    # -> `COMPILED_LDRAW_CATALOG._raw_parts[pid]["n"]`
    title_candidates: List[str] = []
    for cand_id in (raw_pid, norm_pid):
        prim = BRICK_CATALOG.get(cand_id) or EXTENDED_BRICK_CATALOG.get(cand_id)
        if prim is not None and getattr(prim, "name", ""):
            title_candidates.append(str(prim.name))
        raw_rec = COMPILED_LDRAW_CATALOG._raw_parts.get(cand_id)
        if isinstance(raw_rec, dict) and raw_rec.get("n"):
            title_candidates.append(str(raw_rec["n"]))

    tl = (title_candidates[0] if title_candidates else raw_pid).lstrip("~_=").strip().lower()

    if tl.startswith("tile") or " tile " in f" {tl} ":
        if any(k in tl for k in ("clip", "handle", "bar", "pin", "hinge", "hook", "tooth", "stud")):
            return MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK
        if any(
            k in tl
            for k in ("round", "corner", "cut", "triangular", "quarter", "circle", "wedge", "pentagon", "octagon", "macaroni")
        ):
            return MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE
        return MOLD_FAMILY_SMOOTH_FINISH_TILE

    if any(k in tl for k in _SPECIALTY_TITLE_KEYWORDS):
        return MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK

    if any(k in tl for k in _SCULPTED_TITLE_KEYWORDS):
        return MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE

    if (tl.startswith("brick ") or tl.startswith("plate ") or tl.startswith("baseplate")) and not any(
        k in tl
        for k in (
            "modified",
            "special",
            "with ",
            "w/",
            "tooth",
            "teeth",
            "rail",
            "groove",
            "duplo",
            "quatro",
            "znap",
            "fabuland",
        )
    ):
        return MOLD_FAMILY_RECTANGULAR_BOX

    return MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK


def _rdp_1d_polyline(xs: np.ndarray, zs: np.ndarray, epsilon_ldu: float) -> np.ndarray:
    """1D Ramer-Douglas-Peucker simplification returning boolean mask of retained vertices."""
    n = int(xs.shape[0])
    keep = np.zeros(n, dtype=bool)
    if n <= 2:
        keep[:] = True
        return keep
    keep[0] = True
    keep[-1] = True
    stack: List[Tuple[int, int]] = [(0, n - 1)]
    while stack:
        i0, i1 = stack.pop()
        if i1 - i0 <= 1:
            continue
        x0, z0 = float(xs[i0]), float(zs[i0])
        dx = float(xs[i1]) - x0
        dz = float(zs[i1]) - z0
        seg_len = math.hypot(dx, dz)
        idx_mid = np.arange(i0 + 1, i1)
        if seg_len <= 1e-9:
            dists = np.hypot(xs[idx_mid] - x0, zs[idx_mid] - z0)
        else:
            dists = np.abs(dz * (xs[idx_mid] - x0) - dx * (zs[idx_mid] - z0)) / seg_len
        rel_max = int(np.argmax(dists))
        max_d = float(dists[rel_max])
        if max_d > epsilon_ldu:
            split = i0 + 1 + rel_max
            keep[split] = True
            stack.append((i0, split))
            stack.append((split, i1))
    return keep


def _compute_experimental_height_step_rms_ldu(tris_world: np.ndarray) -> float:
    """
    Experimental 3D LDU height-profile step roughness (`Issue #19`, `Phase V1`, `App. A A.3.6`):
    Samples `z_max(x)` and `z_max(y)` at `4.0 LDU` intervals, fits a 1D RDP polyline (`epsilon = 12.0 LDU`),
    and computes the RMS residual across non-horizontal sloped segments (`|dz/ds| in [0.25, 2.5]`).
    """
    if tris_world.shape[0] == 0:
        return 0.0
    pts = tris_world.reshape(-1, 3)
    residuals_sq: List[np.ndarray] = []

    for axis in (0, 1):
        s_coords = pts[:, axis]
        z_coords = pts[:, 2]
        s_min = float(np.min(s_coords))
        s_max = float(np.max(s_coords))
        if s_max - s_min < 24.0:
            continue
        n_bins = max(4, int(math.ceil((s_max - s_min) / 4.0)))
        edges = np.linspace(s_min, s_max, n_bins + 1)
        centers = 0.5 * (edges[:-1] + edges[1:])
        bin_idx = np.clip(np.digitize(s_coords, edges) - 1, 0, n_bins - 1)
        z_prof = np.full(n_bins, -1e18, dtype=np.float64)
        np.maximum.at(z_prof, bin_idx, z_coords)
        valid = z_prof > -1e17
        if int(np.count_nonzero(valid)) < 5:
            continue
        xs_v = centers[valid]
        zs_v = z_prof[valid]
        keep = _rdp_1d_polyline(xs_v, zs_v, epsilon_ldu=12.0)
        knot_idx = np.flatnonzero(keep)
        for k0, k1 in zip(knot_idx[:-1], knot_idx[1:]):
            if k1 - k0 < 2:
                continue
            ds = float(xs_v[k1] - xs_v[k0])
            if ds <= 1e-6:
                continue
            slope = abs(float(zs_v[k1] - zs_v[k0])) / ds
            if 0.25 <= slope <= 2.50:
                t = (xs_v[k0 : k1 + 1] - xs_v[k0]) / ds
                z_fit = zs_v[k0] + t * (zs_v[k1] - zs_v[k0])
                residuals_sq.append((zs_v[k0 : k1 + 1] - z_fit) ** 2)

    if not residuals_sq:
        return 0.0
    all_sq = np.concatenate(residuals_sq)
    return round(float(math.sqrt(float(np.mean(all_sq)))), 4)


def _compute_3d_bilateral_symmetry_iou(assembly: Any) -> float:
    placed = getattr(assembly, "placed_parts", None)
    if not placed:
        return 1.0
    boxes = [b for pl in placed.values() for b in getattr(pl, "world_boxes", ())]
    if not boxes:
        return 1.0
    xmin = min(int(b.xmin) for b in boxes)
    ymin = min(int(b.ymin) for b in boxes)
    zmin = min(int(b.zmin) for b in boxes)
    xmax = max(int(b.xmax) for b in boxes)
    ymax = max(int(b.ymax) for b in boxes)
    zmax = max(int(b.zmax) for b in boxes)

    nx = max(1, (xmax - xmin + 9) // 10)
    ny = max(1, (ymax - ymin + 9) // 10)
    nz = max(1, (zmax - zmin + 7) // 8)
    if nx * ny * nz > 2_000_000:
        return 0.0
    grid = np.zeros((nx, ny, nz), dtype=bool)
    for b in boxes:
        ix0 = max(0, (int(b.xmin) - xmin) // 10)
        ix1 = min(nx, (int(b.xmax) - xmin + 9) // 10)
        iy0 = max(0, (int(b.ymin) - ymin) // 10)
        iy1 = min(ny, (int(b.ymax) - ymin + 9) // 10)
        iz0 = max(0, (int(b.zmin) - zmin) // 8)
        iz1 = min(nz, (int(b.zmax) - zmin + 7) // 8)
        if ix1 > ix0 and iy1 > iy0 and iz1 > iz0:
            grid[ix0:ix1, iy0:iy1, iz0:iz1] = True

    tot = int(np.count_nonzero(grid))
    if tot == 0:
        return 1.0
    mx = grid[::-1, :, :]
    my = grid[:, ::-1, :]
    iou_x = float(np.count_nonzero(grid & mx)) / float(max(1, np.count_nonzero(grid | mx)))
    iou_y = float(np.count_nonzero(grid & my)) / float(max(1, np.count_nonzero(grid | my)))
    return round(max(iou_x, iou_y), 4)


def _compute_aircraft_outboard_wing_metrics(assembly: Any) -> Tuple[Optional[float], Optional[float]]:
    """
    Compute `(wing_outbound_thickness_ldu, wing_thickness_to_chord)` in 3D LDU for `VEHICLE_AIRCRAFT`
    assemblies by isolating outboard horizontal wing slabs beyond the longitudinal fuselage spine.
    """
    placed = getattr(assembly, "placed_parts", None)
    if not placed:
        return None, None
    elev_boxes = [
        b
        for pl in placed.values()
        for b in getattr(pl, "world_boxes", ())
        if int(b.zmax) > 24 and not (int(b.zmax) <= 8 and (b.xmax - b.xmin) >= 280 and (b.ymax - b.ymin) >= 280)
    ]
    if not elev_boxes:
        return None, None

    xmin = min(int(b.xmin) for b in elev_boxes)
    ymin = min(int(b.ymin) for b in elev_boxes)
    xmax = max(int(b.xmax) for b in elev_boxes)
    ymax = max(int(b.ymax) for b in elev_boxes)
    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + STUD_LDU - 1) // STUD_LDU)
    ny = max(1, (ymax - oy + STUD_LDU - 1) // STUD_LDU)
    if nx < 7 or ny < 7:
        return None, None

    plan = np.zeros((nx, ny), dtype=bool)
    for b in elev_boxes:
        ix0 = max(0, (int(b.xmin) - ox) // STUD_LDU)
        ix1 = min(nx, (int(b.xmax) - ox + STUD_LDU - 1) // STUD_LDU)
        iy0 = max(0, (int(b.ymin) - oy) // STUD_LDU)
        iy1 = min(ny, (int(b.ymax) - oy + STUD_LDU - 1) // STUD_LDU)
        plan[ix0:ix1, iy0:iy1] = True

    col_y_extents = np.zeros((nx,), dtype=np.int32)
    for ix in range(nx):
        ys = np.flatnonzero(plan[ix, :])
        if ys.size > 0:
            col_y_extents[ix] = int(ys[-1] - ys[0] + 1)
    max_y_ext = int(np.max(col_y_extents))
    fus_cols = np.flatnonzero(col_y_extents >= max(5, int(0.68 * max_y_ext)))
    if fus_cols.size == 0:
        return None, None

    ix_fus_lo = int(fus_cols[0])
    ix_fus_hi = int(fus_cols[-1])
    fus_xmin = ox + ix_fus_lo * STUD_LDU
    fus_xmax = ox + (ix_fus_hi + 1) * STUD_LDU

    # Collect horizontal wing/plate/wedge/tile elements occupying outboard columns >= 1 stud clear of fuselage
    wing_cell_intervals: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
    outboard_col_chords: Dict[int, Set[int]] = {}

    for pl in placed.values():
        p_boxes = list(getattr(pl, "world_boxes", ()))
        if not p_boxes:
            continue
        px0 = min(int(b.xmin) for b in p_boxes)
        px1 = max(int(b.xmax) for b in p_boxes)
        py0 = min(int(b.ymin) for b in p_boxes)
        py1 = max(int(b.ymax) for b in p_boxes)
        pz0 = min(int(b.zmin) for b in p_boxes)
        pz1 = max(int(b.zmax) for b in p_boxes)
        if pz1 <= 16:
            continue
        # Exclude vertical interplane struts / landing struts (`dz > 24` or tiny `1x1` vertical post)
        if (pz1 - pz0) > 24 or (max(px1 - px0, py1 - py0) < 40 and (pz1 - pz0) >= 24):
            continue
        for b in p_boxes:
            ix0 = max(0, (int(b.xmin) - ox) // STUD_LDU)
            ix1 = min(nx, (int(b.xmax) - ox + STUD_LDU - 1) // STUD_LDU)
            iy0 = max(0, (int(b.ymin) - oy) // STUD_LDU)
            iy1 = min(ny, (int(b.ymax) - oy + STUD_LDU - 1) // STUD_LDU)
            for ix in range(ix0, ix1):
                cell_x0 = ox + ix * STUD_LDU
                cell_x1 = cell_x0 + STUD_LDU
                if not (cell_x1 <= fus_xmin - STUD_LDU or cell_x0 >= fus_xmax + STUD_LDU):
                    continue
                for iy in range(iy0, iy1):
                    wing_cell_intervals.setdefault((ix, iy), []).append((int(b.zmin), int(b.zmax)))
                    outboard_col_chords.setdefault(ix, set()).add(iy)

    if not wing_cell_intervals:
        return None, None

    slab_thicknesses: List[float] = []
    for intervals in wing_cell_intervals.values():
        ints_sorted = sorted(intervals)
        merged: List[List[int]] = [[ints_sorted[0][0], ints_sorted[0][1]]]
        for z0, z1 in ints_sorted[1:]:
            if z0 <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], z1)
            else:
                merged.append([z0, z1])
        for z0, z1 in merged:
            # Exclude vertical biplane interplane strut columns bridging >= 48 LDU between two wing decks
            if (z1 - z0) >= 48:
                continue
            slab_thicknesses.append(float(z1 - z0))

    if not slab_thicknesses:
        return None, None

    # 75th-percentile outboard wing-deck slab thickness catches 3-plate (24 LDU) wings without tripping on 2-cell strut mounts
    outboard_thickness = round(float(np.percentile(np.asarray(slab_thicknesses, dtype=np.float64), 75)), 2)
    chords_ldu = [
        float((max(iys) - min(iys) + 1) * STUD_LDU)
        for iys in outboard_col_chords.values()
        if iys
    ]
    mean_chord = float(np.mean(chords_ldu)) if chords_ldu else 60.0
    t_over_c = round(outboard_thickness / max(20.0, mean_chord), 4)
    return outboard_thickness, t_over_c


def infer_subject_domain_from_metadata(
    *,
    explicit_domain: Optional[str] = None,
    prompt: Optional[str] = None,
    bundle_dict: Optional[Dict[str, Any]] = None,
) -> str:
    if explicit_domain and explicit_domain.strip():
        return explicit_domain.strip().upper()
    if isinstance(bundle_dict, dict):
        tf = bundle_dict.get("target_fidelity")
        if isinstance(tf, dict):
            caller_spec = tf.get("caller_target_spec") or {}
            sem_roles = caller_spec.get("semantic_region_roles") or {}
            if any("AIRCRAFT" in str(v).upper() for v in sem_roles.values()):
                return "VEHICLE_AIRCRAFT"
            t_ident = str(tf.get("target_identifier") or "")
            if any(k in t_ident.lower() for k in ("biplane", "airliner", "glider", "delta_jet", "aircraft", "airplane")):
                return "VEHICLE_AIRCRAFT"
    if prompt and prompt.strip():
        from mixer_architect.contracts import ArchitectRequest
        from mixer_architect.intent_interpretation import resolve_request_interpretation

        spec = resolve_request_interpretation(
            ArchitectRequest(request_id="critique-domain", text_prompt=prompt.strip())
        )
        arch_id = (
            spec.interpretation.accepted_archetype_id
            if spec.interpretation is not None and spec.interpretation.accepted_archetype_id
            else spec.macro_template_id
        )
        if arch_id in (
            "biplane_aircraft",
            "swept_wing_airliner",
            "sailplane_glider",
            "delta_jet_aircraft",
        ):
            return "VEHICLE_AIRCRAFT"
        if spec.subject_category:
            return str(spec.subject_category).upper()
    return "GENERAL"


def extract_silhouette_and_catalog_telemetry(
    mpd_text: str,
    *,
    inventory_mode: str = "OPEN_CATALOG",
    subject_domain: Optional[str] = None,
    prompt: Optional[str] = None,
    bundle_dict: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Compute pure-Python 3D LDU geometric & catalog-expressiveness telemetry from `mpd_text`
    (`Issue #19`, `Track #19a`, `100%` browser-free).
    """
    import topo_brick as tb
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG

    eff_domain = infer_subject_domain_from_metadata(
        explicit_domain=subject_domain,
        prompt=prompt,
        bundle_dict=bundle_dict,
    )
    rec = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
    leaves = rec.leaves
    total_pieces = len(leaves)

    mold_counts: Counter[str] = Counter()
    family_counts: Dict[str, int] = {fam: 0 for fam in CANONICAL_MOLD_FAMILIES}

    for lf in leaves:
        raw_pid = lf.part_id.lower()
        if raw_pid.endswith(".dat"):
            raw_pid = raw_pid[:-4]
        norm_pid = tb.normalize_ldraw_part_id(raw_pid, COMBINED_BRICK_CATALOG)
        mold_counts[norm_pid] += 1
        fam = classify_calibrated_mold_family(norm_pid)
        family_counts[fam] = family_counts.get(fam, 0) + 1

    distinct_molds = len(mold_counts)
    entropy = 0.0
    if total_pieces > 0:
        for cnt in mold_counts.values():
            p = float(cnt) / float(total_pieces)
            if p > 0.0:
                entropy -= p * math.log2(p)

    rect_cnt = family_counts[MOLD_FAMILY_RECTANGULAR_BOX]
    slope_cnt = family_counts[MOLD_FAMILY_SCULPTED_SLOPE_CURVE_WEDGE]
    tile_cnt = family_counts[MOLD_FAMILY_SMOOTH_FINISH_TILE]
    spec_cnt = family_counts[MOLD_FAMILY_SPECIALTY_FUNCTIONAL_LANDMARK]

    denom_n = float(max(1, total_pieces))
    rect_frac = round(float(rect_cnt) / denom_n, 4) if total_pieces > 0 else 0.0
    sculpt_tile_frac = round(float(slope_cnt + tile_cnt) / denom_n, 4) if total_pieces > 0 else 0.0

    # Surface-weighted upward studded area fraction (`400 LDU^2` per stud cell)
    exposed_studs = int(tb.count_exposed_upward_studs(rec.assembly)) if getattr(rec.assembly, "placed_parts", None) else 0
    planform_cells: Set[Tuple[int, int]] = set()
    top_deck_faces: Set[Tuple[int, int, int]] = set()
    bottom_deck_faces: Set[Tuple[int, int, int]] = set()
    hull_volume_ldu3 = 0.0

    all_asm_boxes = [
        b
        for pl in getattr(rec.assembly, "placed_parts", {}).values()
        for b in getattr(pl, "world_boxes", ())
    ]
    origin_x = float(min((b.xmin for b in all_asm_boxes), default=0))
    origin_y = float(min((b.ymin for b in all_asm_boxes), default=0))

    for b in all_asm_boxes:
        hull_volume_ldu3 += float(max(0, b.xmax - b.xmin) * max(0, b.ymax - b.ymin) * max(0, b.zmax - b.zmin))
        ix0 = int(math.floor((float(b.xmin) - origin_x) / float(STUD_LDU) + 1e-6))
        ix1 = int(math.ceil((float(b.xmax) - origin_x) / float(STUD_LDU) - 1e-6))
        iy0 = int(math.floor((float(b.ymin) - origin_y) / float(STUD_LDU) + 1e-6))
        iy1 = int(math.ceil((float(b.ymax) - origin_y) / float(STUD_LDU) - 1e-6))
        for ix in range(ix0, max(ix0 + 1, ix1)):
            for iy in range(iy0, max(iy0 + 1, iy1)):
                planform_cells.add((ix, iy))
                top_deck_faces.add((ix, iy, int(b.zmax)))
                bottom_deck_faces.add((ix, iy, int(b.zmin)))

    uncovered_upward_cells = len(top_deck_faces - bottom_deck_faces)
    planform_cell_cnt = len(planform_cells)
    upward_surface_denom_cells = max(1, exposed_studs, uncovered_upward_cells, planform_cell_cnt)
    studded_area_frac = (
        round(min(1.0, float(exposed_studs) / float(upward_surface_denom_cells)), 4)
        if total_pieces > 0
        else 0.0
    )

    tris_world, _, _ = extract_mpd_world_triangles(rec.stamped_mpd_text)
    if tris_world.shape[0] > 0:
        pts_all = tris_world.reshape(-1, 3)
        bmin = np.min(pts_all, axis=0)
        bmax = np.max(pts_all, axis=0)
        dx = round(float(bmax[0] - bmin[0]), 2)
        dy = round(float(bmax[1] - bmin[1]), 2)
        dz = round(float(bmax[2] - bmin[2]), 2)
    else:
        dx = dy = dz = 0.0

    bbox_vol = max(1.0, dx * dy * dz)
    fill_ratio = round(min(1.0, hull_volume_ldu3 / bbox_vol), 4) if total_pieces > 0 else 0.0
    planform_aspect_xy = (
        round(max(dx, dy) / max(1.0, min(dx, dy)), 4) if (dx > 0.0 and dy > 0.0) else 0.0
    )
    sym_iou_3d = _compute_3d_bilateral_symmetry_iou(rec.assembly)
    exp_step_rms = _compute_experimental_height_step_rms_ldu(tris_world)

    is_open = str(inventory_mode).strip().upper() == "OPEN_CATALOG"
    blockiness_flagged = bool(
        is_open
        and total_pieces >= 12
        and (
            rect_frac > 0.85
            or (sculpt_tile_frac < 0.12 and studded_area_frac > 0.70)
        )
    )

    span_ok, span_detail, span_ratio = check_bilateral_wingspan_aspect(rec.assembly)
    wingspan_ratio: Optional[float] = None
    wing_out_thick: Optional[float] = None
    wing_t_over_c: Optional[float] = None
    if eff_domain == "VEHICLE_AIRCRAFT":
        wingspan_ratio = float(span_ratio)
        wing_out_thick, wing_t_over_c = _compute_aircraft_outboard_wing_metrics(rec.assembly)

    return {
        "inventory_mode": str(inventory_mode).strip().upper(),
        "subject_domain": eff_domain,
        "total_piece_count": total_pieces,
        "distinct_mold_count": distinct_molds,
        "shannon_mold_entropy_bits": round(entropy, 4),
        "mold_family_counts": family_counts,
        "rectangular_box_fraction": rect_frac,
        "sculpted_slope_wedge_tile_fraction": sculpt_tile_frac,
        "sculpted_nontile_slope_wedge_count": slope_cnt,
        "smooth_finish_tile_count": tile_cnt,
        "specialty_landmark_piece_count": spec_cnt,
        "exposed_upward_studs": exposed_studs,
        "planform_occupied_stud_cells": planform_cell_cnt,
        "uncovered_upward_surface_stud_cells": uncovered_upward_cells,
        "exposed_upward_studded_area_fraction": studded_area_frac,
        "open_catalog_blockiness_flagged": blockiness_flagged,
        "bounding_box_ldu": [dx, dy, dz],
        "bounding_box_fill_ratio": fill_ratio,
        "planform_aspect_ratio_xy": planform_aspect_xy,
        "bilateral_symmetry_iou_3d_xy": sym_iou_3d,
        "wingspan_to_fuselage_width": wingspan_ratio,
        "bilateral_wingspan_predicate_passed": bool(span_ok) if eff_domain == "VEHICLE_AIRCRAFT" else None,
        "bilateral_wingspan_detail": span_detail if eff_domain == "VEHICLE_AIRCRAFT" else None,
        "wing_outbound_thickness_ldu": wing_out_thick,
        "wing_thickness_to_chord": wing_t_over_c,
        "experimental_height_step_rms_ldu": exp_step_rms,
        "experimental_metrics": {
            "experimental": True,
            "experimental_height_step_rms_ldu": exp_step_rms,
        },
    }
