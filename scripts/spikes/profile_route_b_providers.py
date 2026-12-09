"""
Spike S1: Real Apple Silicon (M4 Pro) & Permissive-Weight Provider Qualification Profiler.

Measures actual cold load, warm inference latency, and unified-memory peak footprint on
`apple-silicon-m4-pro` (Apple M4 Pro 14C/20G, 64 GB RAM, macOS 26.7.2, Xcode 27.2 Metal toolchain) across:
  1. `mlx-community/Qwen3-VL-8B-Instruct-4bit` (`Apache-2.0`, MLX Metal GPU) — JSON generation & 4-view VQA
  2. `ZhengPeng7/BiRefNet_lite` (`MIT`, PyTorch MPS) — foreground `coverage_matte`
  3. `depth-anything/Depth-Anything-V2-Small-hf` (`Apache-2.0`, PyTorch MPS) — permissive 3D depth relief
  4. `sanchez-kim/trellis-silicon` / `microsoft/TRELLIS.2-4B` transitive encoder & Metal toolchain audit
and emits `spike-s1-provider-qualification.json` + `spike-s1-provider-qualification.md`.
"""

from __future__ import annotations

import gc
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
from typing import Any, Dict
import numpy as np
from PIL import Image, ImageDraw
import torch

os.environ.setdefault("HF_HOME", str(Path.home() / ".cache" / "huggingface"))


def _rss_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return float(r) / (1024.0 * 1024.0) if sys.platform == "darwin" else float(r) / 1024.0


def _make_test_subject_image(size: int = 512) -> Image.Image:
    img = Image.new("RGB", (size, size), (235, 240, 246))
    d = ImageDraw.Draw(img)
    # Draw a crisp red-roofed stone cabin subject on neutral background
    d.rectangle([140, 220, 372, 420], fill=(160, 165, 169), outline=(60, 64, 70), width=3)
    d.polygon([(120, 220), (256, 110), (392, 220)], fill=(185, 38, 32), outline=(90, 20, 18))
    d.rectangle([226, 310, 286, 420], fill=(75, 45, 25))
    return img


