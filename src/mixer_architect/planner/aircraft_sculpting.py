"""
Explicit Open-Catalog Aerospace Post-Realization Resurfacing & Nose-Propeller Planner
(`src/mixer_architect/planner/aircraft_sculpting.py`, Issue #16 `Phase A2a` + `Phase A2b`).

Operates strictly when `cand_ledger.mode == "OPEN_CATALOG"` and `semantic_role == "VEHICLE_AIRCRAFT"`,
using public `topo_brick` catalog & port primitives without modifying `vendor/topo_brick/`:

  - Track `A2a` (`refine_aircraft_vertical_sculpting`):
    1. Identifies placed rectangular bricks/plates whose upper `+Z` face is `100%` unmated and
       unoccluded from above (preserving interplane strut bases, cabane mounts, tailfin bases,
       and canopy supports).
    2. Bilateral wingtip & strake wedge/cut-tile substitution (`3504`/`3505` `2x5` wedges on
       fuselage/strake shoulders + `7828`/`7829` `2x2` `8 LDU` cut tiles on outer `-X / +X`
       wingtips regardless of internal plate seam placement, preserving `<= 16.0 LDU` outboard
       wing thickness and exact bilateral color symmetry).
    3. Cockpit canopy (`103918` / `30841`) + fuselage cowling, spine, tailcone, tailfin, and
       `z = 0` landing-gear/nacelle fairing slope resurfacing (`24309`, `93273`, `7835`, `7825`,
       `15068`, `1762`, `11477`, `85984`, `54200`, `3039`, `3040b`, `4286`) with mold-diversity
       balancing.
    4. Stagger-aware multi-stud smooth-tile wing, stabilizer, and exposed-ledge capping
       (`PLATE_TO_SMOOTH_TILE_MAP`, trying staggered splits so underlying lower-plate seams stay
       bridged in a single clutch component).
  - Track `A2b` (`_try_attach_pre_spiked_nose_propeller`):
    Attaches `87087 + 2479` vertically at the forward biplane nose tip under `FULL_COMPILED_CATALOG`
    when table clearance (`z >= 4 LDU`), single-component clutch, `.dat` joint seating (`<= 0.5 LDU`),
    and `100%` `-Z` monotone canonicalization retention all pass.
"""

from __future__ import annotations

from dataclasses import replace as _dc_replace
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.perception.chromatic_refiner import canonicalize_monotone_assembly_and_trace
from mixer_architect.planner.clutch_stitcher import (
    _PLAIN_BRICK_MOLD_SET,
    _PLAIN_PLATE_DIMS_STUDS,
    _PLAIN_PLATE_MOLD_SET,
    _rebuild_assembly_replacing_parts,
)
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    get_calibrated_open_catalog_part_ids,
    get_quarantined_mold_ids,
    verify_delivered_mpd_dat_and_joints,
)

# Multi-stud smooth tiles (ordered largest-first; 69729 is CC-BY-SA so gated by allowed_molds)
_SMOOTH_TILE_RECTS_LDU: Tuple[Tuple[str, int, int], ...] = (
    ("69729", 40, 120),
    ("87079", 40, 80),
    ("4162", 20, 160),
    ("26603", 40, 60),
    ("6636", 20, 120),
    ("2431", 20, 80),
    ("3068b", 40, 40),
    ("63864", 20, 60),
    ("3069b", 20, 40),
    ("3070b", 20, 20),
)

_PLAIN_PLATE_RECTS_LDU: Tuple[Tuple[str, int, int], ...] = tuple(
    (pid, w * 20, ln * 20) for pid, w, ln in _PLAIN_PLATE_DIMS_STUDS
)

# 16-LDU (2/3-brick) curved & 31-deg slopes (all calibrated & CC-BY-4.0 eligible)
_SLOPE_16_RECTS_LDU: Tuple[Tuple[str, int, int], ...] = (
    ("24309", 40, 60),
    ("93273", 20, 80),
    ("7835", 20, 80),
    ("7825", 20, 60),
    ("15068", 40, 40),
    ("1762", 40, 40),
    ("11477", 20, 40),
    ("85984", 20, 40),
    ("54200", 20, 20),
)

# 24-LDU (1-brick) 45/33-deg slopes (all calibrated & CC-BY-4.0 eligible)
_SLOPE_24_RECTS_LDU: Tuple[Tuple[str, int, int], ...] = (
    ("3039", 40, 40),
    ("4286", 20, 60),
    ("3040b", 20, 40),
)


def _extract_mated_port_keys(assembly: Any) -> Set[Tuple[int, int]]:
    mated: Set[Tuple[int, int]] = set()
    mp = getattr(assembly, "matched_port_pairs", ())
    if isinstance(mp, dict):
        for k, v in mp.items():
            if isinstance(k, tuple) and len(k) >= 2:
                mated.add((int(k[0]), int(k[1])))
            if isinstance(v, tuple) and len(v) >= 2:
                mated.add((int(v[0]), int(v[1])))
        return mated
    for raw in mp:
        if isinstance(raw, tuple) and len(raw) == 4:
            mated.add((int(raw[0]), int(raw[1])))
            mated.add((int(raw[2]), int(raw[3])))
        elif isinstance(raw, tuple) and len(raw) == 2:
            a, b = raw
            if isinstance(a, tuple) and len(a) >= 2:
                mated.add((int(a[0]), int(a[1])))
            elif isinstance(a, int) and isinstance(b, int):
                mated.add((int(a), int(b)))
            if isinstance(b, tuple) and len(b) >= 2:
                mated.add((int(b[0]), int(b[1])))
    return mated


