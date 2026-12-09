# State-of-the-Art Research & Architecture Audit: `mixer_architect` (`2024–2026`)

**Project:** `AI-LDRAW-MIXER`  
**Companion Documents:** [`mixer_architect-technical-requirements.md`](../architecture/mixer_architect-technical-requirements.md) · [`mixer_architect-system-design.md`](../architecture/mixer_architect-system-design.md) · [`mixer_architect-implementation-plan.md`](../plans/archive/mixer_architect-implementation-plan.md) · [`topo_brick-extension-tech-design.md`](../architecture/archive/topo_brick-extension-tech-design.md)

This document consolidates the `2024–2026` state-of-the-art literature review across all components of **`mixer_architect`**, evaluates each method and open-weights model for **architectural compatibility with `topo_brick`**, **open-source licensing (`MIT` / `Apache-2.0`)**, and **Apple Silicon (`apple-silicon-m4-pro` M4 Pro `64 GB`) execution**, and records the resulting **design audit updates** applied to our requirements and system design specifications.

---

## 1. Pillar 1: Generative Brick & Agentic Construction Systems (`2025–2026`)

### 1.1 *BrickWright: Agentic Creation of Physically Feasible Brick Builds* (CMU & Stanford, Oct 2026)
- **Authors:** Ava Pun, Kevin Dai, Sally Chen, Maxwell Jones, Ruixuan Liu, Kangle Deng, Changliu Liu, Maneesh Agrawala, Deva Ramanan, Jun-Yan Zhu.
- **Core Mechanism:** Frontier coding agents writing raw LDraw coordinates suffer `31%–91%` physical failure rates (floating, colliding, or disconnected parts). *BrickWright* equips agents with a high-level Python assembly API (`BrickLayer`, MIT) plus an iterative physical validator, lifting test-bench validity to `100%` while cutting token usage in half.
- **Compatibility & Takeaway for `mixer_architect`:**
  - **Adopt:** Confirms that **LLMs must synthesize structured spatial Python/DSL programs rather than raw LDraw Type-1 lines**, and should receive immediate deterministic validator feedback before visual rendering.
  - **Supersede `BrickLayer` with `TopoBrickKernel`:** In `topographical-tensors` `Gate 5`, standalone `bricklayer-sdk==0.1.0` scored `0 / 50` (`0.0%`) on 6-DoF static equilibrium and clear-opening qualification (vs. `94.0%` when paired with `TopoBrickKernel`). Compiling declarative `BrickSceneDSL` blueprints into `TopoBrickKernel.realize()` additionally unlocks `16,085` sloped/curved/SNOT molds, ribbed hollow shells, and `(part_id, color_id)` finite inventories in `< 400 ms`.

### 1.2 *LEGO-Maker* (ICCV 2025 & SIGGRAPH Asia 2025) & *LEGO-Anything* (2026)
- **Core Mechanisms:**
  - *LEGO-Maker* (ICCV 2025) demonstrates that **Direct Text-to-3D** loses prompt details, counts, and back-side coherence, whereas a **three-stage modular pipeline**—**(1) 2D Target Concept Image Generation $\to$ (2) Functional Semantic Part Decomposition $\to$ (3) Structured 3D Fusion**—substantially improves geometric cleanliness and prompt adherence.
  - *LEGO-Anything* (2026) uses coding agents to reconstruct 3D scenes from single images as executable scripts evaluated on `LEGO-Bench`.
- **Compatibility & Takeaway for `mixer_architect`:**
  - **Adopt directly:** For organic text prompts (`Route B`), generating a **shadow-free 2D Target Concept Image first** and passing it into the exact same Single-Image-to-3D pipeline as `Extended-3` eliminates maintaining a separate, lower-accuracy direct Text-to-3D model—and gives studio users a `< 3 s` 2D concept preview before 3D reconstruction!

### 1.3 *BrickGPT* (ICCV 2025 Marr Prize), *BrickNet* (CVPR 2026) & *BrickAnything* (2026)
- **Core Mechanisms:**
  - *BrickGPT* (Pun et al., MIT) fine-tunes `Llama-3.2-1B` on `20^3` $C_4$ cuboid tokens with up to `200` Gurobi LP rollbacks (`~895 s` per build).
  - *BrickNet* (Kulits & Schmid, CVPR 2026) and *BrickAnything* (Ni et al., 2026) serialize brick graphs or point clouds into 1D parent-child spanning trees for autoregressive Transformers.
