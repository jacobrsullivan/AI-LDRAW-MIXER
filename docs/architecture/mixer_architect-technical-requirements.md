# Technical Requirements Specification: `mixer_architect` (Rev 2 — Post-Assessment Baseline)

**Project:** `AI-LDRAW-MIXER` (`v0.8.1`, `topo_brick` `v5.4.1`)  
**Subsystem:** `mixer_architect` (Semantic Intent Compiler, Target Conditioner, Inventory Planner, Job Coordinator & Final Artifact Gate)  
**Companion Documents:** [`mixer_architect-system-design.md`](mixer_architect-system-design.md) · [`.kb/architecture/system-design.md`](../../.kb/architecture/system-design.md) · [`mixer_architect-research.md`](../research/mixer_architect-research.md) · [`mixer_architect-implementation-plan.md`](../plans/archive/mixer_architect-implementation-plan.md) · [`technical-assessment-mixer_architect-20Nov.md`](../assessments/archive/technical-assessment-mixer_architect-20Nov.md)

> **Implementation Status (`v0.8.1`, 2026-11-29):** All Phase 11 kernel prerequisites noted in §1.2 (`ColoredInventorySpec`, inventory-masked `retrieve_top_k`, `HollowShellPolicy`, compositional `.mpd` + `LandmarkDetailIndex`, `ViewPrioritySpec`, and certificate schema `1.1.1` across `16,089` catalog IDs) are shipped in vendored `topo_brick` `v5.4.1` (`vendor/topo_brick/`), alongside `PersistedArtifactBundleV3_1` (`v3.1` `.mixer.zip` bundles) and shared `IntentInterpretation`. See [`.kb/INDEX.md`](../../.kb/INDEX.md) for current operational invariants.

---

## 1. Scope, Readiness Tiers & Kernel Dependency Contract

### 1.1 Purpose & Planner/Kernel Boundary
`mixer_architect` translates under-specified human inputs (text prompts, 2D images, uploaded 3D meshes, localized scene edits, and part inventories) into **normalized, unit-typed 3D target bundles and discrete candidate plans**, orchestrates deterministic brick realization and verification through `topo_brick`, evaluates semantic and visual quality, and publishes **cryptographically bound, round-trip-verified `.mpd` artifacts** (or honest structured diagnostics when no valid build is found within budget).

- **`mixer_architect` Authority:** Intent parsing, hard-vs.-inferred constraint tracking, declarative CSG/mesh conditioning, inventory conservation ledgers, candidate portfolio search, visual/semantic critique, persistent scene identities, and final artifact binding.
- **`topo_brick` Authority:** Part geometry, connector kinematics, collision/socket CSG, monotone insertion corridors, 6-DoF static equilibrium, and planner-free certificate replay. `mixer_architect` MUST NEVER emit unchecked Type-1 LDraw coordinates directly from an LLM, duplicate or override mechanical solvers, or present geometric heuristics as physical proof.

### 1.2 Observed Kernel Baseline vs. Required Phase 11 Dependencies
Inspection of `topographical-tensors` (`v5.1.0`, commit `4d8eaa8`) establishes a strict distinction between **currently implemented kernel capabilities** and **unimplemented Phase 11 prerequisites** (`topographical-tensors/docs/five-extensions.md`):

