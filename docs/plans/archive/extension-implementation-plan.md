# Comprehensive Implementation Plan: Completing `topo_brick-extension-tech-design.md` End-to-End

**Project:** `AI-LDRAW-MIXER`  
**Primary Development & AI Host:** `apple-silicon-m4-pro` (`~/Developer/AI-LDRAW-MIXER`, Apple M4 Pro `14C/20G`, `64 GB` Unified RAM; external model, LDraw & benchmark custody at `~/data/ai-ldraw-mixer/`)  
**Clean-Room Cross-Host Verifier:** `linux-x86_64-host` (`x86_64` Ubuntu Linux)  
**Target Specification:** [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md) · [`extended-use-cases.md`](../../overview/extended-use-cases.md) (`Extended-1`, `Extended-2`, `Extended-3`) · [`five-use-cases.md`](../../overview/five-use-cases.md)  
**Upstream & Companion Baselines:** `topographical-tensors/docs/five-extensions.md` (`topo_brick` Phase 11 Extensions `1–5`) · [`mixer_architect-system-design.md`](../../architecture/mixer_architect-system-design.md) · [`mixer_architect-implementation-plan.md`](mixer_architect-implementation-plan.md) · [`assessment-core-viewer.md`](../../assessments/archive/assessment-core-viewer.md)

---

## 1. Starting Point, Core Assumptions & Gap Audit

### 1.1 Baseline Assumptions
This implementation plan defines the engineering work required to complete **100% of [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md)** from our exact current state under two explicit boundary conditions:

1. **Assumed Upstream Input (`topo_brick` Five Targeted Extensions Completed as Specified):**
   - Internal `topo_brick` development in `topographical-tensors` (`docs/five-extensions.md`) is assumed to deliver the authoritative Phase 11 (`v5.2+`) public API on `TopoBrickKernel.realize()` and `independent_verifier.py` (`CERTIFICATE_SCHEMA_VERSION = "1.1.0"`):
     - **Extension 1 (`ColoredInventorySpec`):** Joint `(part_id, color_id)` bounds, sub-voxel `OCCLUDED_CORE` vs. `EXTERIOR_SKIN` visibility partitioning, `highspy` min-cost chromatic network flow (routing clashing surplus colors into buried cores), mechanics-certified same-footprint splits, and `v1.1.0` colored `InventoryCert` replay.
     - **Extension 2 (Inventory-Masked Retrieval & Sparse-Kit Tiling):** `O(1)` `allowed_part_ids` masking + owned-alias `part_id` round-tripping in `CATALOG_RETRIEVAL_INDEX.retrieve_top_k()`, parity-aware course rounding & bounded-inventory strip MILP when `1×1` parts (`3005`/`3024`) are scarce, finite-inventory portal-bridge fast-paths, and structured `InventoryShortfallReport` (including `exhausted_critical_molds` and `TIER_A` slack-pass `suggested_minimum_additions`).
     - **Extension 3 (`HollowShellPolicy`):** `< 6 ms` 3D shell + plumb internal shear diaphragms + 45° stepped roof corbels (preventing trapped interior scaffolding), `evaluated_target_field`, and `evaluate_exterior_crust_fidelity` (`exterior_crust_iou_5x5x6`, `volume_savings_ratio`).
     - **Extension 4 (Compositional `.mpd` & `SemanticLandmarkAttacher`):** `SubmodelNodeSpec` topological realizer with `suppress_studless_capping_boxes` under child footprints, multi-block `export_compositional_mpd`, `compiled_landmark_detail_index.json.gz` (`8` canonical detail/functional roles bound into `compute_catalog_sha256()`), and recursive `PLACE_SUBASSEMBLY` `subtrace` serialization/replay in `independent_verifier.py`.
     - **Extension 5 (`ViewPrioritySpec`):** `< 2.5 ms` DDA camera-visibility (`2.5x`), silhouette-rim (`3.5x`), and silhouette-spill penalty weighting across sculptural `ΔIoU_w` and chromatic flow, plus `< 4 ms` `evaluate_camera_reprojection_fidelity` (`silhouette_iou_2d`, `visible_pixel_mean_delta_e00`).
2. **Existing `mixer_architect` (`v0.2.0`) Assets Already Built in `AI-LDRAW-MIXER`:**
   - `src/mixer_architect/` already provides validated contracts (`contracts.py`), dynamic kernel introspection (`kernel_adapter.py`), async SSE job coordination (`coordinator.py`), 5-bucket inventory conservation (`inventory_ledger.py`), persistent `instance_id`s & ancestor-invariant world-pose locks + CAS (`identity_and_locks.py`), transitive license enforcement (`runtime/provider_registry.py` + `model-provenance-lock.json`), Pydantic `BrickSceneDSL` + `12` architectural macros (`dsl/`), calibrated $O(s^2)+O(s^3)$ envelope sizing & `H0/H1/H2` portfolio search (`planner/`), post-export `FinalArtifactGate` (`verification/`), CLI (`cli.py`), and `MARC-1..5` benchmarks (`33/33` tests passing against an interim vendored prototype in `vendor/topo_brick/`).

---

### 1.2 Forensic Gap Audit: What Still Stands Between Today's Repo and Full `topo_brick-extension-tech-design.md`

Comparing the current `AI-LDRAW-MIXER` repository against every stage of [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md) (`§2`–`§6`) and [`extended-use-cases.md`](../../overview/extended-use-cases.md) surfaces **six concrete gaps** that must be closed:

