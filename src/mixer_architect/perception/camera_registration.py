"""
Substage `F1`: Category-Aware Upright Base-Grounding, 1-Click Axis Override & Full `CameraRegistrationSpec`
(`perception/camera_registration.py`).

Implements `FR-4` & `mixer_architect-system-design.md` (§3.3):
  - Evaluates candidate orthogonal `SO(3)` up-axes (`+Z`, `-Z`, `+Y`, `-Y`, `+X`, `-X`) by scoring
    flat base-contact support area at `z_min` and CoM projection margin inside the grounded footprint
    (preventing horizontal quadruped figurines from being stood on their noses by naive longest-PCA!).
  - Honors explicit 1-click `user_up_axis_override` (`grounding_confidence = 1.0`).
  - Records the complete `4x4` normalization and upright-grounding transform matrices in
    `CameraRegistrationSpec` so Mode 2 reprojection & `ViewPrioritySpec` share exact camera geometry.
"""

from __future__ import annotations

import math
from typing import Dict, Optional, Tuple
import numpy as np

from mixer_architect.contracts import CameraRegistrationSpec, STUD_LDU

# Right-handed SO(3) rotation matrices mapping candidate source up-axis -> +Z world up
_UP_AXIS_ROTATIONS: Dict[str, np.ndarray] = {
    "+Z": np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64),
    "-Z": np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]], dtype=np.float64),
    "+Y": np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], dtype=np.float64),
    "-Y": np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype=np.float64),
    "+X": np.array([[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]], dtype=np.float64),
    "-X": np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]], dtype=np.float64),
}


def _score_candidate_up_axis(
    verts: np.ndarray,
    rot3: np.ndarray,
    subject_category: str = "",
) -> float:
    """
    Score `rot3 @ verts` for physical tabletop stability & category plausibility:
      - Fraction of vertices / footprint area touching the bottom `5%` ground band,
      - Horizontal CoM margin inside the ground-band bounding box,
      - Category prior (quadrupeds/vehicles prefer wider horizontal span than height; towers prefer taller Z).
    """
    vr = verts @ rot3.T
    vmin = np.min(vr, axis=0)
    vmax = np.max(vr, axis=0)
    spans = np.maximum(1.0, vmax - vmin)
    dx, dy, dz = float(spans[0]), float(spans[1]), float(spans[2])

    z_band = float(vmin[2]) + 0.06 * dz
    ground_pts = vr[vr[:, 2] <= z_band]
    if ground_pts.shape[0] < 3:
        return -10.0

    gx_span = float(np.max(ground_pts[:, 0]) - np.min(ground_pts[:, 0]))
    gy_span = float(np.max(ground_pts[:, 1]) - np.min(ground_pts[:, 1]))
    base_area_ratio = (gx_span * gy_span) / max(1.0, dx * dy)
    ground_frac = float(ground_pts.shape[0]) / float(vr.shape[0])

    com_xy = np.mean(vr[:, :2], axis=0)
    g_lo = np.min(ground_pts[:, :2], axis=0)
    g_hi = np.max(ground_pts[:, :2], axis=0)
    in_x = (g_lo[0] <= com_xy[0] <= g_hi[0])
    in_y = (g_lo[1] <= com_xy[1] <= g_hi[1])
    com_bonus = 0.45 if (in_x and in_y) else -0.50

    cat_low = subject_category.lower()
    aspect = dz / max(dx, dy)
    cat_bonus = 0.0
    if any(k in cat_low for k in ("quadruped", "dog", "cat", "lion", "horse", "bridge", "car")):
        # Horizontal body: height typically 0.5x .. 1.15x of length
        cat_bonus = 0.30 if (0.40 <= aspect <= 1.25) else -0.20
    elif any(k in cat_low for k in ("tower", "lighthouse", "pagoda", "obelisk")):
        cat_bonus = 0.30 if aspect >= 1.15 else -0.15

    # Mild preference for +Z when input mesh is already authored +Z-up
    identity_tie = 0.08 if np.allclose(rot3, np.eye(3)) else 0.0
    return 0.50 * base_area_ratio + 0.80 * min(0.35, ground_frac) + com_bonus + cat_bonus + identity_tie


