"""
Substage `F2`: Foreground `coverage_matte` Extraction (`BiRefNet_lite` `MIT` + Deterministic Fallback)
Strictly Separated from Optical `material_opacity` (`perception/segmentation.py`).

Enforces `technical-assessment-mixer_architect-20Nov.md` (§8.2):
  - `coverage_matte` (`0.0 .. 1.0` soft foreground silhouette mask) NEVER implies translucent glass/plastic!
  - Optical `material_opacity` (`1.0` = opaque brick, `< 1.0` = `LDConfig.ldr` `ALPHA` colour) remains
    `1.0` everywhere unless `enable_material_translucency == True` and explicit translucent material
    cues are supplied.
  - Detects empty masks (`is_empty_mask`) and border-truncated subjects (`is_cropped_at_border`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple
import numpy as np
from PIL import Image

from mixer_architect.contracts import (
    LocalityPolicy,
    MAX_IMAGE_DIMENSION_PX,
    ModelLicensePolicy,
)
from mixer_architect.runtime.provider_registry import (
    ProviderRegistry,
    install_disabled_mlx_import_guard,
    is_torch_perception_usable,
    select_safe_torch_device,
)


@dataclass(frozen=True, slots=True)
class SegmentationResult:
    coverage_matte: np.ndarray        # float32 (H, W) in [0.0, 1.0] — foreground presence ONLY!
    hard_foreground_mask: np.ndarray  # bool (H, W)
    material_opacity: np.ndarray      # float32 (H, W) — optical opacity (1.0 everywhere for opaque V1)
    crop_box_xyxy: Tuple[int, int, int, int]
    is_empty_mask: bool
    is_cropped_at_border: bool
    provider_used: str


def extract_foreground_coverage_matte(
    image: Image.Image | np.ndarray,
    use_birefnet_mps: bool = False,
    enable_material_translucency: bool = False,
    matte_threshold: float = 0.45,
    reg: Optional[ProviderRegistry] = None,
    model_policy: ModelLicensePolicy = ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    locality_policy: LocalityPolicy = LocalityPolicy.LOCAL_ONLY,
) -> SegmentationResult:
    """
    Extract foreground `coverage_matte` from `image` while keeping `material_opacity` strictly `1.0`
    unless `enable_material_translucency=True` (and NEVER deriving glass translucency from soft matte edges!).
    """
    if isinstance(image, Image.Image):
        if max(image.size) > MAX_IMAGE_DIMENSION_PX:
            raise ValueError(f"Image size {image.size} exceeds MAX_IMAGE_DIMENSION_PX ({MAX_IMAGE_DIMENSION_PX}).")
        has_rgba = image.mode == "RGBA"
        rgba_arr = np.asarray(image.convert("RGBA"), dtype=np.float32)
        rgb_pil = image.convert("RGB")
    else:
        arr = np.asarray(image)
        if max(arr.shape[:2]) > MAX_IMAGE_DIMENSION_PX:
            raise ValueError(f"Image shape {arr.shape[:2]} exceeds MAX_IMAGE_DIMENSION_PX ({MAX_IMAGE_DIMENSION_PX}).")
        has_rgba = arr.ndim == 3 and arr.shape[2] == 4
        if has_rgba:
            rgba_arr = arr.astype(np.float32)
            rgb_pil = Image.fromarray(arr[:, :, :3].astype(np.uint8), mode="RGB")
        else:
            rgb_u8 = arr[:, :, :3].astype(np.uint8)
            rgb_pil = Image.fromarray(rgb_u8, mode="RGB")
            rgba_arr = np.dstack([rgb_u8.astype(np.float32), np.full(rgb_u8.shape[:2], 255.0, dtype=np.float32)])

    h, w = rgba_arr.shape[:2]
    provider = "deterministic_border_chromaticity_matte"
    matte: np.ndarray

    # If input RGBA already carries an explicit non-trivial alpha channel, honor it as coverage_matte!
    alpha_ch = rgba_arr[:, :, 3] / 255.0
    if has_rgba and float(np.min(alpha_ch)) < 0.95:
        matte = np.clip(alpha_ch, 0.0, 1.0).astype(np.float32)
        provider = "explicit_rgba_coverage_channel"
    elif use_birefnet_mps:
        eff_reg = reg or ProviderRegistry()
        try:
            snap_dir = eff_reg.resolve_verified_hf_snapshot(
                "birefnet_mps",
                model_policy,
                locality_policy,
                repo_id="ZhengPeng7/BiRefNet_lite",
            )
        except Exception:
            snap_dir = None
        if snap_dir is not None and is_torch_perception_usable():
            try:
                install_disabled_mlx_import_guard()
                import torch
                from torchvision import transforms
                from transformers import AutoModelForImageSegmentation

                device = select_safe_torch_device()
                model = AutoModelForImageSegmentation.from_pretrained(
                    str(snap_dir), trust_remote_code=True, local_files_only=True
                ).to(device).eval()
                tfm = transforms.Compose(
                    [
                        transforms.Resize((512, 512)),
                        transforms.ToTensor(),
                        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
                    ]
                )
                with torch.no_grad():
                    x = tfm(rgb_pil).unsqueeze(0).to(device)
                    pred = model(x)[-1].sigmoid()[0, 0].cpu().numpy()
                matte_pil = Image.fromarray((np.clip(pred, 0.0, 1.0) * 255.0).astype(np.uint8)).resize(
                    (w, h), resample=Image.Resampling.BILINEAR
                )
                matte = (np.asarray(matte_pil, dtype=np.float32) / 255.0)
                provider = "birefnet_mps"
                del model
                from mixer_architect.runtime.scheduler import release_accelerator_caches

                release_accelerator_caches()
            except Exception:
                matte = _border_background_matte(rgba_arr[:, :, :3])
        else:
            matte = _border_background_matte(rgba_arr[:, :, :3])
    else:
        matte = _border_background_matte(rgba_arr[:, :, :3])

    hard_fg = matte >= float(matte_threshold)
    fg_count = int(np.count_nonzero(hard_fg))
    is_empty = fg_count < max(16, int(0.004 * h * w))

    if is_empty:
        crop = (0, 0, w, h)
        cropped_border = False
    else:
        ys, xs = np.nonzero(hard_fg)
        x0, x1 = int(np.min(xs)), int(np.max(xs)) + 1
        y0, y1 = int(np.min(ys)), int(np.max(ys)) + 1
        crop = (x0, y0, x1, y1)
        # Flag if > 20% of any image border is occupied by foreground
        border_hits = (
            float(np.mean(hard_fg[0, :])),
            float(np.mean(hard_fg[h - 1, :])),
            float(np.mean(hard_fg[:, 0])),
            float(np.mean(hard_fg[:, w - 1])),
        )
        cropped_border = max(border_hits) > 0.20

    # CRITICAL INVARIANT: soft `coverage_matte` (e.g. 0.5 at silhouette anti-aliased edge) NEVER sets `material_opacity < 1.0`!
    mat_opacity = np.ones((h, w), dtype=np.float32)
    _ = enable_material_translucency

    return SegmentationResult(
        coverage_matte=matte,
        hard_foreground_mask=hard_fg,
        material_opacity=mat_opacity,
        crop_box_xyxy=crop,
        is_empty_mask=is_empty,
        is_cropped_at_border=cropped_border,
        provider_used=provider,
    )


def _detect_uniform_frame_mat(rgb_f32: np.ndarray) -> Tuple[int, int, int, int]:
    """
    Detect solid letterbox/pillarbox frame mats (e.g. museum square-padded photographs)
    without stripping genuine flat studio backgrounds (`Phase Z3.2` / `UAT-005`).
    """
    h, w = rgb_f32.shape[:2]

    def _raw_uniform_run(limit: int, get_line) -> int:
        edge_med = np.median(get_line(0), axis=0)
        m = 0
        while m < limit:
            ln = get_line(m)
            if float(np.max(np.std(ln, axis=0))) < 2.5 and float(np.linalg.norm(np.median(ln, axis=0) - edge_med)) < 3.5:
                m += 1
            else:
                break
        return m

    t_cand = _raw_uniform_run(h // 3, lambda i: rgb_f32[i, :, :])
    b_cand = _raw_uniform_run(h // 3, lambda i: rgb_f32[h - 1 - i, :, :])
    l_cand = _raw_uniform_run(w // 3, lambda i: rgb_f32[:, i, :])
    r_cand = _raw_uniform_run(w // 3, lambda i: rgb_f32[:, w - 1 - i, :])

    y0_c, y1_c = t_cand, max(t_cand + 16, h - b_cand)
    x0_c, x1_c = l_cand, max(l_cand + 16, w - r_cand)

    def _verify_seam(m: int, seam_line: np.ndarray, edge_line: np.ndarray) -> int:
        if m <= 0 or seam_line.shape[0] < 16:
            return 0
        edge_med = np.median(edge_line, axis=0)
        jump_frac = float(np.mean(np.linalg.norm(seam_line - edge_med[None, :], axis=1) > 4.5))
        step_grad = float(np.percentile(np.linalg.norm(np.diff(seam_line, axis=0), axis=1), 95))
        return m if (jump_frac >= 0.90 and step_grad < 12.0) else 0

    t = _verify_seam(t_cand, rgb_f32[min(h - 1, t_cand), x0_c:x1_c, :], rgb_f32[0, :, :])
    b = _verify_seam(b_cand, rgb_f32[max(0, h - 1 - b_cand), x0_c:x1_c, :], rgb_f32[h - 1, :, :])
    lft = _verify_seam(l_cand, rgb_f32[y0_c:y1_c, min(w - 1, l_cand), :], rgb_f32[:, 0, :])
    r = _verify_seam(r_cand, rgb_f32[y0_c:y1_c, max(0, w - 1 - r_cand), :], rgb_f32[:, w - 1, :])
    if not ((t > 0 and b > 0) or (lft > 0 and r > 0)):
        return 0, 0, 0, 0
    if (h - t - b) < 24 or (w - lft - r) < 24:
        return 0, 0, 0, 0
    return t, b, lft, r


def _border_background_matte(rgb_f32: np.ndarray) -> np.ndarray:
    """
    Estimate smooth spatially varying background field via Coons bilinear boundary interpolation
    across the 4-px image borders (peeling uniform outer letterbox/pillarbox frame mats first).
    """
    h, w = rgb_f32.shape[:2]
    if h < 12 or w < 12:
        bg_med = np.median(rgb_f32.reshape(-1, 3), axis=0)
        dist = np.linalg.norm(rgb_f32 - bg_med[None, None, :], axis=2)
        return np.clip((dist - 12.0) / 16.0, 0.0, 1.0).astype(np.float32)

    t, b, lft, r = _detect_uniform_frame_mat(rgb_f32)
    inner = rgb_f32[t : h - b, lft : w - r, :]
    ih, iw = inner.shape[:2]

    top_row = np.median(inner[:4, :, :], axis=0)       # (iw, 3)
    bot_row = np.median(inner[-4:, :, :], axis=0)      # (iw, 3)
    left_col = np.median(inner[:, :4, :], axis=1)      # (ih, 3)
    right_col = np.median(inner[:, -4:, :], axis=1)    # (ih, 3)

    c00 = np.median(inner[:4, :4, :].reshape(-1, 3), axis=0)
    c01 = np.median(inner[:4, -4:, :].reshape(-1, 3), axis=0)
    c10 = np.median(inner[-4:, :4, :].reshape(-1, 3), axis=0)
    c11 = np.median(inner[-4:, -4:, :].reshape(-1, 3), axis=0)

    v = np.linspace(0.0, 1.0, ih, dtype=np.float32)[:, None, None]
    u = np.linspace(0.0, 1.0, iw, dtype=np.float32)[None, :, None]
    coons_bg = (
        (1.0 - v) * top_row[None, :, :]
        + v * bot_row[None, :, :]
        + (1.0 - u) * left_col[:, None, :]
        + u * right_col[:, None, :]
        - (
            (1.0 - v) * (1.0 - u) * c00[None, None, :]
            + (1.0 - v) * u * c01[None, None, :]
            + v * (1.0 - u) * c10[None, None, :]
            + v * u * c11[None, None, :]
        )
    )
    dist = np.linalg.norm(inner - coons_bg, axis=2)
    inner_matte = np.clip((dist - 14.0) / 16.0, 0.0, 1.0).astype(np.float32)
    if t == 0 and b == 0 and lft == 0 and r == 0:
        return inner_matte
    out = np.zeros((h, w), dtype=np.float32)
    out[t : h - b, lft : w - r] = inner_matte
    return out
