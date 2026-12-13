"""
Table-Excluded Single-Component Mechanical Clutch Reconciler & Orphan Support Pruner
(`src/mixer_architect/planner/clutch_stitcher.py`, Issue #15).

Ensures generated `Route A` and `Route B` assemblies form a single mechanically connected
brick clutch graph (`clutch_component_count == 1` over `matched_port_pairs`, excluding `z = 0`
table contact) without modifying verbatim `vendor/topo_brick/`:

  1. Prunes decoupled / non-load-bearing `minimal_permanent_pillars` ground fragments
     (e.g. freestanding poles or isolated `z = 0` bricks with zero upper clutch engagement)
     when removing them keeps static equilibrium certified.
  2. Applies 100% volume- and silhouette-preserving 2D coplanar seam-patch re-tiling across
     flush stack-bond wall, corner, and slab seams (converting stack bond into interlocking
     LEGO running bond while conserving finite colored stock).
  3. Places minimal collision-free exposed-port tie plates/bricks across remaining adjacent
     component seams outside `forbidden_support_boxes`.
  4. Rebuilds a certified `-Z` monotone-insertable, prefix-stable `AssemblyState` + `ExecutionTrace`.
"""

from __future__ import annotations

from dataclasses import replace as _dc_replace
from typing import Any, Dict, List, Optional, Set, Tuple

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.verification.ldraw_datum_guard import (
    compute_mechanical_clutch_components,
    get_quarantined_mold_ids,
    verify_delivered_mpd_dat_and_joints,
)

# Plain single-box rectangular bricks (dz = 24 LDU) & plates (dz = 8 LDU) safe for coplanar cell re-tiling
# (excludes SNOT/side-stud molds like 30414 so side-mounted plates never lose their ports).
_PLAIN_BRICK_DIMS_STUDS: Tuple[Tuple[str, int, int], ...] = (
    ("3001", 2, 4),
    ("3002", 2, 3),
    ("2456", 2, 6),
    ("3003", 2, 2),
    ("3010", 1, 4),
    ("3622", 1, 3),
    ("3004", 1, 2),
    ("3009", 1, 6),
    ("3005", 1, 1),
)
_PLAIN_PLATE_DIMS_STUDS: Tuple[Tuple[str, int, int], ...] = (
    ("3032", 4, 6),
    ("3031", 4, 4),
    ("3034", 2, 8),
    ("3795", 2, 6),
    ("3020", 2, 4),
    ("3021", 2, 3),
    ("11212", 3, 3),
    ("3022", 2, 2),
    ("3460", 1, 8),
    ("3666", 1, 6),
    ("3710", 1, 4),
    ("3623", 1, 3),
    ("3023", 1, 2),
    ("3024", 1, 1),
    ("6141", 1, 1),
)
_PLAIN_TILE_DIMS_STUDS: Tuple[Tuple[str, int, int], ...] = (
    ("3068b", 2, 2),
    ("2431", 1, 4),
    ("63864", 1, 3),
    ("3069b", 1, 2),
    ("6636", 1, 6),
    ("3070b", 1, 1),
)
_PLAIN_BRICK_MOLD_SET = frozenset(m for m, _, _ in _PLAIN_BRICK_DIMS_STUDS)
_PLAIN_PLATE_MOLD_SET = frozenset(m for m, _, _ in _PLAIN_PLATE_DIMS_STUDS)
_PLAIN_TILE_MOLD_SET = frozenset(m for m, _, _ in _PLAIN_TILE_DIMS_STUDS)
_PLAIN_RECT_MOLD_SET = _PLAIN_BRICK_MOLD_SET | _PLAIN_PLATE_MOLD_SET
_TIE_BRIDGE_MOLDS: Tuple[str, ...] = (
    "3023",
    "3022",
    "3623",
    "3710",
    "3021",
    "3020",
    "3666",
    "3004",
    "3003",
    "3622",
    "3010",
    "3001",
)


def _boxes_overlap_strict(a: Any, b: Any) -> bool:
    return (
        min(a.xmax, b.xmax) > max(a.xmin, b.xmin)
        and min(a.ymax, b.ymax) > max(a.ymin, b.ymin)
        and min(a.zmax, b.zmax) > max(a.zmin, b.zmin)
    )


def _min_box_dist_ldu(boxes_a: Tuple[Any, ...], boxes_b: Tuple[Any, ...]) -> float:
    best = 1e18
    for a in boxes_a:
        for b in boxes_b:
            dx = max(0, a.xmin - b.xmax, b.xmin - a.xmax)
            dy = max(0, a.ymin - b.ymax, b.ymin - a.ymax)
            dz = max(0, a.zmin - b.zmax, b.zmin - a.zmax)
            d2 = float(dx * dx + dy * dy + dz * dz)
            if d2 < best:
                best = d2
                if best == 0.0:
                    return 0.0
    return float(best**0.5)


