# Comprehensive Implementation Plan: `mixer_architect` (Rev 2 — Post-Assessment Execution Plan)

**Project:** `AI-LDRAW-MIXER`  
**Development Host:** `apple-silicon-m4-pro` (`~/Developer/AI-LDRAW-MIXER`, Apple M4 Pro `14C/20G`, `64 GB` Unified RAM; external model & benchmark custody at `~/data/ai-ldraw-mixer/`)  
**Companion Specifications:** [`mixer_architect-technical-requirements.md`](../../architecture/mixer_architect-technical-requirements.md) (`Rev 2`) · [`mixer_architect-system-design.md`](../../architecture/mixer_architect-system-design.md) (`Rev 2`) · [`mixer_architect-research.md`](../../research/mixer_architect-research.md) · [`technical-assessment-mixer_architect-20Nov.md`](../../assessments/archive/technical-assessment-mixer_architect-20Nov.md)  
**Upstream Kernel Roadmap:** `topographical-tensors/docs/five-extensions.md` (`Phase 11` Extensions `1–5` + Certificate Schema `"1.1.0"`).

---

## 1. Execution Strategy, Upstream Ownership & Critical-Path Re-Sequencing

### 1.1 Foundational Execution Principles
Per the 20 Nov 2026 technical assessment, this Rev 2 implementation plan enforces four structural changes over Rev 1:
1. **Upstream Kernel Single Source of Truth:** `topo_brick` Phase 11 extensions (`ColoredInventorySpec`, masked sparse retrieval, `HollowShellPolicy`, compositional `.mpd` + `LandmarkDetailIndex` + `subtrace` replay, and `ViewPrioritySpec`) are implemented and independently verified upstream in `topographical-tensors` first, then consumed in `AI-LDRAW-MIXER` via a version-pinned dependency and `KernelCapabilityAdapter`. `mixer_architect` never forks or duplicates mechanical/certification logic.
2. **Bring Contracts, Job Lifecycle, License Auditing & Benchmarks Forward:** The asynchronous job state machine (`ArchitectJobCoordinator`), transitive model/catalog license auditor (`model-provenance-lock.json`), adversarial certificate-tampering fixtures, and frozen `MARC-2`/`MARC-3` benchmark inputs are established in **Stage A** *before* prompt/macro/sizer tuning begins.
3. **Decouple Tier V1 Core from Experimental Neural 3D Reconstruction:** Deterministic procedural architecture (`Route A`) and uploaded watertight-mesh conditioning advance to **Tier V1 Core** without waiting on local Apple Silicon image-to-3D reconstruction. Native Mac / permissive-weight 3D reconstruction runs in parallel as **Spike S1**, gating **Stage F2 (`Tier V1-Experimental`)** on measured hardware, quality, and license evidence.
4. **Evidence-Based Scheduling:** Fixed calendar completion dates and effort estimates are withheld until **Stage A** contract proofs and **Spike S1** stage-level M4 Pro measurements complete.

### 1.2 Re-Sequenced Stage Dependency Graph (`Stage A` – `Stage G` + `Spike S1`)

```mermaid
flowchart LR
    P11_12["Upstream topo_brick\nPhase 11 Exts 1–2 + v1.1.0 Cert"]
    P11_34["Upstream topo_brick\nPhase 11 Exts 3–4 (Shell & MPD)"]
    P11_5["Upstream topo_brick\nPhase 11 Ext 5 (ViewPriority)"]

    SA["Stage A: Contracts, Capability Gate,\nJob Skeleton, License Lock & Fixtures"]
    SB["Stage B: Deterministic Architectural\nVertical Slice (v5.1.0 Kernel)"]
    S1["Spike S1 (Parallel): M4 Pro & Permissive\n3D Provider Feasibility Profile"]
    SC["Stage C: Finite-Colour Ledger &\nv1.1.0 Replay Integration"]
    SD["Stage D: s²+s³ Envelope Sizer,\nHypothesis Portfolio & Modular MPD"]
    SE["Stage E: Tier V1 Core Candidate\n(IntentSpec, VQA Loop & UC5 Edits)"]
    SF1["Stage F1 (V1 Core):\nUploaded-Mesh Conditioning"]
    SF2["Stage F2 (V1-Experimental):\nQualified Photo/Organic Route B"]
    SG["Stage G: Clean-Room MARC-1..5\nRelease Gates & OSS Packaging"]

    SA --> SB --> SC --> SD --> SE --> SG
    SA --> S1
    P11_12 --> SC
    P11_34 --> SD
    SB --> SF1 --> SG
    S1 & SD & P11_5 --> SF2 --> SG
```