| Gap # | `topo_brick-extension-tech-design.md` Requirement | Current State in `AI-LDRAW-MIXER` (`v0.2.0`) | What Must Be Built / Upgraded |
| :---: | :--- | :--- | :--- |
| **G1** | **Authoritative `topo_brick` (`Exts 1–5`) Binding & Megastructure Scaling (`§3`, `§5`)** | Uses a temporary prototype shim (`vendor/topo_brick/kernel/phase11_extensions.py`); `HierarchicalMacroBlockPlanner` (`800+` pcs) and kernel-native `InventoryShortfallReport.suggested_minimum_additions` / `suppress_studless_capping_boxes` are not yet wired to upstream Phase 11. | Retire interim shim, bind authoritative upstream `topo_brick` (`v5.2+`), reconcile all `Exts 1–5` dataclasses/diagnostics, and wire `HierarchicalMacroBlockPlanner` + all `8` `LandmarkDetailIndex` roles (`Phase E0`). |
| **G2** | **Open-Domain `Route A` Blueprint Synthesis & Modular Submodel Co-Building (`§2 Stage 1`, `§4.1`, `Extended-2`)** | `dsl/llm_synthesizer.py` selects among `12` fixed architectural macros; `_execute_transactional_uc5_edit` (`full_orchestrator.py`) stacks `2–3` bricks from `7` hardcoded part IDs onto top studs. | Upgrade `llm_synthesizer.py` to synthesize arbitrary grammar-constrained compositional `BrickSceneDSL` graphs (buildings, bridges, vehicles, ships, mechs) + full landmark tags, and upgrade `UC5` to submodel-scoped `realize()`/`repair()` re-prompting (`Phase E1`). |
| **G3** | **High-Res `Route B` 3D Mesh Reconstruction, Organic Text-to-3D, Intrinsic De-Lighting & `.dat` 4-View Critic (`§2 Stages 1 & 4`, `§4.1–4.2`, `Extended-3`)** | Local permissive `reconstruct_field_from_single_image` extrudes a coarse `6×5` cube relief; organic text prompts (`"golden retriever"`, `"bonsai tree"`) lack a local Text-to-3D path; `dual_renderer.py` falls back to coarse box projection instead of `.dat` meshes + edges; critic lacks `DINOv2` perceptual scoring. | Replace `6×5` block relief with high-res normal-integrated `5×5×2 LDU` relief + local neural Image/Text-to-3D adapters (`TripoSG` `MIT` + `FLUX/SDXL` concept anchor + opt-in `trellis-silicon`), upgrade Retinex/SH de-lighting, render true `.dat` 4-views, and add `DINOv2` + `Ext 5` reprojection critique (`Phase E2`). |
| **G4** | **Pre-Flight Budget/Scale Preview, BOM Shopping Export & Warm Studio Bridge (`§2 Stage 2`, `§6`, `Extended-1..3`)** | Backend only exposes async `POST /api/architect/jobs`; no `< 100 ms` pre-flight budget preview endpoint, no `.dat` parts server, no `< 25 ms` live `certify`/`constrain` WebSocket lane, and no BrickLink/CSV BOM exporter. | Build unified single-process studio backend (`src/mixer_studio_server/`) serving `< 100 ms` `/api/architect/preflight`, `/api/inventory/parse`, `/api/inventory/export-bom`, `/api/parts/*` `.dat` library, and warm `< 25 ms` physics/snapping endpoints (`Phase E3`). |
| **G5** | **`LDRAW-CORE-VIEWER` `.mpd`, `LDConfig`, `0 STEP` & Persistent-ID Scene Adapter (`§2 Studio Output`, `assessment-core-viewer.md`)** | **Zero frontend code exists in `AI-LDRAW-MIXER` today.** Unmodified `LDRAW-CORE-VIEWER` ignores `0 FILE` `.mpd` blocks, strips `0 STEP` & `0 !MIXER_INST`, renders `28/70/71/72` colors gray/purple (`27`-color cap), and churns UUIDs on every parse. | Integrate `LDRAW-CORE-VIEWER` cleanly (without touching upstream repo) via a hierarchical `.mpd` + `0 STEP` + `LDConfig.ldr` + persistent-`instance_id` scene layer, command-stack `Undo/Redo`, and rigid LDU/port gizmos (`Phase E4`). |
| **G6** | **End-to-End Studio UX Panels & `3–9 s` Interactive Latency Targets (`§6`, `extended-use-cases.md`)** | CLI-only today; lacks Inventory Bin & 5-Bucket Ledger UI, Core Filler X-Ray cutaway, Pre-Flight Scale/Style dials, Submodel click-to-reprompt tree, and `Extended-3` Camera-Locked Split-View Photo Inspector. | Build the four Studio Generative Panels, warm persistent MLX/MPS worker pool (`~3–6 s` `Ext-1`, `~2–5 s` `Ext-2`, `~4–9 s` `Ext-3`), and full Playwright + Pytest cross-host qualification (`Phases E5–E6`). |

---

## 2. Architecture & Phased Execution Topology

### 2.1 Parallelism While Internal `topo_brick` Changes Finish
Crucially, because `mixer_architect` already isolates `topo_brick` behind `KernelCapabilityAdapter` (`src/mixer_architect/kernel_adapter.py`), **75% of the remaining engineering work (`Phases E1, E2, E3, E4, E5`) can proceed immediately in parallel** while internal `topo_brick` Phase 11 finishes upstream, converging cleanly at **`Phase E0` (Authoritative Kernel Cutover)** and **`Phase E6` (End-to-End Qualification)**:

```mermaid
flowchart LR
    Upstream["Assumed Upstream Input:\ntopo_brick Exts 1–5 (v5.2+ &\nCert Schema 1.1.0 Completed)"]
    Existing["Completed Baseline:\nmixer_architect v0.2.0\n(Contracts, Ledger, Macros, MARC-1..5)"]

    E0["Phase E0: Authoritative topo_brick\nCutover & Shim Retirement\n(Exts 1–5 + MacroBlock + Shortfall)"]
    E1["Phase E1: Open-Domain Route A\n Synthesis, All 8 Landmark Roles &\nSubmodel UC5 Re-Prompting"]
    E2["Phase E2: High-Res Route B 3D,\nOrganic Text-to-3D, De-Lighting,\nTrue .dat 4-View & DINOv2 Critic"]
    E3["Phase E3: Unified Studio Bridge\n(<100ms Preflight, BOM XML/CSV,\n.dat Server & <25ms Warm Physics)"]
    E4["Phase E4: LDRAW-CORE-VIEWER\nStudio Adapter (.mpd, 0 STEP,\nLDConfig Colors, Undo & IDs)"]
    E5["Phase E5: Studio Generative UX\n(Ext-1 Ledger/X-Ray, Ext-2 Submodels,\nExt-3 Split-View Photo Lock)"]
    E6["Phase E6: M4 Pro Latency Tuning\n(2–9s) & Cross-Host E2E Release\nGates (macOS arm64 + Linux x86_64)"]

    Upstream & Existing --> E0
    Existing --> E1 & E2 & E3
    E4 --> E5
    E0 & E1 & E2 & E3 --> E5
    E0 & E1 & E2 & E5 --> E6
```

### 2.2 Repository Layout & Upstream Non-Mutation Policy
Both public upstream repositories (`jacobrsullivan/topographical-tensors` and `jacobrsullivan/LDRAW-CORE-VIEWER`) remain **100% untouched on GitHub**. Inside `AI-LDRAW-MIXER`, a single `ai-ldraw-mixer serve` process hosts the compiled studio UI, shared `.dat` geometry library, warm interactive kernel session, and async generative pipeline:

