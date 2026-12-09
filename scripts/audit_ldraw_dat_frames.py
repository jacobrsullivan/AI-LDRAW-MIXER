#!/usr/bin/env python3
"""
Full-Catalog Official LDraw `.dat` & Connector Frame Parity Audit (`scripts/audit_ldraw_dat_frames.py`).

Scans all compiled catalog part IDs (`BRICK_CATALOG ∪ EXTENDED_BRICK_CATALOG ∪ COMPILED_LDRAW_CATALOG ∪
LANDMARK_DETAIL_INDEX`, `16,085` parts) against the active official LDraw `.dat` library (`LDRAW_DIR`),
evaluating the exact exported Type-1 transform emitted by `topo_brick`'s `_topo_brick_se3_to_ldraw_line`
at `Identity` (`t_tb = (0,0,0), R_tb = I`) and classifying every mold across unified error bands:
  - `<= 4.5 LDU`: Exact `.dat` alignment within `4.0 LDU` stud height + `0.5 LDU` chamfer tolerance
  - `(4.5, 6.0] LDU`: Explicitly audited borderline band (conservative collision box vs. stud/pin protrusion vs. frame offset)
  - `> 6.0 LDU`: Classified into conservative multi-box envelope / pin protrusion vs. genuine SE(3) export/import datum error

Records pinned LDraw library metadata (release update header + `LDConfig.ldr` SHA-256, zero personal host paths)
and writes `src/mixer_architect/assets/ldraw_dat_frame_audit.json`.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Set, Tuple
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
for p_cand in (REPO_ROOT / "src", REPO_ROOT / "vendor"):
    if str(p_cand) not in sys.path:
        sys.path.insert(0, str(p_cand))


CONNECTOR_SUBFILE_PREFIXES = (
    "stud.dat",
    "stud2.dat",
    "stud2a.dat",
    "stud3.dat",
    "stud4.dat",
    "stud4a.dat",
    "stud6.dat",
    "stud6a.dat",
    "stud10.dat",
    "studp01.dat",
    "peghole.dat",
    "connect.dat",
    "axle.dat",
    "axlehol",
)


def _extract_ldraw_library_identity(ld_root: Path) -> Dict[str, Any]:
    ldcfg = ld_root / "LDConfig.ldr"
    ldcfg_sha = hashlib.sha256(ldcfg.read_bytes()).hexdigest() if ldcfg.is_file() else None
    org_header = "UNKNOWN"
    if ldcfg.is_file():
        for line in ldcfg.read_text(encoding="utf-8", errors="ignore").splitlines()[:25]:
            if "!LDRAW_ORG" in line:
                org_header = line.strip()
                break
    parts_dir = ld_root / "parts"
    p_dir = ld_root / "p"
    parts_count = sum(1 for f in parts_dir.glob("*.dat")) if parts_dir.is_dir() else 0
    prims_count = sum(1 for f in p_dir.glob("*.dat")) if p_dir.is_dir() else 0
    return {
        "ldconfig_org_header": org_header,
        "ldconfig_sha256": ldcfg_sha,
        "official_parts_dat_count": parts_count,
        "official_primitives_dat_count": prims_count,
    }


def build_dat_index(ld_root: Path) -> Dict[str, Path]:
    """Build fast case-insensitive relative lookup index across `parts/`, `p/`, `parts/s/`, `p/48/`, `p/8/`."""
    idx: Dict[str, Path] = {}
    # Precedence: parts -> p -> parts/s -> p/48 -> p/8 -> models
    for sub in ("models", "p/8", "p/48", "parts/s", "p", "parts"):
        d = ld_root / sub
        if not d.is_dir():
            continue
        rel_sub = sub.lower()
        for f in d.rglob("*.dat"):
            rel_inside = f.relative_to(d).as_posix().lower()
            idx[f"{rel_sub}/{rel_inside}"] = f
            # LDraw Type-1 references use `s/...`, `48/...`, `8/...`, or bare `<name>.dat`
            if sub == "parts/s":
                idx[f"s/{rel_inside}"] = f
            elif sub == "p/48":
                idx[f"48/{rel_inside}"] = f
            elif sub == "p/8":
                idx[f"8/{rel_inside}"] = f
            else:
                idx[rel_inside] = f
    return idx


def run_full_catalog_audit(ld_root: Path, out_json: Path) -> Dict[str, Any]:
    import topo_brick as tb
    from topo_brick.interface.brick_catalog import (
        BRICK_CATALOG,
        EXTENDED_BRICK_CATALOG,
        ConnectorType,
        PortPolarity,
        get_brick_primitive,
    )
    from topo_brick.interface.landmark_detail_index import LANDMARK_DETAIL_INDEX
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG
    from topo_brick.interface.se3_kinematics import (
        ContinuousSE3Pose,
        _C_LDRAW_TO_ZUP,
        _topo_brick_se3_to_ldraw_line,
    )

    t0 = time.perf_counter()
    COMPILED_LDRAW_CATALOG._ensure_loaded()
    LANDMARK_DETAIL_INDEX._ensure_loaded()
    dat_idx = build_dat_index(ld_root)

    male_stud_subfiles = {"stud.dat", "stud2.dat", "stud2a.dat", "stud10.dat", "studp01.dat"}

    @lru_cache(maxsize=32768)
    def _load_local_points_and_connectors(
        norm_ref: str, depth: int = 0
    ) -> Tuple[np.ndarray, Tuple[Tuple[str, float, float, float, float, float, float], ...]]:
        """
        Return `(verts_N3_ldraw, connector_subfiles_tuple)` in local LDraw (`-Y` up) coordinates,
        caching every primitive/subpart so `stud.dat` & `box5.dat` are parsed once across 16,085 parts.
        Each connector entry is `(sub_ref, tx, ty, tz, ux, uy, uz)` in local LDraw coordinates.
        """
        if depth > 12:
            return np.empty((0, 3), dtype=np.float64), ()
        p_file = dat_idx.get(norm_ref)
        if p_file is None:
            return np.empty((0, 3), dtype=np.float64), ()

        pts_chunks: List[np.ndarray] = []
        conns: List[Tuple[str, float, float, float, float, float, float]] = []
        for raw_line in p_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw_line.strip()
            if not s or s[0] not in ("1", "3", "4"):
                continue
            toks = s.split()
            lt = toks[0]
            try:
                if lt == "1" and len(toks) >= 15:
                    tx, ty, tz = float(toks[2]), float(toks[3]), float(toks[4])
                    rc = np.array([float(x) for x in toks[5:14]], dtype=np.float64).reshape(3, 3)
                    tc = np.array([tx, ty, tz], dtype=np.float64)
                    sub_ref = " ".join(toks[14:]).replace("\\", "/").lower()
                    base_ref = sub_ref.rsplit("/", 1)[-1]
                    up_loc = rc @ np.array([0.0, -1.0, 0.0], dtype=np.float64)
                    un = float(np.linalg.norm(up_loc))
                    if un > 1e-8:
                        up_loc = up_loc / un
                    if any(sub_ref == cp or sub_ref.endswith("/" + cp) or sub_ref.startswith(cp) for cp in CONNECTOR_SUBFILE_PREFIXES):
                        conns.append((base_ref, tx, ty, tz, float(up_loc[0]), float(up_loc[1]), float(up_loc[2])))
                    if "stud-logo" in sub_ref or sub_ref.startswith(("48/", "8/")):
                        continue
                    # For stud*.dat, use fast analytic cylinder bounds (-6..-4..6) to avoid 100k facet expansion
                    if base_ref in ("stud.dat", "stud2.dat", "stud2a.dat", "stud4.dat", "stud4a.dat"):
                        # LDraw stud.dat spans x,z in [-6, 6] and y in [-4, 0]
                        stud_pts = np.array(
                            [[-6.0, -4.0, -6.0], [6.0, 0.0, 6.0], [-6.0, 0.0, 6.0], [6.0, -4.0, -6.0]],
                            dtype=np.float64,
                        )
                        pts_chunks.append((stud_pts @ rc.T) + tc)
                        continue
                    sub_pts, sub_conns = _load_local_points_and_connectors(sub_ref, depth + 1)
                    if sub_pts.shape[0] > 0:
                        pts_chunks.append((sub_pts @ rc.T) + tc)
                    for sc_name, sx, sy, sz, sux, suy, suz in sub_conns:
                        cw = rc @ np.array([sx, sy, sz], dtype=np.float64) + tc
                        cu = rc @ np.array([sux, suy, suz], dtype=np.float64)
                        cun = float(np.linalg.norm(cu))
                        if cun > 1e-8:
                            cu = cu / cun
                        conns.append((sc_name, float(cw[0]), float(cw[1]), float(cw[2]), float(cu[0]), float(cu[1]), float(cu[2])))
                elif lt == "3" and len(toks) >= 11:
                    pts_chunks.append(np.array([float(x) for x in toks[2:11]], dtype=np.float64).reshape(3, 3))
                elif lt == "4" and len(toks) >= 14:
                    pts_chunks.append(np.array([float(x) for x in toks[2:14]], dtype=np.float64).reshape(4, 3))
            except ValueError:
                continue

        if not pts_chunks:
            return np.empty((0, 3), dtype=np.float64), tuple(conns)
        all_pts = np.vstack(pts_chunks)
        # Keep extremal + hull sample points if huge so memory stays tiny across 16k parts
        if all_pts.shape[0] > 64:
            mn = np.min(all_pts, axis=0, keepdims=True)
            mx = np.max(all_pts, axis=0, keepdims=True)
            step = max(1, all_pts.shape[0] // 48)
            all_pts = np.vstack([mn, mx, all_pts[::step]])
        return all_pts, tuple(conns)

    lm_pids: Set[str] = {r.part_id for lst in LANDMARK_DETAIL_INDEX._by_role.values() for r in lst}
    all_pids = sorted(
        set(BRICK_CATALOG.keys())
        | set(EXTENDED_BRICK_CATALOG.keys())
        | set(COMPILED_LDRAW_CATALOG._raw_parts.keys())
        | lm_pids
    )

    ident = ContinuousSE3Pose.from_matrix_and_pos(np.eye(3), (0.0, 0.0, 0.0), orthonormalize=False)

    missing_dat_ids: List[str] = []
    band_pass_le_4_5: int = 0
    band_borderline_4_5_to_6_0: List[Dict[str, Any]] = []
    band_gt_6_0_frame_errors: List[Dict[str, Any]] = []
    band_gt_6_0_benign_protrusion_or_hull: List[Dict[str, Any]] = []
    quarantined_molds: List[str] = []

    for pid in all_pids:
        norm_key = f"{pid.lower()}.dat"
        if norm_key not in dat_idx:
            missing_dat_ids.append(pid)
            continue
        pts_ld, conns_ld = _load_local_points_and_connectors(norm_key, 0)
        if pts_ld.shape[0] == 0:
            missing_dat_ids.append(pid)
            continue

        prim = get_brick_primitive(pid)
        is_native = bool(getattr(prim, "is_ldraw_native_frame", False))
        in_tier_a = pid in EXTENDED_BRICK_CATALOG or pid in BRICK_CATALOG
        in_lm = pid in lm_pids

        line = _topo_brick_se3_to_ldraw_line(pid, ident, 15)
        toks = line.split()
        t_ld = np.array([float(toks[2]), float(toks[3]), float(toks[4])], dtype=np.float64)
        R_ld = np.array([float(x) for x in toks[5:14]], dtype=np.float64).reshape(3, 3)

        pts_zup = ((pts_ld @ R_ld.T) + t_ld[None, :]) @ _C_LDRAW_TO_ZUP.T
        mn = np.min(pts_zup, axis=0)
        mx = np.max(pts_zup, axis=0)

        hmin = np.array(
            [
                min(b.xmin for b in prim.hull_boxes),
                min(b.ymin for b in prim.hull_boxes),
                min(b.zmin for b in prim.hull_boxes),
            ],
            dtype=np.float64,
        )
        hmax = np.array(
            [
                max(b.xmax for b in prim.hull_boxes),
                max(b.ymax for b in prim.hull_boxes),
                max(b.zmax for b in prim.hull_boxes),
            ],
            dtype=np.float64,
        )

        # Raw coordinate deviations before stud allowance
        dx_min = abs(float(mn[0] - hmin[0]))
        dy_min = abs(float(mn[1] - hmin[1]))
        dz_min = abs(float(mn[2] - hmin[2]))
        dx_max = abs(float(mx[0] - hmax[0]))
        dy_max = abs(float(mx[1] - hmax[1]))
        # Upward studs protrude +4.0 LDU above hull zmax when zmax represents brick top plane
        dz_max_adj = max(0.0, float(mx[2] - hmax[2]) - 4.5) if mx[2] >= hmax[2] else abs(float(mx[2] - hmax[2]))

        # Also check side-stud / clip / hinge protrusions explicitly declared on `prim.ports`
        port_xs = [float(p.local_frame.pos[0]) for p in prim.ports]
        port_ys = [float(p.local_frame.pos[1]) for p in prim.ports]
        port_zs = [float(p.local_frame.pos[2]) for p in prim.ports]
        env_xmin = min([float(hmin[0]), *(x - 6.0 for x in port_xs)])
        env_xmax = max([float(hmax[0]), *(x + 6.0 for x in port_xs)])
        env_ymin = min([float(hmin[1]), *(y - 6.0 for y in port_ys)])
        env_ymax = max([float(hmax[1]), *(y + 6.0 for y in port_ys)])
        env_zmax = max([float(hmax[2]) + 4.5, *(z + 6.0 for z in port_zs)])

        raw_err = max(dx_min, dy_min, dz_min, dx_max, dy_max, dz_max_adj)

        # Also check two-way male stud port 3D position + axis orientation against official `.dat` `stud*.dat` subfiles!
        # Every declared `tb` STUD port must have a real `.dat` male stud within `<= 5.0 LDU` & `dot >= 0.90` (so the
        # kernel can never clutch onto a phantom corner stud like `87081`), AND every `.dat` male stud must match a `tb` port.
        stud_port_err = 0.0
        if not is_native:
            male_dat_studs = [
                (
                    _C_LDRAW_TO_ZUP @ ((R_ld @ np.array([sx, sy, sz], dtype=np.float64)) + t_ld),
                    _C_LDRAW_TO_ZUP @ (R_ld @ np.array([ux, uy, uz], dtype=np.float64)),
                )
                for sc_n, sx, sy, sz, ux, uy, uz in conns_ld
                if sc_n in male_stud_subfiles
            ]
            tb_male_ports = [
                (
                    np.array(pt.local_frame.pos, dtype=np.float64),
                    np.array(pt.local_frame.z_axis, dtype=np.float64),
                )
                for pt in prim.ports
                if pt.polarity == PortPolarity.STUD
                and pt.connector_type in (ConnectorType.STANDARD_STUD, ConnectorType.HOLLOW_STUD)
            ]
            if male_dat_studs:
                if not tb_male_ports:
                    stud_port_err = max(stud_port_err, 16.0)
                else:
                    for p_pos, p_ax in tb_male_ports:
                        dists_s = [float(np.linalg.norm(ms[0] - p_pos)) for ms in male_dat_studs]
                        bi = int(np.argmin(dists_s))
                        s_dist = dists_s[bi]
                        s_dot = float(np.dot(male_dat_studs[bi][1], p_ax))
                        if s_dist > 5.0 or s_dot < 0.90:
                            stud_port_err = max(stud_port_err, max(s_dist, 16.0 if s_dot < 0.90 else 0.0))
                    for ms_pos, ms_ax in male_dat_studs:
                        dists_p = [float(np.linalg.norm(ms_pos - p[0])) for p in tb_male_ports]
                        bj = int(np.argmin(dists_p))
                        p_dist = dists_p[bj]
                        p_dot = float(np.dot(ms_ax, tb_male_ports[bj][1]))
                        if p_dist > 5.0 or p_dot < 0.90:
                            stud_port_err = max(stud_port_err, max(p_dist, 16.0 if p_dot < 0.90 else 0.0))

        raw_err = max(raw_err, stud_port_err)

        # Check centroid translation shift: genuine datum/rotation errors displace the center or zmin!
        dat_center = 0.5 * (mn + mx)
        hull_center = 0.5 * (hmin + hmax)
        center_shift_xy = float(np.max(np.abs(dat_center[:2] - hull_center[:2])))
        zmin_shift = abs(float(mn[2] - hmin[2]))

        rec_summary = {
            "part_id": pid,
            "in_tier_a": in_tier_a,
            "in_landmarks": in_lm,
            "is_ldraw_native_frame": is_native,
            "max_aabb_err_ldu": round(raw_err, 2),
            "center_shift_xy_ldu": round(center_shift_xy, 2),
            "zmin_shift_ldu": round(zmin_shift, 2),
            "dat_aabb_zup": [round(float(v), 1) for v in (*mn, *mx)],
            "hull_aabb_tb": [int(v) for v in (*hmin, *hmax)],
            "connector_subfile_count": len(conns_ld),
        }

        if raw_err <= 4.5:
            band_pass_le_4_5 += 1
            continue

        # Distinguish genuine frame/datum errors vs conservative quantized shadow hull boxes on TIER_B
        # (LDCad shadow compiler quantizes hull_boxes to integer LDU lattice, while curved/decorative .dat parts
        # can have thin tips/studs or quantized base boxes differing by a few LDU even when origin is identical).
        outside_port_env = max(
            0.0,
            float(env_xmin - mn[0]),
            float(mn[0] - hmin[0]) if mn[0] > hmin[0] + 6.0 else 0.0,
            float(mx[0] - env_xmax),
            float(hmax[0] - mx[0]) if hmax[0] > mx[0] + 6.0 else 0.0,
            float(env_ymin - mn[1]),
            float(mn[1] - hmin[1]) if mn[1] > hmin[1] + 6.0 else 0.0,
            float(mx[1] - env_ymax),
            float(hmax[1] - mx[1]) if hmax[1] > mx[1] + 6.0 else 0.0,
            abs(float(mn[2] - hmin[2])),
            float(mx[2] - env_zmax),
        )

        if raw_err <= 6.0:
            cls_tag = (
                "FRAME_DATUM_OFFSET"
                if (not is_native and (center_shift_xy > 4.5 or zmin_shift > 4.5))
                else "STUD_PROTRUSION_OR_QUANTIZED_ENVELOPE"
            )
            rec_summary["classification"] = cls_tag
            band_borderline_4_5_to_6_0.append(rec_summary)
            if cls_tag == "FRAME_DATUM_OFFSET":
                quarantined_molds.append(pid)
        else:
            # > 6.0 LDU: Quarantine ALL non-native (hand-authored TIER_A) outliers AND any native-frame part
            # whose zmin or XY center shifts significantly (> 8.0 LDU, e.g., 58176 zmin=0 vs hull zmin=10)
            is_frame_error = (not is_native) or (zmin_shift > 6.0) or (center_shift_xy > 8.0 and outside_port_env > 8.0)
            if is_frame_error:
                rec_summary["classification"] = (
                    "HAND_AUTHORED_TIER_A_FRAME_ERROR" if not is_native else "NATIVE_SHADOW_HULL_ZMIN_OR_ENVELOPE_OFFSET"
                )
                band_gt_6_0_frame_errors.append(rec_summary)
                quarantined_molds.append(pid)
            else:
                rec_summary["classification"] = "CONSERVATIVE_SHADOW_COLLISION_ENVELOPE"
                band_gt_6_0_benign_protrusion_or_hull.append(rec_summary)

    elapsed_s = round(time.perf_counter() - t0, 2)
    quarantined_sorted = sorted(set(quarantined_molds))
    tier_a_quarantined = sorted(p for p in quarantined_sorted if p in EXTENDED_BRICK_CATALOG or p in BRICK_CATALOG)
    lm_quarantined = sorted(p for p in quarantined_sorted if p in lm_pids)

    report = {
        "schema_version": "1.0.0",
        "upstream_topo_brick_version": getattr(tb, "__version__", "5.2.0"),
        "ldraw_library_identity": _extract_ldraw_library_identity(ld_root),
        "audit_elapsed_s": elapsed_s,
        "thresholds_ldu": {
            "pass_max_ldu": 4.5,
            "borderline_band_ldu": [4.5, 6.0],
            "outlier_gt_ldu": 6.0,
        },
        "counts": {
            "total_catalog_ids": len(all_pids),
            "checked_with_official_dat": len(all_pids) - len(missing_dat_ids),
            "missing_official_dat": len(missing_dat_ids),
            "pass_le_4_5_ldu": band_pass_le_4_5,
            "borderline_4_5_to_6_0_ldu": len(band_borderline_4_5_to_6_0),
            "gt_6_0_frame_or_zmin_errors": len(band_gt_6_0_frame_errors),
            "gt_6_0_conservative_shadow_envelopes": len(band_gt_6_0_benign_protrusion_or_hull),
            "total_quarantined_molds": len(quarantined_sorted),
            "tier_a_quarantined_molds": len(tier_a_quarantined),
            "landmark_quarantined_molds": len(lm_quarantined),
        },
        "quarantined_mold_ids": quarantined_sorted,
        "tier_a_quarantined_mold_ids": tier_a_quarantined,
        "landmark_quarantined_mold_ids": lm_quarantined,
        "missing_official_dat_sample": missing_dat_ids[:50],
        "borderline_4_5_to_6_0_records": band_borderline_4_5_to_6_0[:120],
        "tier_a_and_landmark_error_records": [
            r for r in band_gt_6_0_frame_errors if r["in_tier_a"] or r["in_landmarks"]
        ],
        "native_shadow_zmin_or_envelope_sample": [
            r for r in band_gt_6_0_frame_errors if r["is_ldraw_native_frame"]
        ][:120],
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    from mixer_studio_server.routes_ldraw_assets import resolve_active_ldraw_dir

    parser = argparse.ArgumentParser(description="Audit all compiled catalog IDs against official LDraw .dat files.")
    parser.add_argument("--ldraw-dir", type=Path, default=None, help="Path to official LDraw library.")
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "src" / "mixer_architect" / "assets" / "ldraw_dat_frame_audit.json",
        help="Output JSON audit path.",
    )
    args = parser.parse_args()

    ld_dir = args.ldraw_dir or resolve_active_ldraw_dir()
    if ld_dir is None or not (ld_dir / "parts").is_dir():
        raise SystemExit("ERROR: Official LDraw library not found. Set LDRAW_DIR or pass --ldraw-dir.")

    rep = run_full_catalog_audit(ld_dir, args.output)
    print(json.dumps(rep["counts"], indent=2))


if __name__ == "__main__":
    main()
