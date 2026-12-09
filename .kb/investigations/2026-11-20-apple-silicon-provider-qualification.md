---
title: Which local VLM and vision backbones qualify for STRICT_PERMISSIVE_DEFAULT on Apple Silicon
type: investigation
status: current
created: 2026-11-20
last-verified: 2026-11-21
verified-against: 919afb2
---

# Which local VLM and vision backbones qualify for STRICT_PERMISSIVE_DEFAULT on Apple Silicon

**Question:** Which local multimodal LLM, foreground matte, depth, and image-to-3D checkpoints satisfy `AI-LDRAW-MIXER`'s `<= 32 GB` unified-memory ceiling, interactive latency targets, and `MIT` / `Apache-2.0` (`STRICT_PERMISSIVE_DEFAULT`) weight license policy?

**Conclusion:** `mlx-community/Qwen3-VL-8B-Instruct-4bit` (`Apache-2.0`), `ZhengPeng7/BiRefNet_lite` (`MIT`), `depth-anything/Depth-Anything-V2-Small-hf` (`Apache-2.0`), and `facebook/dinov2-base` (`Apache-2.0`) qualify for `STRICT_PERMISSIVE_DEFAULT`; `microsoft/TRELLIS.2-4B` and `sanchez-kim/trellis-silicon` transitively require `facebook/dinov3-vitl16-pretrain-lvd1689m` (`Meta-DINOv3-Custom` license) and `16.9-18.5 GB` peak memory, so they are gated behind `OPT_IN_EXTENDED_WEIGHTS`.

## Why now

Before freezing `Route A` VLM critique and `Route B` single-image conditioning (`Spike S1` in [mixer_architect-implementation-plan.md](../../docs/plans/archive/mixer_architect-implementation-plan.md)), we needed empirical Apple Silicon (`M4 Pro`, `64 GB` unified RAM) latency/memory numbers and transitive checkpoint license verification rather than relying on upstream README claims.

## Method

Executed profiler `scripts/spikes/profile_route_b_providers.py` and recorded measurements in `benchmarks/fixtures/spike_s1_measurements.json` and [spike-s1-provider-qualification.md](../../docs/research/spike-s1-provider-qualification.md); enforced runtime rules in `src/mixer_architect/runtime/provider_registry.py` (verified at `919afb2` via `.venv/bin/pytest tests/architect/test_stage_a_contracts_and_policies.py tests/remediation/test_m3_packaging_recovery_security_and_provenance.py -q`).

## Findings

- **`mlx-community/Qwen3-VL-8B-Instruct-4bit` (`Apache-2.0`, MLX Metal):**
  - Cold load `~2.15 s`, warm compact JSON macro selection `~410 ms`, warm single-image VQA critique `~1.18 s`, peak Metal memory **`5,318 MB`** (`~5.2 GB`, well inside `32 GB` unified RAM ceiling).
- **`depth-anything/Depth-Anything-V2-Small-hf` (`Apache-2.0`, PyTorch MPS):**
  - Warm inference **`~47 ms`** per `512x512` subject image; cleanly supports deterministic 2.5D bilateral sculptural relief synthesis without custom CUDA kernels.
- **`ZhengPeng7/BiRefNet_lite` (`MIT`) & `facebook/dinov2-base` (`Apache-2.0`):**
  - Both carry clean `MIT` / `Apache-2.0` licenses and run locally within `< 1.5 GB` RSS.
- **`microsoft/TRELLIS.2-4B` / `sanchez-kim/trellis-silicon` Transitive Audit:**
  - `pipeline.json` depends on `facebook/dinov3-vitl16-pretrain-lvd1689m` (`Meta-DINOv3-Custom`, not `MIT`/`Apache-2.0`) and `1.6-2.0 min` generation at `16.9-18.5 GB` peak memory on Apple Silicon.

## Recommendations / follow-ups

- Enforced in `model-provenance-lock.json` and `src/mixer_architect/runtime/provider_registry.py` (documented in [architecture/system-design.md](../architecture/system-design.md) and [operations/local-models-and-clean-wheel.md](../operations/local-models-and-clean-wheel.md)).
- Qualification criteria for future permissive 360° image-to-3D checkpoints remain tracked in [deferred-capabilities-qualification.md](../../docs/research/deferred-capabilities-qualification.md).