```text
AI-LDRAW-MIXER/
├── pyproject.toml                       # Core CPU (~80 MB) + optional [mlx, vision-permissive, extended-weights]
├── model-provenance-lock.json           # Immutable 40-char HF commit SHAs & transitive license lock
├── vendor/
│   └── topo_brick/                      # Synced cleanly from official topographical-tensors v5.2+ (0 local shims)
├── src/
│   ├── mixer_architect/                 # Generative Stage 1, 2 & 4 engine (upgraded in Phases E0–E2)
│   └── mixer_studio_server/             # Unified FastAPI + WebSocket + .dat asset + preflight/BOM server (Phase E3)
├── frontend/                            # Integrated Studio UI built on LDRAW-CORE-VIEWER modules (Phases E4–E5)
│   ├── package.json
│   └── src/
│       ├── core-viewer/                 # Cleanly imported LDRAW-CORE-VIEWER Three.js/Monaco primitives
│       ├── ldraw-mpd/                   # Hierarchical .mpd parser/serializer, 0 STEP, LDConfig & stable IDs
│       ├── state/                       # Unified Zustand store (Undo/Redo, Submodels, Locks, Inventory Ledger)
│       ├── overlays/                    # 3D Core-Filler X-Ray, Port Ghosts, Stress Heatmap, +Added/-Removed Diffs
│       └── panels/                      # Generative Prompt/Preflight, Inventory & BOM, Submodel Tree, Photo Split-View
└── tests/
    ├── architect/                       # Stages A–G + Phases E0–E2 regression suites
    ├── server/                          # Preflight, BOM export, WebSocket warm-lane & .dat asset tests
    └── e2e_studio/                      # Vitest + Playwright browser-to-verifier round-trip suites (Phase E6)
```

---

## 3. Detailed Phase-by-Phase Engineering Plan

### Phase E0: Authoritative `topo_brick` (`Exts 1–5`) Cutover & Contract Reconciliation
**Objective:** Replace `AI-LDRAW-MIXER`'s interim `vendor/topo_brick/kernel/phase11_extensions.py` prototype with the completed upstream `topo_brick` (`v5.2+`) package and wire every Phase 11 capability natively with zero wrapper drift.

1. **Upstream Sync & Interim Shim Retirement (`scripts/sync_upstream_topo_brick.py`):**
   - Sync `src/topo_brick/` and compiled catalog artifacts (`compiled_ldraw_catalog.json.gz`, `compiled_coacd_hulls.npz`, `compiled_mold_retrieval_index.npz`, `compiled_landmark_detail_index.json.gz`) from the completed `topographical-tensors` Phase 11 commit into `vendor/topo_brick/`, recording the exact upstream commit SHA and SHA-256 manifest in `vendor/topo_brick/UPSTREAM_LOCK.json`.
   - Delete the interim `vendor/topo_brick/kernel/phase11_extensions.py` prototype and add a CI check (`tests/architect/test_e0_upstream_kernel_parity.py`) verifying zero local modifications inside `vendor/topo_brick/`.
2. **Exact API & Diagnostics Reconciliation (`kernel_adapter.py`, `portfolio_search.py`, `final_artifact_gate.py`):**
   - **`Ext 1 & 2` (`ColoredInventorySpec`, Alias Round-Trip & `InventoryShortfallReport`):**
     - Pass `ColoredInventorySpec(counts, allow_hidden_color_substitution, allow_same_footprint_split, seam_coherence_weight)` directly to `TopoBrickKernel.realize()`.
     - Verify owned-alias round-tripping (`normalize_ldraw_part_id` preserving user-supplied `3004p01` / `3040a` tokens in exported `.mpd` and `VersionedCertificateArtifact` `v1.1.0`).
     - Consume `KernelRealizeResult.inventory_shortfall` (`InventoryShortfallReport`): feed `exhausted_critical_molds` (e.g., exhausted arch/lintel beams over `forbidden_support_boxes`) directly into `portfolio_search.py`'s next-hypothesis adaptation, and surface `suggested_minimum_additions` (`TIER_A` unconstrained slack diff) as the primary **"Minimum Missing Parts Suggestion"** in `ArchitectResult` (retaining `heuristic_suggested_additions` only when realization halts pre-kernel).
   - **`Ext 3` (`HollowShellPolicy` & Dual Shell/Crust IoU):**
     - Bind `HollowShellPolicy(enabled, wall_thickness_studs, roof_thickness_plates, diaphragm_pitch_studs, corbel_overhang_support, preserve_grounded_collar=True)` to `AdaptiveSurfaceTarget.from_triangle_mesh` and `realize()`.
     - Record both `GeometryCert.target_iou` (against `evaluated_target_field`) and `evaluate_exterior_crust_fidelity()` (`exterior_crust_iou_5x5x6`, `volume_savings_ratio`) inside `CandidateResult`.
   - **`Ext 4` (`SubmodelNodeSpec`, Seam Stud Preservation, `8` Landmark Roles & Recursive `subtrace`):**
     - Construct `SubmodelNodeSpec` graphs from `CompiledSceneArtifacts`, automatically computing `suppress_studless_capping_boxes` at every parent-to-child `AttachmentInterfaceSpec` footprint so `"smooth_studless"` tile skinning never caps the studs needed to clutch an upper watchtower or roof onto a curtain wall!
     - Map `BrickSceneDSL` landmark tags across all `8` upstream `LandmarkDetailIndex` roles (`FINIAL_SPIRE_CONE`, `DOME_ROOF_CAP`, `CLIP_FLAG_BANNER`, `BAR_POLE_ANTENNA`, `WINDOW_FRAME_LATTICE`, `DOOR_PORTCULLIS`, `TEXTURED_MASONRY_BRICK`, `HINGED_PANEL_MOUNT`), verifying `compute_catalog_sha256()` binding and recursive `AtomicOpType.PLACE_SUBASSEMBLY` `subtrace` replay in `FinalArtifactGate`.
   - **`Ext 5` (`ViewPrioritySpec` & Kernel Reprojection Evaluator) + Megastructure Macro-Planner:**
     - Wire `ViewPrioritySpec(view_dir_ldu, camera_pos_ldu, front_visible_weight=2.5, silhouette_rim_weight=3.5, occluded_rear_weight=0.5)` and `OpenCatalogRealizeDiagnostics` (`silhouette_iou_2d`, `visible_pixel_mean_delta_e00`) directly into `Route B` candidate scoring.
     - Wire `HierarchicalMacroBlockPlanner` (`adaptive_surface_and_macro_planner.py`) when the user selects `Extended-2` **Megastructure (`800+` pcs)** scale (`< 500 ms` phase-shifted `8×8`-stud seam interlocking).
- **Phase E0 Exit Gate (`Gate E0`):** `100%` of existing `33/33` `mixer_architect` tests + new `test_e0_upstream_kernel_parity.py` pass against unmodified upstream `topo_brick` (`v5.2+`) with `0` shim files, `100%` `suppress_studless_capping_boxes` child-tower clutch success under `"smooth_studless"`, and `800+`-piece megastructure realization in `< 1.0 s`.

---

### Phase E1: Open-Domain `Route A` Blueprint Synthesis & Modular Submodel Co-Building (`Extended-1` & `Extended-2`)
**Objective:** Upgrade `Route A` from selecting among `12` fixed architectural macros to synthesizing open-ended structured 3D creations (buildings, bridges, vehicles, ships, mechs) and re-prompting individual `.mpd` submodels in place.

