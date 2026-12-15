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

_VEHICLE_ROLES: Set[str] = {
    "VEHICLE_ROVER",
    "VEHICLE_AUTOMOBILE",
    "VEHICLE_TRUCK",
    "VEHICLE_BUS",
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
    if sculpted_asm is real_res.assembly:
        return real_res

    f_str = eff_foundation.to_kernel_value()
    canon_pair = canonicalize_monotone_assembly_and_trace(sculpted_asm, kernel, f_str)
    if canon_pair is None or canon_pair[0].num_parts != sculpted_asm.num_parts:
        return real_res
    canon_asm, canon_tr = canon_pair

    if compute_mechanical_clutch_components(canon_asm)[0] != 1:
        return real_res

    certs = kernel.certify(
        canon_asm,
        verify_prefix=True,
        verify_insertion=True,
        execution_trace=canon_tr,
        foundation_policy=f_str,
    )
    if (
        certs.geometry.status.value != "PASS"
        or not certs.static_mechanics.is_stable
        or certs.prefix_mechanics.status.value != "PASS"
        or certs.insertion.status.value != "PASS"
    ):
        return real_res

    dat_chk = verify_delivered_mpd_dat_and_joints(
        canon_asm.to_ldraw_mpd("domain_sculpt_check.ldr"),
        assembly=canon_asm,
    )
    if not dat_chk.passed or dat_chk.max_joint_gap_ldu > 0.5:
        return real_res

    canon_asm._execution_trace = canon_tr  # type: ignore[attr-defined]
    return _dc_replace(
        real_res,
        assembly=canon_asm,
        certificates=certs,
        compositional_mpd_text=None,
    )