def _count_part_mated_ports(assembly: Any, target_iids: Sequence[int]) -> Dict[int, int]:
    counts: Dict[int, int] = {int(i): 0 for i in target_iids}
    for iid, _pid in _extract_mated_port_keys(assembly):
        if iid in counts:
            counts[iid] += 1
    return counts


def _get_top_unmated_plain_parts(assembly: Any) -> Dict[int, Tuple[int, int, int, int, int, int]]:
    """
    Return `{iid: (xmin, ymin, zmin, xmax, ymax, zmax)}` for plain rectangular bricks/plates
    whose upper `+Z` face has zero mated studs and zero overhanging/resting geometry above it.
    """
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG

    mated = _extract_mated_port_keys(assembly)
    all_part_boxes: List[Tuple[int, Tuple[Any, ...]]] = [
        (int(iid), tuple(pl.world_boxes))
        for iid, pl in sorted(assembly.placed_parts.items())
    ]
    exposed: Dict[int, Tuple[int, int, int, int, int, int]] = {}

    for iid, pl in sorted(assembly.placed_parts.items()):
        iid_i = int(iid)
        if pl.part_id not in _PLAIN_PLATE_MOLD_SET and pl.part_id not in _PLAIN_BRICK_MOLD_SET:
            continue
        if len(pl.world_boxes) != 1:
            continue
        b = pl.world_boxes[0]
        dz = int(b.zmax - b.zmin)
        if dz not in (8, 24):
            continue

        spec = COMBINED_BRICK_CATALOG.get(pl.part_id)
        if spec is None:
            continue
        has_upper_mate = False
        for p in spec.ports:
            if int(p.polarity) == 1:
                wf = pl.pose.compose(p.local_frame)
                if int(wf.pos[2]) >= int(b.zmax) - 2 and (iid_i, int(p.port_id)) in mated:
                    has_upper_mate = True
                    break
        if has_upper_mate:
            continue

        occluded_above = False
        for other_iid, o_boxes in all_part_boxes:
            if other_iid == iid_i:
                continue
            for ob in o_boxes:
                if (
                    int(ob.zmax) > int(b.zmax)
                    and int(ob.zmin) >= int(b.zmax) - 1
                    and min(int(b.xmax), int(ob.xmax)) > max(int(b.xmin), int(ob.xmin))
                    and min(int(b.ymax), int(ob.ymax)) > max(int(b.ymin), int(ob.ymin))
                ):
                    occluded_above = True
                    break
            if occluded_above:
                break
        if not occluded_above:
            exposed[iid_i] = (int(b.xmin), int(b.ymin), int(b.zmin), int(b.xmax), int(b.ymax), int(b.zmax))

    return exposed


def _find_mold_pose_on_footprint(
    part_id: str,
    xmin: int,
    ymin: int,
    z_base: int,
    xmax: int,
    ymax: int,
    *,
    low_dir_xy: Tuple[float, float] = (0.0, -1.0),
) -> Optional[Any]:
    """
    Find the upright `LDUFrame(rot_id, pos)` placing `part_id`'s bottom `-Z` anti-stud tubes onto
    `(xmin, ymin, z_base, xmax, ymax)` and aligning its sloped/cut low edge toward `low_dir_xy`.
    """
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
    from topo_brick.interface.ldu_frames import C4_Z_ROT_IDS, LDUFrame

    spec = COMBINED_BRICK_CATALOG.get(part_id)
    if spec is None or not spec.hull_boxes:
        return None
    bottom_tubes = [p for p in spec.ports if int(p.connector_type) == 0 and int(p.polarity) == -1]
    if not bottom_tubes:
        return None
    local_tube_z = min(int(p.local_frame.pos[2]) for p in bottom_tubes)
    want_dx = int(xmax - xmin)
    want_dy = int(ymax - ymin)
    cx = 0.5 * float(xmin + xmax)
    cy = 0.5 * float(ymin + ymax)

    best_score: Optional[float] = None
    best_pose: Optional[Any] = None

    for rot_id in C4_Z_ROT_IDS:
        f0 = LDUFrame(int(rot_id), (0, 0, 0))
        r_boxes = [hb.transform(f0) for hb in spec.hull_boxes]
        rx0 = min(int(rb.xmin) for rb in r_boxes)
        rx1 = max(int(rb.xmax) for rb in r_boxes)
        ry0 = min(int(rb.ymin) for rb in r_boxes)
        ry1 = max(int(rb.ymax) for rb in r_boxes)
        if (rx1 - rx0) != want_dx or (ry1 - ry0) != want_dy:
            continue
        pose = LDUFrame(int(rot_id), (int(xmin - rx0), int(ymin - ry0), int(z_base - local_tube_z)))
        w_boxes = [hb.transform(pose) for hb in spec.hull_boxes]
        if any(
            int(wb.xmin) < xmin or int(wb.xmax) > xmax or int(wb.ymin) < ymin or int(wb.ymax) > ymax
            for wb in w_boxes
        ):
            continue

        w_sum = 0.0
        wx_acc = 0.0
        wy_acc = 0.0
        for wb in w_boxes:
            vol = max(1.0, float((wb.xmax - wb.xmin) * (wb.ymax - wb.ymin) * max(1, wb.zmax - wb.zmin)))
            h_factor = float(max(1, wb.zmax - z_base)) ** 2
            wt = vol * h_factor
            w_sum += wt
            wx_acc += wt * 0.5 * float(wb.xmin + wb.xmax)
            wy_acc += wt * 0.5 * float(wb.ymin + wb.ymax)
        hi_x = wx_acc / max(1.0, w_sum)
        hi_y = wy_acc / max(1.0, w_sum)
        low_vec_x = cx - hi_x
        low_vec_y = cy - hi_y
        score = low_vec_x * float(low_dir_xy[0]) + low_vec_y * float(low_dir_xy[1])
        if best_score is None or score > best_score + 1e-6:
            best_score = score
            best_pose = pose

    return best_pose