1. **Compositional Free-Form + Macro `BrickSceneDSL` Synthesizer (`src/mixer_architect/dsl/llm_synthesizer.py`, `dsl/schema.py`):**
   - Expand `BrickSceneDSL` primitives with `WedgeSlopeOp` (ship hulls, vehicle noses, roofs), `CylindricalShellOp` (round towers, lighthouses, fuselages), `SymmetryGroupOp` (bilateral `±X` / `±Y` and radial $C_4$ symmetry), and typed `LandmarkAnchor` slots covering all `8` `LandmarkDetailIndex` roles.
   - Implement **Constrained JSON-Schema Structured Decoding** on `Qwen3-VL-8B-Instruct-4bit` / `Qwen3-VL-30B-A3B-Instruct-4bit` (MLX) and BYOK cloud providers:
     - When a prompt matches a verified architectural archetype (`courtyard_castle`, `arched_bridge`, `gable_cottage`, `lighthouse`), instantiate the tested macro skeleton and allow the LLM to compose custom child `SubmodelAST` wings, `ArchOpening` cutouts, color zones, and landmark roles.
     - When a prompt describes an open-domain structured subject outside the macro library (`"biplane"`, `"suspension bridge"`, `"medieval cog ship"`, `"mars rover"`), synthesize a multi-submodel `BrickSceneDSL` AST directly, validated in `< 25 ms` by `sanity_filter.py` (checking connectivity, minimum `20 LDU` wall thickness, `HalfStudPolicy` jumper legality, and grounded support).
2. **Submodel-Scoped & Region-Scoped `UC5` Co-Builder (`src/mixer_architect/full_orchestrator.py`):**
   - Replace `_execute_transactional_uc5_edit`'s `7`-mold top-stud loop with a full **Localized Subassembly Realizer & Structural Repair Pipeline**:
     - **Submodel Re-Prompting (`Extended-2` User Journey):** User selects `single_watchtower.ldr` (locking `curtain_walls.ldr` and `courtyard_base.ldr`) and prompts *"make this watchtower 6 bricks taller with a conical spire and red banner."* The orchestrator extracts the parent attachment interface (`AttachmentInterfaceSpec`), compiles a replacement `SubmodelNodeSpec` + `LandmarkAttachmentRequest`s, realizes it under remaining `(part_id, color_id)` stock, verifies rigid-group insertion clearance + whole-scene 6-DoF equilibrium, and emits an atomic `.mpd` submodel diff (`base_scene_revision` CAS protected).
     - **Hero-Locked Region Repair & Bridging (`UC4` / `UC5`):** Routes *"stabilize this cantilevered wing"* or *"bridge this 12-stud span"* directly through `TopoBrickKernel.repair(locked_instance_ids=...)` + `ColoredInventorySpec`.
- **Phase E1 Exit Gate (`Gate E1`):** Held-out **open-domain structured benchmark (`n = 40` prompts spanning buildings, bridges, vehicles, watercraft, and localized `.mpd` submodel re-prompts)** achieves **`>= 85%` certified full-predicate pass**, `100%` locked sibling world-pose preservation, and `0` colored inventory overruns.

---

### Phase E2: High-Resolution `Route B` 3D Reconstruction, Organic Text-to-3D, Intrinsic De-Lighting & `.dat` 4-View Critic (`Extended-3` & Organic `Extended-1`/`2`)
**Objective:** Upgrade `Route B` from a `6×5` coarse block relief to sculptural sub-voxel fidelity across both 2D photographs (`Extended-3`) and organic text prompts (`"sitting golden retriever"`, `"gnarled bonsai tree"` in `topo_brick-extension-tech-design.md` §2 & §4.1), paired with true `.dat` 4-view visual critique.

1. **Multi-Tier Sculptural 3D Reconstruction (`src/mixer_architect/perception/field_adapters.py`):**
   - **Upgrade Tier 1 (`STRICT_PERMISSIVE_DEFAULT` Local Relief — `MIT`/`Apache-2.0`, `< 1.2 s` on M4 Pro MPS):**
     - Replace the `6×5` `20×24 LDU` block grid with a **`128×128` $\to$ `5×5×2 LDU` sub-voxel bilateral normal-integrated front/back inflated `manifold3d` mesh** driven by `BiRefNet_lite` (`MIT`) + `Depth-Anything-V2-Small-hf` (`Apache-2.0`) + symmetry/thickness prior, giving `topo_brick`'s `Top-48` open-catalog sculptor smooth `3D` surface normals so curved slopes (`11477`, `85984`), wedges, and arches engage naturally!
   - **Add Tier 2 (`STRICT_PERMISSIVE_DEFAULT` Local Full-360° Image-to-3D & Organic Text-to-3D on M4 Pro):**
     - Integrate an audited `MIT` / `Apache-2.0` single-image-to-3D mesh adapter (e.g., `TripoSG` `MIT` or `Step1X-3D` `Apache-2.0` on M4 Pro MPS, profiled under the `32 GB` unified memory cap and pinned by 40-char SHA in `model-provenance-lock.json`).
     - Wire **Organic Text-to-3D (`Router -> ConceptAnchor -> Image-to-3D`)**: when `router.py` classifies an `Extended-1` or `Extended-2` text prompt as organic/sculptural (`"sitting golden retriever"`, `"gnarled bonsai tree"`, `"Perched owl"`), synthesize a clean neutral-lit studio reference view via a permissive local MLX diffusion anchor (`FLUX.1-schnell` `Apache-2.0` 4-bit MLX or `SDXL-Lightning`) verified by `concept_anchor_2d.py` before reconstructing the 3D `ConditionedMaterialField`.
   - **Retain Tier 3 (`OPT_IN_EXTENDED_WEIGHTS` / `ALLOW_REMOTE`):** Commit-pinned `trellis-silicon` (`TRELLIS.2-4B`) and `RemoteCUDA3DWorkerClient`.
2. **Intrinsic Albedo De-Lighting (`src/mixer_architect/perception/delighting.py`):**
   - Upgrade `delight_shaded_colors` with **Specular Highlight Inpainting + Spherical-Harmonics / Multi-Scale Retinex Shading Separation** in CIE $L^*a^*b^*$ space (using surface normals from the reconstructed mesh + foreground chromaticity clustering), ensuring a shadowed white cottage wall or sunlit glossy red fender maps to uniform LDraw `15` White / `4` Red rather than striping dark-gray/black shadow bricks (`topo_brick-extension-tech-design.md` §4.1 & §6).