| Capability | `topo_brick` `v5.1.0` Observed State | Required Phase 11 Dependency (`five-extensions.md`) | `mixer_architect` Requirement |
| :--- | :--- | :--- | :--- |
| **Finite Inventory** | Shape-only `inventory_counts: Dict[str, int]` | **Ext 1 & 2:** `ColoredInventorySpec` `(part_id, color_id)` + inventory-masked `retrieve_top_k` + parity tiling | Gate via `KernelCapabilityAdapter`; reject colour-bounded requests with `UNSUPPORTED_CAPABILITY` until Ext 1–2 & `v1.1.0` replay are present. |
| **Hollow Targets** | Solid ray-parity mesh fill (`occ_5x5x2`, `occ_5x5x6`) | **Ext 3:** `HollowShellPolicy` + dual shell/crust metrics | Do not claim hollow-mesh realization on `Route B` until Ext 3 is qualified; avoid double-hollowing already-hollow `Route A` walls. |
| **Modular `.mpd` & Landmarks** | Flat single-block `to_ldraw_mpd`; `subtrace` omitted in `export_certificate_artifact` | **Ext 4:** Compositional `.mpd` realizer, `LandmarkDetailIndex`, recursive `subtrace` replay | Gate multi-submodel `.mpd` synthesis and non-flush landmark attachment on Ext 4 + verifier `subtrace` conformance tests. |
| **Camera View Weighting** | Isotropic 3D `ΔIoU` & `CIEDE2000` | **Ext 5:** `ViewPrioritySpec` depth-buffer weighting | Gate view-prioritized scarcity claims (`Extended-3`) on Ext 5. |
| **Certificate Schema** | `CERTIFICATE_SCHEMA_VERSION = "1.0.0"` (`part_id` counts; untraced imports return `UNKNOWN` prefix/insertion) | Schema `"1.1.0"` (`color_id` on `placed_parts`, `colored_inventory_spec`, recursive `subtrace`) | Develop kernel extensions upstream in `topographical-tensors` first; consume a pinned release via `KernelCapabilityAdapter` (single source of certification truth). |

### 1.3 Staged Product Capability Tiers
Not all target workflows carry equal technical maturity. Capabilities are governed by explicit release readiness tiers:

1. **Tier V1 (Core Release Target — Deterministic & Procedural MVP):** Bounded procedural architectural text-to-brick (`Route A`) over a qualified macro set, uploaded watertight-mesh conditioning, finite `(part_id, color_id)` inventory conservation (with Phase 11 Exts 1–4), deterministic post-realization semantic checks, explicit foundation policies, static poses only, and round-trip-verified `.mpd` export.
2. **Tier V1-Experimental (Gated Behind Provider, License & Hardware Qualification):** Single-image-to-brick (`Extended-3`) and image-anchored organic text-to-brick (`Route B`) limited initially to **opaque, single-subject inputs with clear foregrounds and stable resting bases**. Graduates to Core only after measured M4 Pro / remote-worker quality, memory, latency, and transitive-license gates pass.
3. **Deferred / Separately Qualified Scope:** Multi-regime hybrid assemblies (`HYBRID_COMPOSITE`), optical translucency reconstruction from photographs, and **functional moving mechanisms** (e.g., swept-path clearance and multi-angle equilibrium of a working drawbridge—V1 supports declared **static poses** only and must reject or flag functional-motion requests explicitly).

---

## 2. Functional Requirements (`FR-1` – `FR-8`)

### `FR-1`: Multimodal Input Validation & Conserved Inventory Canonicalization
- **Input Bounds & Safety:** Enforce hard limits on request payload sizes, image dimensions (`<= 4096×4096`), uploaded mesh triangle counts (`<= 250,000`), `.mpd` recursion depth (`<= 14`), and AST node counts. Parse XML via `defusedxml`; treat all prompt text, image metadata, and model outputs strictly as untrusted data.
- **Canonical Inventory Ingestion:**
  - Parse LDraw `.ldr`/`.mpd` bins (recursively counting leaf instances across repeated submodel references, resolving LDraw colour `16` inheritance, and rejecting cyclic submodel graphs), Rebrickable CSVs, BrickLink XMLs, and version-pinned retail set manifests (e.g., Set `10698-1` pinned to its official `790` non-spare parts with explicit spare-part exclusion policy).
  - Use versioned ID and colour translation tables mapped against a pinned `LDConfig.ldr` and `COMBINED_BRICK_CATALOG`.
  - **Provenance & Substitution Policy:** Distinguish exact `(part_id, color_id)` identity from mechanical mold equivalence (`normalize_ldraw_part_id`). Printed/decorated parts and alternate mold revisions SHALL NOT be substituted silently unless `allow_mold_alias_substitution=True` is set in the request.
  - **Conserved 5-Bucket Ledger:** Every request/result must track `supplied`, `usable_under_policy` (after catalog-support and license filtering), `reserved` (for locked scene bricks, required baseplates, and landmarks), `used`, and `remaining` counts, plus state explicitly whether input stock represents **total owned stock** or **remaining net stock**.
  - **Open-Catalog Caveat:** Unbounded catalog mode means unconstrained part quantities within `COMBINED_BRICK_CATALOG` (and `LDConfig.ldr` colours); exported Bills of Materials must note that mold-colour combinations are not guaranteed to exist as retail-purchasable official elements unless filtered against a known element-availability table.