- **Compatibility Verdict:** **Reject for whole-structure synthesis.** Serializing 3D brick assemblies into 1D trees severs the **biconnected seam-bridging cycles** that create real mechanical stability, and autoregressive token rollbacks cannot solve global `(part_id, color_id)` network-flow allocation across `16,085` molds. Retain `StableText2Brick` / `BrickBench` prompts strictly as evaluation benchmarks, and retain `topo_brick`'s `BrickGrammarLogitsProcessor` (`15.2 ms/step`) for optional localized micro-completions.

---

## 2. Pillar 2: Neuro-Symbolic 3D Program Synthesis & Visual Verification (`2024–2026`)

### 2.1 *CADCodeVerify — Generating CAD Code with Vision-Language Models for 3D Designs* (ICLR 2025)
- **Authors:** Kamel Alrashedy, Pradyumna Tambwekar, Zulfiqar Haider Zaidi, Megan Langwasser, Wei Xu, Matthew Gombolay.
- **Core Mechanism:** Compiles LLM-generated parametric CAD scripts into multi-view renders, prompts a VLM with **decomposed Visual Question-Answering (VQA) validation predicates** (*"Does the shape have one vertical tower?"*, *"Is the archway open all the way through?"*), and feeds failed answers back into code refinement—dramatically cutting structural hallucinations vs. zero-shot code generation.
- **Direct Role:** Blueprint for `mixer_architect`'s **Module 1 (Predicate Extractor)** and **Module 6 (`vqa_critic.py`)**.

### 2.2 *SceneCraft: An LLM Agent for Synthesizing 3D Scenes as Blender Code* (ICML 2024)
- **Authors:** Ziniu Hu, Ahmet Iscen, Aashi Jain, Thomas Kipf, Yisong Yue, David A. Ross, Cordelia Schmid, Alireza Fathi.
- **Core Mechanism:** Combines spatial-relation constraint graphs, VLM render critique, and **skill-library accumulation** (persisting verified parameterized shape macros for reuse across future prompts).
- **Direct Role:** Inspires a **Verified `BrickSceneDSL` Macro Library** (`GatehouseArch`, `WatchtowerKeep`, `GableRoof`, `SuspensionBridge`) natively quantized to `topo_brick`'s `20 LDU` stud / `8 LDU` plate lattice.

### 2.3 *BlenderAlchemy* (ECCV 2024), *LL3M* (2025) & *Qwen2.5-VL / Qwen3-VL* (`Apache-2.0`, 2025–2026)
- *BlenderAlchemy* validates **$K$-candidate tournament selection** (running multiple parameter/scale candidates per round and picking the winner via visual + quantitative scoring).
- *Qwen3-VL* (Alibaba Cloud, **Apache-2.0**) provides strong open-weights **3D spatial grounding, JSON bounding-box localization, and programmatic CAD code synthesis** (`Zero-To-CAD-Qwen3-VL`), running natively in `4-bit` MLX (`~5.5–17 GB` unified memory) on Apple Silicon.

---

## 3. Pillar 3: Single-Image-to-3D PBR Reconstruction & The Apple Silicon Hardware Reality (`2025–2026`)

### 3.1 Open-Source 3D Generators & Licensing
1. ***TRELLIS* (CVPR 2025) & *TRELLIS.2* (2025–2026, Microsoft Research — `MIT` License):**
   - Uses **Structured 3D Latents (`SLAT`)** and field-free **O-Voxels (`TRELLIS.2`, `4B` params)** to decode arbitrary topologies alongside **natively disentangled PBR Base Color (Albedo), Roughness, Metallic, and Opacity**—automatically stripping cast lighting shadows for `CIEDE2000` brick color matching and identifying translucent regions (`opacity < 0.55` $\to$ LDraw colors `32–47`).
2. ***Step1X-3D* (StepFun, 2025 — `Apache-2.0` License) & *TripoSG* (VAST-AI, 2025 — `MIT` Weights/Root):**
   - Permissive SDF-based sharp-edge geometry generators (`Step1X-3D` includes decoupled illumination-aware texture synthesis under full `Apache-2.0`).
3. ***SF3D* & *SPAR3D* (Stability AI, 2024–2025 — `Stability Community License`):**
   - Fast (`< 1 s` on CUDA) explicit delighting, **but restricted to entities under \$1M USD annual revenue** without a paid enterprise contract $\implies$ **isolated strictly as opt-in plugins, excluded from core defaults.**