def _try_atomic_swap(
    assembly: Any,
    remove_iids: Set[int],
    add_specs: Sequence[Tuple[str, Any, bool, int, int]],
) -> Optional[Any]:
    """
    Atomically replace `remove_iids` with `add_specs = [(part_id, pose, is_grounded, color_id, min_mates), ...]`,
    enforcing zero hull collision, `clutch_component_count == 1`, and `>= min_mates` port connections on each new part.
    """
    if not add_specs:
        return None
    raw_adds = [(pid, pose, is_gr, cid) for pid, pose, is_gr, cid, _min_m in add_specs]
    trial = _rebuild_assembly_replacing_parts(assembly, remove_iids, raw_adds)
    if trial is None or trial.num_parts == 0:
        return None
    comp_cnt, _ = compute_mechanical_clutch_components(trial)
    if comp_cnt != 1:
        return None
    sorted_iids = sorted(int(k) for k in trial.placed_parts.keys())
    new_iids = sorted_iids[-len(add_specs) :]
    mate_counts = _count_part_mated_ports(trial, new_iids)
    for new_iid, (_pid, _pose, _gr, _cid, min_m) in zip(new_iids, add_specs):
        if mate_counts.get(new_iid, 0) < int(min_m):
            return None
    return trial


def _find_plain_plate_for_rect(
    xmin: int,
    ymin: int,
    z_base: int,
    xmax: int,
    ymax: int,
    *,
    color_id: int,
    allowed_molds: Set[str],
) -> Optional[Tuple[str, Any, bool, int, int]]:
    dx = int(xmax - xmin)
    dy = int(ymax - ymin)
    for pid, pw, pl in _PLAIN_PLATE_RECTS_LDU:
        if pid in allowed_molds and ((pw == dx and pl == dy) or (pl == dx and pw == dy)):
            pose = _find_mold_pose_on_footprint(pid, xmin, ymin, z_base, xmax, ymax)
            if pose is not None:
                return (pid, pose, z_base <= 0, color_id, 1)
    return None


def _all_smooth_tile_decompositions(
    xmin: int,
    ymin: int,
    z_base: int,
    xmax: int,
    ymax: int,
    *,
    color_id: int,
    allowed_molds: Set[str],
    used_molds: Set[str],
    allow_1x1: bool = False,
) -> List[List[Tuple[str, Any, bool, int, int]]]:
    """
    Return multiple distinct multi-stud smooth-tile decompositions of `(xmin, ymin, xmax, ymax)`
    (exact `1:1` first, followed by staggered Y-splits and X-splits) so if one split coincides
    with a lower-course seam, an alternate staggered split bridges the seam cleanly.
    """
    dx = int(xmax - xmin)
    dy = int(ymax - ymin)
    if dx <= 0 or dy <= 0 or dx % 20 != 0 or dy % 20 != 0:
        return []

    eff_allow_1x1 = allow_1x1 or (dx == 20 and dy == 20)
    candidates = [
        (tid, tw, tl)
        for tid, tw, tl in _SMOOTH_TILE_RECTS_LDU
        if tid in allowed_molds and (eff_allow_1x1 or (tw * tl) >= 800)
    ]

    results: List[List[Tuple[str, Any, bool, int, int]]] = []

    exact_matches = [
        tid
        for tid, tw, tl in candidates
        if (tw == dx and tl == dy) or (tl == dx and tw == dy)
    ]
    exact_matches.sort(key=lambda t: (t in used_molds, t))
    for tid in exact_matches:
        pose = _find_mold_pose_on_footprint(tid, xmin, ymin, z_base, xmax, ymax)
        if pose is not None:
            min_m = 2 if (dx * dy) >= 1600 else 1
            results.append([(tid, pose, z_base <= 0, color_id, min_m)])

    # Staggered Y-splits
    if dy >= 60:
        scored_y: List[Tuple[int, int, List[Tuple[str, Any, bool, int, int]]]] = []
        for cut_y in range(ymin + 20, ymax, 20):
            sub1 = _all_smooth_tile_decompositions(
                xmin, ymin, z_base, xmax, cut_y, color_id=color_id, allowed_molds=allowed_molds, used_molds=used_molds
            )
            if not sub1:
                continue
            sub2 = _all_smooth_tile_decompositions(
                xmin, cut_y, z_base, xmax, ymax, color_id=color_id, allowed_molds=allowed_molds, used_molds=used_molds
            )
            if not sub2:
                continue
            comb = sub1[0] + sub2[0]
            if len(comb) <= 3:
                novelty = sum(1 for s in comb if s[0] not in used_molds)
                scored_y.append((-novelty, len(comb), comb))
        scored_y.sort(key=lambda item: (item[0], item[1]))
        for _nov, _ln, comb in scored_y[:3]:
            results.append(comb)

    # Staggered X-splits (including lengthwise 1xN strips across transverse seams!)
    if dx >= 40:
        scored_x: List[Tuple[int, int, List[Tuple[str, Any, bool, int, int]]]] = []
        for cut_x in range(xmin + 20, xmax, 20):
            sub1 = _all_smooth_tile_decompositions(
                xmin, ymin, z_base, cut_x, ymax, color_id=color_id, allowed_molds=allowed_molds, used_molds=used_molds
            )
            if not sub1:
                continue
            sub2 = _all_smooth_tile_decompositions(
                cut_x, ymin, z_base, xmax, ymax, color_id=color_id, allowed_molds=allowed_molds, used_molds=used_molds
            )
            if not sub2:
                continue
            comb = sub1[0] + sub2[0]
            if len(comb) <= 3:
                novelty = sum(1 for s in comb if s[0] not in used_molds)
                scored_x.append((-novelty, len(comb), comb))
        scored_x.sort(key=lambda item: (item[0], item[1]))
        for _nov, _ln, comb in scored_x[:3]:
            results.append(comb)

    return results


