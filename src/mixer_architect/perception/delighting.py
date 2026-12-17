"""
Intrinsic Albedo De-Lighting (`mixer_architect/perception/delighting.py`, Phase E2).

Implements [`topo_brick-extension-tech-design.md`](../../../docs/architecture/topo_brick-extension-tech-design.md) (§4.1 & §6):
  1. **Specular Highlight Detection & Chromatic Inpainting:** Separates glossy specular glare
     (`high L*` + sudden chroma drop on chromatic surfaces) from true matte white surfaces.
  2. **Normal-Guided Order-1 Spherical Harmonics (`[1, nx, ny, nz]`) + Chromatic Retinex:**
     Estimates directional illumination across 3D vertex normals (or 2D multi-scale Retinex on images)
     within material chromaticity clusters, stripping cast shadows and sun gradients before `CIEDE2000`
     LDraw brick color matching (`>= 3.5 ΔE_00` shadow-error reduction).
"""

from __future__ import annotations

from typing import Optional
import numpy as np
from scipy.ndimage import gaussian_filter


def _compute_vertex_normals(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    n_v = verts.shape[0]
    normals = np.zeros((n_v, 3), dtype=np.float64)
    if faces.shape[0] == 0 or n_v == 0:
        normals[:, 2] = 1.0
        return normals
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    norms = np.maximum(1e-9, np.linalg.norm(normals, axis=1, keepdims=True))
    return normals / norms


def delight_mesh_vertex_albedo(
    shaded_srgb: np.ndarray,
    verts_ldu: Optional[np.ndarray] = None,
    faces: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Recover intrinsic diffuse `sRGB` (`[0..255]`) from shaded vertex colors `(N, 3)` by combining:
      1. Specular glare suppression on chromatic clusters,
      2. Order-1 Spherical Harmonics (`[1, nx, ny, nz]`) directional irradiance removal when mesh
         geometry is supplied, and
      3. Chromaticity-cluster unshadowed 90th-percentile luminance restoration.
    """
    rgb = np.clip(np.asarray(shaded_srgb, dtype=np.float64), 0.0, 255.0)
    if rgb.ndim != 2 or rgb.shape[0] == 0:
        return rgb

    out = rgb.copy()
    max_c = np.max(out, axis=1)
    min_c = np.min(out, axis=1)
    sat = (max_c - min_c) / np.maximum(1.0, max_c)

    # 1. Suppress isolated glossy specular highlights on colored materials (3D mesh mode only;
    # 2D image mode handles glare spatially so crisp painted white spots/eyes are never erased).
    colored_mask = sat >= 0.22
    if verts_ldu is not None and int(np.count_nonzero(colored_mask)) >= 6:
        spec_mask = (max_c > 238.0) & (sat < 0.10)
        if np.any(spec_mask) and int(np.count_nonzero(spec_mask)) <= max(4, int(0.05 * out.shape[0])):
            med_col_chrom = np.median(
                out[colored_mask] / np.maximum(1.0, np.sum(out[colored_mask], axis=1, keepdims=True)),
                axis=0,
            )
            spec_sum = np.sum(out[spec_mask], axis=1, keepdims=True)
            out[spec_mask] = np.clip(med_col_chrom[None, :] * spec_sum, 0.0, 255.0)

    denom = np.maximum(1.0, np.sum(out, axis=1, keepdims=True))
    chrom = out / denom
    lum = np.max(out, axis=1)
    sat_cur = (lum - np.min(out, axis=1)) / np.maximum(1.0, lum)

    has_normals = (
        verts_ldu is not None
        and faces is not None
        and verts_ldu.shape[0] == out.shape[0]
        and faces.shape[0] > 0
    )
    v_normals = _compute_vertex_normals(verts_ldu, faces) if has_normals else None  # type: ignore[arg-type]

    # Quantize chromaticity into material bins (~0.075 step), separating low-saturation achromatic
    # pixels into dark/black (<62), mid-grey (62..155), and white/cream (>155) tiers so black eyes
    # and dark pedestals are never boosted 3x into light grey!
    lum_tier = np.where(
        (sat_cur >= 0.18) & (lum >= 22.0),
        10,
        np.where(lum < 62.0, 0, np.where(lum < 155.0, 1, 2)),
    ).astype(np.int32)
    q_chrom = np.column_stack([np.round(chrom[:, :2] * 13.0).astype(np.int32), lum_tier])
    unique_bins = np.unique(q_chrom, axis=0)

    for b_rgt in unique_bins:
        mask = (
            (q_chrom[:, 0] == b_rgt[0])
            & (q_chrom[:, 1] == b_rgt[1])
            & (q_chrom[:, 2] == b_rgt[2])
        )
        cnt = int(np.count_nonzero(mask))
        if cnt < 2:
            continue
        # Keep true black/charcoal tier dark (at most gentle 1.12x shadow equalization)
        is_dark_achrom = int(b_rgt[2]) == 0
        lum_m = lum[mask]
        target_lum = float(np.percentile(lum_m, 88.0 if not is_dark_achrom else 75.0))
        if target_lum <= 6.0:
            continue

        work_rgb = out[mask].copy()
        # 2. Normal-guided Order-1 Spherical Harmonics shading division when normals vary
        if v_normals is not None and cnt >= 8 and not is_dark_achrom:
            n_m = v_normals[mask]
            # Design matrix A = [1, nx, ny, nz]
            design = np.column_stack([np.ones(cnt, dtype=np.float64), n_m])
            reg = 0.15 * np.eye(4, dtype=np.float64)
            reg[0, 0] = 1e-4
            coeffs = np.linalg.solve(design.T @ design + reg, design.T @ (lum_m / target_lum))
            sh_shade = np.clip(design @ coeffs, 0.28, 1.15)
            sh_max_gain = np.maximum(1.0, 252.0 / np.maximum(1.0, np.max(work_rgb, axis=1)))
            inv_sh = np.minimum(1.0 / sh_shade, sh_max_gain)
            work_rgb = np.clip(work_rgb * inv_sh[:, None], 0.0, 255.0)

        # 3. Residual cast-shadow restoration without per-channel 255 clipping desaturation
        cur_lum = np.maximum(6.0, np.max(work_rgb, axis=1))
        max_gain_cap = 1.12 if is_dark_achrom else 2.6
        raw_gain = np.clip(target_lum / cur_lum, 0.88, max_gain_cap)
        headroom_gain = np.maximum(1.0, 252.0 / np.maximum(1.0, cur_lum))
        gain = np.minimum(raw_gain, headroom_gain)
        out[mask] = np.clip(work_rgb * gain[:, None], 0.0, 255.0)

    return out


def delight_image_rgb(
    rgb_hw3: np.ndarray,
    foreground_mask_hw: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    2D Multi-Scale Retinex + Specular & Chromaticity De-Lighting for single-image inputs (`Extended-3`).
    Removes smooth low-frequency shadow ramps across foreground objects while preserving crisp color edges.
    """
    arr = np.clip(np.asarray(rgb_hw3, dtype=np.float64), 0.0, 255.0)
    h, w, _ = arr.shape
    fg = (
        np.asarray(foreground_mask_hw, dtype=bool)
        if foreground_mask_hw is not None
        else np.ones((h, w), dtype=bool)
    )
    if not np.any(fg):
        return arr

    # Estimate smooth illumination envelope inside foreground via masked Gaussian normalized convolution
    lum_2d = np.max(arr, axis=2)
    min_2d = np.min(arr, axis=2)
    sat_2d = (lum_2d - min_2d) / np.maximum(1.0, lum_2d)
    dark_achrom_2d = fg & (lum_2d < 74.0) & (sat_2d < 0.42)

    w_fg = fg.astype(np.float64)
    illum_accum = np.zeros((h, w), dtype=np.float64)
    sigmas = (max(3.0, min(h, w) * 0.08), max(6.0, min(h, w) * 0.22))
    for sig in sigmas:
        num = gaussian_filter(lum_2d * w_fg, sigma=sig)
        den = np.maximum(1e-4, gaussian_filter(w_fg, sigma=sig))
        illum_accum += num / den
    illum = illum_accum / float(len(sigmas))

    non_dark_fg = fg & (~dark_achrom_2d)
    ref_pool = lum_2d[non_dark_fg] if np.any(non_dark_fg) else lum_2d[fg]
    ref_level = float(np.percentile(ref_pool, 74.0))
    corrected = arr.copy()
    if ref_level > 8.0:
        raw_ratio = np.clip(ref_level / np.maximum(12.0, illum), 0.90, 1.55)
        headroom_2d = np.maximum(1.0, 252.0 / np.maximum(1.0, lum_2d))
        ratio = np.minimum(raw_ratio, headroom_2d)
        ratio = np.where(dark_achrom_2d, np.minimum(ratio, 1.06), ratio)
        corrected[fg] = np.clip(arr[fg] * ratio[fg, None], 0.0, 255.0)

    # Spatial 2D specular-glare suppression: only inpaint tiny/thin glare streaks inside chromatic regions,
    # NEVER erasing compact crisp-edged painted white spots, eyes, or stripes!
    fg_area = int(np.count_nonzero(fg))
    fg_colored_frac = float(np.count_nonzero(fg & (sat_2d >= 0.24))) / float(max(1, fg_area))
    if fg_colored_frac >= 0.35:
        from scipy.ndimage import binary_dilation, label as nd_label

        cand_spec = fg & (lum_2d > 238.0) & (sat_2d < 0.11)
        if np.any(cand_spec):
            lbl, n_comp = nd_label(cand_spec)
            for cid in range(1, int(n_comp) + 1):
                comp = lbl == cid
                c_area = int(np.count_nonzero(comp))
                if c_area > int(0.035 * fg_area):
                    continue
                ys_c, xs_c = np.nonzero(comp)
                bw = int(np.max(xs_c) - np.min(xs_c) + 1)
                bh = int(np.max(ys_c) - np.min(ys_c) + 1)
                fill_r = float(c_area) / float(max(1, bw * bh))
                ring = (binary_dilation(comp, iterations=2) ^ comp) & fg
                if not np.any(ring):
                    continue
                ring_sat = float(np.mean(sat_2d[ring]))
                ring_rgb_med = np.median(corrected[ring], axis=0)
                comp_rgb_med = np.median(corrected[comp], axis=0)
                edge_jump = float(np.linalg.norm(comp_rgb_med - ring_rgb_med))
                # Compact disk-like white markings with a sharp RGB step (>= 65) against a chromatic surround
                # (e.g. toadstool white spots, painted eyes/stripes) are preserved as true white albedo!
                is_painted_white_spot = (
                    c_area >= max(10, int(0.0008 * fg_area))
                    and fill_r >= 0.42
                    and 0.45 <= (float(bw) / float(max(1, bh))) <= 2.2
                    and edge_jump >= 65.0
                )
                if is_painted_white_spot:
                    continue
                if ring_sat >= 0.25 and (c_area < 10 or fill_r < 0.38 or edge_jump < 65.0):
                    ring_chrom = ring_rgb_med / max(1.0, float(np.sum(ring_rgb_med)))
                    spec_sum = np.sum(corrected[comp], axis=1, keepdims=True)
                    corrected[comp] = np.clip(ring_chrom[None, :] * spec_sum, 0.0, 255.0)

    # Gentle residual cluster shadow equalization with bounded total gain (`<= 1.65x`, `<= 1.06x` on dark eyes/pedestals)
    # so deep red glaze, forest green cacti, orange beaks, and metallic gold never blow out to `L* ~ 90` (`19 Tan`)!
    flat_fg = delight_mesh_vertex_albedo(corrected[fg])
    blended_fg = 0.65 * corrected[fg] + 0.35 * flat_fg
    orig_lum = np.maximum(4.0, lum_2d[fg])
    new_lum = np.maximum(4.0, np.max(blended_fg, axis=1))
    max_total_gain = np.where(dark_achrom_2d[fg], 1.06, 1.65)
    headroom_fg = np.maximum(1.0, 252.0 / orig_lum)
    eff_cap = np.minimum(max_total_gain, headroom_fg)
    clamp_scale = np.minimum(1.0, (orig_lum * eff_cap) / new_lum)
    corrected[fg] = np.clip(blended_fg * clamp_scale[:, None], 0.0, 255.0)
    return corrected
