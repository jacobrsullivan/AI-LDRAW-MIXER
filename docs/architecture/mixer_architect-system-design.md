# System Design Specification: `mixer_architect` (Rev 2 — Post-Assessment Architecture)

**Project:** `AI-LDRAW-MIXER` (`v0.8.1`, `topo_brick` `v5.4.1`)  
**Companion Documents:** [`mixer_architect-technical-requirements.md`](mixer_architect-technical-requirements.md) · [`.kb/architecture/system-design.md`](../../.kb/architecture/system-design.md) · [`.kb/architecture/data-model.md`](../../.kb/architecture/data-model.md) · [`mixer_architect-research.md`](../research/mixer_architect-research.md) · [`mixer_architect-implementation-plan.md`](../plans/archive/mixer_architect-implementation-plan.md) · [`technical-assessment-mixer_architect-20Nov.md`](../assessments/archive/technical-assessment-mixer_architect-20Nov.md)

> **Implementation Status (`v0.8.1`, 2026-11-29):** For the live module layout (`workflows/`, `intent_interpretation.py`, `verification/ldraw_datum_guard.py`, `PersistedArtifactBundleV3_1`, and `topo_brick` `v5.4.1` `topo_brick.api` integration), consult [`.kb/architecture/system-design.md`](../../.kb/architecture/system-design.md) and [`../../src/INDEX.md`](../../src/INDEX.md).

---

## 1. Architectural Overview & End-to-End Lifecycle

`mixer_architect` separates **semantic intent, target conditioning, and resource orchestration** from **deterministic brick mechanics (`topo_brick`)**, wrapping the entire workflow inside an explicit, budget-bounded job lifecycle and a post-export **Final Artifact Verification Gate**:

```mermaid
flowchart TB
    subgraph In["Immutable Job Snapshot"]
        Req["ArchitectRequest\n• Prompt / Image / Mesh  • Scene Rev & Locks\n• Conserved Inventory    • Foundation & Cert Profile\n• License & Network Policy • Unified Job Budget"]
    end

    subgraph Coord["ArchitectJobCoordinator & Admission Control"]
        Cap["0. Capability & Policy Gate\n• KernelCapabilityAdapter (v5.1.0 vs Phase 11)\n• Transitive Model/Catalog License Check\n• DeviceAndWorkerScheduler Admission"]
        M1["1. IntentAndModalityRouter\n• Emits IntentSpec (Hard Predicates vs Preferences)\n• Structure + Capability Route Selection"]

        subgraph Targets["2 & 3. Target Synthesis & Normalization"]
            M2["2. Declarative BrickSceneDSL (Route A)\n• Schema-Bounded JSON AST (Zero Exec Python)\n• Typed AnchorRefs + Integer LDU CSG\n• Pre-Realization Sanity Filter"]
            M3["3. Conditioned Material-Field Pipeline (Route B)\n• (Optional 2D Concept Anchor w/ Prompt Retention)\n• BiRefNet Coverage Matte != Material Opacity\n• MeshConditioningPolicy + CameraRegistration"]
            Norm["TargetBundle Normalizer & Scene Composer\n• Acyclic MPD Def/Instance DAG\n• Explicit Multi-Parent AttachmentInterfaceSpecs"]
        end

        M4["4. Envelope Sizer & Hypothesis Portfolio\n• canonical_envelope_ldu3 + Bottleneck Screen\n• V_req(s) = a s² + b s³ + V_if + V_lm\n• Scene-Wide Ledger Reservation"]

        M5["5. Portfolio Realizer & Post-Realization Checks\n• Extended TopoBrickKernel.realize()\n• Deterministic Semantic Verifier (BFS / Prominence)\n• Lexicographic Candidate Ranking"]

        M6["6. Dual-Mode Render & Bounded Critique\n• Mode 1: Shaded+Edges -> Advisory VLM VQA\n• Mode 2: .dat Unlit Albedo/Mask -> Prec/Recall/ΔE00\n• Root-Cause Failure Router + Cycle Hash Detection"]

        Gate["7. Final Artifact & Round-Trip Gate\n• Finalize Landmarks & Colours -> Export .mpd\n• verify_certificate_independently() + Reparse Diff\n• Atomic Scene-Revision Commit + SHA-256 Manifest"]

        Req --> Cap --> M1
        M1 -->|"Structured"| M2
        M1 -->|"Photo / Organic"| M3
        M1 -->|"Hybrid (Deferred/Gated)"| M2 & M3
        M2 & M3 --> Norm --> M4 --> M5 --> M6
        M6 -.->|"Bounded Retry (within JobBudget)"| M2
        M6 -.->|"Diagnostic Hypothesis Update"| M4
        M6 --> Gate
    end

    Gate ==>|"ArchitectResult (SUCCEEDED | CERTIFIED_PARTIAL |\nNO_CERTIFIED_RESULT | PROVEN_INFEASIBLE_IN_SCOPE)"| Out["AI-LDRAW-MIXER Studio"]
```