---

## 2. Package Isolation, Lockfiles & Transitive License Custody

### 2.1 Platform-Pinned Extras (`pyproject.toml` + `uv.lock`)
Rather than loose minimum bounds alone, every release pins exact transitive package hashes (`uv.lock`) and separates permissive defaults from opt-in model stacks:

- **Core Deterministic (`pip install -e .` — `0` GPU/ML weights, runs `100%` offline):**
  - `pydantic>=2.7`, `numpy>=1.26`, `scipy>=1.12`, `manifold3d>=2.5` (bounded CSG for `BrickSceneDSL`), `trimesh>=4.4`, `pillow>=10.3`, `httpx>=0.27` (authenticated remote worker client), `defusedxml>=0.7` (safe BrickLink XML ingestion), `fastapi>=0.115` + `sse-starlette` (job coordinator API), and pinned `topographical-tensors`.
- **Local Apple Silicon LLM/VLM Extra (`.[mlx]` — `STRICT_PERMISSIVE_DEFAULT` eligible):**
  - `mlx`, `mlx-vlm` running `Qwen3-VL-8B-Instruct-4bit` (and separately qualified `Qwen3-VL-30B-A3B-4bit`, both `Apache-2.0`).
- **Permissive Vision Extra (`.[vision-permissive]` — `STRICT_PERMISSIVE_DEFAULT` eligible):**
  - `torch`, `transformers`, `timm` for `BiRefNet` (`MIT` foreground `coverage_matte`) and `SAM 2` (`Apache-2.0` interactive masks), plus audited `Apache-2.0`/`MIT` 3D providers if qualified in `Spike S1`.
