# Delta UAT Remediation Plan (`v0.8.1-rc1 -> v0.8.1-rc2` Sign-Off Closure)

- **Document ID:** `remediation-plan-uat-26nov-rc2` (`Delta Plan` on top of [`remediation-plan-uat-26nov.md`](remediation-plan-uat-26nov.md) `Rev 2`)
- **Date:** 2026-11-26
- **Implementation Status:** **IMPLEMENTED & AUTOMATED GATES VERIFIED (`v0.8.1-rc2`, `Gates R0–R5` Green: `52/52` Cross-Browser Matrix, `46/46` Vitest, `151` Pytest, `MARC-1..5`, `Gates V4 + W5`)**
- **Release Sign-Off Status:** **OPEN (`OPEN_PENDING_OPERATOR_REVIEW_OF_RC2_EVIDENCE`)** — formal release sign-off remains open pending operator/independent review of `UAT/evidence/2026-11-26-v0.8.1-rc2/` (including visual sign-off on `UAT-005` and `UAT-007` and separate target checks for native macOS OS save dialog & external hosted origin)
- **Source Verification Artifacts:** `UAT/reports/2026-11-26-remediation-verification.md`, `UAT/backlog.md` (`UAT-013` + updated retest notes on `UAT-001`–`UAT-012`), and retained probe artifacts in `UAT/evidence/2026-11-26-independent-review/`
- **Baseline Under Delta:** Local `v0.8.1-rc1` working tree on `2be2e1685cc9e1c7da28262628624b522c7b322a` + verbatim vendored `topo_brick` `5.4.1` (`80` files, `0` local edits)
- **Target Candidate:** `v0.8.1-rc2` (`Phases R0–R5`)
- **Execution Mode:** Directly executable end-to-end via `/goal` with blocking automated unit, browser-OPFS, visual-parity, benchmark, and wheel-closure exit gates (`Gates R0–R5`)

---

## 1. Executive Summary & Independent Verification Disposition

Independent verification of `v0.8.1-rc1` (`UAT/reports/2026-11-26-remediation-verification.md`) reran the `48 / 48` Chromium + Firefox (`1440×900` & `768×900`) matrix, recomputed all `16` saved-file SHA-256 digests across `UAT-003`, `UAT-010`, and `UAT-011`, and confirmed that **both original 25 November wrong-download defects (`UAT-003` and `UAT-010`), dirty F5 refresh (`UAT-011`), first-login rendering after invalid-then-valid credentials (`UAT-012`), full-context offline job reconnect (`UAT-006`), generated naming (`UAT-001`), and orthogonal stock/reference persistence (`UAT-004` / `UAT-008`) passed**.

However, independent testing **rightly withheld release sign-off** after uncovering one new P0 wrong-file overwrite defect (`UAT-013`) and four remaining correctness/instrument/UX gaps:

1. **Seam R1 — Unscoped `Save As` Completion Across Document Switches & Disabled Picker Coverage (`UAT-013`, P0 Release Blocker):**
   - **Verified code fault:** In [`DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx) (`lines 345–390`), `performSave` captures only `seqAtStart = beginSaveCaptureSeq()` (`mutationSeq`, which resets to `0` when a new document opens) and does **not** capture a per-document identity token (`documentEpoch` / `sceneId`). After `await writable.write(contentSnapshot)` and `await writable.close()` resolve, `performSave` unconditionally executes:
     - `activeHandleRef.current = chosenHandle;`
     - `setHasWritableFileHandle(true, chosenHandle.name);`
     - `completeSaveAtSeq(seqAtStart, chosenHandle.name);`
   - **Observed data-loss failure:** Opening 87-piece Document A, starting **Save MPD As…** (`original-copy.mpd`), and opening 94-piece Document B (`restart-original.mpd`) before A's stream closes causes A's late completion to overwrite B's title (`original-copy.mpd *`) and attach A's `chosenHandle` to B. Clicking ordinary **Save** on B then overwrites A's 87-piece file (`823821f811b5…`) with B's 94 pieces (`1b2c92cd9b33…`).
   - **Matrix blind spot:** [`run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py) (`line 252`) injects `delete window.showSaveFilePicker; delete window.showOpenFilePicker;` into every browser context, preventing the matrix from exercising writable-handle state transitions.