def _compute_remaining_stock(
    assembly: Any,
    cand_ledger: Optional[SceneInventoryLedger],
) -> Tuple[Optional[Dict[Tuple[str, int], int]], Optional[Dict[str, int]]]:
    """Return `(rem_colored_counts, rem_shape_counts)`; both `None` under `OPEN_CATALOG`."""
    if cand_ledger is None or cand_ledger.mode == "OPEN_CATALOG":
        return None, None
    quar = {m.lower() for m in get_quarantined_mold_ids()}
    if cand_ledger.mode == "FINITE_COLORED":
        used_c: Dict[Tuple[str, int], int] = {}
        for pl in assembly.placed_parts.values():
            k = (str(pl.part_id), int(getattr(pl, "color_id", 15)))
            used_c[k] = used_c.get(k, 0) + 1
        rem_c: Dict[Tuple[str, int], int] = {}
        rem_s: Dict[str, int] = {}
        for k_str, tot_q in cand_ledger.usable_under_policy.items():
            if ":" not in k_str:
                continue
            pid, cid_s = k_str.rsplit(":", 1)
            if pid.lower() in quar:
                continue
            cid = int(cid_s)
            avail = int(tot_q) - int(cand_ledger.used.get(k_str, 0)) - used_c.get((pid, cid), 0)
            if avail > 0:
                rem_c[(pid, cid)] = avail
                rem_s[pid] = rem_s.get(pid, 0) + avail
        return rem_c, rem_s

    used_sh: Dict[str, int] = {}
    for pl in assembly.placed_parts.values():
        pid = str(pl.part_id)
        used_sh[pid] = used_sh.get(pid, 0) + 1
    rem_s2 = {
        pid: int(tot_q) - int(cand_ledger.used.get(pid, 0)) - used_sh.get(pid, 0)
        for pid, tot_q in cand_ledger.usable_under_policy.items()
        if pid.lower() not in quar
        and (int(tot_q) - int(cand_ledger.used.get(pid, 0)) - used_sh.get(pid, 0)) > 0
    }
    return None, rem_s2


def _pose_for_plain_rect_box(
    part_id: str,
    xmin: int,
    ymin: int,
    zmin: int,
    xmax: int,
    ymax: int,
    zmax: int,
) -> Optional[Any]:
    """Find exact `LDUFrame(rot_id, pos)` placing `part_id` onto `(xmin, ymin, zmin, xmax, ymax, zmax)`."""
    from topo_brick.interface.brick_catalog import get_brick_primitive
    from topo_brick.interface.ldu_frames import C4_Z_ROT_IDS, LDUFrame

    prim = get_brick_primitive(part_id)
    if len(prim.hull_boxes) != 1:
        return None
    target_tup = (xmin, ymin, zmin, xmax, ymax, zmax)
    hb0 = prim.hull_boxes[0]
    for rot_id in C4_Z_ROT_IDS[:2]:
        f0 = LDUFrame(rot_id, (0, 0, 0))
        rb = hb0.transform(f0)
        dx = xmin - rb.xmin
        dy = ymin - rb.ymin
        dz = zmin - rb.zmin
        pose = LDUFrame(rot_id, (dx, dy, dz))
        wb = hb0.transform(pose)
        if (wb.xmin, wb.ymin, wb.zmin, wb.xmax, wb.ymax, wb.zmax) == target_tup:
            return pose
    return None


def _rebuild_assembly_replacing_parts(
    assembly: Any,
    remove_iids: Set[int],
    add_specs: List[Tuple[str, Any, bool, int]],
) -> Optional[Any]:
    """Clone `assembly` dropping `remove_iids` and adding `(part_id, pose, is_grounded, color_id)` entries."""
    from topo_brick.interface.port_manifold import AssemblyState

    sim = AssemblyState()
    kept = [
        (int(iid), pl)
        for iid, pl in sorted(assembly.placed_parts.items())
        if int(iid) not in remove_iids
    ]
    try:
        for _iid, pl in kept:
            is_gr = bool(pl.is_grounded and min(b.zmin for b in pl.world_boxes) <= 0)
            sim.place_root_part(
                pl.part_id,
                pl.pose,
                is_grounded=is_gr,
                color_id=int(getattr(pl, "color_id", 15)),
            )
        for pid, pose, is_gr, cid in add_specs:
            sim.place_root_part(pid, pose, is_grounded=bool(is_gr), color_id=int(cid))
    except ValueError:
        return None
    return sim


def _has_2d_face_contact(boxes_a: Tuple[Any, ...], boxes_b: Tuple[Any, ...]) -> bool:
    """Return True if any box pair shares a >= 8x6 LDU 2D vertical or horizontal face."""
    for a in boxes_a:
        for b in boxes_b:
            ox = min(a.xmax, b.xmax) - max(a.xmin, b.xmin)
            oy = min(a.ymax, b.ymax) - max(a.ymin, b.ymin)
            oz = min(a.zmax, b.zmax) - max(a.zmin, b.zmin)
            if (abs(a.xmax - b.xmin) <= 0.5 or abs(b.xmax - a.xmin) <= 0.5) and oy >= 8.0 and oz >= 6.0:
                return True
            if (abs(a.ymax - b.ymin) <= 0.5 or abs(b.ymax - a.ymin) <= 0.5) and ox >= 8.0 and oz >= 6.0:
                return True
            if (abs(a.zmax - b.zmin) <= 0.5 or abs(b.zmax - a.zmin) <= 0.5) and ox >= 8.0 and oy >= 8.0:
                return True
    return False


