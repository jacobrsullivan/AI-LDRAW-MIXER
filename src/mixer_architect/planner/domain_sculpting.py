"""
Open-Catalog Multi-Domain Post-Realization Slope, Curve & Smooth-Tile Resurfacing Planner
(`src/mixer_architect/planner/domain_sculpting.py`, `F-04` / `F-05` / `F-06`).

Operates strictly when `cand_ledger.mode == "OPEN_CATALOG"` on non-aircraft procedural builds
(automobiles, rovers, trains, ships, robots/mechs/droids, furniture, tabletop objects, and
pitched-roof / barrel-vault / domed buildings), leaving all finite-kit realizations and all
frozen `kernel_contract_v541` golden fixtures 100% untouched.

Every atomic swap enforces:
  - Zero 3D hull collision,
  - Single table-excluded mechanical clutch component (`clutch_component_count == 1`),
  - Minimum mated port count (`>= 1..4`),
  - Full post-pass `-Z` monotone insertion, prefix static equilibrium, and `<= 0.5 LDU`
    official `.dat` joint seating (`verify_delivered_mpd_dat_and_joints`).
"""

from __future__ import annotations

from dataclasses import replace as _dc_replace
import math
from typing import Any, Optional, Sequence, Set, Tuple

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.perception.chromatic_refiner import canonicalize_monotone_assembly_and_trace
from mixer_architect.planner.aircraft_sculpting import (
    _SLOPE_24_RECTS_LDU,
    _all_smooth_tile_decompositions,
    _find_mold_pose_on_footprint,
    _find_plain_plate_for_rect,
    _get_top_unmated_plain_parts,
    _tile_rect_with_slopes_16,
    _try_atomic_swap,
)
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    get_calibrated_open_catalog_part_ids,
    get_quarantined_mold_ids,
    verify_delivered_mpd_dat_and_joints,
)

_WHEELED_VEHICLE_ROLES: Set[str] = {
    "VEHICLE_ROVER",
    "VEHICLE_AUTOMOBILE",
    "VEHICLE_TRUCK",
    "VEHICLE_BUS",
}

_VEHICLE_ROLES: Set[str] = _WHEELED_VEHICLE_ROLES | {
    "VEHICLE_TRAIN",
    "WATERCRAFT_HULL",
    "MAST_TOWER",
    "WATERCRAFT_CATAMARAN",
}

_ROBOT_ROLES: Set[str] = {
    "MECH_LOWER",
    "MECH_UPPER",
    "ROBOT_HUMANOID",
    "ROBOT_DROID",
    "ROBOT_QUADRUPED",
}

_FURNITURE_ROLES: Set[str] = {
    "FURNITURE_CHAIR",
    "FURNITURE_TABLE",
    "FURNITURE_BOOKSHELF",
    "FURNITURE_SOFA",
    "FURNITURE_BED",
}

_OBJECT_ROLES: Set[str] = {
    "OBJECT_TEAPOT",
    "OBJECT_CHEST",
    "OBJECT_CLOCK",
    "OBJECT_PIANO",
    "OBJECT_LAMP",
}

_SCULPTED_BUILDING_ROLES: Set[str] = {
    "COTTAGE_WALLS",
    "GABLE_ROOF",
    "OBSERVATORY_ROTUNDA",
    "MULTI_WING_BUILDING",
    "BUILDING_HANGAR",
    "INDUSTRIAL_HANGAR",
    "INDUSTRIAL_FACTORY",
}

_ALL_DOMAIN_SCULPT_ROLES: Set[str] = (
    _VEHICLE_ROLES | _ROBOT_ROLES | _FURNITURE_ROLES | _OBJECT_ROLES | _SCULPTED_BUILDING_ROLES
)


def _compute_domain_low_dir(
    bbox: Tuple[int, int, int, int, int, int],
    *,
    bounds_all: Tuple[int, int, int, int, int, int],
    role_set: Set[str],
) -> Tuple[float, float]:
    """Choose the outward/downhill slope orientation `(dx, dy)` for `bbox` based on domain anatomy."""
    x0, y0, z0, x1, y1, _z1 = bbox
    xmin_a, ymin_a, _zmin_a, xmax_a, ymax_a, _zmax_a = bounds_all
    x_mid = 0.5 * float(xmin_a + xmax_a)
    y_mid = 0.5 * float(ymin_a + ymax_a)
    cx = 0.5 * float(x0 + x1)
    cy = 0.5 * float(y0 + y1)

    if role_set & {"OBSERVATORY_ROTUNDA", "ROBOT_DROID", "ROBOT_QUADRUPED", "OBJECT_LAMP"}:
        vx = cx - x_mid
        vy = cy - y_mid
        mag = math.hypot(vx, vy)
        if mag > 5.0:
            return (vx / mag, vy / mag)
        return (0.0, -1.0)

    if "OBJECT_TEAPOT" in role_set:
        if cx < x_mid - 30.0:
            return (-1.0, 0.0)
        if cx > x_mid + 30.0:
            return (1.0, 0.0)
        vx, vy = cx - x_mid, cy - y_mid
        mag = math.hypot(vx, vy)
        return (vx / mag, vy / mag) if mag > 5.0 else (0.0, -1.0)

    if "OBJECT_PIANO" in role_set:
        return (-1.0, 0.0)

    if role_set & {"BUILDING_HANGAR", "INDUSTRIAL_HANGAR", "OBJECT_CLOCK"}:
        return (-1.0, 0.0) if cx <= x_mid else (1.0, 0.0)

    if "MULTI_WING_BUILDING" in role_set:
        if cx < xmin_a + 100 or cx > xmax_a - 100:
            return (0.0, -1.0) if cy <= y_mid else (0.0, 1.0)
        return (-1.0, 0.0) if cx <= x_mid else (1.0, 0.0)

    if role_set & {"GABLE_ROOF", "COTTAGE_WALLS", "OBJECT_CHEST"}:
        return (0.0, -1.0) if cy <= y_mid else (0.0, 1.0)

    if role_set & _ROBOT_ROLES:
        if z0 <= 24:
            return (0.0, -1.0)
        if cx < x_mid - 40.0:
            return (-1.0, -0.35)
        if cx > x_mid + 40.0:
            return (1.0, -0.35)
        return (0.0, -1.0) if cy <= y_mid + 10.0 else (0.0, 1.0)

    if role_set & _VEHICLE_ROLES:
        if z0 == 0 and (cx < x_mid - 30.0 or cx > x_mid + 30.0):
            return (0.0, -1.0) if cy <= y_mid else (0.0, 1.0)
        return (0.0, -1.0) if cy <= y_mid + 20.0 else (0.0, 1.0)

    # Furniture (chair crest, sofa armrests/pillows, bed pillows)
    if "FURNITURE_SOFA" in role_set and (cx < xmin_a + 50 or cx > xmax_a - 50):
        return (-1.0, 0.0) if cx <= x_mid else (1.0, 0.0)
    return (0.0, -1.0)