3. **True `.dat` 4-View Renderer & `DINOv2` + `Ext 5` Closed-Loop Critic (`verification/dual_renderer.py`, `verification/vqa_critic.py`):**
   - **True `.dat` Geometry Rasterizer:** Parse LDraw `.dat` part + `p/` primitive meshes (`Type 1/2/3/4/5` geometry with `BFC` winding and `LDConfig.ldr` `ALPHA` translucency from shared `LDRAW_DIR`, cached in an `.npz` binary mesh cache) to render crisp 4-view orthographic/perspective images (Front/Camera-Matched, Left, Rear, Isometric) in `< 40 ms`.
   - **Dual-Mode Perceptual Critic:**
     - *Text Prompts (`Extended-1` & `2`):* Deterministic `semantic_checks.py` + `Qwen3-VL-8B-4bit` 4-view VQA checking countable features, proportions, and roof/gate completeness.
     - *Image Prompts (`Extended-3`):* Combine `Ext 5`'s `< 4 ms` `evaluate_camera_reprojection_fidelity` (`silhouette_iou_2d`, `visible_pixel_mean_delta_e00`) with **`facebook/dinov2-base` (`Apache-2.0`)** foreground-masked cosine similarity between the input photo and the camera-locked Mode 1 render, driving up to `2` fast scale/azimuth/palette adjustments when front silhouette IoU `< 0.82` or visible `ΔE_00` drifts.
- **Phase E2 Exit Gate (`Gate E2`):** Across `MARC-4` (`n = 30` single-subject images under lit/shadowed conditions) + `n = 15` organic text prompts (`dogs, trees, statues`), achieve **`100%` `TABLE_FRICTION_ONLY` / `CLUTCHED_BASEPLATE` certification**, **`0` colored overruns**, **`mean 2D silhouette IoU >= 0.86`**, **`>= 3.5 ΔE_00` shadow-error reduction** from intrinsic de-lighting, and **`>= 25%` curved-slope/wedge utilization** over `6×5` boxy relief.

---

### Phase E3: Pre-Flight Preview API, BOM Exporter & Unified Studio Bridge (`src/mixer_studio_server/`)
**Objective:** Stand up the single-process FastAPI + SSE + WebSocket studio backend (`ai-ldraw-mixer serve`) bridging `mixer_architect`, `topo_brick`, the shared LDraw `.dat` library, and the browser studio.

1. **Fast Synchronous Pre-Flight & Inventory API (`< 100 ms` p95, `src/mixer_studio_server/routes_inventory.py`):**
   - `POST /api/inventory/parse`: Accepts uploaded `.ldr`/`.mpd` bins, Rebrickable `.csv`, `defusedxml`-validated BrickLink `.xml`, or retail presets (`10698-1`), returning canonical `(part_id, color_id, qty)` rows, official `LDConfig.ldr` RGB/alpha swatches, total plastic volume $V_{\text{inv}}$, and scarcity badges (`zero_1x1_parity`, `missing_arch_lintels`, `monochrome`).
   - `POST /api/architect/preflight`: Runs `router.py` + `envelope_sizer.py` (`solve_calibrated_scale_factor` + `HollowShellPolicy` savings estimate) in **`< 50 ms`** without invoking heavy 3D/LLM weights—returning the human-readable **Pre-Flight Scale & Budget Proposal** (*"Your 380 pieces can build a hollow-walled `16×16`-stud courtyard castle with one `20`-course corner tower; hidden core filler frees `42%` of your gray exterior bricks"*) and candidate scale presets (`Mini`, `Calibrated`, `Max Hollow Envelope`, `Megastructure 800+`).
   - `POST /api/inventory/export-bom`: Exports either (a) the complete purchasable **Bill of Materials** (`Extended-2`), (b) the **5-Bucket Inventory Usage Ledger** (`Extended-1` & `3`), or (c) the **`10–20` Minimum Missing Parts Shopping List** (`InventoryShortfallReport.suggested_minimum_additions`) as valid **BrickLink Wanted List XML** and **Rebrickable CSV**.
2. **Shared LDraw `.dat` Asset Server & First-Run Bootstrapper (`src/mixer_studio_server/routes_ldraw_assets.py`):**
   - Implement `LDRAW-CORE-VIEWER`-compatible asset endpoints (`/api/parts/ldconfig`, `/api/parts/{part_path:path}`, `/ldraw/{asset_path:path}`) backed by `~/data/ai-ldraw-mixer/ldraw` (or `LDRAW_DIR`), plus `ai-ldraw-mixer ldraw setup` / UI progress endpoint to auto-download & verify official `complete.zip` on clean open-source installs.
3. **Warm Session Interactive Physics & Co-Builder Lane (`src/mixer_studio_server/ws_session.py`):**
   - Maintain an in-memory `AssemblyState` + `SceneRevisionStore` session keyed by `scene_id`:
     - `WS /api/session/{scene_id}/live`: `< 20 ms` `get_active_frontier()` + `constrain()` port-snap legality queries (Green = stable & clear, Amber = tips without counterweight, Red = `2 LDU` CSG collision / blocked corridor) and `< 25 ms` on-drop `certify()` returning per-brick `patch_utilizations` stress values and `0 STEP` stability flags.
   - Keep a **warm resident MLX/Vision worker process** (configurable idle eviction timeout, strictly bounded `< 32 GB` via `scheduler.py`) so interactive studio builds avoid cold-load penalties and hit the `~2–9 s` `topo_brick-extension-tech-design.md` §6 latency targets!
- **Phase E3 Exit Gate (`Gate E3`):** `/api/architect/preflight` `p95 < 80 ms`; warm WebSocket `certify()`/`constrain()` `p95 < 25 ms` on `300`-brick scenes; exported BrickLink Wanted List XML passes schema & round-trip `inventory_ledger.py` re-import `100%`.

---

### Phase E4: `LDRAW-CORE-VIEWER` Studio Adapter (`.mpd`, `0 STEP`, `LDConfig` & Persistent IDs)
**Objective:** Connect `LDRAW-CORE-VIEWER` (`v1.0.4`, leaving `jacobrsullivan/LDRAW-CORE-VIEWER` untouched) into `frontend/` while resolving every viewer limitation documented in [`assessment-core-viewer.md`](../../assessments/archive/assessment-core-viewer.md) §4 so multi-submodel `.mpd` builds, `32+` `CIEDE2000` colors, `0 STEP` guides, and persistent locks work seamlessly.

1. **Hierarchical `.mpd`, `0 STEP` & Persistent-ID Scene Adapter (`frontend/src/ldraw-mpd/`):**
   - **`mpdParser.ts` & `mpdSerializer.ts`:** Parse multi-block `0 FILE <name> ... 0 NOFILE` `.mpd` documents, recursive Type-1 submodel references (`color 16` main & `color 24` edge inheritance), `0 STEP` boundaries, and `0 !MIXER_INST <id>` tags into a lossless AST.
   - Flatten world-space `LDrawPiece[]` (with exact `-Y`-up `LDrawTransforms` composition matching `flatten_omr_mpd_to_se3` to `< 10^{-4} LDU`) into `LDRAW-CORE-VIEWER`'s `SceneManager` + `reconcileScene()`, **preserving persistent `piece.id = instance_id`** across Monaco edits, AI updates, and `0 STEP` scrubbing (`0` UUID churn!).