---

## 2. Package Structure & First-Class System Contracts

### 2.1 Module Layout
```text
mixer_architect/
├── contracts.py               # Canonical request, intent, target, plan, result & profile schemas
├── coordinator.py             # ArchitectJobCoordinator: state machine, budgets, cycle detection, SSE
├── kernel_adapter.py          # KernelCapabilityAdapter: introspects pinned topo_brick version/APIs
├── identity_and_locks.py      # Persistent instance_ids, world-pose lock checks & revision CAS
├── inventory_ledger.py        # Recursive .mpd/CSV/XML ingestion, LDConfig map & 5-bucket conservation
├── router.py                  # Module 1: structure + capability router & IntentSpec builder
├── dsl/                       # Route A (Tier V1 Core)
│   ├── schema.py              # Non-executable Pydantic JSON AST, canonical LDU units & AnchorRefs
│   ├── macros/                # Versioned, domain-qualified Python macro implementations
│   ├── csg_compiler.py        # Bounded manifold3d compiler + AttachmentInterfaceSpec emitter
│   └── sanity_filter.py       # Syntax, reference, thickness & coarse overlap early rejection
├── perception/                # Route B (Uploaded Mesh = V1 Core; Neural Recon = V1-Experimental)
│   ├── camera_registration.py # Intrinsics/ortho scale, crop & grounding coordinate transform chain
│   ├── segmentation.py        # BiRefNet / SAM 2 foreground coverage_matte (distinct from opacity)
│   ├── field_adapters.py      # Provider-neutral ConditionedMaterialField & DirectFieldAdapter
│   └── mesh_conditioning.py   # Hole/component/thickness repair & max Hausdorff distortion guard
├── planner/
│   ├── envelope_sizer.py      # Lattice-envelope capacity proxy, bottleneck screen & s²/s³ sizer
│   └── portfolio_search.py    # Integer-deduped hypothesis generator & lexicographic ranker
├── verification/
│   ├── semantic_checks.py     # Post-realization deterministic air-BFS, tower-count & roof checks
│   ├── dual_renderer.py       # Presentation (shaded+edges) & Measurement (unlit .dat mesh) views
│   ├── vqa_critic.py          # Advisory VLM VQA + calibrated 2D reprojection evaluator
│   └── final_artifact_gate.py # Post-export independent replay, .mpd round-trip diff & hash manifest
└── runtime/
    ├── scheduler.py           # Unified-memory admission control, spawn workers & thread pinning
    └── provider_registry.py   # Capability-typed providers & transitive license manifest auditor
```

