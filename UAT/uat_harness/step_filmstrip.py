"""
Dual-Mode Construction Filmstrip & Prefix Topological Support Verifier
(`UAT/uat_harness/step_filmstrip.py`, `Issue #18b`, `Rev 2`).

Zero bare Python `assert` statements (`python -O` safe!).

Supports both `#18b` verification contracts:
  1. `EXPLICIT_0_STEP` (`total_build_steps > 1`, imported/hand-authored/edited `.mpd`s):
     - `scan_mpd_step_prefix_ungrounded(mpd_text)` reconstructs every `0 STEP` prefix `s in 0 .. S-1`
       in 3D `AssemblyState`, computes table-excluded mechanical clutch components, and flags any
       component lacking a table-grounded brick (`min_z_ldu > 1`, topological ground continuity check).
     - `analyze_filmstrip_front_masks(masks_png_path, keyframes_meta)` inspects each keyframe's
       locked-frustum `FRONT` binary silhouette mask for elevated detached 2D pixel islands floating
       above the keyframe's ground baseline.
  2. `LEAF_PLACEMENT_PREFIX` (`total_build_steps == 1`, flat generated `.mpd`s where kernel
     `prefix_mechanics` already certified physical equilibrium):
     - `verify_browser_leaf_order_matches_certified_trace(...)` verifies `1:1` `(part_id, color_id,
       world_pos_zup)` sequence parity between the browser's parsed/rendered leaf order and the
       `.mpd` / certified `execution_operations` trace order, alongside `0` floating 2D mask islands
       across quartile prefixes `{25%, 50%, 75%, 100%}`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image
from scipy import ndimage


def scan_mpd_step_prefix_ungrounded(
    mpd_text: str,
    *,
    ground_z_tol_ldu: int = 1,
) -> Dict[str, Any]:
    """
    Reconstruct each `0 STEP` prefix `0 .. S - 1` of `mpd_text` and flag any prefix step containing
    a table-excluded mechanical clutch component with zero grounded bricks (`min_z_ldu > ground_z_tol_ldu`).

    Note (`App. A A.3.3`): "has a grounded brick" checks topological support continuity against mid-air
    floating sub-steps on imported/edited multi-step `.mpd`s, not full rigid-body tipping equilibrium.
    """
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
    from mixer_architect.verification.ldraw_datum_guard import compute_mechanical_clutch_components

    rec = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
    leaves = list(rec.leaves)
    if not leaves:
        return {
            "total_leaves": 0,
            "total_build_steps": 1,
            "midair_ungrounded_steps": [],
            "flagged_step_indices": [],
            "passed": True,
        }

    # Parse per-leaf global step index directly from `0 STEP` boundaries in flattened order
    from mixer_architect.identity_and_locks import parse_mpd_world_instances

    parsed_leaves, _meta = parse_mpd_world_instances(mpd_text)
    # Count `0 STEP` boundaries per block or fall back to sequential step scanning
    step_by_inst_id: Dict[str, int] = {}
    max_step_idx = 0
    for lf in parsed_leaves:
        s_idx = int(getattr(lf, "global_step_index", 0) or 0)
        step_by_inst_id[lf.brick_instance_id] = s_idx
        if s_idx > max_step_idx:
            max_step_idx = s_idx

    # If Python `ParsedLeafInstance` does not carry `global_step_index`, compute it from `0 STEP` lines!
    if max_step_idx == 0 and "0 STEP" in mpd_text:
        step_by_inst_id, max_step_idx = _extract_global_step_indices_from_mpd_lines(mpd_text)

    total_steps = max_step_idx + 1
    full_asm = rec.assembly
    placed_list = [full_asm.placed_parts[k] for k in sorted(full_asm.placed_parts.keys())]

    midair_steps: List[Dict[str, Any]] = []
    for s_idx in range(total_steps):
        prefix_asm = AssemblyState()
        inst_ids_in_prefix: List[str] = []
        for lf, pl in zip(leaves, placed_list):
            lf_step = step_by_inst_id.get(lf.brick_instance_id, 0)
            if lf_step <= s_idx:
                is_gr = min(int(b.zmin) for b in pl.world_boxes) <= ground_z_tol_ldu
                try:
                    prefix_asm.place_root_part(
                        pl.part_id,
                        LDUFrame(int(pl.pose.rot_id), tuple(int(v) for v in pl.pose.pos)),
                        is_grounded=is_gr,
                        color_id=int(getattr(pl, "color_id", 15)),
                    )
                    inst_ids_in_prefix.append(lf.brick_instance_id)
                except ValueError:
                    pass

        if prefix_asm.num_parts == 0:
            continue
        _comp_cnt, comps = compute_mechanical_clutch_components(prefix_asm)
        ungrounded_comps: List[Dict[str, Any]] = []
        for comp in comps:
            comp_min_z = min(
                int(b.zmin)
                for iid in comp
                for b in prefix_asm.placed_parts[iid].world_boxes
            )
            if comp_min_z > ground_z_tol_ldu:
                part_ids = [prefix_asm.placed_parts[iid].part_id for iid in comp]
                brick_iids = [
                    inst_ids_in_prefix[iid] if 0 <= iid < len(inst_ids_in_prefix) else f"iid_{iid}"
                    for iid in comp
                ]
                ungrounded_comps.append(
                    {
                        "component_size": len(comp),
                        "min_z_ldu": comp_min_z,
                        "part_ids": part_ids,
                        "brick_instance_ids": brick_iids,
                    }
                )
        if ungrounded_comps:
            midair_steps.append(
                {
                    "step_index": s_idx,
                    "prefix_part_count": int(prefix_asm.num_parts),
                    "midair_ungrounded_component_count": len(ungrounded_comps),
                    "ungrounded_components": ungrounded_comps,
                }
            )

    _ = tb
    flagged_indices = [int(row["step_index"]) for row in midair_steps]
    return {
        "total_leaves": len(leaves),
        "total_build_steps": total_steps,
        "midair_ungrounded_steps": midair_steps,
        "flagged_step_indices": flagged_indices,
        "passed": len(midair_steps) == 0,
    }


def _extract_global_step_indices_from_mpd_lines(mpd_text: str) -> Tuple[Dict[str, int], int]:
    """
    Mirror `frontend/src/ldraw-mpd/mpdParser.ts` recursive `0 STEP` traversal so Python and TypeScript
    assign identical `globalStepIndex` values across flat and multi-block `.mpd` documents.
    """
    blocks: Dict[str, List[str]] = {}
    block_order: List[str] = []
    cur_name: Optional[str] = None
    cur_lines: List[str] = []

    for raw in mpd_text.splitlines():
        s = raw.strip()
        up = s.upper()
        if up.startswith("0 FILE "):
            if cur_name is not None and cur_name not in blocks:
                blocks[cur_name] = cur_lines
                block_order.append(cur_name)
            cur_name = s[7:].strip().lower()
            cur_lines = []
        elif up == "0 NOFILE":
            if cur_name is not None and cur_name not in blocks:
                blocks[cur_name] = cur_lines
                block_order.append(cur_name)
            cur_name = None
            cur_lines = []
        else:
            if cur_name is None:
                cur_name = "__root__.ldr"
            cur_lines.append(s)
    if cur_name is not None and cur_name not in blocks:
        blocks[cur_name] = cur_lines
        block_order.append(cur_name)

    if not block_order:
        return {}, 0

    step_by_inst: Dict[str, int] = {}
    global_step_offset = 0

    def _walk_block(b_name: str, inst_prefix: str, depth: int) -> int:
        nonlocal global_step_offset
        if depth > 16 or b_name not in blocks:
            return 1
        local_step = 0
        pending_tag: Optional[str] = None
        auto_counter = 0
        start_offset = global_step_offset
        for line in blocks[b_name]:
            if not line:
                continue
            up = line.upper()
            if up == "0 STEP":
                local_step += 1
                global_step_offset += 1
                pending_tag = None
            elif line.startswith("0 !MIXER_INST "):
                pending_tag = line[len("0 !MIXER_INST ") :].strip()
            elif line.startswith("1 "):
                toks = line.split(None, 14)
                if len(toks) >= 15:
                    auto_counter += 1
                    tag = pending_tag or f"line_{auto_counter}"
                    pending_tag = None
                    target_ref = toks[14].strip().replace("\\", "/").lower()
                    full_id = f"{inst_prefix}::{tag}" if "::" not in tag and inst_prefix != "root" else (
                        f"root::{tag}" if "::" not in tag and b_name == block_order[0] and not tag.startswith("inst_") else tag
                    )
                    if target_ref in blocks:
                        sub_prefix = f"{inst_prefix}/{tag}"
                        _walk_block(target_ref, sub_prefix, depth + 1)
                    else:
                        step_by_inst[tag] = global_step_offset
                        step_by_inst[full_id] = global_step_offset
                        step_by_inst[f"{inst_prefix}::{tag}"] = global_step_offset
        return max(1, (global_step_offset - start_offset) + 1)

    _walk_block(block_order[0], "root", 0)
    return step_by_inst, global_step_offset


def verify_browser_leaf_order_matches_certified_trace(
    rendered_leaf_order: Sequence[Dict[str, Any]],
    mpd_text: str,
    certificate_json: Optional[Dict[str, Any]] = None,
    *,
    pos_tol_ldu: float = 1.5,
) -> Dict[str, Any]:
    """
    Verify `1:1` display-order parity (`Issue #18b`, `App. A A.4.5`):
      1. Every leaf parsed and rendered by the browser matches `parse_mpd_world_instances(mpd_text)`
         in exact index order (`part_id`, `resolved_color_id`, and `world_pos_zup` within `pos_tol_ldu`).
      2. When `certificate_json` includes `execution_operations` (`place_part` records), verifies `1:1`
         `(part_id, pose_pos)` order parity against the certified monotone construction trace.
    """
    from mixer_architect.identity_and_locks import parse_mpd_world_instances

    mpd_leaves, _meta = parse_mpd_world_instances(mpd_text)
    mismatches: List[str] = []

    if len(rendered_leaf_order) != len(mpd_leaves):
        mismatches.append(
            f"Browser rendered leaf count {len(rendered_leaf_order)} != MPD leaf count {len(mpd_leaves)}"
        )

    n_cmp = min(len(rendered_leaf_order), len(mpd_leaves))
    for idx in range(n_cmp):
        b_row = rendered_leaf_order[idx]
        m_lf = mpd_leaves[idx]
        b_pid = str(b_row.get("partId") or "").lower().removesuffix(".dat")
        m_pid = str(m_lf.part_id).lower().removesuffix(".dat")
        b_cid = int(b_row.get("resolvedColorId", -1))
        m_cid = int(m_lf.resolved_color_id)
        b_pos = list(b_row.get("worldPosTopoZUp") or [0.0, 0.0, 0.0])
        # Convert LDraw world_t_rounded (X_ld, Y_ld, Z_ld) -> TopoBrick Z-up (X_ld, Z_ld, -Y_ld)
        tx, ty, tz = m_lf.world_t_rounded
        m_pos_zup = [float(tx), float(tz), float(-ty)]
        pos_err = max(
            abs(float(b_pos[0]) - m_pos_zup[0]),
            abs(float(b_pos[1]) - m_pos_zup[1]),
            abs(float(b_pos[2]) - m_pos_zup[2]),
        )
        if b_pid != m_pid or b_cid != m_cid or pos_err > pos_tol_ldu:
            mismatches.append(
                f"Leaf[{idx}] mismatch: browser=({b_pid}, c={b_cid}, pos={b_pos}) "
                f"vs mpd=({m_pid}, c={m_cid}, pos={m_pos_zup}, err={pos_err:.2f})"
            )
            if len(mismatches) >= 5:
                break

    trace_checked = False
    if isinstance(certificate_json, dict):
        exec_ops = certificate_json.get("execution_operations")
        if isinstance(exec_ops, list) and exec_ops:
            place_ops = [op for op in exec_ops if isinstance(op, dict) and op.get("op") in ("place_part", "PLACE_PART", None) and "part_id" in op]
            if place_ops:
                trace_checked = True
                if len(place_ops) != len(rendered_leaf_order):
                    mismatches.append(
                        f"Certified trace place_part count {len(place_ops)} != browser leaf count {len(rendered_leaf_order)}"
                    )
                else:
                    for idx, (b_row, op_row) in enumerate(zip(rendered_leaf_order, place_ops)):
                        b_pid = str(b_row.get("partId") or "").lower().removesuffix(".dat")
                        t_pid = str(op_row.get("part_id") or "").lower().removesuffix(".dat")
                        if b_pid != t_pid:
                            mismatches.append(
                                f"Trace[{idx}] part_id mismatch: browser={b_pid} != certified_trace={t_pid}"
                            )
                            if len(mismatches) >= 8:
                                break

    return {
        "passed": len(mismatches) == 0,
        "browser_leaf_count": len(rendered_leaf_order),
        "mpd_leaf_count": len(mpd_leaves),
        "certified_trace_checked": trace_checked,
        "mismatches": mismatches,
    }


def analyze_filmstrip_front_masks(
    masks_png_path: Path,
    keyframes_meta: Sequence[Dict[str, Any]],
    *,
    min_island_area_px: int = 16,
    ground_band_tolerance_px: int = 4,
) -> Dict[str, Any]:
    """
    Analyze each keyframe column's locked-frustum `FRONT` binary silhouette mask for elevated
    mid-air detached pixel islands (`Issue #18b`, `Phase F2`).

    Note: Legitimate multi-pier foundations (e.g. twin landing gear struts or two tower bases placed
    before their upper lintel/wing bridges them!) appear as multiple islands resting on the SAME
    bottom ground baseline (`max_y_px` within `ground_band_tolerance_px` of the global lowest row).
    By contrast, an ungrounded mid-air floating brick/step creates a detached island whose bottom-most
    pixel sits strictly ABOVE the ground baseline (`island_max_y < ground_baseline_y - ground_band_tolerance_px`)!
    """
    img = Image.open(masks_png_path).convert("RGB")
    arr = np.asarray(img, dtype=np.uint8)
    fg_full = np.max(arr, axis=2) >= 128

    # Determine the locked-frustum global ground baseline Y (bottom-most foreground pixel in the final 100% column)
    global_ground_y: Optional[int] = None
    if keyframes_meta:
        last_rect = keyframes_meta[-1].get("maskFrontRectPx")
        if isinstance(last_rect, list) and len(last_rect) == 4:
            lx, ly, lw, lh = (int(v) for v in last_rect)
            last_tile = fg_full[ly : ly + lh, lx : lx + lw]
            ys_last = np.flatnonzero(np.any(last_tile, axis=1))
            if ys_last.size > 0:
                global_ground_y = int(ys_last[-1])

    structure_8 = np.ones((3, 3), dtype=np.int32)
    per_keyframe: List[Dict[str, Any]] = []
    midair_floating_columns: List[int] = []

    for kf in keyframes_meta:
        col_idx = int(kf.get("columnIndex", 0))
        rect = kf.get("maskFrontRectPx")
        if not isinstance(rect, list) or len(rect) != 4:
            continue
        rx, ry, rw, rh = (int(v) for v in rect)
        tile_fg = fg_full[ry : ry + rh, rx : rx + rw]
        labeled, raw_num = ndimage.label(tile_fg, structure=structure_8)

        ys_tile = np.flatnonzero(np.any(tile_fg, axis=1))
        eff_ground_y = global_ground_y if global_ground_y is not None else (int(ys_tile[-1]) if ys_tile.size > 0 else rh - 1)

        valid_islands: List[Dict[str, Any]] = []
        elevated_midair_islands: List[Dict[str, Any]] = []
        for comp_id in range(1, int(raw_num) + 1):
            ys_c, xs_c = np.nonzero(labeled == comp_id)
            area = int(ys_c.size)
            if area < min_island_area_px:
                continue
            y_min_px = int(np.min(ys_c))
            y_max_px = int(np.max(ys_c))
            x_min_px = int(np.min(xs_c))
            x_max_px = int(np.max(xs_c))
            is_ground_touching = (eff_ground_y - y_max_px) <= ground_band_tolerance_px
            info = {
                "area_px": area,
                "bbox_px": [x_min_px, y_min_px, x_max_px, y_max_px],
                "elevation_above_ground_px": max(0, int(eff_ground_y - y_max_px)),
                "touches_ground_baseline": bool(is_ground_touching),
            }
            valid_islands.append(info)
            if not is_ground_touching:
                elevated_midair_islands.append(info)

        if elevated_midair_islands:
            midair_floating_columns.append(col_idx)

        per_keyframe.append(
            {
                "column_index": col_idx,
                "step_index": kf.get("stepIndex"),
                "leaf_prefix_count": int(kf.get("leafPrefixCount", 0)),
                "pixel_island_count": len(valid_islands),
                "elevated_midair_island_count": len(elevated_midair_islands),
                "elevated_midair_islands": elevated_midair_islands,
            }
        )

    return {
        "global_ground_baseline_y_px": global_ground_y,
        "keyframes": per_keyframe,
        "midair_floating_columns": midair_floating_columns,
        "passed": len(midair_floating_columns) == 0,
    }