2. **Official `LDConfig.ldr` Color & Translucency Engine (`frontend/src/ldraw-mpd/ldconfigColors.ts`):**
   - Parse all solid, pearl, metallic, and translucent `0 !COLOUR` definitions (`VALUE`, `EDGE`, `ALPHA`) directly from `/api/parts/ldconfig` (`LDConfig.ldr`), eliminating `ColorManager.ts`'s 27-color fallback bug so `topo_brick`'s full `CIEDE2000` palette (`28` Dark Tan, `70` Reddish Brown, `71`/`72` Bluish Grays, `85`, `191`, `320`, etc.) renders identically in Three.js and backend Mode 1 renders.
   - Fix `PieceManager` color updates cleanly via container-preserving material swaps (`partGroup.scale.set(1, -1, 1)` + `userData.pieceId` preserved).
3. **Unified Studio Store, Command `Undo/Redo` & Rigid Brick Gizmos (`frontend/src/state/useStudioStore.ts`):**
   - Wrap/extend model state with a transactional command stack (`Cmd+Z` / `Cmd+Shift+Z` undoing manual moves, submodel edits, `repair()`, and full AI builds atomically), `lockedInstanceIds`, `activeSubmodelId`, and `currentBuildStep`.
   - Disable `TransformControls` non-uniform `Scale` (`2x`/`0.5x`) in build mode, adding **Snap Mode** (`Port Snap` / `20-LDU Stud & 8-LDU Plate Grid` / `90° SO(3) Step`) plus a sibling `THREE.Group` overlay layer (`frontend/src/overlays/`) mounted into `SceneManager.scene` for:
     - **Port & Ghost Previews** (Green/Amber/Red),
     - **Joint Stress Heatmap** (`patch_utilizations` blue $\to$ red),
     - **Core-Filler Cutaway X-Ray** (rendering `EXTERIOR_SKIN` bricks at `15%` ghost opacity to reveal hidden off-color `OCCLUDED_CORE` filler bricks inside walls!), and
     - **Transactional Diff Preview** (green = `+added`, red wireframe = `-removed`, gold outline = `locked`).
- **Phase E4 Exit Gate (`Gate E4`):** Vitest suite (`tests/e2e_studio/mpd_adapter.test.ts`) verifies `100%` world-pose agreement (`< 10^{-4} LDU`) between `mpdParser.ts` and Python `flatten_omr_mpd_to_se3` across nested `.mpd` castles, `0` UUID churn on re-parse, accurate rendering of all `LDConfig.ldr` colors, and lossless `Undo/Redo`.

---

### Phase E5: Studio Generative UX Panels for `Extended-1`, `Extended-2` & `Extended-3`
**Objective:** Deliver the four user-facing studio workflows specified in [`extended-use-cases.md`](../../overview/extended-use-cases.md) and [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md) (`§2`, `§4`, `§6`):

1. **Panel 1 — Multimodal Architect & Pre-Flight Control Bar (`frontend/src/panels/GenerativeArchitectPanel.tsx`):**
   - Unified prompt & mode selector (**`Extended-1` Finite Parts + Text**, **`Extended-2` Open Catalog + Text**, **`Extended-3` Finite Parts + Picture**, plus **Uploaded 3D Mesh**).
   - Live `< 100 ms` **Pre-Flight Scale & Budget Card** updating as the user types or swaps inventories, with one-click studio dials:
     - **Scale:** `Mini` / `Calibrated Fit` / `Max Ribbed Hollow Shell` / `Megastructure (800+ pcs)` (`Extended-2`),
     - **Surface Style:** `Classic Studded` vs. `Smooth Studless` (`-87.5%` exposed studs),
     - **Foundation:** `Clutched Baseplate` vs. `Free-Standing Tabletop` (`TABLE_FRICTION_ONLY`),
     - **Catalog License Mode:** `Full Open Catalog (16,085 parts)` vs. `Commercial-Safe CC-BY-4.0 (Attribution-Only)`,
     - **Finite-Kit Policy:** **"Allow Hidden Off-Color Filler Bricks Inside Core"** & **"Allow Same-Footprint Part Splits."**
   - Live SSE progress timeline (`Intent -> Blueprint/3D -> Portfolio Sizer -> Extended topo_brick -> 4-View Critic -> Certified`) with `Cancel` button and interactive **`0 STEP` Build Instruction Scrubber**.
2. **Panel 2 — Inventory Bin, 5-Bucket Usage Ledger & Missing-Parts Coach (`frontend/src/panels/InventoryLedgerPanel.tsx`):**
   - Drag-and-drop importer for `.ldr`/`.mpd` bins, Rebrickable CSV, BrickLink XML, or preset retail boxes (`10698-1`).
   - Post-build **Conserved 5-Bucket Ledger Table** (`Supplied`, `Exterior Skin Used`, `Hidden Core Filler Used`, `Reserved`, `Remaining`) with a prominent **`0 Inventory Overruns` Certificate Badge** and **"X-Ray Hidden Core Filler"** viewport toggle.
   - **Guardrail UX for Tight/Impossible Part Lists (`topo_brick-extension-tech-design.md` §6):** Displays the certified micro-scale build alongside the **"Minimum Missing Parts Suggestion"** (`10–20` parts from `InventoryShortfallReport.suggested_minimum_additions`) and a 1-click **"Export Missing Parts / Full BOM to BrickLink XML"** button.
3. **Panel 3 — `.mpd` Submodel Hierarchy & Localized Re-Prompt Drawer (`frontend/src/panels/SubmodelTreePanel.tsx`):**
   - Displays named `.mpd` modules (`courtyard_base.ldr`, `curtain_walls.ldr`, `arched_gatehouse.ldr`, `single_watchtower.ldr`, attached landmarks), allowing the user to click a single submodel in 3D or the tree, lock all other submodels (`Gold` outline), and either drag-snap it or re-prompt just that submodel with previewed `+added / -removed` diff acceptance.
4. **Panel 4 — `Extended-3` Photo-to-Brick Split-View & Camera-Lock Inspector (`frontend/src/panels/PhotoComparisonPanel.tsx`):**
   - Photo uploader showing isolated foreground matte (`BiRefNet_lite`) + de-lighted albedo preview + detected camera elevation/azimuth.
   - **Synchronized Split-View Viewport:** Places the input photograph side-by-side with the Three.js canvas **initially locked to the exact registered camera direction $\hat{\mathbf{v}}_{\text{cam}}$**, displaying `2D Silhouette IoU` and `Visible ΔE_00` badges, with a **"Unlock 360° Tabletop Orbit"** toggle so the user can spin around to inspect the gravity-certified rear counterweight structure.