def _tile_rect_with_smooth_tiles(
    xmin: int,
    ymin: int,
    z_base: int,
    xmax: int,
    ymax: int,
    *,
    color_id: int,
    allowed_molds: Set[str],
    used_molds: Set[str],
    allow_1x1: bool = False,
) -> Optional[List[Tuple[str, Any, bool, int, int]]]:
    opts = _all_smooth_tile_decompositions(
        xmin,
        ymin,
        z_base,
        xmax,
        ymax,
        color_id=color_id,
        allowed_molds=allowed_molds,
        used_molds=used_molds,
        allow_1x1=allow_1x1,
    )
    return opts[0] if opts else None


def _tile_rect_with_slopes_16(
    xmin: int,
    ymin: int,
    z_base: int,
    xmax: int,
    ymax: int,
    *,
    color_id: int,
    low_dir_xy: Tuple[float, float],
    allowed_molds: Set[str],
    used_molds: Set[str],
    max_pieces: int = 3,
) -> Optional[List[Tuple[str, Any, bool, int, int]]]:
    """Match or partition `(xmin, ymin, xmax, ymax)` into 1..`max_pieces` calibrated `16 LDU` curved/31-deg slopes."""
    dx = int(xmax - xmin)
    dy = int(ymax - ymin)
    if dx <= 0 or dy <= 0:
        return None

    direct = [
        sid
        for sid, sw, sl in _SLOPE_16_RECTS_LDU
        if sid in allowed_molds and ((sw == dx and sl == dy) or (sl == dx and sw == dy))
    ]
    if direct:
        direct.sort(key=lambda s: (s in used_molds, s))
        for sid in direct:
            pose = _find_mold_pose_on_footprint(sid, xmin, ymin, z_base, xmax, ymax, low_dir_xy=low_dir_xy)
            if pose is not None:
                min_m = 2 if (dx * dy) >= 800 else 1
                return [(sid, pose, z_base <= 0, color_id, min_m)]

    if max_pieces <= 1:
        return None

    if dy >= 40:
        for step in (40, 20):
            if dy > step:
                s1 = _tile_rect_with_slopes_16(
                    xmin,
                    ymin,
                    z_base,
                    xmax,
                    ymin + step,
                    color_id=color_id,
                    low_dir_xy=low_dir_xy,
                    allowed_molds=allowed_molds,
                    used_molds=used_molds,
                    max_pieces=1,
                )
                if s1 is not None:
                    local_used = set(used_molds) | {x[0] for x in s1}
                    s2 = _tile_rect_with_slopes_16(
                        xmin,
                        ymin + step,
                        z_base,
                        xmax,
                        ymax,
                        color_id=color_id,
                        low_dir_xy=low_dir_xy,
                        allowed_molds=allowed_molds,
                        used_molds=local_used,
                        max_pieces=max_pieces - 1,
                    )
                    if s2 is not None:
                        return s1 + s2
    if dx >= 40:
        for step in (40, 20):
            if dx > step:
                s1 = _tile_rect_with_slopes_16(
                    xmin,
                    ymin,
                    z_base,
                    xmin + step,
                    ymax,
                    color_id=color_id,
                    low_dir_xy=low_dir_xy,
                    allowed_molds=allowed_molds,
                    used_molds=used_molds,
                    max_pieces=1,
                )
                if s1 is not None:
                    local_used = set(used_molds) | {x[0] for x in s1}
                    s2 = _tile_rect_with_slopes_16(
                        xmin + step,
                        ymin,
                        z_base,
                        xmax,
                        ymax,
                        color_id=color_id,
                        low_dir_xy=low_dir_xy,
                        allowed_molds=allowed_molds,
                        used_molds=local_used,
                        max_pieces=max_pieces - 1,
                    )
                    if s2 is not None:
                        return s1 + s2
    return None


def _carve_outer_wingtip_cut_corner(
    work_asm: Any,
    iid: int,
    bbox: Tuple[int, int, int, int, int, int],
    *,
    is_left_side: bool,
    allowed_molds: Set[str],
    used_molds: Set[str],
) -> Optional[Any]:
    x0, y0, z0, x1, y1, _z1 = bbox
    cid = int(work_asm.placed_parts[iid].color_id)
    cut_id = "7828" if is_left_side else "7829"
    cx0, cx1 = (x0, x0 + 40) if is_left_side else (x1 - 40, x1)
    low_dir = (-1.0, -1.0) if is_left_side else (1.0, -1.0)
    pose_cut = _find_mold_pose_on_footprint(cut_id, cx0, y0, z0, cx1, y0 + 40, low_dir_xy=low_dir)
    if pose_cut is None:
        return None
    adds: List[Tuple[str, Any, bool, int, int]] = [(cut_id, pose_cut, False, cid, 2)]
    if y1 > y0 + 40:
        t_y = _tile_rect_with_smooth_tiles(
            cx0, y0 + 40, z0, cx1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
        )
        if t_y is None:
            return None
        adds.extend(t_y)
    rem_x0, rem_x1 = (x0 + 40, x1) if is_left_side else (x0, x1 - 40)
    if rem_x1 > rem_x0:
        t_x = _tile_rect_with_smooth_tiles(
            rem_x0, y0, z0, rem_x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
        )
        if t_x is None:
            return None
        adds.extend(t_x)
    return _try_atomic_swap(work_asm, {iid}, adds)