def _prune_decoupled_minor_islands(
    assembly: Any,
    *,
    kernel: Any,
    adapter: KernelCapabilityAdapter,
    foundation_str: str,
    max_island_parts: int = 4,
    max_island_fraction: float = 0.12,
    require_detached_or_unloaded: bool = True,
) -> Tuple[Any, bool]:
    """Prune minor secondary islands that carry zero load for `C_main` while keeping equilibrium stable."""
    changed = False
    cur_asm = assembly
    total_parts = assembly.num_parts

    for _pass_idx in range(12):
        cnt, comps = compute_mechanical_clutch_components(cur_asm)
        if cnt <= 1:
            break
        main_set = set(comps[0])
        main_boxes = tuple(
            b for i in main_set if i in cur_asm.placed_parts for b in cur_asm.placed_parts[i].world_boxes
        )
        pruned_this_round = False

        for comp in comps[1:]:
            if len(comp) > max_island_parts or len(comp) > max(1, int(max_island_fraction * total_parts)):
                continue
            comp_boxes = tuple(
                b for i in comp if i in cur_asm.placed_parts for b in cur_asm.placed_parts[i].world_boxes
            )
            if not comp_boxes:
                continue
            if require_detached_or_unloaded:
                supports_main_vertically = False
                for cb in comp_boxes:
                    for mb in main_boxes:
                        if abs(cb.zmax - mb.zmin) <= 0.5:
                            if min(cb.xmax, mb.xmax) - max(cb.xmin, mb.xmin) > 1.0 and min(cb.ymax, mb.ymax) - max(cb.ymin, mb.ymin) > 1.0:
                                supports_main_vertically = True
                                break
                    if supports_main_vertically:
                        break
                # Preserve flush 2D wall/slab neighbors for Pass 2/3 coplanar re-tiling; prune detached or 1D knife-edge islands
                if supports_main_vertically or _has_2d_face_contact(comp_boxes, main_boxes):
                    continue

            trial = _rebuild_assembly_replacing_parts(cur_asm, set(comp), [])
            if trial is None or trial.num_parts == 0:
                continue
            if adapter.evaluate_warm_equilibrium(trial, foundation_policy=foundation_str, kernel=kernel).is_stable:
                cur_asm = trial
                changed = True
                pruned_this_round = True
                break

        if not pruned_this_round:
            break

    return cur_asm, changed


def _solve_seam_crossing_patch_tiling(
    cells_main: Set[Tuple[int, int]],
    cells_other: Set[Tuple[int, int]],
    dz: int,
    x_orig: int,
    y_orig: int,
    z0: int,
    max_parts: int,
    avail_col: Optional[Dict[Tuple[str, int], int]],
    avail_shp: Optional[Dict[str, int]],
    pref_color: int,
    *,
    require_crossing: bool = True,
    catalog_override: Optional[Tuple[Tuple[str, int, int], ...]] = None,
) -> Optional[List[Tuple[str, Any, bool, int]]]:
    """
    Exact backtracking tiler over a tiny 2D `20x20 LDU` stud-cell patch (`<= 16` cells) at `[z0, z0+dz]`,
    returning a list of `(part_id, pose, is_grounded, color_id)`. When `require_crossing=True`, at least
    one placed brick must cover `>= 1` cell in `cells_main` AND `>= 1` cell in `cells_other`.
    Note: mutates `avail_col` / `avail_shp` in-place when a solution is found!
    """
    from topo_brick.interface.brick_catalog import is_known_part_id

    all_cells = sorted(cells_main | cells_other)
    if len(all_cells) < (2 if require_crossing else 1) or len(all_cells) > 16:
        return None
    raw_catalog = (
        catalog_override
        if catalog_override is not None
        else (_PLAIN_BRICK_DIMS_STUDS if dz == 24 else (_PLAIN_PLATE_DIMS_STUDS if dz == 8 else ()))
    )
    quar = {m.lower() for m in get_quarantined_mold_ids()}
    catalog = tuple((pid, w_s, l_s) for pid, w_s, l_s in raw_catalog if pid.lower() not in quar and is_known_part_id(pid))
    if not catalog:
        return None

    rem_c = dict(avail_col) if avail_col is not None else None
    rem_s = dict(avail_shp) if avail_shp is not None else None
    is_gr = z0 <= 0

    def _pick_color_for_mold(pid: str) -> Optional[int]:
        if rem_c is not None:
            if rem_c.get((pid, pref_color), 0) > 0:
                return pref_color
            opts = sorted(((q, c) for (p2, c), q in rem_c.items() if p2 == pid and q > 0), reverse=True)
            return opts[0][1] if opts else None
        if rem_s is not None:
            return pref_color if rem_s.get(pid, 0) > 0 else None
        return pref_color

    cell_set = set(all_cells)
    placements_for_anchor: Dict[Tuple[int, int], List[Tuple[int, str, Tuple[Tuple[int, int], ...], bool]]] = {}
    for anchor in all_cells:
        ax, ay = anchor
        opts_a = []
        for pid, w_s, l_s in catalog:
            orientations = ((w_s, l_s), (l_s, w_s)) if w_s != l_s else ((w_s, l_s),)
            for nx_b, ny_b in orientations:
                cov = tuple((ax + dx, ay + dy) for dx in range(nx_b) for dy in range(ny_b))
                if all(c in cell_set for c in cov):
                    crosses = (not require_crossing) or (
                        any(c in cells_main for c in cov) and any(c in cells_other for c in cov)
                    )
                    score = (0 if crosses else 1, -(nx_b * ny_b))
                    opts_a.append((score, pid, cov, crosses))
        opts_a.sort(key=lambda t: t[0])
        placements_for_anchor[anchor] = [(len(cov), pid, cov, cr) for _sc, pid, cov, cr in opts_a]

    chosen: List[Tuple[str, Tuple[Tuple[int, int], ...], int]] = []

    def _backtrack(uncovered: Set[Tuple[int, int]], has_crossed: bool) -> bool:
        if not uncovered:
            return has_crossed or (not require_crossing)
        if len(chosen) >= max_parts:
            return False
        first = min(uncovered)
        for _area, pid, cov, cr in placements_for_anchor.get(first, ()):
            if not all(c in uncovered for c in cov):
                continue
            cid = _pick_color_for_mold(pid)
            if cid is None:
                continue
            if rem_c is not None:
                rem_c[(pid, cid)] -= 1
            if rem_s is not None:
                rem_s[pid] -= 1
            chosen.append((pid, cov, cid))
            if _backtrack(uncovered - set(cov), has_crossed or cr):
                return True
            chosen.pop()
            if rem_c is not None:
                rem_c[(pid, cid)] += 1
            if rem_s is not None:
                rem_s[pid] += 1
        return False

    if not _backtrack(set(all_cells), False):
        return None

    out_specs: List[Tuple[str, Any, bool, int]] = []
    for pid, cov, cid in chosen:
        xs = [c[0] for c in cov]
        ys = [c[1] for c in cov]
        bx0 = x_orig + min(xs) * 20
        by0 = y_orig + min(ys) * 20
        bx1 = x_orig + (max(xs) + 1) * 20
        by1 = y_orig + (max(ys) + 1) * 20
        pose = _pose_for_plain_rect_box(pid, bx0, by0, z0, bx1, by1, z0 + dz)
        if pose is None:
            return None
        out_specs.append((pid, pose, is_gr, cid))

    if avail_col is not None and rem_c is not None:
        avail_col.clear()
        avail_col.update(rem_c)
    if avail_shp is not None and rem_s is not None:
        avail_shp.clear()
        avail_shp.update(rem_s)
    return out_specs


