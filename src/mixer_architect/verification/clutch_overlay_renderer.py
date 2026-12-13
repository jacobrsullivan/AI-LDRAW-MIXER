"""
3D Clutch-Component & `.dat` Joint-Gap Isolation Overlay Renderer
(`mixer_architect/verification/clutch_overlay_renderer.py`).

Implements Issue `#18` (`Track #18a`, `Rev 2`):
  - Zero-blind-band trigger `should_emit_clutch_isolation_overlay(dat_report)` firing whenever
    `not dat_report.passed`, `dat_report.clutch_component_count > 1`, `max_joint_gap_ldu > 0.5`,
    or any `.dat`/clutch fault reason prefix is present.
  - Pure-Python `1920 x 680` 3-panel (`FRONT`, `TOP_PLANFORM`, `FRONT_ISO_3_4`) diagnostic composite
    (`render_clutch_isolation_overlay_png`) that ghosts the primary clutched component (`C_0`) in
    translucent slate-grey (`RGB=(148, 163, 184)`, `alpha=0.22` over `#0f172a`) while rendering
    detached components (`C_1` `#ec4899`, `C_2` `#06b6d4`, `C_3+` `#f59e0b`) and `.dat` gap/alignment
    offenders (`#f43f5e`) at `100%` opacity with leader lines and non-overlapping margin callout pills.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
from PIL import Image, ImageDraw

from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.dual_renderer import (
    _parametric_fallback_tris_tb_frame,
    _parse_dat_triangles_ldraw_frame,
    _rasterize_triangles_ortho,
)
from mixer_architect.verification.ldraw_datum_guard import (
    DatVerificationReport,
    compose_delivered_mpd_leaf_transforms,
    compute_mechanical_clutch_components,
    verify_delivered_mpd_dat_and_joints,
)

OVERLAY_WIDTH = 1920
OVERLAY_HEIGHT = 680
HEADER_HEIGHT = 56
PANEL_WIDTH = 640
PANEL_HEIGHT = OVERLAY_HEIGHT - HEADER_HEIGHT  # 624
VIEWPORT_RENDER_HEIGHT = 432

BG_DARK_SLATE = (15, 23, 42)         # #0f172a
HEADER_BG_SLATE = (30, 41, 59)       # #1e293b
BORDER_SLATE = (51, 65, 85)          # #334155
GHOST_C0_RGB = (148, 163, 184)       # #94a3b8
GHOST_C0_EDGE_RGB = (71, 85, 105)    # #475569
GHOST_C0_ALPHA = 0.22

COLOR_C1_MAGENTA = (236, 72, 153)    # #ec4899
COLOR_C2_CYAN = (6, 182, 212)        # #06b6d4
COLOR_C3_AMBER = (245, 158, 11)      # #f59e0b
COLOR_GAP_CORAL = (244, 63, 94)      # #f43f5e

OVERLAY_TRIGGER_REASON_PREFIXES: Tuple[str, ...] = (
    "DAT_DISCONNECTED_CLUTCH_COMPONENTS",
    "DAT_EXCESSIVE_JOINT_GAP",
    "DAT_JOINT_SEATING_GAP",
    "DAT_FLOATING_DISCONNECTED_PART",
    "DAT_MESH_ALIGNMENT_EXCEEDED",
    "DAT_HULL_FRAME_MISMATCH",
    "DAT_BURIED_BELOW_GROUND",
    "DAT_CONNECTOR_ORIENTATION_MISMATCH",
    "DAT_NO_GROUNDED_PARTS",
)

OVERLAY_PANEL_SPECS: Tuple[Tuple[str, float, float], ...] = (
    ("FRONT", 0.0, 0.0),
    ("TOP_PLANFORM", 0.0, 89.9),
    ("FRONT_ISO_3_4", 38.0, 26.0),
)


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{int(rgb[0]):02x}{int(rgb[1]):02x}{int(rgb[2]):02x}"


def _aabb_min_distance(a_min: np.ndarray, a_max: np.ndarray, b_min: np.ndarray, b_max: np.ndarray) -> float:
    dx = max(0.0, float(a_min[0] - b_max[0]), float(b_min[0] - a_max[0]))
    dy = max(0.0, float(a_min[1] - b_max[1]), float(b_min[1] - a_max[1]))
    dz = max(0.0, float(a_min[2] - b_max[2]), float(b_min[2] - a_max[2]))
    return float(math.sqrt(dx * dx + dy * dy + dz * dz))


def should_emit_clutch_isolation_overlay(
    dat_report: DatVerificationReport,
    *,
    gap_threshold_ldu: float = 0.5,
    max_allowed_clutch_components: int = 1,
) -> bool:
    """
    Zero-blind-band trigger law (`Issue #18`, `Phase F1`, `App. A A.3.5`):
    Returns `True` whenever `dat_report.passed` is `False`, `clutch_component_count > max_allowed_clutch_components`,
    `max_joint_gap_ldu > gap_threshold_ldu` (`0.5 LDU`), or any fault reason prefix matches.
    """
    if not bool(dat_report.passed):
        return True
    if int(dat_report.clutch_component_count) > int(max_allowed_clutch_components):
        return True
    if float(dat_report.max_joint_gap_ldu) > float(gap_threshold_ldu):
        return True
    for reason in dat_report.reasons:
        r_str = str(reason).strip()
        if any(r_str.startswith(pref) for pref in OVERLAY_TRIGGER_REASON_PREFIXES):
            return True
    return False


def _camera_basis(azimuth_deg: float, elevation_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    az = math.radians(azimuth_deg)
    el = math.radians(elevation_deg)
    fwd = np.array(
        [-math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), -math.sin(el)],
        dtype=np.float64,
    )
    fwd /= max(1e-12, float(np.linalg.norm(fwd)))
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    if abs(float(np.dot(fwd, world_up))) > 0.99:
        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    right = np.cross(fwd, world_up)
    right /= max(1e-12, float(np.linalg.norm(right)))
    up = np.cross(right, fwd)
    return right, up, fwd


def _compute_panel_fit(
    all_pts: np.ndarray,
    azimuth_deg: float,
    elevation_deg: float,
    width: int,
    height: int,
) -> Tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    right, up, _ = _camera_basis(azimuth_deg, elevation_deg)
    if all_pts.shape[0] == 0:
        return np.zeros(3, dtype=np.float64), 1.0, right, up
    center = 0.5 * (np.min(all_pts, axis=0) + np.max(all_pts, axis=0))
    rel = all_pts - center[None, :]
    u_all = rel @ right
    v_all = rel @ up
    span_u = max(24.0, float(np.max(u_all) - np.min(u_all)))
    span_v = max(24.0, float(np.max(v_all) - np.min(v_all)))
    px_per_ldu = 0.78 * min(float(width) / span_u, float(height) / span_v)
    return center, px_per_ldu, right, up


def _extract_leaf_world_triangles_and_hull_aabb(
    lf_dat: Any,
    lf_rec: Any,
    z_datum_shift_ldu: int,
    pl_placed: Optional[Any],
) -> Tuple[np.ndarray, Optional[Tuple[np.ndarray, np.ndarray]], Tuple[float, float, float]]:
    from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
    from topo_brick.interface.se3_kinematics import (
        _C_LDRAW_TO_ZUP,
        _ldraw_pose_to_topo_brick_se3,
        normalize_ldraw_part_id,
    )

    z_shift_vec = np.array([0.0, 0.0, float(z_datum_shift_ldu)], dtype=np.float64)
    raw_tris = _parse_dat_triangles_ldraw_frame(f"{lf_dat.part_id}.dat", np.eye(3), np.zeros(3))
    if raw_tris:
        pts_ld = np.asarray(raw_tris, dtype=np.float64)
        if pts_ld.shape[0] > 320:
            areas = np.linalg.norm(
                np.cross(pts_ld[:, 1] - pts_ld[:, 0], pts_ld[:, 2] - pts_ld[:, 0]), axis=1
            )
            pts_ld = np.ascontiguousarray(pts_ld[np.argsort(-areas)[:320]])
        pts_w_ld = (pts_ld @ lf_dat.r_world_ld.T) + lf_dat.t_world_ld[None, None, :]
        w_tris = (pts_w_ld @ _C_LDRAW_TO_ZUP.T) + z_shift_vec[None, None, :]
    else:
        loc_tb = _parametric_fallback_tris_tb_frame(lf_dat.part_id)
        if loc_tb.shape[0] > 0:
            r_zup = _C_LDRAW_TO_ZUP @ lf_dat.r_world_ld @ _C_LDRAW_TO_ZUP.T
            t_zup = (_C_LDRAW_TO_ZUP @ lf_dat.t_world_ld) + z_shift_vec
            w_tris = (loc_tb @ r_zup.T) + t_zup[None, None, :]
        else:
            w_tris = np.zeros((0, 3, 3), dtype=np.float64)

    hull_aabb: Optional[Tuple[np.ndarray, np.ndarray]] = None
    pos_ldu: Tuple[float, float, float] = (0.0, 0.0, 0.0)

    if pl_placed is not None and getattr(pl_placed, "world_boxes", None):
        h0 = np.array(
            [
                min(float(b.xmin) for b in pl_placed.world_boxes),
                min(float(b.ymin) for b in pl_placed.world_boxes),
                min(float(b.zmin) for b in pl_placed.world_boxes),
            ],
            dtype=np.float64,
        )
        h1 = np.array(
            [
                max(float(b.xmax) for b in pl_placed.world_boxes),
                max(float(b.ymax) for b in pl_placed.world_boxes),
                max(float(b.zmax) for b in pl_placed.world_boxes),
            ],
            dtype=np.float64,
        )
        hull_aabb = (h0, h1)
        if hasattr(pl_placed, "pose"):
            pos_ldu = (
                round(float(pl_placed.pose.pos[0]), 2),
                round(float(pl_placed.pose.pos[1]), 2),
                round(float(pl_placed.pose.pos[2]), 2),
            )
    elif lf_rec is not None:
        cid_norm = normalize_ldraw_part_id(lf_rec.part_id.lower(), COMBINED_BRICK_CATALOG)
        if cid_norm in COMBINED_BRICK_CATALOG and is_known_part_id(cid_norm):
            rw = np.asarray(
                lf_rec.world_R_exact if lf_rec.world_R_exact else lf_rec.world_R_rounded,
                dtype=np.float64,
            )
            tw = np.asarray(
                lf_rec.world_t_exact
                if (lf_rec.world_t_exact != (0.0, 0.0, 0.0) or lf_rec.world_t_rounded == (0.0, 0.0, 0.0))
                else lf_rec.world_t_rounded,
                dtype=np.float64,
            )
            cp = _ldraw_pose_to_topo_brick_se3(cid_norm, rw, tw)
            if cp is not None:
                pos_ldu = (
                    round(float(cp.pos[0]), 2),
                    round(float(cp.pos[1]), 2),
                    round(float(cp.pos[2]) + float(z_datum_shift_ldu), 2),
                )
                prim = get_brick_primitive(cid_norm)
                verts: List[np.ndarray] = []
                for hb in prim.hull_boxes:
                    corners = np.array(
                        [
                            [hb.xmin, hb.ymin, hb.zmin],
                            [hb.xmax, hb.ymin, hb.zmin],
                            [hb.xmax, hb.ymax, hb.zmin],
                            [hb.xmin, hb.ymax, hb.zmin],
                            [hb.xmin, hb.ymin, hb.zmax],
                            [hb.xmax, hb.ymin, hb.zmax],
                            [hb.xmax, hb.ymax, hb.zmax],
                            [hb.xmin, hb.ymax, hb.zmax],
                        ],
                        dtype=np.float64,
                    )
                    wc = (corners @ np.asarray(cp.R, dtype=np.float64).T) + np.asarray(cp.pos, dtype=np.float64)[
                        None, :
                    ]
                    wc[:, 2] += float(z_datum_shift_ldu)
                    verts.append(wc)
                if verts:
                    pts_h = np.vstack(verts)
                    hull_aabb = (np.min(pts_h, axis=0), np.max(pts_h, axis=0))

    if pos_ldu == (0.0, 0.0, 0.0) and w_tris.shape[0] > 0 and pl_placed is None:
        pts_f = w_tris.reshape(-1, 3)
        c_f = 0.5 * (np.min(pts_f, axis=0) + np.max(pts_f, axis=0))
        pos_ldu = (round(float(c_f[0]), 1), round(float(c_f[1]), 1), round(float(np.min(pts_f[:, 2])), 1))

    return w_tris, hull_aabb, pos_ldu


def _format_coord(val: float) -> str:
    if abs(val - round(val)) <= 1e-3:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def render_clutch_isolation_overlay_png(
    mpd_text: str,
    *,
    out_path: Optional[Path] = None,
    dat_report: Optional[DatVerificationReport] = None,
    max_clutch_components: int = 1,
    gap_threshold_ldu: float = 0.5,
) -> Tuple[Image.Image, Dict[str, Any]]:
    """
    Render a `1920 x 680` 3-panel (`FRONT`, `TOP_PLANFORM`, `FRONT_ISO_3_4`) clutch & `.dat`-gap
    isolation overlay PNG and structured diagnostics dictionary from `mpd_text`.
    """
    report = (
        dat_report
        if dat_report is not None
        else verify_delivered_mpd_dat_and_joints(mpd_text, max_clutch_components=max_clutch_components)
    )
    triggered = should_emit_clutch_isolation_overlay(
        report,
        gap_threshold_ldu=gap_threshold_ldu,
        max_allowed_clutch_components=max_clutch_components,
    )

    rec = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
    dat_leaves = compose_delivered_mpd_leaf_transforms(rec.stamped_mpd_text)

    if getattr(rec.assembly, "placed_parts", None):
        _, clutch_comps = compute_mechanical_clutch_components(rec.assembly)
    else:
        clutch_comps = []

    comp_idx_by_tb_iid: Dict[int, int] = {}
    for c_idx, comp in enumerate(clutch_comps):
        for iid in comp:
            comp_idx_by_tb_iid[int(iid)] = int(c_idx)

    off_grid_set = set(rec.off_grid_leaf_ids)
    colliding_set = set(rec.colliding_leaf_ids)
    unknown_set = set(rec.unknown_leaf_ids)
    mismatched_pid_set = {p.lower() for p in report.mismatched_part_ids}

    leaf_records: List[Dict[str, Any]] = []
    next_extra_comp = max(1, len(clutch_comps))

    for idx, lf_dat in enumerate(dat_leaves):
        lf_rec = rec.leaves[idx] if idx < len(rec.leaves) else None
        inst_id = lf_rec.brick_instance_id if lf_rec is not None else (lf_dat.instance_id or f"leaf_{idx:05d}")
        tb_iid = rec.leaf_to_tb_iid.get(inst_id)
        pl_placed = rec.assembly.placed_parts.get(tb_iid) if tb_iid is not None else None

        w_tris, hull_aabb, pos_ldu = _extract_leaf_world_triangles_and_hull_aabb(
            lf_dat, lf_rec, rec.z_datum_shift_ldu, pl_placed
        )
        dat_aabb: Optional[Tuple[np.ndarray, np.ndarray]] = None
        if w_tris.shape[0] > 0:
            pts_flat = w_tris.reshape(-1, 3)
            dat_aabb = (np.min(pts_flat, axis=0), np.max(pts_flat, axis=0))

        is_gap_or_align_fault = (
            inst_id in off_grid_set
            or inst_id in colliding_set
            or inst_id in unknown_set
            or lf_dat.part_id.lower() in mismatched_pid_set
        )

        if tb_iid is not None and tb_iid in comp_idx_by_tb_iid:
            comp_idx = comp_idx_by_tb_iid[tb_iid]
        else:
            comp_idx = next_extra_comp
            next_extra_comp += 1

        leaf_records.append(
            {
                "leaf_index": idx,
                "brick_instance_id": inst_id,
                "part_id": str(lf_dat.part_id),
                "tb_iid": tb_iid,
                "comp_idx": comp_idx,
                "is_gap_or_align_fault": is_gap_or_align_fault,
                "is_off_grid": inst_id in off_grid_set,
                "is_colliding": inst_id in colliding_set,
                "w_tris": w_tris,
                "dat_aabb": dat_aabb,
                "hull_aabb": hull_aabb,
                "pos_ldu": pos_ldu,
            }
        )

    c0_records = [r for r in leaf_records if r["comp_idx"] == 0 and not r["is_gap_or_align_fault"]]
    c0_dat_aabbs = [r["dat_aabb"] for r in c0_records if r["dat_aabb"] is not None]
    c0_hull_aabbs = [r["hull_aabb"] for r in c0_records if r["hull_aabb"] is not None]

    offenders: List[Dict[str, Any]] = []
    for rec_item in leaf_records:
        c_idx = int(rec_item["comp_idx"])
        is_fault = bool(rec_item["is_gap_or_align_fault"])
        if c_idx == 0 and not is_fault:
            continue

        dat_gap = 0.0
        if rec_item["dat_aabb"] is not None and c0_dat_aabbs:
            mn, mx = rec_item["dat_aabb"]
            dat_gap = min(_aabb_min_distance(mn, mx, b0, b1) for b0, b1 in c0_dat_aabbs)
        hull_gap = 0.0
        if rec_item["hull_aabb"] is not None and c0_hull_aabbs:
            hmn, hmx = rec_item["hull_aabb"]
            hull_gap = min(_aabb_min_distance(hmn, hmx, b0, b1) for b0, b1 in c0_hull_aabbs)

        eff_gap = round(max(dat_gap, hull_gap), 2)
        if is_fault:
            rgb = COLOR_GAP_CORAL
            comp_tag = f"C{c_idx}/GAP" if c_idx > 0 else "GAP"
            if rec_item["is_off_grid"]:
                reason_label = f"seating_gap ({eff_gap:.2f} LDU)"
            elif rec_item["is_colliding"]:
                reason_label = "collision_overlap"
            else:
                reason_label = f"dat_alignment_or_gap ({eff_gap:.1f} LDU)"
        else:
            comp_tag = f"C{c_idx}"
            if c_idx == 1:
                rgb = COLOR_C1_MAGENTA
            elif c_idx == 2:
                rgb = COLOR_C2_CYAN
            else:
                rgb = COLOR_C3_AMBER

            if eff_gap <= 0.05:
                reason_label = "touching_unclutched (0.0 LDU)"
            elif eff_gap <= 1.8:
                reason_label = f"seating_gap ({eff_gap:.2f} LDU)"
            else:
                reason_label = f"floating_gap ({eff_gap:.1f} LDU)"

        px, py, pz = rec_item["pos_ldu"]
        coord_txt = f"({_format_coord(px)}, {_format_coord(py)}, {_format_coord(pz)})"
        callout = f"[{comp_tag}] {rec_item['brick_instance_id']} · {rec_item['part_id']} · {coord_txt} LDU · {reason_label}"

        rec_item["highlight_rgb"] = rgb
        rec_item["comp_tag"] = comp_tag
        rec_item["nearest_c0_gap_ldu"] = eff_gap
        rec_item["reason_label"] = reason_label
        rec_item["callout_label"] = callout
        rec_item["highlighted_pixels_by_panel"] = {}
        offenders.append(rec_item)

    # Also detect global report-level sub-1.8 LDU mated joint gap when all leaves stayed in C_0
    if not offenders and triggered and leaf_records:
        top_rec = max(leaf_records, key=lambda r: float(r["pos_ldu"][2]))
        eff_gap = round(float(report.max_joint_gap_ldu), 2)
        px, py, pz = top_rec["pos_ldu"]
        coord_txt = f"({_format_coord(px)}, {_format_coord(py)}, {_format_coord(pz)})"
        reason_label = f"seating_gap ({eff_gap:.2f} LDU)"
        callout = f"[GAP] {top_rec['brick_instance_id']} · {top_rec['part_id']} · {coord_txt} LDU · {reason_label}"
        top_rec["highlight_rgb"] = COLOR_GAP_CORAL
        top_rec["comp_tag"] = "GAP"
        top_rec["nearest_c0_gap_ldu"] = eff_gap
        top_rec["reason_label"] = reason_label
        top_rec["callout_label"] = callout
        top_rec["highlighted_pixels_by_panel"] = {}
        offenders.append(top_rec)
        c0_records = [r for r in leaf_records if r is not top_rec]

    all_nonempty_tris = [r["w_tris"] for r in leaf_records if r["w_tris"].shape[0] > 0]
    all_pts = np.vstack(all_nonempty_tris).reshape(-1, 3) if all_nonempty_tris else np.zeros((0, 3), dtype=np.float64)

    c0_tris_list = [r["w_tris"] for r in c0_records if r["w_tris"].shape[0] > 0]
    if c0_tris_list:
        c0_tris = np.vstack(c0_tris_list)
        c0_rgb = np.broadcast_to(np.asarray(GHOST_C0_RGB, dtype=np.float64), (c0_tris.shape[0], 3))
        c0_alpha = np.full(c0_tris.shape[0], GHOST_C0_ALPHA, dtype=np.float64)
    else:
        c0_tris = np.zeros((0, 3, 3), dtype=np.float64)
        c0_rgb = np.zeros((0, 3), dtype=np.float64)
        c0_alpha = np.zeros((0,), dtype=np.float64)

    canvas = Image.new("RGB", (OVERLAY_WIDTH, OVERLAY_HEIGHT), BG_DARK_SLATE)
    draw = ImageDraw.Draw(canvas)

    # Header banner
    draw.rectangle([0, 0, OVERLAY_WIDTH - 1, HEADER_HEIGHT - 1], fill=HEADER_BG_SLATE)
    draw.line([(0, HEADER_HEIGHT - 1), (OVERLAY_WIDTH - 1, HEADER_HEIGHT - 1)], fill=BORDER_SLATE, width=1)

    comp_sizes = [len(c) for c in clutch_comps] if clutch_comps else [len(dat_leaves)]
    total_comp_cnt = max(int(report.clutch_component_count), len(comp_sizes))
    reasons_summary = "; ".join(report.reasons[:2]) if report.reasons else "NONE"
    if len(reasons_summary) > 108:
        reasons_summary = reasons_summary[:105] + "..."

    draw.text(
        (16, 10),
        (
            f"CLUTCH & .DAT ISOLATION OVERLAY  |  status={report.status.value}  |  "
            f"components={total_comp_cnt} (sizes={comp_sizes[:6]})  |  max_joint_gap={report.max_joint_gap_ldu:.2f} LDU"
        ),
        fill=(248, 250, 252),
    )
    draw.text(
        (16, 31),
        f"offenders={len(offenders)}  |  reasons={reasons_summary}",
        fill=(148, 163, 184),
    )

    legend_items: Sequence[Tuple[str, Tuple[int, int, int]]] = (
        ("C0 Ghosted", GHOST_C0_EDGE_RGB),
        ("C1 #ec4899", COLOR_C1_MAGENTA),
        ("C2 #06b6d4", COLOR_C2_CYAN),
        ("C3+ #f59e0b", COLOR_C3_AMBER),
        ("Gap/Align #f43f5e", COLOR_GAP_CORAL),
    )
    lx = OVERLAY_WIDTH - 590
    for lbl, lcol in legend_items:
        draw.rectangle([lx, 18, lx + 14, 32], fill=lcol, outline=(226, 232, 240))
        draw.text((lx + 20, 19), lbl, fill=(226, 232, 240))
        lx += 116

    # Render each of the 3 panels (`FRONT`, `TOP_PLANFORM`, `FRONT_ISO_3_4`)
    for p_idx, (panel_name, az_deg, el_deg) in enumerate(OVERLAY_PANEL_SPECS):
        px0 = p_idx * PANEL_WIDTH
        py0 = HEADER_HEIGHT
        center, px_per_ldu, right, up = _compute_panel_fit(
            all_pts, az_deg, el_deg, PANEL_WIDTH, VIEWPORT_RENDER_HEIGHT
        )

        # Pass 1: Ghosted C_0 shell over #0f172a
        base_rgb, c0_mask = _rasterize_triangles_ortho(
            c0_tris,
            c0_rgb,
            c0_alpha,
            azimuth_deg=az_deg,
            elevation_deg=el_deg,
            width=PANEL_WIDTH,
            height=VIEWPORT_RENDER_HEIGHT,
            shaded=True,
            draw_edges=False,
            bg_rgb=BG_DARK_SLATE,
            fixed_bounds_center_and_scale=(center, px_per_ldu),
        )
        if c0_mask.any():
            edge = np.zeros_like(c0_mask)
            edge[:, 1:] |= c0_mask[:, 1:] != c0_mask[:, :-1]
            edge[1:, :] |= c0_mask[1:, :] != c0_mask[:-1, :]
            base_rgb[edge] = np.asarray(GHOST_C0_EDGE_RGB, dtype=np.uint8)

        # Pass 2: Unoccluded 100%-opaque highlighted offenders with crisp halo outline
        projected_targets: List[Tuple[Dict[str, Any], float, float]] = []
        cx_px = 0.5 * float(PANEL_WIDTH)
        cy_px = 0.5 * float(VIEWPORT_RENDER_HEIGHT)

        for off in offenders:
            otris = off["w_tris"]
            ocol = off["highlight_rgb"]
            if otris.shape[0] > 0:
                orgb_in = np.broadcast_to(np.asarray(ocol, dtype=np.float64), (otris.shape[0], 3))
                oalp_in = np.ones(otris.shape[0], dtype=np.float64)
                off_rgb, off_mask = _rasterize_triangles_ortho(
                    otris,
                    orgb_in,
                    oalp_in,
                    azimuth_deg=az_deg,
                    elevation_deg=el_deg,
                    width=PANEL_WIDTH,
                    height=VIEWPORT_RENDER_HEIGHT,
                    shaded=True,
                    draw_edges=False,
                    bg_rgb=BG_DARK_SLATE,
                    fixed_bounds_center_and_scale=(center, px_per_ldu),
                )
                px_cnt = int(np.count_nonzero(off_mask))
                off["highlighted_pixels_by_panel"][panel_name] = px_cnt
                if px_cnt > 0:
                    # 1-px bright halo around highlighted detached/gap brick so touching seams pop unambiguously
                    halo = np.zeros_like(off_mask)
                    halo[:, 1:] |= off_mask[:, :-1] & (~off_mask[:, 1:])
                    halo[:, :-1] |= off_mask[:, 1:] & (~off_mask[:, :-1])
                    halo[1:, :] |= off_mask[:-1, :] & (~off_mask[1:, :])
                    halo[:-1, :] |= off_mask[1:, :] & (~off_mask[:-1, :])
                    halo_rgb = COLOR_GAP_CORAL if off["is_gap_or_align_fault"] else (248, 250, 252)
                    base_rgb[halo] = np.asarray(halo_rgb, dtype=np.uint8)
                    base_rgb[off_mask] = off_rgb[off_mask]

                    ys, xs = np.nonzero(off_mask)
                    u_c = float(np.mean(xs))
                    v_c = float(np.mean(ys))
                    projected_targets.append((off, u_c, v_c))
                    continue

            off["highlighted_pixels_by_panel"][panel_name] = 0
            p3 = np.asarray(off["pos_ldu"], dtype=np.float64) - center
            u_c = float(np.clip(float(p3 @ right) * px_per_ldu + cx_px, 12.0, PANEL_WIDTH - 12.0))
            v_c = float(np.clip(cy_px - float(p3 @ up) * px_per_ldu, 12.0, VIEWPORT_RENDER_HEIGHT - 12.0))
            projected_targets.append((off, u_c, v_c))

        panel_img = Image.fromarray(base_rgb, mode="RGB")
        canvas.paste(panel_img, (px0, py0))

        # Panel title & divider lines
        if p_idx > 0:
            draw.line([(px0, py0), (px0, OVERLAY_HEIGHT - 1)], fill=BORDER_SLATE, width=1)
        draw.line(
            [(px0, py0 + VIEWPORT_RENDER_HEIGHT), (px0 + PANEL_WIDTH - 1, py0 + VIEWPORT_RENDER_HEIGHT)],
            fill=(30, 41, 59),
            width=1,
        )
        draw.rectangle([px0 + 10, py0 + 8, px0 + 178, py0 + 28], fill=(30, 41, 59), outline=BORDER_SLATE)
        draw.text((px0 + 18, py0 + 12), panel_name, fill=(226, 232, 240))

        # Stacked non-overlapping margin callout pills in dedicated bottom band `y ∈ [py0 + 440 .. 672]`
        max_pills = min(len(projected_targets), 7)
        pill_start_y = py0 + VIEWPORT_RENDER_HEIGHT + 8
        pill_step_y = 25
        for k_idx, (off, u_c, v_c) in enumerate(projected_targets[:max_pills]):
            ocol = off["highlight_rgb"]
            tx = int(round(px0 + u_c))
            ty = int(round(py0 + v_c))
            pill_y0 = pill_start_y + k_idx * pill_step_y
            pill_y1 = pill_y0 + 21
            pill_x0 = px0 + 10
            pill_x1 = px0 + PANEL_WIDTH - 10

            # Target ring & leader line down to the stacked margin pill
            anchor_x = int(np.clip(tx, pill_x0 + 18, pill_x1 - 18))
            draw.ellipse([tx - 5, ty - 5, tx + 5, ty + 5], outline=ocol, width=2)
            draw.line([(tx, ty + 5), (anchor_x, pill_y0)], fill=ocol, width=1)
            draw.rectangle([pill_x0, pill_y0, pill_x1, pill_y1], fill=(30, 41, 59), outline=ocol, width=1)
            draw.rectangle([pill_x0, pill_y0, pill_x0 + 6, pill_y1], fill=ocol)

            lbl_txt = str(off["callout_label"])
            if len(lbl_txt) > 84:
                lbl_txt = lbl_txt[:81] + "..."
            draw.text((pill_x0 + 12, pill_y0 + 4), lbl_txt, fill=(241, 245, 249))

        if len(projected_targets) > max_pills:
            extra_cnt = len(projected_targets) - max_pills
            draw.text(
                (px0 + 14, pill_start_y + max_pills * pill_step_y),
                f"+{extra_cnt} additional detached/gap bricks omitted from margin stack",
                fill=(148, 163, 184),
            )

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path, format="PNG")

    offender_summaries = [
        {
            "component_index": int(o["comp_idx"]),
            "component_tag": str(o["comp_tag"]),
            "brick_instance_id": str(o["brick_instance_id"]),
            "part_id": str(o["part_id"]),
            "color_hex": _rgb_to_hex(o["highlight_rgb"]),
            "pos_ldu": [float(v) for v in o["pos_ldu"]],
            "nearest_c0_gap_ldu": float(o["nearest_c0_gap_ldu"]),
            "reason": str(o["reason_label"]),
            "callout_label": str(o["callout_label"]),
            "highlighted_pixels_by_panel": dict(o["highlighted_pixels_by_panel"]),
        }
        for o in offenders
    ]

    metadata: Dict[str, Any] = {
        "width": OVERLAY_WIDTH,
        "height": OVERLAY_HEIGHT,
        "panel_names": [p[0] for p in OVERLAY_PANEL_SPECS],
        "triggered": triggered,
        "dat_passed": bool(report.passed),
        "dat_status": report.status.value,
        "reasons": list(report.reasons),
        "clutch_component_count": total_comp_cnt,
        "clutch_component_sizes": comp_sizes,
        "max_joint_gap_ldu": float(report.max_joint_gap_ldu),
        "primary_component_instance_count": len(c0_records),
        "highlighted_offenders": offender_summaries,
        "callout_labels": [str(o["callout_label"]) for o in offenders],
    }
    return canvas, metadata