### `FR-2`: Structure- & Capability-Aware Routing + `IntentSpec` Separation
- Route requests by **target geometric structure AND available provider capabilities** (supporting caller route overrides and failing fast with `UNSUPPORTED_CAPABILITY` if required models/extensions are disabled):
  - Structured buildings/bridges/monuments (whether from text or architectural reference inputs when supported) $\to$ `Route A` (`BrickSceneDSL`).
  - Opaque single-object photographs or organic sculptural prompts $\to$ `Route B` (Image-Anchored Conditioning), while **retaining all hard constraints from the original prompt** across every downstream stage.
- **Hard Constraints vs. Editable Preferences (`IntentSpec`):** Separate **explicit user constraints** (e.g., `"castle"`, `"tower_count == 1"`, linked to exact prompt spans) from **inferred structural defaults** (e.g., enclosed courtyard vs. keep, gate style). Hard constraints are never truncated to a fixed 3–6 question cap and must be checked deterministically wherever geometrically definable.

### `FR-3`: Non-Executable Declarative `BrickSceneDSL` & Multi-Stage Validation (`Route A`)
- **Non-Executable JSON AST:** LLMs SHALL emit schema-validated declarative JSON conforming to `BrickSceneDSL`—**never executable Python code**. Trusted, versioned Python macro implementations interpret the AST under strict bounds on primitive count, dimensions, and CSG facet density.
- **Canonical Integer LDU Units & Typed Anchors:** Standardize all internal compilation on exact integer LDU (`1 stud = 20 LDU`, `1 half_stud = 10 LDU` gated by explicit `HalfStudPolicy`, `1 plate = 8 LDU`, `1 brick_course = 24 LDU = 3 plates`). Attach child submodels and landmarks via **typed symbolic `AnchorRef`s + integer LDU offsets** (never raw mixed-unit floating fractions) so rescaling preserves attachment topology.
- **Two-Stage Validation (Pre- & Post-Realization):**
  1. *Pre-Realization Sanity Filter:* Reject invalid units, cyclic references, disconnected components, collapsed cutouts, or missing interface regions on actual compiled CSG outputs (`< 25 ms` target for bounded scenes of `<= 16` submodels and `<= 64` CSG primitives). This filter is an early rejection screen, not a proof of brick connectivity or stability.
  2. *Post-Realization Deterministic Semantic Verifier:* Verify hard geometric predicates directly on the **realized `AssemblyState` / `.mpd`** (e.g., 3D air-voxel BFS confirming continuous passability through gates/arches, prominence segmentation confirming `tower_count == 1`, and roof-closure checks).

### `FR-4`: Conditioned Material-Field & Camera-Registered Organic Pipeline (`Route B`)
- **Original-Prompt Continuity:** For organic text prompts using a 2D concept anchor image, evaluate both the concept image and the final brick assembly against the **original `IntentSpec` predicates** so concept omissions are caught rather than rewarded.
- **Explicit Conditioning & Bounded Repair (`MeshConditioningPolicy`):** Treat reconstructed geometry, diffuse albedo, and material opacity as **uncertain estimates**, not ground-truth guarantees:
  - Separate **foreground segmentation coverage (`alpha_matte`)** strictly from **optical material translucency (`material_opacity` + explicit user intent)**; resolve translucent LDraw colours from `LDConfig.ldr` `ALPHA` definitions rather than hardcoded ID ranges.
  - Validate reconstructed meshes/fields for finite bounds, component count, normal consistency, minimum wall thickness (thickening thin appendages within declared bounds), preserved openings, and a **maximum geometric repair distortion threshold**—rejecting (`NO_CERTIFIED_RESULT_WITHIN_BUDGET` / `FAILED`) rather than silently distorting unrecoverable inputs.