- **Phase E5 Exit Gate (`Gate E5`):** Playwright automated UI journeys complete `Extended-1`, `Extended-2` (including single-submodel re-prompting and `CC-BY-4.0` toggle), and `Extended-3` (including camera-locked split view, Core Filler X-Ray, and BrickLink XML export) end-to-end with zero console/runtime errors.

---

### Phase E6: M4 Pro Latency Optimization, Cross-Host Qualification & Final Release Audit
**Objective:** Qualify wall-clock latencies, unified memory headroom, and bit-exact certificate integrity across the full browser-to-kernel stack against [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md) §6.

1. **Warm Pipeline Latency & Concurrency Tuning on `apple-silicon-m4-pro` (Apple M4 Pro, `64 GB`):**
   - Overlap independent sub-stages (parallel `spawn` portfolio `realize()` across `3` scales in `< 0.6 s` while keeping the warm `Qwen3-VL-8B-4bit` MLX / `BiRefNet_lite` + `Depth-Anything` MPS worker resident) and benchmark warm end-to-end latencies against `§6` targets:
     - **`Extended-1` *(Parts List + Text)*:** Target **`~3–6 s`** (`p50 <= 5.5 s`, `p95 <= 8.0 s` warm local MLX + 3-scale portfolio + critic).
     - **`Extended-2` *(Open Catalog + Text)*:** Target **`~2–5 s`** (`p50 <= 4.5 s`, `p95 <= 7.0 s` warm local MLX + `Top-48` sculptor + `.mpd` subassemblies + landmarks).
     - **`Extended-3` *(Parts List + Picture)*:** Target **`~4–9 s`** (`p50 <= 7.5 s`, `p95 <= 11.0 s` warm local segment + de-light + high-res 3D field + `ViewPrioritySpec` `realize()` + reprojection check).
   - Verify sustained `20`-job mixed studio session stays strictly **`<= 32 GB`** peak `phys_footprint` (`0` memory leak growth) while leaving interactive `< 25 ms` WebSocket snapping responsive (`0` event-loop stalls).
2. **End-to-End Browser $\leftrightarrow$ Independent Verifier Qualification (`tests/e2e_studio/test_full_design_qualification.py`):**
   - Generate `Extended-1`, `Extended-2`, and `Extended-3` creations through the Studio UI, perform an interactive submodel edit + `0 STEP` scrub + Monaco round-trip save, and verify `100%` pass through standalone AST-isolated `topo_brick.evaluation.independent_verifier.verify_certificate_independently()` (`v1.1.0`) on both **`apple-silicon-m4-pro` (`arm64` macOS)** and **`linux-x86_64-host` (`x86_64` Ubuntu Linux)**.

---

## 4. Master Traceability Matrix (`topo_brick-extension-tech-design.md` $\to$ Implementation)

| Design Section & Capability | Upstream `topo_brick` (`Assumed Complete`) | Existing `mixer_architect` (`v0.2.0`) | Remaining Work in This Plan (`Phases E0–E6`) | Verification Gate |
| :--- | :--- | :--- | :--- | :---: |
| **`§2 Stage 1` — Intent Router & `Route A` `BrickSceneDSL`** | — | `router.py`, `dsl/schema.py`, `12` macros | **Phase E1:** Open-domain structured JSON-schema LLM synthesis (vehicles, bridges, ships, custom buildings) + symmetry ops | `Gate E1` |
| **`§2 Stage 1` — `Route B` Photo & Organic Text-to-3D + De-Lighting** | — | `segmentation.py`, `6×5` coarse relief, `mesh_conditioning.py` | **Phase E2:** `128×128 -> 5×5×2 LDU` normal-integrated relief, `MIT`/`Apache-2.0` full-3D + MLX organic Text-to-3D anchor, SH/Retinex de-lighting | `Gate E2` |
| **`§2 Stage 2` — Pre-Flight Inventory Sizer & Hollow Shell** | **Ext 3:** `HollowShellPolicy`, corbels, `exterior_crust_iou_5x5x6` | `envelope_sizer.py`, `portfolio_search.py` | **Phase E0 & E3:** Bind upstream `Ext 3` dual IoU + `< 100 ms` `/api/architect/preflight` interactive preview card | `Gate E0`, `Gate E3` |
| **`§3 & §5 Ext 1` — Colored Finite Inventory & Core/Skin Hiding** | **Ext 1:** `ColoredInventorySpec`, min-cost flow, splits, `v1.1.0` cert | `inventory_ledger.py`, `final_artifact_gate.py` | **Phase E0 & E5:** Bind upstream `Ext 1` owned-alias IDs; add Studio 5-Bucket Ledger UI + **3D Core-Filler Cutaway X-Ray** | `Gate E0`, `Gate E5` |
| **`§3 & §5 Ext 2` — Masked Retrieval, Sparse Tiler & Shortfall** | **Ext 2:** `retrieve_top_k(allowed_part_ids)`, parity MILP, `InventoryShortfallReport` | `heuristic_suggested_additions`, bottleneck screen | **Phase E0, E3 & E5:** Wire upstream `InventoryShortfallReport.suggested_minimum_additions` + 1-click BrickLink XML export | `Gate E0`, `Gate E3` |
| **`§3 & §5 Ext 4` — Compositional `.mpd`, Landmarks & Megastructures** | **Ext 4:** `SubmodelNodeSpec`, `LandmarkDetailIndex` (`8` roles), `subtrace` + `MacroBlockPlanner` | `MPDSubmodelGraph`, `AttachmentInterfaceSpec` | **Phase E0, E1, E4 & E5:** `suppress_studless_capping_boxes`, `800+` pcs macro-planner, `.mpd` viewer parser, click-to-reprompt submodel UI | `Gate E0`, `Gate E4`, `Gate E5` |
| **`§5 Ext 5` — Camera-Ray Visibility Priority (`2.5x` / `3.5x`)** | **Ext 5:** `ViewPrioritySpec`, `evaluate_camera_reprojection_fidelity` | `camera_registration.py` | **Phase E0, E2 & E5:** Wire upstream `Ext 5` diagnostics + Studio **Camera-Locked Photo Split-View** & `360°` unlock toggle | `Gate E2`, `Gate E5` |
| **`§2 Stage 4` — Headless 4-View LDraw Renderer & VLM/DINO Critic** | — | `dual_renderer.py` (box fallback), `vqa_critic.py` | **Phase E2:** True `.dat` mesh + conditional-edge 4-view rasterizer + `DINOv2` (`Apache-2.0`) perceptual similarity loop | `Gate E2` |
| **`§2 Studio Output` — `LDRAW-CORE-VIEWER` Studio Delivery** | `to_ldraw_mpd`, `flatten_omr_mpd_to_se3`, `certify`, `constrain`, `repair` | `identity_and_locks.py` (backend only) | **Phase E3, E4 & E5:** Single-process server, `.dat` routes, `.mpd` + `0 STEP` + `LDConfig.ldr` + `Undo/Redo` + warm `< 25 ms` snapping/X-ray | `Gate E4`, `Gate E5`, `Gate E6` |

