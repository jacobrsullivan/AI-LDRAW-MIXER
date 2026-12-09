"""
Standard ISO/CIE 11664-6 (`CIEDE2000`) & CIE 1976 `L*a*b*` Color Difference Metrics
(`src/mixer_architect/verification/color_metrics.py`, `Phase Y5.1`).

Provides pure NumPy perceptual color conversion and `ΔE_00` evaluation without coupling
verification or chromatic refinement modules to `topo_brick.kernel.*` internals.
"""

from __future__ import annotations

import numpy as np


def srgb_to_cielab(rgb_0_255: np.ndarray) -> np.ndarray:
    """Convert `(..., 3)` sRGB `[0..255]` (or `[0..1]` if max <= 1.0) to CIE `L*a*b*` (D65)."""
    arr = np.asarray(rgb_0_255, dtype=np.float64)
    if arr.size > 0 and float(np.max(arr)) <= 1.0001:
        arr = arr * 255.0
    v = np.clip(arr / 255.0, 0.0, 1.0)
    lin = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    m_xyz = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ],
        dtype=np.float64,
    )
    xyz = lin @ m_xyz.T
    ref = np.array([0.95047, 1.00000, 1.08883], dtype=np.float64)
    xr = xyz / ref
    eps = 216.0 / 24389.0
    kap = 24389.0 / 27.0
    f = np.where(xr > eps, np.cbrt(np.maximum(xr, 0.0)), (kap * xr + 16.0) / 116.0)
    l_star = 116.0 * f[..., 1] - 16.0
    a_star = 500.0 * (f[..., 0] - f[..., 1])
    b_star = 200.0 * (f[..., 1] - f[..., 2])
    return np.stack([l_star, a_star, b_star], axis=-1)


def ciede2000_delta_e(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Vectorized ISO/CIE 11664-6 `CIEDE2000` (`ΔE_00`) perceptual color difference."""
    l1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    l2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]

    c1 = np.hypot(a1, b1)
    c2 = np.hypot(a2, b2)
    c_bar = 0.5 * (c1 + c2)
    c_bar7 = c_bar**7
    g = 0.5 * (1.0 - np.sqrt(c_bar7 / (c_bar7 + 25.0**7)))

    a1p = (1.0 + g) * a1
    a2p = (1.0 + g) * a2
    c1p = np.hypot(a1p, b1)
    c2p = np.hypot(a2p, b2)

    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0

    dl_p = l2 - l1
    dc_p = c2p - c1p

    c_prod = c1p * c2p
    dh_deg = h2p - h1p
    dh_deg = np.where(dh_deg > 180.0, dh_deg - 360.0, dh_deg)
    dh_deg = np.where(dh_deg < -180.0, dh_deg + 360.0, dh_deg)
    dh_deg = np.where(c_prod == 0.0, 0.0, dh_deg)
    dh_p = 2.0 * np.sqrt(np.maximum(c_prod, 0.0)) * np.sin(np.radians(0.5 * dh_deg))

    l_bar_p = 0.5 * (l1 + l2)
    c_bar_p = 0.5 * (c1p + c2p)

    h_sum = h1p + h2p
    h_diff = np.abs(h1p - h2p)
    h_bar_p = np.where(
        c_prod == 0.0,
        h_sum,
        np.where(
            h_diff <= 180.0,
            0.5 * h_sum,
            np.where(h_sum < 360.0, 0.5 * (h_sum + 360.0), 0.5 * (h_sum - 360.0)),
        ),
    )

    t_fac = (
        1.0
        - 0.17 * np.cos(np.radians(h_bar_p - 30.0))
        + 0.24 * np.cos(np.radians(2.0 * h_bar_p))
        + 0.32 * np.cos(np.radians(3.0 * h_bar_p + 6.0))
        - 0.20 * np.cos(np.radians(4.0 * h_bar_p - 63.0))
    )
    d_theta = 30.0 * np.exp(-(((h_bar_p - 275.0) / 25.0) ** 2))
    c_bar_p7 = c_bar_p**7
    r_c = 2.0 * np.sqrt(c_bar_p7 / (c_bar_p7 + 25.0**7))
    l_m50_sq = (l_bar_p - 50.0) ** 2
    s_l = 1.0 + (0.015 * l_m50_sq) / np.sqrt(20.0 + l_m50_sq)
    s_c = 1.0 + 0.045 * c_bar_p
    s_h = 1.0 + 0.015 * c_bar_p * t_fac
    r_t = -np.sin(np.radians(2.0 * d_theta)) * r_c

    t_l = dl_p / s_l
    t_c = dc_p / s_c
    t_h = dh_p / s_h
    return np.sqrt(np.maximum(0.0, t_l * t_l + t_c * t_c + t_h * t_h + r_t * t_c * t_h))