- **End-to-End `CameraRegistration` Provenance:** Preserve full camera projection metadata (perspective intrinsics / focal length or orthographic scale, principal crop/padding transform, normalization transform, and category-aware upright base-alignment transform with confidence score and user orientation override) so 2D silhouette/colour reprojection remains metrically registered to the source photograph.

### `FR-5`: Calibrated Lattice-Envelope Sizer, Scene-Wide Allocation & Adaptive Portfolio
- **Consistent Capacity Proxy:** Express both inventory capacity and target demand in **canonical occupied lattice envelope volume (`canonical_envelope_ldu3`)**, supplemented by pre-flight bottleneck screens on vertical height, beam span, connector family availability, parity residue classes (`1×1` vs. even footprints), and mold-by-colour stock.
- **Dimensionally Consistent Shell/Rib Scaling:** Estimate required envelope volume at scale $s$ as:
  $$V_{\text{req}}(s) \approx a\,s^2 + b\,s^3 + V_{\text{interfaces}}(s) + V_{\text{landmarks}}(s)$$
  accounting for the **cubic $O(s^3)$ growth of fixed-pitch internal shear diaphragms** ($b = \frac{2 t_r}{P} V_0 > 0$ unless rib count is fixed within certified span limits), and disabling `HollowShellPolicy` on `Route A` submodels that are already parametrically hollow walls.
- **Scene-Wide Ledger & Diagnostic-Driven Discrete Search:**
  - Coexisting submodels, interface connectors, required baseplates, and landmarks within a candidate MUST draw from **one shared inventory ledger** (reserving critical interface/landmark/locked stock before bulk fill).
  - Quantize candidate dimensions to integer studs/plates *before* deduplication, diversify structural hypotheses (footprint, height, roof pitch, shell policy) while preserving hard counts and minimum opening widths, adapt candidates using `topo_brick` shortfall diagnostics, and rank **lexicographically**: `(1) Required Certification Profile -> (2) Hard Semantic Predicates -> (3) Normalized Visual/Chromatic Fidelity -> (4) Useful Scale & Stock Efficiency`.

### `FR-6`: Deterministic + Visual Critique Under a Unified Job Budget
- **Division of Verification Labor:** Enforce exact counts, opening passability, inventory conservation, and lock preservation via **deterministic geometric/ledger checks**; use VLM VQA (`Mode 1: shaded + edges`) for perceptual recognizability, proportions, and unmodeled semantic nuances, and use **unlit flat-albedo rendering over true `.dat` part meshes (`Mode 2`)** for 2D silhouette precision/recall and `visible_pixel_mean_delta_e00`.
- **Unified Bounded Job Budget:** Specify hard per-request caps across **all** work (`max_wall_clock_s`, `max_total_llm_vlm_calls`, `max_kernel_realizations`, `max_refinement_iterations = 3` [1 initial + up to 2 refinements], and explicit `max_route_b_reseeds <= 1`). Classify failures by root cause (`SYNTAX`, `TARGET_GEOMETRY`, `INVENTORY`, `MECHANICS`, `MASK_CAMERA`, `SEMANTICS`, `AESTHETICS`), detect candidate-hash cycles, retain the best valid candidate seen so far, and expose the exact stopping reason.