def orient_and_ground_mesh_upright(
    verts_ldu: np.ndarray,
    subject_category: str = "",
    user_up_axis_override: Optional[str] = None,
    camera_azimuth_deg: float = 180.0,
    camera_elevation_deg: float = 20.0,
    image_size_px: Tuple[int, int] = (512, 512),
    crop_box_xyxy: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[np.ndarray, CameraRegistrationSpec, str]:
    """
    Rotate `verts_ldu` to upright `+Z`, shift base to `z = 0` and XY min to stud-aligned `(0, 0)`,
    and return `(grounded_verts_ldu, CameraRegistrationSpec, chosen_axis_name)`.
    """
    v = np.asarray(verts_ldu, dtype=np.float64)
    if user_up_axis_override is not None and user_up_axis_override in _UP_AXIS_ROTATIONS:
        chosen_axis = user_up_axis_override
        rot3 = _UP_AXIS_ROTATIONS[chosen_axis]
        confidence = 1.0
    else:
        scored = [
            (_score_candidate_up_axis(v, r_m, subject_category), ax_name, r_m)
            for ax_name, r_m in _UP_AXIS_ROTATIONS.items()
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        best_sc, chosen_axis, rot3 = scored[0]
        second_sc = scored[1][0]
        margin = max(0.0, float(best_sc - second_sc))
        confidence = round(min(0.99, max(0.35, 0.55 + 0.85 * margin)), 4)

    v_rot = v @ rot3.T
    vmin = np.min(v_rot, axis=0)
    # Shift so z_min == 0 and x_min, y_min == 0 (exact integer LDU origin)
    tx = -float(math.floor(vmin[0] / float(STUD_LDU)) * STUD_LDU) if abs(vmin[0]) < 1.0 else -float(vmin[0])
    ty = -float(math.floor(vmin[1] / float(STUD_LDU)) * STUD_LDU) if abs(vmin[1]) < 1.0 else -float(vmin[1])
    tz = -float(vmin[2])
    v_grounded = v_rot + np.array([tx, ty, tz], dtype=np.float64)[None, :]
    v_grounded[:, 2] = np.maximum(0.0, v_grounded[:, 2])

    up_mat4 = (
        (float(rot3[0, 0]), float(rot3[0, 1]), float(rot3[0, 2]), round(tx, 4)),
        (float(rot3[1, 0]), float(rot3[1, 1]), float(rot3[1, 2]), round(ty, 4)),
        (float(rot3[2, 0]), float(rot3[2, 1]), float(rot3[2, 2]), round(tz, 4)),
        (0.0, 0.0, 0.0, 1.0),
    )

    az = math.radians(camera_azimuth_deg)
    el = math.radians(camera_elevation_deg)
    # View direction from camera toward object center in +Z-up world space
    vx = -math.sin(az) * math.cos(el)
    vy = -math.cos(az) * math.cos(el)
    vz = -math.sin(el)
    v_norm = max(1e-9, math.sqrt(vx * vx + vy * vy + vz * vz))
    view_dir = (round(vx / v_norm, 5), round(vy / v_norm, 5), round(vz / v_norm, 5))

    w_px, h_px = image_size_px
    eff_crop = crop_box_xyxy if crop_box_xyxy is not None else (0, 0, w_px, h_px)
    cam_reg = CameraRegistrationSpec(
        projection_type="ORTHOGRAPHIC",
        image_width_px=w_px,
        image_height_px=h_px,
        focal_px_or_ortho_scale=1.0,
        principal_point_px=(0.5 * w_px, 0.5 * h_px),
        crop_box_xyxy=eff_crop,
        upright_grounding_matrix_4x4=up_mat4,
        view_dir_ldu=view_dir,
        grounding_confidence=confidence,
    )
    return v_grounded, cam_reg, chosen_axis