### 3.2 CRITICAL Hardware Audit: Official CUDA Extensions vs. Apple Silicon (`MPS`)
A deep technical check of upstream repositories (`microsoft/TRELLIS`, `Step1X-3D`, `Hunyuan3D-2`) surfaced a critical implementation constraint for `apple-silicon-m4-pro` (Apple M4 Pro, `64 GB` unified RAM, no NVIDIA GPU):
- **The Upstream CUDA Hurdle:** Official `TRELLIS` / `TRELLIS.2` and `Hunyuan3D-2` hardcode NVIDIA CUDA C++ extensions—specifically **`spconv`** (3D sparse convolution), **`nvdiffrast`** (CUDA differentiable rasterizer for high-poly UV texture baking), and **`flash_attn`**. Standard `pip install` fails on macOS.
- **How Apple Silicon Ports Work & Actual Latency:** Community ports (`trellis-mac` / `trellis-silicon`) replace `spconv` with pure-PyTorch gather-scatter sparse convs + `SDPA` attention and replace `nvdiffrast` with Metal/PyTorch texture baking—running locally in `24–32 GB` unified RAM, **but taking `~150–210 seconds` (`2.5–3.5 min`) for full `400K`-triangle UV-baked `.glb` export** (compared to `3–15 s` on an NVIDIA CUDA worker).
- **Key `topo_brick` Optimization ("Direct Sparse O-Voxel / Vertex-Albedo Bypass"):**
  Most of `trellis-silicon`'s `3`-minute Mac runtime is spent UV-unwrapping and `nvdiffrast`-baking textures onto `400K` triangles—detail that is immediately downsampled when `topo_brick` rasterizes onto a `5×5×6 LDU` (`~48×48×48` to `96×96×64`) brick sub-voxel grid! Sampling **per-voxel / coarse-mesh PBR Albedo + Opacity directly from `TRELLIS`'s decoded sparse `SLAT`/`O-Voxel` grid** completely eliminates `nvdiffrast` UV baking, cutting local Apple Silicon latency substantially while keeping remote CUDA (`RunPod` / API) available for `3–8 s` interactive turnaround.

---

## 4. Pillar 4: Foreground Segmentation & Intrinsic De-Lighting Fallbacks (`2024–2026`)

- ***BiRefNet / BiRefNet-V2* (Zheng et al., `2024–2025` — `MIT` License):** SOTA bilateral-reference high-resolution dichotomous segmentation (`~0.9 GB` FP16, `~120 ms` on MPS), preserving thin spires, legs, and interior arch cutouts autonomously.
- ***SAM 2* (Ravi et al., Meta `2024` — `Apache-2.0` License):** Interactive click-prompted segmentation when isolating one object from a busy multi-object scene in the Studio UI.
- ***RGB↔X* (Zeng et al., SIGGRAPH 2024) & *Marigold-IID* (ETH Zurich, `2024–2025`, `Open RAIL++-M`):** Intrinsic image decomposition (`RGB -> Albedo + Shading`) retained as a lightweight fallback when users upload pre-baked, shadow-contaminated `.glb` photogrammetry scans without PBR albedo channels.

---

## 5. Master Compatibility & Selection Matrix

| Paper / Model | `mixer_architect` Role | `topo_brick` Synergy | License | Local Mac (`MPS`/`MLX`) Status | Decision |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **`BrickWright`** *(Oct 2026)* + **`SceneCraft`** *(ICML 2024)* | Module 2 (`BrickSceneDSL` + Skill Library + Sanity Gate) | Compiles directly to `SubmodelNodeSpec` + `forbidden_support_boxes` | `MIT` | Native Python (`< 15 ms` compile) | **Adopt Core Pattern** |
| **`CADCodeVerify`** *(ICLR 2025)* + **`BlenderAlchemy`** *(ECCV 2024)* | Module 5 & 6 (`3`-Scale Portfolio + VQA Render Critic) | Pairs multi-view VQA with `topo_brick` 6-DoF & `ΔE_00` scores | `MIT` | Headless render + `mlx-vlm` | **Adopt Core Pattern** |
| **`LEGO-Maker`** *(ICCV 2025)* | Module 3 (`Text -> 2D Concept Image -> 3D` unification) | Anchors prompt colors/proportions before 3D meshing | Methodology | Native via local `ComfyUI-mps` / MLX Flux | **Adopt Core Pattern** |
| **`Qwen3-VL` / `Qwen2.5-VL`** | Modules 1, 2 & 6 (Router, DSL Coder & VQA Critic) | Emits LDU-aligned `BrickSceneDSL` & structured JSON VQA | **`Apache-2.0`** | **Native `mlx-vlm` `4-bit` (`~5.5–17 GB`, fast)** | **Default Local LLM/VLM** |
| **`BiRefNet`** + **`SAM 2`** | Module 3A (Auto + Click Foreground Segmentation) | Produces crisp silhouettes for `Ext 5` `ViewPrioritySpec` | **`MIT` / `Apache-2.0`** | **Native PyTorch `mps` (`~120 ms`)** | **Default Segmenters** |
| **`TRELLIS.2` / `TRELLIS`** *(w/ `trellis-silicon` port)* | Module 3B (Image $\to$ 3D O-Voxel + PBR Albedo/Opacity) | Native shadow-free Albedo + Opacity (`32–47` trans bricks); bypasses UV bake | **`MIT`** | **Runs via pure-PyTorch `mps` port (`30–180 s`) or CUDA (`3–10 s`)** | **Default 3D Engine (Dual MPS/CUDA)** |
| **`Step1X-3D`** | Module 3B (Sharp-edge mechanical SDF alternative) | Clean hard-surface planes for `AdaptiveSurfaceTarget` | **`Apache-2.0`** | Geometry `mps` portable; CUDA fast | **Secondary Permissive 3D Engine** |
| **`SF3D` / `SPAR3D`** | Module 3B (Optional `< 1 s` plugin) | Clean delighting, but `< $1M` revenue license limit | `Stability Community` | Requires custom rasterizer / API | **Opt-In Plugin Only** |
| **`BrickGPT` / `BrickNet` / `BrickAnything`** | Evaluation Comparators | `895 s` rollbacks / cycle-breaking trees conflict with `topo_brick` | `MIT` (`BrickGPT`) | CPU/MPS | **Benchmark Only** |