---

## 5. Key Technical Risks & Concrete Mitigations

| ID | Risk | Impact | Concrete Engineering Mitigation |
| :---: | :--- | :---: | :--- |
| **`R1`** | **Upstream `topo_brick` Phase 11 Signature or Edge-Case Divergence at Cutover** | High | Isolate all kernel calls behind `KernelCapabilityAdapter` + `Phase E0` golden contract tests (`test_e0_upstream_kernel_parity.py`) before retiring the interim shim; zero direct private-attribute pokes from `mixer_architect` or `mixer_studio_server`. |
| **`R2`** | **`"smooth_studless"` Capping Starves Child `.mpd` Submodel Clutches (`Extended-2`)** | High | Automatically project every `AttachmentInterfaceSpec` contact box into `SubmodelNodeSpec.suppress_studless_capping_boxes` in `Phase E0` so parent curtain walls always leave exposed studs beneath child watchtowers/roofs. |
| **`R3`** | **Cold-Load Model Spikes Exceed `3–9 s` Interactive Targets or `32 GB` RAM** | Medium | Keep `Qwen3-VL-8B-4bit` (`6.4 GB`) + `BiRefNet_lite` (`1.4 GB`) + `Depth-Anything-V2-Small` (`1.2 GB`) warm in a single bounded resident worker (`~9 GB` total `<< 32 GB`), running CPU `topo_brick` portfolio workers via thread-pinned `spawn` processes (`~315 MB`/worker). |
| **`R4`** | **Open-Domain LLM `BrickSceneDSL` Emits Disconnected or Sub-Stud Thin Geometry** | Medium | Enforce grammar-constrained Pydantic JSON decoding + `< 25 ms` `sanity_filter.py` pre-check (auto-snapping wall thickness to `>= 20 LDU` and rejecting hovering submodels before calling `realize()`), with deterministic macro fallback on exhaustion. |
| **`R5`** | **Cast Shadows in `Extended-3` Photos Misclassify White/Tan Surfaces as Dark Gray Bricks** | High | Run normal-guided SH / Retinex intrinsic de-lighting + specular highlight masking (`Phase E2`) *before* `CIEDE2000` palette projection, validated on synthetic lit-vs.-albedo ground-truth renders (`MARC-4`). |
| **`R6`** | **Monaco Text Edits Desynchronize `.mpd` Submodel Transforms or Persistent `instance_id`s** | High | Parse and re-serialize `.mpd` blocks via line-mapped AST spans (`mpdParser.ts` / `mpdSerializer.ts`), preserving `0 FILE`, `0 STEP`, and `0 !MIXER_INST` comments verbatim on untouched lines and verifying world-pose bijection against `flatten_omr_mpd_to_se3`. |

---

## 6. Six Non-Negotiable Release Gates for Completing `topo_brick-extension-tech-design.md`

Completion of [`topo_brick-extension-tech-design.md`](../../architecture/archive/topo_brick-extension-tech-design.md) is achieved **if and only if** all six release gates pass simultaneously:

1. **`Gate E-G1` — Zero-Shim Upstream `topo_brick` (`Exts 1–5`) Cutover & Tamper Proof:**
   - `vendor/topo_brick/` matches the official upstream `topographical-tensors` Phase 11 (`v5.2+`) tree (`0` local shim files); `100%` of generated and studio-edited `.mpd` files pass `TopoBrickKernel.certify()` and AST-isolated `verify_certificate_independently()` (`v1.1.0`), and `100%` of `MARC-1` post-export tamper mutations are rejected.
2. **`Gate E-G2` — `Extended-1` *(Finite Parts + Text)* End-to-End Studio & Latency Gate:**
   - Across `MARC-2` (`50` architectural) + `20` open-domain structured prompts paired with Set `10698-1` (`150 ⊂ 400 ⊂ 790`) and `3` adversarial kits: **`0` `(part_id, color_code)` overruns**, **`>= 85%` certified full-predicate pass**, `< 100 ms` Pre-Flight Scale Preview, warm `p50 <= 5.5 s` on `apple-silicon-m4-pro`, verified `OCCLUDED_CORE` off-color hiding in the 3D Cutaway X-Ray, and valid BrickLink XML missing-parts export on micro-kits.
3. **`Gate E-G3` — `Extended-2` *(Open Catalog + Text)* Modular `.mpd`, Landmarks & Submodel Co-Building Gate:**
   - Emits multi-block `.mpd` assemblies exercising `Top-48` sculpted retrieval, `Smooth Studless` vs. `Classic Studded` finishes, `Megastructure (800+ pcs)` macro-planning, and all `8` `LandmarkDetailIndex` roles (`p50 <= 4.5 s` warm on `apple-silicon-m4-pro`); clicking and re-prompting a single submodel in the Studio UI updates it cleanly with `100%` locked sibling pose preservation and `0` `CC-BY-SA-4.0` leaks when **Commercial-Safe `CC-BY-4.0`** mode is active.
4. **`Gate E-G4` — `Extended-3` *(Finite Parts + Picture)* View-Prioritized Sculpting & Split-View Gate:**
   - Across `MARC-4` (`30` lit/shadowed subjects) + `15` real-world photos under finite colored kits: **`100%` `TABLE_FRICTION_ONLY` / `CLUTCHED_BASEPLATE` `360°` static certification**, **`0` colored overruns**, **`mean 2D silhouette IoU >= 0.86`** from the registered camera angle (`p50 <= 7.5 s` warm on `apple-silicon-m4-pro`), verified de-lighting lift (`>= 3.5 ΔE_00` shadow-error reduction), and synchronized Split-View $\leftrightarrow$ `360°` orbit inspection in the Studio UI.
5. **`Gate E-G5` — `LDRAW-CORE-VIEWER` Studio Round-Trip & Interactive Reflexes Gate:**
   - Zero upstream edits to `jacobrsullivan/LDRAW-CORE-VIEWER` or `jacobrsullivan/topographical-tensors`; `100%` `.mpd` world-pose parity (`< 10^{-4} LDU`), `100%` `LDConfig.ldr` color fidelity across all `32+` `CIEDE2000` colors, lossless `0 STEP` scrubber + `Cmd+Z` Undo/Redo, and `< 25 ms` `p95` warm WebSocket port-snap / stress-heatmap updates.
6. **`Gate E-G6` — Single-Command Open-Source Packaging & Cross-Host Clean-Room Gate:**
   - Fresh clean-room clone + `ai-ldraw-mixer serve` / CLI / headless round-trip verification passes `100%` on both **`apple-silicon-m4-pro` (`arm64` macOS)** and **`linux-x86_64-host` (`x86_64` Ubuntu Linux)** while sustaining **`<= 32 GB`** unified memory across `20` consecutive mixed studio jobs.