- **Opt-In Extended Weights Extra (`.[extended-weights]` — requires `OPT_IN_EXTENDED_WEIGHTS`):**
  - Vendor-isolated, commit-pinned `trellis-silicon` (which transitively requires Meta's custom-licensed `facebook/dinov3-vitl16-pretrain-lvd1689m` encoder and macOS Xcode CLT / Metal compiler toolchain for fast sparse-conv kernels, falling back to slower PyTorch ops otherwise) and optional `Marigold-IID` (`Open RAIL++-M`). Never loaded or auto-downloaded under `STRICT_PERMISSIVE_DEFAULT`.

### 2.2 External Data Custody & Privacy Hygiene on `apple-silicon-m4-pro`
- All weights, benchmark datasets, renders, and job artifacts reside outside Git at **`~/data/ai-ldraw-mixer/{models,benchmarks,renders,jobs,logs}`** (`MIXER_DATA_DIR`), governed by a versioned **`model-provenance-lock.json`** (recording SHA-256 digests, licenses, encoder dependencies, and `trust_remote_code` audit status).
- Catalog distribution separates **`ATTRIBUTION_ONLY_CATALOG`** (`TIER_A` + `TIER_C`, excluding `CC-BY-SA-4.0` LDCad shadow adaptations) from **`FULL_COMPILED_CATALOG`** (shipped with `DATA_LICENSE.md` notices).
- Diagnostic logs redact/omit raw user photographs and prompt text unless explicit debug opt-in is set.

---

## 3. Stage-by-Stage Engineering Plan

### Stage A (`MA-A`): Contracts, Capability Gate, Job Coordinator, License Lock & Frozen Fixtures
**Goal:** Prove boundary contracts, fail fast on unavailable kernel/provider capabilities or transitive license violations, stand up the async job state machine early, and freeze evaluation fixtures prior to tuning.

- **Modules (`mixer_architect/`):**
  - `contracts.py`: Canonical schemas (`ArchitectRequest`, `IntentSpec`, `TargetBundle`, `CandidatePlan`, `CandidateResult`, `ArchitectResult`), canonical integer LDU unit types (`Stud`, `Plate`, `BrickCourse`, `HalfStudPolicy`), 3 named certification profiles (`CERT_CORE_STATIC_BUILD`, `CERT_IMPORTED_EDIT_STATIC`, `CERT_EMPIRICAL_STUD_CALIBRATED`), and 8 honest terminal statuses.
  - `kernel_adapter.py`: `KernelCapabilityAdapter` introspecting pinned `topo_brick` (`v5.1.0` vs. Phase 11 Exts `1–5` and schema `"1.0.0"` vs. `"1.1.0"`), returning `UNSUPPORTED_CAPABILITY` whenever a request demands an unimplemented kernel feature.
  - `coordinator.py`: Minimal async `ArchitectJobCoordinator` + FastAPI SSE endpoints (`POST /api/architect/jobs`, `GET .../events` with monotonic event cursor for reconnects, `POST .../cancel`), request idempotency keys, persisted stage checkpoints, unified `JobBudget` accounting, and crash recovery.
  - `inventory_ledger.py`: Parsers for recursive `.mpd`/`.ldr` bins (handling repeated submodel instances, colour `16` inheritance, and cycle rejection), Rebrickable CSV, `defusedxml` BrickLink XML, and pinned `790`-piece Set `10698-1` (excluding spares explicitly), enforcing the conserved `5`-bucket ledger (`supplied`, `usable_under_policy`, `reserved`, `used`, `remaining`) and `allow_mold_alias_substitution` policy.
  - `identity_and_locks.py`: Persistent `instance_id` sidecar/META mapping (submodel definitions vs. placed instances), canonicalized **world-pose** lock verifier (catching ancestor submodel shifts), and `base_scene_revision` compare-and-swap (CAS) check.
  - `runtime/provider_registry.py`: Capability-typed provider descriptors + transitive `model-provenance-lock.json` & catalog-policy auditor (`OFFLINE` / `LOCAL_ONLY` / `ALLOW_REMOTE`).
- **Frozen Benchmark & Mutation Fixtures (`tests/fixtures/` & `~/data/ai-ldraw-mixer/benchmarks/`):**
  - Freeze `n = 50` held-out architectural prompts with independent expert-authored deterministic + visual predicates (`MARC-2`, disjoint from macro examples), nested `150 ⊂ 400 ⊂ 790` Set `10698-1` subsets + `3` adversarial sparse/monochrome/zero-`1×1` kits (`MARC-3`), and the adversarial certificate/export mutation suite (`MARC-1`).
- **Stage A Exit Gate (`tests/architect/test_stage_a_contracts_and_policies.py`):**
  - `KernelCapabilityAdapter` accurately blocks Phase-11-only requests on `v5.1.0`; `STRICT_PERMISSIVE_DEFAULT` rejects `DINOv3` / `Open RAIL++-M` manifests `100%`; `ATTRIBUTION_ONLY_CATALOG` strips `CC-BY-SA-4.0` records across inputs/locks/landmarks; nested `.mpd` colour-`16` inventories conserve `100%` of leaf parts; job cancellation prevents late worker commits.

---

### Stage B (`MA-B`): Deterministic Architectural Vertical Slice (`Route A` on `v5.1.0` Kernel)
**Goal:** Deliver a working, end-to-end deterministic CLI/API path from `BrickSceneDSL` JSON to round-trip-verified `.mpd` output and dual-mode renders using currently available kernel capabilities, before adding LLM loops or neural 3D models.

- **Modules:**
  - `dsl/schema.py` & `dsl/macros/`: Non-executable Pydantic JSON AST (`0` `exec`/`eval`), typed `AnchorRef`s (verifying the corrected castle `408 LDU` roof-apex landmark placement across integer rescales), and an initial versioned, domain-tested macro family (`courtyard_keep`, `single_watchtower`, `twin_gatehouse`, `gable_cottage`, `arched_bridge`).
  - `dsl/csg_compiler.py` & `dsl/sanity_filter.py`: Bounded `manifold3d` compiler emitting `TargetBundle` (`MPDSubmodelGraph` separated from multi-parent `AttachmentInterfaceSpec`s + stepped interior `LDUBox` exclusions for curved `ArchOpening`s) and `< 25 ms` early syntax/thickness/interface rejection filter.
  - `verification/semantic_checks.py`: Post-realization deterministic verifier running 3D `5×5×6 LDU` air-voxel BFS through gate/arch openings and vertical prominence segmentation for exact tower counts.
  - `verification/dual_renderer.py`: Offscreen rasterizer sharing the studio's `LDConfig.ldr` (`ALPHA` translucency lookup) and `LDrawTransforms`, producing **Mode 1** (shaded + edges for human/VLM preview) and **Mode 2** (unlit flat-albedo + binary silhouette over true `.dat` part meshes).
  - `verification/final_artifact_gate.py`: Post-export `TopoBrickKernel.certify()` (explicit `foundation_policy`) $\to$ `verify_certificate_independently()` $\to$ `.mpd` reparse bijection diff $\to$ SHA-256 `ProvenanceManifest` (blocking any `FAIL` or `UNKNOWN` mandatory check).
- **Stage B Exit Gate (`tests/architect/test_stage_b_deterministic_slice.py`):**
  - All initial macros compile to watertight targets across boundary thicknesses/scales, pass post-realization gate-BFS & tower-count checks, pass the Final Artifact Gate on open/shape-bounded `v5.1.0` builds, and reject `100%` of adversarial post-cert `.mpd` tampering mutations (colour swap, ancestor pose shift, deleted trace step, wrong `foundation_policy`).

---

### Parallel Track — `Spike S1`: Apple Silicon & Permissive-3D Provider Qualification
**Goal:** Replace unverified latency, memory, manifoldness, and encoder-license assumptions on `Route B` with measured stage-by-stage data on `apple-silicon-m4-pro` (M4 Pro) without blocking Stages B–E.

- **Experiments (`scripts/spikes/profile_route_b_providers.py`):**
  1. Benchmark commit-pinned `trellis-silicon` (`OPT_IN_EXTENDED_WEIGHTS`, recording Metal kernel compile requirements vs. PyTorch fallback) across `10` diverse single-subject photos: measure cold load, `BiRefNet` matting, sparse-structure/SLAT generation, `DirectFieldAdapter` voxel/albedo sampling vs. `--no-texture` GLB export, non-manifold edge rate, and `task_info` `phys_footprint` + Metal allocator peaks against the `32 GB` ceiling.
  2. Evaluate `STRICT_PERMISSIVE_DEFAULT` (`Apache-2.0`/`MIT`) 3D alternatives (e.g., `Step1X-3D` with audited encoder weights) locally and over the authenticated remote CUDA worker contract.
- **Deliverable:** Committed `spike-s1-provider-qualification.md` recording a **Go / Experimental-Async / Remote-Only / Defer** decision and rebaselining `NFR-3` & `NFR-4`.

---

### Stage C (`MA-C`): Finite-Colour Kernel Integration (`Phase 11` Exts 1–2 & Schema `1.1.0`)
**Goal:** Connect upstream `topo_brick` Extensions 1–2 and certificate schema `"1.1.0"` to enforce zero `(part_id, color_id)` overruns across whole scenes, landmarks, and retained locked parts.

- **Integration Work:**
  - Upgrade `KernelCapabilityAdapter` to pinned `topo_brick` with `ColoredInventorySpec`, inventory-masked `retrieve_top_k`, parity-aware tiling, and colour-aware `verify_certificate_independently()`.
  - Wire `inventory_ledger.py` scene-wide pre-reservation (locked bricks, required baseplates when `CLUTCHED_BASEPLATE`, critical `AttachmentInterfaceSpec` connectors, and landmarks) and 3D ambient/portal courtyard visibility ray-casting so off-colour filler is restricted to `100%` enclosed cavities.
- **Stage C Exit Gate (`tests/architect/test_stage_c_color_conservation.py`):**
  - `0` accepted `(part_id, color_id)` overruns across Set `10698-1` nested subsets (`150 / 400 / 790`) and all `3` adversarial kits; courtyard interior walls verified free of unauthorized off-colour filler; `+1` colour overrun mutation rejected `100%` by `final_artifact_gate.py`.

---

### Stage D (`MA-D`): Calibrated $O(s^2)+O(s^3)$ Sizer, Hypothesis Portfolio & Modular `.mpd` (`Phase 11` Exts 3–4)
**Goal:** Deliver multi-submodel `.mpd` composition, landmark insertion, calibrated lattice-envelope sizing, diagnostic-driven discrete portfolio search, and measured CPU worker concurrency.

- **Modules:**
  - `planner/envelope_sizer.py`: Computes `canonical_envelope_ldu3`, runs pre-flight bottleneck screens (height, bridging beams, connector families, `1×1` parity, colour stock), and solves $V_{\text{req}}(s) \approx t_w A_0 s^2 + \frac{2 t_r}{P} V_0 s^3 + V_{\text{interfaces}}(s) + V_{\text{landmarks}}(s)$ (skipping `HollowShellPolicy` on `is_pre_hollowed=True` `Route A` walls while enabling `topo_brick` Ext 3 on solid targets).
  - `planner/portfolio_search.py`: Quantizes candidate `(nx_studs, ny_studs, nz_plates)` *before* deduplication, evaluates diverse structural hypotheses (`H0` conservative baseline, `H1` proportion shift, `H2` shell/roof-slope shift), adapts candidates using `topo_brick` shortfall diagnostics, and ranks **lexicographically** (`CertProfile -> HardPredicates -> VisualFidelity -> Scale`).
  - Integrate `topo_brick` Ext 4 (compositional `.mpd` realizer, `LandmarkDetailIndex`, and recursive `subtrace` replay) + whole-scene multi-submodel joint `certify()`.
  - `runtime/scheduler.py`: `multiprocessing.get_context("spawn")` worker pool with `OMP/MKL/OPENBLAS/VECLIB=1` thread pinning, benchmarking `1`, `2`, and `3` workers on M4 Pro for latency vs. `phys_footprint`.
- **Stage D Exit Gate (`tests/architect/test_stage_d_portfolio_and_composition.py`):**
  - Non-decreasing realized volume across `150 -> 400 -> 790` nested inventories at fixed hard-predicate pass (`MARC-3`); joint composition test catches two individually stable submodels that topple or block insertion corridors when combined; honest `CERTIFIED_PARTIAL` / `NO_CERTIFIED_RESULT_WITHIN_BUDGET` + `heuristic_suggested_additions` emitted on impossible kits.

---

### Stage E (`MA-E`): Architectural Product Quality (`Extended-1`, `Extended-2` & Transactional `UC5` — Tier V1 Core RC)
**Goal:** Complete LLM `IntentSpec` compilation, bounded deterministic + VQA refinement, and transactional locked studio editing to qualify the **Tier V1 Core** release candidate.

- **Modules:**
  - `router.py` & `dsl/llm_synthesizer.py`: Emits `IntentSpec` (separating untruncated prompt-span `hard_predicates` from `editable_preferences`, flagging unsupported functional motion) and constrained `BrickSceneDSL` JSON ASTs; qualifies `Qwen3-VL-8B-4bit` and `Qwen3-VL-30B-A3B-4bit` MLX configs separately.
  - `verification/vqa_critic.py`: Combines deterministic `semantic_checks.py` with advisory `Qwen3-VL` VQA over Mode 1 renders, root-cause failure routing (`SYNTAX`, `TARGET_GEOMETRY`, `INVENTORY`, `MECHANICS`, `SEMANTICS`, `AESTHETICS`), candidate-hash cycle detection, and monotonic best-so-far retention under `max_refinement_iterations = 3`.
  - Transactional `UC5` studio editing (`coordinator.py` + `identity_and_locks.py`): Full-scene context realization, `is_total_stock` vs. net-stock accounting without double-deduction, explicit `CERT_IMPORTED_EDIT_STATIC` handling for untraced `.mpd` imports, and `base_scene_revision` CAS commit/conflict handling.
- **Stage E Exit Gate (`tests/architect/test_stage_e_v1_core_rc.py`):**
  - Passes frozen **`MARC-2`** (`n = 50` held-out architectural prompts, `>= +15 pp` lift over zero-shot under matched compute budget, `>= 80%` whole-prompt full success with Wilson 95% CIs) and `UC5` edit-race, undo/revert, untraced-import, and ancestor-transform lock tests, with cold/warm stage latencies ($T_{\text{queue}} \dots T_{\text{final\_gate}}$) recorded on M4 Pro.

---

### Stage F (`MA-F`): Uploaded-Mesh Conditioning (`V1 Core`) & Qualified Image Route (`V1-Experimental`, `Extended-3`)
**Goal:** Ship deterministic conditioning for user-uploaded 3D meshes in Tier V1 Core (`F1`), and—subject to `Spike S1` and license-policy gates—qualify opaque single-subject Image-to-Brick and Organic Text-to-Brick (`F2`).

- **Substage `F1` — Uploaded-Mesh Conditioning (Tier V1 Core):**
  - `perception/mesh_conditioning.py`: Disconnected-floater removal, bounded topological hole repair (preserving legitimate tunnels), thin-appendage thickening within declared limits, and aborting if Hausdorff/volume change exceeds `max_repair_distortion_ratio = 0.12`.
  - `perception/camera_registration.py`: Full projection + crop + normalization + category-aware upright base-grounding transform chain (with `grounding_confidence` and 1-click user axis override).
- **Substage `F2` — Neural Image/Organic `Route B` (Tier V1-Experimental):**
  - `perception/segmentation.py`: `BiRefNet` (`MIT`) `coverage_matte` kept strictly distinct from optical `material_opacity` (`LDConfig.ldr` `ALPHA` colours).
  - `perception/field_adapters.py`: Provider-neutral `ConditionedMaterialField` + `DirectFieldAdapter` (local `Spike S1`-qualified provider + authenticated/schema-validated remote CUDA worker with explicit `max_route_b_reseeds <= 1` budget), optional 2D concept anchor evaluated against original `IntentSpec.hard_predicates`, and `topo_brick` Ext 5 (`ViewPrioritySpec`).
  - `runtime/scheduler.py`: Enforces `max_concurrent_reconstructions = 1` and stage-boundary unloading of inactive concept/segmentation weights within `<= 32 GB` `phys_footprint`.
- **Stage F Exit Gate (`tests/architect/test_stage_f_route_b_qualification.py`):**
  - Passes frozen **`MARC-4`** (`n = 30` stratified benchmark with ground-truth 3D meshes, unlit albedos, foreground masks, and calibrated cameras, reporting 2D `.dat`-mesh silhouette precision + recall `>= 0.80` IoU, separate de-lighting vs. `ViewPrioritySpec` ablations, and monochrome ceiling controls).

---

### Stage G (`MA-G`): Clean-Room `MARC-1..5` Release Audit, Packaging & Deferred Expansions
**Goal:** Pass all six non-negotiable release gates across clean environments and publish clear capability/license documentation.

- **Deliverables:**
  - `benchmarks/run_marc_suite.py`: Three-layer automated harness (`deterministic contract CI`, `MARC-1..5 end-to-end benchmarks` reporting **every attempted request**, and `M4 Pro sustained resource/thermal qualification`), emitting `marc-verification-ledger.json`.
  - Clean-room CI workflows on `arm64` macOS and `x86_64` Linux verifying **`MARC-5`** (offline Tier-3/`Route A` replay with `0` weights and network disabled; real local provider execution under `STRICT_PERMISSIVE_DEFAULT` with `0` `DINOv3`/`Open RAIL` leaks; `0` `CC-BY-SA-4.0` records under `ATTRIBUTION_ONLY_CATALOG`).
  - `ai-ldraw-mixer models status|setup` CLI with explicit RAM, disk, Xcode Metal toolchain, and `STRICT_PERMISSIVE_DEFAULT` vs. `OPT_IN_EXTENDED_WEIGHTS` disclosures.
  - Separate future qualification specs for deferred capabilities (`HYBRID_COMPOSITE`, photo translucency, and multi-pose functional mechanisms).

---

## 4. High-Leverage Verification & Controlled Ablation Matrix

### 4.1 Seven High-Risk Regression Suites (Run Continuously from Stages A–F)
1. **Inventory Conservation:** Reused/nested `.mpd` submodels, inherited colour `16`, mold aliases (`allow_mold_alias_substitution` ON/OFF), license exclusions reducing usable stock, landmark/baseplate reservations, and `is_total_stock` vs. remaining-stock edit accounting.
2. **Geometry & Units:** Worked `408 LDU` castle fixture across integer rescales, narrow `2`-stud openings, `HalfStudPolicy` boundaries, gable/cone roof contacts, and stepped `ArchOpening` cutouts post-quantization.
3. **Certificates & Final Export:** Adversarial post-cert colour edits, ancestor submodel pose shifts, deleted `subtrace` steps, duplicate `instance_id`s, mismatched `foundation_policy`, and stale `.mpd` vs. certificate hashes.
4. **Multi-Submodel Composition:** Two individually stable submodels that overturn when combined, shared-ledger exhaustion mid-scene, and monotone insertion blocked by an earlier submodel.
5. **Transactional Studio Editing:** Locked descendants under transformed parents, concurrent `base_scene_revision` conflicts, untraced `.mpd` imports (`CERT_IMPORTED_EDIT_STATIC`), undo/revert atomicity, and mid-flight cancellation / late worker completion.
6. **Perception & Conditioning:** Cropped subjects, empty masks, thin appendages (`ears`/`spires`), soft matte edges (`!=` glass), ambiguous quadruped up-axis, topological tunnels vs. defect holes, and Hausdorff distortion cap rejections.
7. **Unified Memory & Concurrency:** Cold vs. warm model loads, `10` back-to-back jobs without `phys_footprint` drift (`<= 32 GB`), `1/2/3` `spawn` worker benchmarks, crashed worker recovery, and simultaneous interactive studio edits during background reconstruction.

### 4.2 Controlled Ablation Suite (`benchmarks/run_ablations.py`, Matched Compute Budgets)
- Macro library retrieval **ON vs. OFF**; pre-realization sanity filter **ON vs. OFF**; deterministic `semantic_checks` + VQA **vs. VQA-only**; single scale candidate **vs. adaptive hypothesis portfolio**; `HollowShellPolicy` variants; `DirectFieldAdapter` **vs. UV-baked mesh export**; and `ViewPrioritySpec` **ON vs. OFF**.

---

## 5. Six Non-Negotiable Release Gates

No capability tier may be promoted without passing all six gates:
1. **Dependency & License Gate:** Pinned `topo_brick` and `model-provenance-lock.json` verified; `0` non-`MIT`/`Apache-2.0` transitive checkpoints in `STRICT_PERMISSIVE_DEFAULT`; `0` `CC-BY-SA-4.0` leaks in `ATTRIBUTION_ONLY_CATALOG`.
2. **Final Artifact Gate:** `100%` of delivered `.mpd` outputs match post-export `verify_certificate_independently()` and reparse round-trip checks under an explicit `foundation_policy`, with `0` `FAIL` or `UNKNOWN` mandatory checks.
3. **Semantic Honesty Gate:** Untruncated hard predicates tested deterministically + on held-out annotations; partial builds labelled `CERTIFIED_PARTIAL` with unmet predicates; exhausted/impossible runs terminate honestly without uncertified geometry.
4. **Transactional Editing Gate:** Persistent `instance_id`s, world-pose locks across hierarchy transforms, conserved edit ledgers, and `base_scene_revision` CAS pass `100%`.
5. **Measured Resource Gate:** Real workloads stay within `<= 32 GB` `phys_footprint` on `apple-silicon-m4-pro` across cold load and sustained multi-job runs, reporting stage-level cold/warm timings.
6. **Clean-Room Reproducibility Gate:** Deterministic evidence replays offline with zero model weights on clean `arm64` macOS and `x86_64` Linux installs; real-provider tiers reproduce separately under pinned lockfiles.

---

## 6. Prioritized Risk Register (`P0` – `P2`)

| Priority | Risk | Owning Area | Concrete Engineering Mitigation |
| :---: | :--- | :--- | :--- |
| **`P0`** | Required `topo_brick` Phase 11 APIs or `v1.1.0` certificate replay unavailable | Kernel & `kernel_adapter.py` | Pin `v5.1.0` baseline explicitly; gate missing features with `UNSUPPORTED_CAPABILITY` in Stage A; complete upstream Exts 1–5 with standalone replay tests before enabling Stages C/D/F2. |
| **`P0`** | Default 3D reconstruction stack pulls custom-licensed `DINOv3` or `Open RAIL` weights | `runtime/provider_registry.py` | Enforce transitive `model-provenance-lock.json` CI check; isolate `trellis-silicon` and `Marigold-IID` in `OPT_IN_EXTENDED_WEIGHTS`; evaluate `Apache-2.0` stack in `Spike S1`. |
| **`P0`** | Certificate bound to pre-composition state or stale/tampered `.mpd` export | `verification/final_artifact_gate.py` | Certify and run `verify_certificate_independently()` + `.mpd` reparse bijection check strictly on the final composed artifact; test against adversarial mutation fixtures from Stage B onward. |
| **`P0`** | Shared inventory overdrawn or locked brick moved via parent submodel transform | `inventory_ledger.py` & `identity_and_locks.py` | Single immutable scene-wide ledger per candidate; world-space pose lock comparison; `base_scene_revision` CAS atomic commits. |
| **`P1`** | Local Apple Silicon `Route B` exceeds latency comfort or `32 GB` unified RAM | `Spike S1` & `runtime/scheduler.py` | Decouple Tier V1 Core from `Route B`; profile M4 Pro stages in `Spike S1`; enforce `1`-job reconstruction semaphore + stage-boundary unloading; keep `Route B` async with remote CUDA fast path. |
| **`P1`** | Sizer proposes unrealizable candidates (`O(s³)` rib underestimate or double-hollowing) | `planner/envelope_sizer.py` | Use corrected $a s^2 + b s^3$ diaphragm law + `canonical_envelope_ldu3` + bottleneck screen; skip `HollowShellPolicy` on `is_pre_hollowed` walls; adapt hypotheses from shortfall reports. |
| **`P1`** | VLM VQA critic misses count/opening defects or oscillates across rounds | `verification/semantic_checks.py` & `vqa_critic.py` | Enforce hard counts and air-BFS passability deterministically; keep VQA advisory; hash candidates to stop cycles; retain best valid candidate across unified `JobBudget`. |
| **`P1`** | Photo segmentation matte conflated with glass, or repair distorts thin features | `perception/` | Separate `coverage_matte` from `LDConfig.ldr` `ALPHA` `material_opacity`; enforce `max_repair_distortion_ratio = 0.12` + `CameraRegistration` upright confidence override; return honest no-result on failure. |
| **`P1`** | User requests working mechanisms (e.g., drawbridge) beyond static certification | `router.py` & Cert Profiles | Restrict V1 profiles explicitly to static poses (`NONE` / `STATIC_POSE`); flag or defer functional swept-path motion requests cleanly. |
| **`P1`** | Critic renderer diverges from browser studio (`LDRAW-CORE-VIEWER`) appearance/poses | `verification/dual_renderer.py` | Share pinned `LDConfig.ldr`, `LDrawTransforms` basis, `.dat` geometry cache, and persistent `instance_id`s across studio and headless Mode 1 / Mode 2 renderers. |
| **`P2`** | Fixed 3-worker CPU pool contends with MLX/Metal or wastes memory | `runtime/scheduler.py` | Use `spawn` context, pin `OMP/MKL/OPENBLAS=1` per worker, deduplicate integer-quantized candidates before launch, and tune `1–3` workers from Stage D M4 Pro benchmarks. |