### `FR-7`: Persistent-ID Transactional Editing & Imported-MPD Policy (`UC5`)
- **Persistent Instance Identity:** Assign stable `instance_id`s surviving parse, export, reparse, and multi-instance submodel reuse (distinguishing submodel *definitions* from placed *instances*).
- **World-Pose Lock Invariant:** Locking a brick or submodel freezes its `part_id`, `color_id`, **world-space pose** (preventing ancestor submodel transforms from moving locked descendants!), and connectivity feasibility against modified neighbours.
- **Optimistic Concurrency & Atomic Commit:** Bind edits to `base_scene_revision`, deduct retained parts accurately without double-counting, realize against the full surrounding scene context, and publish an atomic diff transaction (committing only if `base_scene_revision` is unchanged).
- **Imported Untraced `.mpd` Policy:** Because imported `.mpd` files may lack a valid `ExecutionTrace` (yielding `UNKNOWN` prefix/insertion in `topo_brick`), edits on untraced imports MUST explicitly select either **`FULL_TRACE_RECONSTRUCTION`** (if decomposable) or **`FINAL_STATE_AND_DELTA_EQUILIBRIUM`** (never mislabelling a final-state check as `BUILD_SEQUENCE_VERIFIED`).

### `FR-8`: Honest Terminal Outcomes & Heuristic Shortfall Reporting
- Do NOT promise a certified micro-scale build for arbitrary inputs (e.g., empty inventories, conflicting locked parts, missing connector families).
- Support explicit terminal statuses: `SUCCEEDED`, `CERTIFIED_PARTIAL` (enumerating unmet predicates), `NO_CERTIFIED_RESULT_WITHIN_BUDGET` (search exhaustion), `PROVEN_INFEASIBLE_IN_SCOPE` (stating the exact analytical domain), `UNSUPPORTED_CAPABILITY`, `INVALID_INPUT`, `CANCELLED`, and `FAILED`.
- Label missing-part recommendations honestly as **`heuristic_suggested_additions`** (specifying whether optimized for piece count, mold variety, or none) unless backed by a proven minimal-relaxation certificate.

---

## 3. Certification Profiles & Final Artifact Binding (`NFR-5` Expanded)

Replace blanket "100% certified" claims with **named certification profiles** verified on the **final exported `.mpd` artifact** (after all submodels, colours, and landmarks are placed) with **zero `FAIL` or `UNKNOWN` statuses allowed on mandatory checks for that profile**:

| Certification Profile | Mandatory Verified Evidence | Explicit Non-Claims |
| :--- | :--- | :--- |
| **`CERT_CORE_STATIC_BUILD`** *(Default Delivery Gate)* | 1. Supported catalog parts & legal poses (`GeometryCert == PASS`, `2 LDU` CSG);<br>2. Exact `(part_id, color_id)` conservation against effective ledger (`InventoryCert == PASS`);<br>3. Full-scene 6-DoF equilibrium under **explicitly declared `foundation_policy`** (`StaticMechanicsCert == PASS`; `TABLE_FRICTION_ONLY` default for free-standing/photo builds; baseplate included in BOM or declared external if `CLUTCHED_BASEPLATE`);<br>4. Complete `ExecutionTrace` (`PrefixMechanicsCert == PASS` & `InsertionCert == PASS`);<br>5. Post-export `verify_certificate_independently()` pass + `.mpd` reparse round-trip identity (`parts`, `colors`, `poses`, `hierarchy`, `SHA-256` manifest). | Does **not** establish empirical destructive pull-out calibration on non-stud connectors (`hinges`, `clips`, `pins`, `axles`), arbitrary 6-DoF non-monotone extraction paths, dynamic drop/impact resistance, or functional mechanism motion. |
| **`CERT_IMPORTED_EDIT_STATIC`** *(Untraced Import Edits)* | All checks of `CERT_CORE_STATIC_BUILD` on final state + trace verification of newly added steps, while reporting whole-model historical `PrefixMechanicsCert` / `InsertionCert` honestly as `NOT_EVALUATED_UNTRACED_IMPORT`. | Does **not** claim step-1-to-$N$ build-sequence verification for pre-existing untraced locked structures. |
| **`CERT_EMPIRICAL_STUD_CALIBRATED`** *(Optional Add-On)* | `CERT_CORE_STATIC_BUILD` + `PhysicalValidationCert == PASS` restricted strictly to `STUD_TUBE`-only assemblies within CMU/holdout calibrated bounds. | Inapplicable (`UNKNOWN` / blocked) whenever non-stud load-bearing connectors participate. |