def _classify_repartitionable_single_box_parts(
    assembly: Any,
) -> Dict[int, str]:
    """
    Classify parts in `assembly` eligible for volume-exact `20x20` stud-cell re-tiling:
      - `"BRICK"`: `dz == 24` plain brick or upright SNOT brick with zero mated lateral side ports.
      - `"PLATE"`: `dz == 8` plain plate or upright SNOT plate with zero mated lateral side ports.
      - `"TILE"`: `dz == 8` smooth tile (`3070b`, `3069b`, `2431`, `3068b`, etc.) with zero upper ports.
    """
    from topo_brick.interface.brick_catalog import ConnectorType, get_brick_primitive

    valid_studs = (ConnectorType.STANDARD_STUD, ConnectorType.HOLLOW_STUD)
    mated_ports_by_iid: Dict[int, Set[int]] = {}
    for ga, gb in assembly.matched_port_pairs.items():
        mated_ports_by_iid.setdefault(int(ga[0]), set()).add(int(ga[1]))
        mated_ports_by_iid.setdefault(int(gb[0]), set()).add(int(gb[1]))

    out: Dict[int, str] = {}
    for iid_raw, pl in assembly.placed_parts.items():
        iid = int(iid_raw)
        if len(pl.world_boxes) != 1:
            continue
        wb = pl.world_boxes[0]
        dx = wb.xmax - wb.xmin
        dy = wb.ymax - wb.ymin
        dz = wb.zmax - wb.zmin
        if dx < 20 or dy < 20 or dx % 20 != 0 or dy % 20 != 0 or dz not in (8, 24):
            continue
        pid_low = str(pl.part_id).lower()
        if pid_low in _PLAIN_BRICK_MOLD_SET and dz == 24:
            out[iid] = "BRICK"
            continue
        if pid_low in _PLAIN_PLATE_MOLD_SET and dz == 8:
            out[iid] = "PLATE"
            continue
        if pid_low in _PLAIN_TILE_MOLD_SET and dz == 8:
            out[iid] = "TILE"
            continue

        # Check upright single-box SNOT bricks/plates (`87087`, `11211`, `30414`, etc.): eligible iff
        # every active mated port on `iid` is strictly vertical `(0, 0, 1)` standard/hollow stud!
        prim = get_brick_primitive(pl.part_id)
        used_pidxs = mated_ports_by_iid.get(iid, set())
        all_vertical_studs = True
        for pidx in used_pidxs:
            if pidx >= len(prim.ports):
                all_vertical_studs = False
                break
            pt = prim.ports[pidx]
            wf = pl.pose.compose(pt.local_frame)
            if pt.connector_type not in valid_studs or wf.z_axis != (0, 0, 1):
                all_vertical_studs = False
                break
        if all_vertical_studs:
            out[iid] = "BRICK" if dz == 24 else "PLATE"
    return out