def refine_aircraft_vertical_sculpting(
    assembly: Any,
    *,
    lic_arg: str,
) -> Any:
    """
    Track `A2a`: Deterministic vertical (`-Z`-insertable) aerospace resurfacing over `assembly`.
    """
    if assembly is None or assembly.num_parts == 0:
        return assembly

    quarantined = {m.lower() for m in get_quarantined_mold_ids()}
    allowed_molds = {
        m for m in get_calibrated_open_catalog_part_ids(lic_arg) if m.lower() not in quarantined
    }
    work_asm = assembly
    all_boxes = [b for pl in work_asm.placed_parts.values() for b in pl.world_boxes]
    if not all_boxes:
        return work_asm

    xmin_all = min(int(b.xmin) for b in all_boxes)
    xmax_all = max(int(b.xmax) for b in all_boxes)
    ymin_all = min(int(b.ymin) for b in all_boxes)
    ymax_all = max(int(b.ymax) for b in all_boxes)
    x_mid2 = xmin_all + xmax_all
    x_mid = 0.5 * float(x_mid2)
    y_mid = 0.5 * float(ymin_all + ymax_all)
    fus_xmin = int(round(x_mid - 40.0))
    fus_xmax = int(round(x_mid + 40.0))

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
    # Pass 1a: Bilateral 2x5 Straight Wedges (`3504` Left / `3505` Right, CC-BY-4.0)
    # on fuselage-shoulder / wing-root strake / grounded gear footprints
    # -------------------------------------------------------------------------
    if "3504" in allowed_molds and "3505" in allowed_molds:
        target_bboxes_1a = sorted(
            _get_top_unmated_plain_parts(work_asm).values(),
            key=lambda bb: (bb[1], bb[0]),
        )
        for bbox in target_bboxes_1a:
            x0, y0, z0, x1, y1, _z1 = bbox
            if (x1 - x0) != 40 or (y1 - y0) != 100:
                continue
            if z0 > 24 and (x0 < fus_xmin - 20 or x1 > fus_xmax + 20):
                continue
            live_iid = _find_live_iid_for_bbox(work_asm, bbox)
            if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
                continue
            is_left = (x0 + x1) <= x_mid2
            wid = "3504" if is_left else "3505"
            ldir = (-0.5, -1.0) if is_left else (0.5, -1.0)
            pose_w = _find_mold_pose_on_footprint(wid, x0, y0, z0, x1, y1, low_dir_xy=ldir)
            if pose_w is not None:
                cid = int(work_asm.placed_parts[live_iid].color_id)
                trial = _try_atomic_swap(work_asm, {live_iid}, [(wid, pose_w, z0 <= 0, cid, 2)])
                if trial is not None:
                    work_asm = trial

    # -------------------------------------------------------------------------
    # Pass 1b: Bilateral 8-LDU Wingtip & Stabilizer Leading-Corner Bevels
    # (`7828` Cut Left on -X / `7829` Cut Right on +X — seam-independent!)
    # -------------------------------------------------------------------------
    if "7828" in allowed_molds and "7829" in allowed_molds:
        exposed_init = _get_top_unmated_plain_parts(work_asm)
        z_decks = sorted(
            {
                z0
                for (_x0, _y0, z0, _x1, _y1, z1) in exposed_init.values()
                if (z1 - z0) == 8 and z0 >= 24
            }
        )
        for z_deck in z_decks:
            exposed = _get_top_unmated_plain_parts(work_asm)
            used_molds = _refresh_used_molds(work_asm)
            left_cands = sorted(
                [
                    (x0, y0, iid, (x0, y0, z0, x1, y1, z1))
                    for iid, (x0, y0, z0, x1, y1, z1) in exposed.items()
                    if z0 == z_deck and (z1 - z0) == 8 and x1 <= fus_xmin and (x1 - x0) >= 40 and (y1 - y0) >= 40
                ]
            )
            right_cands = sorted(
                [
                    (-x1, y0, iid, (x0, y0, z0, x1, y1, z1))
                    for iid, (x0, y0, z0, x1, y1, z1) in exposed.items()
                    if z0 == z_deck and (z1 - z0) == 8 and x0 >= fus_xmax and (x1 - x0) >= 40 and (y1 - y0) >= 40
                ]
            )
            if not left_cands or not right_cands:
                continue
            for _lx, _ly, iid_l, bbox_l in left_cands[:2]:
                trial_l = _carve_outer_wingtip_cut_corner(
                    work_asm, iid_l, bbox_l, is_left_side=True, allowed_molds=allowed_molds, used_molds=used_molds
                )
                if trial_l is None:
                    continue
                for _rx, _ry, _iid_r_stale, bbox_r in right_cands[:2]:
                    live_iid_r = _find_live_iid_for_bbox(trial_l, bbox_r)
                    if live_iid_r is None:
                        continue
                    trial_lr = _carve_outer_wingtip_cut_corner(
                        trial_l, live_iid_r, bbox_r, is_left_side=False, allowed_molds=allowed_molds, used_molds=used_molds
                    )
                    if trial_lr is not None:
                        work_asm = trial_lr
                        break
                else:
                    continue
                break

    # -------------------------------------------------------------------------
    # Pass 2a: Cockpit Canopy / Windscreen (`103918` 4x4 CC-BY-4.0 or `30841` 2x4 FULL)
    # -------------------------------------------------------------------------
    for bbox in sorted(_get_top_unmated_plain_parts(work_asm).values(), key=lambda bb: bb[1]):
        x0, y0, z0, x1, y1, _z1 = bbox
        if x0 < fus_xmin or x1 > fus_xmax or z0 < 48:
            continue
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None:
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        if cid not in (72, 1, 40, 47):
            continue
        placed_canopy = False
        for can_id in ("103918", "30841"):
            if can_id not in allowed_molds:
                continue
            pose_c = _find_mold_pose_on_footprint(can_id, x0, y0, z0, x1, y1, low_dir_xy=(0.0, -1.0))
            if pose_c is not None:
                trial = _try_atomic_swap(work_asm, {live_iid}, [(can_id, pose_c, False, cid, 4)])
                if trial is not None:
                    work_asm = trial
                    placed_canopy = True
                    break
        if placed_canopy:
            break

    # -------------------------------------------------------------------------
    # Pass 2b: Fuselage, Nose, Cockpit, Spine, Tailcone, Tailfin & Grounded `z = 0`
    # Wheel-Spat / Engine-Pod Slope Resurfacing (bbox-indexed against renumbering!)
    # -------------------------------------------------------------------------
    target_bboxes_2b = sorted(
        _get_top_unmated_plain_parts(work_asm).values(),
        key=lambda bb: (bb[1], -bb[5], bb[0]),
    )
    for bbox in target_bboxes_2b:
        x0, y0, z0, x1, y1, z1 = bbox
        dz = z1 - z0
        cy_part = 0.5 * float(y0 + y1)
        is_fuselage_band = (x0 >= fus_xmin and x1 <= fus_xmax)
        is_grounded_pod_or_gear = (z0 == 0 and z1 <= 32)
        if not (is_fuselage_band or is_grounded_pod_or_gear):
            continue
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        if is_fuselage_band and cid == 15 and z0 >= 88 and cy_part < y_mid + 20.0:
            continue
        used_molds = _refresh_used_molds(work_asm)

        low_dir = (0.0, -1.0) if cy_part <= y_mid + 20.0 else (0.0, 1.0)
        if dz == 24:
            direct_24 = [
                sid
                for sid, sw, sl in _SLOPE_24_RECTS_LDU
                if sid in allowed_molds and ((sw == (x1 - x0) and sl == (y1 - y0)) or (sl == (x1 - x0) and sw == (y1 - y0)))
            ]
            direct_24.sort(key=lambda s: (s in used_molds, s))
            swapped = False
            for sid in direct_24:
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
    # Pass 2c: Convert any top-unmated 24-LDU Wing Bricks (`z0 >= 24`) into
    # Plate + Smooth-Tile Stacks (`8+8 = 16 LDU` first, else `8+8+8 = 24 LDU`)
    # -------------------------------------------------------------------------
    target_bboxes_2c = sorted(
        [bb for bb in _get_top_unmated_plain_parts(work_asm).values() if (bb[5] - bb[2]) == 24 and bb[2] >= 24],
        key=lambda bb: (-bb[5], bb[1], bb[0]),
    )
    for bbox in target_bboxes_2c:
        x0, y0, z0, x1, y1, _z1 = bbox
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        used_molds = _refresh_used_molds(work_asm)
        p_low = _find_plain_plate_for_rect(x0, y0, z0, x1, y1, color_id=cid, allowed_molds=allowed_molds)
        if p_low is None:
            continue
        for tile_decomp in _all_smooth_tile_decompositions(
            x0, y0, z0 + 8, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
        ):
            trial = _try_atomic_swap(work_asm, {live_iid}, [p_low] + tile_decomp)
            if trial is not None:
                work_asm = trial
                break
        else:
            p_mid = _find_plain_plate_for_rect(x0, y0, z0 + 8, x1, y1, color_id=cid, allowed_molds=allowed_molds)
            if p_mid is not None:
                for tile_decomp in _all_smooth_tile_decompositions(
                    x0, y0, z0 + 16, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
                ):
                    trial = _try_atomic_swap(work_asm, {live_iid}, [p_low, p_mid] + tile_decomp)
                    if trial is not None:
                        work_asm = trial
                        break

    # -------------------------------------------------------------------------
    # Pass 3: Stagger-Aware Multi-Stud Smooth-Tile Wing, Stabilizer & Deck Capping
    # (Caps every remaining top-unmated `dz == 8` plate keeping its exact color_id)
    # -------------------------------------------------------------------------
    target_bboxes_3 = sorted(
        [bb for bb in _get_top_unmated_plain_parts(work_asm).values() if (bb[5] - bb[2]) == 8],
        key=lambda bb: (-bb[5], bb[1], bb[0]),
    )
    for bbox in target_bboxes_3:
        x0, y0, z0, x1, y1, _z1 = bbox
        live_iid = _find_live_iid_for_bbox(work_asm, bbox)
        if live_iid is None or live_iid not in _get_top_unmated_plain_parts(work_asm):
            continue
        cid = int(work_asm.placed_parts[live_iid].color_id)
        used_molds = _refresh_used_molds(work_asm)
        for tile_decomp in _all_smooth_tile_decompositions(
            x0, y0, z0, x1, y1, color_id=cid, allowed_molds=allowed_molds, used_molds=used_molds
        ):
            trial = _try_atomic_swap(work_asm, {live_iid}, tile_decomp)
            if trial is not None:
                work_asm = trial
                break

    # -------------------------------------------------------------------------
    # Pass 4 (F-07, Monoplane Only): Bilateral Wing Color & Mirror Symmetry Polish
    # Eliminates boundary-interpolated salmon/pink LDraw colors (`12`, `84`, `77`)
    # and syncs exact mirror-twin part colors across `x_mid2` (leaving twin-deck
    # `biplane_aircraft` golden contract fixtures 100% untouched).
    # -------------------------------------------------------------------------
    has_upper_wing_deck = any(
        int(b.zmin) >= 88 and (int(b.xmax) < int(x_mid - 60) or int(b.xmin) > int(x_mid + 60))
        for pl in work_asm.placed_parts.values()
        for b in pl.world_boxes
    )
    if not has_upper_wing_deck:
        from collections import Counter as _Counter

        neutral_cids = {0, 15, 71, 72, 12, 77, 84}
        accent_counts = _Counter(
            int(pl.color_id)
            for pl in work_asm.placed_parts.values()
            if int(pl.color_id) not in neutral_cids
        )
        dom_accent_cid = accent_counts.most_common(1)[0][0] if accent_counts else 4
        body_counts = _Counter(
            int(pl.color_id)
            for pl in work_asm.placed_parts.values()
            if int(pl.color_id) in {15, 71, 72}
        )
        dom_body_cid = body_counts.most_common(1)[0][0] if body_counts else 15

        bbox_to_iid: Dict[Tuple[int, int, int, int, int, int], int] = {}
        for iid_m, pl_m in work_asm.placed_parts.items():
            bxs_m = tuple(pl_m.world_boxes)
            if bxs_m:
                bb_m = (
                    min(int(b.xmin) for b in bxs_m),
                    min(int(b.ymin) for b in bxs_m),
                    min(int(b.zmin) for b in bxs_m),
                    max(int(b.xmax) for b in bxs_m),
                    max(int(b.ymax) for b in bxs_m),
                    max(int(b.zmax) for b in bxs_m),
                )
                bbox_to_iid[bb_m] = int(iid_m)

        recolor_map: Dict[int, int] = {}
        for iid_m, pl_m in work_asm.placed_parts.items():
            cid_m = int(pl_m.color_id)
            if cid_m in {12, 84}:
                recolor_map[int(iid_m)] = dom_accent_cid
            elif cid_m == 77:
                recolor_map[int(iid_m)] = dom_body_cid

        for (bx0, by0, bz0, bx1, by1, bz1), iid_l in list(bbox_to_iid.items()):
            if bx0 + bx1 >= x_mid2:
                continue
            mirror_bb = (x_mid2 - bx1, by0, bz0, x_mid2 - bx0, by1, bz1)
            iid_r = bbox_to_iid.get(mirror_bb)
            if iid_r is not None:
                eff_l = recolor_map.get(iid_l, int(work_asm.placed_parts[iid_l].color_id))
                eff_r = recolor_map.get(iid_r, int(work_asm.placed_parts[iid_r].color_id))
                if eff_l != eff_r:
                    chosen_c = dom_accent_cid if dom_accent_cid in (eff_l, eff_r) else eff_l
                    recolor_map[iid_l] = chosen_c
                    recolor_map[iid_r] = chosen_c

        if recolor_map:
            recolor_remove = set(recolor_map.keys())
            recolor_adds = [
                (
                    work_asm.placed_parts[riid].part_id,
                    work_asm.placed_parts[riid].pose,
                    bool(work_asm.placed_parts[riid].is_grounded),
                    int(ncid),
                )
                for riid, ncid in sorted(recolor_map.items())
            ]
            recolored = _rebuild_assembly_replacing_parts(work_asm, recolor_remove, recolor_adds)
            if recolored is not None and compute_mechanical_clutch_components(recolored)[0] == 1:
                work_asm = recolored

    return work_asm


