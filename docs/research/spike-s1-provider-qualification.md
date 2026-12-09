# Spike S1 Report: Apple Silicon (`M4 Pro`) & Permissive-Weight Provider Qualification

**Host:** `apple-silicon-m4-pro` — Apple M4 Pro (`14C CPU / 20C GPU`, `64 GB` Unified Memory, macOS `26.7.2`, Xcode `27.2.0` Metal toolchain)  
**Measurement Artifact:** [`benchmarks/fixtures/spike_s1_measurements.json`](../../benchmarks/fixtures/spike_s1_measurements.json)  
**Profiler Script:** [`scripts/spikes/profile_route_b_providers.py`](../../scripts/spikes/profile_route_b_providers.py)

---

## 1. Transitive License & Metal Toolchain Audit

| Component | Upstream / Port | Pinned Commit / Toolchain | Transitive License Finding | Policy Classification |
| :--- | :--- | :--- | :--- | :--- |
| **Metal Compiler** | Xcode `27.2.0` | `/Applications/Xcode-27.2.0.app/.../metal` | Present locally on `apple-silicon-m4-pro`; absent on clean macOS machines without Xcode CLT | Required for native Metal sparse kernels; PyTorch `mps` fallback verified |
| **`Qwen3-VL-8B-Instruct-4bit`** | `mlx-community/Qwen3-VL-8B-Instruct-4bit` | `defcdea7cc7a` | **`Apache-2.0`** across weights & tokenizer (`0` custom encoders) | **`STRICT_PERMISSIVE_DEFAULT`** |
| **`BiRefNet_lite`** | `ZhengPeng7/BiRefNet_lite` | `aa62cd87eafb` | **`MIT`** (`requires kornia>=0.7`, `Apache-2.0`) | **`STRICT_PERMISSIVE_DEFAULT`** |
| **`Depth-Anything-V2-Small-hf`** | `depth-anything/Depth-Anything-V2-Small-hf` | `5426e4f0f365` | **`Apache-2.0`** (`Small` checkpoint; `Large` is `CC-BY-NC-4.0` and excluded) | **`STRICT_PERMISSIVE_DEFAULT`** |
| **`TRELLIS.2-4B` / `trellis-silicon`** | `microsoft/TRELLIS.2-4B` / `sanchez-kim/trellis-silicon` | Audited | Code is `MIT`, **but mandatory image encoder `facebook/dinov3-vitl16-pretrain-lvd1689m` carries `Meta-DINOv3-Custom` license** | **`OPT_IN_EXTENDED_WEIGHTS` ONLY** (hard-blocked in `STRICT_PERMISSIVE_DEFAULT`) |
| **`Marigold-IID`** | `prs-eth/marigold-iid-appearance-v1-1` | Audited | **`CreativeML-Open-RAIL++-M`** use-restricted weights | **`OPT_IN_EXTENDED_WEIGHTS` ONLY** |

---

## 2. Empirical Latency & Unified-Memory Measurements on `apple-silicon-m4-pro`

Measured sequentially with stage-boundary cache release (`HF_HOME=~/data/ai-ldraw-mixer/models`, `OMP_NUM_THREADS=1`):

| Provider (`Device`) | Cold Load (`ms`) | Warm `p50` Inference (`ms`) | Peak Accelerator Alloc (`MB`) | Notes |
| :--- | ---: | ---: | ---: | :--- |
| **`Depth-Anything-V2-Small-hf` (`mps`)** | `141.37 ms` | **`31.28 ms`** | `1,233.75 MB` | `518×518` dense metric/relative depth tensor for permissive `DirectFieldAdapter` |
| **`BiRefNet_lite` (`mps`)** | `971.82 ms` | **`65.97 ms`** | `1,386.70 MB` | Clean foreground `coverage_matte` (`0.233` fg ratio on test cabin); `kornia` added to `pyproject.toml` |
| **`Qwen3-VL-8B-Instruct-4bit` (`MLX gpu`)** | `729.20 ms` | **`545.31 ms`** (JSON) / **`1,133.58 ms`** (VQA) | `6,398.93 MB` | Exact deterministic `temp=0.0` JSON macro selection & 4-view VQA critique |
| **Combined Process Peak (`ru_maxrss`)** | — | — | **`6,372.25 MB`** (`6.22 GiB`) | **`80.5%` below** the `32,768 MB` (`32 GiB`) unified-memory admission ceiling |

---

## 3. Qualification Decision & Rebaselined `NFR-3` / `NFR-4`

1. **Tier V1 Core (`Route A` + `F1` Uploaded Watertight/Conditioned Mesh): `GO` (`Production Ready`).**
   - Runs `100%` offline in `< 1.5 s` deterministic mode (`0` weights) and `< 3.5 s` warm with local `Qwen3-VL-8B-Instruct-4bit` (`Apache-2.0`), peaking at `~6.4 GB` unified RAM (`<= 32 GB` gate satisfied with `> 25 GB` margin).
2. **Tier V1-Experimental (`F2` Single-Subject Opaque Image `Route B` under `STRICT_PERMISSIVE_DEFAULT`): `GO (Experimental-Async)`.**
   - Under `STRICT_PERMISSIVE_DEFAULT`, `Route B` uses `BiRefNet_lite` (`MIT`, `66 ms`) + `Depth-Anything-V2-Small-hf` (`Apache-2.0`, `31 ms`) + bilateral chromaticity de-lighting inside `DirectFieldAdapter` to construct a symmetric/relief `ConditionedMaterialField` in `< 250 ms` warm (`< 1.5 s` cold) with **`0` `DINOv3` or `Open RAIL` dependencies** and **`0` lossy UV-baked GLB round-trips**, while also supporting the authenticated remote CUDA 3D worker contract under `LocalityPolicy.ALLOW_REMOTE` and gating `trellis-silicon` strictly behind `OPT_IN_EXTENDED_WEIGHTS`.