def _should_slope_vs_smooth_tile(
    bbox: Tuple[int, int, int, int, int, int],
    *,
    bounds_all: Tuple[int, int, int, int, int, int],
    role_set: Set[str],
) -> bool:
    """
    Decide whether an exposed top brick/plate should receive a 3D slope/curve (`True`)
    versus a flat smooth studless tile (`False`).
    """
    x0, y0, z0, x1, y1, z1 = bbox
    xmin_a, ymin_a, _zmin_a, xmax_a, ymax_a, zmax_a = bounds_all
    cx = 0.5 * float(x0 + x1)
    cy = 0.5 * float(y0 + y1)
    y_span = max(20.0, float(ymax_a - ymin_a))

    if role_set & _FURNITURE_ROLES:
        # Keep tabletops, seat cushions, shelves, and mattresses flat & smooth-tiled;
        # slope only chair top crests, sofa outer armrests, and bed pillow bolsters!
        if "FURNITURE_TABLE" in role_set or "FURNITURE_BOOKSHELF" in role_set:
            return False
        if "FURNITURE_CHAIR" in role_set:
            return z1 >= zmax_a - 16 or ((cx < xmin_a + 45 or cx > xmax_a - 45) and z0 >= 64)
        if "FURNITURE_SOFA" in role_set:
            return (cx < xmin_a + 45 or cx > xmax_a - 45) and z0 >= 40
        if "FURNITURE_BED" in role_set:
            return (y1 - y0) <= 40 and cy >= ymin_a + 0.65 * y_span and z1 <= 72
        return False

    if role_set & _SCULPTED_BUILDING_ROLES:
        # Smooth-tile concentric circular rotunda dome rings instead of 1D jagged radial notches
        if "OBSERVATORY_ROTUNDA" in role_set:
            return z0 >= 72 and cy <= ymin_a + 80
        # Only sculpt roof, pediment, and barrel-vault courses (`z0 >= 64 LDU`),
        # leaving lower masonry curtain thresholds crisp and preserving 2x2 chimney caps.
        if z0 < 64:
            return False
        if (x1 - x0) <= 40 and (y1 - y0) <= 40 and z1 >= zmax_a - 8:
            return False
        return True

    if "OBJECT_PIANO" in role_set:
        # Keep the front ivory keyboard ledge flat & tiled; slope the raised lid!
        return z0 >= 72 and cy >= ymin_a + 40

    if role_set & {"OBJECT_TEAPOT", "OBJECT_CHEST", "OBJECT_CLOCK", "OBJECT_LAMP"}:
        return z0 >= 24

    if role_set & _ROBOT_ROLES:
        # Slope toes, chestplate, shoulder pauldrons, and head crests; smooth-tile flat forearm cannons
        if (y1 - y0) >= 100 and (x1 - x0) <= 40:
            return False
        return True

    if role_set & _VEHICLE_ROLES:
        # Smooth-tile horizontal truck beds, bus/train/car center roofs, rover solar arrays, and rear spoilers;
        # slope hoods, windscreens, cowcatchers, prows, fastbacks, and wheel fenders!
        if role_set & {"WATERCRAFT_HULL", "MAST_TOWER"}:
            if (x1 - x0) <= 40 and (y1 - y0) <= 40 and z1 >= zmax_a - 8:
                return False
            if z0 >= 48 and cy > ymin_a + 100 and z1 < zmax_a - 16:
                return False
        if "VEHICLE_ROVER" in role_set and cy > ymin_a + 0.55 * y_span and z0 >= 40:
            return False
        if "VEHICLE_AUTOMOBILE" in role_set and cy > ymin_a + 0.82 * y_span and z0 >= 56:
            return False
        if "VEHICLE_BUS" in role_set and cy > ymin_a + 40 and z0 >= 88:
            return False
        if "VEHICLE_TRUCK" in role_set and cy > ymin_a + 0.58 * y_span and z0 >= 40:
            return False
        return True

    return False


def _overlaps_protected_landmark_mount(
    bbox: Tuple[int, int, int, int, int, int],
    protected_mount_boxes: Sequence[Tuple[int, int, int, int, int, int]],
) -> bool:
    """Return True if resurfaced top face `z1` of `bbox` sits inside any landmark slot's anchor zone."""
    if not protected_mount_boxes:
        return False
    x0, y0, _z0, x1, y1, z1 = bbox
    for ax0, ay0, az0, ax1, ay1, az1 in protected_mount_boxes:
        if z1 >= az0 and z1 <= az1 and x0 < ax1 and x1 > ax0 and y0 < ay1 and y1 > ay0:
            return True
    return False