def _try_attach_pre_spiked_nose_propeller(
    assembly: Any,
    *,
    kernel: Any,
    foundation_str: str,
    lic_arg: str,
) -> Any:
    """
    Track `A2b`: Under `FULL_COMPILED_CATALOG` (`lic_arg == "all"`), attach `87087 + 2479`
    at the forward nose tip of twin-deck propeller aircraft (`biplane`) using the pre-spiked
    `O(1)` relative `LDUFrame` (`rot_id=10` -> `rot_id=7`, `z_min >= 4 LDU`, `<= 0.5 LDU` `.dat` gap).
    """
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
    from topo_brick.interface.ldu_frames import LDUFrame

    if lic_arg != "all" or assembly is None or assembly.num_parts == 0:
        return assembly

    quarantined = {m.lower() for m in get_quarantined_mold_ids()}
    if "87087" in quarantined or "2479" in quarantined:
        return assembly

    all_boxes = [b for pl in assembly.placed_parts.values() for b in pl.world_boxes]
    if not all_boxes:
        return assembly
    xmin_all = min(int(b.xmin) for b in all_boxes)
    xmax_all = max(int(b.xmax) for b in all_boxes)
    ymin_all = min(int(b.ymin) for b in all_boxes)
    x_mid = 0.5 * float(xmin_all + xmax_all)

    has_upper_wing = any(
        int(b.zmin) >= 88 and (int(b.xmax) < int(x_mid - 60) or int(b.xmin) > int(x_mid + 60))
        for b in all_boxes
    )
    if not has_upper_wing:
        return assembly

    base_candidates: List[Any] = [assembly]
    nose_caps = [
        (int(min(b.ymin for b in pl.world_boxes)), -int(max(b.zmax for b in pl.world_boxes)), int(iid))
        for iid, pl in assembly.placed_parts.items()
        if min(int(b.ymin) for b in pl.world_boxes) <= ymin_all + 40
        and max(int(b.zmin) for b in pl.world_boxes) >= 48
        and abs(0.5 * (min(b.xmin for b in pl.world_boxes) + max(b.xmax for b in pl.world_boxes)) - x_mid) <= 30.0
    ]
    nose_caps.sort()
    for _ny, _nz, cap_iid in nose_caps[:2]:
        stripped = _rebuild_assembly_replacing_parts(assembly, {cap_iid}, [])
        if stripped is not None and compute_mechanical_clutch_components(stripped)[0] == 1:
            base_candidates.append(stripped)

    from topo_brick.api import export_certificate_artifact, verify_certificate_independently
    from mixer_architect.verification.semantic_checks import check_bilateral_wingspan_aspect

    for base_asm in base_candidates:
        mated = _extract_mated_port_keys(base_asm)
        stud_positions: List[Tuple[int, float, int, int, int]] = []
        for iid, pl in base_asm.placed_parts.items():
            spec = COMBINED_BRICK_CATALOG.get(pl.part_id)
            if spec is None:
                continue
            for p in spec.ports:
                if int(p.connector_type) == 0 and int(p.polarity) == 1 and (int(iid), int(p.port_id)) not in mated:
                    wf = pl.pose.compose(p.local_frame)
                    sx, sy, sz = int(wf.pos[0]), int(wf.pos[1]), int(wf.pos[2])
                    if sz >= 48 and sy <= ymin_all + 60 and abs(float(sx) - x_mid) <= 25.0:
                        stud_positions.append((sy, abs(float(sx) - x_mid), -sz, sx, sz))
        stud_positions.sort()

        for sy, _dx, _neg_sz, sx, sz in stud_positions[:4]:
            pose_87 = LDUFrame(10, (sx, sy, sz))
            for prop_rot, prop_dx, prop_dz in ((13, 40, 16), (13, 0, 16), (7, 0, 56)):
                pose_2479 = LDUFrame(prop_rot, (sx + prop_dx, sy - 14, sz + prop_dz))
                t2 = _try_atomic_swap(
                    base_asm,
                    set(),
                    [
                        ("87087", pose_87, False, 72, 2),
                        ("2479", pose_2479, False, 72, 1),
                    ],
                )
                if t2 is None:
                    continue
                last_iid = max(int(k) for k in t2.placed_parts.keys())
                p_boxes = t2.placed_parts[last_iid].world_boxes
                pz0 = min(int(b.zmin) for b in p_boxes)
                pz1 = max(int(b.zmax) for b in p_boxes)
                py0 = min(int(b.ymin) for b in p_boxes)
                if (pz1 - pz0) < 80 or pz0 < 4 or py0 > ymin_all + 10:
                    continue
                ok_span, _msg_span, span_ratio = check_bilateral_wingspan_aspect(t2)
                if not ok_span or span_ratio < 5.0:
                    continue
                canon = canonicalize_monotone_assembly_and_trace(t2, kernel, foundation_str)
                if canon is None or canon[0].num_parts != t2.num_parts:
                    continue
                c_asm, c_tr = canon
                certs_p = kernel.certify(
                    c_asm,
                    verify_prefix=True,
                    verify_insertion=True,
                    execution_trace=c_tr,
                    foundation_policy=foundation_str,
                )
                indep_p = verify_certificate_independently(
                    export_certificate_artifact(c_asm, certs_p, execution_trace=c_tr, foundation_policy=foundation_str)
                )
                if not indep_p.all_obligations_met:
                    continue
                dchk = verify_delivered_mpd_dat_and_joints(
                    c_asm.to_ldraw_mpd("prop_check.ldr"),
                    assembly=c_asm,
                )
                if dchk.passed and dchk.max_joint_gap_ldu <= 0.5:
                    return c_asm

    return assembly