---

## 4. Non-Functional, Licensing & Resource Requirements (`NFR-1` – `NFR-4`)

- **`NFR-1` (Transitive Asset & License Policy):**
  - All `mixer_architect` source code is **`MIT`**.
  - Release builds MUST emit a machine-readable **Transitive Asset & Provenance Manifest** pinning hashes and licenses of all code packages, model backbones, **vision encoders**, segmenters, `trust_remote_code` scripts, catalog archives, and `LDConfig.ldr`.
  - **`STRICT_PERMISSIVE_DEFAULT` Policy:** Permits only `MIT` / `Apache-2.0` / `BSD` transitive code and model weights (`Qwen3-VL` `Apache-2.0`, `BiRefNet` `MIT`, `SAM 2` `Apache-2.0`). Because `TRELLIS.2` (`MIT` top-level) depends transitively on **`facebook/dinov3-vitl16-pretrain-lvd1689m`** (custom Meta DINOv3 license) and `Marigold-IID` uses `Open RAIL++-M`, both MUST reside in **`OPT_IN_EXTENDED_WEIGHTS`** (requiring explicit operator opt-in) unless/until a 100% `MIT`/`Apache-2.0` encoder+backbone stack (e.g., audited `DINOv2` `Apache-2.0` + `Step1X-3D` `Apache-2.0`) is qualified.
  - **Catalog Policy Naming:** Distinguish **`ATTRIBUTION_ONLY_CATALOG`** (`Exclude CC-BY-SA-4.0 Derived Data`, `TIER_A` + `TIER_C`) from **`FULL_COMPILED_CATALOG`** (`Includes CC-BY-SA-4.0 LDCad Shadow Connector Adaptations`), enforcing the chosen policy across input scenes, locked bricks, macros, landmarks, and repairs, and separating package *distribution* obligations (`DATA_LICENSE.md`) from runtime filtering.
- **`NFR-2` (Runtime Capability Matrix & Data Locality):** Publish an explicit feature-parity matrix across **(Tier 1A)** Local Apple Silicon (`MLX` + Metal/MPS; note Metal kernel compilation requires Xcode CLT/Metal toolchain), **(Tier 1B)** Authenticated Remote CUDA Worker, **(Tier 2)** Cloud APIs, and **(Tier 3)** Offline Deterministic `BrickSceneDSL` / Uploaded-Mesh mode (zero implicit downloads; local-only mode MUST NEVER silently fall back to cloud endpoints or log user photos/prompts by default).
- **`NFR-3` (Provisional Stage-Instrumented SLOs — Hypotheses Until Measured on M4 Pro):**
  - Specify workload envelope (`<= 500` target bricks, single active heavy job, separate **cold** vs. **warm** reporting, excluding human preview-approval wait time, ending at final round-trip-verified `.mpd` publication):
    - *Pre-flight inventory audit + `Route A` sanity check:* `< 50 ms` warm (`<= 16` submodels).
    - *`Route A` Architectural Text-to-Brick (warm `Qwen3-VL-8B` MLX, `<= 2` rounds):* provisional target `p50 < 8.0 s`, `p90 < 16.0 s`.
    - *`Route B` Uploaded-Photo (`Extended-3`) on Remote CUDA (`H100`/`L40S` class, 512 grid):* provisional target `p50 < 15.0 s` (including transfer + conditioning + verification).
    - *`Route B` Local Apple Silicon (`apple-silicon-m4-pro` M4 Pro, `trellis-silicon` Metal sparse-conv):* **Experimental async job** (upstream M5/32GB baseline is `~20 s` load + `96–120 s` generation + `22 s` export; local target `p50 < 120 s` warm / `< 160 s` cold to be rebaselined after `DirectFieldAdapter` stage profiling; organic-text adds `+4–10 s` for 2D concept generation).
