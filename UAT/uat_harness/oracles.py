"""
Paired Known-Good / Known-Bad UAT Oracles (`UAT/uat_harness/oracles.py`).

Implements `docs/plans/archive/enhancement-UAT-capabilities-27Nov.md` (`P1` findings #7 & `Prove the oracle`):
  1. `verify_mpd_document_identity_oracle`: compares raw & canonical digests, strict LDraw parse, piece count,
     and distinguishing `(part_id, color_id, rounded_world_pos)` signatures (catches 5-pc starter wrong save,
     rejected LDraw text, AND same-piece-count wrong-color models!).
  2. `verify_bricklink_xml_and_5bucket_oracle`: compares every `<ITEM>` lot by `(ITEMID, mapped BrickLink COLOR, MINQTY)`
     against `parse_mpd_world_instances` + `load_color_crosswalk()`, plus all 5 ledger buckets against supplied stock
     (catches part or color substitutions that preserve `sum(MINQTY)`!).
  3. `verify_colocated_handle_void_oracle`: requires a nonempty `source_handle_hole_mask` AND enclosed interior
     void pixels (`binary_fill_holes(fg) & ~fg`) that overlap `source_handle_hole_mask` (catches both solid handles
     and displaced openings away from the expected handle!).
  4. `verify_studio_screenshot_asymmetric_landmarks_oracle`: checks untouched Studio canvas PNG bounds (unclipped
     margins) and asymmetric color-landmark horizontal chirality (`centroid_x(red) - centroid_x(white)`), catching
     horizontally mirrored or viewport-clipped renders!
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys
from typing import Any, Dict, Optional, Tuple
from xml.etree import ElementTree
import numpy as np
from PIL import Image
from scipy.ndimage import binary_fill_holes, binary_opening

REPO_ROOT = Path(__file__).resolve().parents[2]
_BRICKLINK_PART_NUMBERS = REPO_ROOT / "src/mixer_architect/assets/inventories/bricklink_part_numbers.json"
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.identity_and_locks import parse_mpd_world_instances  # noqa: E402
from mixer_architect.inventory_ledger import load_color_crosswalk  # noqa: E402

from .assertions import AssertionRecorder  # noqa: E402
from .schema import canonical_mpd_sha256_from_bytes, sha256_bytes  # noqa: E402


def extract_mpd_signature(mpd_text: str) -> Dict[str, Any]:
    """Extract deterministic piece count, `(part_id, color_id)` multiset, and `(part_id, color_id, R, t)` pose signature."""
    leaves, _ = parse_mpd_world_instances(mpd_text, default_parent_color=15)
    color_part_counts: Counter[Tuple[str, int]] = Counter()
    pose_set: Counter[Tuple[str, int, Tuple[int, int, int], Tuple[Tuple[float, float, float], ...]]] = Counter()
    for lf in leaves:
        pid = lf.part_id.lower()
        cid = int(lf.resolved_color_id)
        pos = tuple(int(round(float(v))) for v in lf.world_t_rounded)
        rot = lf.world_R_rounded
        color_part_counts[(pid, cid)] += 1
        pose_set[(pid, cid, pos, rot)] += 1
    return {
        "piece_count": len(leaves),
        "color_part_counts": dict(sorted((f"{p}:{c}", q) for (p, c), q in color_part_counts.items())),
        "pose_counts": dict(
            sorted(
                (f"{p}:{c}@{pos[0]},{pos[1]},{pos[2]}|{rot}", q)
                for (p, c, pos, rot), q in pose_set.items()
            )
        ),
    }


def verify_mpd_document_identity_oracle(
    observed_path: Path,
    expected_mpd_text: str,
    *,
    recorder: Optional[AssertionRecorder] = None,
    label: str = "mpd_identity",
    require_exact_raw_bytes: bool = False,
    forbidden_substrings: Tuple[str, ...] = ("malformed_rejected_line",),
) -> Dict[str, Any]:
    rec = recorder or AssertionRecorder(fail_fast=False)
    if not observed_path.is_file():
        rec.record(f"{label}_file_exists", False, expected=str(observed_path), observed="MISSING")
        return {"passed": False, "mismatch_kind": "MISSING_FILE", "observed_path": str(observed_path)}

    raw_bytes = observed_path.read_bytes()
    obs_raw_sha = sha256_bytes(raw_bytes)
    obs_canon_sha = canonical_mpd_sha256_from_bytes(raw_bytes)
    exp_bytes = expected_mpd_text.encode("utf-8")
    exp_raw_sha = sha256_bytes(exp_bytes)
    exp_canon_sha = canonical_mpd_sha256_from_bytes(exp_bytes)

    obs_text = raw_bytes.decode("utf-8", errors="replace")
    for bad_sub in forbidden_substrings:
        if bad_sub and bad_sub in obs_text:
            rec.record(
                f"{label}_zero_rejected_text",
                False,
                expected=f"no {bad_sub!r}",
                observed=f"found {bad_sub!r}",
            )
            return {
                "passed": False,
                "mismatch_kind": "REJECTED_TEXT_LEAKED",
                "observed_path": str(observed_path),
                "raw_sha256": obs_raw_sha,
            }

    try:
        obs_sig = extract_mpd_signature(obs_text)
    except Exception as exc:
        rec.record(f"{label}_valid_mpd_parse", False, expected="valid LDraw MPD", observed=str(exc))
        return {
            "passed": False,
            "mismatch_kind": "INVALID_MPD_PARSE",
            "error": str(exc),
            "observed_path": str(observed_path),
            "raw_sha256": obs_raw_sha,
        }

    if obs_sig["piece_count"] == 0:
        rec.record(f"{label}_nonempty_mpd", False, expected="> 0 bricks", observed=0)
        return {
            "passed": False,
            "mismatch_kind": "INVALID_OR_EMPTY_MPD",
            "observed_path": str(observed_path),
            "raw_sha256": obs_raw_sha,
        }

    exp_sig = extract_mpd_signature(expected_mpd_text)
    cnt_ok = obs_sig["piece_count"] == exp_sig["piece_count"]
    col_ok = obs_sig["color_part_counts"] == exp_sig["color_part_counts"]
    pose_ok = obs_sig["pose_counts"] == exp_sig["pose_counts"]
    raw_ok = (obs_raw_sha == exp_raw_sha) if require_exact_raw_bytes else True
    canon_ok = obs_canon_sha == exp_canon_sha

    rec.check_eq(f"{label}_piece_count", obs_sig["piece_count"], exp_sig["piece_count"])
    rec.check_eq(f"{label}_color_part_lots", obs_sig["color_part_counts"], exp_sig["color_part_counts"])
    rec.check_eq(f"{label}_part_color_poses", obs_sig["pose_counts"], exp_sig["pose_counts"])
    rec.check_eq(f"{label}_canonical_mpd_sha256", obs_canon_sha, exp_canon_sha)
    if require_exact_raw_bytes:
        rec.check_eq(f"{label}_raw_sha256", obs_raw_sha, exp_raw_sha)

    mismatch_kind = "NONE"
    if not cnt_ok:
        mismatch_kind = "PIECE_COUNT_MISMATCH"
    elif not col_ok:
        mismatch_kind = "SAME_COUNT_COLOR_OR_PART_MISMATCH"
    elif not pose_ok:
        mismatch_kind = "POSE_MISMATCH"
    elif not raw_ok:
        mismatch_kind = "RAW_BYTES_WHITESPACE_MISMATCH"
    elif not canon_ok:
        mismatch_kind = "CANONICAL_MPD_SHA256_MISMATCH"

    return {
        "passed": bool(cnt_ok and col_ok and pose_ok and raw_ok and canon_ok),
        "mismatch_kind": mismatch_kind,
        "observed_path": str(observed_path),
        "observed_piece_count": obs_sig["piece_count"],
        "expected_piece_count": exp_sig["piece_count"],
        "raw_sha256": obs_raw_sha,
        "expected_raw_sha256": exp_raw_sha,
        "canonical_mpd_sha256": obs_canon_sha,
        "expected_canonical_mpd_sha256": exp_canon_sha,
    }


def compute_expected_bricklink_lots_from_mpd(mpd_text: str) -> Dict[Tuple[str, int], int]:
    """
    Compute exact expected `(bricklink_part_id, bricklink_color_id) -> minqty` map matching `routes_inventory.py`.
    A colour with no BrickLink equivalent is `-1`, which is how an exported `<ITEM>` without `<COLOR>` is read.
    """
    _, _rb_to_ld, bl_to_ld, _ = load_color_crosswalk()
    ld_to_bl: Dict[int, int] = {}
    for bl_c, ld_c in sorted(bl_to_ld.items()):
        ld_to_bl.setdefault(ld_c, bl_c)

    part_numbers = json.loads(_BRICKLINK_PART_NUMBERS.read_text(encoding="utf-8"))["ldraw_to_bricklink"]
    leaves, _ = parse_mpd_world_instances(mpd_text, default_parent_color=15)
    lots: Dict[Tuple[str, int], int] = {}
    for lf in leaves:
        pid = part_numbers.get(lf.part_id.lower(), lf.part_id.lower())
        ld_cid = int(lf.resolved_color_id)
        bl_cid = int(ld_to_bl.get(ld_cid, -1))
        lots[(pid, bl_cid)] = lots.get((pid, bl_cid), 0) + 1
    return dict(sorted(lots.items()))


def verify_bricklink_xml_and_5bucket_oracle(
    xml_path: Path,
    mpd_text: str,
    *,
    observed_buckets: Optional[Dict[str, int]] = None,
    inventory_report: Optional[Dict[str, Any]] = None,
    expected_supplied_total: Optional[int] = None,
    recorder: Optional[AssertionRecorder] = None,
    label: str = "bricklink_xml",
) -> Dict[str, Any]:
    """
    Verify every exported BrickLink `<ITEM>` lot by `(ITEMID, COLOR, MINQTY)` AND verify all 5 ledger buckets
    (`supplied`, `exterior_skin`, `hidden_core`, `reserved`, `remaining`) against supplied stock.
    """
    rec = recorder or AssertionRecorder(fail_fast=False)
    if not xml_path.is_file():
        rec.record(f"{label}_exists", False, expected=str(xml_path), observed="MISSING")
        return {"passed": False, "mismatch_kind": "MISSING_XML_FILE"}

    root = ElementTree.parse(xml_path).getroot()
    observed_lots: Dict[Tuple[str, int], int] = {}
    for item in root.findall("ITEM"):
        pid = (item.findtext("ITEMID") or "").strip().lower()
        col = int((item.findtext("COLOR") or "-1").strip())
        qty = int((item.findtext("MINQTY") or "0").strip())
        observed_lots[(pid, col)] = observed_lots.get((pid, col), 0) + qty

    expected_lots = compute_expected_bricklink_lots_from_mpd(mpd_text)
    obs_total_qty = sum(observed_lots.values())
    exp_total_qty = sum(expected_lots.values())

    missing_lots = {f"{p}:bl{c}": expected_lots[(p, c)] for (p, c) in expected_lots if (p, c) not in observed_lots}
    extra_lots = {f"{p}:bl{c}": observed_lots[(p, c)] for (p, c) in observed_lots if (p, c) not in expected_lots}
    qty_diffs = {
        f"{p}:bl{c}": {"expected": expected_lots[(p, c)], "observed": observed_lots[(p, c)]}
        for (p, c) in expected_lots
        if (p, c) in observed_lots and observed_lots[(p, c)] != expected_lots[(p, c)]
    }
    lots_exact_ok = observed_lots == expected_lots
    rec.check_eq(
        f"{label}_exact_lots_by_part_and_mapped_color",
        {f"{p}:bl{c}": q for (p, c), q in sorted(observed_lots.items())},
        {f"{p}:bl{c}": q for (p, c), q in sorted(expected_lots.items())},
    )

    buckets_ok = True
    bucket_detail: Dict[str, Any] = {}
    if observed_buckets is not None:
        sup = int(observed_buckets["supplied"])
        ext = int(observed_buckets["exterior_skin"])
        hid = int(observed_buckets["hidden_core"])
        resv = int(observed_buckets["reserved"])
        rem = int(observed_buckets["remaining"])
        used_sum = ext + hid
        if expected_supplied_total is not None:
            b_sup_ok = sup == expected_supplied_total
            rec.check_eq(f"{label}_bucket_supplied", sup, expected_supplied_total)
        else:
            b_sup_ok = sup >= used_sum
        b_used_ok = used_sum == exp_total_qty
        b_cons_ok = (sup - used_sum - resv == rem) and rem >= 0
        rec.check_eq(f"{label}_bucket_used_matches_mpd", used_sum, exp_total_qty)
        rec.check_true(
            f"{label}_five_buckets_conserved",
            b_cons_ok,
            expected=f"{sup} - {used_sum} - {resv} == {rem} >= 0",
            observed={"supplied": sup, "used": used_sum, "reserved": resv, "remaining": rem},
        )
        buckets_ok = bool(b_sup_ok and b_used_ok and b_cons_ok)
        bucket_detail = {"supplied": sup, "exterior_skin": ext, "hidden_core": hid, "reserved": resv, "remaining": rem}

    if inventory_report is not None and inventory_report.get("mode") != "OPEN_CATALOG":
        sup_map = {str(k).lower(): int(v) for k, v in (inventory_report.get("supplied") or {}).items()}
        used_map = {str(k).lower(): int(v) for k, v in (inventory_report.get("used") or {}).items()}
        rem_map = {str(k).lower(): int(v) for k, v in (inventory_report.get("remaining") or {}).items()}
        overruns = {k: v for k, v in rem_map.items() if v < 0}
        stock_exceeded = {k: u - sup_map.get(k, 0) for k, u in used_map.items() if u > sup_map.get(k, 0)}
        rec.check_eq(f"{label}_zero_lot_overruns", overruns, {})
        rec.check_eq(f"{label}_used_within_supplied_lots", stock_exceeded, {})
        if overruns or stock_exceeded:
            buckets_ok = False

    mismatch_kind = "NONE"
    if not lots_exact_ok:
        mismatch_kind = (
            "BRICKLINK_LOT_PART_OR_COLOR_SUBSTITUTION_SAME_TOTAL"
            if obs_total_qty == exp_total_qty
            else "BRICKLINK_LOT_QUANTITY_MISMATCH"
        )
    elif not buckets_ok:
        mismatch_kind = "FIVE_BUCKET_LEDGER_CONSERVATION_MISMATCH"

    return {
        "passed": bool(lots_exact_ok and buckets_ok),
        "mismatch_kind": mismatch_kind,
        "observed_lot_count": len(observed_lots),
        "expected_lot_count": len(expected_lots),
        "observed_total_qty": obs_total_qty,
        "expected_total_qty": exp_total_qty,
        "missing_lots": missing_lots,
        "extra_lots": extra_lots,
        "qty_diffs": qty_diffs,
        "buckets": bucket_detail,
    }


def verify_colocated_handle_void_oracle(
    realized_fg_mask: np.ndarray,
    source_handle_hole_mask: np.ndarray,
    *,
    min_overlap_px: int = 12,
    min_overlap_fraction: float = 0.20,
    recorder: Optional[AssertionRecorder] = None,
    label: str = "teapot_handle_void",
) -> Dict[str, Any]:
    """
    Require BOTH:
      1. `source_handle_hole_mask` is nonempty (`source_hole_px > 0`).
      2. The **enclosed** interior void (`binary_fill_holes(fg) & ~fg`) overlaps `source_handle_hole_mask`
         by at least `min_overlap_px` AND `min_overlap_fraction * source_hole_px`!
    """
    rec = recorder or AssertionRecorder(fail_fast=False)
    fg = np.asarray(realized_fg_mask, dtype=bool)
    src_hole = np.asarray(source_handle_hole_mask, dtype=bool)
    if fg.shape != src_hole.shape:
        rec.record(f"{label}_mask_shape_match", False, expected=src_hole.shape, observed=fg.shape)
        return {"passed": False, "mismatch_kind": "MASK_SHAPE_MISMATCH"}

    source_hole_px = int(np.sum(src_hole))
    enclosed_void = binary_fill_holes(fg) & (~fg)
    total_enclosed_void_px = int(np.sum(enclosed_void))
    colocated_enclosed_void_px = int(np.sum(enclosed_void & src_hole))
    unenclosed_bg_at_handle_px = int(np.sum((~fg) & src_hole))
    overlap_frac = (colocated_enclosed_void_px / float(source_hole_px)) if source_hole_px > 0 else 0.0

    src_ok = source_hole_px > 0
    req_px = max(int(min_overlap_px), int(min_overlap_fraction * source_hole_px))
    coloc_ok = src_ok and colocated_enclosed_void_px >= req_px

    rec.check_ge(f"{label}_source_handle_hole_nonempty_px", source_hole_px, 1)
    rec.check_ge(f"{label}_colocated_enclosed_void_px", colocated_enclosed_void_px, req_px)

    mismatch_kind = "NONE"
    if not src_ok:
        mismatch_kind = "EMPTY_SOURCE_HANDLE_MASK"
    elif total_enclosed_void_px == 0:
        mismatch_kind = "SOLID_NO_ENCLOSED_VOID"
    elif not coloc_ok:
        mismatch_kind = "DISPLACED_ENCLOSED_VOID_AWAY_FROM_HANDLE"

    return {
        "passed": bool(coloc_ok),
        "mismatch_kind": mismatch_kind,
        "source_hole_px": source_hole_px,
        "total_enclosed_void_px": total_enclosed_void_px,
        "colocated_enclosed_void_px": colocated_enclosed_void_px,
        "unenclosed_bg_at_handle_px": unenclosed_bg_at_handle_px,
        "overlap_fraction": round(overlap_frac, 4),
    }


def verify_studio_screenshot_asymmetric_landmarks_oracle(
    studio_png_path: Path,
    reference_png_path: Optional[Path] = None,
    *,
    min_border_margin_px: int = 6,
    expected_red_minus_white_dx_sign: Optional[int] = None,
    strip_studio_hud: bool = False,
    recorder: Optional[AssertionRecorder] = None,
    label: str = "studio_image_landmarks",
) -> Dict[str, Any]:
    """
    Inspect an untouched Studio viewport canvas screenshot (`#studio-3d-viewport` / canvas PNG):
      1. Verifies foreground model pixels are visible and NOT clipped against the 4 image borders.
      2. Computes red vs white asymmetric pixel centroids (`dx = mean_x(red) - mean_x(white)`) and verifies
         chirality matches `expected_red_minus_white_dx_sign` and/or `reference_png_path`!
    """
    rec = recorder or AssertionRecorder(fail_fast=False)
    if not studio_png_path.is_file():
        rec.record(f"{label}_exists", False, expected=str(studio_png_path), observed="MISSING")
        return {"passed": False, "mismatch_kind": "MISSING_SCREENSHOT"}

    full_arr = np.asarray(Image.open(studio_png_path).convert("RGB"), dtype=np.int32)
    if strip_studio_hud and full_arr.shape[0] > 220:
        # Exclude `.viewport-hud-top` and `.viewport-hud-bottom` toolbars while keeping the saved PNG 100% untouched
        arr = full_arr[72:-72, :, :]
    else:
        arr = full_arr
    h, w, _ = arr.shape

    # Studio slate background is `#0f172a` -> (15, 23, 42). Remove 1-2px thin `THREE.GridHelper` floor lines via
    # `4x4` morphological opening while preserving exact borders of solid brick faces (including edge-clipped bricks!).
    sat = np.max(arr, axis=2) - np.min(arr, axis=2)
    raw_fg = (sat >= 48) | ((arr[:, :, 0] >= 112) & (arr[:, :, 1] >= 112) & (arr[:, :, 2] >= 112))
    fg_mask = binary_opening(raw_fg, structure=np.ones((4, 4), dtype=bool))

    fg_count = int(np.count_nonzero(fg_mask))
    if fg_count < 80:
        rec.record(f"{label}_foreground_visible", False, expected=">= 80 brick pixels", observed=fg_count)
        return {"passed": False, "mismatch_kind": "EMPTY_OR_MISSING_MODEL_PIXELS", "foreground_px": fg_count}

    ys, xs = np.nonzero(fg_mask)
    xmin, xmax = int(xs.min()), int(xs.max())
    ymin, ymax = int(ys.min()), int(ys.max())
    margins = {
        "left": xmin,
        "right": (w - 1) - xmax,
        "top": ymin,
        "bottom": (h - 1) - ymax,
    }
    unclipped = all(m >= min_border_margin_px for m in margins.values())
    rec.check_true(
        f"{label}_unclipped_viewport_margins",
        unclipped,
        expected=f"all margins >= {min_border_margin_px}px",
        observed=margins,
    )

    red_mask = (arr[:, :, 0] >= 140) & (arr[:, :, 0] - arr[:, :, 1] >= 65) & (arr[:, :, 0] - arr[:, :, 2] >= 65)
    white_mask = (arr[:, :, 0] >= 165) & (arr[:, :, 1] >= 165) & (arr[:, :, 2] >= 165) & (sat <= 45)
    red_px = int(np.count_nonzero(red_mask))
    white_px = int(np.count_nonzero(white_mask))

    chirality_ok = True
    obs_dx = 0.0
    ref_dx = None

    if red_px >= 20 and white_px >= 20:
        obs_dx = float(np.mean(np.nonzero(red_mask)[1]) - np.mean(np.nonzero(white_mask)[1]))
        if expected_red_minus_white_dx_sign is not None and expected_red_minus_white_dx_sign != 0:
            sign_ok = (obs_dx < -3.0) if expected_red_minus_white_dx_sign < 0 else (obs_dx > 3.0)
            rec.check_true(
                f"{label}_asymmetric_chirality_sign",
                sign_ok,
                expected=f"sign(dx) == {expected_red_minus_white_dx_sign}",
                observed=round(obs_dx, 2),
            )
            chirality_ok = chirality_ok and sign_ok

        if reference_png_path is not None and reference_png_path.is_file():
            rarr = np.asarray(Image.open(reference_png_path).convert("RGB"), dtype=np.int32)
            rsat = np.max(rarr, axis=2) - np.min(rarr, axis=2)
            r_red = (rarr[:, :, 0] >= 140) & (rarr[:, :, 0] - rarr[:, :, 1] >= 65) & (rarr[:, :, 0] - rarr[:, :, 2] >= 65)
            r_wht = (rarr[:, :, 0] >= 165) & (rarr[:, :, 1] >= 165) & (rarr[:, :, 2] >= 165) & (rsat <= 45)
            if int(np.count_nonzero(r_red)) >= 20 and int(np.count_nonzero(r_wht)) >= 20:
                ref_dx = float(np.mean(np.nonzero(r_red)[1]) - np.mean(np.nonzero(r_wht)[1]))
                if abs(ref_dx) > 3.0:
                    same_side = (obs_dx * ref_dx) > 0.0
                    rec.check_true(
                        f"{label}_matches_reference_chirality",
                        same_side,
                        expected=f"same sign as ref_dx={ref_dx:.2f}",
                        observed=round(obs_dx, 2),
                    )
                    chirality_ok = chirality_ok and same_side

    mismatch_kind = "NONE"
    if not unclipped:
        mismatch_kind = "VIEWPORT_EDGE_CLIPPING"
    elif not chirality_ok:
        mismatch_kind = "MIRRORED_ASYMMETRIC_LANDMARKS"

    return {
        "passed": bool(unclipped and chirality_ok),
        "mismatch_kind": mismatch_kind,
        "foreground_px": fg_count,
        "margins_px": margins,
        "red_px": red_px,
        "white_px": white_px,
        "red_minus_white_dx_px": round(obs_dx, 3),
        "reference_dx_px": round(ref_dx, 3) if ref_dx is not None else None,
    }
