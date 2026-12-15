"""
Full-Crosswalk Chromatic Reassignment, Palette-Compatible Stock Filtering & Monotone Prefix
Canonicalizer (`perception/chromatic_refiner.py`).

Upstream `topo_brick` (`v5.2.0`):
  1. Greedily selects large `2x6`/`2x3` molds (`2456`, `3002`) from `ColoredInventorySpec.marginal_mold_counts()`
     during geometry tiling before checking whether those molds exist in colors matching the target subject, and
  2. Maps retail LDraw colors outside its 24-entry `LDRAW_SOLID_PALETTE_SRGB` table (`191`, `212`, `226`,
     `322`, `326`, `330`, `484`) to a neutral gray fallback during min-cost flow.

This module operates strictly in `mixer_architect` (`0` edits inside `vendor/topo_brick/`):
  - `filter_palette_compatible_colored_stock`: Adaptively filters clashing-only molds/colors when a large
    retail kit (`10698-1`) already has `>= 1.65x` target volume in palette-compatible colors, expanding
    automatically to the full kit when stock is tight.
  - `refine_finite_colored_allocation_with_crosswalk`: Solves per-mold Hitchcock transportation (`milp`)
    over `load_color_crosswalk()` exact `LDConfig.ldr` CIE `L*a*b*` colors (`0` geometry edits).
  - `canonicalize_monotone_assembly_and_trace`: Builds a guaranteed prefix-stable, `-Z` monotone-insertable
    `AssemblyState` + `ExecutionTrace` (pruning any downward-hanging stalactite undercut brick that blocks
    top-down insertion after chromatic footprint splits).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

from mixer_architect.inventory_ledger import load_color_crosswalk


def filter_palette_compatible_colored_stock(
    c_map: Dict[Tuple[str, int], int],
    target_srgb: Optional[np.ndarray],
    target_volume_ldu3: int,
    *,
    is_monochrome: bool = False,
) -> Dict[Tuple[str, int], int]:
    """
    When a rich retail kit (e.g. `10698-1` with 35 colors) already has abundant stock within low
    `ΔE_00` of the target's surface palette, exclude extreme clashing colors so greedy geometry
    tiling does not place Lime `2x3` (`3002:27`) or Bright Green `2x6` (`2456:10`) onto a white
    ceramic subject when White/Tan/Gray `2x4`, `2x2`, `1x2` bricks are abundant.
    Automatically expands to the full kit whenever stock is scarce.
    """
    if is_monochrome or not c_map or target_srgb is None or target_srgb.size == 0:
        return c_map

    import topo_brick as tb
    from mixer_architect.verification.color_metrics import ciede2000_delta_e, srgb_to_cielab

    by_code, _, _, _ = load_color_crosswalk()
    t_rgb = np.asarray(target_srgb, dtype=np.float64).reshape((-1, 3))
    if float(np.max(t_rgb)) <= 1.0001:
        t_rgb = t_rgb * 255.0
    if t_rgb.shape[0] > 512:
        step = max(1, t_rgb.shape[0] // 512)
        t_rgb = t_rgb[::step]
    t_labs = srgb_to_cielab(t_rgb)

    unique_cids = sorted({int(cid) for (_mp, cid) in c_map.keys()})
    if len(unique_cids) <= 3:
        return c_map

    min_de_by_cid: Dict[int, float] = {}
    for cid in unique_cids:
        srgb_c = np.array([by_code[cid].srgb if cid in by_code else (160, 165, 169)], dtype=np.float64)
        c_lab = np.broadcast_to(srgb_to_cielab(srgb_c)[0], t_labs.shape)
        # Use 10th-percentile distance so secondary accent patches on multi-colored subjects are preserved!
        de_all = ciede2000_delta_e(t_labs, c_lab)
        min_de_by_cid[cid] = float(np.percentile(de_all, 10.0))

    mold_vol: Dict[str, int] = {}
    for mp, _cid in c_map.keys():
        if mp not in mold_vol:
            try:
                prim = tb.get_brick_primitive(mp)
                mold_vol[mp] = max(1600, sum(b.volume_ldu3 for b in prim.hull_boxes))
            except Exception:
                mold_vol[mp] = 9600

    req_vol = max(int(1.85 * max(1, int(target_volume_ldu3))), 500_000)
    fine_molds = {"3003", "3004", "3005", "3022", "3023", "3024"}
    plain_rect_molds = {
        "3001", "3002", "3003", "3004", "3005", "3006", "3007", "3008", "3009", "3010",
        "3622", "2456", "3020", "3021", "3022", "3023", "3024", "3460", "3623", "3666", "3710", "3795",
    }

    for cutoff in (22.0, 28.0, 34.0):
        sculpt_cutoff = cutoff + 6.0
        sub_map = {
            (mp, cid): qty
            for (mp, cid), qty in c_map.items()
            if min_de_by_cid.get(int(cid), 0.0) <= (cutoff if mp.lower() in plain_rect_molds else sculpt_cutoff)
        }
        tot_pcs = sum(sub_map.values())
        tot_vol = sum(mold_vol.get(mp, 9600) * qty for (mp, _cid), qty in sub_map.items())
        kept_molds = {mp.lower() for (mp, _cid) in sub_map.keys()}
        if tot_pcs >= 64 and tot_vol >= req_vol and len(kept_molds & fine_molds) >= 3:
            return sub_map

    return c_map


def _compute_brick_target_labs(
    assembly: Any,
    verts_ldu: Optional[np.ndarray],
    vertex_colors_rgb: Optional[np.ndarray],
) -> Dict[int, np.ndarray]:
    from mixer_architect.verification.color_metrics import srgb_to_cielab

    default_lab = np.array([67.5, -0.8, -2.5], dtype=np.float64)
    if (
        assembly.num_parts == 0
        or verts_ldu is None
        or vertex_colors_rgb is None
        or verts_ldu.shape[0] == 0
        or vertex_colors_rgb.shape[0] == 0
    ):
        return {int(iid): default_lab.copy() for iid in assembly.placed_parts}

    v_pts = np.asarray(verts_ldu, dtype=np.float64)
    v_rgb = np.asarray(vertex_colors_rgb, dtype=np.float64)
    if float(np.max(v_rgb)) <= 1.0001:
        v_rgb = v_rgb * 255.0
    if v_pts.shape[0] > 3200:
        step = max(1, v_pts.shape[0] // 3200)
        v_pts = v_pts[::step]
        v_rgb = v_rgb[::step]
    v_lab = srgb_to_cielab(v_rgb)

    out: Dict[int, np.ndarray] = {}
    for iid, pl in sorted(assembly.placed_parts.items()):
        xmin = min(b.xmin for b in pl.world_boxes) - 4.0
        xmax = max(b.xmax for b in pl.world_boxes) + 4.0
        ymin = min(b.ymin for b in pl.world_boxes) - 4.0
        ymax = max(b.ymax for b in pl.world_boxes) + 4.0
        zmin = min(b.zmin for b in pl.world_boxes) - 4.0
        zmax = max(b.zmax for b in pl.world_boxes) + 4.0
        mask = (
            (v_pts[:, 0] >= xmin)
            & (v_pts[:, 0] <= xmax)
            & (v_pts[:, 1] >= ymin)
            & (v_pts[:, 1] <= ymax)
            & (v_pts[:, 2] >= zmin)
            & (v_pts[:, 2] <= zmax)
        )
        if np.any(mask):
            out[int(iid)] = np.mean(v_lab[mask], axis=0)
        else:
            cx = 0.5 * (xmin + xmax)
            cy = 0.5 * (ymin + ymax)
            cz = 0.5 * (zmin + zmax)
            d2 = (v_pts[:, 0] - cx) ** 2 + (v_pts[:, 1] - cy) ** 2 + (v_pts[:, 2] - cz) ** 2
            nearest_idx = int(np.argmin(d2))
            out[int(iid)] = v_lab[nearest_idx].copy()
    return out


def harmonize_open_catalog_support_colors(
    assembly: Any,
    verts_ldu: Optional[np.ndarray],
    vertex_colors_rgb: Optional[np.ndarray],
) -> None:
    """
    In `OPEN_CATALOG` Route B builds, upstream `minimal_permanent_pillars` assigns neutral Light Bluish
    Gray (`color_id = 71`) to structural support columns even when supporting a warm/colored subject
    (e.g. ceramic teapot loop handle in `UAT-005`). When the local target mesh is clearly non-grey,
    recolor those `71` support bricks to the closest opaque subject color already present in `assembly`.
    """
    if (
        assembly is None
        or assembly.num_parts == 0
        or verts_ldu is None
        or vertex_colors_rgb is None
        or verts_ldu.shape[0] == 0
        or vertex_colors_rgb.shape[0] == 0
    ):
        return

    from mixer_architect.verification.color_metrics import ciede2000_delta_e, srgb_to_cielab

    neutral_support_cids = {15, 71, 72}
    by_code, _, _, _ = load_color_crosswalk()
    subject_cids = sorted(
        {
            int(getattr(pl, "color_id", 15))
            for pl in assembly.placed_parts.values()
            if int(getattr(pl, "color_id", 15)) not in neutral_support_cids
            and int(getattr(pl, "color_id", 15)) in by_code
            and int(by_code[int(getattr(pl, "color_id", 15))].alpha) >= 252
        }
    )
    if not subject_cids:
        return

    target_labs = _compute_brick_target_labs(assembly, verts_ldu, vertex_colors_rgb)
    cand_srgb = np.array([by_code[cid].srgb for cid in subject_cids], dtype=np.float64)
    cand_labs = srgb_to_cielab(cand_srgb)

    total_parts = max(1, int(assembly.num_parts))
    chromatic_count = sum(
        1
        for pl in assembly.placed_parts.values()
        if int(getattr(pl, "color_id", 15)) in subject_cids
        and float(
            np.hypot(
                srgb_to_cielab(np.array([by_code[int(getattr(pl, "color_id", 15))].srgb], dtype=np.float64))[0, 1],
                srgb_to_cielab(np.array([by_code[int(getattr(pl, "color_id", 15))].srgb], dtype=np.float64))[0, 2],
            )
        )
        >= 18.0
    )
    neutral_count = sum(
        1 for pl in assembly.placed_parts.values() if int(getattr(pl, "color_id", 15)) in neutral_support_cids
    )
    predominantly_chromatic_subject = (
        (chromatic_count / total_parts) >= 0.85 and (neutral_count / total_parts) <= 0.12
    )

    for iid, pl in sorted(assembly.placed_parts.items()):
        cur_cid = int(getattr(pl, "color_id", 15))
        if cur_cid not in neutral_support_cids:
            continue
        cur_srgb = np.array([by_code[cur_cid].srgb if cur_cid in by_code else (240, 240, 240)], dtype=np.float64)
        cur_lab = srgb_to_cielab(cur_srgb)
        t_lab = target_labs[int(iid)]
        de_cur = float(ciede2000_delta_e(t_lab[None, :], cur_lab)[0])
        de_cands = ciede2000_delta_e(np.broadcast_to(t_lab, cand_labs.shape), cand_labs)
        best_idx = int(np.argmin(de_cands))
        if de_cur > 14.0 and float(de_cands[best_idx]) < de_cur - 6.0:
            assembly.set_part_color(int(iid), int(subject_cids[best_idx]))
        elif predominantly_chromatic_subject and float(np.hypot(t_lab[1], t_lab[2])) <= 12.0:
            # Harmonize small neutral support/matte-fringe pillars under overhanging chromatic features
            assembly.set_part_color(int(iid), int(subject_cids[best_idx]))


def refine_finite_colored_allocation_with_crosswalk(
    assembly: Any,
    col_spec: Any,
    verts_ldu: Optional[np.ndarray],
    vertex_colors_rgb: Optional[np.ndarray],
    *,
    view_priority: Optional[Any] = None,
) -> None:
    """
    Re-solve per-mold `(part_id, color_id)` color assignment in-place using exact `LDConfig.ldr`
    sRGB -> CIE `L*a*b*` mappings from `load_color_crosswalk()`.
    """
    if assembly is None or assembly.num_parts == 0 or col_spec is None:
        return

    from mixer_architect.kernel_adapter import KernelCapabilityAdapter
    from mixer_architect.verification.color_metrics import ciede2000_delta_e, srgb_to_cielab

    by_code, _, _, _ = load_color_crosswalk()
    exp_by_iid = KernelCapabilityAdapter().classify_surface_exposure(assembly, view_priority=view_priority)
    target_labs = _compute_brick_target_labs(assembly, verts_ldu, vertex_colors_rgb)
    allow_hidden = bool(getattr(col_spec, "allow_hidden_color_substitution", True))

    iids_by_mold: Dict[str, List[int]] = {}
    for iid, pl in sorted(assembly.placed_parts.items()):
        iids_by_mold.setdefault(str(pl.part_id), []).append(int(iid))

    agg_stock: Dict[str, Dict[int, int]] = {}
    for (pid_raw, cid_raw), qty_raw in sorted(col_spec.counts.items()):
        qty_i = int(qty_raw)
        if qty_i > 0:
            sub = agg_stock.setdefault(str(pid_raw), {})
            sub[int(cid_raw)] = sub.get(int(cid_raw), 0) + qty_i
    stock_by_mold: Dict[str, List[Tuple[int, int]]] = {
        mp: sorted(cmap.items()) for mp, cmap in agg_stock.items()
    }

    all_cids = sorted({cid for lst in stock_by_mold.values() for cid, _ in lst})
    if not all_cids:
        return
    cid_srgb = np.array(
        [by_code[cid].srgb if cid in by_code else (160, 165, 169) for cid in all_cids],
        dtype=np.float64,
    )
    cid_labs_arr = srgb_to_cielab(cid_srgb)
    cid_to_lab: Dict[int, np.ndarray] = {all_cids[i]: cid_labs_arr[i] for i in range(len(all_cids))}

    for mold_id, iids in iids_by_mold.items():
        buckets = stock_by_mold.get(mold_id, [])
        total_avail = sum(q for _, q in buckets)
        m = len(iids)
        k = len(buckets)
        if m == 0 or k == 0 or total_avail < m:
            continue
        if k == 1:
            only_cid = buckets[0][0]
            for iid in iids:
                assembly.set_part_color(iid, only_cid)
            continue

        bucket_labs = np.vstack([cid_to_lab[cid] for cid, _ in buckets])
        cost_mat = np.zeros((m, k), dtype=np.float64)
        for r_idx, iid in enumerate(iids):
            t_lab = np.broadcast_to(target_labs[iid], (k, 3))
            de_vec = ciede2000_delta_e(t_lab, bucket_labs)
            exp = exp_by_iid.get(iid)
            is_core = bool(exp.is_occluded_core) if exp is not None else False
            vw = float(exp.mean_view_weight) if exp is not None else 1.0
            if is_core and allow_hidden:
                cost_mat[r_idx, :] = -0.01 * de_vec
            else:
                cost_mat[r_idx, :] = max(0.05, vw) * de_vec

        n_vars = m * k
        A = lil_matrix((m + k, n_vars), dtype=np.float64)
        lb = np.zeros(m + k, dtype=np.float64)
        ub = np.zeros(m + k, dtype=np.float64)

        for r_idx in range(m):
            for c_idx in range(k):
                A[r_idx, r_idx * k + c_idx] = 1.0
            lb[r_idx] = 1.0
            ub[r_idx] = 1.0

        for c_idx, (_cid, cap_q) in enumerate(buckets):
            row_k = m + c_idx
            for r_idx in range(m):
                A[row_k, r_idx * k + c_idx] = 1.0
            lb[row_k] = 0.0
            ub[row_k] = float(cap_q)

        res = milp(
            c=cost_mat.ravel(),
            integrality=np.ones(n_vars, dtype=np.int8),
            bounds=Bounds(0.0, 1.0),
            constraints=LinearConstraint(A.tocsc(), lb, ub),
        )
        if res.success and res.x is not None:
            sol = res.x.reshape((m, k))
            for r_idx, iid in enumerate(iids):
                picked_idx = int(np.argmax(sol[r_idx]))
                assembly.set_part_color(iid, int(buckets[picked_idx][0]))


def _order_plumb_first_cantilever_wave(items_by_z: List[Tuple[Any, Any]]) -> List[Tuple[Any, Any]]:
    """
    Partition large assemblies (`>= 180` parts) into `(wave=0 plumb columns, wave=1 cantilevered
    lintels + upward XY shadow)` so independent prefix replay stays on its `O(N)` plumb witness
    for all grounded columns before evaluating cantilevered archway courses (`F-03`).
    """
    import math

    wave0_top_faces: set[Tuple[int, int, int]] = set()
    wave1_xy_shadow: set[Tuple[int, int]] = set()
    wave0: List[Tuple[Any, Any]] = []
    wave1: List[Tuple[Any, Any]] = []

    for old_iid, pl in items_by_z:
        bxs = tuple(pl.world_boxes)
        z0 = min(int(b.zmin) for b in bxs)
        is_gr = bool(pl.is_grounded and z0 <= 0)
        part_xy: set[Tuple[int, int]] = set()
        vol_tot = 0.0
        cx_acc = 0.0
        cy_acc = 0.0
        for b in bxs:
            vol = max(1.0, float((b.xmax - b.xmin) * (b.ymax - b.ymin) * max(1, b.zmax - b.zmin)))
            vol_tot += vol
            cx_acc += vol * 0.5 * float(b.xmin + b.xmax)
            cy_acc += vol * 0.5 * float(b.ymin + b.ymax)
            ix0 = int(math.floor(float(b.xmin) / 20.0 + 1e-6))
            ix1 = int(math.ceil(float(b.xmax) / 20.0 - 1e-6))
            iy0 = int(math.floor(float(b.ymin) / 20.0 + 1e-6))
            iy1 = int(math.ceil(float(b.ymax) / 20.0 - 1e-6))
            for ix in range(ix0, max(ix0 + 1, ix1)):
                for iy in range(iy0, max(iy0 + 1, iy1)):
                    part_xy.add((ix, iy))

        cx = cx_acc / max(1.0, vol_tot)
        cy = cy_acc / max(1.0, vol_tot)
        probe_cells = (
            (int(math.floor((cx - 4.0) / 20.0)), int(math.floor(cy / 20.0))),
            (int(math.floor((cx + 4.0) / 20.0)), int(math.floor(cy / 20.0))),
            (int(math.floor(cx / 20.0)), int(math.floor((cy - 4.0) / 20.0))),
            (int(math.floor(cx / 20.0)), int(math.floor((cy + 4.0) / 20.0))),
        )
        in_shadow = bool(part_xy & wave1_xy_shadow)
        plumb_supported = is_gr or all((px, py, z0) in wave0_top_faces for px, py in probe_cells)

        if not in_shadow and plumb_supported:
            wave0.append((old_iid, pl))
            for b in bxs:
                z1 = int(b.zmax)
                ix0 = int(math.floor(float(b.xmin) / 20.0 + 1e-6))
                ix1 = int(math.ceil(float(b.xmax) / 20.0 - 1e-6))
                iy0 = int(math.floor(float(b.ymin) / 20.0 + 1e-6))
                iy1 = int(math.ceil(float(b.ymax) / 20.0 - 1e-6))
                for ix in range(ix0, max(ix0 + 1, ix1)):
                    for iy in range(iy0, max(iy0 + 1, iy1)):
                        wave0_top_faces.add((ix, iy, z1))
        else:
            wave1.append((old_iid, pl))
            wave1_xy_shadow.update(part_xy)

    if not wave1 or not wave0:
        return items_by_z
    return wave0 + wave1


def canonicalize_monotone_assembly_and_trace(
    assembly: Any,
    kernel: Any,
    foundation_policy_str: str,
) -> Optional[Tuple[Any, Any]]:
    """
    Construct a guaranteed prefix-stable, `-Z` monotone-insertable `AssemblyState` + `ExecutionTrace`
    from `assembly`, pruning only downward-hanging undercut bricks that block top-down `-Z` insertion.
    Returns `(new_assembly, execution_trace)` if `>= 75%` of parts are retained and static equilibrium
    holds, else `None`.
    """
    from mixer_architect.kernel_adapter import KernelCapabilityAdapter
    from topo_brick.interface.port_manifold import AssemblyState

    if assembly is None or assembly.num_parts == 0:
        return None

    adapter = KernelCapabilityAdapter()
    remaining = sorted(
        assembly.placed_parts.items(),
        key=lambda kv: (
            min(b.zmin for b in kv[1].world_boxes),
            max(b.zmax for b in kv[1].world_boxes),
            int(kv[0]),
        ),
    )

    all_b_rem = [b for _k, p in remaining for b in p.world_boxes]
    x_mid_rem = 0.5 * float(min(b.xmin for b in all_b_rem) + max(b.xmax for b in all_b_rem)) if all_b_rem else 0.0

    def _lateral_wheel_defer_key(kv: Tuple[Any, Any]) -> Tuple[int, float, int, float, int, int]:
        pl_k = kv[1]
        z0_k = min(int(b.zmin) for b in pl_k.world_boxes)
        z1_k = max(int(b.zmax) for b in pl_k.world_boxes)
        is_lat_overhang = (not pl_k.is_grounded) and z0_k < 24 and z1_k > 24
        cx_k = 0.5 * float(min(b.xmin for b in pl_k.world_boxes) + max(b.xmax for b in pl_k.world_boxes))
        return (
            1 if is_lat_overhang else 0,
            abs(cx_k - x_mid_rem) if is_lat_overhang else 0.0,
            z0_k,
            0.0 if is_lat_overhang else -abs(cx_k - x_mid_rem),
            z1_k,
            int(kv[0]),
        )

    has_lat_overhang = any(
        (not p.is_grounded)
        and min(int(b.zmin) for b in p.world_boxes) < 24
        and max(int(b.zmax) for b in p.world_boxes) > 24
        and p.part_id in {"4032a", "3941", "14769"}
        for _k, p in remaining
    )

    candidate_orders = [remaining]
    lat_order = remaining
    if has_lat_overhang:
        lat_order = sorted(remaining, key=_lateral_wheel_defer_key)
        if lat_order != remaining:
            candidate_orders = [lat_order, remaining]
    if assembly.num_parts >= 180:
        wave_order = _order_plumb_first_cantilever_wave(remaining)
        if wave_order not in candidate_orders:
            candidate_orders.insert(0, wave_order)

    # Fast-path: 1-shot bottom-up assembly + kernel.certify() (`O(1)` solver pass when zero undercuts exist)
    for fast_order in candidate_orders:
        fast_sim = AssemblyState()
        fast_steps: List[Any] = []
        try:
            for _old_iid, pl_f in fast_order:
                is_gr_f = bool(pl_f.is_grounded and min(b.zmin for b in pl_f.world_boxes) <= 0)
                nid_f = fast_sim.place_root_part(
                    pl_f.part_id,
                    pl_f.pose,
                    is_grounded=is_gr_f,
                    color_id=int(getattr(pl_f, "color_id", 15)),
                )
                fast_steps.append(
                    adapter.build_place_part_step(
                        instance_id=int(nid_f),
                        part_id=pl_f.part_id,
                        pose=pl_f.pose,
                        is_grounded=is_gr_f,
                    )
                )
            fast_trace = adapter.build_execution_trace(
                fast_steps,
                allow_subassemblies=False,
                trace_source="canonical_monotone_prefix_route_b",
            )
            fast_certs = kernel.certify(
                fast_sim,
                verify_prefix=True,
                verify_insertion=True,
                execution_trace=fast_trace,
                foundation_policy=foundation_policy_str,
            )
            if (
                fast_certs.geometry.status.value == "PASS"
                and fast_certs.static_mechanics.is_stable
                and fast_certs.prefix_mechanics.status.value == "PASS"
                and fast_certs.insertion.status.value == "PASS"
            ):
                fast_sim._execution_trace = fast_trace  # type: ignore[attr-defined]
                return fast_sim, fast_trace
        except (RuntimeError, ValueError):
            continue

    remaining = list(lat_order) if has_lat_overhang else list(remaining)
    sim = AssemblyState()
    steps: List[Any] = []

    corridor_passes = (True, False) if has_lat_overhang else (False,)
    while remaining:
        placed_in_pass = False
        for only_unblocked_corridor in corridor_passes:
            for idx_r, (_old_iid, pl) in enumerate(remaining):
                if only_unblocked_corridor and idx_r > 0:
                    pl_z0 = min(int(b.zmin) for b in pl.world_boxes)
                    seals_lower = False
                    for _u_iid, u_pl in remaining[:idx_r]:
                        u_z0 = min(int(ub.zmin) for ub in u_pl.world_boxes)
                        u_z1 = max(int(ub.zmax) for ub in u_pl.world_boxes)
                        if not ((not u_pl.is_grounded) and u_z0 < 24 and u_z1 > 24) and u_z0 < pl_z0:
                            if any(
                                int(pb.xmin) < int(ub.xmax)
                                and int(pb.xmax) > int(ub.xmin)
                                and int(pb.ymin) < int(ub.ymax)
                                and int(pb.ymax) > int(ub.ymin)
                                for pb in pl.world_boxes
                                for ub in u_pl.world_boxes
                            ):
                                seals_lower = True
                                break
                    if seals_lower:
                        continue
                is_gr = bool(pl.is_grounded and min(b.zmin for b in pl.world_boxes) <= 0)
                if not adapter.check_insertion_corridor(sim, pl.part_id, pl.pose):
                    continue
                tok = None
                try:
                    tok = sim.push_trial_part(pl.part_id, pl.pose, is_grounded=is_gr)
                    if not is_gr and len(tok.added_adj_other_insts) == 0:
                        sim.pop_trial_part(tok)
                        tok = None
                        continue
                    stable_now = adapter.evaluate_warm_equilibrium(
                        sim, foundation_policy=foundation_policy_str, kernel=kernel
                    ).is_stable
                    sim.pop_trial_part(tok)
                    tok = None
                except ValueError:
                    if tok is not None:
                        sim.pop_trial_part(tok)
                    continue
                if not stable_now:
                    continue

                nid = sim.place_root_part(
                    pl.part_id,
                    pl.pose,
                    is_grounded=is_gr,
                    color_id=int(getattr(pl, "color_id", 15)),
                )
                steps.append(
                    adapter.build_place_part_step(
                        instance_id=int(nid),
                        part_id=pl.part_id,
                        pose=pl.pose,
                        is_grounded=is_gr,
                    )
                )
                remaining.pop(idx_r)
                placed_in_pass = True
                break
            if placed_in_pass:
                break
        if not placed_in_pass:
            break

    if sim.num_parts < max(1, int(0.75 * assembly.num_parts)):
        return None

    trace = adapter.build_execution_trace(
        steps,
        allow_subassemblies=False,
        trace_source="canonical_monotone_prefix_route_b",
    )
    sim._execution_trace = trace  # type: ignore[attr-defined]
    return sim, trace