- **`NFR-4` (Measured Unified-Memory Admission & Residency Control):** Enforce a **32 GB physical-footprint ceiling** (`task_info` `phys_footprint` + Metal + MLX + CPU worker telemetry, not naive RSS sums) on `apple-silicon-m4-pro` via an explicit **Device & Worker Scheduler** (`spawn` multiprocessing, configurable `1–3` `topo_brick` workers with `OMP/MKL/OPENBLAS=1` thread pinning, single concurrent `Route B` reconstruction, and stage-boundary unloading of inactive diffusion/segmentation models).

---

## 5. Revised Falsifiable Evaluation Suite (`MARC-1` – `MARC-5`)

All benchmarks MUST freeze inputs, inventories, model/macro/catalog hashes, seeds, and deadlines *prior to tuning*, and report **every attempted request** (`full_success_rate`, `certified_partial_rate`, `no_result_rate`, `hard_predicate_pass_rate`, `latency_cold/warm`, `peak_phys_footprint_gb`):

1. **`MARC-1` (Final-Artifact Certification & Tamper Rejection):** `0` accepted profile violations across all delivered outputs (`100%` final `.mpd` round-trip + `verify_certificate_independently` match), paired with **`100%` rejection across an adversarial mutation suite** (tampered post-cert `color_id`, shifted ancestor submodel moving a locked brick, omitted `subtrace` step, mismatched `foundation_policy`, and `+1` colour overrun), plus **`>= 85%` full-delivery rate** on supported Tier-V1 architectural tasks.
2. **`MARC-2` (Held-Out Architectural Predicate Fidelity — `Extended-1` & `Extended-2`):** Evaluated on `n = 50` held-out architectural prompts (disjoint from macro-authoring examples) annotated with **independent expert-authored deterministic & visual predicates** under matched compute budgets: report Wilson 95% CIs on both per-predicate and whole-prompt pass rates, requiring **`>= +15 percentage points`** whole-prompt lift from deterministic + VQA refinement over single-pass zero-shot generation and **`>= 80%` (`>= 40 / 50`)** whole-prompt full success.
3. **`MARC-3` (Nested Finite-Inventory Adaptation — `Extended-1`):** Using versioned, strictly nested subsets of official **`790`-piece Set `10698-1`** (`150 ⊂ 400 ⊂ 790` pieces, plus `3` adversarial sparse/monochrome/zero-`1×1` kits), verify `0` `(part_id, color_id)` overruns across all runs, non-decreasing realized volume across `150 -> 400 -> 790` at fixed semantic predicate pass, and honest `NO_CERTIFIED_RESULT` / `CERTIFIED_PARTIAL` reporting on impossible kits.
4. **`MARC-4` (Controlled Material, Silhouette & View-Priority Ablation — `Extended-3`):** Across a stratified `n = 30` single-subject benchmark with **known ground-truth 3D reference meshes, unlit albedo maps, foreground masks, and calibrated camera poses** rendered under directional lighting: measure conditioned-albedo vs. raw-RGB and `ViewPrioritySpec` ON vs. OFF separately (reporting feasible multi-colour bins separately from monochrome ceiling controls), requiring **`>= 0.80` 2D `.dat`-mesh silhouette IoU** (with both precision and recall reported) and statistically significant (`p < 0.01`) front-view `ΔE_00` reduction over raw-lit RGB projection.
5. **`MARC-5` (Clean-Room Portability, Transitive License Audit & Offline Isolation):** Automated CI verification on clean `arm64` macOS and `x86_64` Linux installs confirming: (a) deterministic Tier-3/`Route A` replay succeeds with network disabled and zero model weights present, (b) `STRICT_PERMISSIVE_DEFAULT` loads and executes real local providers with `0` non-`MIT`/`Apache-2.0` transitive checkpoints (`DINOv3` / `Open RAIL` blocked unless `OPT_IN_EXTENDED_WEIGHTS` is explicitly enabled), and (c) `ATTRIBUTION_ONLY_CATALOG` emits `0` `CC-BY-SA-4.0` records across inputs, macros, landmarks, and outputs.
