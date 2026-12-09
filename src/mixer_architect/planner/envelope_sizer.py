"""
Calibrated Lattice-Envelope Sizer & Pre-Flight Inventory Bottleneck Screen (`planner/envelope_sizer.py`).

Implements `mixer_architect-system-design.md` (Rev 2 §3.2) & `mixer_architect-implementation-plan.md` (Stage D):
  1. Computes `canonical_envelope_ldu3` across `usable_under_policy` stock (`20x20x24 = 9,600 LDU^3` per 1x1 brick).
  2. Runs `< 5 ms` pre-flight bottleneck checks:
     - Maximum spanning lintel/beam length in studs (`adversarial-no-beams` detection),
     - `1x1` odd-parity stock ratio (`adversarial-sparse-odd` detection),
     - Dominant LDraw colour distribution (`adversarial-monochrome` detection),
     - Baseplate & specialized connector family availability.
  3. Solves the discrete ribbed-shell diaphragm scaling law:
       V_req(s) = t_w * A_0 * s^2 + (2 * t_r / P) * V_0 * s^3 + V_interfaces(s) + V_landmarks
     while STRICTLY skipping `HollowShellPolicy` on `is_pre_hollowed=True` procedural walls
     (preventing double-hollowing!).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, Optional, Tuple

from mixer_architect.contracts import (
    BRICK_COURSE_LDU,
    FoundationPolicySpec,
    PLATE_LDU,
    STUD_LDU,
    TargetBundle,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger

BASEPLATE_PART_IDS: Tuple[str, ...] = (
    "3811",
    "3867",
    "4186",
    "91405",
    "92438",
    "3958",
    "3032",
    "3035",
    "3036",
)


@dataclass(frozen=True, slots=True)
class InventoryBottleneckProfile:
    is_open_catalog: bool
    canonical_envelope_ldu3: int
    total_usable_pieces: int
    max_horizontal_span_studs: int
    has_arch_or_lintel_bricks: bool
    count_1x1_parity_units: int
    has_odd_parity_shortage: bool
    has_baseplate_in_stock: bool
    dominant_colors: Tuple[Tuple[int, int], ...]  # ((color_id, piece_count), ...)
    distinct_color_count: int
    is_monochrome: bool
    missing_interface_families: Tuple[str, ...]
    bottleneck_notes: Tuple[str, ...]


def analyze_inventory_bottlenecks(
    ledger: SceneInventoryLedger,
    bundle: Optional[TargetBundle] = None,
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.TABLE_FRICTION_ONLY,
    baseplate_in_bom: bool = True,
) -> InventoryBottleneckProfile:
    """Inspect `ledger`'s remaining usable stock in `< 5 ms` before candidate sizing."""
    from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id

    if ledger.mode == "OPEN_CATALOG":
        return InventoryBottleneckProfile(
            is_open_catalog=True,
            canonical_envelope_ldu3=999_999_999,
            total_usable_pieces=999_999,
            max_horizontal_span_studs=16,
            has_arch_or_lintel_bricks=True,
            count_1x1_parity_units=9999,
            has_odd_parity_shortage=False,
            has_baseplate_in_stock=True,
            dominant_colors=((71, 9999), (15, 9999), (4, 9999)),
            distinct_color_count=64,
            is_monochrome=False,
            missing_interface_families=(),
            bottleneck_notes=(),
        )

    from mixer_architect.verification.ldraw_datum_guard import get_quarantined_mold_ids

    quarantined = get_quarantined_mold_ids()
    pool = ledger.remaining_pool_for_solver()
    total_vol = 0
    total_pcs = 0
    max_span_studs = 0
    has_lintel = False
    c_1x1 = 0
    has_baseplate = False
    color_totals: Dict[int, int] = {}
    mold_totals: Dict[str, int] = {}

    def _accumulate_pool(skip_quarantined: bool) -> None:
        nonlocal total_vol, total_pcs, max_span_studs, has_lintel, has_baseplate
        total_vol = 0
        total_pcs = 0
        max_span_studs = 0
        has_lintel = False
        has_baseplate = False
        color_totals.clear()
        mold_totals.clear()
        for key, qty in pool.items():
            if qty <= 0:
                continue
            if ":" in key:
                pid, cid_s = key.rsplit(":", 1)
                cid = int(cid_s)
            else:
                pid, cid = key, 15
            if skip_quarantined and pid.lower() in quarantined:
                continue
            if not is_known_part_id(pid):
                continue
            prim = get_brick_primitive(pid)
            p_vol = sum(b.volume_ldu3 for b in prim.hull_boxes)
            total_vol += p_vol * int(qty)
            total_pcs += int(qty)
            mold_totals[pid] = mold_totals.get(pid, 0) + int(qty)
            color_totals[cid] = color_totals.get(cid, 0) + int(qty)

            # Horizontal stud span of this mold
            xmin_p = min(b.xmin for b in prim.hull_boxes)
            xmax_p = max(b.xmax for b in prim.hull_boxes)
            ymin_p = min(b.ymin for b in prim.hull_boxes)
            ymax_p = max(b.ymax for b in prim.hull_boxes)
            span_s = max((xmax_p - xmin_p) // STUD_LDU, (ymax_p - ymin_p) // STUD_LDU)
            if span_s > max_span_studs:
                max_span_studs = int(span_s)
            if span_s >= 3:
                has_lintel = True
            if pid in BASEPLATE_PART_IDS or min((xmax_p - xmin_p) // STUD_LDU, (ymax_p - ymin_p) // STUD_LDU) >= 6:
                has_baseplate = True

    _accumulate_pool(skip_quarantined=True)
    if total_pcs == 0:
        _accumulate_pool(skip_quarantined=False)

    c_1x1 = int(mold_totals.get("3005", 0)) + int(mold_totals.get("3024", 0)) // 3 + int(mold_totals.get("3062b", 0))
    odd_shortage = c_1x1 < max(4, total_pcs // 25)

    notes = []
    if not has_lintel:
        notes.append(f"NO_SPANNING_BEAMS: max horizontal brick span is {max_span_studs} studs (< 3 studs).")
    if odd_shortage:
        notes.append(f"SCARCE_1X1_PARITY: only {c_1x1} 1x1 course-equivalent units available; prefer even-stud footprints.")
    if foundation_policy == FoundationPolicySpec.CLUTCHED_BASEPLATE and baseplate_in_bom and not has_baseplate:
        notes.append("MISSING_BOM_BASEPLATE: CLUTCHED_BASEPLATE requested with baseplate_in_bom=True, but 0 baseplates in stock.")

    dom_colors = tuple(sorted(color_totals.items(), key=lambda kv: (-kv[1], kv[0])))
    is_mono = len(dom_colors) <= 1 and len(dom_colors) > 0
    if is_mono:
        notes.append(f"MONOCHROME_INVENTORY: all usable stock is LDraw color {dom_colors[0][0]}.")

    missing_fams = []
    if bundle is not None:
        for iface in bundle.attachment_interfaces:
            if iface.connector_family != "STUD_TUBE":
                missing_fams.append(iface.connector_family)

    return InventoryBottleneckProfile(
        is_open_catalog=False,
        canonical_envelope_ldu3=total_vol,
        total_usable_pieces=total_pcs,
        max_horizontal_span_studs=max_span_studs,
        has_arch_or_lintel_bricks=has_lintel,
        count_1x1_parity_units=c_1x1,
        has_odd_parity_shortage=odd_shortage,
        has_baseplate_in_stock=has_baseplate,
        dominant_colors=dom_colors,
        distinct_color_count=len(dom_colors),
        is_monochrome=is_mono,
        missing_interface_families=tuple(sorted(set(missing_fams))),
        bottleneck_notes=tuple(notes),
    )


def estimate_required_envelope_ldu3(
    bundle: TargetBundle,
    scale_xy: float,
    scale_z: float,
    hollow_shell_enabled: bool,
    wall_thickness_studs: int = 1,
    roof_thickness_plates: int = 3,
    diaphragm_pitch_studs: int = 6,
    all_submodels_pre_hollowed: bool = False,
) -> int:
    """
    Evaluate the calibrated lattice-envelope volume requirement `V_req(s_xy, s_z)` in `LDU^3`:
      - If `all_submodels_pre_hollowed` is True (`Route A` `HollowRectWall`/`HollowCylinder`),
        NEVER double-hollow: scale `bundle.solid_envelope_volume_ldu3` carefully accounting for
        constant minimum wall thickness at small scales!
      - If `hollow_shell_enabled` is True on a solid target (`is_pre_hollowed == False`),
        apply the Rev 2 discrete diaphragm scaling law:
          V_req(s) = t_w * A_0 * s_avg^2 + (2 * t_r / P) * V_0 * s_xy^2 * s_z + V_interfaces + V_landmarks
      - Otherwise (`solid`), `V_req = V_0 * s_xy^2 * s_z + V_interfaces + V_landmarks`.
    """
    v0 = float(max(1, bundle.solid_envelope_volume_ldu3))
    a0 = float(max(400.0, bundle.surface_area_ldu2))
    v_landmarks = len(bundle.landmark_slots) * 9_600
    v_interfaces = sum(iface.min_mated_studs * 3_200 for iface in bundle.attachment_interfaces)

    if all_submodels_pre_hollowed:
        # Pre-hollowed CSG walls maintain >= 1 stud thickness even when downscaled, so scale ~ s_xy * s_z * max(s_xy, 0.75)
        eff_vol = v0 * float(scale_xy) * float(max(scale_xy, 0.72)) * float(scale_z)
        return int(round(max(9_600.0, eff_vol + v_interfaces + v_landmarks)))

    if not hollow_shell_enabled:
        eff_solid = v0 * (float(scale_xy) ** 2) * float(scale_z)
        return int(round(max(9_600.0, eff_solid + v_interfaces + v_landmarks)))

    # Calibrated O(s^2) exterior crust + O(s^3) internal diaphragm grid law (Rev 2 §3.2):
    tw_ldu = float(max(1, wall_thickness_studs) * STUD_LDU)
    tr_ldu = float(STUD_LDU)  # 1-stud internal shear diaphragm rib thickness
    pitch_ldu = float(max(3, diaphragm_pitch_studs) * STUD_LDU)
    s_surf = math.sqrt(0.5 * (float(scale_xy) ** 2 + float(scale_xy) * float(scale_z)))

    crust_term = 0.55 * tw_ldu * a0 * (s_surf ** 2)
    rib_density = min(0.65, (2.0 * tr_ldu) / pitch_ldu)
    rib_term = rib_density * v0 * (float(scale_xy) ** 2) * float(scale_z)
    roof_collar_term = float(max(2, roof_thickness_plates) * PLATE_LDU) * (
        float(bundle.bounds_ldu.xmax - bundle.bounds_ldu.xmin)
        * float(bundle.bounds_ldu.ymax - bundle.bounds_ldu.ymin)
        * (float(scale_xy) ** 2)
        * 0.35
    )
    solid_cap = v0 * (float(scale_xy) ** 2) * float(scale_z)
    shell_vol = min(solid_cap, crust_term + rib_term + roof_collar_term)
    return int(round(max(9_600.0, shell_vol + v_interfaces + v_landmarks)))


def solve_calibrated_scale_factor(
    bundle: TargetBundle,
    usable_envelope_ldu3: int,
    hollow_shell_enabled: bool,
    all_submodels_pre_hollowed: bool,
    safety_utilization: float = 0.78,
    wall_thickness_studs: int = 1,
    diaphragm_pitch_studs: int = 6,
    min_scale: float = 0.40,
    max_scale: float = 1.65,
) -> float:
    """
    Monotone binary search (`24` iterations, `< 0.2 ms`) for `s in [min_scale, max_scale]` such that
    `estimate_required_envelope_ldu3(bundle, s, s, ...) <= safety_utilization * usable_envelope_ldu3`.
    """
    target_budget = max(9_600.0, float(usable_envelope_ldu3) * float(safety_utilization))
    lo = float(min_scale)
    hi = float(max_scale)
    if estimate_required_envelope_ldu3(
        bundle,
        lo,
        lo,
        hollow_shell_enabled=hollow_shell_enabled,
        wall_thickness_studs=wall_thickness_studs,
        diaphragm_pitch_studs=diaphragm_pitch_studs,
        all_submodels_pre_hollowed=all_submodels_pre_hollowed,
    ) >= target_budget:
        return round(lo, 4)

    for _ in range(24):
        mid = 0.5 * (lo + hi)
        v_mid = estimate_required_envelope_ldu3(
            bundle,
            mid,
            mid,
            hollow_shell_enabled=hollow_shell_enabled,
            wall_thickness_studs=wall_thickness_studs,
            diaphragm_pitch_studs=diaphragm_pitch_studs,
            all_submodels_pre_hollowed=all_submodels_pre_hollowed,
        )
        if v_mid <= target_budget:
            lo = mid
        else:
            hi = mid
    return round(lo, 4)


def quantize_dims_studs_plates(
    bounds_ldu: Tuple[int, int, int, int, int, int],
    scale_xy: float,
    scale_z: float,
    force_even_studs: bool = False,
) -> Tuple[int, int, int]:
    """
    Quantize scaled `(dx_ldu, dy_ldu, dz_ldu)` to integer `(nx_studs, ny_studs, nz_plates)`
    BEFORE candidate deduplication so nearby continuous scales never trigger duplicate kernel runs!
    """
    xmin, ymin, zmin, xmax, ymax, zmax = bounds_ldu
    nx = max(2, int(round(float(xmax - xmin) * float(scale_xy) / float(STUD_LDU))))
    ny = max(2, int(round(float(ymax - ymin) * float(scale_xy) / float(STUD_LDU))))
    # Snap height to 3-plate brick courses when >= 6 plates for clean brick-course tiling
    raw_plates = max(3, int(round(float(zmax - zmin) * float(scale_z) / float(PLATE_LDU))))
    nz_plates = max(3, (raw_plates // 3) * 3) if raw_plates >= 6 else raw_plates
    if force_even_studs:
        if nx > 2 and nx % 2 == 1:
            nx -= 1
        if ny > 2 and ny % 2 == 1:
            ny -= 1
    _ = BRICK_COURSE_LDU
    return (nx, ny, nz_plates)
