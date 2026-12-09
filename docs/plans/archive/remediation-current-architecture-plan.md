# Architecture Remediation Plan (`Rev 2`, `v0.7.0 -> v0.8.0`, 23 November 2026)

**Target Release:** `v0.8.0` (`Phase Y0` Pre-Change Baseline Freeze + `Phases Y1–Y5` First-Party Execution)  
**Plan Revision:** `Rev 2` (incorporates all architectural findings, caller migrations, bundle `3.1` versioning/replay rules, per-instance rendered-frame semantics, pre-change fixture freeze, and immediate post-restart build flows from the coverage review in [Appendix A](#appendix-a-independent-review-of-remediation-coverage); see [Appendix B](#appendix-b-rev-2-disposition-of-appendix-a-findings))  
**Baseline Commit:** `d6af74c` (`AI-LDRAW-MIXER` `v0.7.0` · vendored `topo_brick` `5.2.1` @ `d3b974f4061991055d35fa5c3f5afaaba966a472`)  
**Source Assessment:** [`../assessment-current-architecture.md`](../../assessments/archive/assessment-22Nov-v070-architecture.md) (*AI-LDRAW-MIXER architecture assessment*, 22 November 2026)  
**Governing Principles:** [`../../.kb/product/first-principles.md`](../../../.kb/product/first-principles.md) & [`../../.kb/architecture/system-design.md`](../../../.kb/architecture/system-design.md)

---

## 1. Executive Summary & Architectural Diagnosis

[`assessment-current-architecture.md`](../../assessments/archive/assessment-22Nov-v070-architecture.md) confirmed that `v0.7.0` (`d6af74c`) verifies the **delivered LDraw document** across export, strict reconstruction, 5-bucket inventory conservation, schema `1.1.1` equilibrium replay, official `.dat` + signed joint-seating checks, and unattended Chromium WebGL framing. Controlled CLI, preflight, and browser probes reproduced **five structural seams** around that core, refined further by the independent coverage review in [Appendix A](#appendix-a-independent-review-of-remediation-coverage):

1. **Unrecognized Prompts Silently Preview & Succeed as Walled Courtyards (`Priority 1`, `§1` & `App. A Y1`):** Both `router.py` and `routes_preflight.py` map `"violin"`, `"desk lamp"`, and `"plane"` to `macro_walled_courtyard` (`compatible=True`, `0` hard predicates); text-only `"owl"` takes `Route B` with no media while still carrying `walled_courtyard` on its initial intent; model-assisted `llm_synthesizer.py` can switch templates after routing; `semantic_checks.py` scores an empty predicate set as `1.0`; and `route_a_workflow.py` emits unqualified `SUCCEEDED`.
2. **Failed Visual Measurements Improve Candidate Rank & Optional Scores Break Callers (`Priority 2`, `§2` & `App. A Y2`):** `portfolio_search.py` seeds `sil_iou, sil_prec, sil_rec = 0.85, 0.85, 0.85` and swallows `render_mesh_measurement_view` exceptions (`+0.002800` rank boost on `"airplane"` when rendering raises `RuntimeError`), while `vqa_critic.py`, `default_pipeline.py`, `route_b_workflow.py`, and `contracts.py` assume non-null floats and conflate source-photo vs. conditioned-mesh measurement provenance.
3. **Reopened Verified Bundles Lose Export, Drop Custom Context & Lack Versioned `3.1` Fidelity Rules (`Priority 3`, `§5`, `§3` & `App. A Y3`):** Opening a verified `.mixer.zip` or loose companion triad clears `certifiedBundleJobId` / `certifiedBundleResultForExport` (hiding `Download verified bundle`), conditionally restores only preset inventories, clears `lockedInstanceIds`, and lacks explicit `PersistedArtifactBundleV3_1` (`3.1`) reader/writer dispatch and replayable vs. recorded target-fidelity semantics.
4. **Shared/Reused `.dat` Promises, Placeholder Objects & Render Timing Conflate Four Clocks (`Priority 4`, `§4` & `App. A Y4`):** `reconcileScene.ts` awaits `Promise.all(updatePromises)` before reporting loaded counts or fitting, while reused pieces skip `addPiece()`, repeated molds share one `PartGeometryLoader` cache promise, failed `.dat` loads produce `isLoadedDatPiece === false`, and loader callbacks precede actual WebGL frame rendering.
5. **Late Baseline Capture, Direct Kernel Coupling & Unedited Post-Restart Submission Traps (`Priority 5`, `§6`, `§3` & `App. A Y5`):** Freezing parity fixtures *after* `Y1–Y4` would bake regressions into the reference; `sessionSyncHelper.ts` returns pre-restart `rev-*` tokens without checking `/state` on an already-synced tab (and returns stale `lastKnownServerRevision` on `409`); and single-authority `workers == 1` must block CLI `--workers > 1` as well as `WEB_CONCURRENCY > 1`.

### Scope & Execution Rules
- **Freeze Baseline Fixtures First (`Phase Y0` at `d6af74c`):** Capture paired `(instance_id, part_id, color_id, world_R, world_t)` + `.dat` coverage/gap golden fixtures **before** modifying any `Y1–Y4` production code.
- **100% First-Party Execution (`0` edits in `vendor/topo_brick/`):** `scripts/sync_upstream_topo_brick.py --check` (`61` files @ `v5.2.1`) remains a blocking gate in every phase.
- **Mechanical & Capability Gates Preserved:** `FinalArtifactGate`, AST-isolated `verify_static_certificate_independently()`, and `FUNCTIONAL_MOTION` (`"biplane with a working winch"` -> `compatible=False` / `UNSUPPORTED_CAPABILITY`) remain strictly fail-closed.

---

## 2. Complete Traceability Matrix (`Rev 2` Amended Gates)

| Finding ID | Source & Appendix Ref | Priority | Root Cause in `d6af74c` | Target Phase | Blocking Exit Gate |
| :--- | :--- | :---: | :--- | :---: | :--- |
| **`ARCH-00`** | `App. A Y5` | **`P0`** | Capturing `v5.2.1` golden parity fixtures after `Y1–Y4` would accept unintended behavioral drift, color swaps, or `MISSING_DAT_LIBRARY` zero-gap non-evidence. | **Phase Y0** | **`Gate Y0`** |
| **`ARCH-01`** | `§1` · Priority 1 · `App. A Y1` | **`P0`** | `router.py` & `routes_preflight.py` default `"violin"`/`"plane"` to `walled_courtyard` (`compatible=True`, `0` predicates); `"owl"` carries courtyard on no-media `Route B`; `llm_synthesizer.py` can diverge from router target; imported edits & promptless meshes need non-noun interpretations. | **Phase Y1** | **`Gate Y1`** |
| **`ARCH-02`** | `§2` · Priority 2 · `App. A Y2` | **`P0`** | `portfolio_search.py` `0.85` fallback boosts failed renders (`+0.002800`); `vqa_critic.py`, `default_pipeline.py`, `route_b_workflow.py`, and benchmarks need `None`-safe optional scores and separate source-photo vs. conditioned-mesh provenance. | **Phase Y2** | **`Gate Y2`** |
| **`ARCH-03A`** | `§5` · Priority 3 · `App. A Y3.1, Y3.3` | **`P1`** | Reopened `.mixer.zip` & loose companions lose `Download verified bundle`, drop custom finite kits & `locked_instance_ids`, lack late-verify race protection across edit/undo, and label plain MPD save `Save`. | **Phase Y3** | **`Gate Y3`** |
| **`ARCH-03B`** | `§3` · Priority 3 · `App. A Y3.1, Y3.2` | **`P1`** | `PersistedArtifactBundleV3` (`extra="forbid"`) requires explicit `3.1` (`COMPLETE_V3_1_BUNDLE`) reader/writer dispatch and exact `LDU` frame/voxel/digest replay rules (`REPLAYABLE_PROCEDURAL_DSL` vs. `RECORDED_MEDIA_CONDITIONED` vs. `NOT_APPLICABLE`). | **Phase Y3** | **`Gate Y3`** |
| **`ARCH-04`** | `§4` · Priority 4 · `App. A Y4` | **`P1`** | `reconcileScene.ts` awaits all promises; reused pieces, shared mold promises (`PartGeometryLoader`), `isLoadedDatPiece === false` failures, `onAfterRender` pixel visibility, manual orbit ownership while loading, and superseded retry timers must be tracked per instance and epoch. | **Phase Y4** | **`Gate Y4`** |
| **`ARCH-05A`** | `§6`, `§3` · Priority 5 · `App. A Y5` | **`P2`** | Direct `topo_brick` imports across 6 modules; oversized modules (`1,466` / `1,411` / `1,087` / `885` LOC); AST import-direction enforcement; non-subtractable catalog population denominators. | **Phase Y5** | **`Gate Y5`** |
| **`ARCH-05B`** | `§6` · Priority 5 · `App. A Y5` | **`P2`** | Synchronized tabs submit pre-restart `rev-*` tokens without checking `/state`, edited tabs return stale `lastKnownServerRevision` on `409`, and CLI/uvicorn multi-worker launches need fail-closed `workers == 1` enforcement. | **Phase Y5** | **`Gate Y5`** |

---

## 3. Target Architecture (`Rev 2`, `v0.8.0`)

```mermaid
flowchart TD
    subgraph Studio["Browser Studio (Build · Settings · Inspect)"]
        DOC["DocumentBar + VerifiedDocumentSlice\n(Open .ldr/.mpd/.mixer.zip or Loose Triad · Full Custom Kit + Lock Restore ·\nSave MPD / Save MPD As · Seq-Guarded Re-Export .mixer.zip)"]
        VP["Instance-Exact ViewportLoadTracker\n(Reused + Shared-Mold + Missing Tracking · SceneManager.onAfterRender Pixel Gate ·\nPreserves User Orbit/Fit During Slow .dat Loads)"]
        INSP["Inspect Provenance & Four-Clock Diagnostics\n(Accepted vs. Executed Interpretation · Replayable vs. Recorded TargetFidelity ·\nPer-Revision Build / Poll / Sync / Asset Clocks)"]
    end

    subgraph Engine["First-Party mixer_architect & Studio Server"]
        INTENT["Unified Interpretation Authority (intent_interpretation.py)\n(Shared by Preflight, Router, Synthesizer, Route B & Imported Edit ·\nPreserves FUNCTIONAL_MOTION Block · Registry-Validated Overrides)"]
        MEAS["Per-Family Visual Observations (visual_measurement.py)\n(Separate 3D Mesh, 2D Target, 2D Source-Photo & VLM Provenance ·\nMEASURED 0.0 vs. UNAVAILABLE None vs. NOT_APPLICABLE)"]
        KB["Explicit KernelBoundaryContract (kernel_adapter.py)\n(Typed Realize/Repair/Snap Gateway · AST Import-Direction Guard ·\nFrozen Pre-Y1 v5.2.1 Paired Instance-Color-Pose Fixtures)"]
        GATE["FinalArtifactGate + Bundle v3.1 (COMPLETE_V3_1_BUNDLE)\n(3.1 Writer + 3.1 / 3.0 / Opt-In 2.0 Reader ·\nRoute A LDU Target Replay + Loose-Triad Server Repack)"]
    end

    DOC <-->|"Verify / Repack v3.1 & v3.0"| GATE
    VP <-->|"Absent-Confirmed CAS Reseed Across Server Restart"| Engine
    INTENT --> KB --> MEAS --> GATE --> INSP
```

---

## 4. Phased Implementation Specification (`Rev 2`)

### Phase Y0 — Pre-Change `v5.2.1` Baseline Fixture Freeze (`ARCH-00`, Execute Before `Y1–Y4`)

- **Files:** `scripts/capture_kernel_contract_fixtures.py` *(new)*, `tests/fixtures/kernel_contract_v521/` *(new)*, `tests/architect/test_y0_baseline_fixture_integrity.py` *(new)*.
- **Capture Against Unmodified `d6af74c` (`topo_brick` `5.2.1`):**
  - Freeze deterministic golden reference bundles across:
    1. **`Route A`:** calibrated `biplane_aircraft` (`OPEN_CATALOG` & `ATTRIBUTION_ONLY_CATALOG`) and `courtyard_single_tower_castle` (`10698-nested-400` finite colored kit),
    2. **`Route B`:** conditioned watertight mesh (`UC1` hollow shell) and deterministic synthetic single-photo `2.5D` sculptural relief (`Extended-3`),
    3. **`CERT_IMPORTED_EDIT_STATIC`:** `FRONTIER_ADDITION`, `SUBMODEL_REPLACEMENT`, and `STRUCTURAL_REPAIR` with locked sibling instances.
  - **Paired Per-Instance Identity (`App. A Y5`):** Each fixture records sorted tuples of `(brick_instance_id, submodel_instance_path, part_id, resolved_color_id, world_R_rounded, world_t_rounded)`, 5-bucket `InventoryLedgerReport`, `execution_operations`, target realization frame `(shift_xy_ldu, ground_plane_z_ldu)`, and **mandatory official `.dat` verification** (`dat_alignment_status == VERIFIED_OFFICIAL_DAT_AND_JOINTS`, `verified_leaf_count == num_parts > 0`, and fixture-specific `max_joint_gap_ldu <= 0.5`; `MISSING_DAT_LIBRARY` fails `Gate Y0` closed so a `0.0` gap without `.dat` files is never accepted as alignment evidence).
  - Also freeze a genuine `bundle_version == "3.0"` `.mixer.zip` and loose companion triad from `d6af74c` under `tests/fixtures/bundles_v30_baseline/` for `Phase Y3` cross-version reader tests.

#### Gate Y0 (Blocking Pre-Implementation Gate)
- `tests/architect/test_y0_baseline_fixture_integrity.py` passes on unmodified `d6af74c` with `LDRAW_DIR` mounted (`100%` `.dat` leaf coverage, paired instance-mold-color-pose hashes locked, and `3.0` archive fixture verified).

---

### Phase Y1 — Unified Interpretation Across Preflight, Synthesis, Generation & Outcome (`Priority 1`, `ARCH-01`, `App. A Y1`)

#### Y1.1 Single Shared `IntentInterpretation` Authority Across Preflight, CLI & Workflows
- **Files:** `src/mixer_architect/intent_interpretation.py` *(new)*, `src/mixer_architect/contracts.py`, `src/mixer_architect/router.py`, `src/mixer_studio_server/routes_preflight.py`, `src/mixer_architect/dsl/llm_synthesizer.py`, `src/mixer_architect/perception/field_adapters.py`, `src/mixer_architect/workflows/imported_edit_workflow.py`.
- Define `IntentInterpretation` on `IntentSpec`, preflight responses, `ArchitectResult`, and `PersistedArtifactBundleV3_1`:
  - `raw_prompt: str` & `canonical_prompt_sha256: str`
  - `match_status: Literal["EXACT_ARCHETYPE_MATCH", "SYNONYM_ARCHETYPE_MATCH", "EXPLICIT_ARCHETYPE_OVERRIDE", "CONDITIONED_MEDIA_INPUT", "ORGANIC_TEXT_REQUIRES_MEDIA", "IMPORTED_SCENE_EDIT", "FUNCTIONAL_MOTION_UNSUPPORTED", "UNSUPPORTED_SUBJECT"]`
  - `evidence_source: Literal["LEXICAL_ARCHETYPE_TABLE", "USER_ARCHETYPE_OVERRIDE", "UPLOADED_MESH", "UPLOADED_PHOTO", "IMPORTED_MPD_ACTION", "NONE"]`
  - `recognized_subject_span: Optional[str]`
  - `accepted_archetype_id: Optional[str]` (the archetype selected by routing or validated `accepted_archetype_override`)
  - `executed_target_id: Optional[str]` (populated **after** DSL synthesis / conditioning with the actual template ID, `"llm_custom_dsl:<ast_hash>"`, `"conditioned_mesh:<sha12>"`, `"photo_relief_2_5d:<sha12>"`, or `"imported_edit:<edit_kind>"` so `llm_synthesizer.py` can never diverge silently from what is recorded!)
  - `edit_action_summary: Optional[str]` (for `CERT_IMPORTED_EDIT_STATIC` action prompts such as `"raise the parapet"` or `"stabilize weak span"`)
  - `checked_requirements: Tuple[str, ...]`
  - `unchecked_modifiers: Tuple[str, ...]`
  - `proposed_alternatives: Tuple[str, ...]`.
- **Validate Explicit Overrides Against `ALL_MACRO_REGISTRY`:**
  - `ArchitectRequest.accepted_archetype_override: Optional[str] = None` (CLI `--archetype <id>`) is validated against `ALL_MACRO_REGISTRY` (`HTTP 422` / `TerminalStatus.INVALID_INPUT` on unknown IDs).
- **Preserve `FUNCTIONAL_MOTION` Capability Rejection (`App. A Y1`):**
  - Requests requiring mechanisms (`"biplane with a working winch"`, `"windmill with spinning blades"`) continue to produce `required_motion == FUNCTIONAL_MOTION` and fail closed (`compatible=False` in `/api/architect/preflight` and `TerminalStatus.UNSUPPORTED_CAPABILITY` in `kernel_adapter.py`), **never** silently downgrading to a static `CERTIFIED_PARTIAL` build unless the caller explicitly passes `accept_static_pose_substitute: bool = True` (which persists `requested_motion="FUNCTIONAL_MOTION"` + `unchecked_modifiers=("functional_motion_substituted_by_static_pose",)` and yields `CERTIFIED_PARTIAL`).

#### Y1.2 Unify `routes_preflight.py`, Text-Only Organic Prompts, Media-Only Requests & Imported Edits
- **Retire `walled_courtyard` Catch-All Everywhere (`router.py` & `routes_preflight.py`):**
  - `walled_courtyard` matches **only** explicit courtyard/enclosure nouns (`"courtyard"`, `"walled yard"`, `"cloister"`, `"bailey"`, `"walled compound"`, `"fortified enclosure"`).
  - Ordinary synonyms (`"plane"`, `"aeroplane"`, `"jet"`, `"ship"`, `"boat"`, `"train"`, `"bridge"`, `"tower"`, `"house"`, `"cabin"`, `"castle"`, `"fortress"`, `"arch"`, `"pyramid"`, `"temple"`, `"pagoda"`, `"rover"`, `"robot"`) map to their canonical archetypes with `match_status="SYNONYM_ARCHETYPE_MATCH"`.
  - **Unrecognized text-only `Route A` (`"violin"`, `"desk lamp"`):** `macro_template_id = None` (`match_status="UNSUPPORTED_SUBJECT"`). `routes_preflight.py` returns `compatible=False`, `subject_category=None`, `proposed_studs_xy=None`, `presets=[]`, and `proposed_alternatives` **without compiling or sizing `walled_courtyard`**; `build` / jobs return `UNSUPPORTED_CAPABILITY` (`infeasibility_domain="UNRECOGNIZED_PROMPT_SUBJECT"`).
  - **Text-only organic subject with no uploaded media (`"owl"`, `"dragon"` with `image_path=None, mesh_path=None, upload_id=None, image_base64=None`):** Sets `macro_template_id = None` (**never** `walled_courtyard`!) and `match_status = "ORGANIC_TEXT_REQUIRES_MEDIA"`, returning `compatible=False` in preflight and `UNSUPPORTED_CAPABILITY` in build with actionable instructions to upload a reference photo or 3D mesh.
  - **Mesh-only / photo-only with empty prompt (`text_prompt=""`):** Sets `match_status = "CONDITIONED_MEDIA_INPUT"`, `evidence_source = "UPLOADED_MESH" | "UPLOADED_PHOTO"`, `macro_template_id = None`, `compatible = True`.
  - **Imported `.mpd` edit (`existing_mpd_text` present):** Sets `match_status = "IMPORTED_SCENE_EDIT"`, `evidence_source = "IMPORTED_MPD_ACTION"`, `edit_action_summary = prompt`, `macro_template_id = None`—never rejecting action verbs (`"extend the east wall"`, `"repair overhang"`) for lacking a standalone object noun.

#### Y1.3 Predicate Families With Malformed Negative Fixtures & Unchecked-Modifier Downgrade
- **Files:** `src/mixer_architect/verification/semantic_checks.py`, `src/mixer_architect/workflows/route_a_workflow.py`.
- Ensure every `Route A` archetype attaches `>= 1` deterministic `SemanticPredicate`, adding dedicated checks **and malformed negative geometry fixtures** for:
  1. `COURTYARD_PERIMETER_ENCLOSURE` (valid closed courtyard vs. negative single straight wall / solid block with no interior court),
  2. `LONGITUDINAL_VEHICLE_ASPECT` (valid elongated rover/locomotive/ship hull vs. negative square `1:1` box),
  3. Existing `BILATERAL_WINGSPAN_ASPECT`, `AFT_TAIL_EMPENNAGE`, `OPENING_PASSABILITY`, `TOWER_PROMINENCE_COUNT`, `ROOF_CLOSURE`, `BRIDGE_DECK_CONTINUITY`, and `MIN_HEIGHT_COURSES`.
- When `Route A` mechanical certification and checked predicates pass, if `unchecked_modifiers` is non-empty (e.g., `"biplane with cabin seats"` where static/non-motion modifiers are unchecked), emit `TerminalStatus.CERTIFIED_PARTIAL` (`stopping_reason` naming the unchecked modifiers) rather than `SUCCEEDED`.

#### Gate Y1 (Blocking Acceptance Criteria)
- Automated test `tests/architect/test_y1_intent_coverage_and_interpretation.py`:
  1. **Parity Across Preflight, Job & CLI:** Asserts identical `IntentInterpretation` across `POST /api/architect/preflight`, `POST /api/architect/jobs`, and `ai-ldraw-mixer build` for: *(a)* known subject (`"biplane"`), *(b)* synonym (`"plane"` -> `biplane_aircraft` carried all the way through export), *(c)* unsupported noun (`"violin"` -> `compatible=False` in preflight with `0` courtyard compilation and `UNSUPPORTED_CAPABILITY` in build), *(d)* text-only organic (`"owl"` with no media -> `macro_template_id is None`, `compatible=False`), *(e)* mesh-only with empty prompt (`CONDITIONED_MEDIA_INPUT`), *(f)* action-verb imported edit (`IMPORTED_SCENE_EDIT`), and *(g)* `"biplane with a working winch"` (`FUNCTIONAL_MOTION` -> `compatible=False` / `UNSUPPORTED_CAPABILITY` preserved; static partial allowed **only** with explicit `accept_static_pose_substitute=True`).
  2. **Override Validation & Executed Target Recording:** Invalid `accepted_archetype_override` fails with `422`/`INVALID_INPUT`; valid override + simulated `llm_synthesizer` custom AST records both `accepted_archetype_id` and distinct `executed_target_id`.
  3. **Negative Fixtures for Every New Predicate Family:** Malformed broken-courtyard and `1:1` squat-box assemblies fail `COURTYARD_PERIMETER_ENCLOSURE` and `LONGITUDINAL_VEHICLE_ASPECT` deterministically.

---

### Phase Y2 — Optional Score Caller Migration & Per-Family Visual Provenance (`Priority 2`, `ARCH-02`, `App. A Y2`)

#### Y2.1 Per-Family Visual Measurement Provenance (`MEASURED` `0.0` vs. `UNAVAILABLE` `None` vs. `NOT_APPLICABLE`)
- **Files:** `src/mixer_architect/verification/visual_measurement.py` *(new)*, `src/mixer_architect/contracts.py`, `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_architect/perception/field_adapters.py`, `src/mixer_architect/workflows/route_b_workflow.py`.
- Replace flat single-source visual fields on `VisualCritiqueScores` with explicit per-family status, source, and nullable values so `Route B` never conflates source-photo metrics with conditioned-mesh metrics:
  - **3D Target Overlap Family:** `mesh_overlap_status: Literal["MEASURED", "UNAVAILABLE", "NOT_APPLICABLE"]`, `mesh_overlap_source: Optional[str]` (`"procedural_csg_5x5x6" | "conditioned_mesh_5x5x6"`), `target_volumetric_iou: Optional[float]`, `exterior_crust_iou: Optional[float]`.
  - **2D Target Reprojection Family:** `target_reprojection_status: Literal["MEASURED", "UNAVAILABLE", "NOT_APPLICABLE"]`, `target_reprojection_source: Optional[str]` (`"mode2_dat_mesh" | "mode2_box_fallback" | "conditioned_mesh_silhouette"`), `target_reprojection_failure_reason: Optional[str]`, `silhouette_iou_2d: Optional[float]`, `silhouette_precision_2d: Optional[float]`, `silhouette_recall_2d: Optional[float]`, `visible_pixel_mean_delta_e00: Optional[float]`.
  - **2D Source-Photo Family (`Route B` photo workflows only; `NOT_APPLICABLE` elsewhere):** `source_photo_status: Literal["MEASURED", "UNAVAILABLE", "NOT_APPLICABLE"] = "NOT_APPLICABLE"`, `source_photo_source: Optional[str] = None` (`"camera_registered_split_view"`), `source_photo_failure_reason: Optional[str] = None`, `source_photo_silhouette_iou_2d: Optional[float] = None`, `source_photo_mean_delta_e00: Optional[float] = None`.
  - **Advisory VLM Family:** `vlm_status: Literal["MEASURED", "NOT_RUN", "UNAVAILABLE", "MALFORMED_RESPONSE"] = "NOT_RUN"`, `vlm_evaluated: bool = False`, `vlm_failure_reason: Optional[str] = None`, `vqa_advisory_score: Optional[float] = None`, `vqa_patch_hint: Optional[str] = None`.
- **Delete `0.85` Defaults:** A genuine disjoint render records `target_reprojection_status="MEASURED"` with `silhouette_iou_2d=0.0` (a real measured zero!), whereas an exception sets `target_reprojection_status="UNAVAILABLE"` and `silhouette_iou_2d=None`.

#### Y2.2 Full Caller Migration (`portfolio_search`, `default_pipeline`, `route_b`, `vqa_critic`, `benchmarks`)
- **Files:** `src/mixer_architect/verification/semantic_checks.py`, `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_architect/default_pipeline.py`, `src/mixer_architect/workflows/route_a_workflow.py`, `src/mixer_architect/workflows/route_b_workflow.py`, `src/mixer_architect/verification/vqa_critic.py`, `benchmarks/run_marc_suite.py`, `benchmarks/run_ablations.py`.
- **Predicate Return Contract:** Keep `evaluate_post_realization_predicates(...)` returning `(results: Tuple[PredicateCheckResult, ...], pass_fraction: Optional[float])` where `pass_fraction` is `None` iff `len(hard_predicates) == 0`, and update **every** caller (`portfolio_search.py`, `default_pipeline.py`, `route_a_workflow.py`, `route_b_workflow.py`, `vqa_critic.py`):
  - On `Route B` (or imported edits) with `0` textual predicates, `predicate_status = "NOT_APPLICABLE"` and `hard_predicate_pass_fraction = None` is valid for `SUCCEEDED`.
  - On `Route A`, `predicates_evaluated_count >= 1` is required (`None` cannot satisfy `Route A` `SUCCEEDED`).
- **Migrate `vqa_critic.py` (`lines 146–180`):**
  - Never call `float(cand.visual_scores.silhouette_iou_2d)`! Parse VLM JSON strictly: if `visual_score` is missing, non-numeric, or malformed JSON, set `vlm_status="MALFORMED_RESPONSE"`, `vlm_evaluated=False`, `vqa_advisory_score=None`, and `vlm_failure_reason` (never copying `silhouette_iou_2d` into `vqa_score`!).
  - In `deterministic_checks_enabled=False` (`Ablation 3`), resolve `ablation_sc = vqa_score if vlm_evaluated and vqa_score is not None else cand.visual_scores.silhouette_iou_2d`; when `ablation_sc is None`, emit `passed=False`, `measured_value=None`, `reason="UNAVAILABLE"`.
- **Total Preorder in `CandidateResult.lexicographic_key()`:**
  1. `cert_ok: int` (`1` iff `cert_profile_passed and inventory_ledger.is_conserved` else `0`) — **strictly first** so mechanical failures always rank below certified candidates regardless of visual coverage!
  2. `pred_rank: Tuple[int, float]` — `(1, round(hard_predicate_pass_fraction, 6))` when predicates exist, `(1, 1.0)` when `predicate_status == "NOT_APPLICABLE"` (media-only/edit), and `(0, 0.0)` if required predicates were unrunnable.
  3. `visual_avail_rank: int` (`1` if `target_reprojection_status == "MEASURED"` or `source_photo_status == "MEASURED"` else `0`).
  4. `geom_score: float` computed safely with `0.0` for any `None` component (`0` `float(None)` calls!).
  5. `useful_volume_ldu3: int`, `safety_margin: float`, `candidate_hash: str`.
- **Benchmark Denominators:** Update `run_marc_suite.py` and `run_ablations.py` so every reported metric family outputs `{source, sample_count, available_denominator, unavailable_count, mean}`.

#### Gate Y2 (Blocking Acceptance Criteria)
- Automated test `tests/architect/test_y2_visual_measurement_availability_and_ranking.py`:
  1. **Paired `"airplane"` `RuntimeError` Probe:** Asserts `target_reprojection_status == "UNAVAILABLE"`, `silhouette_iou_2d is None`, `target_reprojection_failure_reason` contains `"RuntimeError"`, and `failed_cand.lexicographic_key() < measured_cand.lexicographic_key()`.
  2. **Measured Zero vs. Unavailable vs. Inapplicable vs. Malformed VLM:** Exercises all four states through `evaluate_candidate_with_critic` (both normal and `deterministic_checks_enabled=False` ablation mode), `default_pipeline`, `Route B` promptless photo build (`0` textual predicates, distinct `source_photo_*` vs. `conditioned_mesh_*` sources), and `CandidateResult.lexicographic_key()` with `0` `TypeError`s.
  3. **Mechanical Dominance:** Verifies an uncertified candidate (`cert_profile_passed=False`) with `0.98` measured IoU strictly ranks below a certified candidate (`cert_profile_passed=True`) with `UNAVAILABLE` visual measurement or `0.0` measured IoU.

---

### Phase Y3 — Versioned `3.1` Bundle Fidelity, Replay Specification & Race-Safe Re-Export (`Priority 3`, `ARCH-03A`, `ARCH-03B`, `App. A Y3`)

#### Y3.1 Explicit `PersistedArtifactBundleV3_1` (`3.1`) Writer & Multi-Version Reader Dispatch
- **Files:** `src/mixer_architect/contracts.py`, `src/mixer_architect/verification/artifact_delivery.py`, `src/mixer_studio_server/routes_bundle_io.py`.
- Add `VerificationLevel.COMPLETE_V3_1_BUNDLE = "COMPLETE_V3_1_BUNDLE"` alongside `COMPLETE_V3_BUNDLE` (`3.0`), `LEGACY_V2_BUNDLE` (`2.0`, opt-in `--allow-legacy-v2`), and `STANDALONE_MPD_CERT_PAIR` (opt-in `--allow-unbundled-cert`).
- Define **`PersistedArtifactBundleV3_1`** (`bundle_version: Literal["3.1"] = "3.1"`, `extra="forbid"`) written by all `v0.8.0` builds, with explicit per-route schema validation:
  - `intent_interpretation: IntentInterpretation` (**mandatory** on all `3.1` bundles) + `intent_interpretation_sha256: str`.
  - `target_fidelity: TargetFidelityRecord` (**mandatory** on all `3.1` bundles) + `target_fidelity_sha256: str`, validated against `cert_profile` / route:
    - `Route A` builds require `fidelity_mode == "REPLAYABLE_PROCEDURAL_DSL"`.
    - `Route B` builds require `fidelity_mode == "RECORDED_MEDIA_CONDITIONED"`.
    - `CERT_IMPORTED_EDIT_STATIC` repair/frontier edits without a CSG target require `fidelity_mode == "NOT_APPLICABLE"` (or `"REPLAYABLE_PROCEDURAL_DSL"` when a submodel replacement compiled a procedural DSL).
- **Reader & Repack Compatibility:** `verify_persisted_artifact_bundle()` dispatches explicitly on `bundle_version == "3.1"` (`COMPLETE_V3_1_BUNDLE`), `"3.0"` (`COMPLETE_V3_BUNDLE`, preserving absent historical `intent_interpretation` / `target_fidelity` as `None` / `"HISTORICAL_V3_0_NOT_RECORDED"` even after Studio re-exports the `3.0` bundle!), and opt-in `"2.0"`.

#### Y3.2 `TargetFidelityRecord` Units, Frame, Voxel Encoding & Offline Replay Verification (`App. A Y3.2`)
- **Files:** `src/mixer_architect/verification/target_fidelity.py` *(new)*, `src/mixer_architect/dsl/csg_compiler.py`, `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_architect/verification/artifact_delivery.py`.
- Specify exact, unambiguous physical and coordinate fields in `TargetFidelityRecord`:
  - `fidelity_mode: Literal["REPLAYABLE_PROCEDURAL_DSL", "RECORDED_MEDIA_CONDITIONED", "NOT_APPLICABLE"]`
  - `delivered_mpd_sha256: str` (cryptographically binds the fidelity record to the exact delivered `.mpd`—tampering with model association fails verification!)
  - `coordinate_convention`: `{"units": "LDU", "realization_axes": "+X_right_+Y_depth_+Z_up", "ldraw_export_axes": "+X_right_-Y_up_+Z_depth", "voxel_grid_ldu": [5, 5, 6], "origin_shift_xy_ldu": [sx, sy], "ground_plane_z_ldu": gz}`
  - `caller_target_spec`: initial unscaled target bounds in `LDU`, `requested_dims_studs_plates`, `requested_scale_preset`, and `caller_target_sha256`
  - `winning_candidate_transformation`: `transformation_source: Literal["AS_REQUESTED", "USER_ACCEPTED_PRESET", "AUTOMATIC_ENVELOPE_DOWNSCALE", "AUTOMATIC_HOLLOW_SHELL_FALLBACK"]`, `scale_xy`, `scale_z`, `achieved_dims_studs_plates`, `hollow_shell_enabled`, `wall_thickness_studs`, and `transformed_target_sha256` (canonical UTF-8 JSON SHA-256 of rounded `1e-3 LDU` vertices + triangle indices + packed little-endian `occ_5x5x6` bitmask)
  - `replay_recipe_dsl_json: Optional[str]` (populated on `REPLAYABLE_PROCEDURAL_DSL`)
  - `overlap_threshold_policy: Dict[str, float]` & `visual_scores: VisualCritiqueScores`.
- **Independent Replay Check in `verify_persisted_artifact_bundle()`:**
  - When `fidelity_mode == "REPLAYABLE_PROCEDURAL_DSL"`, recompile `replay_recipe_dsl_json` under `(scale_xy, scale_z, origin_shift_xy_ldu, ground_plane_z_ldu)`, verify `transformed_target_sha256` and `delivered_mpd_sha256`, and recompute `5×5×6 LDU` `target_volumetric_iou` against the reconstructed `.mpd` `world_boxes` (`<= 0.005` tolerance), failing closed if the frame, digest, scale/hollow fallback, or `.mpd` association was altered!
  - When `fidelity_mode == "RECORDED_MEDIA_CONDITIONED"`, verify `delivered_mpd_sha256` + `target_fidelity_sha256` and label the UI card in `Inspect` explicitly as **`Recorded at build time (source media not bundled)`**.

#### Y3.3 Loose-Companion Repacking, Full Custom Kit + Lock Restoration & Async Race Guard (`App. A Y3.3`)
- **Files:** `src/mixer_studio_server/routes_bundle_io.py`, `frontend/src/state/verifiedDocumentSlice.ts` *(new)*, `frontend/src/state/useStudioStore.ts`, `frontend/src/components/DocumentBar.tsx`, `tests/e2e/test_x5_airplane_and_everyday_workspace.py`.
- **Full Context Restoration on Open (`DocumentBar.tsx` & `useStudioStore.ts`):**
  - Restore **all** `inventory_input_snapshot` modes—not just `PRESET_SET`, but also custom `DICT`, `REBRICKABLE_CSV`, `BRICKLINK_XML`, and `LDR_MPD` (`raw_payload` / serialized `colored_counts` + `is_total_stock` + `allow_mold_alias_substitution`)—and restore `lockedInstanceIds` from `constraint_context.locked_instance_ids` inside `openModelDocument` so `Verified`, `Inspect`, `computeUiSettingsFingerprint`, and re-export all bind to the **exact same certified context**!
- **Both `.mixer.zip` AND Loose-Companion Repack Paths:**
  - `POST /api/architect/verify-bundle` returns `verified_bundle_components: { bundle_version, mpd_text, cert_json_text, sidecar_json_text, bundle_json_text }` for both `.mixer.zip` and loose companion uploads (`<stem>.mpd` + `.cert.json` + `.sidecar.json` + `.bundle.json`).
  - `POST /api/architect/pack-bundle` accepts `verified_bundle_components` (with the producing `job_id` completely absent!), re-runs `verify_persisted_artifact_bundle()` fail-closed on the server, and streams a deterministic `.mixer.zip`.
- **Late Verification Response & Undo/Redo Race Protection:**
  - Guard `processSelectedFiles` in `DocumentBar.tsx` with a monotonic `openSeqRef` counter: if the user opens another document, edits, or runs `Undo`/`Redo` while `/api/architect/verify-bundle` is in flight, the stale response is discarded cleanly and **never** attaches `verifiedDocumentArtifact` to a newer revision.
  - Store `verifiedDocumentArtifact` in `HistorySnapshot` (`undoStack` / `redoStack`) keyed by exact `(verifiedSceneRevision, verifiedArtifactContextSha256)` so `Edit` immediately revokes `Verified` + `Download verified bundle`, `Undo` back to the exact verified revision restores it, and opening a *different* document clears it permanently.
- **Explicit `Save MPD` Labelling:** Update `DocumentBar.tsx` button text to **`Save MPD`** / **`Save MPD As…`** (or **`Download MPD`** when `showSaveFilePicker` is absent) and update line `514` of `tests/e2e/test_x5_airplane_and_everyday_workspace.py` while keeping all edit-during-save assertions intact.

#### Gate Y3 (Blocking Acceptance Criteria)
- Automated test `tests/e2e/test_y3_verified_bundle_reexport_and_fidelity.py` + `tests/remediation/test_y3_bundle_v31_and_target_replay.py`:
  1. **Multi-Version Bundle Matrix (`3.1`, `3.0`, opt-in `2.0`, and Missing-Evidence `3.1`):** Verifies genuine `3.0` fixture (`COMPLETE_V3_BUNDLE`, preserving absent historical fields after re-export), opt-in `2.0`, complete `3.1` (`COMPLETE_V3_1_BUNDLE`), and rejects `3.1` archives missing `intent_interpretation` or `target_fidelity` across CLI `verify`, Studio open, and `/api/architect/pack-bundle`.
  2. **Target-Fidelity Replay & Tamper Detection:** Tests translated (`shift_xy_ldu != (0,0)`), scaled, and hollow-fallback `Route A` builds (`REPLAYABLE_PROCEDURAL_DSL`), `Route B` (`RECORDED_MEDIA_CONDITIONED` labelled in `Inspect`), and pure `CERT_IMPORTED_EDIT_STATIC` (`NOT_APPLICABLE`); mutating `origin_shift_xy_ldu`, `transformed_target_sha256`, or `delivered_mpd_sha256` fails `verify_persisted_artifact_bundle()` closed.
  3. **Independent Loose-Companion & `.mixer.zip` Browser Journeys (Custom Finite Kit + Locked Edit + Async Race):**
     - Generates a build with a **custom finite CSV inventory** + **locked imported edit**, deletes the server `job-<id>` directory, opens the **4 loose companion files** in a fresh Chromium context, verifies custom kit + `lockedInstanceIds` + `Verified` + `Save MPD` + `Download verified bundle`, re-exports `.mixer.zip`, and passes standalone `ai-ldraw-mixer verify`.
     - Delays `/api/architect/verify-bundle` while opening a second unverified `.mpd`, then edits and clicks `Undo`: proves the delayed old archive never becomes exportable for the second document!

---

### Phase Y4 — Instance-Exact Drawable Accounting, Rendered-Frame Gate & Four-Clock Separation (`Priority 4`, `ARCH-04`, `App. A Y4`)

#### Y4.1 Instance-Exact Reconciliation Accounting & `SceneManager.onAfterRender` Frame Observation
- **Files:** `frontend/src/core-viewer/three/viewportLoadTracker.ts` *(new)*, `frontend/src/core-viewer/three/reconcileScene.ts`, `frontend/src/core-viewer/three/PieceManager.ts`, `frontend/src/core-viewer/three/PartGeometryLoader.ts`, `frontend/src/core-viewer/three/SceneManager.ts`, `frontend/src/components/StudioViewport.tsx`.
- Separate the four distinct viewport lifecycle events identified in `App. A Y4` (**asset fetched**, **promise settled**, **instance drawable**, and **WebGL frame rendered**) per `(sceneRevision, reconcileEpoch)`:
  - `expectedInstances` (`Y`): total visible leaf brick instances in `visibleModel.pieces`.
  - `reusedDrawableInstances`: existing pieces kept in `SceneManager` with `userData.isLoadedDatPiece === true` (already drawable without new `addPiece()` promises!).
  - `newlyDrawableInstances`: newly settled `addPiece()` instances where `!superseded && userData.isLoadedDatPiece === true` (correctly stepping by `+K` when `K` instances share one `PartGeometryLoader` promise!).
  - `drawableInstances` (`X = reusedDrawableInstances + newlyDrawableInstances`).
  - `failedInstances`: settled instances where `!superseded && userData.isLoadedDatPiece === false`, paired with deduplicated sorted `missingPartIds` (distinct failed `.dat` part IDs!).
  - `inFlightInstances` & `inFlightPartIds` (`stalledPartIds` once elapsed `>= 1,500 ms` for the active epoch).
- **Real Rendered-Frame Confirmation (`SceneManager.ts`):**
  - Register an epoch-scoped post-render hook invoked immediately after `this.renderer.render(this.scene, this.camera)` when `drawableInstances >= 1` (and after provisional `fitCameraToModelBounds()` has run when auto-fit is pending for `sceneRevision`). Only **that** rendered WebGL frame sets `firstDrawableFrameMs` and transitions status from `"Loading parts (0 of Y)"` to `"First pieces visible — loaded X of Y"`!
- **Strict Camera Ownership & Superseded-Epoch Timer Isolation:**
  - Track `cameraTouchedDuringEpochRef` (set to `true` on any manual user pointer/wheel orbit **or** explicit **Fit model** click during `reconcileEpoch`). When delayed `.dat` promises later finish, update counts to `Loaded Y of Y` **without** re-fitting or snapping the camera away from the user's chosen pose! If untouched, run the final unclipped `fitCameraToModelBounds()` and record `fitCompletedMs`.
  - Cancel all stall timers and ignore all late `addPiece` / post-render callbacks whenever `isReconcileEpochCurrent(epoch, sceneRevision)` becomes `false` (including during **Retry display** followed by an immediate revision switch).

#### Y4.2 Viewport Status Pill & Four-Clock Diagnostics in `Inspect`
- **Files:** `frontend/src/components/StudioViewport.tsx`, `frontend/src/StudioApp.tsx`, `frontend/src/components/StudioStatusBanner.tsx`.
- Display a concise status pill beside the viewport controls (`"Loading parts"` -> `"First pieces visible"` -> `"Loaded X of Y"`) alongside active **Fit model**, **Retry display**, and **Save MPD** buttons.
- Expose a revision-bound **Scene & Clock Diagnostics** card in `Inspect` showing `jobId`, `sceneRevision`, `authoritativeServerRevision`, `firstDrawableFrameMs`, `fitCompletedMs`, `elapsedAssetLoadMs`, `drawableInstances / expectedInstances` (`reused` + `newlyLoaded`), `failedInstances`, distinct `missingPartIds`, `stalledPartIds`, and independent states for the 4 clocks (`workerBuildClock`, `jobStatusPollClock`, `sessionSyncClock`, `viewportAssetClock`).

#### Gate Y4 (Blocking Acceptance Criteria)
- Automated Playwright WebGL E2E test `tests/e2e/test_y4_progressive_framing_and_stalled_dat_clocks.py` + Vitest unit suite:
  1. **Partly Reused Scene + Shared Delayed Mold (`2×`) + Unavailable `404` Mold (`1×`):**
     - Starts from an already-loaded scene sharing `R` reused bricks, loads a new `Y`-piece scene containing `R` reused bricks, **two** instances of a mold held behind an explicit test gate (`3039.dat`), and **one** unavailable `404` mold (`999999z.dat`, `isLoadedDatPiece === false`).
     - While `3039.dat` is held: asserts `drawableInstances == Y - 3`, `failedInstances == 1`, `missingPartIds == ["999999z.dat"]`, `"First pieces visible"` status active, **and** verifies real non-background brick pixels on the WebGL canvas screenshot *before* releasing the `3039.dat` gate.
     - Separately measures unheld localhost `firstDrawableFrameMs < 1000 ms` performance.
  2. **Camera Ownership While Loading:** User orbits / clicks **Fit model** while `3039.dat` is held -> releases `3039.dat` -> asserts `drawableInstances == Y - 1` (`2` shared instances added!) and camera position remains bit-exact at the user's pose (`0` post-load camera hijack!).
  3. **Mid-Retry Revision Switch & Four-Clock Separation:** Triggers **Retry display**, immediately switches to a new `.mpd` revision before old timers/fetches resolve, and verifies `0` stale status mutations; separately verifies distinct recovery actions for `.dat` `404`, job poll `503`, `/sync` delay, and `WALL_CLOCK_TIMEOUT`.

---

### Phase Y5 — Explicit Kernel Contract, AST Import-Direction Guard & Restart Recovery (`Priority 5`, `ARCH-05A`, `ARCH-05B`, `App. A Y5`)

#### Y5.1 Explicit `KernelBoundaryContract`, Parity Verification Against `Gate Y0` Fixtures & Population Counts
- **Files:** `src/mixer_architect/kernel_adapter.py`, `src/mixer_studio_server/routes_preflight.py`, `src/mixer_studio_server/ws_session.py`, `tests/architect/test_y5_kernel_contract_and_restart_recovery.py` *(new)*.
- Route first-party `topo_brick` realization, repair, warm equilibrium, and port-snap operations through typed methods on `KernelCapabilityAdapter` (`kernel_adapter.py`), and expose `get_catalog_population_summary(catalog_license_policy)` reporting separate, non-subtracted denominators (`combined_catalog_ids`, `canonical_system_molds`, `active_buildable_molds`, `valid_sculptural_molds`, `dat_quarantined_molds_total`, `usable_active_buildable_molds`).
- Verify that all `Route A`, `Route B`, and `CERT_IMPORTED_EDIT_STATIC` runs match the **pre-`Y1` `Gate Y0` `tests/fixtures/kernel_contract_v521/` snapshots** on paired `(brick_instance_id, part_id, color_id, world_R, world_t)`, 5-bucket ledgers, execution traces, target frames, and `100%` `.dat` coverage / joint-gap tolerances.

#### Y5.2 Module Decomposition & AST Import-Direction Enforcement (`App. A Y5`)
- Complete the four targeted extractions so each file stays within its responsibility and LOC ceiling:
  1. `src/mixer_architect/planner/portfolio_search.py <= 950` LOC (`visual_measurement.py`, `target_fidelity.py`, `planner/landmark_seating.py`),
  2. `src/mixer_architect/verification/final_artifact_gate.py <= 950` LOC (`verification/imported_edit_verifier.py`),
  3. `frontend/src/state/useStudioStore.ts <= 800` LOC (`state/verifiedDocumentSlice.ts`, `core-viewer/three/viewportLoadTracker.ts`),
  4. `frontend/src/panels/GenerativeArchitectPanel.tsx <= 650` LOC (`panels/JobMonitorController.ts`, `components/IntentInterpretationCard.tsx`).
- **AST Import-Direction Gate:** Enforce via `ast.parse` in `test_y5_kernel_contract_and_restart_recovery.py` that:
  - `verification/final_artifact_gate.py`, `verification/imported_edit_verifier.py`, and `verification/ldraw_datum_guard.py` **never** import from `planner.*`, `dsl.llm_synthesizer`, `workflows.*`, or planner-side `kernel_adapter` realization helpers.
  - First-party workflow, planner, and server modules outside `kernel_adapter.py` and `scene_reconstructor.py` **never** import `topo_brick.kernel.*` or `topo_brick.evaluation.*` internals directly.

#### Y5.3 Absent-Confirmed Restart Resynchronization (Unedited & Edited Tabs) & CLI/Uvicorn Single-Authority Guard
- **Files:** `frontend/src/api/sessionSyncHelper.ts`, `frontend/src/StudioApp.tsx`, `src/mixer_studio_server/ws_session.py`, `src/mixer_studio_server/app.py`, `src/mixer_architect/cli.py`.
- **Fix Both Post-Restart Submission Paths (`App. A Y5`):**
  1. **Already-Synchronized Tab Clicking Build Immediately After Restart (Zero Intervening Edits):**
     - In `resolveSubmissionSceneRevision()` (`sessionSyncHelper.ts`), when `!sceneRevision.startsWith('rev-local-')` and `lastKnownServerRevision != 'EXPECT_SCENE_ABSENT'`, perform a fast bounded `GET /api/session/{sceneId}/state` probe (`<= 2 ms` on localhost) before submitting `/api/architect/jobs`:
       - If `stJson.exists === true && stJson.scene_revision === lastKnownServerRevision`: proceed with `baseSceneRevision = lastKnownServerRevision`.
       - If `stJson.exists === false` (server restarted and in-memory `SceneRevisionStore` is empty!): re-seed the tab's current `mpdText` via `POST /api/session/{sceneId}/sync` with **`expected_base_revision: "EXPECT_SCENE_ABSENT"`** (atomic absent-scene CAS!). On `200`, update `syncServerSceneRevision` and submit **exactly one** build job with the re-seeded revision.
       - If `stJson.exists === true && stJson.scene_revision !== lastKnownServerRevision` (a genuine competing revision exists!): **do not overwrite**—return a structured `STALE_REVISION_CONFLICT` state so the user reconciles or keeps their copy.
  2. **Edited Tab After Restart (`sync` `409` Handling):**
     - Remove `sessionSyncHelper.ts:161`'s blind fallback to `editedState.lastKnownServerRevision` on `409`! Inspect the `409` response body (`detail.current_scene_revision`):
       - Iff `detail.current_scene_revision === "SCENE_NOT_FOUND"` (confirmed absent on restarted server), retry `POST /api/session/{sceneId}/sync` once with `expected_base_revision: "EXPECT_SCENE_ABSENT"`; if a competing writer beat it (`409` with a real `rev-*`), stop and surface the conflict cleanly without submitting a doomed build.
- **Single-Authority Guard Across All Launch Commands:**
  - Enforce `workers == 1` in `ai-ldraw-mixer serve` (rejecting `--workers > 1` CLI flag / env vars) **and** inside `create_studio_server_app()` (inspecting `WEB_CONCURRENCY`, `UVICORN_WORKERS`, and `sys.argv` for `--workers N` where `N > 1` so direct `python -m uvicorn mixer_studio_server.app:create_studio_server_app --factory --workers 2` also fails closed at startup with an explicit single-authority error!).

#### Gate Y5 (Blocking Acceptance Criteria)
- Automated test `tests/architect/test_y5_kernel_contract_and_restart_recovery.py` + Playwright live-restart E2E:
  1. **Pre-`Y1` Golden Fixture Parity & AST Import-Direction Check:** Verifies paired `(instance_id, part_id, color_id, world_R, world_t)` + `100%` `.dat` coverage parity against `Gate Y0` fixtures, LOC caps across all 4 decomposed files, and zero forbidden AST imports.
  2. **Live Restart Journey A (Immediate Build With Zero Intervening Edits):** Open Studio -> generate build `job_1` -> kill & restart `uvicorn` on the same port -> **immediately click Build with zero edits** -> assert `/state` confirms absence, `/sync` re-seeds with `EXPECT_SCENE_ABSENT`, **exactly `1`** new `POST /api/architect/jobs` request is sent (`SUCCEEDED`), and prior disk-persisted `GET /api/architect/jobs/{job_1}` remains recoverable!
  3. **Live Restart Journey B (Local Edits Retained + Competing-Revision Stop):** Edit scene locally while server restarts -> click Build -> assert local edits are preserved and re-seeded via `EXPECT_SCENE_ABSENT`; separately seed a competing `rev-other` on the restarted server and assert Studio stops cleanly on conflict rather than overwriting.
  4. **Multi-Worker Launch Rejection:** Subprocess tests verify `ai-ldraw-mixer serve --workers 2`, `WEB_CONCURRENCY=2`, and `uvicorn ... --workers 2` all exit non-zero with an explicit single-authority message.

---

## 5. First-Principles Alignment Check ([`.kb/product/first-principles.md`](../../../.kb/product/first-principles.md))

| First Principle | How `Rev 2` (`Phases Y0–Y5`) Obeys & Strengthens It |
| :--- | :--- |
| **1. Physical truth is fail-closed, never advisory** | Mechanical `1.1.1` certificates, `FUNCTIONAL_MOTION` capability blocks, `.dat`/joint-seating checks, and `cert_ok`-first ranking remain strictly authoritative (`Y0`, `Y1`, `Y2`, `Y5`). |
| **2. Finite brick kits are hard conservation laws** | Custom CSV/XML/JSON finite kits and `locked_instance_ids` survive `.mixer.zip` and loose-companion reopen/repack with server-side `verify_persisted_artifact_bundle()` enforcement (`Y3`). |
| **3. Capability & evidence honesty over demo theatrics** | Preflight, CLI, and Studio share one `IntentInterpretation` (`"violin"` and media-less `"owl"` never preview or build courtyards), failed renders report `UNAVAILABLE` (`None`) with separate photo vs. mesh provenance, and `Route B` fidelity is labelled recorded vs. `Route A` replayable (`Y1`, `Y2`, `Y3`). |
| **4. AI proposes; deterministic geometry & physics dispose** | Both `accepted_archetype_id` and post-synthesis `executed_target_id` are recorded; `Route A` `3.1` bundles deterministically replay `5×5×6 LDU` target CSG overlap (`Y1`, `Y3`). |
| **5. Permissive, local-first, and license-transparent** | Offline `3.1`/`3.0` bundle verification, loose-companion repacking without server job state, and isolated wheelhouse closure work 100% locally (`Y3`, `Y5`). |

---

## 6. Execution Sequence, Full Regression Gate & Documentation Update Manifest

### Mandatory Execution Order (`Rev 2`)
1. **`Phase Y0` (`Gate Y0`)** — Freeze paired `(instance_id, part_id, color_id, world_R, world_t)` + `.dat`-verified `v5.2.1` golden fixtures and `3.0` bundle fixtures on unmodified `d6af74c` **before any `Y1–Y4` code edits**.
2. **`Phase Y1` (`Gate Y1`)** — Unified `IntentInterpretation` across preflight, router, synthesizer, `Route B`, and imported edits + new predicate negative fixtures.
3. **`Phase Y2` (`Gate Y2`)** — Per-family `VisualCritiqueScores`, full optional-score caller migration (`vqa_critic`, `default_pipeline`, `route_b`, ablations), and monotone ranking.
4. **`Phase Y3` (`Gate Y3`)** — `PersistedArtifactBundleV3_1` (`3.1` + `3.0` + opt-in `2.0`), `Route A` `LDU` target replay, full custom-kit/lock restore, and race-safe `.mixer.zip` & loose-companion re-export.
5. **`Phase Y4` (`Gate Y4`)** — Instance-exact `viewportLoadTracker.ts`, `SceneManager.onAfterRender` pixel confirmation, orbit ownership while loading, and 4-clock `Inspect` diagnostics.
6. **`Phase Y5` (`Gate Y5`)** — `KernelBoundaryContract` + AST import-direction gate, 4-module decomposition, single-authority CLI/uvicorn guard, live restart E2E (unedited + edited + competing), and full `v0.8.0` qualification.

### Release-Wide Qualification Commands (`v0.8.0`)
```bash
.venv/bin/python3 scripts/sync_upstream_topo_brick.py --check
.venv/bin/ruff check src tests benchmarks scripts
npm --prefix frontend run build && npm --prefix frontend test
.venv/bin/python3 scripts/verify_wheel_closure.py
OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_marc_suite.py --require-neural-providers
OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_ablations.py
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```

### Mandatory Documentation & `.kb/` Updates in the Same Change (`Rule 4` of `.kb/README.md`)
- Update `.kb/architecture/system-design.md`, `.kb/architecture/data-model.md` (documenting `PersistedArtifactBundleV3_1`), `.kb/architecture/engineering-best-practices.md`, `.kb/operations/sre-best-practices.md`, `.kb/product/ux-overview.md`, and `.kb/INDEX.md` (`last-verified` + `verified-against`).
- Record `.kb/investigations/YYYY-MM-DD-v080-intent-fidelity-and-document-continuity.md` with reproducible commands and results for `Gates Y0–Y5`.
- Update `README.md`, `docs/INDEX.md`, `src/INDEX.md`, `frontend/INDEX.md`, `scripts/INDEX.md`, and `tests/INDEX.md`.

---

## Appendix A. Independent review of remediation coverage

**Reviewed 22 November 2026 against Mixer 0.7.0 at `d6af74c`.** All five priorities in the architecture assessment have a named phase and an acceptance gate. The plan preserves delivered-MPD verification, addresses the reproduced ranking error and adds the missing fresh-session export test. Three decisions should precede implementation: how all entry points agree on the subject, how existing callers consume absent evidence, and what a reopened bundle can establish about target fidelity. The findings below assess the proposed design. Y1–Y5 are pending acceptance criteria. [Source assessment](../../assessments/archive/assessment-22Nov-v070-architecture.md)

### Y1. Use one interpretation for preview, generation and outcome

**Preflight can still promise the wrong build.** The phase names the router, CLI and generation workflows, but Studio preflight independently selects and compiles a DSL before returning its estimate. I called the current preflight handler with offline requests. Both “violin” and “plane” returned `compatible=True`, a courtyard and zero hard predicates. “Owl” took the organic text route with no uploaded media and also carried the courtyard template in its initial intent. Model-assisted DSL synthesis can then select a different template from the router. Recording only the initial match could misidentify the geometry actually built. [Preflight](../../../src/mixer_studio_server/routes_preflight.py) · [DSL synthesis](../../../src/mixer_architect/dsl/llm_synthesizer.py) · [Organic and media routes](../../../src/mixer_architect/perception/field_adapters.py)

**Extend Gate Y1.** Check preflight, job submission and CLI against the same cases. “Violin” should produce alternatives without compiling or estimating a courtyard. “Plane” should carry the same aircraft interpretation through export. Cover a text-only organic subject, a mesh-only request with no prompt, and an imported edit whose instruction is an action rather than an object name. Give each an accurate interpretation and evidence source. Validate explicit overrides against the registry and persist both the accepted choice and the executed target. Add a negative geometry fixture for each new predicate family. For motion, preserve the capability decision: “biplane with a working winch” already returns `FUNCTIONAL_MOTION` and incompatible in preflight. Returning a static partial for a required mechanism should require an explicit static interpretation. [Request and predicate contracts](../../../src/mixer_architect/contracts.py) · [Capability gate](../../../src/mixer_architect/kernel_adapter.py)

### Y2. Migrate every reader of optional scores

The proposed availability bit fixes the reproduced ordering for equally certified candidates with equal predicate coverage. The change also alters a shared return contract. The portfolio, baseline pipeline and Route B currently unpack two predicate results. The portfolio rounds and compares the fraction, the ranking key converts it to a float, and the VQA critic converts silhouette IoU to a float even in its advisory fallback path. A valid photo build with zero textual predicates, or a build with both image measurement and VLM score unavailable, must survive all of these callers. Route B currently exposes some source-photo metrics alongside precision and recall measured against the conditioned mesh. A single source label would misattribute those observations. [Portfolio](../../../src/mixer_architect/planner/portfolio_search.py) · [Baseline pipeline](../../../src/mixer_architect/default_pipeline.py) · [VQA critic](../../../src/mixer_architect/verification/vqa_critic.py) · [Route B measurements](../../../src/mixer_architect/perception/field_adapters.py)

**Extend Gate Y2.** Exercise measured zero, unavailable, inapplicable and a malformed VLM reply through production ranking and the ablation path. Verify that a mechanical failure still ranks below a certified candidate, even with better visual coverage. Report the source, sample count and available denominator for each metric family in benchmark output. A disconnected photo reference or missing score must never become a measured zero, a successful VLM observation or an exception from `float(None)`. [Candidate ranking](../../../src/mixer_architect/contracts.py) · [Visual measurement implementations](../../../src/mixer_architect/verification/dual_renderer.py)

### Y3. Specify the bundle version, the fidelity claim and the identity of the reopened document

1. **Version the reader and writer together.** The diagram promises bundle 3.1. Y1 describes optional additions to 3.0, and Gate Y3 accepts the existing `COMPLETE_V3_BUNDLE` label. The current reader dispatches on exact version strings and the 3.0 model forbids extra fields. Specify a 3.1 writer and explicit reader branch, including which records are required per route. Test a genuine 3.0 fixture, opt-in 2.0, a complete 3.1 archive, and a 3.1 archive missing required evidence. Cover CLI verify, Studio open and repack. Keep absent historical measurements identifiable after re-export. [Persisted models and version dispatch](../../../src/mixer_architect/verification/artifact_delivery.py) · [Studio bundle endpoints](../../../src/mixer_studio_server/routes_bundle_io.py)
2. **Define what can be replayed.** A digest and a reported IoU identify a claim. Independent recomputation requires a reference field or a reproducible recipe and its inputs. Specify units, axes, origin, voxel resolution and digest encoding. Distinguish the caller’s target, the selected candidate’s transformed target, a requested transformation and an automatic fallback. Bind the record to the delivered model and give imported edits without a geometric target an inapplicable outcome. Test a translated target and a scaled or hollow fallback on the winning candidate. Change the frame, digest or model association and require a discrepancy wherever replay or integrity checking is claimed. Where only recorded measurements are available, label them as such in Inspect. [Target compilation and shifting](../../../src/mixer_architect/dsl/csg_compiler.py) · [Candidate realization](../../../src/mixer_architect/planner/portfolio_search.py) · [Bundle verification](../../../src/mixer_architect/verification/artifact_delivery.py)
3. **Test ZIP and loose companions independently.** The retained-ZIP path can pass the proposed gate without ever exercising component repacking. Open a loose MPD, certificate, sidecar and manifest in a fresh tab, re-export with the original job unavailable and verify the exact recovered model and context. Use a custom finite inventory and a locked edit. The current open handler restores a finite preset conditionally and the store clears lock IDs on open. Check that the badge, Inspect and export refer to the same certified context. Exercise a delayed verification response after the user has opened a different document, then edit and undo. The old archive must never become exportable for a different revision. Update the existing Save-label assertion while retaining its save-during-edit checks. [Open handler](../../../frontend/src/components/DocumentBar.tsx) · [Document and undo state](../../../frontend/src/state/useStudioStore.ts) · [Existing browser journey](../../../tests/e2e/test_x5_airplane_and_everyday_workspace.py)

### Y4. Count drawable instances and observe a rendered frame

`addPiece()` can resolve with a placeholder or a superseded object. Existing drawable instances need no add promise, and several instances of one mold share a geometry promise. These cases make “promise settled”, “asset fetched”, “brick drawable” and “frame rendered” distinct events. In particular, `X == Y - 1` only holds when the delayed asset affects exactly one instance. Measuring the first frame from a loader callback can report success before any geometry appears within the camera bounds. [Piece creation](../../../frontend/src/core-viewer/three/PieceManager.ts) · [Shared geometry cache](../../../frontend/src/core-viewer/three/PartGeometryLoader.ts) · [Reconciliation](../../../frontend/src/core-viewer/three/reconcileScene.ts) · [Render loop](../../../frontend/src/core-viewer/three/SceneManager.ts)

**Extend Gate Y4.** Start with a partly reused scene, delay a mold used twice, and include an unavailable part that produces no drawable geometry. Assert per-instance counts and distinct missing asset IDs. Keep the delayed response held until a frame containing real brick pixels has been observed. Measure the one-second performance target separately from that ordering assertion. Orbit or manually fit while loading, then release the asset and verify camera ownership. Switch revisions during a retry and require the old epoch’s callbacks and timers to leave the current status untouched.

### Y5. Freeze the baseline early and test restart without an intervening edit

Capture the current 5.2.1 fixtures **before Y1–Y4**. Freezing them during Y5 would accept unintended changes from the earlier phases as the reference. Pair instance identity, mold, colour and world pose in each snapshot so a colour swap cannot pass through an unchanged multiset. Record DAT coverage and measured gaps with fixture-specific tolerances. A zero gap with missing DAT geometry supplies no alignment evidence. Keep the independent verifier outside the planner adapter and make the gate check import direction as well as file sizes. [Delivered DAT checks](../../../src/mixer_architect/verification/ldraw_datum_guard.py) · [Independent gate](../../../src/mixer_architect/verification/final_artifact_gate.py) · [Vendor lock](../../../vendor/UPSTREAM_LOCK.json)

The proposed restart journey edits the document before the next build. An already synchronized tab takes a different path: the submission helper can immediately return a pre-restart server token without making a sync request. On the edited path it currently treats a sync HTTP 409 as successful resolution with the old token. **Add a second journey that clicks Build immediately after restart.** Confirm absence before reseeding, use an absent-scene compare-and-swap, and stop or reconcile on a genuine competing revision. Check exactly one submitted build, retained local edits and recoverable prior job results. Exercise the single-authority guard through each supported launch command, including a multi-worker launch whose worker count is supplied on the command line. [Submission helper](../../../frontend/src/api/sessionSyncHelper.ts) · [Scene state and sync endpoints](../../../src/mixer_studio_server/ws_session.py) · [Job recovery](../../../src/mixer_architect/coordinator.py)

**Review evidence.** The preflight observations above were local handler calls against the stated baseline. The vendor-lock check verified all 61 pinned files. The remaining findings come from inspecting the proposed gates and their current callers. The architecture assessment records the separate CLI, browser and ranking experiments that motivated the plan.

---

## Appendix B. `Rev 2` Disposition of Appendix A Findings

| Appendix A Item | `Rev 2` Plan Disposition | Amended Sections & Blocking Gates |
| :--- | :--- | :--- |
| **`Y1` — Unified preflight/build/CLI interpretation, media-less `"owl"`, mesh-only, action-verb edit, registry-validated overrides (`accepted` + `executed`), negative predicate fixtures, and preserved `FUNCTIONAL_MOTION` block** | Added shared `intent_interpretation.py` called by `routes_preflight.py`, `router.py`, `llm_synthesizer.py`, `field_adapters.py`, and `imported_edit_workflow.py`; `"violin"` and media-less `"owl"` return `compatible=False` without compiling a courtyard; persisted both `accepted_archetype_id` and post-synthesis `executed_target_id`; preserved `FUNCTIONAL_MOTION` incompatibility (`accept_static_pose_substitute` required for static partial); added negative fixtures for every new predicate family. | §2 `ARCH-01`, §4 `Y1.1–Y1.3`, **`Gate Y1`** |
| **`Y2` — Migrate all optional-score readers (`portfolio`, `default_pipeline`, `route_b`, `vqa_critic`, ablations), separate source-photo vs. conditioned-mesh provenance, `MEASURED 0.0` vs. `UNAVAILABLE` vs. `NOT_APPLICABLE`, malformed VLM, and mechanical dominance** | Split `VisualCritiqueScores` into 4 explicit families (`3D mesh`, `2D target`, `2D source-photo`, `VLM`); migrated `vqa_critic.py` (`0` `float(None)` calls, `MALFORMED_RESPONSE` state) and `Route B` promptless `0`-predicate handling; verified `cert_ok`-first dominance and per-family `{source, sample_count, available_denominator}` benchmark reporting. | §2 `ARCH-02`, §4 `Y2.1–Y2.2`, **`Gate Y2`** |
| **`Y3.1` — Explicit `3.1` writer & multi-version (`3.1`, `3.0`, opt-in `2.0`) reader dispatch** | Added `PersistedArtifactBundleV3_1` (`bundle_version = "3.1"`, `COMPLETE_V3_1_BUNDLE`, `extra="forbid"`) with route-specific required records while keeping `3.0` (`COMPLETE_V3_BUNDLE`, preserving absent historical fields across re-export) and opt-in `2.0` intact. | §4 `Y3.1`, **`Gate Y3`** |
| **`Y3.2` — Replayable `LDU` target recipe vs. recorded media measurements & tamper detection** | Specified `LDU` realization/export axes, `shift_xy_ldu`, `ground_plane_z_ldu`, `5×5×6 LDU` voxel digest, caller vs. winning-candidate transformations (`AS_REQUESTED` vs. `AUTOMATIC_ENVELOPE_DOWNSCALE` / `AUTOMATIC_HOLLOW_SHELL_FALLBACK`), `delivered_mpd_sha256` binding, `Route A` CSG replay check, `Route B` `"Recorded at build time"` UI label, and `NOT_APPLICABLE` on pure imported edits. | §4 `Y3.2`, **`Gate Y3`** |
| **`Y3.3` — Loose-companion repack, custom finite kit + `locked_instance_ids` restore, delayed-verify + edit/undo race, and `test_x5` `Save MPD` label** | Added independent loose-companion open -> server `/api/architect/pack-bundle` (with `job_id` deleted) -> CLI `verify` journey using custom CSV finite stock + locked edit; restored full `inventory_input_snapshot` and `locked_instance_ids` on open; guarded async verify with `openSeqRef` + snapshot-bound undo; updated `test_x5` `Save MPD` check. | §4 `Y3.3`, **`Gate Y3`** |
| **`Y4` — Instance-exact reused + shared-mold + failed-part accounting, `SceneManager.onAfterRender` pixel confirmation, orbit ownership, and mid-retry epoch cancellation** | Tracked `reusedDrawableInstances`, `newlyDrawableInstances` (`+2` on shared `2×` mold), `failedInstances`, and unique `missingPartIds`; gated `"First pieces visible"` on actual `onAfterRender` frame + canvas brick-pixel check before releasing held mold; separated `< 1.0 s` perf check; preserved user orbit/Fit across late loads; cancelled superseded retry timers. | §4 `Y4.1–Y4.2`, **`Gate Y4`** |
| **`Y5` — Pre-`Y1` `Phase Y0` fixture freeze (paired instance-mold-color-pose + `100%` `.dat` coverage), AST import-direction gate, unedited immediate post-restart Build + `409` handling, and CLI `--workers` guard** | Added mandatory pre-implementation **`Phase Y0` (`Gate Y0`)** freezing paired per-instance snapshots with `VERIFIED_OFFICIAL_DAT_AND_JOINTS` required; added AST import-direction test; added `/state` absence check + `EXPECT_SCENE_ABSENT` CAS reseed for both unedited and edited post-restart tabs (stopping on competing revisions); enforced `workers == 1` across `cli.py` and `uvicorn --workers`. | §4 `Phase Y0`, §4 `Y5.1–Y5.3`, §6 Order, **`Gate Y0` & `Gate Y5`** |