### 2.2 Six Canonical Data Contracts (`contracts.py`)
1. **`ArchitectRequest`:** `schema_version`, `request_id` (idempotency key), `text_prompt`, `image_ref`, `mesh_ref`, `base_scene_revision`, `edit_scope`, `locked_instance_ids`, `inventory_snapshot` (`is_total_stock: bool`, `allow_mold_alias_substitution: bool`), mandatory `foundation_policy` (`TABLE_FRICTION_ONLY` | `CLUTCHED_BASEPLATE` | `FIXED_ANCHOR`), `required_cert_profile`, `catalog_license_policy` (`ATTRIBUTION_ONLY_CATALOG` | `FULL_COMPILED_CATALOG`), `model_license_policy` (`STRICT_PERMISSIVE_DEFAULT` | `OPT_IN_EXTENDED_WEIGHTS`), `locality_policy` (`OFFLINE` | `LOCAL_ONLY` | `ALLOW_REMOTE`), and `JobBudget`.
2. **`IntentSpec`:** Distinguishes **`hard_predicates`** (originating strictly from explicit user prompt spans or locked parameters—e.g., `Predicate(id="P1", kind="TOWER_PROMINENCE_COUNT", eq=1, span="a single tower")`, `required_motion="NONE" | "STATIC_POSE"`) from **`editable_preferences`** (inferred defaults such as courtyard enclosure or roof pitch). Never truncates hard predicates.
3. **`TargetBundle`:** Explicit integer `LDU` coordinate frame (`+Z` up), immutable geometry/material-field handles (`sRGB` linear/perceptual diffuse albedo + separate `material_opacity`), `semantic_region_masks` (mapping voxels/submodels back to `IntentSpec` predicates), **acyclic MPD definition/instance hierarchy**, **separate `AttachmentInterfaceSpec` physical contact graph**, conservative union of `LDUBox` clearance exclusions, `CameraRegistration`, and conditioning confidence/distortion metrics.
4. **`CandidatePlan`:** `target_bundle_sha256`, quantized integer `(nx_studs, ny_studs, nz_plates)` per component, `HollowShellPolicy` (enabled only on solid volumetric targets, never re-hollowing parametric walls), `scene_inventory_allocation` (reserved interface/landmark/baseplate stock + bulk pool), deterministic `seed`, and estimated memory/runtime cost.
5. **`CandidateResult`:** Final `AssemblyState` / compositional `.mpd` graph, `ExecutionTrace`, per-profile `CertStatus` map (`UNKNOWN` treated as blocking failure on required checks), `InventoryLedgerReport` (`5` conserved buckets), deterministic `PredicateCheckResult`s, dual-render `VisualCritiqueScores`, `topo_brick` shortfall diagnostics, and stage-by-stage timings.
6. **`ArchitectResult`:** Explicit terminal status (`SUCCEEDED`, `CERTIFIED_PARTIAL`, `NO_CERTIFIED_RESULT_WITHIN_BUDGET`, `PROVEN_INFEASIBLE_IN_SCOPE`, `UNSUPPORTED_CAPABILITY`, `INVALID_INPUT`, `CANCELLED`, `FAILED`), exported `.mpd` text (omitted cleanly on no-build outcomes), achieved vs. unmet `IntentSpec` predicates, `heuristic_suggested_additions` (with stated objective), and a **cryptographic `ProvenanceManifest`** binding SHA-256 hashes of the exported `.mpd`, re-parsed assembly, `VersionedCertificateArtifact`, inventory snapshot, catalog, `LDConfig.ldr`, and model/macro revisions.

### 2.3 Separating MPD Hierarchy from Physical Connectivity
An LDraw `.mpd` file organizes **reusable submodel definitions and placed instances** (a tree/DAG), whereas physical brick structures form **cyclical contact networks** (a roof resting simultaneously on four walls; a bridge span supported by two piers; an arch locked around a loop). `TargetBundle` models these separately:
- **`MPDSubmodelGraph`:** Acyclic definition-to-instance tree with unique `submodel_instance_id`s for serialization, studio selection, and localized editing.
- **`AttachmentInterfaceSpec` Graph:** Directed/undirected mechanical interface contracts `(source_instance_id, target_instance_id, interface_box_ldu, connector_family, support_role: "BEARING" | "BRIDGING" | "LATERAL_SNOT", suppress_studless_cap: bool)`. For `HYBRID_COMPOSITE` scenes (deferred tier), all components share one `CandidatePlan` ledger and undergo **joint whole-scene `certify()` + insertion verification**—never assuming two independently certified submodels are stable when combined.

---

## 3. Detailed Subsystem Specifications

### 3.1 `Route A`: Non-Executable `BrickSceneDSL`, Canonical Units & Semantic Continuity (`dsl/`)

