"""
Post-Realization Deterministic Semantic Verifier (`mixer_architect/verification/semantic_checks.py`).

Evaluates `IntentSpec.hard_predicates` directly on the **realized `AssemblyState`** (after `topo_brick`
places actual bricks and permanent support pillars!), ensuring semantic invariants such as unobstructed
gateways (`OPENING_PASSABILITY`), exact tower counts (`TOWER_PROMINENCE_COUNT`), roof closure
(`ROOF_CLOSURE`), and bridge deck continuity (`BRIDGE_DECK_CONTINUITY`) hold on the physical brick build.
"""

from __future__ import annotations

from collections import deque
from typing import Any, List, Optional, Sequence, Tuple
import numpy as np
from scipy.ndimage import label

from mixer_architect.contracts import (
    BRICK_COURSE_LDU,
    PredicateCheckResult,
    PredicateKind,
    STUD_LDU,
    SemanticPredicate,
)
from mixer_architect.dsl.csg_compiler import OpeningPassageSpec


def _rasterize_assembly_5x5x6(
    assembly: Any, pad_studs_xy: int = 2
) -> Tuple[np.ndarray, int, int, int, int, int]:
    """
    Rasterize `assembly.placed_parts` onto a `5x5x6 LDU` boolean occupancy grid padded by
    `pad_studs_xy` studs of exterior air on all 4 horizontal sides so BFS can traverse around/through openings.
    Returns `(occ, x_origin_ldu, y_origin_ldu, gx, gy, gz)`.
    """
    parts = list(assembly.placed_parts.values())
    if not parts:
        return np.zeros((8, 8, 4), dtype=bool), 0, 0, 8, 8, 4

    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)
    zmax = max(b.zmax for p in parts for b in p.world_boxes)

    pad_ldu = pad_studs_xy * STUD_LDU
    ox = (xmin // STUD_LDU) * STUD_LDU - pad_ldu
    oy = (ymin // STUD_LDU) * STUD_LDU - pad_ldu
    gx = max(8, ((xmax + pad_ldu - ox) + 4) // 5)
    gy = max(8, ((ymax + pad_ldu - oy) + 4) // 5)
    gz = max(4, (zmax + 5) // 6 + 2)

    occ = np.zeros((gx, gy, gz), dtype=bool)
    for p in parts:
        for b in p.world_boxes:
            ix0 = max(0, (b.xmin - ox) // 5)
            ix1 = min(gx, (b.xmax - ox + 4) // 5)
            iy0 = max(0, (b.ymin - oy) // 5)
            iy1 = min(gy, (b.ymax - oy + 4) // 5)
            iz0 = max(0, b.zmin // 6)
            iz1 = min(gz, (b.zmax + 5) // 6)
            if ix1 > ix0 and iy1 > iy0 and iz1 > iz0:
                occ[ix0:ix1, iy0:iy1, iz0:iz1] = True
    return occ, ox, oy, gx, gy, gz


def check_opening_passability_bfs(
    assembly: Any,
    openings: Sequence[OpeningPassageSpec],
    shift_xy_ldu: Tuple[int, int] = (0, 0),
) -> Tuple[bool, str, int]:
    """
    Verify via 3D air-prism BFS that every declared `OpeningPassageSpec` has an unobstructed
    continuous prism (`min_clear_width_ldu` × `min_clear_height_ldu`) connecting one side of the
    wall/arch to the opposite side (courtyard or rear exterior).
    """
    if not openings:
        return False, "No opening cutouts present in compiled target.", 0

    occ, ox, oy, gx, gy, gz = _rasterize_assembly_5x5x6(assembly, pad_studs_xy=2)
    sx, sy = shift_xy_ldu
    passed_count = 0
    reasons: List[str] = []

    for op in openings:
        cb = op.world_corridor_box_ldu
        bx0 = cb.xmin - sx
        bx1 = cb.xmax - sx
        by0 = cb.ymin - sy
        by1 = cb.ymax - sy
        bz0 = max(0, cb.zmin)
        req_w_vox = max(4, op.min_clear_width_ldu // 5)     # >= 20..40 LDU wide
        req_h_vox = max(6, op.min_clear_height_ldu // 6)    # >= 36..48 LDU tall
        iz0 = bz0 // 6

        if op.passage_axis == "Y":
            ix_lo = max(0, (bx0 - ox) // 5)
            ix_hi = min(gx - req_w_vox, (bx1 - ox) // 5 - req_w_vox + 1)
            iy_start = max(0, (by0 - oy) // 5 - 2)
            iy_goal = min(gy - 1, (by1 - oy + 4) // 5 + 1)
            if ix_hi < ix_lo:
                reasons.append(f"Opening {op.opening_id!r} narrower than required width.")
                continue

            # Precompute valid prism placements (ix, iy) at ground level iz0..iz0+req_h_vox
            valid_xy = np.zeros((gx, gy), dtype=bool)
            for ix in range(ix_lo, ix_hi + 1):
                for iy in range(iy_start, iy_goal + 1):
                    if not np.any(occ[ix : ix + req_w_vox, iy, iz0 : min(gz, iz0 + req_h_vox)]):
                        valid_xy[ix, iy] = True

            q: deque[Tuple[int, int]] = deque()
            vis = np.zeros((gx, gy), dtype=bool)
            for ix in range(ix_lo, ix_hi + 1):
                if valid_xy[ix, iy_start]:
                    vis[ix, iy_start] = True
                    q.append((ix, iy_start))
            reached = False
            while q:
                cx, cy = q.popleft()
                if cy >= iy_goal:
                    reached = True
                    break
                for nx_i, ny_i in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if ix_lo <= nx_i <= ix_hi and iy_start <= ny_i <= iy_goal:
                        if valid_xy[nx_i, ny_i] and not vis[nx_i, ny_i]:
                            vis[nx_i, ny_i] = True
                            q.append((nx_i, ny_i))
            if reached:
                passed_count += 1
            else:
                reasons.append(f"Opening {op.opening_id!r} blocked along Y passage corridor.")
        else:
            iy_lo = max(0, (by0 - oy) // 5)
            iy_hi = min(gy - req_w_vox, (by1 - oy) // 5 - req_w_vox + 1)
            ix_start = max(0, (bx0 - ox) // 5 - 2)
            ix_goal = min(gx - 1, (bx1 - ox + 4) // 5 + 1)
            if iy_hi < iy_lo:
                reasons.append(f"Opening {op.opening_id!r} narrower than required width.")
                continue

            valid_xy = np.zeros((gx, gy), dtype=bool)
            for ix in range(ix_start, ix_goal + 1):
                for iy in range(iy_lo, iy_hi + 1):
                    if not np.any(occ[ix, iy : iy + req_w_vox, iz0 : min(gz, iz0 + req_h_vox)]):
                        valid_xy[ix, iy] = True

            q = deque()
            vis = np.zeros((gx, gy), dtype=bool)
            for iy in range(iy_lo, iy_hi + 1):
                if valid_xy[ix_start, iy]:
                    vis[ix_start, iy] = True
                    q.append((ix_start, iy))
            reached = False
            while q:
                cx, cy = q.popleft()
                if cx >= ix_goal:
                    reached = True
                    break
                for nx_i, ny_i in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if ix_start <= nx_i <= ix_goal and iy_lo <= ny_i <= iy_hi:
                        if valid_xy[nx_i, ny_i] and not vis[nx_i, ny_i]:
                            vis[nx_i, ny_i] = True
                            q.append((nx_i, ny_i))
            if reached:
                passed_count += 1
            else:
                reasons.append(f"Opening {op.opening_id!r} blocked along X passage corridor.")

    all_ok = passed_count >= 1 and len(reasons) == 0
    return all_ok, ("; ".join(reasons) if reasons else f"{passed_count}/{len(openings)} openings clear"), passed_count


def count_realized_tower_prominences(assembly: Any) -> Tuple[int, float, float]:
    """
    Count prominent vertical tower structures rising above the perimeter/base roofline on the
    realized `20x20 LDU` stud elevation map `Z_max(x, y)`.
    Returns `(tower_count, z_ref_ldu, z_peak_ldu)`.
    """
    parts = list(assembly.placed_parts.values())
    if not parts:
        return 0, 0.0, 0.0

    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)

    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + STUD_LDU - 1) // STUD_LDU)
    ny = max(1, (ymax - oy + STUD_LDU - 1) // STUD_LDU)

    z_map = np.zeros((nx, ny), dtype=np.float64)
    for p in parts:
        for b in p.world_boxes:
            ix0 = max(0, (b.xmin - ox) // STUD_LDU)
            ix1 = min(nx, (b.xmax - ox + STUD_LDU - 1) // STUD_LDU)
            iy0 = max(0, (b.ymin - oy) // STUD_LDU)
            iy1 = min(ny, (b.ymax - oy + STUD_LDU - 1) // STUD_LDU)
            z_map[ix0:ix1, iy0:iy1] = np.maximum(z_map[ix0:ix1, iy0:iy1], float(b.zmax))

    occ_vals = z_map[z_map > 0.0]
    if occ_vals.size == 0:
        return 0, 0.0, 0.0

    z_peak = float(np.max(occ_vals))
    # Use 25th percentile of occupied columns as lower wall/span baseline so twin-tower gatehouses
    # (where towers occupy ~50% of footprint) and 4-tower forts segment cleanly above the curtain wall,
    # while flat crenellated walls (+24 LDU merlons) stay below the +44 LDU prominence threshold!
    z_ref = float(np.percentile(occ_vals, 25.0))
    prom_thresh = z_ref + 44.0  # >= ~2 brick courses above lower wall/nave baseline

    if z_peak < prom_thresh:
        # Check if the entire build is a single freestanding tall tower (aspect height >= 1.2 * width)
        occ_cols = int(np.count_nonzero(z_map > 0.0))
        if z_peak >= 4 * BRICK_COURSE_LDU and occ_cols <= 64 and max(nx, ny) <= 10:
            return 1, 0.0, z_peak
        return 0, z_ref, z_peak

    mask = z_map >= prom_thresh
    struct_8 = np.ones((3, 3), dtype=np.int32)
    labeled, n_raw = label(mask, structure=struct_8)
    valid_towers = 0
    for cid in range(1, n_raw + 1):
        area_studs = int(np.count_nonzero(labeled == cid))
        if area_studs >= 3:  # Ignore single-stud stray merlons/flags
            valid_towers += 1
    return valid_towers, z_ref, z_peak


def check_roof_closure(assembly: Any) -> Tuple[bool, float]:
    """Verify the upper roof/summit region has coherent horizontal closure without missing core slabs."""
    parts = list(assembly.placed_parts.values())
    if not parts:
        return False, 0.0
    zmax = max(b.zmax for p in parts for b in p.world_boxes)
    if zmax < 2 * BRICK_COURSE_LDU:
        return False, 0.0
    # Measure occupied top-quarter volume / cap presence
    top_band_z = max(BRICK_COURSE_LDU, int(0.70 * zmax))
    top_boxes = [b for p in parts for b in p.world_boxes if b.zmax >= top_band_z]
    if not top_boxes:
        return False, 0.0
    tx0 = min(b.xmin for b in top_boxes)
    ty0 = min(b.ymin for b in top_boxes)
    tx1 = max(b.xmax for b in top_boxes)
    ty1 = max(b.ymax for b in top_boxes)
    nx = max(1, (tx1 - tx0) // STUD_LDU)
    ny = max(1, (ty1 - ty0) // STUD_LDU)
    cov = np.zeros((nx, ny), dtype=bool)
    for b in top_boxes:
        ix0 = max(0, (b.xmin - tx0) // STUD_LDU)
        ix1 = min(nx, (b.xmax - tx0 + 19) // STUD_LDU)
        iy0 = max(0, (b.ymin - ty0) // STUD_LDU)
        iy1 = min(ny, (b.ymax - ty0 + 19) // STUD_LDU)
        cov[ix0:ix1, iy0:iy1] = True
    ratio = float(np.mean(cov))
    return ratio >= 0.45, ratio


def check_bridge_deck_continuity(assembly: Any) -> Tuple[bool, str]:
    """Verify an unbroken stud-grid path spans from xmin abutment to xmax abutment in the upper deck band."""
    parts = list(assembly.placed_parts.values())
    if not parts:
        return False, "Empty assembly"
    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)

    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + 19) // STUD_LDU)
    ny = max(1, (ymax - oy + 19) // STUD_LDU)

    z_map = np.zeros((nx, ny), dtype=np.float64)
    for p in parts:
        for b in p.world_boxes:
            if b.zmax <= 8 and (b.xmax - b.xmin) >= 240 and (b.ymax - b.ymin) >= 240:
                continue
            ix0 = max(0, (b.xmin - ox) // STUD_LDU)
            ix1 = min(nx, (b.xmax - ox + 19) // STUD_LDU)
            iy0 = max(0, (b.ymin - oy) // STUD_LDU)
            iy1 = min(ny, (b.ymax - oy + 19) // STUD_LDU)
            z_map[ix0:ix1, iy0:iy1] = np.maximum(z_map[ix0:ix1, iy0:iy1], float(b.zmax))

    occ_vals = z_map[z_map > 0.0]
    if occ_vals.size == 0:
        return False, "Empty bridge superstructure"

    # Reference deck height via median occupied column so tall suspension pylons/antennas never push
    # deck_z_lo above the continuous elevated roadway while severed spans still fail (>= 24 LDU floor).
    z_deck_ref = float(np.percentile(occ_vals, 50.0))
    deck_z_lo = max(BRICK_COURSE_LDU, int(0.45 * z_deck_ref))
    deck = np.zeros((nx, ny), dtype=bool)
    for p in parts:
        for b in p.world_boxes:
            if b.zmax >= deck_z_lo:
                ix0 = max(0, (b.xmin - ox) // STUD_LDU)
                ix1 = min(nx, (b.xmax - ox + 19) // STUD_LDU)
                iy0 = max(0, (b.ymin - oy) // STUD_LDU)
                iy1 = min(ny, (b.ymax - oy + 19) // STUD_LDU)
                deck[ix0:ix1, iy0:iy1] = True

    # BFS along X from ix == 0 to ix == nx - 1
    q: deque[Tuple[int, int]] = deque()
    vis = np.zeros((nx, ny), dtype=bool)
    for iy in range(ny):
        if deck[0, iy]:
            vis[0, iy] = True
            q.append((0, iy))
    while q:
        cx, cy = q.popleft()
        if cx == nx - 1:
            return True, f"Continuous {nx}-stud deck verified across span."
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx_i, ny_i = cx + dx, cy + dy
            if 0 <= nx_i < nx and 0 <= ny_i < ny and deck[nx_i, ny_i] and not vis[nx_i, ny_i]:
                vis[nx_i, ny_i] = True
                q.append((nx_i, ny_i))
    return False, "Bridge deck is severed across horizontal span."


def _aircraft_body_boxes(assembly: Any) -> List[Any]:
    """
    Return placed brick boxes excluding large thin `CLUTCHED_BASEPLATE` ground sheets (`zmax <= 8`
    and `>= 14x14` studs) so aircraft wingspan & empennage checks measure the aircraft itself
    under both `TABLE_FRICTION_ONLY` and `CLUTCHED_BASEPLATE`.
    """
    boxes: List[Any] = []
    for p in assembly.placed_parts.values():
        pid = str(getattr(p, "part_id", "")).lower().replace(".dat", "")
        if pid in {"3811", "3867", "4186", "3857", "91405", "6092"}:
            continue
        for b in p.world_boxes:
            if b.zmax <= 8 and (b.xmax - b.xmin) >= 280 and (b.ymax - b.ymin) >= 280:
                continue
            boxes.append(b)
    return boxes


def check_bilateral_wingspan_aspect(assembly: Any) -> Tuple[bool, str, float]:
    """
    Verify deterministic aircraft bilateral wingspan geometry (`Phase X3.3`, `AIR-06`):
      1. Elevated aircraft structure (`zmax > 16 LDU`) spans `>= 7` studs laterally (`X`) and
         `>= 7` studs longitudinally (`Y`),
      2. Central fuselage spine occupies a narrow longitudinal core (`wingspan / fuselage_width >= 2.2`),
      3. Both `-X` and `+X` wings cantilever `>= 2` studs (`>= 40 LDU`) laterally beyond the fuselage
         core with bilateral symmetry (`min_ext / max_ext >= 0.70`, area asymmetry `<= 0.35`).
    Rejects wingless fuselage tubes, single-wing broken asymmetric builds, and blocky halls/towers.
    """
    boxes = [b for b in _aircraft_body_boxes(assembly) if b.zmax > 24]
    if not boxes:
        return False, "No elevated aircraft wing/fuselage geometry above z=24 LDU.", 0.0

    xmin = min(b.xmin for b in boxes)
    ymin = min(b.ymin for b in boxes)
    xmax = max(b.xmax for b in boxes)
    ymax = max(b.ymax for b in boxes)

    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + STUD_LDU - 1) // STUD_LDU)
    ny = max(1, (ymax - oy + STUD_LDU - 1) // STUD_LDU)
    if nx < 7 or ny < 7:
        return False, f"Insufficient aircraft planform span ({nx}x{ny} studs; need >= 7x7).", round(float(nx) / float(max(1, ny)), 3)

    plan = np.zeros((nx, ny), dtype=bool)
    for b in boxes:
        ix0 = max(0, (b.xmin - ox) // STUD_LDU)
        ix1 = min(nx, (b.xmax - ox + STUD_LDU - 1) // STUD_LDU)
        iy0 = max(0, (b.ymin - oy) // STUD_LDU)
        iy1 = min(ny, (b.ymax - oy + STUD_LDU - 1) // STUD_LDU)
        plan[ix0:ix1, iy0:iy1] = True

    col_y_extents = np.zeros((nx,), dtype=np.int32)
    for ix in range(nx):
        ys = np.flatnonzero(plan[ix, :])
        if ys.size > 0:
            col_y_extents[ix] = int(ys[-1] - ys[0] + 1)

    max_y_ext = int(np.max(col_y_extents))
    if max_y_ext < 7:
        return False, f"No longitudinal fuselage spine >= 7 studs (max={max_y_ext}).", 0.0

    fus_cols = np.flatnonzero(col_y_extents >= max(5, int(0.68 * max_y_ext)))
    if fus_cols.size == 0:
        return False, "Could not isolate longitudinal fuselage core.", 0.0

    ix_fus_lo = int(fus_cols[0])
    ix_fus_hi = int(fus_cols[-1])
    fus_width_studs = ix_fus_hi - ix_fus_lo + 1
    occ_x = np.flatnonzero(np.any(plan, axis=1))
    ix_wing_lo = int(occ_x[0])
    ix_wing_hi = int(occ_x[-1])
    wingspan_studs = ix_wing_hi - ix_wing_lo + 1
    aspect = float(wingspan_studs) / float(max(1, fus_width_studs))

    left_ext = ix_fus_lo - ix_wing_lo
    right_ext = ix_wing_hi - ix_fus_hi
    min_req_ext = 3 if nx >= 11 else 2
    if aspect < 2.2:
        return (
            False,
            f"Wingspan-to-fuselage ratio {aspect:.2f} < 2.20 ({wingspan_studs} vs {fus_width_studs} studs).",
            round(aspect, 3),
        )
    if left_ext < min_req_ext or right_ext < min_req_ext:
        return (
            False,
            f"Missing bilateral wing projection (left_ext={left_ext} studs, right_ext={right_ext} studs; need >= {min_req_ext} each).",
            round(aspect, 3),
        )

    sym_ext = float(min(left_ext, right_ext)) / float(max(left_ext, right_ext))
    left_area = int(np.count_nonzero(plan[:ix_fus_lo, :]))
    right_area = int(np.count_nonzero(plan[ix_fus_hi + 1 :, :]))
    area_asym = abs(left_area - right_area) / float(max(1, max(left_area, right_area)))
    if sym_ext < 0.70 or area_asym > 0.35:
        return (
            False,
            f"Asymmetric wingspan (left_ext={left_ext}, right_ext={right_ext}, area_asym={area_asym:.2f}).",
            round(aspect, 3),
        )

    return (
        True,
        f"Verified bilateral wingspan={wingspan_studs} studs over {fus_width_studs}-stud fuselage "
        f"(aspect={aspect:.2f}, left_ext={left_ext}, right_ext={right_ext}).",
        round(aspect, 3),
    )


def check_aft_tail_empennage(assembly: Any, scale_z_applied: float = 1.0) -> Tuple[bool, str, float]:
    """
    Verify deterministic aft aircraft empennage (`Phase X3.3`, `AIR-06`):
      1. Main full-span wing band (`width >= 0.72 * wingspan`) occupies `<= 65%` of total Y length and
         leaves `>= 2` studs of tapered aft tail boom (`max_aft_width <= 0.80 * wingspan`),
      2. Aft horizontal stabilizer projects laterally beyond the central fuselage (`>= 4` studs on MINI,
         `>= 5` studs on standard+),
      3. Central aft vertical tailfin rises `>= 16..20 LDU` above the mid-aft fuselage deck saddle.
    Rejects tailless two-shelf block stacks and flat wing-only slabs.
    """
    boxes = [b for b in _aircraft_body_boxes(assembly) if b.zmax > 24]
    if not boxes:
        return False, "No elevated aircraft geometry above z=24 LDU.", 0.0

    xmin = min(b.xmin for b in boxes)
    ymin = min(b.ymin for b in boxes)
    xmax = max(b.xmax for b in boxes)
    ymax = max(b.ymax for b in boxes)

    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + STUD_LDU - 1) // STUD_LDU)
    ny = max(1, (ymax - oy + STUD_LDU - 1) // STUD_LDU)
    if nx < 7 or ny < 7:
        return False, f"Insufficient aircraft planform ({nx}x{ny} studs) for aft empennage check.", 0.0

    z_grid = np.zeros((nx, ny), dtype=np.float64)
    for b in boxes:
        ix0 = max(0, (b.xmin - ox) // STUD_LDU)
        ix1 = min(nx, (b.xmax - ox + STUD_LDU - 1) // STUD_LDU)
        iy0 = max(0, (b.ymin - oy) // STUD_LDU)
        iy1 = min(ny, (b.ymax - oy + STUD_LDU - 1) // STUD_LDU)
        z_grid[ix0:ix1, iy0:iy1] = np.maximum(z_grid[ix0:ix1, iy0:iy1], float(b.zmax))

    row_widths = np.zeros((ny,), dtype=np.int32)
    for iy in range(ny):
        xs = np.flatnonzero(z_grid[:, iy] > 0.0)
        if xs.size > 0:
            row_widths[iy] = int(xs[-1] - xs[0] + 1)

    wing_rows = np.flatnonzero(row_widths >= max(6, int(0.72 * nx)))
    if wing_rows.size == 0:
        return False, "No main wing band found across fuselage.", 0.0
    if wing_rows.size > int(0.65 * ny):
        return False, f"Main wing band spans {wing_rows.size}/{ny} Y rows (blocky shelf stack without tail boom).", 0.0

    iy_wing_hi = int(wing_rows[-1])
    aft_rows_count = (ny - 1) - iy_wing_hi
    if aft_rows_count < 2:
        return False, f"No aft tail section behind main wing band (aft_rows={aft_rows_count} < 2).", 0.0

    iy_aft_start = max(iy_wing_hi + 1, int(0.65 * ny))
    aft_widths = row_widths[iy_aft_start:]
    max_aft_width = int(np.max(aft_widths)) if aft_widths.size > 0 else 0
    if max_aft_width > int(0.80 * nx):
        return False, f"Aft section is as wide as main wing ({max_aft_width} vs {nx} studs).", 0.0
    min_stab_studs = 5 if nx >= 11 else 3
    if max_aft_width < min_stab_studs:
        return False, f"Missing aft horizontal tailplane stabilizer (max_aft_width={max_aft_width} < {min_stab_studs} studs).", 0.0

    # Measure vertical tailfin prominence along central longitudinal spine
    ix_mid = nx // 2
    spine_slice = z_grid[max(0, ix_mid - 1) : min(nx, ix_mid + 2), :]
    spine_z = np.max(spine_slice, axis=0)
    saddle_band = spine_z[max(1, int(0.35 * ny)) : max(2, int(0.80 * ny))]
    saddle_pos = saddle_band[saddle_band > 0.0]
    if saddle_pos.size == 0:
        return False, "Discontinuous central fuselage spine ahead of tail.", 0.0

    z_saddle = float(np.min(saddle_pos))
    z_tail_peak = float(np.max(spine_z[int(0.65 * ny) :]))
    fin_rise_ldu = z_tail_peak - z_saddle
    req_rise = max(14.0, 20.0 * min(1.0, float(scale_z_applied)))
    if fin_rise_ldu < req_rise:
        return (
            False,
            f"Missing aft vertical tailfin prominence (fin_rise={fin_rise_ldu:.1f} LDU < {req_rise:.1f} LDU; "
            f"z_saddle={z_saddle:.0f}, z_tail_peak={z_tail_peak:.0f}).",
            round(fin_rise_ldu, 1),
        )

    return (
        True,
        f"Verified aft empennage: tailplane={max_aft_width} studs, vertical fin rise=+{fin_rise_ldu:.1f} LDU.",
        round(fin_rise_ldu, 1),
    )


def evaluate_post_realization_predicates(
    assembly: Any,
    predicates: Sequence[SemanticPredicate],
    openings: Sequence[OpeningPassageSpec] = (),
    shift_xy_ldu: Tuple[int, int] = (0, 0),
    scale_z_applied: float = 1.0,
) -> Tuple[Tuple[PredicateCheckResult, ...], float]:
    """
    Evaluate all deterministic `SemanticPredicate`s on `assembly` and return `(results, hard_pass_fraction)`.
    """
    results: List[PredicateCheckResult] = []
    for pred in predicates:
        if pred.kind == PredicateKind.OPENING_PASSABILITY:
            ok, msg, cnt = check_opening_passability_bfs(assembly, openings, shift_xy_ldu=shift_xy_ldu)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=cnt,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.TOWER_PROMINENCE_COUNT:
            cnt, z_ref, z_pk = count_realized_tower_prominences(assembly)
            exp = pred.expected_int if pred.expected_int is not None else 1
            ok = cnt == exp
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=cnt,
                    reason=f"Measured {cnt} tower prominence(s) (expected {exp}; z_ref={z_ref:.0f}, z_peak={z_pk:.0f} LDU).",
                )
            )
        elif pred.kind == PredicateKind.ROOF_CLOSURE:
            ok, cov = check_roof_closure(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=round(cov, 3),
                    reason=f"Upper roof coverage ratio={cov:.2f}.",
                )
            )
        elif pred.kind == PredicateKind.BRIDGE_DECK_CONTINUITY:
            ok, msg = check_bridge_deck_continuity(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=1 if ok else 0,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.MIN_HEIGHT_COURSES:
            parts = list(assembly.placed_parts.values())
            zmax = max((b.zmax for p in parts for b in p.world_boxes), default=0)
            zmin = min((b.zmin for p in parts for b in p.world_boxes), default=0)
            courses = (zmax - zmin) / float(BRICK_COURSE_LDU)
            exp_c = max(2.0, float(pred.expected_int or 4) * min(1.0, float(scale_z_applied)))
            ok = courses + 0.25 >= exp_c
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=round(courses, 2),
                    reason=f"Measured height={courses:.2f} courses (required >= {exp_c:.2f}).",
                )
            )
        elif pred.kind == PredicateKind.BILATERAL_WINGSPAN_ASPECT:
            ok, msg, aspect = check_bilateral_wingspan_aspect(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=aspect,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.AFT_TAIL_EMPENNAGE:
            ok, msg, rise_ldu = check_aft_tail_empennage(assembly, scale_z_applied=scale_z_applied)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=rise_ldu,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.COURTYARD_PERIMETER_ENCLOSURE:
            ok, msg, open_cells = check_courtyard_perimeter_enclosure(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=open_cells,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.LONGITUDINAL_VEHICLE_ASPECT:
            ok, msg, ratio = check_longitudinal_vehicle_aspect(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=ratio,
                    reason=msg,
                )
            )
        elif pred.kind == PredicateKind.STRUCTURAL_FOOTPRINT_ASPECT:
            ok, msg, courses = check_structural_footprint_aspect(assembly)
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=ok,
                    verifier_source="DETERMINISTIC_GEOMETRY",
                    measured_value=courses,
                    reason=msg,
                )
            )
        else:
            # Visual/advisory predicates handled in vqa_critic
            results.append(
                PredicateCheckResult(
                    predicate_id=pred.predicate_id,
                    is_hard=pred.is_hard,
                    passed=True,
                    verifier_source="ADVISORY_VLM_VQA",
                    measured_value=1.0,
                    reason="Deferred to visual critic stage.",
                )
            )

    hard_res = [r for r in results if r.is_hard]
    frac: Optional[float] = (
        float(sum(1 for r in hard_res if r.passed)) / float(len(hard_res)) if hard_res else None
    )
    return tuple(results), frac


def check_courtyard_perimeter_enclosure(assembly: Any) -> Tuple[bool, str, int]:
    """
    Verify that a walled courtyard assembly spans >= 6x6 studs, carries perimeter walls (`Z >= 24 LDU`)
    along all 4 outer sides, and encloses an interior open/low courtyard basin (`Phase Y1`).
    """
    parts = list(assembly.placed_parts.values())
    if not parts:
        return False, "Empty assembly has no courtyard enclosure.", 0

    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)

    ox = (xmin // STUD_LDU) * STUD_LDU
    oy = (ymin // STUD_LDU) * STUD_LDU
    nx = max(1, (xmax - ox + STUD_LDU - 1) // STUD_LDU)
    ny = max(1, (ymax - oy + STUD_LDU - 1) // STUD_LDU)
    if nx < 6 or ny < 6:
        return False, f"Footprint {nx}x{ny} studs is too small for an enclosed courtyard (need >= 6x6).", 0

    z_map = np.zeros((nx, ny), dtype=np.float64)
    for p in parts:
        for b in p.world_boxes:
            ix0 = max(0, (b.xmin - ox) // STUD_LDU)
            ix1 = min(nx, (b.xmax - ox + STUD_LDU - 1) // STUD_LDU)
            iy0 = max(0, (b.ymin - oy) // STUD_LDU)
            iy1 = min(ny, (b.ymax - oy + STUD_LDU - 1) // STUD_LDU)
            z_map[ix0:ix1, iy0:iy1] = np.maximum(z_map[ix0:ix1, iy0:iy1], float(b.zmax))

    band = min(2, max(1, min(nx, ny) // 5))
    west = float(np.mean(np.max(z_map[:band, :], axis=0) >= float(BRICK_COURSE_LDU)))
    east = float(np.mean(np.max(z_map[nx - band :, :], axis=0) >= float(BRICK_COURSE_LDU)))
    south = float(np.mean(np.max(z_map[:, :band], axis=1) >= float(BRICK_COURSE_LDU)))
    north = float(np.mean(np.max(z_map[:, ny - band :], axis=1) >= float(BRICK_COURSE_LDU)))
    min_side_cov = min(west, east, south, north)
    if min_side_cov < 0.45:
        return (
            False,
            f"Incomplete perimeter enclosure (min side wall coverage={min_side_cov:.2f} < 0.45).",
            0,
        )

    interior = z_map[band : nx - band, band : ny - band]
    if interior.size == 0:
        return False, "No interior courtyard area inside perimeter.", 0
    perim_peak = float(np.max(z_map))
    open_cells = int(np.count_nonzero(interior <= min(16.0, 0.45 * perim_peak)))
    if open_cells < 4:
        return (
            False,
            f"Solid/filled interior ({open_cells} low/open courtyard stud cells < 4).",
            open_cells,
        )
    return True, f"4-sided perimeter enclosure verified ({open_cells} open interior courtyard cells).", open_cells


def check_longitudinal_vehicle_aspect(assembly: Any) -> Tuple[bool, str, float]:
    """
    Verify that a ship, locomotive, or rover hull has an elongated longitudinal planform
    (`max_xy / min_xy >= 1.35`) and `>= 1` brick course height (`Phase Y1`).
    """
    parts = list(assembly.placed_parts.values())
    if not parts:
        return False, "Empty assembly.", 0.0
    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    zmin = min(b.zmin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)
    zmax = max(b.zmax for p in parts for b in p.world_boxes)

    sx = float(xmax - xmin)
    sy = float(ymax - ymin)
    sz = float(zmax - zmin)
    major = max(sx, sy)
    minor = max(float(STUD_LDU), min(sx, sy))
    ratio = round(major / minor, 3)
    if sz < float(BRICK_COURSE_LDU):
        return False, f"Vehicle height {sz:.0f} LDU < 24 LDU.", ratio
    if ratio < 1.35:
        return False, f"Planform aspect {ratio:.2f} < 1.35 (squat box rather than elongated hull/chassis).", ratio
    return True, f"Elongated vehicle/vessel aspect={ratio:.2f} (>= 1.35).", ratio


def check_structural_footprint_aspect(assembly: Any) -> Tuple[bool, str, float]:
    """Baseline multi-course, multi-stud structural sanity predicate (`Phase Y1`)."""
    parts = list(assembly.placed_parts.values())
    if len(parts) < 4:
        return False, f"Only {len(parts)} parts placed (expected >= 4 for architectural structure).", 0.0
    xmin = min(b.xmin for p in parts for b in p.world_boxes)
    ymin = min(b.ymin for p in parts for b in p.world_boxes)
    zmin = min(b.zmin for p in parts for b in p.world_boxes)
    xmax = max(b.xmax for p in parts for b in p.world_boxes)
    ymax = max(b.ymax for p in parts for b in p.world_boxes)
    zmax = max(b.zmax for p in parts for b in p.world_boxes)

    sx = float(xmax - xmin)
    sy = float(ymax - ymin)
    courses = round(float(zmax - zmin) / float(BRICK_COURSE_LDU), 2)
    if sx < 60.0 or sy < 60.0 or courses < 1.5:
        return False, f"Structure envelope ({sx:.0f}x{sy:.0f} LDU, {courses:.2f} courses) below minimum.", courses
    return True, f"Structure envelope {sx:.0f}x{sy:.0f} LDU, {courses:.2f} courses.", courses