2. **Seam R2 — Handedness Reflection (`det = -1`) Between Studio (`Three.js` Strategy 2) and Blinded Study Pack (`UAT-007`, P1 Study Blocker):**
   - **Verified mathematical root cause:** Studio's viewport ([`LDrawTransforms.ts`](../../../frontend/src/core-viewer/three/LDrawTransforms.ts) `lines 26–60`) applies the LDraw Y-flip reflection `S = diag(1, -1, 1)` (`V_Three = (X_ld, -Y_ld, Z_ld)`). Because `topo_brick` maps `(X_tb, Y_tb, Z_tb) -> (X_ld, Y_ld, Z_ld) = (X_tb, -Z_tb, Y_tb)` (`det = +1`), Studio's Three.js world coordinates are **`V_Three = (X_tb, Z_tb, Y_tb)` (`det = -1`)**! At `azimuth = 215°, elevation = 28°` ([`SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts) `lines 491–508`), Studio's camera `right` vector in `(X_tb, Y_tb, Z_tb)` is `(-0.723, +0.506, 0)`, whereas [`build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py) (`lines 131, 304–317`) rendered directly in right-handed `(X_tb, Y_tb, Z_tb)` with `right = (+0.723, -0.506, 0)` — producing a **horizontal mirror reflection (`u_trial = -u_studio`)** where the airplane wing slopes in the opposite direction and the tail sits on the opposite side of the `3957b.dat` mast. In addition, `STATIC_STARTING_VIEW` (`line 114`) cropped the `"FRONT (+Y->-Y)"`-badged orthographic quadrant of `render_presentation_4view` rather than rendering Studio's unbadged `3/4` perspective starting view.

3. **Seam R3 — Two-Step Cycle at the Bottom of the Budget-Exhaustion Retry Ladder (`UAT-002`, P2 Recovery Loop):**
   - **Verified code fault:** In [`StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx) (`lines 228–248`), when `failedRequestSnapshot` reaches the most conservative rung (`scalePreset: 'MINI'`, `foundationPolicy: 'CLUTCHED_BASEPLATE'`, `inventoryScope: 'OPEN_CATALOG'`), the final `else` branch sets `nextScale = 'CALIBRATED'`, whose next failure steps back to `'MINI'` indefinitely instead of terminating the automatic retry sequence with non-cycling prompt/settings guidance.

4. **Seam R4 — Teapot Relief Belly Contour & Permissive Handle-Aperture Assertion (`UAT-005`, P2 Fidelity & Test Gate):**
   - **Verified code & test faults:**
     1. [`test_z3_teapot_three_feature_fidelity.py`](../../../tests/remediation/test_z3_teapot_three_feature_fidelity.py) (`line 143`) asserts `realized_interior_void_px > 0 or void_inside_right_bbox >= 0.22`, allowing empty air outside the spout/handle in an outer bounding box to pass even if the handle loop itself were solid.
     2. [`field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py) (`lines 298–301, 382–385`) maps normalized depth into a compressed `30..90 LDU` (`5 LDU` step) thickness band with `0.30` minimum floor, which quantizes to an almost uniform `2–3` stud flat slab in `TOP-ISO` and `RIGHT` views rather than tapering from `1` stud (`20 LDU`) at the rim, spout, and handle to a rounded `4–5` stud (`80–100 LDU`) central ceramic belly.

5. **Seam R5 — Static Gearbox Control Stimulus & Plan Internal LOC Sub-Targets (`UAT-009` & Plan Hygiene):**
   - [`run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py) (`lines 935–941`) used `marc4c_04_jar.jpg` for the static gearbox positive control (testing prompt wording/routing only rather than gear geometry).
   - [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) (`773` LOC vs. `755` internal plan target; `<= 800` Gate Y5 ceiling) and [`GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) (`606` LOC vs. `590` internal plan target; `<= 650` Gate Y5 ceiling) exceeded [`remediation-plan-uat-26nov.md`](remediation-plan-uat-26nov.md)'s internal sub-targets by `18` and `16` lines respectively.

---

## 2. Delta Remediation Architecture (`Phases R0–R5`)

```mermaid
flowchart TD
    R0["Phase R0: Behavioral Reproducers on v0.8.1-rc1 (UAT-013 Save-As Race First)"]
    R1["Phase R1: Document-Epoch Save Ownership & Chromium OPFS Handle Matrix (UAT-013)"]
    R2["Phase R2: Exact Three.js Handedness & Frustum Parity in Static + WebGL Study Packs (UAT-007)"]
    R3["Phase R3: Acyclic Budget-Retry Ladder Termination & 3D Spur-Gear Static Control (UAT-002, UAT-009)"]
    R4["Phase R4: Domed Teapot Belly Taper, Co-Located Handle-Hole Gate & LOC Sub-Targets (UAT-005)"]
    R5["Phase R5: Full v0.8.1-rc2 Cross-Browser Matrix, Dual-Runtime Pytest, MARC & Wheel Closure"]

    R0 --> R1
    R1 --> R2
    R1 --> R3
    R1 --> R4
    R2 --> R5
    R3 --> R5
    R4 --> R5
```

### Non-Negotiable Guardrails & Updated LOC Targets

| Guarded Boundary / Target | `v0.8.1-rc1` | `v0.8.1-rc2` Target | Hard Ceiling (`Gate Y5`) | Enforcement Strategy |
| :--- | :---: | :---: | :---: | :--- |
| `vendor/topo_brick/` (`v5.4.1`) | `80` files (`0` edits) | `80` files (`0` edits) | `0` edits | Verified via `scripts/sync_upstream_topo_brick.py --check`. |
| [`planner/portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) | `938` LOC | `<= 940` LOC | `<= 950` LOC | Untouched in `rc2`. |
| [`verification/final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py) | `769` LOC | `<= 775` LOC | `<= 950` LOC | Untouched in `rc2`; AST import-direction guard preserved. |
| [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) | `773` LOC | `<= 750` LOC | `<= 800` LOC | Move save-token & post-open helpers into [`documentEnvelope.ts`](../../../frontend/src/state/documentEnvelope.ts) / [`verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts). |
| [`frontend/src/panels/GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) | `606` LOC | `<= 535` LOC | `<= 650` LOC | Extract `Inspect` diagnostics section (`lines 351–448`) into `frontend/src/panels/InspectDiagnosticsCard.tsx`. |
| `Gate Y5` `8/8` Golden Fixtures | `8/8` bit-identical | `8/8` bit-identical | Exact match | Scope wide-vessel dome taper strictly to `aspect >= 1.15` so `shrine_photo.png` (`aspect = 1.0`) remains bit-identical. |
| Evidence & Target Honesty | `"UNMEASURED"` / `"UNKNOWN"` | `"UNMEASURED"` / `"UNKNOWN"` | Mandatory | Keep release sign-off **OPEN** for reviewer closure; track macOS native dialog & hosted origin separately. |

---

## 3. Traceability Matrix (`v0.8.1-rc1 -> v0.8.1-rc2`)

| Item | Severity | Independent Verification Finding | Root Cause in `v0.8.1-rc1` | Delta Phase & Gate | Candidate `v0.8.1-rc2` Closure Criterion |
| :--- | :---: | :--- | :--- | :---: | :--- |
| **`UAT-013`** | **P0 Blocker** | Late `Save MPD As…` for doc A attaches A's file/name to newly opened doc B; next ordinary `Save` overwrites A with B | [`DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx) `L345–390` & [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) `L450–456` lack `documentEpoch` ownership check; matrix disables `showSaveFilePicker` everywhere | `Phase R1` (`Gate R1`) | Delayed OPFS/handle `Save As` on A (87 pcs) + Open B (94 pcs) + `Save` B: A retains 87-pc SHA, B saves 94-pc SHA to B's own destination; same-doc edit-during-save retains `*` |
| **`UAT-007`** | **P1 Study** | Wing slope & tail-vs-mast side are mirrored between Studio and rotatable WebGL trial | [`LDrawTransforms.ts`](../../../frontend/src/core-viewer/three/LDrawTransforms.ts) `S=diag(1,-1,1)` (`V_Three=(X_tb,Z_tb,Y_tb)`, `det=-1`) vs. unreflected `(X_tb,Y_tb,Z_tb)` in [`build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py) | `Phase R2` (`Gate R2`) | Studio, `ROTATABLE_WEBGL`, and `STATIC_STARTING_VIEW` share identical Three.js world basis, frustum fit, wing-slope sign, and tail-vs-mast side; orbit still exposes occluded probe |
| **`UAT-002`** | **P2 UX** | `Compact + baseplate + All parts` budget failure offers `Standard`, cycling `MINI <-> CALIBRATED` | [`StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx) `L243–248` `else` branch resets `nextScale = 'CALIBRATED'` | `Phase R3` (`Gate R3`) | Full 5-rung sequence terminates in non-cycling `banner-budget-ladder-exhausted` state with **Edit prompt to simplify** & **View settings** |
| **`UAT-005`** | **P2 Quality** | Open-stock teapot hits `9.06 ΔE_00` & `78.3%` IoU, but body is slab-like and test allows outer-bbox air | [`field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py) `L300,383` narrow `dy_ldu` range; [`test_z3_teapot_three_feature_fidelity.py`](../../../tests/remediation/test_z3_teapot_three_feature_fidelity.py) `L143` `or void_inside_right_bbox` | `Phase R4` (`Gate R4`) | `1 -> 5` stud bilateral dome taper (`z/x` curvature verified), strict co-located handle through-hole overlap (`0` outer-bbox bypass), retained 4-view sheets (` kit` & `open`) |
| **`UAT-009` & LOC** | **P2 / Hygiene** | Static gearbox control used jar photo; `useStudioStore.ts` (`773`) & `GenerativeArchitectPanel.tsx` (`606`) exceed internal targets | [`run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py) `L939` `marc4c_04_jar.jpg`; inline `Inspect` block in `GenerativeArchitectPanel.tsx` | `Phases R3 & R4` (`Gates R3, R4`) | Watertight 12-tooth spur-gear `.stl` static control builds & certifies; `useStudioStore.ts <= 750` LOC & `GenerativeArchitectPanel.tsx <= 535` LOC |

---

## 4. Phased Implementation Specifications & Blocking Exit Gates

### Phase R0 — Behavioral Reproducers on `v0.8.1-rc1` (`RED` Baseline Lock)

**Objective:** Add behavioral reproducer tests against unmodified `v0.8.1-rc1` using existing store/DOM/CLI interfaces (`0` missing-symbol or compile errors), confirming each test fails strictly on its documented behavioral `AssertionError` before any `R1–R4` production edits:

1. **Frontend Reproducers (`frontend/src/__tests__/r0_uat_rc2_reproducers.test.tsx`):**
   - `repro_uat013_late_save_as_attaches_previous_handle_and_overwrites_file_a`: Mounts `DocumentBar` with mocked `showSaveFilePicker` / `showOpenFilePicker` writable handles (`fileA_copy.mpd`, `fileB_save.mpd`). Opens 87-piece A, clicks `Save MPD As…` (`fileA_copy.mpd`, holding `close()` pending), opens 94-piece B (`restart-original.mpd`), resolves `fileA_copy.mpd`'s `close()`, clicks ordinary `Save MPD`, and asserts `fileA_copy.mpd` still contains 87 pieces and `documentFilename === 'restart-original.mpd'` (*baseline on `rc1`: fails because `documentFilename` becomes `'fileA_copy.mpd'` and second `Save` overwrites `fileA_copy.mpd` with 94 pieces*).
   - `repro_uat002_budget_retry_ladder_does_not_cycle_at_bottom_rung`: Renders `StudioStatusBanner` with `failedRequestSnapshot = { scalePreset: 'MINI', foundationPolicy: 'CLUTCHED_BASEPLATE', inventoryScope: 'OPEN_CATALOG', inventoryMode: 'OPEN_CATALOG' }` and asserts the banner does **not** re-offer `'CALIBRATED'` (*baseline on `rc1`: fails because button offers `'Retry standard on clutched baseplate'` -> `'CALIBRATED'`*).
2. **Backend & Study Reproducers (`tests/remediation/test_r0_uat_rc2_reproducers.py`):**
   - `test_repro_uat007_blinded_trial_starting_view_matches_studio_chirality`: Projects the asymmetric `airplane_tabletop_87.mpd` left/right wing tips, vertical mast (`3957b`), and tail fin under Studio's Three.js camera (`SceneManager.ts`) vs. `build_blinded_recognition_pack.py`'s starting MVP matrix, asserting matching horizontal NDC ordering (`sign(x_tail - x_mast)` and `sign(dy_wing / dx_wing)`) and unbadged `STATIC_STARTING_VIEW` perspective parity (*baseline on `rc1`: fails due to horizontal mirror reflection `x_ndc_trial == -x_ndc_studio` and `"FRONT (+Y->-Y)"` static header*).
   - `test_repro_uat005_teapot_co_located_handle_hole_and_belly_depth_taper`: Asserts co-located foreground void pixels strictly inside the mapped `(u, v)` handle-loop mask (without outer-bbox fallback) **and** `max_belly_depth_ldu - rim_depth_ldu >= 40 LDU` (`>= 2` full studs of 3D front/back rounding between belly center and spout/handle rim) (*baseline on `rc1`: fails on 3D belly-to-rim stud taper*).

- **Gate R0 (Blocking Pre-Edit Gate):** All `4` reproducer tests compile cleanly on `v0.8.1-rc1` and fail strictly on their expected `AssertionError`s before `Phases R1–R4` modify production files.

---

### Phase R1 — Document-Epoch Save Ownership & Browser OPFS Handle Matrix (`UAT-013` — P0 Release Blocker)

- **Files:**
  - [`frontend/src/state/documentEnvelope.ts`](../../../frontend/src/state/documentEnvelope.ts)
  - [`frontend/src/state/verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts)
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - [`frontend/src/components/DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx)
  - [`scripts/run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py)
  - [`tests/e2e/test_z5_uat_26nov_signoff.py`](../../../tests/e2e/test_z5_uat_26nov_signoff.py)
- **Design:**
  1. **Monotonic `documentEpoch` & Typed `SaveOperationToken` (`documentEnvelope.ts`, `useStudioStore.ts`):**
     - Add `documentEpoch: number` (initialized to `1` in `useStudioStore`) tracking the identity of the currently loaded logical document.
     - **Increment `documentEpoch + 1`** on every document-replacement transition:
       - `openModelDocument` (only after atomic parse/bundle validation succeeds!),
       - built-in example load (`open-example`),
       - fresh generative build completion (`applyCertifiedJobResult` when `!isEditOrRepairJobResult(resultPayload)`), and
       - competing-server `"Load server version"` replacement.
     - **Keep `documentEpoch` unchanged** across in-place edits (`loadMPDScene` source/gizmo edits, `updateBrickTransformOrColor`, `Undo`, `Redo`, and transactional `IMPORTED_SCENE_EDIT` / `REPAIR_STABILIZE` completions on the same document).
     - Replace `beginSaveCaptureSeq` / `completeSaveAtSeq` with:
       ```ts
       export interface SaveOperationToken {
         documentEpoch: number;
         sceneId: string;
         mutationSeqAtStart: number;
         contentSnapshot: string;
         suggestedFilename: string;
       }
       ```
       `beginSaveOperation(): SaveOperationToken` atomically snapshots all five fields from `useStudioStore.getState()` at the instant **Save MPD** or **Save MPD As…** is invoked.
  2. **Epoch-Verified Save Completion (`DocumentBar.tsx` & `useStudioStore.ts`):**
     - In `performSave(forceSaveAs)`:
       - Capture `const saveToken = beginSaveOperation();` and `const handleAtStart = activeHandleRef.current;` **before** any `await`.
       - Write `saveToken.contentSnapshot` to `handleAtStart` (ordinary `Save` with handle) or `chosenHandle` (`Save As…` / first `Save` via `showSaveFilePicker`).
       - After `await writable.close()` succeeds, call `completeSaveOperation(saveToken, targetFilename, chosenHandleProvided)`:
         - Check **`state.documentEpoch === saveToken.documentEpoch && state.sceneId === saveToken.sceneId`**.
         - **If `true` (same document still owns the workspace):** Set `activeHandleRef.current = targetHandle`, `hasWritableFileHandle: true`, `documentFilename: targetFilename`, and `lastSavedMutationSeq: saveToken.mutationSeqAtStart` (so any concurrent edit to Document A during its own save keeps `mutationSeq > lastSavedMutationSeq` → `*` dirty indicator remains visible!).
         - **If `false` (user switched to Document B via Open, Example, or fresh Build while A's picker or write stream was pending):** Return `false` for handle attachment — **do not** mutate `activeHandleRef.current`, `hasWritableFileHandle`, `documentFilename`, or `lastSavedMutationSeq`! Document A's file on disk/OPFS cleanly holds A's `saveToken.contentSnapshot`, while Document B retains its own filename, dirty state, and save target (`activeHandleRef.current` for B).
  3. **Real Browser OPFS Writable-Handle Race Gate (`scripts/run_uat_26nov_matrix.py`):**
     - Scope `delete window.showSaveFilePicker` only to download-fallback contexts, and add a dedicated **`UAT-013` browser cell** in `run_uat_26nov_matrix.py` (executed at both `1440×900` and `768×900`) that wires `window.showSaveFilePicker` to real Chromium **Origin-Private File System (`navigator.storage.getDirectory()`)** `FileSystemFileHandle`s (`original-copy.mpd` for Document A, `doc-b-saved.mpd` for Document B) with a controllable `close()` barrier:
       - **Subcase A (Cross-document `Save As` race):** Open 87-pc A → click `Save MPD As…` (`original-copy.mpd`, hold `close()`) → Open 94-pc B (`restart-original.mpd`, `Loaded 94 of 94`) → release A's `close()` → assert `doc-filename-badge` stays `restart-original.mpd` (not `original-copy.mpd`, no spurious `*`) → click ordinary `Save MPD` on B (picker writes `doc-b-saved.mpd`) → read back **both** OPFS files directly via `getFile().text()` and assert `sha256(original-copy.mpd) == sha256(stamped_87)` and `sha256(doc-b-saved.mpd) == sha256(stamped_94)`!
       - **Subcase B (Same-document edit-during-save):** Open 87-pc A → start `Save MPD` (hold `close()`) → edit 1 brick colour (`1 71 ` → `1 14 `) while `close()` is pending → release `close()` → assert `doc-dirty-indicator` (`*`) remains visible and first write contains pre-edit 87-pc bytes → click `Save MPD` again → assert `doc-dirty-indicator` clears and OPFS file now equals edited 87-pc bytes!

- **Gate R1 (Blocking Exit Gate):** Vitest (`r1_save_as_document_epoch_isolation.test.tsx`) + Playwright Chromium OPFS `UAT-013` (`1440×900` & `768×900`) + Firefox handle-shim `UAT-013` pass `100%` with independent SHA-256 read-back on both files.

---

### Phase R2 — Exact Studio-to-Trial Handedness & Starting-View Alignment (`UAT-007`)

- **Files:**
  - [`scripts/build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py)
  - [`src/mixer_architect/verification/dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py) *(add unbadged perspective Studio-camera software render helper for `STATIC_STARTING_VIEW`)*
  - [`scripts/run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py)
- **Design:**
  1. **Match Studio's Exact Three.js Coordinate Basis & Winding (`build_blinded_recognition_pack.py`):**
     - Convert `extract_assembly_world_triangles(recon.assembly)` from `topo_brick` `(X_tb, Y_tb, Z_tb)` into Studio's exact Three.js world coordinates **`(X_3js, Y_3js, Z_3js) = (X_tb, Z_tb, Y_tb)`** (`LDrawTransforms.ts` Strategy 2: `X_ld = X_tb, -Y_ld = Z_tb, Z_ld = Y_tb`), swapping triangle vertex order `(v0, v2, v1)` so outward right-handed face normals are preserved after the `det = -1` reflection!
     - Center on the axis-aligned bounding-box midpoint `0.5 * (bmin + bmax)` and replace the bounding-sphere approximation in `buildMvpMatrix` with [`SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts) (`lines 491–537`)'s exact frustum half-space camera fit:
       - `DEFAULT_AZ_DEG = 215.0`, `DEFAULT_EL_DEG = 28.0`, `FOV_Y_DEG = 45.0`, `margin = 1.22`, `maxAllowedNdc = Math.min(0.84, 1.0 / 1.22)`
       - `dir = [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)]`
       - `forward = [-dir[0], -dir[1], -dir[2]]`, `worldUp = [0, 1, 0]`, `right = normalize(cross(forward, worldUp))`, `upCam = normalize(cross(right, forward))`
       - `requiredDist = max over 8 bbox corners of (w + u / (maxAllowedNdc * tanHalfH), w + v / (maxAllowedNdc * tanHalfV))`.
  2. **Align `STATIC_STARTING_VIEW` to the Identical Unbadged Perspective Camera:**
     - Add `render_unbadged_studio_starting_view(mpd_or_asm, width=720, height=540, azimuth_deg=215.0, elevation_deg=28.0, fov_deg=45.0)` in `dual_renderer.py` using the exact same `(X_tb, Z_tb, Y_tb)` Three.js world basis and frustum fit (`#0f172a` background, zero `"FRONT (+Y->-Y)"` text banners), so `STATIC_STARTING_VIEW` and `ROTATABLE_WEBGL` at `t = 0` present the **exact same depiction and viewpoint** that Studio delivers!
  3. **Update `UAT-007` Occluded-Brick Probe & Asymmetric Landmark Parity Gate (`run_uat_26nov_matrix.py`):**
     - Verify on `airplane_tabletop_87.mpd` that Studio (`#studio-3d-viewport`), `ROTATABLE_WEBGL` (`#gl`), and `STATIC_STARTING_VIEW` agree on:
       1. Wing-axis screen slope sign (`dy_screen / dx_screen > 0`, sloping down-to-the-right in both Studio and Trial!),
       2. Horizontal landmark ordering of tail fin vs. `3957b` mast (`x_screen(tail) - x_screen(mast)` has the identical sign and within `<= 0.03` normalized screen width in Studio and Trial!), and
       3. Occluded rear red marker brick hidden behind the front white wall at starting `(215°, 28°)` and exposed when orbited to `(35°, 28°)` (`red_rear > max(80, red_front * 5 + 80)`), with Stage 1/Stage 2 lock + JSON export intact.

- **Gate R2 (Blocking Exit Gate):** Automated landmark-projection + screenshot-comparison test passes on `airplane_tabletop_87.mpd` across Studio, `ROTATABLE_WEBGL`, and `STATIC_STARTING_VIEW`, with side-by-side PNGs retained in `UAT-007/`.

---

### Phase R3 — Acyclic Budget-Retry Termination & Gear-Geometry Static Control (`UAT-002`, `UAT-009`)

- **Files:**
  - [`frontend/src/components/StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx)
  - [`scripts/run_uat_26nov_matrix.py`](../../../scripts/run_uat_26nov_matrix.py)
  - [`tests/remediation/test_z4_castle_trace_and_motion.py`](../../../tests/remediation/test_z4_castle_trace_and_motion.py)
- **Design:**
  1. **Terminate Budget-Retry Ladder Without Cycling (`StudioStatusBanner.tsx`):**
     - Replace the cycling `else` branch (`lines 243–248`) with an explicit `ladderExhausted: boolean` check when `baseSnap.scalePreset === 'MINI' && baseSnap.foundationPolicy === 'CLUTCHED_BASEPLATE' && baseSnap.inventoryScope === 'OPEN_CATALOG'`:
       - Do **not** render `banner-btn-retry-standard-size` or re-offer `CALIBRATED`.
       - Render `data-testid="banner-budget-ladder-exhausted"` explaining: *"Even Compact size on a clutched baseplate with All parts could not certify this build within budget. Simplify the prompt or adjust structural settings before rebuilding."* alongside **"Edit prompt to simplify"** (`data-testid="banner-btn-edit-prompt-simplify"`, switches to `build` tab and focuses `architect-prompt-input`) and **"View settings"** (`banner-btn-view-settings`).
  2. **Watertight 12-Tooth Spur-Gear Static Positive Control (`UAT-009`):**
     - Add `_write_spur_gear_stl(out_path)` (constructing a watertight `manifold3d` 12-tooth spur gear on a display plinth) in `run_uat_26nov_matrix.py` and `test_z4_castle_trace_and_motion.py`.
     - Pair `"fully working motorised gearbox with moving gears"` (`UNSUPPORTED_CAPABILITY` + static-limit banner) with `"static decorative spur gear sculpture on display plinth"` conditioned on `spur_gear_static.stl`, proving actual gear geometry is accepted, realized, and certified as a static build.

- **Gate R3 (Blocking Exit Gate):** Walking the full 5-step budget failure ladder (`MEGASTRUCTURE -> CALIBRATED -> MINI -> MINI+CLUTCHED_BASEPLATE -> MINI+CLUTCHED_BASEPLATE+OPEN_CATALOG`) visits 5 distinct configurations with `0` repeats and terminates cleanly in `banner-budget-ladder-exhausted`; `UAT-009` passes both motion refusal and the 12-tooth spur-gear `.stl` static build.

---

### Phase R4 — Domed Teapot Belly Taper, Co-Located Handle-Hole Gate & LOC Sub-Targets (`UAT-005`, Plan Hygiene)

- **Files:**
  - [`src/mixer_architect/perception/field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py)
  - [`tests/remediation/test_z3_teapot_three_feature_fidelity.py`](../../../tests/remediation/test_z3_teapot_three_feature_fidelity.py)
  - `frontend/src/panels/InspectDiagnosticsCard.tsx` *(new extracted subcomponent)*
  - [`frontend/src/panels/GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx)
  - [`frontend/src/state/documentEnvelope.ts`](../../../frontend/src/state/documentEnvelope.ts) & [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
- **Design:**
  1. **Domed Multi-Stud Belly Taper on Wide Sculptural Reliefs (`field_adapters.py`):**
     - On wide sculptural reliefs (`aspect >= 1.15`, keeping `aspect < 1.15` bit-identical for `Gate Y5`'s `shrine_photo.png`), compute a smooth 2D silhouette-interior dome factor combining normalized distance-from-boundary (`dist_crop / max_dist_crop`) with `dep_crop`, mapping `dy_ldu` across **`20..100 LDU` (`1..5` studs in `10 LDU` steps, symmetrically centered around `y_mid = 50.0`)** and tapering the base plinth thickness under narrow necks/feet so:
       - thin peripheral appendages (spout tip, loop handle, lid rim) realize at `20–40 LDU` (`1–2` studs deep), while
       - the central teapot belly swells smoothly to `80–100 LDU` (`4–5` studs deep) with visible front and back stud/slope stepping in `TOP-ISO` and `RIGHT` views!
  2. **Strict Co-Located Handle Through-Hole Verification (`test_z3_teapot_three_feature_fidelity.py` & `run_uat_26nov_matrix.py`):**
     - Delete `or open_r["void_inside_right_bbox"] >= 0.22`.
     - Map the source matte's handle-loop connected component (`_extract_loop_aperture_holes(fg_crop)`) into `ev.foreground_mask`'s `192×192` aligned frame (`expected_handle_hole_192`), and require **all three**:
       1. `realized_interior_void_px >= 12` (`binary_fill_holes(ev_fg) & (~ev_fg)` — true interior through-hole or enclosed aperture, impossible to satisfy via outer bounding-box empty space),
       2. `int(np.sum((~ev_fg) & expected_handle_hole_192)) >= int(0.25 * np.sum(expected_handle_hole_192))` (the realized opening is spatially co-located with the source teapot's handle loop!), and
       3. `belly_max_dy_ldu - limb_min_dy_ldu >= 40` (`>= 2` studs of 3D front-to-back rounding between the central belly and handle/spout), alongside `source_photo_mean_delta_e00 <= 12.0` on `OPEN_CATALOG` and retained 4-view (`FRONT`, `RIGHT`, `TOP-ISO`, `BACK-ISO`) PNG sheets for both `10698-nested-400` and `OPEN_CATALOG`.
  3. **Bring Both Frontend Modules Under Internal LOC Sub-Targets:**
     - Extract `InspectDiagnosticsCard.tsx` from `GenerativeArchitectPanel.tsx` (`606 -> <= 535` LOC, below `590` internal target and `650` hard ceiling).
     - Move `SaveOperationToken` & post-open patch builders from `useStudioStore.ts` into `documentEnvelope.ts` / `verifiedDocumentSlice.ts` (`773 -> <= 750` LOC, below `755` internal target and `800` hard ceiling).

- **Gate R4 (Blocking Exit Gate):** `test_z3_teapot_three_feature_fidelity.py` passes strict co-located handle through-hole + `>= 40 LDU` belly curvature checks; `Gate Y5` (`8/8` golden fixtures + LOC ceilings + AST import direction) passes `100%`; `useStudioStore.ts <= 755` LOC and `GenerativeArchitectPanel.tsx <= 590` LOC verified by `wc -l`.

---

### Phase R5 — Full `v0.8.1-rc2` Cross-Browser Re-Qualification & Evidence Pack

- **Exact Qualification Sequence (`Gate R5`):**
  1. **Upstream Lock, Lint & Internal/Hard LOC Verification:**
     ```bash
     .venv/bin/python scripts/sync_upstream_topo_brick.py --check
     .venv/bin/ruff check src tests benchmarks scripts
     wc -l src/mixer_architect/planner/portfolio_search.py \
           src/mixer_architect/verification/final_artifact_gate.py \
           frontend/src/state/useStudioStore.ts \
           frontend/src/panels/GenerativeArchitectPanel.tsx
     ```
  2. **Frontend Vitest Suite (`0` warnings), Production Build & Byte-Identical `static_ui/` Mirror:**
     ```bash
     cd frontend && npm test && npm run build && cd ..
     ```
  3. **Runnable 4-Cell (`chromium` & `firefox` × `1440×900` & `768×900`) `UAT-001`–`UAT-013` Candidate Matrix:**
     ```bash
     OMP_NUM_THREADS=1 .venv/bin/python scripts/run_uat_26nov_matrix.py \
       --target-build v0.8.1-rc2 \
       --browsers chromium firefox \
       --widths 1440 768 \
       --output-dir UAT/evidence/2026-11-26-v0.8.1-rc2
     ```
     - Must pass **`52 / 52` automated checks** (`13` items `UAT-001`–`UAT-013` × `4` browser/viewport cells), retaining OPFS/handle SHA-256 read-backs for `UAT-013`, download/disk SHA-256 read-backs for `UAT-010`/`003`/`011`, Studio-vs-Trial starting-view chirality & orbit PNGs for `UAT-007`, 4-view `kit` & `open` teapot sheets for `UAT-005`, spur-gear `.stl` static build for `UAT-009`, and full budget-ladder termination for `UAT-002`.
  4. **Dual-Runtime Python Suites + Explicit Browser E2E Suites:**
     ```bash
     MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest --ignore=tests/e2e -q
     OMP_NUM_THREADS=1 .venv/bin/pytest --ignore=tests/e2e -q
     OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q tests/e2e tests/e2e_studio
     ```
  5. **MARC-1..5 Suite, 7 Controlled Ablations & Paired `V4 + W5` Isolated Wheelhouse Closure:**
     ```bash
     OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py
     OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
     .venv/bin/python scripts/verify_wheel_closure.py
     OMP_NUM_THREADS=1 .venv/bin/pytest \
       tests/remediation/test_v4_docs_and_cli_smoke.py \
       tests/remediation/test_w5_packaging_photo_metrics_and_docs.py -v -s
     ```
  6. **Documentation & Sign-Off Governance:**
     - Update [`.kb/investigations/2026-11-26-v081-uat-signoff-remediation.md`](../../../.kb/investigations/2026-11-26-v081-uat-signoff-remediation.md), [`README.md`](../../../README.md), [`docs/INDEX.md`](../../INDEX.md), [`frontend/INDEX.md`](../../../frontend/INDEX.md), and [`tests/INDEX.md`](../../../tests/INDEX.md).
     - Keep formal release sign-off **OPEN** (`OPEN_PENDING_OPERATOR_REVIEW_OF_RC2_EVIDENCE`) until operator/independent review inspects `UAT/evidence/2026-11-26-v0.8.1-rc2/` (including visual acceptance on `UAT-005` and `UAT-007`), and continue reporting `native_macos_os_save_dialog_status: "PENDING_OPERATOR_INTERACTIVE_TARGET"`, `external_hosted_origin_status: "PENDING_DEPLOYED_HOST_TARGET"`, `human_recognition_status: "UNMEASURED"`, and `physical_validation_status: "UNKNOWN"` separately.

---

## 5. Execution Order Summary

| Order | Phase | Scope | Primary Risk Eliminated |
| :---: | :--- | :--- | :--- |
| **1** | **Phase R0** | Behavioral reproducers on `v0.8.1-rc1` (`UAT-013`, `007`, `002`, `005`) | Prevents vacuous tests; locks exact `Save As` cross-document overwrite & chirality reflection before code edits. |
| **2** | **Phase R1** | `documentEpoch` `SaveOperationToken` + Chromium OPFS `UAT-013` matrix | Eliminates cross-document `Save As` handle hijacking while preserving edit-during-save `*` dirty tracking. |
| **3** | **Phase R2** | Three.js `(X_tb, Z_tb, Y_tb)` handedness & frustum parity in study packs | Aligns `ROTATABLE_WEBGL` and `STATIC_STARTING_VIEW` 1:1 with Studio's starting view for valid recognition trials. |
| **4** | **Phase R3** | Terminal budget-retry state + 12-tooth spur-gear `.stl` static control | Ends `MINI <-> CALIBRATED` retry cycling and proves static gear geometry builds cleanly. |
| **5** | **Phase R4** | `1..5`-stud teapot belly dome taper + co-located hole gate + LOC trim | Upgrades 3D ceramic vessel curvature, closes the outer-bbox test loophole, and meets `755` / `590` internal LOC targets. |
| **6** | **Phase R5** | `52/52` cross-browser matrix + dual-runtime `pytest` + `MARC` + `V4/W5` | Produces complete, hash-verified `v0.8.1-rc2` candidate evidence for independent sign-off review. |
