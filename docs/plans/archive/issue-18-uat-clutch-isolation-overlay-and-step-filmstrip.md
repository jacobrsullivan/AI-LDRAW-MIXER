# Implementation Plan (`Rev 2`) — Issue #18: UAT Image Capture — Detached-Component Highlight Overlay (`#18a`) & Construction Filmstrip Check (`#18b`)

- **Document ID:** `issue-18-uat-clutch-isolation-overlay-and-step-filmstrip` (`Rev 2` — splits pure-Python `#18a` overlay from `#18b` filmstrip, resolves the `0`-`0 STEP` generated-`.mpd` export gap via leaf-prefix slicing, registers `clutch_overlay_renderer.py` in `Gate Y5` `verifier_files`, closes the `0.5–1.0 LDU` trigger blind band, and fixes async reconciliation/auto-fit synchronization per [Appendix A](#appendix-a--independent-assessment-2026-12-13); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))
- **GitHub Issue:** [#18 — UAT Image Capture: Detached-component highlight overlay & 0 STEP assembly filmstrip check](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/issues/18)
- **Labels:** `enhancement`, `backlog`
- **Date:** 2026-12-13
- **Status:** **EXECUTED & VERIFIED (2026-12-13 — `Rev 2` — Split Into Independent Track `#18a` [Ship First, Zero Dependencies] & Track `#18b` [After `#17`])**
- **Baseline Audited:** `ai-ldraw-mixer` `v0.8.1` (`main @ 38dc3e6`) + table-excluded clutch verifier in [`ldraw_datum_guard.py`](../../../src/mixer_architect/verification/ldraw_datum_guard.py) + [`port_manifold.py`](../../../vendor/topo_brick/interface/port_manifold.py) (`AssemblyState.to_ldraw_mpd()`) + `0 STEP` viewer slicing in [`mpdParser.ts`](../../../frontend/src/ldraw-mpd/mpdParser.ts) (`mpdDocumentToViewerModel`)
- **Companion Plans:** [`issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md`](issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md) · [`issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md`](issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md) · [`issue-19-uat-expressiveness-telemetry-and-vlm-critique.md`](issue-19-uat-expressiveness-telemetry-and-vlm-critique.md)

---

## 1. Problem Diagnosis & Split-Track Readiness (`Rev 2`)

Independent code inspection ([Appendix A](#appendix-a--independent-assessment-2026-12-13)) confirms that Issue `#18` comprises **two deliverables with fundamentally different dependencies and blast radii**, which `Rev 2` splits into **Track `#18a` (Ship First)** and **Track `#18b`**:

1. **Track `#18a` (Immediate High-Value Deliverable — Zero Browser or `#17` Dependency): Visual Fault Localization for Touching-but-Unclutched & Gapped Parts + UAT Python Clutch/`.dat` Gate:**
   - **Motivating failure (`0 LDU` touching unclutched parts):** In the 11 December UAT airplane (`94` parts, clutch components `91 + 1 + 1 + 1`), all three detached bricks touched the main assembly at **`0 LDU` distance** without sharing a mated stud/tube port. Neither a normal shaded screenshot nor `#17`'s 2D silhouette-mask pixel-island detector separates `0 LDU`-touching parts visually — **only** a 3D clutch-graph-driven ghosted-grey + magenta/cyan overlay makes touching-but-unclutched bricks immediately visible to an engineer or reviewer!
   - **Missing UAT trigger & `0.5–1.0 LDU` blind band (`App. A A.3.5`, `A.4.2`):** Currently, `UAT/uat_harness/` never invokes `compute_mechanical_clutch_components()` or `verify_delivered_mpd_dat_and_joints()` on delivered/saved `.mpd`s, and `capture_failure_evidence()` ([`runner.py`](../../../UAT/uat_harness/runner.py) `line 613`) holds only `(page, service_log_reader)`, not the active `.mpd`. Moreover, triggering the overlay only at `max_joint_gap_ldu > 1.0` left a **`0.5 < gap <= 1.0 LDU` blind band** where `verify_delivered_mpd_dat_and_joints()` fails (`passed == False` at `> 0.5 LDU`) without producing an overlay. `#18a` triggers strictly on `not dat_report.passed or dat_report.clutch_component_count > 1` (plus failure-time active-`.mpd` retrieval).

2. **Track `#18b` (Diagnostic Construction Filmstrip & Prefix Verification — Resolving the `0`-`0 STEP` Flat-Export Reality, `App. A A.3.1–A.3.3`):**
   - **Why generated models currently have `totalBuildSteps == 1`:** `AssemblyState.to_ldraw_mpd()` ([`port_manifold.py`](../../../vendor/topo_brick/interface/port_manifold.py) `lines 1159–1183`) writes Type-1 part placements in recorded `ExecutionTrace` placement order with **zero `0 STEP` markers** (`0` `0 STEP` lines in `route_a_biplane_open.json` and the 11 December `airplane.mpd`). Only hand-authored multi-step fixtures (`twin_turret_keep.mpd`, `COURTYARD_KEEP_CALIBRATED_MPD`), compositional submodel exports, and edited/repaired multi-step `.mpd`s carry `0 STEP` delimiters (`parsedDoc.totalBuildSteps > 1`).
   - **Architectural Decision (`Phase F-pre`, `App. A A.3.2`):** Emitting `0 STEP` lines into delivered generated `.mpd` files would mutate every golden `mpd_sha256` / bundle digest and belongs to a separate user-facing instruction-manual feature. Therefore, **`Rev 2` adopts the zero-blast-radius dual-slicing contract**:
     1. *Explicit `0 STEP` documents (`parsedDoc.totalBuildSteps > 1`, imported/hand-authored/edited multi-step `.mpd`s):* Step `currentBuildStep` across `0 .. parsedDoc.totalBuildSteps - 1` and verify **no author-written or edited `0 STEP` prefix floats unsupported in mid-air** (where `CERT_IMPORTED_EDIT_STATIC` / raw `.mpd` Open has *not* run full constructive `prefix_mechanics` certification!).
     2. *Single-step generated documents (`parsedDoc.totalBuildSteps == 1`):* Slice the live Three.js `PieceManager` directly by **leaf-placement prefix index (`0 .. k_j` out of `N` leaves)** via `window.__MIXER_CAPTURE_CONSTRUCTION_FILMSTRIP__` without altering delivered `.mpd` bytes — producing a real `4`–`8`-panel bottom-up assembly filmstrip on `airplane.generate-bundle-reopen` and verifying that **the browser's rendered leaf order matches the certified `execution_operations` bottom-up trace order (`0` visual mid-air floating frames)** (`App. A A.3.3`, `A.4.5`)!

---

## 2. Target Architecture & Non-Negotiable Guardrails (`Rev 2`)

```mermaid
flowchart TD
    subgraph Track_18a ["Track #18a (Ship First — Pure Python + Optional Studio Live Overlay)"]
      F0A["Phase F0a: Freeze 91+1+1+1 Touching-Unclutched Fixture + xfail(strict=True) Overlay Tests"]
      F1["Phase F1: clutch_overlay_renderer.py (Registered in Gate Y5 verifier_files, Triggered on not dat_report.passed)"]
      F3A["Phase F3a: UAT MPD Clutch/.dat Gate + Active-MPD Registry / Window Read Hook in capture_failure_evidence()"]
      F0A --> F1 --> F3A
    end

    subgraph Track_18b ["Track #18b (After #17 — Browser Filmstrip & Imported/Display-Order Prefix Gate)"]
      FPRE["Phase F-pre: Dual Slicing Law (0-STEP Keyframes When totalBuildSteps > 1, Leaf-Prefix Order When == 1)"]
      F2["Phase F2: Async onAfterRender + Auto-Fit-Suppressed Filmstrip Capture & Prefix Verifier"]
      F3B["Phase F3b: UAT Filmstrip Artifact Manifest + verify_evidence.py Qualification"]
      FPRE --> F2 --> F3B
    end

    F3A --> F2
```

### Guardrails & `Gate Y5` Enforcement Updates

- **Explicit Registration in `Gate Y5` `verifier_files` (`App. A A.3.4`):** Add `src_root / "mixer_architect/verification/clutch_overlay_renderer.py"` directly to the `verifier_files` set in [`tests/architect/test_y5_kernel_contract_and_restart_recovery.py`](../../../tests/architect/test_y5_kernel_contract_and_restart_recovery.py) (`lines 340–344`) in the **same commit** that creates `clutch_overlay_renderer.py`, guaranteeing the AST guard actively blocks any `mixer_architect.planner`, `workflows`, `llm_synthesizer`, `kernel_adapter`, or `topo_brick.kernel`/`evaluation` import!
- **Zero `ast.Assert` in `UAT/uat_harness/` & CI-Safe `xfail(strict=True)` (`App. A A.3.10`):** All UAT harness checks use [`AssertionRecorder`](../../../UAT/uat_harness/assertions.py) (`recorder.check_eq` / `recorder.check_true`), and any pre-implementation `Phase F0` red test carries `@pytest.mark.xfail(strict=True)` until its phase implementation lands.

---

## 3. Track `#18a` Specifications — Clutch & `.dat`-Gap Isolation Overlay (`Ship First`)

### Phase F0a — Canonical Touching-but-Unclutched & Multi-Fault Fixtures

- **Tracked Fixtures & Unit Tests (`tests/remediation/test_issue18_clutch_overlay_and_step_filmstrip.py`):**
  1. **Primary Motivating Fixture (`tests/fixtures/airplane_v081_touching_unclutched_94/airplane_touching_unclutched_94.mpd`, `App. A A.3.6`):** Freeze the real 11 December `94`-part (`91 + 1 + 1 + 1`, `0 LDU`-touching unclutched) airplane `.mpd` (shared with [`issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md`](issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md)). Assert `render_clutch_isolation_overlay_png()` ghosts the `91`-part primary component (`C_0`) and highlights and labels **all three `0 LDU`-touching detached bricks** (`C_1`, `C_2`, `C_3`) in distinct high-contrast colors!
  2. **Legacy Mixed-Fault Fixture ([`airplane_tabletop_87.mpd`](../../../tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd)):** Assert the overlay highlights and labels all three detached elements (`3957b` at `85.4 LDU` gap, `85984` floating `16.0 LDU` clear, and the second touching-unclutched `85984`).
  3. **Sub-`1.0 LDU` Blind-Band Regression (`0.75 LDU` Joint Gap):** Synthetic 2-brick `.mpd` with a `0.75 LDU` vertical seating gap (`> 0.5 LDU` `verify_delivered_mpd_dat_and_joints()` threshold, `<= 1.0 LDU`) -> must trigger `should_emit_clutch_isolation_overlay() == True` (`0` blind band!).

---

### Phase F1 — `src/mixer_architect/verification/clutch_overlay_renderer.py`

- **Exact Trigger Law (`should_emit_clutch_isolation_overlay(dat_report)` — Zero Blind Band, `App. A A.3.5`):**
  - Returns `True` whenever:
    1. `not dat_report.passed`, **or**
    2. `dat_report.clutch_component_count > 1`, **or**
    3. any reason code in `dat_report.reasons` starts with `DAT_DISCONNECTED_CLUTCH_COMPONENTS`, `DAT_EXCESSIVE_JOINT_GAP`, or `DAT_MESH_ALIGNMENT_EXCEEDED`.
- **3-Panel Software Rasterizer (`render_clutch_isolation_overlay_png` — `1920 × 680`, `FRONT` + `TOP_PLANFORM` + `FRONT_ISO_3_4`, built on `_rasterize_triangles_ortho()` / perspective helpers in [`dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py)):**
  1. **Ghosted Primary Component (`C_0`):** Desaturated slate-grey (`RGB = (148, 163, 184)`, `alpha = 0.22` over `#0f172a`, `#475569` edges) so interior or `0 LDU` flush-touching detached bricks stand out cleanly through the translucent shell.
  2. **Opaque High-Contrast Detached & Gap-Fault Components:** **Vivid Magenta (`#ec4899`)** for `C_1`, **Electric Cyan (`#06b6d4`)** for `C_2`, **Amber Gold (`#f59e0b`)** for `C_3+`, and **Coral Red (`#f43f5e`)** highlight + halo for `.dat` gap/alignment offenders (`> 0.5 LDU` joint gap or `> 4.5 LDU` `.dat` alignment offset).
  3. **Non-Overlapping Margin Callout Pills:** Leader lines from projected 3D part centroids to stacked margin labels showing `[Ck] <brick_instance_id> · <part_id> · (<x>, <y>, <z>) LDU · <reason/gap>`, plus a header banner summarizing `components`, `max_joint_gap_ldu`, and `reasons`.
- **Optional Live Browser Overlay (`StudioOverlays.ts`):** Extend [`frontend/src/overlays/StudioOverlays.ts`](../../../frontend/src/overlays/StudioOverlays.ts) with `diagnosticHighlightByInstanceId?: Record<string, string>` and ghosting mode for interactive browser debugging.

---

### Phase F3a — UAT `.mpd` Gate & Active-Document Failure Hook (`App. A A.3.8`, `A.4.2`)

- **How `AttemptExecutionContext` Obtains the Active `.mpd` (`runner.py` & `StudioViewport.tsx`):**
  1. **Read-only browser hook:** Expose `window.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__ = () => ({ mpdText, documentFilename, sceneRevision, documentEpoch, totalBuildSteps: parsedDoc.totalBuildSteps })` in [`StudioApp.tsx`](../../../frontend/src/StudioApp.tsx) / [`StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx).
  2. **Context fallback registry:** Add `ctx_exec.record_active_mpd(mpd_text, source_label)` on `AttemptExecutionContext` ([`UAT/uat_harness/runner.py`](../../../UAT/uat_harness/runner.py)), updated automatically whenever `assert_mpd_mechanical_clutch_and_dat_integrity()` runs on a generated, opened, or saved `.mpd`.
  3. **Automatic emission on both gate failure and `capture_failure_evidence()`:**
     - Inside `assert_mpd_mechanical_clutch_and_dat_integrity()` (shared with `#17` `Phase C0.5`), if `should_emit_clutch_isolation_overlay(dat_report)` is `True`, immediately write `clutch_isolation_overlay_<label>.png`, call `stamp_png_provenance()` + `ctx_exec.register_artifact(role="clutch_isolation_overlay", ...)`, and fail the `AssertionRecorder` check with the artifact path cited in the failure message!
     - Inside `capture_failure_evidence()` (`runner.py:613`), query `window.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__()` (falling back to `self._latest_mpd_text`) and emit `98_failure_clutch_isolation_overlay.png` whenever `should_emit_clutch_isolation_overlay(dat_report)` holds.
- **Gate F1 (`Track #18a` Exit Gate):** `Gate Y5` (with `clutch_overlay_renderer.py` in `verifier_files`), `airplane_touching_unclutched_94.mpd` (`3/3` touching bricks highlighted & labelled), `airplane_tabletop_87.mpd`, and the `0.75 LDU` blind-band test pass `100%` under `python` and `python -O`.

---

## 4. Track `#18b` Specifications — Dual-Mode Construction Filmstrip & Prefix Verification (`After #17`)

### Phase F-pre & Phase F2 — Dual Slicing Contract & Async `onAfterRender` Synchronization

- **Files:**
  - `frontend/src/core-viewer/three/stepFilmstripCapture.ts` + `window.__MIXER_CAPTURE_CONSTRUCTION_FILMSTRIP__` in [`StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx)
  - `UAT/uat_harness/step_filmstrip.py`
- **Dual Slicing Modes (`App. A A.3.1–A.3.3`, `A.4.4–A.4.5`):**
  1. **Mode `EXPLICIT_0_STEP` (when `parsedDoc.totalBuildSteps > 1` — imported, hand-authored, compositional, or edited multi-step `.mpd`s):**
     - Keyframes over `0 .. S - 1` (`S = parsedDoc.totalBuildSteps`): all steps when `S <= 12`, else quartiles `{0, 25%, 50%, 75%, 100%}` **union** any step `s` flagged by Python `scan_mpd_step_prefix_ungrounded(mpd_text)`.
     - **Verification objective:** Catch author-written or edited intermediate `0 STEP` layers that leave an ungrounded component floating in mid-air (`midair_ungrounded_component_count == 0` in 3D prefix clutch components and `0` elevated detached 2D silhouette-mask islands above the ground baseline in `FRONT`). *(Explicitly documented: "has a grounded brick" checks topological support continuity, not full rigid-body tipping equilibrium on uncertified raw `.mpd` imports.)*
  2. **Mode `LEAF_PLACEMENT_PREFIX` (when `parsedDoc.totalBuildSteps == 1` — flat generated `.mpd`s where kernel `prefix_mechanics` already certified mechanical equilibrium):**
     - Slice `PieceManager` visibility directly over leaf-placement prefixes `k_j ∈ {ceil(0.25*N), ceil(0.50*N), ceil(0.75*N), N}` (`pieceRoot.visible = (leafOrderIdx < k_j)`) **without modifying delivered `.mpd` bytes**!
     - **Verification objective (`App. A A.4.5`):** Verify that **the browser's parsed and rendered leaf order matches the certified `execution_operations` trace order** (`1:1` `(part_id, color_id, world_pose)` sequence parity) and renders `0` floating mid-air silhouette-mask islands at every quartile prefix!
- **Async Reconciliation & Auto-Fit Suppression (`App. A A.3.9`):**
  - Never assume synchronous React reconciliation on `setCurrentBuildStep(s_j)`:
    - In `LEAF_PLACEMENT_PREFIX` mode, toggle `pieceRoot.visible` directly on already-loaded `.dat` meshes inside `WebGLRenderTarget` (`0` React state churn, `0` auto-fit triggers!).
    - In `EXPLICIT_0_STEP` mode, set `filmstripCaptureSuppressAutoFitRef.current = true` (preventing `StudioViewport.tsx:544` from refitting the camera while `!tracker.cameraTouchedByUser`), await `ViewportEpochDiagnostics.statusPhase === 'LOADED_COMPLETE'` confirmed via the `onAfterRender` post-render hook for the step's epoch, capture against the locked `100%`-model bounding-box frustum, and restore `currentBuildStep = parsedDoc.totalBuildSteps - 1` and `filmstripCaptureSuppressAutoFitRef.current = false` in `finally`.

### Phase F3b & F4 — UAT Manifest & Cross-Browser Qualification (`Track #18b`)

- Record `step_filmstrip_diagnostics` (`slicing_mode: "EXPLICIT_0_STEP" | "LEAF_PLACEMENT_PREFIX"`, `total_build_steps`, `total_leaves`, `keyframes_checked`, `trace_display_order_matched`, `midair_floating_keyframes`) in `AttemptExecutionContext.finalize()` (`runner.py`), stamp PNG provenance via `stamp_png_provenance()` + `register_artifact(role="step_construction_filmstrip", ...)`, and verify in `verify_evidence.py` across Chromium and Firefox (`airplane.generate-bundle-reopen` via `LEAF_PLACEMENT_PREFIX`; `editing.submodel-cow-lock-undo-collision-step` and seeded mid-air `0 STEP` fault control via `EXPLICIT_0_STEP`).

---

## Appendix A — Independent Assessment (2026-12-13)

- **Reviewer:** Claude (Fable 5.2), requested by Jacob. **Tree read:** `main @ 38dc3e6` local Apple Silicon working copy.
- **Method:** Read the cited verifier, exporter, frontend and UAT harness source and the vendored kernel export path; counted `0 STEP` lines in generated and golden models; reconstructed two airplane models to see what the overlay would have to show. No project file other than this appendix was changed.

### A.1 Verdict

**This plan is two deliverables of very different readiness.** Phase F1 (the isolation overlay) is the most valuable item across all four backlog plans and can start now. Phase F2 (the filmstrip) is blocked: generated models contain no `0 STEP` lines, so there is nothing to step through. Recommended: ship F1 first and on its own, and hold F2 until the owner decides how build steps should exist at all.

### A.2 Claims that checked out

| Claim | Evidence |
| :--- | :--- |
| `compute_mechanical_clutch_components()` and the `.dat` report give counts and IDs only | [`ldraw_datum_guard.py`](../../../src/mixer_architect/verification/ldraw_datum_guard.py) lines `87–161`. |
| The viewer slices by `globalStepIndex <= currentBuildStep` | [`StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx) lines `129` and `750`. |
| `capture_failure_evidence()` is the right hook for failure-time capture | [`runner.py`](../../../UAT/uat_harness/runner.py) line `613`. |
| The Python renderer can ghost and highlight | `_rasterize_triangles_ortho()` in [`dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py) already takes per-triangle colour and alpha. |
| A live Studio overlay is feasible | [`StudioOverlays.ts`](../../../frontend/src/overlays/StudioOverlays.ts) already saves and restores per-material opacity and colour. |

### A.3 Findings, most important first

1. **Generated models have exactly one build step.** `AssemblyState.to_ldraw_mpd()` ([`port_manifold.py`](../../../vendor/topo_brick/interface/port_manifold.py) lines `1159–1183`) writes part lines in recorded order and no `0 STEP`. I counted zero `0 STEP` lines in the 11 December generated `airplane.mpd` and in both `kernel_contract_v541` biplane fixtures. For those, `totalBuildSteps` is `1` and the keyframe law in F2 selects a single frame: the finished model. `airplane.generate-bundle-reopen`, the first scenario named in F3, would produce a one-panel filmstrip. Only hand-authored fixtures (`twin_turret_keep.mpd`, two markers), compositional exports and the edit and repair paths carry steps.
2. **Making steps exist is a product decision with a wide blast radius.** There are two routes, and the plan needs to pick one.
    - *Emit `0 STEP` in delivered files.* This changes delivered bytes, so every `mpd_sha256` in golden fixtures and bundles changes, and the strict grammar, round-trip verifier and tamper benchmark all need review. The frontend parser also rejects an instance tag left dangling before a step marker. It is the right answer if step-by-step instructions are a user feature, and it deserves its own plan and version bump.
    - *Slice by part order for UAT only.* Part-line order already equals the recorded placement order. A capture hook that takes explicit leaf-count prefixes needs no change to delivered files. This is enough for a diagnostic filmstrip.
3. **The kernel already certifies what F2's 3D check re-derives.** `prefix_mechanics` is a mandatory certificate in [`final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py) (lines `349–372`), and `canonicalize_monotone_assembly_and_trace()` builds a prefix-stable bottom-up trace. On a certified build, a mid-air prefix component should be impossible, so the check is expected to pass every time. "Has a grounded brick" is also weaker than the kernel's equilibrium test: a grounded prefix that would topple passes F2. The check has real value in two places only: imported or hand-edited files with author-written steps, and proving that the order the browser shows equals the order that was certified. The plan should say so and aim the check there.
4. **The Y5 import guard does not cover the new module.** The guardrail says `verification/*` must never import the planner. The test enforces that for three named files only ([`test_y5_kernel_contract_and_restart_recovery.py`](../../../tests/architect/test_y5_kernel_contract_and_restart_recovery.py) lines `340–344`). `clutch_overlay_renderer.py` would be unguarded unless it is added to `verifier_files` in the same change.
5. **The overlay trigger leaves a blind band.** The overlay fires at `max_joint_gap_ldu > 1.0`, while the gate fails at `> 0.5`. A gap between `0.5` and `1.0 LDU` fails verification and produces no picture. Trigger on the report's own `passed` flag and reason codes.
6. **The motivating case is "touching but unclutched", and the reproducer should reflect it.** In the Issue `#15` airplane all three detached bricks sit `0 LDU` from the body. That is exactly where an overlay earns its keep, since nothing else makes those parts visible. The F0 fixture describes a part offset by a visible gap plus a floating antenna. Use the real model as well: it is only in git-ignored `UAT/runs/` today and should be frozen under `tests/fixtures/`. The legacy 87-part file is a second ready-made case, with one touching slope, one slope floating `16 LDU` clear, and the antenna (the manifest records `85.4 LDU` of daylight, so the `gap=40.0 LDU` label in F1 is illustrative, not this fixture's value).
7. **F1 depends on nothing in the Issue `#17` plan.** It is Python-only, renders from the `.mpd`, and needs no browser. The dependency arrow in [`INDEX.md`](INDEX.md) ("extends `#17`'s views") applies to F2 only.
8. **The failure hook has no model to analyse.** `capture_failure_evidence()` holds a page and a log reader, not the scene's `.mpd`. F3 says the overlay fires "whenever an active scene `.mpd` exhibits" a fault but does not say how the harness obtains that text at failure time. It needs either a read-only window hook that returns the current document or a rule that journeys register their latest `.mpd` with the context.
9. **Fixed-frustum capture will fight auto-fit and async reconciliation.** Changing `currentBuildStep` re-derives the viewer model through React and reconciles the scene asynchronously, and the viewport can auto-fit while the user has not touched the camera (`StudioViewport.tsx` line `544`). "Await synchronous reconciliation" is a contradiction in the text. The capture should wait on the existing after-render diagnostics signal and suppress auto-fit for its duration. Smaller naming point: the field is `parsedDoc.totalBuildSteps`, not `totalSteps`.
10. **F0 as written turns CI red.** CI runs `pytest tests/ -q`. Reproducers that must fail on the baseline need `xfail(strict=True)` until their phase gate.

### A.4 Recommended changes

1. Split the document: **`#18a` overlay** (F0 fixture 1, F1, the overlay half of F3) and **`#18b` filmstrip** (the rest). Schedule `#18a` first among all four plans.
2. In `#18a`, add the harness assertion described in the Issue `#17` appendix (clutch and `.dat` gates on every delivered `.mpd`), so the overlay has a trigger on passing-looking runs as well as on failures.
3. Freeze the 11 December airplane as the primary overlay fixture and assert that all three touching bricks are highlighted and labelled.
4. For `#18b`, add a Phase F-pre that records the step decision from finding 2. If the UAT-only route is taken, replace `setCurrentBuildStep` with a capture hook that slices by leaf prefix.
5. Rewrite the F2 gate as "displayed order equals certified trace order, and no prefix of an imported or edited document floats", and drop the claim that it adds physical assurance on generated builds.
6. Add `clutch_overlay_renderer.py` to the Y5 `verifier_files` set, and change the trigger to the report's `passed` flag.

### A.5 Effort and risk

`#18a` is small and self-contained: one renderer module on an existing rasteriser, one fixture, one harness hook. `#18b` is medium on the UAT-only route and large on the delivered-file route, where most of the cost is re-baselining digests.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Appendix A Finding | `Rev 2` Plan Disposition | Amended Sections & Gates |
| :--- | :--- | :--- |
| **`A.3.1`, `A.3.2` & `A.4.1` — Flat generated `.mpd`s contain `0` `0 STEP` lines (`totalBuildSteps == 1`); split `#18a` overlay from `#18b` filmstrip and resolve step strategy** | Split plan into **Track `#18a`** (pure-Python overlay + UAT clutch/`.dat` gate, scheduled first among all four plans) and **Track `#18b`** (filmstrip). Selected the zero-blast-radius UAT leaf-prefix slicing route (`LEAF_PLACEMENT_PREFIX`) when `parsedDoc.totalBuildSteps == 1` alongside `EXPLICIT_0_STEP` when `parsedDoc.totalBuildSteps > 1` (`0` changes to delivered `.mpd` bytes or golden `mpd_sha256` digests). | Header, §1.1–1.2, §2 Diagram, §4 `Phase F-pre & F2` |
| **`A.3.3` & `A.4.5` — Kernel `prefix_mechanics` already certifies equilibrium on generated builds; aim `F2` at imported/edited steps & browser display-order parity** | Scoped `#18b` physical floating-step detection to imported/hand-authored/edited multi-step `.mpd`s (`EXPLICIT_0_STEP`), and defined the generated-build check (`LEAF_PLACEMENT_PREFIX`) strictly as verifying `1:1` browser display-order parity against certified `execution_operations` trace order + `0` rendered floating mask islands. | §1.2, §4 `Phase F2` |
| **`A.3.4` — `test_y5` `verifier_files` enforces AST import rules on `3` named files only** | Explicitly required adding `src_root / "mixer_architect/verification/clutch_overlay_renderer.py"` to `verifier_files` in `test_y5_kernel_contract_and_restart_recovery.py` in the same commit that creates the module. | §2 Guardrails, **`Gate F1`** |
| **`A.3.5` — `max_joint_gap_ldu > 1.0` leaves a `0.5–1.0 LDU` blind band above `dat_report.passed`** | Changed `should_emit_clutch_isolation_overlay(dat_report)` to trigger on `not dat_report.passed or dat_report.clutch_component_count > 1` (plus reason-code prefixes) and added a `0.75 LDU` blind-band regression test in `Phase F0a`. | §1.1, §3 `Phase F0a`, `Phase F1` |
| **`A.3.6` — Freeze the real 11 Dec `94`-part `0 LDU` touching-unclutched airplane as primary overlay fixture** | Froze `tests/fixtures/airplane_v081_touching_unclutched_94/airplane_touching_unclutched_94.mpd` as `Phase F0a` Fixture 1 (`3 / 3` touching unclutched bricks highlighted and labelled), paired with `airplane_tabletop_87.mpd` (`85.4 LDU` mast + `16 LDU` slope + touching slope). | §1.1, §3 `Phase F0a` |
| **`A.3.7` — `#18a` has zero dependency on Issue `#17`** | Decoupled `#18a` completely from `#17` and moved `#18a` to slot `#1` in [`INDEX.md`](INDEX.md). | Header, §1.1, §2 Diagram, [`INDEX.md`](INDEX.md) |
| **`A.3.8` — `capture_failure_evidence()` lacks the active `.mpd` text** | Added `window.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__()` + `ctx_exec.record_active_mpd()` fallback on `AttemptExecutionContext`, and wired overlay emission into both `assert_mpd_mechanical_clutch_and_dat_integrity()` and `capture_failure_evidence()`. | §3 `Phase F3a` |
| **`A.3.9` & `A.3.10` — Fix `parsedDoc.totalBuildSteps`, async `onAfterRender` wait, auto-fit suppression, and CI-safe `xfail(strict=True)`** | Used `parsedDoc.totalBuildSteps`, direct `PieceManager` visibility toggling inside `WebGLRenderTarget` for `LEAF_PLACEMENT_PREFIX` (and `onAfterRender` + auto-fit suppression for `EXPLICIT_0_STEP`), and `@pytest.mark.xfail(strict=True)` on pre-fix reproducers. | §2 Guardrails, §4 `Phase F2` |
