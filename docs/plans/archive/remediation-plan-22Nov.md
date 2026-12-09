# Comprehensive Remediation & Everyday Studio Plan (`Rev 2`, 22 November 2026)

**Target Release:** `v0.7.0` (`Phases X1–X5` Independent First-Party Execution + `Phase X0` Evidence-Gated Upstream Cutover)  
**Plan Revision:** `Rev 2` (integrates all coverage judgments, premise corrections, and tightened exit-gate criteria from the 22 November 2026 Coverage Review in [Appendix A](#appendix-a--coverage-review-against-the-airplane-and-studio-ux-assessments); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))  
**Baseline Commit:** `19cbae90f13acdb4b3af64e13e977b9d34c7c860` (`v0.6.0` + `topo_brick` `v5.2.0`)  
**Source Assessments:**
- [`../assessments/airplane-assessment-22Nov.md`](../../assessments/airplane-assessment-22Nov.md) — Empirical visual, geometric, Studio viewport, budget, routing, and semantic audit of `"airplane"`
- [`../assessments/studio-ux-assessment-22Nov.md`](../../assessments/studio-ux-assessment-22Nov.md) — Core Viewer (`v1.0.4`) comparison, file lifecycle, camera framing, 3-tab everyday workspace, and actionable recovery design  
**Companion Upstream Handoff:** [`topo_brick-fix-request-22Nov.md`](topo_brick-fix-request-22Nov.md) (`TB-FIX-01`–`TB-FIX-05` for `jacobrsullivan/topographical-tensors@v5.2.1`)

---

## 1. Objective, Baseline Preservation & Independent Release Principle

The 22 November 2026 assessments ([`airplane-assessment-22Nov.md`](../../assessments/airplane-assessment-22Nov.md) and [`studio-ux-assessment-22Nov.md`](../../assessments/studio-ux-assessment-22Nov.md)) showed that internal kernel certification alone does not guarantee that a user sees a framed, seated, accurately colored model or can complete basic Open, Build, Save, Settings, and Recovery tasks without friction:

1. **Delivered `.mpd` Geometry & Joint Seating (`AIR-01`):** In the exported 87-piece tabletop airplane, `3957b.dat` floated **`85.4 LDU` (`> 10` plates) above the upper wing** (`213.0` vs. `127.6 LDU`), masked by symmetric export/import cancellation and missing independent `.dat` + joint-seating checks.
2. **Region-Specific Fuselage vs. Wing Colors (`AIR-02`):** `csg_compiler.py` masked primitive colors by `Z` only, overwriting `100%` of the biplane's red fuselage, nose cowl, and tailfin with wing white and strut grey (`0` red bricks).
3. **First Usable Frame, Cold-Tab Sync & `MEGASTRUCTURE` Recovery (`AIR-03`, `AIR-04`, `UX-01`):** Studio reconciled pieces without fitting the camera (showing a close-up of grey studs), could hit `STALE_REVISION_CONFLICT` during cold-tab starter sync, discarded `mpd_text` on commit-time revision conflicts, conflated HTTP poll errors with `TIMED_OUT`, and timed out at `90 s` on `MEGASTRUCTURE` (`28 × 26 × 24`) without returning a smaller fallback or an explicit scale-retry action.
4. **Aircraft Archetypes, Provider Diagnostics & Unmeasured Recognition (`AIR-05`, `AIR-06`):** `"airplane"`, `"airliner"`, `"glider"`, and `"fighter plane"` collapsed to one blunt shelved biplane; `"airplane"` had `0` hard predicates (`1.0` vacuous pass) and a hardcoded `0.92` non-VLM critic score; and no blinded human study existed to distinguish outline IoU from spontaneous naming.
5. **Everyday File, Tab & Recovery Workflow (`UX-02`–`UX-04`):** Studio lacked a persistent **Open model…** / **Save model** / **Save As** bar (distinct from *Import Parts List*), a **Build · Settings · Inspect** workspace, and distinct recovery actions for timeouts, disconnects, stale edits, and missing WebGL/part geometry. *(Note: False dirty markers on untouched/opened scenes and unguarded Reload were demonstrated in `LDRAW-CORE-VIEWER` `v1.0.4` and are tracked here as mandatory regression tests for Mixer's new file workflow.)*

### Release Independence & Preserved Baseline Fixtures
- **Ship independently of upstream:** Camera framing (`Phase X2`), file/workspace/recovery (`Phase X4`), 3D CSG color & independent `.dat`/joint checks (`Phase X1`), aircraft designs & diagnostics (`Phase X3`), and Playwright/study verification (`Phase X5`) **ship independently without waiting on `topo_brick` `v5.2.1`** (`0` edits in `vendor/topo_brick/`).
- **Preserve baseline artifacts permanently:** Freeze the `v0.6.0` 87-piece tabletop and 91-piece clutched `"airplane"` exports (or exact placement fingerprints) plus the initial `airplane-studio-22Nov.png` capture reference as permanent regression fixtures (`tests/fixtures/airplane_v060_baseline/`), validating `Phase X1` **both before and after `Phase X0`** against the exact same independent `.dat` + joint-seating checks.

---

## 2. Complete Traceability Matrix (`Rev 2` Amended Gates)

| Issue ID | Source | Priority | Root Cause & Scope | Target Phase | Amended Blocking Gate |
| :--- | :--- | :---: | :--- | :---: | :--- |
| **`AIR-01`** | `airplane` §2 · App. A | **`P0`** | `3957b.dat` `+85.4 LDU` gap; `98` `TIER_A` + `1` native (`58176`) molds flagged in `289`-mold scan; needs full `16,085`-catalog audit, delivered-MPD nested Type-1 joint-seating check, separated `dat_alignment_status` vs. `physical_validation`, and explicit quarantine/substitution reporting. | **X1** (+ **X0**) | `Gate X1` & `Gate X0` |
| **`AIR-02`** | `airplane` §2 · App. A | **`P1`** | `csg_compiler.py` Z-only mask erases biplane red fuselage (`0` red bricks); gate must verify red specifically on visible **biplane fuselage/nose/tailfin** and white on **both mirrored wings**. | **X1** | `Gate X1` |
| **`AIR-03` + `UX-01`** | `airplane` §1 · `studio-ux` §1, §3 · App. A | **`P0`** | Missing post-load camera fit & **Fit model** button; cold-tab starter sync race; needs brick-only 3D-to-NDC framing check (excluding grid/HUD/helpers/fallbacks, `0` edge clipping at desktop & narrow widths), late superseded-asset rejection, and `> 1.5 s` delayed-sync handling. | **X2** + **X5** | `Gates X2, X5` |
| **`AIR-04`** | `airplane` §1 · `studio-ux` §4 · App. A | **`P1`** | `MEGASTRUCTURE` `90 s` timeout, dynamic sub-budgets reserving verification/delivery time, verified child termination, requested-vs-achieved size reporting, wall-clock vs. candidate-exhaustion wording, and commit-time detached MPD retention. | **X2** + **X4** + **X5** | `Gates X2, X4, X5` |
| **`AIR-05`** | `airplane` §2 · App. A | **`P1`** | Distinct aircraft archetypes (`biplane`, `airliner`, `glider`, `delta_jet`) while keeping baseline biplane regression & keeping default `"airplane"` choice evidence-gated; matched-condition `provider_selection_diagnostics`. | **X3** + **X5** | `Gates X3, X5` |
| **`AIR-06`** | `airplane` §4, §5 · App. A | **`P1/P2`** | Aircraft predicates tested on valid builds **and** malformed negatives; `vlm_evaluated=False` carried through `lexicographic_key()`, reports & legacy payloads; human recognition reported as **`UNMEASURED`** until blinded static/rotatable user study runs. | **X3** + **X5** | `Gates X3, X5` |
| **`UX-02`** | `studio-ux` §1–§3 · App. A | **`P1`** | Persistent **Open / Save / Save As** bar, `.mixer.zip` self-contained bundle export/open + full backend `verify_persisted_artifact_bundle` validation (including missing/tampered companions & post-verify edits), edit-during-save revision tracking, and download fallback. | **X4** + **X5** | `Gates X4, X5` |
| **`UX-03` + `UX-04`** | `studio-ux` §2–§5 · App. A | **`P1`** | `Build · Settings · Inspect` tabs preserving `jobId`/prompt/orbit/status; distinct `"Simplified preview"` (no WebGL), `0`-drawable-parts, and `K of N` partial-mesh states; post-error keyboard focus return; scripted reachability vs. first-time user study protocol. | **X4** + **X5** | `Gates X4, X5` |

---

## 3. Target End-to-End Architecture (`Rev 2`)

```mermaid
flowchart TD
    subgraph StudioUI["Everyday Studio Workspace (Build · Settings · Inspect)"]
        DOC["Persistent Document Bar\n(Open .ldr/.mpd/.mixer.zip · Filename + Seq-Dirty* ·\nSave / Save As / Download .mixer.zip Bundle)"]
        BUILD["Build Tab (Default)\n(>=65% Viewport + Fit Model + Undo/Redo +\nPrompt + Compact Kit Pill + Add Reference)"]
        TABS["Settings & Inspect Tabs\n(Scale/Policy Implications · Ledger & BOM ·\nSubmodels · MPD Source + Live Verify Delta)"]
        STATUS["Persistent aria-live Status & Recovery\n(Wall-Clock vs. Candidate Exhaustion · Reconnect Same jobId ·\nDetached Copy vs. Rebuild · Simplified / 0-of-N / K-of-N Display)"]
    end

    subgraph Backend["First-Party mixer_architect & Studio Server"]
        SYNC["Authoritative Session & Detached-Artifact Coordinator\n(Delayed-Sync Safe · Retains Detached MPD on Commit Conflict)"]
        ROUTE["Archetype Router, 3D Chromatic CSG & Provider Diagnostics\n(Preserved Biplane + Airliner/Glider/Jet · Region sRGB ·\nMatched-Env Provider & Fallback Reason)"]
        BUDGET["Dynamic Sub-Budget Supervisor\n(Remaining Time Minus Verify Reserve · Verified Process Termination ·\nRequested vs. Achieved Dimensions)"]
        DGATE["Independent Delivered-MPD .dat & Joint Verifier\n(Recursive Type-1 Compose · Mast/Joint Contact + Orientation ·\nSeparate dat_alignment_status vs. physical_validation)"]
    end

    DOC --> SYNC
    BUILD --> ROUTE --> BUDGET --> DGATE
    DGATE -->|"Certified MPD + .mixer.zip Bundle v3.0"| BUILD
    BUILD -->|"Brick-Only NDC Auto-Fit (Zero Clipping, Orbit Preserved)"| STATUS
    TABS <--> BUILD
```

---

## 4. Phased Implementation Specification (`Rev 2`)

### Phase X1 — Independent Delivered-MPD `.dat` / Joint Verification & Region-Specific 3D CSG Color (`P0` / `P1`: `AIR-01`, `AIR-02`)

#### X1.1 Full-Catalog `.dat` Audit & Independent Delivered-MPD Geometry/Joint Verifier (`ldraw_datum_guard.py` & `final_artifact_gate.py`)
- **Files:** `scripts/audit_ldraw_dat_frames.py`, `src/mixer_architect/verification/ldraw_datum_guard.py`, `src/mixer_architect/verification/final_artifact_gate.py`, `tests/fixtures/airplane_v060_baseline/`.
- **1. Freeze `v0.6.0` Baseline Fixtures:** Commit the exact 87-piece tabletop and 91-piece clutched `"airplane"` placement fingerprints / `.mpd` exports from `19cbae9` so `Gate X1` and `Gate X0` remain anchored to the original failure case even if generic prompt defaults evolve.
- **2. Full `16,085`-Catalog Audit (`scripts/audit_ldraw_dat_frames.py`):**
  - Pin the exact official LDraw library identity (release tag + archive SHA-256) and scan **all `16,085` compiled catalog IDs** (both hand-authored `is_ldraw_native_frame=False` and shadow-compiled `is_ldraw_native_frame=True` parts such as `58176`).
  - Unify audit and gate thresholds at **`<= 4.5 LDU`**, explicitly auditing every mold in the **`4.5–6.0 LDU`** and **`> 6.0 LDU`** bands and classifying each into: *(i)* valid `4.0 LDU` stud/pin protrusions, *(ii)* conservative `hull_boxes` vs. `.dat` bevels, or *(iii)* genuine SE(3) export/import frame errors (`QUARANTINED_V520_MOLDS`).
- **3. Independent Delivered-MPD Parser & Joint-Seating Checker (`verify_delivered_mpd_dat_and_joints`):**
  - **Never re-export `AssemblyState` during verification** (re-exporting can mask a corrupted or mis-serialized `.mpd` file!). Instead, parse the **exact delivered `.mpd` text** from disk/payload, recursively compose nested `0 FILE` submodel Type-1 transforms `(R_world_ld, t_world_ld)`, load raw official `.dat` triangles and connector subfile primitives (`stud*.dat`, bar/clip/pin primitives), and verify:
    1. **Envelope alignment:** Each part's transformed `.dat` mesh envelope aligns with its certified `world_boxes` within `<= 4.5 LDU` (after accounting for documented stud protrusions / conservative envelopes).
    2. **Signed joint seating & connector orientation:** At every mated attachment interface (including landmark attachments such as `radio_mast` -> upper wing), measure **signed Euclidean separation (`<= 0.5 LDU` contact gap)** between the child's `.dat` mating base/connector and the parent brick's `.dat` stud/receptacle surface **plus** connector axis alignment (`dot(axis_child, axis_parent)`), catching floating parts (`+85.4 LDU`) and inverted/misrotated connectors that outer AABB overlap alone would miss!
- **4. Separate Status Fields & Explicit Quarantine Outcomes (`contracts.py` & `final_artifact_gate.py`):**
  - Keep **`physical_validation`** (`"UNKNOWN"` unless physical test data exists) strictly separate from **`dat_alignment_status`**, which takes explicit enum values:
    - `VERIFIED_OFFICIAL_DAT_AND_JOINTS`: `100%` of placed parts resolved clean official `.dat` files + subfiles and passed envelope & joint-seating checks (`<= 4.5 LDU` / `<= 0.5 LDU` joint gap).
    - `PARTIAL_DAT_COVERAGE`: Official library present, but `< 100%` of parts had `.dat` files (`missing_dat_part_ids` listed; fails closed under `--require-full-dat-coverage` release gate).
    - `BAD_DAT_SUBFILE`: Corrupt or missing nested subfile inside `LDRAW_DIR` (fails closed with exact subfile path).
    - `MISSING_DAT_LIBRARY`: No `LDRAW_DIR` configured (`unverified` for `.dat` mesh alignment; reported prominently in CLI/Inspect).
    - `DAT_FRAME_OR_JOINT_MISMATCH`: Fails closed (`Gate X1` verifies the baseline `3957b.dat` `+85.4 LDU` tabletop `.mpd` fails with `joint_gap_ldu = 85.4`!).
  - **Explicit Quarantine & Finite-Kit Handling:**
    - In `OPEN_CATALOG`, exclude `QUARANTINED_V520_MOLDS` from body and landmark candidate pools until each mold passes `verify_delivered_mpd_dat_and_joints` (`Phase X0`), and **explicitly record `landmark_substitutions_or_omissions`** on `ArchitectResult` (e.g., substituting a `.dat`-verified upright antenna/bar mold or recording omission reason—never silently dropping landmarks!). After `Phase X0`, require `3957b.dat` itself to be present and seated (`0.0 LDU` gap) on the biplane fixture.
    - In `FINITE_COLORED` / `FINITE_SHAPE_ONLY` kits containing quarantined molds, avoid selecting quarantined molds when `.dat`-verified molds in the kit satisfy the target; if a user kit relies on a quarantined mold, record an explicit `quarantined_kit_molds_skipped` diagnostic in the ledger/Inspect panel rather than emitting floating geometry.

#### X1.2 True Delivered-MPD Rendering in `dual_renderer.py`
- **File:** `src/mixer_architect/verification/dual_renderer.py`.
- **Fix:** Render Mode 1 (`render_presentation_4view`) and Mode 2 (`render_measurement_view`) directly from composed Type-1 transforms of the **delivered `.mpd` text** (rather than reconstructing via `c_top` in `AssemblyState`), ensuring `0.0 LDU` visual parity with Three.js `LDrawLoader` and standalone `.mpd` viewers.

#### X1.3 Exact 3D Primitive Chromatic Volume Assignment & Region-Specific Color Gate (`csg_compiler.py`)
- **File:** `src/mixer_architect/dsl/csg_compiler.py` (`lines 443–456`).
- **Fix:** Replace Z-only `mask_p` with 3D primitive manifold / AABB+triangle-surface proximity (`<= 1.0 LDU`) across `(X, Y, Z)` in primitive declaration order.
- **Tightened `Gate X1` Color Assertions:** On the tabletop and clutched **`biplane_aircraft`** builds, partition placed exterior bricks by 3D region (`fuselage + nose_cowl + tailfin` vs. `left_wings` vs. `right_wings` vs. `landing_skid + wing_struts`) and assert:
  - Visible **fuselage/nose/tailfin** exterior bricks are predominantly **Red (`color 4`, `>= 75%` of exposed fuselage area)**,
  - Visible **upper and lower wings** on **both** mirrored `-X` and `+X` sides are **White (`color 15`, `>= 85%` on each side, `<= 1` brick bilateral color asymmetry)**—never accepting "at least one red brick somewhere" as sufficient!

---

### Phase X2 — Unclipped Subject Framing, Resilient Session Sync & Bounded `MEGASTRUCTURE` Execution (`P0` / `P1`: `AIR-03`, `AIR-04`, `UX-01`)

#### X2.1 Brick-Only Post-Load Camera Framing & Persistent **Fit model** (`SceneManager.ts` & `StudioViewport.tsx`)
- **Files:** `frontend/src/core-viewer/three/SceneManager.ts`, `frontend/src/components/StudioViewport.tsx`, `frontend/src/state/useStudioStore.ts`.
- **Implementation:**
  1. `fitCameraToModelBounds({ azimuthDeg = 215, elevationDeg = 28, margin = 1.18 })` computes the world `THREE.Box3` strictly over **loaded brick `.dat` piece meshes**—explicitly **excluding** grid lines, axes, `TransformControls` gizmos, selection helpers, HUD elements, and parametric fallback boxes when real `.dat` meshes are present.
  2. Computes camera distance from **both** vertical FOV and horizontal aspect-adjusted FOV (`desktop 1440×900` and `narrow 768×900`) so every vertex of the brick assembly projects inside normalized device coordinates `[-0.90, +0.90] × [-0.90, +0.90]` (**zero viewport edge clipping**).
  3. **Revision-Tagged Async Asset Guard:** Tag every `reconcileScene` run with `(sceneRevision, cameraFitNonce)`. If late `.dat` subfile fetches resolve for a **superseded `sceneRevision`**, discard their completion callbacks immediately so stale assets never re-fit the camera or overwrite piece counts on the active scene!
  4. **Strict Orbit Preservation:** Once initial post-load fit runs for a new/opened/generated document, manual user orbit/zoom is **never** reset by selection, Move/Rotate drags, `90°` axis buttons, Undo/Redo, SSE job progress, or `Build <-> Settings <-> Inspect` tab changes; clicking **Fit model** re-frames from any camera pose even with nothing selected.

#### X2.2 Cold-Tab & Delayed-Starter-Sync Safety (`useStudioStore.ts`, `StudioApp.tsx`, `GenerativeArchitectPanel.tsx`)
- **Files:** `frontend/src/state/useStudioStore.ts`, `frontend/src/StudioApp.tsx`, `frontend/src/panels/GenerativeArchitectPanel.tsx`.
- **Complete Sync Protocol (Covering `< 1.5 s` AND `> 1.5 s` Delayed Sync):**
  1. Track `starterSyncState: 'PENDING' | 'SYNCED' | 'FAILED'` and `userHasEditedOrOpenedScene: boolean` (`false` only while the untouched starter scene is unmodified).
  2. When the user clicks **Build** while `starterSyncState === 'PENDING'` and `!userHasEditedOrOpenedScene`:
     - Wait up to `1.5 s` for the in-flight starter sync to yield an authoritative `rev-<server>`.
     - **If starter sync is still delayed beyond `1.5 s` or failed:** **Never** submit with a transient `rev-local-*` revision! Instead, abort the stalled starter sync (`AbortController`), perform one bounded session-state handshake (`GET /api/session/{sceneId}/state` -> obtain authoritative `rev-*` or confirmed `EXPECT_SCENE_ABSENT`), and if the backend itself is unreachable, place the UI in an explicit retryable `"Couldn't reach Studio session — Retry build"` state without losing the prompt!
  3. If the user genuinely edits a brick, edits source, or opens a file at any time (`userHasEditedOrOpenedScene === true`), CAS conflict protection remains `100%` active and the user's edits always win.

#### X2.3 Dynamic `MEGASTRUCTURE` Sub-Budgets, Verified Worker Termination & Detached Conflict Artifacts (`portfolio_search.py` & `coordinator.py`)
- **Files:** `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_architect/workflows/route_a_workflow.py`, `src/mixer_architect/coordinator.py`, `src/mixer_architect/contracts.py`.
- **Implementation:**
  1. **Dynamic Remaining-Time Math Reserving Verification & Delivery:**
     - Define `RESERVE_VERIFY_AND_DELIVERY_S = 10.0`. Before launching candidate `i` of `K`, compute `usable_rem_s = ctx.remaining_wall_clock_s - RESERVE_VERIFY_AND_DELIVERY_S`.
     - Allocate candidate timeout dynamically (`cand_timeout_s = min(25.0, max(4.0, 0.55 * usable_rem_s))` when fallback hypotheses remain)—never assuming a static `45 s` remainder if synthesis or earlier candidates already consumed time!
  2. **Verified Process Termination:** Run heavy `MEGASTRUCTURE` candidate realizations inside `run_in_cancellable_worker` (`start_new_session=True`) so upon `cand_timeout_s` expiry, `os.killpg(pgid, SIGKILL)` terminates any stuck native HiGHS/SciPy solve immediately; assert child PID termination (`ESRCH`) in `Gate X2`.
  3. **Requested vs. Achieved Dimensions & Exhaustion Reason (`contracts.py`):**
     - Record `requested_dims_studs_plates: Optional[Tuple[int, int, int]]` and `achieved_dims_studs_plates: Optional[Tuple[int, int, int]]` on `ArchitectResult` so whenever an automatic fallback (`H1_CANONICAL_FALLBACK`) delivers a smaller build than `H0_PRESET_MEGASTRUCTURE`, Studio displays **both** (`"Built at 14×13×15 (fallback from Large 28×26×24)"`).
     - Add `budget_exhaustion_kind: Optional[Literal["WALL_CLOCK_TIMEOUT", "CANDIDATE_BUDGET_EXHAUSTED", "REFINEMENT_BUDGET_EXHAUSTED", "MEMORY_CEILING"]] = None` so Studio displays `"exceeded the 90-second build limit"` **exclusively** when `budget_exhaustion_kind == "WALL_CLOCK_TIMEOUT"`, and accurate wording when candidate/refinement limits end search early!
  4. **Retain Detached Result on Commit-Time `STALE_REVISION_CONFLICT` (`coordinator.py` `L618–638`):**
     - When `res` succeeded with certified `mpd_text` + bundle artifacts, persist the standalone bundle inside `rec.job_dir / "detached_bundle/"` **before** calling `commit_if_revision_matches()`.
     - If `commit_if_revision_matches()` returns `False` (the user edited the scene mid-job), keep `SceneRevisionStore` untouched, set `terminal_status = STALE_REVISION_CONFLICT`, and set `detached_artifact_available = True` (exposed via `GET /api/architect/jobs/{job_id}/detached-bundle`)! On admission-time conflicts (where no build ran), `detached_artifact_available = False`. Studio offers **Download / Open generated copy** *only* when `detached_artifact_available === true`, and **Rebuild from current scene** otherwise.

#### X2.4 Clean `/ldraw/unofficial/*` & Subpart Asset Resolution (`routes_ldraw_assets.py`)
- **File:** `src/mixer_studio_server/routes_ldraw_assets.py`.
- **Fix:** Normalize `unofficial/` probe prefixes and `s/` / `48/` / `8/` subfile lookups cleanly (`0` spurious `404`s on valid official parts; genuine missing parts still return `404` so measured `K of N` partial-geometry counts remain accurate).

---

### Phase X3 — Aircraft Archetype Clarity, Provider Selection Diagnostics & Non-Vacuous Semantics (`P1` / `P2`: `AIR-05`, `AIR-06`)

#### X3.1 Upgraded Biplane + Distinct Airliner / Glider / Jet Archetypes (`router.py` & `dsl/macros/library.py`)
- **Files:** `src/mixer_architect/router.py`, `src/mixer_architect/dsl/macros/library.py`, `src/mixer_architect/dsl/llm_synthesizer.py`.
- **Evidence-Honest Archetype Policy:**
  1. **Upgrade `macro_biplane_aircraft` (`"biplane"`, `"propeller plane"`, `"vintage plane"`, and preserved baseline comparison):**
     - Add **aft horizontal tailplane/elevators** (`6` studs wide beneath the vertical fin), tapered nose cowling + contrasting propeller hub/blades, recessed dark cockpit coaming behind the upper wing, twin main landing wheels + rear tail skid, red fuselage (`ROOF_RED`), white mirrored upper/lower wings (`COTTAGE_WHITE`), and `.dat`-verified seated centerline mast.
  2. **Add `macro_swept_wing_airliner` (`"airliner"`, `"passenger plane"`, `"jetliner"`, `"commercial airplane"`):**
     - White `20`-stud tapered cylindrical fuselage, dark cockpit windshield band, `22`-stud swept low monoplane wings with twin underwing engine pods, `8`-stud horizontal tailplane, and swept red vertical tailfin.
  3. **Add `macro_sailplane_glider` (`"glider"`, `"sailplane"`) & `macro_delta_jet_aircraft` (`"fighter jet"`, `"fighter plane"`).**
  4. **Evidence-Gated Generic `"airplane"` Default:** Keep both the upgraded `biplane_aircraft` and `swept_wing_airliner` parameterized and identifiable in `X5.2`'s blinded recognition study rather than claiming without human data that switching bare `"airplane"` to an airliner improves spontaneous naming!

#### X3.2 Matched-Condition Provider Selection Diagnostics (`default_pipeline.py`, `contracts.py`, `cli.py`)
- **Corrected Premise:** Both `cli.py` and `ArchitectJobCoordinator` already call `execute_architect_pipeline` (`default_pipeline.py` `L86–102`), which enables `use_local_mlx` iff `locality_policy != OFFLINE`, `is_mlx_metal_usable()`, and `resolve_verified_hf_snapshot()` succeeds; observed differences in the assessment arose from differing runtime/cache environments, while `job-a7754b3c2878` confirmed Qwen selected the identical `biplane_aircraft` placements.
- **Fix:** Preserve all `resolve_verified_hf_snapshot()` provenance checks untouched, add structured **`provider_selection_diagnostics`** (`requested_locality`, `mlx_metal_usable`, `verified_snapshot_present`, `selected_provider`, `fallback_reason`) to `ArchitectResult` and `.bundle.json`, and add a matched-condition parity test comparing CLI vs. Studio execution under identical foundation, runtime, and HF cache state.

#### X3.3 Aircraft Structural Predicates (Positive + Malformed Negatives) & `vlm_evaluated` Propagation (`contracts.py`, `semantic_checks.py`, `vqa_critic.py`)
- **Files:** `src/mixer_architect/contracts.py`, `src/mixer_architect/router.py`, `src/mixer_architect/verification/semantic_checks.py`, `src/mixer_architect/verification/vqa_critic.py`.
- **Fixes:**
  1. Add `BILATERAL_WINGSPAN_ASPECT` and `AFT_TAIL_EMPENNAGE` hard predicates for aircraft prompts, testing **both** valid aircraft macros **and malformed negative assemblies** (e.g., wingless fuselage tube, single-wing broken asymmetric build, and a tailless two-shelf block stack—all of which **must fail**!).
  2. Replace the synthetic `0.92` non-VLM score with `vlm_evaluated: bool = False` and `vqa_advisory_score: Optional[float] = None` when no VLM runs:
     - Update **`CandidateResult.lexicographic_key()`** (`contracts.py` `L670–673`) so when `vlm_evaluated` is `False` (`vqa_advisory_score is None`), the `0.25` perceptual term uses `self.visual_scores.silhouette_iou_2d` cleanly without crashing or injecting `0.92`.
     - Support backward-compatible deserialization of older `v2.0` / `v3.0` bundles where `vlm_evaluated` was absent.
     - Explicitly label `human_recognition_status: "UNMEASURED"` in benchmark/CLI summaries, never conflating silhouette IoU or geometric predicates with spontaneous human naming.

---

### Phase X4 — Everyday Studio Workspace, Self-Contained Bundle Files & Recovery (`P1`: `UX-02`, `UX-03`, `UX-04`)

#### X4.1 Persistent Document Bar, Mutation-Sequence Dirty State & Packaged `.mixer.zip` Bundle Verification (`DocumentBar.tsx` & `routes_bundle_io.py`)
- **Files:** `frontend/src/components/DocumentBar.tsx`, `frontend/src/state/useStudioStore.ts`, `src/mixer_studio_server/app.py`.
- **Capabilities & Persistence Guarantees:**
  1. **Open model… vs. Import Inventory:** Top-level **Open model…** accepts `.ldr`, `.mpd`, and self-contained **`.mixer.zip`** verified bundle archives (plus multi-file companion selection if a user picks a bare `.bundle.json`, prompting clearly for `<stem>.mpd`, `<stem>.cert.json`, and `<stem>.sidecar.json` if missing) alongside built-in starter examples—completely separate from *Import Custom Parts List* in `Inspect`.
  2. **Mutation-Sequence Dirty Tracking (`mutationSeq` vs. `lastSavedMutationSeq`):**
     - `isDirty` is derived strictly as `mutationSeq !== lastSavedMutationSeq` (`false` on untouched starter scene and immediately after opening a model).
     - When an async **Save** starts at `seqAtSaveStart = mutationSeq`, completion sets `lastSavedMutationSeq = seqAtSaveStart`—so **if the user edits the scene while a save is in flight**, `mutationSeq > seqAtSaveStart` and the document **remains dirty**!
     - Cancelling or failing a save keeps `lastSavedMutationSeq` unchanged, preserves all unsaved edits, and **aborts any pending Open / Reload / Build replacement**.
  3. **Save, Save As & Download Fallback:**
     - **Save As** writes to a newly chosen handle/filename, leaves the **original file byte-for-byte untouched**, and makes the new copy current.
     - Ordinary **Save** writes directly to the active writable handle without re-prompting; when `showSaveFilePicker` is unavailable, primary action cleanly labels **Download MPD** (tested independently in `Gate X4`/`X5`).
     - **Download verified bundle** packages `<stem>.mpd` + `<stem>.cert.json` + `<stem>.sidecar.json` + `<stem>.bundle.json` into a single `.mixer.zip` archive—the exact same packaged format accepted by **Open model…**!
  4. **Full Backend Bundle Verification on Open (`POST /api/architect/verify-bundle`):**
     - Opening a `.mixer.zip` (or `.bundle.json` + companions) runs **`verify_persisted_artifact_bundle()`** on the backend (re-verifying static equilibrium, `ImportedEditEvidence` operation replay, inventory conservation, `VerifiedConstraintContext`, and `verify_delivered_mpd_dat_and_joints`) before displaying **`Verified`**. Client-side manifest digest comparison is never treated as sufficient!
     - Missing companions, tampered `.mpd`/`.cert.json`/`.sidecar.json`, or **any subsequent edit to a previously verified model** immediately revokes `Verified` status!

#### X4.2 Three-Tab Everyday Workspace: **Build** · **Settings** · **Inspect** (`StudioApp.tsx`)
- **`Build` (Default):** `>= 65%` viewport, **Fit model**, **Undo/Redo**, single prompt input, **Build**, compact parts choice (`"All parts"` / `"My kit · 790 pieces"`), **Add reference** (photo/mesh), conditional Move/Rotate (`90°` X/Y/Z axis buttons on selection) & Step scrubber (`steps > 1`), and compact summary (`"Standard · Table · Change"`).
- **`Settings`:** Build size, surface, foundation, catalog license, locality, and substitution rules with size/budget implications beside each control.
- **`Inspect`:** Parts & missing pieces, BrickLink XML / CSV shopping lists, submodel tree, Monaco MPD source editor (with immediate verification delta beside the editor), structural overlays, certificate & `.dat` alignment evidence, and provider/job logs.
- **Continuity:** Tab switches during an active build preserve `jobId`, prompt, camera orbit, selection, and live status.

#### X4.3 Persistent `aria-live` Status Banner, Degraded Display States & Focus Management (`StudioStatusBanner.tsx`)
- **All 7 Actionable Recovery Paths + 3 Degraded Display States:**
  1. **Queued / Building:** Stage + elapsed timer + **Cancel** across all tabs while keeping prior model visible.
  2. **Wall-Clock Limit vs. Candidate/Refinement Exhaustion:** Uses `budget_exhaustion_kind` so `"The large <subject> exceeded the 90-second build limit…"` appears **only** on `WALL_CLOCK_TIMEOUT` (showing accurate candidate-limit wording otherwise), paired with explicit **Retry at standard size** and **View settings**.
  3. **Status Disconnect:** Reconnects to the **same `jobId`** with **Retry status check** (`0` duplicate jobs; never labeled `TIMED_OUT`).
  4. **Scene Edited Mid-Job (`STALE_REVISION_CONFLICT`):** Keeps user edits; offers **Download / Open generated copy** *iff* `detached_artifact_available === true`, otherwise **Rebuild from current scene**.
  5. **Three Explicit Degraded Display States (All Preserving Certified MPD & **Download model**):**
     - **No WebGL:** Explicitly labeled **`"Simplified preview"`** (2D/canvas preview + **Download model**),
     - **Zero Drawable Parts (`0 of N pieces loaded`):** Distinct error state offering **Retry display** + **Download model**,
     - **Partial Geometry (`Loaded K of N pieces`, measured from loaded Three.js piece meshes):** Frames the `K` loaded meshes and offers **Retry missing parts** + **Download model**.
  6. **Keyboard Focus Return:** Dismissing or recovering from any open/save/build error returns keyboard focus deterministically to the triggering control (`Open model…`, prompt `Build`, or `Save model`).

---

### Phase X5 — Playwright WebGL Verification, Blinded Recognition Study Kit & Usability Protocol (`Qual`: `AIR-06`, `studio-ux` §5)

#### X5.1 Production WebGL Chromium Playwright E2E Suite (`tests/e2e/test_x5_airplane_and_everyday_workspace.py`)
1. **87-Piece Calibrated & Upgraded Biplane Unattended Framing (`1440×900` & `768×900`):**
   - Queries Three.js brick-mesh-only world vertices (excluding grid, HUD, gizmos, and fallback boxes) projected into camera NDC on the **first unattended frame**, asserting `100%` of brick vertices inside `[-0.90, +0.90]` (`0` edge clipping) and `>= 30%` central span, paired with saved unattended screenshots compared against `airplane-studio-22Nov.png`. *(3D `0.0 LDU` joint seating is asserted separately via `X1.1` on the delivered `.mpd`, never inferred from 2D pixels.)*
   - Exercises **late asset completion from a superseded revision** and **starter sync artificially delayed `> 2.0 s`**, verifying zero camera hijack, zero `STALE_REVISION_CONFLICT`, preserved user edits when edited, and preserved manual orbit across tab switches.
2. **`MEGASTRUCTURE` Success vs. Expiry & Detached Stale-Commit Copy:**
   - Tests both (a) large generation succeeding with recorded requested & achieved dimensions and (b) forced wall-clock expiry vs. candidate-count exhaustion, verifying child worker termination, accurate wording, and explicit **Retry at standard size**.
   - Tests mid-job user edit -> commit-time `STALE_REVISION_CONFLICT` -> **Download generated copy** vs. admission-time conflict -> **Rebuild**.
3. **Complete File & `.mixer.zip` Persistence Matrix:**
   - Multipart `.mpd` Open -> Edit -> **Save As** (verifying original file untouched!) -> **Save** -> Close & Reopen round-trip; **edit during an outstanding slow Save** (verifying `isDirty` stays `true`!); cancelled/failed write aborting pending replacement; browser download fallback; and `.mixer.zip` export -> reopen through full backend verification plus tampered/missing-companion rejection and post-verify edit invalidation.
4. **Display Fallbacks & Keyboard Focus:**
   - Exercises `"Simplified preview"` (`WebGL` disabled), `0 of N` parts failure, and measured `K of N` partial load, plus keyboard-only navigation and post-error focus return.

#### X5.2 Blinded Human Recognition Kit & First-Time Usability Study Protocol (`scripts/build_blinded_recognition_pack.py`)
1. **Blinded Recognition Kit (`airplane-assessment-22Nov.md` §5):**
   - Generates randomized, unbadged **static starting-view** and **rotatable WebGL** trial packs concealing prompts, filenames, semantic submodel/part names, and badges across distractor subjects while keeping **both** the `v0.6.0`/upgraded `biplane_aircraft` and `swept_wing_airliner` separately identifiable in the key file.
   - Predefines accepted aircraft hits (`plane`, `airplane`, `aeroplane`, `biplane`, `jet`, `airliner`), retains verbatim free-text answers, asks expectation-match **only after** free naming, and computes Clopper-Pearson `95%` confidence intervals and confusion tables per condition and archetype.
   - **Strict Honesty Rule:** Until human participants complete the protocol, all docs and CLI/benchmark outputs report `human_recognition_status: "UNMEASURED"`.
2. **First-Time Usability Observation Protocol (`docs/assessments/usability-study-protocol.md`):**
   - Separates automated Playwright click-path reachability from human discoverability: defines the 5-task first-time user session (`open -> build "airplane" -> save -> change size -> find parts list`) recording completion rate, wrong turns, and assistance required before making any discoverability claim.

---

### Phase X0 — Evidence-Gated Upstream `topo_brick` `v5.2.1` Cutover (`TB-FIX-01`–`TB-FIX-05`)

Executed independently once `jacobrsullivan/topographical-tensors@v5.2.1` satisfies [`topo_brick-fix-request-22Nov.md`](topo_brick-fix-request-22Nov.md):
1. Sync verbatim via `scripts/sync_upstream_topo_brick.py --ref v5.2.1 --check` (`vendor/UPSTREAM_LOCK.json`) and verify legacy `"1.1.0"` + new `"1.1.1"` (`ground_plane_z_ldu`) certificates in `tests/architect/test_e0_upstream_kernel_parity.py`.
2. Re-run `scripts/audit_ldraw_dat_frames.py` against the pinned official LDraw library across all `16,085` catalog IDs (including `58176` and the `4.5–6.0 LDU` band).
3. **Release individual molds from `QUARANTINED_V520_MOLDS` one-by-one only when they pass `X1.1`'s independent delivered-MPD `.dat` + connector-seating checks**, confirming `3957b.dat` is present and seated (`0.0 LDU` gap) on the preserved tabletop airplane fixture.

---

## 5. Delivery Sequence & Blocking Exit Gates (`Rev 2`)

| Step | Phase | Independent Ship Status | Blocking Automated Exit Gate |
| :---: | :---: | :---: | :--- |
| **1** | **Phase X1** | Ships now (`v5.2.0` lock intact) | **`Gate X1`:** Delivered-MPD nested Type-1 `.dat` + joint-seating verifier rejects baseline `+85.4 LDU` `3957b.dat` fixture; full `16,085`-ID audit committed; biplane fuselage `>= 75%` red & both mirrored wings `>= 85%` white; explicit quarantine/substitution reporting & separated `dat_alignment_status` |
| **2** | **Phase X2** | Ships now (`v5.2.0` lock intact) | **`Gate X2`:** Brick-only NDC framing (`0` clipping at `1440×900` & `768×900`); late superseded assets ignored; `> 2 s` delayed starter sync safe; dynamic sub-budget reaps timed-out worker PID, reports requested vs. achieved dims & `budget_exhaustion_kind`, and retains detached `.mpd` on commit conflict |
| **3** | **Phase X3** | Ships now (`v5.2.0` lock intact) | **`Gate X3`:** Upgraded `biplane` + `airliner` + `glider` + `delta_jet` pass `.dat`/joint gates; aircraft predicates pass valid builds & **reject** wingless/asymmetric/tailless negatives; `provider_selection_diagnostics` & `vlm_evaluated=False` verified across `lexicographic_key()` and legacy bundles |
| **4** | **Phase X4** | Ships now (`v5.2.0` lock intact) | **`Gate X4`:** `Vitest` + backend tests verify `Save As` non-mutation of original, edit-during-save stays dirty, failed/cancelled save aborts replacement, `.mixer.zip` export/open runs full backend `verify_persisted_artifact_bundle` (rejecting missing/tampered companions & invalidating on edit), and tab continuity |
| **5** | **Phase X5** | Ships now (`v5.2.0` lock intact) | **`Gate X5`:** WebGL Chromium Playwright E2E suite (`87`-piece framing, delayed sync, `MEGASTRUCTURE` outcomes, `.mixer.zip` & dirty matrix, `"Simplified preview"` / `0-of-N` / `K-of-N` states, post-error focus) + blinded study pack generator + `ruff`, wheels, `MARC-1..5`, full `pytest` (`100%` green) |
| **6** | **Phase X0** | Ships on upstream `v5.2.1` tag | **`Gate X0`:** `sync_upstream_topo_brick.py --check` + `1.1.0`/`1.1.1` cert parity + per-mold quarantine release gated on independent `.dat`/joint checks + `3957b.dat` seated at `0.0 LDU` on preserved airplane fixture |

---

## Appendix A — Coverage review against the airplane and Studio UX assessments

**Verdict, 22 November 2026.** The plan addresses all four everyday Studio journeys and the principal airplane findings. X2’s post-load camera fit and X4’s persistent document bar, Build/Settings/Inspect tabs and separate recovery actions directly address what users saw. Several exit gates could still pass while the original problem remains visible. Accept the overall direction and amend the following gates before treating either assessment as closed. [Airplane assessment](../../assessments/airplane-assessment-22Nov.md) · [Studio UX assessment](../../assessments/studio-ux-assessment-22Nov.md) · [Upstream coverage review](topo_brick-fix-request-22Nov.md#appendix-a--coverage-review-against-the-airplane-and-studio-ux-assessments)

| Finding and owner | Coverage judgment and amendment |
| --- | --- |
| **Floating geometry and color · X1/X0** | **Partial.** Retain the original tabletop biplane as a regression fixture even after generic “airplane” changes archetype. Parse the actual delivered MPD, compose nested Type-1 transforms, and measure mast-to-wing seating independently of the exporter. Re-exporting an internal assembly can hide a bad file. Bounding-box agreement alone cannot prove contact. While a mold is quarantined, report substitution or omission explicitly; after cutover require the intended landmark to be present and seated. Define outcomes for partial DAT coverage, bad subfiles, finite kits and native-frame outliers. Separate DAT alignment from physical validation. Verify red on the visible **biplane fuselage** and white on its wings, including mirrored geometry; one red piece anywhere is too weak. The proposed airliner intentionally has a white fuselage. |
| **First usable frame and cold-tab submission · X2/X5** | **Good coverage with two missing cases.** Keep the 87-piece Calibrated case and require the first unattended WebGL frame to contain the whole subject at both viewport widths. Exclude grid, HUD, helper geometry and fallback boxes from the measurement. Check edges for clipping; a close-up can also occupy 15–75% of a frame. Pixel colors cannot establish zero LDU of separation. Test late assets from an old revision and a starter sync delayed beyond 1.5 seconds. A delayed initial sync must yield a retryable state or a valid server revision before submission. A genuine edit must still win. Fit and tab navigation should preserve subsequent user orbit. |
| **Megastructure and recovery · X2/X4/X5** | **Partial.** Keep two named cases: large generation succeeds with recorded dimensions, or it exhausts its budget and the user explicitly retries at Standard. If an automatic hypothesis delivers a smaller build, show requested and achieved size. Prove the slow candidate actually terminates and reserve time for verification and delivery. A 25-second slice cannot promise 45 seconds remaining if work already consumed that time. Show “exceeded 90 seconds” only for a measured wall-clock expiry; candidate or refinement exhaustion also uses `NO_CERTIFIED_RESULT_WITHIN_BUDGET`. Test both. On a status disconnect reconnect to the same job, and on a display failure reuse the same MPD. The coordinator currently discards the MPD on a stale scene commit. Offer a copy only when a result was retained, otherwise offer rebuild. [Coordinator outcomes](../../../src/mixer_architect/coordinator.py) · [Route A budget outcomes](../../../src/mixer_architect/workflows/route_a_workflow.py) |
| **Aircraft identity and provider behavior · X3/X5** | **Correct aim, incorrect premise in X3.2.** CLI and coordinator already call the same default pipeline, which checks locality, Metal usability and a verified snapshot before enabling MLX. The assessments observed different active providers under different execution conditions, including a saved Studio result with identical placements. Compare matched request, foundation, runtime and cache; record selected provider and any fallback reason. Keep verified-snapshot checks. Test aircraft predicates against malformed negatives as well as valid models and carry “VLM unevaluated” through ranking, reports and older payloads. A high silhouette IoU or two passing predicates supports geometric fidelity. It cannot establish spontaneous recognition. [CLI entry](../../../src/mixer_architect/cli.py) · [Provider selection](../../../src/mixer_architect/default_pipeline.py) · [Candidate ranking](../../../src/mixer_architect/contracts.py) |
| **Opening, saving and verification · X4/X5** | **Strong basic workflow, incomplete persistence tests.** Verify Save As leaves the original intact, ordinary Save updates the chosen file, and cancelling or failing a write preserves unsaved edits and prevents a pending replacement. Edit during an outstanding save and check that only the saved revision becomes clean. Exercise browser download fallback separately. Specify how the browser obtains companion files when opening a lone bundle manifest, and accept the same packaged format the browser exports. Reuse full bundle verification before displaying Verified. Include missing or tampered companions and edits to a previously verified model. Comparing digests inside a user-supplied manifest alone establishes neither certificate validity nor scene constraints. [Existing persisted-bundle verification](../../../src/mixer_architect/verification/artifact_delivery.py) |
| **Simple controls, progress and discoverability · X4/X5** | **Good design coverage.** Preserve the Build-only path to generate and save, the one-tab path to settings or a parts list, and visible stage, elapsed time, Cancel and filename on every tab. Assert tab changes during a running job preserve its ID, prompt, orbit and status. Add a no-WebGL case explicitly labeled “Simplified preview,” a distinct zero-drawable-parts case, and a partially loaded scene with measured mesh counts. Verify keyboard focus returns to the relevant control after errors. A scripted click path tests reachability. Run the open/build/save/change-size/find-parts tasks with first-time users and record completion, wrong turns and assistance before making a discoverability claim. |

**Evidence for the recognition decision.** X5.2 delivers a study kit. To answer the original question, collect responses from independent, randomized static-view and rotatable-view groups using the actual starting view. Conceal prompt, filenames, semantic model names and badges. Predefine accepted aircraft terms, retain verbatim answers and report hits, denominators, confusion labels and confidence intervals separately by condition and archetype. Ask about expectation match only after free naming. Keep the original biplane and proposed generic airliner identifiable in the analysis. Making an airliner the default is a product choice whose benefit needs evidence. Until people take the study, report human recognition as unmeasured.

**Release ordering and scope.** Ship the camera and file/status improvements independently of the upstream calibration release. Preserve the original airplane exports or their placement fingerprints and initial Studio capture for comparison. Validate X1 before and after X0 against the same independent geometry fixtures. Reopen the palette request on the corrected baseline in the companion appendix. The false dirty marker and unguarded Reload were demonstrated in **Core Viewer**; they are regression cases for Mixer’s new file workflow. This appendix assesses proposed coverage at Mixer commit `19cbae9`. It does not report X1–X5 implementation, browser retesting or new user-study results.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Review Area | `Rev 2` Amendments Integrated into §§1–5 |
| :--- | :--- |
| **Floating geometry & color (`X1` / `X0`)** | Preserves `v0.6.0` tabletop/clutched biplane fixtures (`X1.1`); parses delivered `.mpd` text directly (never re-exporting) with recursive submodel composition and signed mast-to-wing joint-seating + orientation checks; audits all `16,085` catalog IDs (including `58176` and `4.5–6.0 LDU` band); separates `dat_alignment_status` (covering partial `.dat`, bad subfiles, missing library, finite kits) from `physical_validation`; reports quarantine substitution/omission explicitly before `X0` and requires seated `3957b.dat` after `X0`; asserts red on visible **biplane fuselage/nose/tailfin** (`>= 75%`) and white on **both mirrored wings** (`>= 85%`, `X1.3`). |
| **First usable frame & cold-tab sync (`X2` / `X5`)** | Retains 87-piece Calibrated fixture; projects brick-only `.dat` mesh vertices (excluding grid, HUD, gizmos, fallback boxes) into NDC asserting `0` edge clipping (`[-0.90, +0.90]`) at both `1440×900` and `768×900` (`X2.1`, `X5.1`); leaves `0.0 LDU` seating proof to 3D `.mpd` verifier rather than pixels; tests late superseded-revision assets and starter sync delayed `> 2.0 s` (`X2.2`, `X5.1`). |
| **`MEGASTRUCTURE` & recovery (`X2` / `X4` / `X5`)** | Keeps both large-success (reporting requested vs. achieved dimensions) and budget-expiry -> explicit **Retry at standard size** cases (`X2.3`); computes dynamic sub-budgets from actual remaining time minus a `10 s` verification/delivery reserve; proves child worker PID termination; adds `budget_exhaustion_kind` separating `WALL_CLOCK_TIMEOUT` from candidate/refinement exhaustion; persists detached `.mpd` bundle in `coordinator.py` on commit-time `STALE_REVISION_CONFLICT` so **Download copy** appears iff a result was retained (`X2.3`, `X4.3`). |
| **Aircraft identity & provider premise (`X3` / `X5`)** | Fixes `X3.2` premise (acknowledging `cli.py` and `coordinator.py` already share `default_pipeline.py`'s `use_mlx` + verified-snapshot checks) and adds `provider_selection_diagnostics` under matched env/cache; tests aircraft predicates on malformed negatives (wingless, asymmetric, tailless); propagates `vlm_evaluated=False` cleanly through `CandidateResult.lexicographic_key()` and legacy bundles; keeps generic `"airplane"` default evidence-gated with `human_recognition_status: "UNMEASURED"`. |
| **Open, Save, `.mixer.zip` & verification (`X4` / `X5`)** | Clarifies Core Viewer origin of false-dirty/reload regression cases (§1); uses `mutationSeq !== lastSavedMutationSeq` so edits during an in-flight Save stay dirty (`X4.1`); verifies `Save As` leaves original untouched and failed/cancelled writes abort pending replacement; standardizes on `.mixer.zip` bundle export/open validated via full backend `verify_persisted_artifact_bundle()` (testing missing/tampered companions and post-verify edits) plus separate browser download fallback tests. |
| **Controls, display states & usability (`X4` / `X5`)** | Adds explicit `"Simplified preview"` (no WebGL), `0 of N` zero-drawable-parts, and measured `K of N` partial-mesh states (`X4.3`, `X5.1`); verifies post-error keyboard focus return; separates scripted Playwright reachability from the 5-task first-time human usability study protocol (`X5.2`). |