def _attach_lateral_round_wheels_on_bogies(
    assembly: Any,
    *,
    allowed_molds: Set[str],
    role_set: Set[str],
) -> Any:
    """
    Upgrade grounded rectangular wheel-bogie columns (`z in [0, 24]`) on wheeled automobiles,
    trucks, buses, and rovers by inserting outward-facing SNOT bricks (`11211`) and mounting
    vertical circular black tires (`3941` / `4032a`, `color 0`) + light-bluish-grey circular
    hubcaps (`14769`, `color 71`) at `0.0 LDU` official `.dat` joint seating.
    """
    if not (role_set & _WHEELED_VEHICLE_ROLES):
        return assembly
    if "11211" not in allowed_molds or "14769" not in allowed_molds:
        return assembly
    if "3941" not in allowed_molds and "4032a" not in allowed_molds:
        return assembly

    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame, relative_transform
    from topo_brick.interface.port_manifold import PortPolarity, are_connectors_compatible

    work_asm = assembly
    all_boxes = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    if not all_boxes:
        return work_asm
    # Ignore any wide clutching baseplate (`zmax <= 8` and span >= 280) when locating outer bogie X faces
    body_boxes = [
        b
        for b in all_boxes
        if not (int(b.zmax) <= 8 and (int(b.xmax) - int(b.xmin)) >= 280 and (int(b.ymax) - int(b.ymin)) >= 280)
    ] or all_boxes
    # Detect grounded course (`z in [0, 24]`, or `[8, 32]` on a 8-LDU baseplate)
    z0_ground = 8 if (min(int(b.zmin) for b in body_boxes) >= 8 or any(int(b.zmax) == 8 and (int(b.xmax) - int(b.xmin)) >= 200 for b in all_boxes)) else 0
    z1_ground = z0_ground + 24

    ground_boxes = [b for b in body_boxes if int(b.zmin) >= z0_ground and int(b.zmax) <= z1_ground]
    if not ground_boxes:
        return work_asm
    xmin_g = (min(int(b.xmin) for b in ground_boxes) // 20) * 20
    xmax_g = ((max(int(b.xmax) for b in ground_boxes) + 19) // 20) * 20
    ymin_a = min(int(b.ymin) for b in body_boxes)
    ymax_a = max(int(b.ymax) for b in body_boxes)
    base_dx = max(int(b.xmax) for b in body_boxes) - min(int(b.xmin) for b in body_boxes)
    base_dy = ymax_a - ymin_a
    if (xmax_g - xmin_g) < 120:
        return work_asm
    xmin_a, xmax_a = xmin_g, xmax_g

    # Map every occupied 20x20x8 sub-cell in `[z0_ground, z1_ground]` along outer left/right 2..3-stud bogie strips
    prim_11211 = tb.get_brick_primitive("11211")
    prim_3003 = tb.get_brick_primitive("3003")
    prim_3004 = tb.get_brick_primitive("3004")
    # Preserve >= 1.36 elongated planform aspect when choosing deep-dish 3941 (+64 LDU total width) vs low-profile 4032a (+32 LDU)
    allow_deep_tire = (float(base_dy) / float(base_dx + 64)) >= 1.36 and "VEHICLE_AUTOMOBILE" not in role_set
    tire_pref = ("3941", "4032a") if allow_deep_tire else ("4032a",)
    tire_molds = tuple(m for m in tire_pref if m in allowed_molds)
    if not tire_molds:
        return work_asm

    def _find_bogie_y_runs(cur_asm: Any, side: int) -> list[Tuple[int, int]]:
        outer_col_x0 = xmin_a if side == -1 else (xmax_a - 20)
        plate_layers_by_y: dict[int, set[int]] = {}
        for pl in cur_asm.placed_parts.values():
            if len(pl.world_boxes) != 1:
                continue
            cb = pl.world_boxes[0]
            bx0, by0, bz0, bx1, by1, bz1 = int(cb.xmin), int(cb.ymin), int(cb.zmin), int(cb.xmax), int(cb.ymax), int(cb.zmax)
            if bz0 < z0_ground or bz1 > z1_ground:
                continue
            if bx0 <= outer_col_x0 and bx1 >= outer_col_x0 + 20:
                for py in range(by0, by1, 20):
                    for pz in range(bz0, bz1, 8):
                        plate_layers_by_y.setdefault(py, set()).add(pz)
        full_ys = sorted(py for py, zs in plate_layers_by_y.items() if len(zs) == 3)
        if not full_ys:
            return []
        runs: list[Tuple[int, int]] = []
        r_start = full_ys[0]
        r_prev = full_ys[0]
        for py in full_ys[1:]:
            if py == r_prev + 20:
                r_prev = py
            else:
                runs.append((r_start, r_prev + 20))
                r_start = py
                r_prev = py
        runs.append((r_start, r_prev + 20))
        return runs

    def _try_mount_single_bogie(cur_asm: Any, side: int, yr0: int, yr1: int) -> Optional[Any]:
        outer_col_x0 = xmin_a if side == -1 else (xmax_a - 20)
        dy = yr1 - yr0
        if dy < 40 or dy > 80:
            return None
        for y_unused in (0,):
            _ = y_unused
            # Detect whether this grounded bogie pod spans 60 LDU (`3` studs) or 40 LDU (`2` studs) along X
            bogie_iids: Set[int] = set()
            valid_partition = False
            subcells: dict[Tuple[int, int], set[int]] = {}
            sample_cid = 0
            for strip_w in (60, 40):
                if strip_w * 2 >= (xmax_a - xmin_a):
                    continue
                strip_x0 = xmin_a if side == -1 else (xmax_a - strip_w)
                strip_x1 = strip_x0 + strip_w
                cand_iids: Set[int] = set()
                cand_ok = True
                cand_cells: dict[Tuple[int, int], set[int]] = {}
                cand_cid = 0
                for cur_iid, cur_pl in cur_asm.placed_parts.items():
                    if len(cur_pl.world_boxes) != 1:
                        continue
                    cb = cur_pl.world_boxes[0]
                    bx0, by0, bz0, bx1, by1, bz1 = (
                        int(cb.xmin),
                        int(cb.ymin),
                        int(cb.zmin),
                        int(cb.xmax),
                        int(cb.ymax),
                        int(cb.zmax),
                    )
                    overlaps = (
                        bx0 < strip_x1
                        and bx1 > strip_x0
                        and by0 < yr1
                        and by1 > yr0
                        and bz0 < z1_ground
                        and bz1 > z0_ground
                    )
                    if not overlaps:
                        continue
                    if bx0 < strip_x0 or bx1 > strip_x1 or by0 < yr0 or by1 > yr1 or bz0 < z0_ground or bz1 > z1_ground:
                        cand_ok = False
                        break
                    cand_iids.add(int(cur_iid))
                    cand_cid = int(cur_pl.color_id)
                    for px in range(bx0, bx1, 20):
                        for py in range(by0, by1, 20):
                            for pz in range(bz0, bz1, 8):
                                cand_cells.setdefault((px, py), set()).add(pz)
                expected_cells = (strip_w // 20) * (dy // 20)
                if (
                    cand_ok
                    and cand_iids
                    and len(cand_cells) == expected_cells
                    and all(len(zs) == 3 for zs in cand_cells.values())
                ):
                    bogie_iids = cand_iids
                    subcells = cand_cells
                    sample_cid = cand_cid
                    valid_partition = True
                    break

            if not valid_partition:
                continue

            y_mid_body = 0.5 * float(ymin_a + ymax_a)
            pref_wy0 = yr0 if (0.5 * float(yr0 + yr1)) <= y_mid_body else (yr1 - 40)
            cand_wy0s: list[int] = [pref_wy0] + [y for y in range(yr0, yr1 - 20, 20) if y != pref_wy0]
            mounted_asm = None
            for wy0 in cand_wy0s:
                if (outer_col_x0, wy0) not in subcells or (outer_col_x0, wy0 + 20) not in subcells:
                    continue

                # Solve exact pose of SNOT `11211` on `[outer_col_x0, outer_col_x0+20] x [wy0, wy0+40] x [z0_ground, z1_ground]`
                snot_pose = None
                for yaw in tb.C4_Z_ROT_IDS:
                    for px in range(outer_col_x0 - 20, outer_col_x0 + 41, 10):
                        for py in range(wy0 - 20, wy0 + 41, 10):
                            pf = LDUFrame(int(yaw), (px, py, z0_ground))
                            wb = prim_11211.hull_boxes[0].transform(pf)
                            if (wb.xmin, wb.ymin, wb.zmin, wb.xmax, wb.ymax, wb.zmax) == (
                                outer_col_x0,
                                wy0,
                                z0_ground,
                                outer_col_x0 + 20,
                                wy0 + 40,
                                z1_ground,
                            ):
                                side_ps = [pt for pt in prim_11211.ports if pt.local_frame.z_axis != (0, 0, 1)]
                                if side_ps and pf.compose(side_ps[0].local_frame).z_axis == (side, 0, 0):
                                    snot_pose = pf
                                    break
                        if snot_pose is not None:
                            break
                    if snot_pose is not None:
                        break
                if snot_pose is None:
                    continue

                is_gr = z0_ground <= 0
                swapped = None
                for prefer_x_bridge in (True, False):
                    fill_specs: list[Tuple[str, Any, bool, int, int]] = [("11211", snot_pose, is_gr, 72, 1)]
                    covered_xy: Set[Tuple[int, int]] = {(outer_col_x0, wy0), (outer_col_x0, wy0 + 20)}
                    rem_xy = sorted(cell for cell in subcells if cell not in covered_xy)
                    valid_fill = True
                    for cx0, cy0 in rem_xy:
                        if (cx0, cy0) in covered_xy:
                            continue
                        block_2x2 = (
                            (cx0, cy0),
                            (cx0 + 20, cy0),
                            (cx0, cy0 + 20),
                            (cx0 + 20, cy0 + 20),
                        )
                        if "3003" in allowed_molds and all(
                            cell in subcells and cell not in covered_xy for cell in block_2x2
                        ):
                            placed_3003 = False
                            for px in range(cx0, cx0 + 41, 10):
                                for py in range(cy0, cy0 + 41, 10):
                                    pf2 = LDUFrame(0, (px, py, z0_ground))
                                    wb2 = prim_3003.hull_boxes[0].transform(pf2)
                                    if (wb2.xmin, wb2.ymin, wb2.xmax, wb2.ymax) == (cx0, cy0, cx0 + 40, cy0 + 40):
                                        fill_specs.append(("3003", pf2, is_gr, sample_cid, 1))
                                        covered_xy.update(block_2x2)
                                        placed_3003 = True
                                        break
                                if placed_3003:
                                    break
                            if placed_3003:
                                continue
                        can_y = (cx0, cy0 + 20) in subcells and (cx0, cy0 + 20) not in covered_xy and "3004" in allowed_molds
                        can_x = (cx0 + 20, cy0) in subcells and (cx0 + 20, cy0) not in covered_xy and "3004" in allowed_molds
                        modes = ("X", "Y") if prefer_x_bridge else ("Y", "X")
                        for m_dir in modes:
                            if m_dir == "Y" and can_y and (cx0, cy0) not in covered_xy:
                                fill_specs.append(("3004", LDUFrame(0, (cx0 + 10, cy0 + 10, z0_ground)), is_gr, sample_cid, 1))
                                covered_xy.add((cx0, cy0))
                                covered_xy.add((cx0, cy0 + 20))
                                break
                            if m_dir == "X" and can_x and (cx0, cy0) not in covered_xy:
                                for yw in tb.C4_Z_ROT_IDS:
                                    placed_x = False
                                    for px in range(cx0, cx0 + 41, 10):
                                        pf3 = LDUFrame(int(yw), (px, cy0 + 10, z0_ground))
                                        wb3 = prim_3004.hull_boxes[0].transform(pf3)
                                        if (wb3.xmin, wb3.ymin, wb3.xmax, wb3.ymax) == (cx0, cy0, cx0 + 40, cy0 + 20):
                                            fill_specs.append(("3004", pf3, is_gr, sample_cid, 1))
                                            covered_xy.add((cx0, cy0))
                                            covered_xy.add((cx0 + 20, cy0))
                                            placed_x = True
                                            break
                                    if placed_x:
                                        break
                                if (cx0, cy0) in covered_xy:
                                    break
                        if (cx0, cy0) not in covered_xy:
                            if "3005" not in allowed_molds:
                                valid_fill = False
                                break
                            fill_specs.append(("3005", LDUFrame(0, (cx0 + 10, cy0 + 10, z0_ground)), is_gr, sample_cid, 1))
                            covered_xy.add((cx0, cy0))
                    if not valid_fill:
                        continue
                    swapped = _try_atomic_swap(cur_asm, bogie_iids, fill_specs)
                    if swapped is None and "3023" in allowed_molds:
                        # Cross-tie parallel `8-LDU` plates at `z = z1_ground..z1_ground + 8` across `outer_col_x0` and `inner_col_x0`
                        tie_x0 = outer_col_x0 if side == -1 else (outer_col_x0 - 20)
                        tie_x1 = tie_x0 + 40
                        plain_plates_8 = {
                            "3024",
                            "3023",
                            "3623",
                            "3710",
                            "3666",
                            "3460",
                            "3022",
                            "3021",
                            "3020",
                            "3795",
                            "15573",
                            "3794b",
                            "3070b",
                            "3069b",
                            "63864",
                            "2431",
                        }
                        ext_y0, ext_y1 = wy0, wy0 + 40
                        for p_iid, p_pl in cur_asm.placed_parts.items():
                            if int(p_iid) in bogie_iids or len(p_pl.world_boxes) != 1 or p_pl.part_id not in plain_plates_8:
                                continue
                            pb = p_pl.world_boxes[0]
                            if (
                                int(pb.zmin) == z1_ground
                                and int(pb.zmax) == z1_ground + 8
                                and int(pb.xmin) < outer_col_x0 + 20
                                and int(pb.xmax) > outer_col_x0
                                and int(pb.ymin) < wy0 + 40
                                and int(pb.ymax) > wy0
                            ):
                                ext_y0 = min(ext_y0, int(pb.ymin))
                                ext_y1 = max(ext_y1, int(pb.ymax))
                        cand_tie_rects = [
                            (tie_x0, wy0, tie_x1, wy0 + 40, ((tie_x0, wy0), (tie_x0 + 20, wy0), (tie_x0, wy0 + 20), (tie_x0 + 20, wy0 + 20))),
                            (tie_x0, wy0, tie_x1, wy0 + 20, ((tie_x0, wy0), (tie_x0 + 20, wy0))),
                            (tie_x0, wy0 + 20, tie_x1, wy0 + 40, ((tie_x0, wy0 + 20), (tie_x0 + 20, wy0 + 20))),
                        ]
                        for tx0_c, ty0_c, tx1_c, ty1_c, tie_cells in cand_tie_rects:
                            ov_plate_iids: Set[int] = set()
                            plate_cells: dict[Tuple[int, int], int] = {}
                            plates_clean = True
                            for p_iid, p_pl in cur_asm.placed_parts.items():
                                if int(p_iid) in bogie_iids or len(p_pl.world_boxes) != 1:
                                    continue
                                pb = p_pl.world_boxes[0]
                                px0, py0, pz0, px1, py1, pz1 = (
                                    int(pb.xmin),
                                    int(pb.ymin),
                                    int(pb.zmin),
                                    int(pb.xmax),
                                    int(pb.ymax),
                                    int(pb.zmax),
                                )
                                if pz0 < z1_ground + 8 and pz1 > z1_ground and px0 < tx1_c and px1 > tx0_c and py0 < ext_y1 and py1 > ext_y0:
                                    if p_pl.part_id not in plain_plates_8 or pz0 != z1_ground or pz1 != z1_ground + 8:
                                        if py0 < ty1_c and py1 > ty0_c:
                                            plates_clean = False
                                            break
                                        continue
                                    ov_plate_iids.add(int(p_iid))
                                    for cx_p in range(px0, px1, 20):
                                        for cy_p in range(py0, py1, 20):
                                            plate_cells[(cx_p, cy_p)] = int(p_pl.color_id)
                            if not (plates_clean and ov_plate_iids and all(tc in plate_cells for tc in tie_cells)):
                                continue
                            tie_cid = plate_cells[tie_cells[0]]
                            tie_spec = _find_plain_plate_for_rect(
                                tx0_c, ty0_c, z1_ground, tx1_c, ty1_c, color_id=tie_cid, allowed_molds=allowed_molds
                            )
                            if tie_spec is None:
                                continue
                            p_specs = [tie_spec]
                            cov_p: Set[Tuple[int, int]] = set(tie_cells)
                            ok_p = True
                            for pcx, pcy in sorted(plate_cells.keys(), key=lambda c: (c[1], c[0])):
                                if (pcx, pcy) in cov_p:
                                    continue
                                pcid = plate_cells[(pcx, pcy)]
                                placed_rect = False
                                for rdx, rdy in ((40, 80), (80, 40), (60, 20), (40, 60), (40, 40), (40, 20), (20, 80), (20, 60), (20, 40), (20, 20)):
                                    sub_cs = [
                                        (pcx + ox, pcy + oy)
                                        for ox in range(0, rdx, 20)
                                        for oy in range(0, rdy, 20)
                                    ]
                                    if all(sc in plate_cells and sc not in cov_p for sc in sub_cs):
                                        sp_r = _find_plain_plate_for_rect(
                                            pcx, pcy, z1_ground, pcx + rdx, pcy + rdy, color_id=pcid, allowed_molds=allowed_molds
                                        )
                                        if sp_r is not None:
                                            p_specs.append(sp_r)
                                            cov_p.update(sub_cs)
                                            placed_rect = True
                                            break
                                if not placed_rect:
                                    ok_p = False
                                    break
                            if ok_p:
                                sw_remove = set(bogie_iids) | set(ov_plate_iids)
                                sw_add = list(fill_specs) + list(p_specs)
                                swapped = _try_atomic_swap(cur_asm, sw_remove, sw_add)
                                if swapped is None:
                                    # Evict any half-stud-offset cap tile (`ymin % 20 != 0` or `xmin % 20 != 0`) seated on a replaced jumper plate
                                    half_iids: Set[int] = set()
                                    half_cid = tie_cid
                                    for h_iid, h_pl in cur_asm.placed_parts.items():
                                        if int(h_iid) in sw_remove or len(h_pl.world_boxes) != 1:
                                            continue
                                        hb = h_pl.world_boxes[0]
                                        if (
                                            int(hb.zmin) == z1_ground + 8
                                            and int(hb.zmax) <= z1_ground + 16
                                            and int(hb.xmin) < tx1_c
                                            and int(hb.xmax) > tx0_c
                                            and int(hb.ymin) < ext_y1
                                            and int(hb.ymax) > ext_y0
                                            and (int(hb.xmin) % 20 != 0 or int(hb.ymin) % 20 != 0)
                                        ):
                                            half_iids.add(int(h_iid))
                                            half_cid = int(h_pl.color_id)
                                    if half_iids:
                                        extra_tile: list[Tuple[str, Any, bool, int, int]] = []
                                        if "3070b" in allowed_molds and (outer_col_x0, wy0 - 20) in plate_cells:
                                            tp = _find_mold_pose_on_footprint(
                                                "3070b", outer_col_x0, wy0 - 20, z1_ground + 8, outer_col_x0 + 20, wy0
                                            )
                                            if tp is not None:
                                                extra_tile.append(("3070b", tp, False, half_cid, 1))
                                        swapped = _try_atomic_swap(cur_asm, sw_remove | half_iids, sw_add + extra_tile)
                                        if swapped is None and extra_tile:
                                            swapped = _try_atomic_swap(cur_asm, sw_remove | half_iids, sw_add)
                                if swapped is not None:
                                    break
                    if swapped is not None:
                        break
                if swapped is None:
                    continue

                # Clear any outward side-stud SNOT brick (`4070`/`87087`/`11211`/`30414`) inside the wheel arch (`z in [z1_ground, z1_ground+24]`)
                for f_iid, f_pl in list(swapped.placed_parts.items()):
                    if f_pl.part_id not in {"4070", "87087", "11211", "30414"}:
                        continue
                    fb_min_x = min(int(b.xmin) for b in f_pl.world_boxes)
                    fb_max_x = max(int(b.xmax) for b in f_pl.world_boxes)
                    fb_min_y = min(int(b.ymin) for b in f_pl.world_boxes)
                    fb_max_y = max(int(b.ymax) for b in f_pl.world_boxes)
                    fb_min_z = min(int(b.zmin) for b in f_pl.world_boxes)
                    fb_max_z = max(int(b.zmax) for b in f_pl.world_boxes)
                    if not (
                        fb_min_y < wy0 + 40
                        and fb_max_y > wy0
                        and fb_min_z >= z1_ground
                        and fb_max_z <= z1_ground + 32
                        and fb_min_x <= outer_col_x0 + 4
                        and fb_max_x >= outer_col_x0 + 16
                    ):
                        continue
                    dy_f = fb_max_y - fb_min_y
                    dz_f = fb_max_z - fb_min_z
                    rep_pid = "3005" if dy_f == 20 else ("3004" if dy_f == 40 else ("3010" if dy_f == 80 else None))
                    if rep_pid is not None and dz_f == 24 and rep_pid in allowed_molds:
                        rep_pose = _find_mold_pose_on_footprint(
                            rep_pid, outer_col_x0, fb_min_y, fb_min_z, outer_col_x0 + 20, fb_max_y
                        )
                        if rep_pose is not None:
                            cleared = _try_atomic_swap(
                                swapped,
                                {int(f_iid)},
                                [(rep_pid, rep_pose, False, int(f_pl.color_id), 1)],
                            )
                            if cleared is not None:
                                swapped = cleared

                # Mount circular black tire (`3941` or `4032a`, color 0) + light-grey circular hubcap (`14769`, color 71)
                for tire_pid in tire_molds:
                    trial_w = swapped.clone_cold_rebuild()
                    ok_pair = True
                    for w_pid, w_col in ((tire_pid, 0), ("14769", 71)):
                        fr = trial_w.get_active_frontier()
                        sps = [
                            ep
                            for ep in fr.ports
                            if ep.polarity == PortPolarity.STUD
                            and ep.world_frame.z_axis == (side, 0, 0)
                            and wy0 <= ep.world_frame.pos[1] <= wy0 + 40
                        ]
                        prim_w = tb.get_brick_primitive(w_pid)
                        placed_wheel_layer = False
                        for ep in sps:
                            for ps in prim_w.ports:
                                if not are_connectors_compatible(
                                    ep.connector_type, ep.polarity, ps.connector_type, ps.polarity
                                ):
                                    continue
                                inv_ls = relative_transform(ps.local_frame, LDUFrame(0, (0, 0, 0)))
                                for yw in tb.C4_Z_ROT_IDS:
                                    pw = ep.world_frame.compose(LDUFrame(int(yw), (0, 0, 0))).compose(inv_ls)
                                    wbs = tuple(b.transform(pw) for b in prim_w.hull_boxes)
                                    if min(b.zmin for b in wbs) < z0_ground + 4 or trial_w.check_boxes_collision(wbs):
                                        continue
                                    if min(b.ymin for b in wbs) == wy0 and max(b.ymax for b in wbs) == wy0 + 40:
                                        try:
                                            trial_w.place_root_part(w_pid, pw, is_grounded=False, color_id=w_col)
                                            placed_wheel_layer = True
                                            break
                                        except ValueError:
                                            continue
                                if placed_wheel_layer:
                                    break
                            if placed_wheel_layer:
                                break
                        if not placed_wheel_layer:
                            ok_pair = False
                            break
                    if ok_pair and compute_mechanical_clutch_components(trial_w)[0] == 1:
                        mounted_asm = trial_w
                        break
                if mounted_asm is not None:
                    break
            return mounted_asm
        return None

    # Pair left (`-1`) and right (`+1`) bogie runs into strictly symmetric axles
    left_runs = _find_bogie_y_runs(work_asm, -1)
    right_runs = _find_bogie_y_runs(work_asm, 1)
    for lr0, lr1 in left_runs:
        for rr0, rr1 in right_runs:
            ar0 = max(lr0, rr0)
            ar1 = min(lr1, rr1)
            if (ar1 - ar0) < 40 or (ar1 - ar0) > 80:
                continue
            asm_left = _try_mount_single_bogie(work_asm, -1, ar0, ar1)
            if asm_left is None:
                continue
            asm_both = _try_mount_single_bogie(asm_left, 1, ar0, ar1)
            if asm_both is not None:
                work_asm = asm_both
                break

    return work_asm


def refine_domain_vertical_sculpting(
    assembly: Any,
    *,
    semantic_roles: Sequence[str],
    lic_arg: str,
    protected_mount_boxes: Sequence[Tuple[int, int, int, int, int, int]] = (),
) -> Any:
    """Deterministic vertical (`-Z`-insertable) slope, canopy & smooth-tile resurfacing across domains."""
    if assembly is None or assembly.num_parts == 0:
        return assembly

    role_set = {str(r).strip().upper() for r in semantic_roles if r}
    if not (role_set & _ALL_DOMAIN_SCULPT_ROLES):
        return assembly

    quarantined = {m.lower() for m in get_quarantined_mold_ids()}
    allowed_molds = {
        m for m in get_calibrated_open_catalog_part_ids(lic_arg) if m.lower() not in quarantined
    }
    work_asm = assembly
    all_boxes = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    if not all_boxes:
        return work_asm

    bounds_all = (
        min(int(b.xmin) for b in all_boxes),
        min(int(b.ymin) for b in all_boxes),
        min(int(b.zmin) for b in all_boxes),
        max(int(b.xmax) for b in all_boxes),
        max(int(b.ymax) for b in all_boxes),
        max(int(b.zmax) for b in all_boxes),
    )

    def _refresh_used_molds(asm_cur: Any) -> Set[str]:
        return {pl.part_id for pl in asm_cur.placed_parts.values()}

    def _find_live_iid_for_bbox(asm_cur: Any, target_bbox: Tuple[int, int, int, int, int, int]) -> Optional[int]:
        for cur_iid, cur_pl in asm_cur.placed_parts.items():
            if len(cur_pl.world_boxes) == 1:
                cb = cur_pl.world_boxes[0]
                if (int(cb.xmin), int(cb.ymin), int(cb.zmin), int(cb.xmax), int(cb.ymax), int(cb.zmax)) == target_bbox:
                    return int(cur_iid)
        return None

    # -------------------------------------------------------------------------
    # Pass 1: Vehicle Cockpit Canopy / Windscreen (`103918` 4x4 or `30841` 2x4)
    # -------------------------------------------------------------------------
    if role_set & {"VEHICLE_AUTOMOBILE", "VEHICLE_TRUCK", "VEHICLE_ROVER"}:
        for bbox in sorted(_get_top_unmated_plain_parts(work_asm).values(), key=lambda bb: (bb[1], -bb[5])):
            if _overlaps_protected_landmark_mount(bbox, protected_mount_boxes):
                continue
            x0, y0, z0, x1, y1, _z1 = bbox
            if z0 < 32 or y0 > bounds_all[1] + 140:
                continue
            live_iid = _find_live_iid_for_bbox(work_asm, bbox)
            if live_iid is None:
                continue
            cid = int(work_asm.placed_parts[live_iid].color_id)
            placed_canopy = False
            for can_id in ("103918", "30841"):
                if can_id not in allowed_molds:
                    continue
                pose_c = _find_mold_pose_on_footprint(can_id, x0, y0, z0, x1, y1, low_dir_xy=(0.0, -1.0))
                if pose_c is not None:
                    trial = _try_atomic_swap(work_asm, {live_iid}, [(can_id, pose_c, False, cid, 2)])
                    if trial is not None:
                        work_asm = trial
                        placed_canopy = True
                        break
            if placed_canopy:
                break

    # -------------------------------------------------------------------------
    # Pass 2: Domain-Guided 24-LDU & 16-LDU Slope / Curved-Slope Resurfacing
    # -------------------------------------------------------------------------
    target_bboxes_2 = sorted(
        _get_top_unmated_plain_parts(work_asm).values(),
        key=lambda bb: (-bb[5], bb[1], bb[0]),
    )
    for bbox in target_bboxes_2:
        if _overlaps_protected_landmark_mount(bbox, protected_mount_boxes):
            continue
        if not _should_slope_vs_smooth_tile(bbox, bounds_all=bounds_all, role_set=role_set):
            continue
        x0, y0, z0, x1, y1, z1 = bbox
        dz = z1 - z0
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        used_molds = _refresh_used_molds(work_asm)
        low_dir = _compute_domain_low_dir(bbox, bounds_all=bounds_all, role_set=role_set)

        if dz == 24:
            direct_24 = [
                sid
                for sid, sw, sl in _SLOPE_24_RECTS_LDU
                if sid in allowed_molds and ((sw == (x1 - x0) and sl == (y1 - y0)) or (sl == (x1 - x0) and sw == (y1 - y0)))
            ]
            # Prefer 24-LDU 45/33-deg pitched slopes on roofs; curved 16-LDU slopes on vehicles/robots/objects
            prefer_steep_roof = bool(role_set & _SCULPTED_BUILDING_ROLES)
            swapped = False
            if prefer_steep_roof:
                for sid in sorted(direct_24, key=lambda s: (s in used_molds, s)):
                    pose_s = _find_mold_pose_on_footprint(sid, x0, y0, z0, x1, y1, low_dir_xy=low_dir)
                    if pose_s is not None:
                        trial = _try_atomic_swap(work_asm, {live_iid}, [(sid, pose_s, z0 <= 0, cid, 2)])
                        if trial is not None:
                            work_asm = trial
                            swapped = True
                            break
            if not swapped:
                base_pl = _find_plain_plate_for_rect(
                    x0, y0, z0, x1, y1, color_id=cid, allowed_molds=allowed_molds
                )
                s16_top = _tile_rect_with_slopes_16(
                    x0, y0, z0 + 8, x1, y1, color_id=cid, low_dir_xy=low_dir, allowed_molds=allowed_molds, used_molds=used_molds
                )
                if base_pl is not None and s16_top is not None:
                    trial = _try_atomic_swap(work_asm, {live_iid}, [base_pl] + s16_top)
                    if trial is not None:
                        work_asm = trial
                        swapped = True
            if not swapped and not prefer_steep_roof:
                for sid in sorted(direct_24, key=lambda s: (s in used_molds, s)):
                    pose_s = _find_mold_pose_on_footprint(sid, x0, y0, z0, x1, y1, low_dir_xy=low_dir)
                    if pose_s is not None:
                        trial = _try_atomic_swap(work_asm, {live_iid}, [(sid, pose_s, z0 <= 0, cid, 2)])
                        if trial is not None:
                            work_asm = trial
                            swapped = True
                            break
            if not swapped:
                s16 = _tile_rect_with_slopes_16(
                    x0, y0, z0, x1, y1, color_id=cid, low_dir_xy=low_dir, allowed_molds=allowed_molds, used_molds=used_molds
                )
                if s16 is not None:
                    trial = _try_atomic_swap(work_asm, {live_iid}, s16)
                    if trial is not None:
                        work_asm = trial
        elif dz == 8:
            s16 = _tile_rect_with_slopes_16(
                x0, y0, z0, x1, y1, color_id=cid, low_dir_xy=low_dir, allowed_molds=allowed_molds, used_molds=used_molds
            )
            if s16 is not None:
                trial = _try_atomic_swap(work_asm, {live_iid}, s16)
                if trial is not None:
                    work_asm = trial

    # -------------------------------------------------------------------------
    # Pass 3a: Convert remaining top-unmated 24-LDU bricks (`z0 >= 24`) on
    # vehicles, robots, furniture & objects into Plate + Smooth-Tile stacks
    # -------------------------------------------------------------------------
    if role_set & (_VEHICLE_ROLES | _ROBOT_ROLES | _FURNITURE_ROLES | _OBJECT_ROLES):
        target_bboxes_3a = sorted(
            [bb for bb in _get_top_unmated_plain_parts(work_asm).values() if (bb[5] - bb[2]) == 24 and bb[2] >= 24],
            key=lambda bb: (-bb[5], bb[1], bb[0]),
        )
        for bbox in target_bboxes_3a:
            if _overlaps_protected_landmark_mount(bbox, protected_mount_boxes):
                continue
            x0, y0, z0, x1, y1, _z1 = bbox
            if (role_set & {"WATERCRAFT_HULL", "MAST_TOWER"}) and z0 >= 96 and 0.5 * (y0 + y1) >= bounds_all[4] - 110:
                continue
            live_iid = _find_live_iid_for_bbox(work_asm, bbox)
            if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
                continue
            cid = int(work_asm.placed_parts[live_iid].color_id)
            used_molds = _refresh_used_molds(work_asm)
            p_low = _find_plain_plate_for_rect(x0, y0, z0, x1, y1, color_id=cid, allowed_molds=allowed_molds)
            if p_low is None:
                continue
            p_mid = _find_plain_plate_for_rect(x0, y0, z0 + 8, x1, y1, color_id=cid, allowed_molds=allowed_molds)
            placed_stack = False
            if p_mid is not None:
                for tile_decomp in _all_smooth_tile_decompositions(
                    x0, y0, z0 + 16, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
                ):
                    trial = _try_atomic_swap(work_asm, {live_iid}, [p_low, p_mid] + tile_decomp)
                    if trial is not None:
                        work_asm = trial
                        placed_stack = True
                        break
            if not placed_stack:
                for tile_decomp in _all_smooth_tile_decompositions(
                    x0, y0, z0 + 8, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
                ):
                    trial = _try_atomic_swap(work_asm, {live_iid}, [p_low] + tile_decomp)
                    if trial is not None:
                        work_asm = trial
                        break

    # -------------------------------------------------------------------------
    # Pass 3b: Stagger-Aware Multi-Stud Smooth-Tile Deck, Cushion & Ledge Capping
    # -------------------------------------------------------------------------
    target_bboxes_3b = sorted(
        [bb for bb in _get_top_unmated_plain_parts(work_asm).values() if (bb[5] - bb[2]) == 8 and bb[2] >= 16],
        key=lambda bb: (-bb[5], bb[1], bb[0]),
    )
    for bbox in target_bboxes_3b:
        if _overlaps_protected_landmark_mount(bbox, protected_mount_boxes):
            continue
        x0, y0, z0, x1, y1, _z1 = bbox
        if (role_set & {"WATERCRAFT_HULL", "MAST_TOWER"}) and z0 >= 96 and 0.5 * (y0 + y1) >= bounds_all[4] - 110:
            continue
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        used_molds = _refresh_used_molds(work_asm)
        for tile_decomp in _all_smooth_tile_decompositions(
            x0, y0, z0, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds, allow_1x1=True
        ):
            trial = _try_atomic_swap(work_asm, {live_iid}, tile_decomp)
            if trial is not None:
                work_asm = trial
                break

    return work_asm


def refine_open_catalog_domain_realization(
    *,
    real_res: Any,
    kernel: Any,
    eff_foundation: FoundationPolicySpec,
    cand_ledger: Optional[SceneInventoryLedger],
    semantic_roles: Sequence[str],
    lic_arg: str,
    landmark_slots: Sequence[Any] = (),
    shift_xy: Tuple[int, int] = (0, 0),
) -> Any:
    """
    Apply `OPEN_CATALOG` multi-domain slope/curve/tile resurfacing and re-certify geometry,
    static equilibrium, prefix stability, `-Z` monotone insertion, single-component clutch,
    and `<= 0.5 LDU` official `.dat` joint seating. Falls back cleanly to `real_res` if any
    invariant fails.
    """
    if real_res is None or real_res.assembly.num_parts == 0:
        return real_res
    if cand_ledger is None or cand_ledger.mode != "OPEN_CATALOG":
        return real_res
    if "VEHICLE_AIRCRAFT" in semantic_roles:
        return real_res

    sx, sy = int(shift_xy[0]), int(shift_xy[1])
    protected_mount_boxes: list[Tuple[int, int, int, int, int, int]] = []
    for slot in landmark_slots:
        ab = getattr(slot, "anchor_box_ldu", None)
        if ab is not None:
            protected_mount_boxes.append(
                (
                    int(ab.xmin) - sx - 16,
                    int(ab.ymin) - sy - 16,
                    max(0, int(ab.zmin) - 8),
                    int(ab.xmax) - sx + 16,
                    int(ab.ymax) - sy + 16,
                    max(1, int(ab.zmax) + 8),
                )
            )

    sculpted_asm = refine_domain_vertical_sculpting(
        real_res.assembly,
        semantic_roles=semantic_roles,
        lic_arg=lic_arg,
        protected_mount_boxes=protected_mount_boxes,
    )

    f_str = eff_foundation.to_kernel_value()

    def _certify_candidate_asm(cand_asm: Any) -> Optional[Tuple[Any, Any, Any]]:
        if cand_asm is real_res.assembly:
            return None
        cp_loc = canonicalize_monotone_assembly_and_trace(cand_asm, kernel, f_str)
        if cp_loc is None or cp_loc[0].num_parts < max(1, cand_asm.num_parts - 6):
            return None
        c_asm_loc, c_tr_loc = cp_loc
        if compute_mechanical_clutch_components(c_asm_loc)[0] != 1:
            return None
        certs_loc = kernel.certify(
            c_asm_loc,
            verify_prefix=True,
            verify_insertion=True,
            execution_trace=c_tr_loc,
            foundation_policy=f_str,
        )
        if (
            certs_loc.geometry.status.value != "PASS"
            or not certs_loc.static_mechanics.is_stable
            or certs_loc.prefix_mechanics.status.value != "PASS"
            or certs_loc.insertion.status.value != "PASS"
        ):
            return None
        dat_loc = verify_delivered_mpd_dat_and_joints(
            c_asm_loc.to_ldraw_mpd("domain_sculpt_check.ldr"),
            assembly=c_asm_loc,
        )
        if not dat_loc.passed or dat_loc.max_joint_gap_ldu > 0.5:
            return None
        return c_asm_loc, c_tr_loc, certs_loc

    best_tuple = _certify_candidate_asm(sculpted_asm)
    role_set = {str(r).strip().upper() for r in semantic_roles if r}
    if role_set & _WHEELED_VEHICLE_ROLES:
        quarantined = {m.lower() for m in get_quarantined_mold_ids()}
        allowed_molds = {
            m for m in get_calibrated_open_catalog_part_ids(lic_arg) if m.lower() not in quarantined
        }
        base_for_wheels = best_tuple[0] if best_tuple is not None else real_res.assembly
        wheeled_asm = _attach_lateral_round_wheels_on_bogies(
            base_for_wheels,
            allowed_molds=allowed_molds,
            role_set=role_set,
        )
        if wheeled_asm is not base_for_wheels:
            wheeled_tuple = _certify_candidate_asm(wheeled_asm)
            if wheeled_tuple is not None and "14769" in {p.part_id for p in wheeled_tuple[0].placed_parts.values()}:
                best_tuple = wheeled_tuple

    if best_tuple is None:
        return real_res

    canon_asm, canon_tr, certs = best_tuple
    canon_asm._execution_trace = canon_tr  # type: ignore[attr-defined]
    return _dc_replace(
        real_res,
        assembly=canon_asm,
        certificates=certs,
        compositional_mpd_text=None,
    )