---

## 6. Design Audit: Required Updates Identified for Existing `mixer_architect*` Documents

Cross-checking the research findings above against our initial drafts of `mixer_architect-technical-requirements.md` and `mixer_architect-system-design.md` surfaced **four concrete engineering corrections** (applied in this revision):

1. **Correction 1 — Realistic Apple Silicon MPS vs. CUDA Latency Split & Direct O-Voxel Albedo Extraction (`Requirements NFR-3` & `System Design Module 3B/7`):**
   - *Finding:* Our initial draft assumed `TRELLIS.2` ran natively on stock `PyTorch mps` in `< 12 s`. In reality, stock `TRELLIS.2` requires CUDA (`spconv`, `nvdiffrast`), and pure-PyTorch `mps` ports (`trellis-silicon`) take `~150–210 s` if full `400K`-polygon UV baking is executed.
   - *Update Applied:* Updated `System Design Module 3B` to use the `trellis-silicon` pure-PyTorch sparse-conv backend **with Direct O-Voxel / Vertex-Albedo Extraction (skipping `nvdiffrast` UV texture baking)**, added an optional remote CUDA worker provider (`RunPod` / HTTP microservice) in `Module 7`, and split `Requirements NFR-3` honestly between **CUDA-accelerated (`p50 < 10 s`)** and **Local-MPS Async Background (`p50 < 60–180 s` with live progress events)**.
2. **Correction 2 — Unifying Organic Text-to-Brick (`Route B`) via *LEGO-Maker*'s `Text -> 2D Concept Image -> 3D` Anchor (`Requirements FR-4` & `System Design Module 3`):**
   - *Finding:* Direct Text-to-3D is inferior in prompt/color fidelity to generating a clean, unshadowed 2D concept image first (*LEGO-Maker* ICCV 2025) and feeding the single tested Image-to-3D pipeline.
   - *Update Applied:* Unified `Route B` around `Image-to-3D`, inserting a fast 2D Concept Anchor generator (leveraging `apple-silicon-m4-pro`'s local `ComfyUI-mps` / MLX diffusion or API, with optional 1-click user preview approval) whenever `Route B` is triggered from text alone.
3. **Correction 3 — Fast Pre-Render `BrickSceneDSL` Sanity Gate & *SceneCraft* Macro Skill Library (`Requirements FR-3` & `System Design Module 2`):**
   - *Finding:* *BrickWright* (Oct 2026) and *SceneCraft* (ICML 2024) show large reliability gains from (a) catching geometric/connectivity script bugs *before* expensive rendering/VLM calls and (b) retrieving verified parametric macros.
   - *Update Applied:* Added a `< 15 ms` deterministic **AST & Submodel Contact Sanity Gate** plus a **Verified `BrickSceneDSL` Macro Skill Library** (`dsl/skills/`) to `Module 2`.
4. **Correction 4 — Explicit Translucent Brick Channel (`opacity` $\to$ LDraw Colors `32–47`) (`Requirements FR-4` & `System Design Module 2/3`):**
   - *Finding:* `TRELLIS.2` outputs a native PBR `Opacity` channel at zero extra cost.
   - *Update Applied:* Propagated `opacity` in both `BrickSceneDSL` (`is_transparent`) and `Route B` vertex attributes so glass windows, windshields, and water map cleanly to LDraw translucent color codes (`32–47`) when available.