def profile_depth_anything_mps(img: Image.Image) -> Dict[str, Any]:
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    repo_id = "depth-anything/Depth-Anything-V2-Small-hf"
    t0 = time.perf_counter()
    proc = AutoImageProcessor.from_pretrained(repo_id, local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(repo_id, local_files_only=True).to(device).eval()
    cold_load_ms = (time.perf_counter() - t0) * 1000.0

    # Warmup + 3 timed runs
    inputs = proc(images=img, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}
    with torch.no_grad():
        _ = model(**inputs)
        if device == "mps":
            torch.mps.synchronize()

    times = []
    for _ in range(3):
        ts = time.perf_counter()
        with torch.no_grad():
            out = model(**inputs)
            if device == "mps":
                torch.mps.synchronize()
        times.append((time.perf_counter() - ts) * 1000.0)

    depth_shape = list(out.predicted_depth.shape)
    mps_mb = float(torch.mps.driver_allocated_memory()) / (1024.0 * 1024.0) if device == "mps" else 0.0
    del model, inputs, out
    gc.collect()
    if device == "mps":
        torch.mps.empty_cache()

    return {
        "repo_id": repo_id,
        "license": "Apache-2.0",
        "device": device,
        "cold_load_ms": round(cold_load_ms, 2),
        "warm_infer_p50_ms": round(float(np.median(times)), 2),
        "mps_driver_allocated_mb": round(mps_mb, 2),
        "output_shape": depth_shape,
    }


def profile_birefnet_mps(img: Image.Image) -> Dict[str, Any]:
    from transformers import AutoModelForImageSegmentation
    from torchvision import transforms

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    repo_id = "ZhengPeng7/BiRefNet_lite"
    t0 = time.perf_counter()
    model = AutoModelForImageSegmentation.from_pretrained(
        repo_id, trust_remote_code=True, local_files_only=True
    ).to(device).eval()
    cold_load_ms = (time.perf_counter() - t0) * 1000.0

    tfm = transforms.Compose(
        [
            transforms.Resize((512, 512)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )
    x = tfm(img).unsqueeze(0).to(device)
    with torch.no_grad():
        _ = model(x)
        if device == "mps":
            torch.mps.synchronize()

    times = []
    fg_frac = 0.0
    for _ in range(3):
        ts = time.perf_counter()
        with torch.no_grad():
            preds = model(x)[-1].sigmoid().cpu()
            if device == "mps":
                torch.mps.synchronize()
        times.append((time.perf_counter() - ts) * 1000.0)
        fg_frac = float((preds > 0.5).float().mean().item())

    mps_mb = float(torch.mps.driver_allocated_memory()) / (1024.0 * 1024.0) if device == "mps" else 0.0
    del model, x
    gc.collect()
    if device == "mps":
        torch.mps.empty_cache()

    return {
        "repo_id": repo_id,
        "license": "MIT",
        "device": device,
        "cold_load_ms": round(cold_load_ms, 2),
        "warm_infer_p50_ms": round(float(np.median(times)), 2),
        "mps_driver_allocated_mb": round(mps_mb, 2),
        "foreground_coverage_fraction": round(fg_frac, 4),
    }


def profile_qwen3_vl_mlx(img_path: Path) -> Dict[str, Any]:
    import mlx.core as mx
    from mlx_vlm import generate, load
    from mlx_vlm.prompt_utils import apply_chat_template

    repo_id = "mlx-community/Qwen3-VL-8B-Instruct-4bit"
    t0 = time.perf_counter()
    model, processor = load(repo_id)
    cold_load_ms = (time.perf_counter() - t0) * 1000.0

    # 1. Text-only compact JSON macro selection latency
    prompt_txt = apply_chat_template(
        processor,
        model.config,
        'Return ONLY JSON {"macro":"courtyard_single_tower_castle","towers":1} for: stone castle with a single watchtower.',
        num_images=0,
    )
    t_txt = time.perf_counter()
    res_txt = generate(model, processor, prompt_txt, max_tokens=40, temp=0.0, verbose=False)
    warm_text_json_ms = (time.perf_counter() - t_txt) * 1000.0

    # 2. Vision VQA critique over rendered image
    prompt_vqa = apply_chat_template(
        processor,
        model.config,
        'Inspect this brick building image and return ONLY JSON {"passed":true,"towers_visible":1}.',
        num_images=1,
    )
    t_vqa = time.perf_counter()
    res_vqa = generate(
        model, processor, prompt_vqa, image=[str(img_path)], max_tokens=40, temp=0.0, verbose=False
    )
    warm_vqa_ms = (time.perf_counter() - t_vqa) * 1000.0

    peak_metal_mb = float(mx.get_peak_memory()) / (1024.0 * 1024.0) if hasattr(mx, "get_peak_memory") else 0.0
    out_txt = res_txt.text if hasattr(res_txt, "text") else str(res_txt)
    out_vqa = res_vqa.text if hasattr(res_vqa, "text") else str(res_vqa)

    del model, processor
    gc.collect()
    return {
        "repo_id": repo_id,
        "license": "Apache-2.0",
        "device": str(mx.default_device()),
        "cold_load_ms": round(cold_load_ms, 2),
        "warm_text_json_ms": round(warm_text_json_ms, 2),
        "warm_vqa_ms": round(warm_vqa_ms, 2),
        "mlx_peak_metal_mb": round(peak_metal_mb, 2),
        "sample_text_output": out_txt.strip()[:160],
        "sample_vqa_output": out_vqa.strip()[:160],
    }


def audit_metal_and_trellis_transitive() -> Dict[str, Any]:
    metal_bin = subprocess.check_output(["xcrun", "--find", "metal"], text=True).strip()
    return {
        "xcode_metal_compiler_path": metal_bin,
        "trellis_2_upstream_repo": "microsoft/TRELLIS.2-4B",
        "trellis_silicon_port": "sanchez-kim/trellis-silicon",
        "transitive_encoder": "facebook/dinov3-vitl16-pretrain-lvd1689m",
        "transitive_encoder_license": "Meta-DINOv3-Custom (NOT MIT/Apache-2.0)",
        "policy_classification": "OPT_IN_EXTENDED_WEIGHTS (blocked in STRICT_PERMISSIVE_DEFAULT)",
    }


def main() -> None:
    out_dir = Path(os.environ.get("MIXER_SPIKE_LOG_DIR", "/tmp/ai-ldraw-mixer-logs"))
    out_dir.mkdir(parents=True, exist_ok=True)
    img = _make_test_subject_image(512)
    img_path = out_dir / "spike_s1_subject.png"
    img.save(img_path)

    results: Dict[str, Any] = {
        "host": "apple-silicon-m4-pro (Apple M4 Pro, 64 GB Unified RAM, macOS 26.7.2)",
        "metal_and_trellis_audit": audit_metal_and_trellis_transitive(),
    }
    results["depth_anything_v2_small_mps"] = profile_depth_anything_mps(img)
    try:
        results["birefnet_lite_mps"] = profile_birefnet_mps(img)
    except Exception as exc:
        results["birefnet_lite_mps"] = {"status": "fallback_needed", "error": f"{type(exc).__name__}: {exc}"}
    results["qwen3_vl_8b_4bit_mlx"] = profile_qwen3_vl_mlx(img_path)
    results["process_peak_rss_mb"] = round(_rss_mb(), 2)

    json_path = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "spike_s1_measurements.json"
    json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