1. **Canonical Units & Bounded Execution:**
   - All AST dimensions map deterministically to integer LDU: `1 stud = 20 LDU`, `1 plate = 8 LDU`, `1 brick_course = 24 LDU = 3 plates`, and `1 half_stud = 10 LDU` (permitted **only** when `half_stud_policy="JUMPER_ENABLED"`).
   - `dsl/schema.py` validates pure JSON data (`max_submodels = 16`, `max_primitives = 64`, `max_ldu_span = 2000`, `max_csg_facets = 4096`), rejecting NaNs, cycles, or unknown macros before invoking `manifold3d`. Zero LLM-generated Python is ever executed.
   - Each macro in `dsl/macros/` declares a **versioned parameter domain and qualified envelope** tested across boundary thicknesses, narrow piers, roof spans, and cutout-scaling interactions.

2. **Typed `AnchorRef`s & Corrected Worked Example:**
   Instead of raw floating-point mixed-unit boxes (which caused the prior example's `51/3` stud calculation to bury a finial at `340 LDU` below a `51`-plate = `408 LDU` roof), primitives export named **`AnchorPort`s** in exact integer LDU:

   ```json
   {
     "schema_version": "2.0",
     "title": "Castle With Single Watchtower",
     "foundation_policy": "CLUTCHED_BASEPLATE",
     "half_stud_policy": "WHOLE_STUD_ONLY",
     "submodels": [
       {
         "instance_id": "sub_walls_01",
         "definition_name": "courtyard_walls.ldr",
         "origin_ldu": [0, 0, 0],
         "is_pre_hollowed": true,
         "primitives": [
           {"op": "HollowRectWall", "x0_studs": 0, "y0_studs": 0, "nx_studs": 16, "ny_studs": 16, "z0_plates": 0, "height_plates": 15, "wall_studs": 2},
           {"op": "CrenellationRing", "x0_studs": 0, "y0_studs": 0, "nx_studs": 16, "ny_studs": 16, "z0_plates": 15, "merlon_studs": 2, "gap_studs": 2, "height_plates": 3}
         ],
         "cutouts": [
           {"id": "main_gate", "op": "ArchOpening", "x0_studs": 6, "nx_studs": 4, "y0_studs": 0, "ny_studs": 2, "z0_plates": 0, "spring_plates": 9, "crown_plates": 12}
         ],
         "target_srgb": [160, 165, 169],
         "semantic_role": "PERIMETER_PREFERENCE"
       },
       {
         "instance_id": "sub_tower_01",
         "definition_name": "single_watchtower.ldr",
         "anchor_to": {"instance_id": "sub_walls_01", "anchor": "nw_corner_wall_top", "offset_ldu": [0, 0, 0]},
         "is_pre_hollowed": true,
         "primitives": [
           {"op": "HollowCylinder", "id": "shaft", "diameter_studs": 8, "z0_plates": 0, "height_plates": 24, "wall_studs": 2},
           {"op": "ConeRoof", "id": "roof", "diameter_studs": 8, "z0_plates": 24, "height_plates": 12, "target_srgb": [138, 43, 35]}
         ],
         "landmarks": [
           {"role": "FINIAL_SPIRE_CONE", "anchor_to": "roof.apex_center", "clearance_box_ldu": [-20, -20, 0, 20, 20, 48]},
           {"role": "CLIP_FLAG_BANNER", "anchor_to": "roof.apex_top", "clearance_box_ldu": [-20, -20, 0, 40, 20, 64], "preferred_color_id": 4}
         ],
         "semantic_role": "HARD_PREDICATE:P1_SINGLE_TOWER"
       }
     ],
     "interfaces": [
       {"upper": "sub_tower_01", "lower": "sub_walls_01", "family": "STUD_TUBE", "min_mated_studs": 8, "suppress_studless_cap": true}
     ]
   }
   ```
   *(Here `sub_walls_01` wall top is `15 × 8 = 120 LDU`; `sub_tower_01` rises `36 × 8 = 288 LDU` above that anchor, placing `roof.apex_center` unambiguously at `408 LDU` across any valid integer rescale. Curved `ArchOpening` compiles into a conservative stepped union of interior `LDUBox` exclusion slabs so the rectangular clearance corridor stays open without carving away the curved arch shoulders.)*

3. **Pre- vs. Post-Realization Semantic Verification (`verification/semantic_checks.py`):**
   - Pre-realization (`sanity_filter.py`) catches syntax/unit errors, empty CSG components, zero-thickness walls, and missing interface overlaps rapidly.
   - Post-realization (`semantic_checks.py`) audits the **actual realized brick `AssemblyState`**:
     - *Opening Passability:* Flood-fills unoccupied `5×5×6 LDU` air voxels from exterior front to interior courtyard through `main_gate`, verifying a continuous `>= 40 LDU` wide × `>= 72 LDU` tall passage unobstructed by any brick or permanent support pillar.
     - *Tower Cardinality (`P1`):* Extracts connected vertical prominence components rising `>= 4` brick courses (`96 LDU`) above median perimeter elevation, verifying `count == 1` and non-empty roof coverage.

---

### 3.2 Inventory Conservation, Corrected Scaling & Adaptive Portfolio (`planner/`)

1. **Conserved Ledger & Envelope Capacity (`inventory_ledger.py` & `envelope_sizer.py`):**
   - Computes `canonical_envelope_ldu3` consistently across both supplied inventory ($\sum N_{m,c} \sum_{b \in \text{hull}(m)} \text{vol}(b)$) and target occupancy, alongside pre-flight bottleneck checks (maximum stackable height, `> 2`-stud bridging beams, connector family counts, `1×1` residue availability, and per-mold colour stock).
   - **Corrected Shell & Diaphragm Volume Model:** For linear scale $s$, exterior wall thickness $t_w$, internal rib thickness $t_r$, and fixed rib pitch $P$:
     $$V_{\text{req}}(s) \approx t_w A_0 s^2 + \frac{2 t_r}{P} V_0 s^3 + V_{\text{interfaces}}(s) + V_{\text{landmarks}}(s)$$
     capturing the cubic $O(s^3)$ growth of fixed-pitch diaphragms (`is_pre_hollowed=True` submodels in `Route A` evaluate their exact discrete CSG envelope at each integer scale rather than applying `HollowShellPolicy` a second time).

2. **Adaptive Discrete Hypothesis Portfolio (`portfolio_search.py`):**
   - Candidate dimensions are **quantized to integer studs/plates and deduplicated** before execution, preserving hard counts (`1` tower) and minimum opening clearances (`>= 2` studs).
   - Instead of blind uniform scaling (where `1.12 s*` can exceed `100%` of solid inventory), the portfolio explores distinct structural hypotheses: *(H0) Conservative `~70%`-envelope baseline*, *(H1) Taller tower / narrower courtyard*, *(H2) Thinner `1`-stud shell or alternate roof slope*, updating subsequent candidates directly from `topo_brick`'s `InventoryShortfallReport` (e.g., switching roof pitch if `45°` slopes exhaust, or adjusting wall parity by `+1` stud if `1×1` bricks exhaust).
   - **Visibility Policy for Off-Colour Filler:** On hollow structures, courtyard walls, window reveals, arch soffits, and translucent boundaries are marked **exterior-visible** via 3D ambient/portal ray-casting—only `100%` enclosed wall-core/foundation cavities qualify as zero-cost off-colour filler zones.
   - **Lexicographic Candidate Ranking:**
     1. Passes `required_cert_profile` (`0` `FAIL`/`UNKNOWN` on mandatory checks, `0` ledger overruns),
     2. Maximizes fraction of satisfied `IntentSpec.hard_predicates` (`1.0` required for `SUCCEEDED`; `< 1.0` eligible only for `CERTIFIED_PARTIAL`),
     3. Normalized perceptual/geometric quality (crust/silhouette IoU and visible `ΔE_00`),
     4. Useful target scale and mechanical safety margin (deterministic hash tie-break).

---

### 3.3 `Route B`: Material-Field Conditioning & Camera Registration (`perception/`)

1. **Provider-Neutral `ConditionedMaterialField` & `MeshConditioningPolicy`:**
   - Whether driven by an uploaded `.glb`/`.obj` mesh (Tier V1 Core) or an experimental neural reconstructor (`trellis-silicon` pinned to a verified commit / `Step1X-3D`), `field_adapters.py` normalizes outputs into a provider-neutral `ConditionedMaterialField`:
     - Explicit voxel/surface coordinate transform into `+Z`-up LDU, linear-to-sRGB colour conversion, separate **`coverage_matte`** (from `BiRefNet`, never conflated with optical glass!) vs. **`material_opacity`** (mapped to `LDConfig.ldr` `ALPHA` colours only when transparency support and user intent are active), and local prediction confidence.
   - `mesh_conditioning.py` removes disconnected floaters, repairs small topological holes without sealing legitimate tunnels/handles, thickens sub-stud thin appendages (`ears`, `fins`) up to a declared bound, and aborts if repair alters bounding volume or sampled surface Hausdorff distance beyond `max_repair_distortion_ratio` (`0.12`).

2. **End-to-End `CameraRegistration` (`camera_registration.py`):**
   - Stores `{projection_type, focal_px_or_ortho_scale, principal_point, crop_box, norm_matrix_4x4, upright_grounding_matrix_4x4, grounding_confidence}`.
   - Category-aware upright grounding tests candidate stable resting facets against image-vertical gravity cues (preventing a standing quadruped from being rotated onto its flat flank!), exposing a 1-click user axis override when `grounding_confidence < 0.70`, and transforming the camera pose identically so 2D reprojection aligns pixel-for-pixel with the input photograph.

---

### 3.4 Dual-Mode Critique, Final Artifact Gate & Runtime Governance

1. **Dual Offscreen Render Modes (`verification/dual_renderer.py`):**
   - **Mode 1 (Presentation View):** Shaded studio lighting + LDraw conditional edge lines across `4` canonical views for human preview and advisory VLM VQA (`Qwen3-VL`).
   - **Mode 2 (Measurement View):** Unlit flat-albedo + binary silhouette rasterization of **true `.dat` part meshes** (sharing the studio's exact `LDConfig.ldr` table and `LDrawTransforms` basis) under `CameraRegistration`, computing **both** 2D silhouette recall (penalizing missing limbs/spires) and precision (penalizing spill) alongside `visible_pixel_mean_delta_e00`.

2. **Final Artifact & Round-Trip Gate (`verification/final_artifact_gate.py`):**
   - Runs **strictly after** all submodels, colours, and landmarks are finalized:
     1. Calls `TopoBrickKernel.certify()` under the request's mandatory `foundation_policy`,
     2. Exports the final `.mpd` and `VersionedCertificateArtifact`,
     3. Executes standalone `verify_certificate_independently()`,
     4. Re-parses the exported `.mpd` via `flatten_omr_mpd_to_se3`, asserting exact bijection on part IDs, colours, world poses, persistent instance locks, and conserved `5`-bucket inventory counts, and
     5. Seals all SHA-256 digests into `ArchitectResult.provenance_manifest` and commits atomically iff `base_scene_revision` still matches.

3. **Transitive License Auditor & `DeviceAndWorkerScheduler` (`runtime/`):**
   - `provider_registry.py` inspects a pinned `model-provenance-lock.json` covering every transitive weight file:
     - Under **`STRICT_PERMISSIVE_DEFAULT`**, loads `Qwen3-VL` (`Apache-2.0`), `BiRefNet` (`MIT`), `SAM 2` (`Apache-2.0`), and only 3D providers whose full encoder+backbone graph is `MIT`/`Apache-2.0`.
     - `TRELLIS.2` / `trellis-silicon` (which transitively loads Meta's custom-licensed `facebook/dinov3-vitl16-pretrain-lvd1689m` encoder) and `Marigold-IID` (`Open RAIL++-M`) are gated strictly behind **`OPT_IN_EXTENDED_WEIGHTS`**.
   - `scheduler.py` enforces the `32 GB` physical-footprint budget on `apple-silicon-m4-pro` via an admission semaphore (`max_concurrent_reconstructions = 1`), `multiprocessing.get_context("spawn")` CPU workers (`1–3` configurable, `OMP/MKL/OPENBLAS/VECLIB=1`), stage-boundary unloading of inactive vision/concept models, and stage-instrumented cold/warm telemetry ($T_{\text{queue}}, T_{\text{load}}, T_{\text{intent}}, T_{\text{DSL/recon}}, T_{\text{portfolio}}, T_{\text{render}}, T_{\text{critique}}, T_{\text{final\_gate}}$).