def _repartition_coplanar_seams(
    assembly: Any,
    cand_ledger: Optional[SceneInventoryLedger],
) -> Tuple[Any, bool]:
    """
    Pass 2: Volume-exact 2D coplanar seam-patch re-tiling across:
      (a) Same-layer `[z0, z1]` bricks, plates, and smooth tiles (including side-unmated SNOT bricks), and
      (b) Cross-course stepped seams where a `24 LDU` brick `[z0, z0+24]` abuts an `8 LDU` plate `[zp, zp+8]`
          (`zp in {z0, z0+8, z0+16}`), splitting the brick into 3 plate layers and interlocking `[zp, zp+8]`.
    """
    cur_asm = assembly
    any_changed = False

    for _round in range(18):
        cnt, comps = compute_mechanical_clutch_components(cur_asm)
        if cnt <= 1:
            break
        comp_of: Dict[int, int] = {}
        for c_idx, c_tup in enumerate(comps):
            for iid in c_tup:
                comp_of[iid] = c_idx

        kinds = _classify_repartitionable_single_box_parts(cur_asm)

        # (a) Same-layer `[z0, z1]` coplanar re-tiling (bricks, plates, or smooth cap tiles)
        by_layer: Dict[Tuple[str, int, int, int, int], List[Tuple[int, Any, Any]]] = {}
        for iid, kind in sorted(kinds.items()):
            pl = cur_asm.placed_parts[iid]
            wb = pl.world_boxes[0]
            by_layer.setdefault((kind, wb.zmin, wb.zmax, wb.xmin % 20, wb.ymin % 20), []).append((iid, pl, wb))

        merged_in_round = False
        sorted_layers = sorted(
            by_layer.items(),
            key=lambda kv: (0 if kv[0][0] != "TILE" else 1, 0 if kv[0][1] > 0 else 1, kv[0][1]),
        )
        for (kind, z0, z1, x_mod, y_mod), items in sorted_layers:
            dz = z1 - z0
            cat_ovr = _PLAIN_TILE_DIMS_STUDS if kind == "TILE" else None
            for _idx_a, (ia, pla, ba) in enumerate(items):
                ca = comp_of.get(ia, 0)
                flush_peers: List[Tuple[int, Any, Any]] = []
                for ib, plb, bb in items:
                    if ib == ia or comp_of.get(ib, 0) == ca:
                        continue
                    ox = min(ba.xmax, bb.xmax) - max(ba.xmin, bb.xmin)
                    oy = min(ba.ymax, bb.ymax) - max(ba.ymin, bb.ymin)
                    if (ox == 0 and oy >= 20) or (oy == 0 and ox >= 20):
                        flush_peers.append((ib, plb, bb))
                if not flush_peers:
                    continue

                patch_candidates: List[List[Tuple[int, Any, Any]]] = [[(ia, pla, ba), fp] for fp in flush_peers[:4]]
                if len(flush_peers) >= 2:
                    patch_candidates.append([(ia, pla, ba), flush_peers[0], flush_peers[1]])

                for patch in patch_candidates:
                    cells_a: Set[Tuple[int, int]] = set()
                    cells_b: Set[Tuple[int, int]] = set()
                    rem_iids = {p[0] for p in patch}
                    for p_idx, (_piid, _ppl, pb) in enumerate(patch):
                        gx0, gx1 = (pb.xmin - x_mod) // 20, (pb.xmax - x_mod) // 20
                        gy0, gy1 = (pb.ymin - y_mod) // 20, (pb.ymax - y_mod) // 20
                        tgt_set = cells_a if p_idx == 0 else cells_b
                        for gx in range(gx0, gx1):
                            for gy in range(gy0, gy1):
                                tgt_set.add((gx, gy))
                    if len(cells_a) + len(cells_b) > 16:
                        continue

                    rem_c, rem_s = _compute_remaining_stock(cur_asm, cand_ledger)
                    if rem_c is not None:
                        for _piid, ppl, _pb in patch:
                            pk = (str(ppl.part_id), int(getattr(ppl, "color_id", 15)))
                            rem_c[pk] = rem_c.get(pk, 0) + 1
                    if rem_s is not None:
                        for _piid, ppl, _pb in patch:
                            rem_s[str(ppl.part_id)] = rem_s.get(str(ppl.part_id), 0) + 1

                    sol = _solve_seam_crossing_patch_tiling(
                        cells_main=cells_a,
                        cells_other=cells_b,
                        dz=dz,
                        x_orig=x_mod,
                        y_orig=y_mod,
                        z0=z0,
                        max_parts=len(patch) + 2,
                        avail_col=rem_c,
                        avail_shp=rem_s,
                        pref_color=int(getattr(pla, "color_id", 15)),
                        catalog_override=cat_ovr,
                    )
                    if sol is None:
                        continue
                    trial_asm = _rebuild_assembly_replacing_parts(cur_asm, rem_iids, sol)
                    if trial_asm is None:
                        continue
                    new_cnt, _ = compute_mechanical_clutch_components(trial_asm)
                    if new_cnt < cnt:
                        cur_asm = trial_asm
                        any_changed = True
                        merged_in_round = True
                        break
                if merged_in_round:
                    break
            if merged_in_round:
                break

        if merged_in_round:
            continue

        # (b) Cross-course stepped seam: `24 LDU` BRICK `[z0, z0+24]` abutting `8 LDU` PLATE `[zp, zp+8]`
        bricks_list = [(iid, cur_asm.placed_parts[iid], cur_asm.placed_parts[iid].world_boxes[0]) for iid, k in sorted(kinds.items()) if k == "BRICK"]
        plates_list = [(iid, cur_asm.placed_parts[iid], cur_asm.placed_parts[iid].world_boxes[0]) for iid, k in sorted(kinds.items()) if k == "PLATE"]

        for ia, pla, ba in bricks_list:
            ca = comp_of.get(ia, 0)
            x_mod, y_mod = ba.xmin % 20, ba.ymin % 20
            z0 = ba.zmin
            for ib, plb, bb in plates_list:
                if comp_of.get(ib, 0) == ca:
                    continue
                if bb.xmin % 20 != x_mod or bb.ymin % 20 != y_mod:
                    continue
                zp = bb.zmin
                if zp not in (z0, z0 + 8, z0 + 16):
                    continue
                ox = min(ba.xmax, bb.xmax) - max(ba.xmin, bb.xmin)
                oy = min(ba.ymax, bb.ymax) - max(ba.ymin, bb.ymin)
                if not ((ox == 0 and oy >= 20) or (oy == 0 and ox >= 20)):
                    continue

                cells_a = {
                    (gx, gy)
                    for gx in range((ba.xmin - x_mod) // 20, (ba.xmax - x_mod) // 20)
                    for gy in range((ba.ymin - y_mod) // 20, (ba.ymax - y_mod) // 20)
                }
                cells_b = {
                    (gx, gy)
                    for gx in range((bb.xmin - x_mod) // 20, (bb.xmax - x_mod) // 20)
                    for gy in range((bb.ymin - y_mod) // 20, (bb.ymax - y_mod) // 20)
                }
                if len(cells_a) > 8 or len(cells_a) + len(cells_b) > 16:
                    continue

                rem_c, rem_s = _compute_remaining_stock(cur_asm, cand_ledger)
                if rem_c is not None:
                    for ppl in (pla, plb):
                        pk = (str(ppl.part_id), int(getattr(ppl, "color_id", 15)))
                        rem_c[pk] = rem_c.get(pk, 0) + 1
                if rem_s is not None:
                    for ppl in (pla, plb):
                        rem_s[str(ppl.part_id)] = rem_s.get(str(ppl.part_id), 0) + 1

                pref_c_a = int(getattr(pla, "color_id", 15))
                sol_cross = _solve_seam_crossing_patch_tiling(
                    cells_main=cells_a,
                    cells_other=cells_b,
                    dz=8,
                    x_orig=x_mod,
                    y_orig=y_mod,
                    z0=zp,
                    max_parts=4,
                    avail_col=rem_c,
                    avail_shp=rem_s,
                    pref_color=pref_c_a,
                    require_crossing=True,
                )
                if sol_cross is None:
                    continue

                all_plate_specs = list(sol_cross)
                other_layers_ok = True
                for z_oth in (z0, z0 + 8, z0 + 16):
                    if z_oth == zp:
                        continue
                    sol_oth = _solve_seam_crossing_patch_tiling(
                        cells_main=cells_a,
                        cells_other=set(),
                        dz=8,
                        x_orig=x_mod,
                        y_orig=y_mod,
                        z0=z_oth,
                        max_parts=3,
                        avail_col=rem_c,
                        avail_shp=rem_s,
                        pref_color=pref_c_a,
                        require_crossing=False,
                    )
                    if sol_oth is None:
                        other_layers_ok = False
                        break
                    all_plate_specs.extend(sol_oth)
                if not other_layers_ok:
                    continue

                trial_asm = _rebuild_assembly_replacing_parts(cur_asm, {ia, ib}, all_plate_specs)
                if trial_asm is None:
                    continue
                new_cnt, _ = compute_mechanical_clutch_components(trial_asm)
                if new_cnt < cnt:
                    cur_asm = trial_asm
                    any_changed = True
                    merged_in_round = True
                    break
            if merged_in_round:
                break

        if not merged_in_round:
            break

    return cur_asm, any_changed


def _bridge_exposed_ports_with_tie_plates(
    assembly: Any,
    *,
    cand_ledger: Optional[SceneInventoryLedger],
    forbidden_tb: Tuple[Any, ...],
) -> Tuple[Any, bool]:
    """Pass 3: Bridge remaining adjacent components via exposed coplanar `+Z` studs or `-Z` tubes."""
    from topo_brick.interface.brick_catalog import (
        ConnectorType,
        PortPolarity,
        get_brick_primitive,
    )
    from topo_brick.interface.ldu_frames import C4_Z_ROT_IDS, LDUFrame

    cur_asm = assembly
    any_changed = False
    valid_stud_types = (ConnectorType.STANDARD_STUD, ConnectorType.HOLLOW_STUD)

    for _step in range(16):
        cnt, comps = compute_mechanical_clutch_components(cur_asm)
        if cnt <= 1:
            break
        main_set = set(comps[0])
        rem_c, rem_s = _compute_remaining_stock(cur_asm, cand_ledger)

        avail_molds: List[str] = []
        for mid in _TIE_BRIDGE_MOLDS:
            if rem_c is not None:
                if any(p == mid and q > 0 for (p, _c), q in rem_c.items()):
                    avail_molds.append(mid)
            elif rem_s is not None:
                if rem_s.get(mid, 0) > 0:
                    avail_molds.append(mid)
            else:
                avail_molds.append(mid)
        if not avail_molds:
            break

        used_ports = set(cur_asm.matched_port_pairs.keys()) | set(cur_asm.matched_port_pairs.values())
        up_main: Dict[int, List[Tuple[Tuple[int, int, int], int]]] = {}
        up_other: Dict[int, List[Tuple[Tuple[int, int, int], int]]] = {}
        dn_main: Dict[int, List[Tuple[Tuple[int, int, int], int]]] = {}
        dn_other: Dict[int, List[Tuple[Tuple[int, int, int], int]]] = {}

        for iid, pl in sorted(cur_asm.placed_parts.items()):
            prim = get_brick_primitive(pl.part_id)
            in_main = int(iid) in main_set
            for pidx, pt in enumerate(prim.ports):
                if (int(iid), pidx) in used_ports:
                    continue
                wf = pl.pose.compose(pt.local_frame)
                pos_i = (int(round(wf.pos[0])), int(round(wf.pos[1])), int(round(wf.pos[2])))
                if pt.polarity == PortPolarity.STUD and pt.connector_type in valid_stud_types and wf.z_axis == (0, 0, 1):
                    (up_main if in_main else up_other).setdefault(pos_i[2], []).append((pos_i, int(iid)))
                elif (
                    pt.polarity == PortPolarity.ANTI_STUD
                    and pt.connector_type in valid_stud_types
                    and wf.z_axis == (0, 0, 1)
                    and pos_i[2] >= 8
                ):
                    (dn_main if in_main else dn_other).setdefault(pos_i[2], []).append((pos_i, int(iid)))

        candidates_pairs: List[Tuple[float, str, Tuple[int, int, int], int, Tuple[int, int, int], int]] = []
        for z_k, m_list in up_main.items():
            for p_m, iid_m in m_list:
                for p_o, iid_o in up_other.get(z_k, ()):
                    dxy = float(((p_m[0] - p_o[0]) ** 2 + (p_m[1] - p_o[1]) ** 2) ** 0.5)
                    if 18.0 <= dxy <= 115.0:
                        candidates_pairs.append((dxy, "ON_STUDS", p_m, iid_m, p_o, iid_o))
        for z_k, m_list in dn_main.items():
            for p_m, iid_m in m_list:
                for p_o, iid_o in dn_other.get(z_k, ()):
                    dxy = float(((p_m[0] - p_o[0]) ** 2 + (p_m[1] - p_o[1]) ** 2) ** 0.5)
                    if 18.0 <= dxy <= 115.0:
                        candidates_pairs.append((dxy + 5.0, "UNDER_TUBES", p_m, iid_m, p_o, iid_o))
        candidates_pairs.sort(key=lambda t: (round(t[0], 1), t[2][2]))

        bridged = False
        for _dxy, mode, p_m, iid_m, _p_o, _iid_o in candidates_pairs[:40]:
            pref_c = int(getattr(cur_asm.placed_parts[iid_m], "color_id", 15))
            for mid in avail_molds:
                t_prim = get_brick_primitive(mid)
                anchor_ports = [
                    pt
                    for pt in t_prim.ports
                    if pt.connector_type in valid_stud_types
                    and (
                        (mode == "ON_STUDS" and pt.polarity == PortPolarity.ANTI_STUD and pt.local_frame.z_axis == (0, 0, 1))
                        or (mode == "UNDER_TUBES" and pt.polarity == PortPolarity.STUD and pt.local_frame.z_axis == (0, 0, 1))
                    )
                ]
                for rot_id in C4_Z_ROT_IDS:
                    f_rot = LDUFrame(rot_id, (0, 0, 0))
                    seen_poses: Set[Tuple[int, int, int]] = set()
                    for apt in anchor_ports:
                        rot_p = f_rot.compose(apt.local_frame).pos
                        tx = p_m[0] - int(round(rot_p[0]))
                        ty = p_m[1] - int(round(rot_p[1]))
                        tz = p_m[2] - int(round(rot_p[2]))
                        if (tx, ty, tz) in seen_poses:
                            continue
                        seen_poses.add((tx, ty, tz))
                        pose = LDUFrame(rot_id, (tx, ty, tz))
                        wboxes = tuple(hb.transform(pose) for hb in t_prim.hull_boxes)
                        if any(wb.zmin < 0 for wb in wboxes):
                            continue
                        if any(_boxes_overlap_strict(wb, fb) for wb in wboxes for fb in forbidden_tb):
                            continue
                        if cur_asm.check_boxes_collision(wboxes):
                            continue

                        is_gr = any(wb.zmin == 0 for wb in wboxes)
                        tok = None
                        try:
                            tok = cur_asm.push_trial_part(mid, pose, is_grounded=is_gr)
                            adj_iids = set(tok.added_adj_other_insts)
                            cur_asm.pop_trial_part(tok)
                            tok = None
                        except ValueError:
                            if tok is not None:
                                cur_asm.pop_trial_part(tok)
                            continue

                        if not (adj_iids & main_set) or not (adj_iids - main_set):
                            continue

                        picked_c = pref_c
                        if rem_c is not None:
                            if rem_c.get((mid, pref_c), 0) <= 0:
                                opts = sorted(((q, c) for (p2, c), q in rem_c.items() if p2 == mid and q > 0), reverse=True)
                                if not opts:
                                    continue
                                picked_c = opts[0][1]

                        t_asm = cur_asm.clone_cold_rebuild()
                        try:
                            t_asm.place_root_part(mid, pose, is_grounded=is_gr, color_id=int(picked_c))
                        except ValueError:
                            continue
                        new_cnt, _ = compute_mechanical_clutch_components(t_asm)
                        if new_cnt < cnt:
                            dat_chk = verify_delivered_mpd_dat_and_joints(
                                t_asm.to_ldraw_mpd(model_name="tie_chk.ldr"),
                                assembly=t_asm,
                                enforce_single_clutch_component=False,
                            )
                            if not dat_chk.passed:
                                continue
                            cur_asm = t_asm
                            any_changed = True
                            bridged = True
                            break
                    if bridged:
                        break
                if bridged:
                    break
            if bridged:
                break
        if not bridged:
            break

    return cur_asm, any_changed


def reconcile_single_clutch_component(
    *,
    real_res: Any,
    kernel: Any,
    adapter: KernelCapabilityAdapter,
    eff_foundation: FoundationPolicySpec,
    cand_ledger: Optional[SceneInventoryLedger] = None,
    forbidden_tb: Tuple[Any, ...] = (),
) -> Tuple[Any, bool]:
    """
    Reconcile `real_res` (`RealizationResult`) so `real_res.assembly` forms `1` single
    table-excluded mechanical clutch component with a certified prefix-stable, monotone-insertable
    `ExecutionTrace`. Returns `(updated_real_res, was_modified)`.
    """
    from mixer_architect.perception.chromatic_refiner import (
        canonicalize_monotone_assembly_and_trace,
    )

    if real_res is None or real_res.assembly.num_parts <= 1:
        return real_res, False

    f_str = eff_foundation.to_kernel_value()
    certs_in = getattr(real_res, "certificates", None)
    needs_monotone_cleanup = bool(
        certs_in is not None
        and (
            certs_in.insertion.status.value != "PASS"
            or certs_in.prefix_mechanics.status.value != "PASS"
        )
    )
    init_cnt, _ = compute_mechanical_clutch_components(real_res.assembly)
    if init_cnt <= 1 and not needs_monotone_cleanup:
        return real_res, False

    work_asm = real_res.assembly.clone_cold_rebuild()
    any_modified = False

    if needs_monotone_cleanup:
        pre_canon = canonicalize_monotone_assembly_and_trace(work_asm, kernel, f_str)
        if pre_canon is not None:
            pre_asm, _pre_tr = pre_canon
            if pre_asm.num_parts != work_asm.num_parts:
                any_modified = True
            work_asm = pre_asm
            init_cnt, _ = compute_mechanical_clutch_components(work_asm)

    canon_asm = None
    canon_tr = None
    for _outer_round in range(2):
        round_start_cnt, _ = compute_mechanical_clutch_components(work_asm)
        if round_start_cnt > 1:
            # Pass 1: Prune completely decoupled / unloaded minor support islands (e.g. freestanding poles)
            work_asm, ch1 = _prune_decoupled_minor_islands(
                work_asm,
                kernel=kernel,
                adapter=adapter,
                foundation_str=f_str,
                max_island_parts=4,
                max_island_fraction=0.12,
                require_detached_or_unloaded=True,
            )

            # Pass 2: Volume-exact 2D coplanar + stepped brick/plate running-bond seam re-tiling
            work_asm, ch2 = _repartition_coplanar_seams(work_asm, cand_ledger)

            # Pass 3: Minimal exposed-port tie-plate/brick bridging outside `forbidden_tb`
            work_asm, ch3 = _bridge_exposed_ports_with_tie_plates(
                work_asm,
                cand_ledger=cand_ledger,
                forbidden_tb=forbidden_tb,
            )

            # Pass 4: If any minor unbridgeable fragment (`<= 6` parts, `<= 15%`) still remains, trial-prune it
            work_asm, ch4 = _prune_decoupled_minor_islands(
                work_asm,
                kernel=kernel,
                adapter=adapter,
                foundation_str=f_str,
                max_island_parts=6,
                max_island_fraction=0.15,
                require_detached_or_unloaded=False,
            )
            if ch1 or ch2 or ch3 or ch4:
                any_modified = True

        if not any_modified:
            return real_res, False

        canon_pair = canonicalize_monotone_assembly_and_trace(work_asm, kernel, f_str)
        if canon_pair is None:
            return real_res, False
        canon_asm, canon_tr = canon_pair
        post_cnt, _ = compute_mechanical_clutch_components(canon_asm)
        if post_cnt <= 1:
            break
        work_asm = canon_asm

    if canon_asm is None or canon_tr is None:
        return real_res, False
    if compute_mechanical_clutch_components(canon_asm)[0] > init_cnt and not needs_monotone_cleanup:
        return real_res, False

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
        return real_res, False

    canon_asm._execution_trace = canon_tr  # type: ignore[attr-defined]
    updated_res = _dc_replace(
        real_res,
        assembly=canon_asm,
        certificates=certs,
        compositional_mpd_text=None,
    )
    return updated_res, True


def prune_redundant_repair_pillar_islands(
    *,
    repaired_assembly: Any,
    orig_pose_keys: Set[Tuple[str, int, Tuple[int, int, int]]],
    kernel: Any,
    foundation_str: str,
    target_max_components: int = 1,
) -> Any:
    """
    Remove redundant newly-inserted `minimal_permanent_pillars` islands from `repaired_assembly`
    that have zero mechanical clutch engagement to the original scene and are unnecessary for
    static equilibrium (`Issue #15`). Never removes any brick belonging to `orig_pose_keys`.
    """
    cnt, comps = compute_mechanical_clutch_components(repaired_assembly)
    if cnt <= target_max_components:
        return repaired_assembly

    cur_asm = repaired_assembly
    for comp in comps[target_max_components:]:
        # Only prune components consisting 100% of newly synthesized repair parts
        is_pure_new_pillar = True
        for iid in comp:
            pl = cur_asm.placed_parts.get(iid)
            if pl is None or (pl.part_id, pl.pose.rot_id, pl.pose.pos) in orig_pose_keys:
                is_pure_new_pillar = False
                break
        if not is_pure_new_pillar:
            continue
        trial = _rebuild_assembly_replacing_parts(cur_asm, set(comp), [])
        if trial is None or trial.num_parts == 0:
            continue
        certs = kernel.certify(
            trial,
            verify_prefix=False,
            verify_insertion=False,
            foundation_policy=foundation_str,
        )
        if certs.geometry.status.value == "PASS" and certs.static_mechanics.is_stable:
            cur_asm = trial

    return cur_asm