def refine_open_catalog_aircraft_realization(
    *,
    real_res: Any,
    kernel: Any,
    eff_foundation: FoundationPolicySpec,
    cand_ledger: Optional[SceneInventoryLedger],
    lic_arg: str,
) -> Any:
    """
    Run `Phase A2a` + `Phase A2b` aerospace resurfacing on `OPEN_CATALOG` `VEHICLE_AIRCRAFT` builds
    and re-certify geometry, static equilibrium, prefix stability, `-Z` insertion, single-component
    clutch, and `<= 0.5 LDU` official `.dat` joint seating. Falls back cleanly to `real_res` if any
    invariant fails.
    """
    if real_res is None or real_res.assembly.num_parts == 0:
        return real_res
    if cand_ledger is None or cand_ledger.mode != "OPEN_CATALOG":
        return real_res

    f_str = eff_foundation.to_kernel_value()
    sculpted_asm = refine_aircraft_vertical_sculpting(real_res.assembly, lic_arg=lic_arg)
    sculpted_asm = _try_attach_pre_spiked_nose_propeller(
        sculpted_asm,
        kernel=kernel,
        foundation_str=f_str,
        lic_arg=lic_arg,
    )
    if sculpted_asm is real_res.assembly:
        return real_res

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
        canon_asm.to_ldraw_mpd("aircraft_cert_check.ldr"),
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
