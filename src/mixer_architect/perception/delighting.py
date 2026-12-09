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

    # 1. Suppress isolated glossy specular highlights on colored materials
    colored_mask = sat >= 0.22
    if int(np.count_nonzero(colored_mask)) >= 6:
        spec_mask = (max_c > 232.0) & (sat < 0.14)
        if np.any(spec_mask):
            med_col_chrom = np.median(
                out[colored_mask] / np.maximum(1.0, np.sum(out[colored_mask], axis=1, keepdims=True)),
                axis=0,
            )
            spec_sum = np.sum(out[spec_mask], axis=1, keepdims=True)
            out[spec_mask] = np.clip(med_col_chrom[None, :] * spec_sum, 0.0, 255.0)

    denom = np.maximum(1.0, np.sum(out, axis=1, keepdims=True))
    chrom = out / denom
    lum = np.max(out, axis=1)

    has_normals = (
        verts_ldu is not None
        and faces is not None
        and verts_ldu.shape[0] == out.shape[0]
        and faces.shape[0] > 0
    )
    v_normals = _compute_vertex_normals(verts_ldu, faces) if has_normals else None  # type: ignore[arg-type]

    # Quantize chromaticity into material bins (~0.075 step) so lit & shadowed faces of the same material group together
    q_chrom = np.round(chrom[:, :2] * 13.0).astype(np.int32)
    unique_bins = np.unique(q_chrom, axis=0)

    for b_rg in unique_bins:
        mask = (q_chrom[:, 0] == b_rg[0]) & (q_chrom[:, 1] == b_rg[1])
        cnt = int(np.count_nonzero(mask))
        if cnt < 2:
            continue
        lum_m = lum[mask]
        target_lum = float(np.percentile(lum_m, 90.0))
        if target_lum <= 6.0:
            continue

        work_rgb = out[mask].copy()
        # 2. Normal-guided Order-1 Spherical Harmonics shading division when normals vary
        if v_normals is not None and cnt >= 8:
            n_m = v_normals[mask]
            # Design matrix A = [1, nx, ny, nz]
            design = np.column_stack([np.ones(cnt, dtype=np.float64), n_m])
            reg = 0.15 * np.eye(4, dtype=np.float64)
            reg[0, 0] = 1e-4
            coeffs = np.linalg.solve(design.T @ design + reg, design.T @ (lum_m / target_lum))
            sh_shade = np.clip(design @ coeffs, 0.25, 1.15)
            work_rgb = np.clip(work_rgb / sh_shade[:, None], 0.0, 255.0)

        # 3. Residual cast-shadow restoration to cluster's unshadowed 90th-percentile brightness
        cur_lum = np.maximum(6.0, np.max(work_rgb, axis=1))
        gain = np.clip(target_lum / cur_lum, 0.85, 3.2)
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
    w_fg = fg.astype(np.float64)
    illum_accum = np.zeros((h, w), dtype=np.float64)
    sigmas = (max(3.0, min(h, w) * 0.08), max(6.0, min(h, w) * 0.22))
    for sig in sigmas:
        num = gaussian_filter(lum_2d * w_fg, sigma=sig)
        den = np.maximum(1e-4, gaussian_filter(w_fg, sigma=sig))
        illum_accum += num / den
    illum = illum_accum / float(len(sigmas))

    ref_level = float(np.percentile(lum_2d[fg], 86.0))
    if ref_level > 8.0:
        ratio = np.clip(ref_level / np.maximum(10.0, illum), 0.82, 2.6)
        corrected = arr.copy()
        corrected[fg] = np.clip(arr[fg] * ratio[fg, None], 0.0, 255.0)
    else:
        corrected = arr.copy()

    # Run chromaticity-cluster cleanup on foreground pixels
    flat_fg = delight_mesh_vertex_albedo(corrected[fg])
    corrected[fg] = flat_fg
    return corrected
