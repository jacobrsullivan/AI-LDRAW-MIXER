# UAT Remediation Plan (`Rev 2`, `v0.8.0 -> v0.8.1` Release Sign-Off)

- **Document ID:** `remediation-plan-uat-26nov` (`Rev 2` — incorporates all architectural, concurrency, contract, study-instrument, and sign-off matrix amendments from the independent review in [Appendix A](#appendix-a--independent-assessment-26-november-2026); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))
- **Date:** 2026-11-26
- **Release Sign-Off Status:** **OPEN (Candidate `v0.8.1-rc1` Evidence Generated — Pending Operator Sign-Off Review)** — `Phases Z0–Z5` implemented and verified (`40/40` Vitest, `149` pytest, `48/48` Chromium/Firefox `1440×900` & `768×900` candidate matrix in `UAT/evidence/2026-11-26-v0.8.1-rc1/`, `MARC-1..5` + ablations, and `Gates V4 + W5`); keep formal release sign-off open until operator reviews candidate artifacts, native macOS dialog (`PENDING_OPERATOR_INTERACTIVE_TARGET`), and deployed host target (`PENDING_DEPLOYED_HOST_TARGET`)
- **Baseline Audited:** `ai-ldraw-mixer` `v0.8.0` (`2be2e1685cc9e1c7da28262628624b522c7b322a`) + vendored `topo_brick` `5.4.1` (`80` files, zero local shims)
- **Source UAT Artifacts:** `UAT/backlog.md` (`UAT-001`–`UAT-012`), `UAT/reports/2026-11-25-comprehensive.md` (`44` browser attempts across Chromium 159, Firefox 159, and Chrome 158 + `4` CLI verification runs), and retained per-run evidence under `UAT/evidence/2026-11-25/`
- **Target Release:** `v0.8.1` (`Phases Z0–Z5` — UAT Sign-Off & Trust-Boundary Hardening)
- **Execution Mode:** Directly executable end-to-end via `/goal` with blocking automated and reproducible browser-UAT exit gates (`Gates Z0–Z5`)

---

## 1. Executive Summary & Cohesive Architectural Diagnosis

Comprehensive UAT testing on commit `2be2e16` (`topo_brick` `5.4.1`) confirmed strong core synthesis, CLI certification, progressive `.dat` rendering on unauthenticated warm sessions, imported `.mpd` editing, and cross-browser parity on happy paths, **but rightly withheld release sign-off** across `12` reproducible findings (`UAT-001` through `UAT-012`) — most critically two ordinary **Save** paths that wrote the wrong model bytes (`UAT-010` and `UAT-003`).

Line-level code tracing, empirical pipeline reproduction, and the independent review in [Appendix A](#appendix-a--independent-assessment-26-november-2026) show that these `12` findings originate from **five structural architectural seams**:

1. **Seam 1 — Non-Atomic Document Envelope, Unidentified `409` Sync Races & Unverified Refresh Identity (`UAT-010`, `UAT-003`, `UAT-011`, `UAT-001`):**
   - **Rejected open corrupts active save buffer (`UAT-010`, P0 Release Blocker):** [`buildLoadMPDSceneTransition`](../../../frontend/src/state/verifiedDocumentSlice.ts) (`lines 704–720`) treats `Open model…` identically to live source-editor typing: when `parseMPDDocument` throws, it returns `ok: false` **with** a mutating patch (`mpdText: rawMpdText`, `mutationSeq + 1`, `...CLEAR_VERIFICATION_FIELDS`), which [`loadMPDScene`](../../../frontend/src/state/useStudioStore.ts) (`lines 493–495`) applies unconditionally after [`openModelDocument`](../../../frontend/src/state/useStudioStore.ts) (`lines 415–416`) and [`DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx) (`line 309`) have already mutated `lockedInstanceIds` and `activeHandleRef`. Rejecting malformed `.ldr` text left the prior 87-piece `airplane_tabletop_87.mpd` visible in the viewport and title bar while `Save` downloaded the rejected 3-line text under the airplane's name.
   - **Starter sync race & competing-writer ambiguity (`UAT-003`, P0 Data-Loss Bug, `App. A Z1.2`):** On fresh tab boot, [`StudioApp.tsx`](../../../frontend/src/StudioApp.tsx) (`lines 166–225`) fires `syncSeq=1` (`INITIAL_STARTER_MPD` with `expected_base_revision: 'EXPECT_SCENE_ABSENT'`). Opening `after-restart.mpd` (`94` pieces) before `syncSeq=1` resolves leaves `lastKnownServerRevision` at `'EXPECT_SCENE_ABSENT'` while the server commits `syncSeq=1`. `syncSeq=2` receives `HTTP 409`, fetches `/state` (`5`-piece starter), and calls `loadMPDScene(stateJson.stamped_mpd_text)` — turning the 94-piece airplane into 5 starter bricks saved as `after-restart.mpd`. Conversely (`App. A Z1.2`), blindly reposting a captured local snapshot after any `409` + `GET` would overwrite a **genuine competing writer's** revision or discard local edits made while `GET /state` was pending; auto-retry must occur **only** when the client proves the server revision is its own superseded starter write and local `(mpdText, mutationSeq, documentFilename)` has not changed.
   - **F5 refresh loses document identity and dirty guard (`UAT-011`, P1, `App. A Z1.2`):** Only `mixer_studio_scene_id` is persisted in `sessionStorage` ([`verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts), `line 265`). Refresh resets `documentFilename` to `'courtyard_keep.ldr'` and `isDirty` to `false`, bypassing `unsaved-changes-guard`. Moreover, if `sessionStorage` quota is exhausted, a metadata-only envelope must verify content SHA-256 against `/state` before restoring filename, verification, or clean status so old names never attach to unrelated bytes.
   - **Generated builds keep prior/starter filename (`UAT-001`, P1, `App. A Z1.1`):** [`applyCertifiedJobResult`](../../../frontend/src/state/useStudioStore.ts) (`lines 498–543`) never updates `documentFilename` or detaches `activeHandleRef` on fresh builds, exporting `courtyard_keep.mixer.zip` (and risking overwriting a previously opened file on disk if a writable handle was active).

2. **Seam 2 — Pre-Auth Asset Leakage & Poisoned `PartGeometryLoader` Lifecycles (`UAT-012`, `UAT-006`, `App. A Z2`):**
   - [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) (`lines 308–309`) initializes `authRequired: false, authenticated: true` **before** `fetchStudioAuthStatus()` resolves, while [`StudioViewport`](../../../frontend/src/components/StudioViewport.tsx) mounts behind the `--auth-token` unlock modal ([`StudioApp.tsx`](../../../frontend/src/StudioApp.tsx), `lines 332, 403`) and [`PartGeometryLoader`](../../../frontend/src/core-viewer/three/PartGeometryLoader.ts) (`line 40`) immediately fires `this.initPromise = this.initialize()` (`GET /api/parts/ldconfig`).
   - On `--auth-token` (`HTTP 401`) or offline drops (`UAT-006`), `this.initPromise` permanently rejects, `THREE.Cache` retains failed entries, `clearCache()` clears only `this.geometryCache`, [`PartsFileManager.ts`](../../../frontend/src/core-viewer/ldraw/PartsFileManager.ts) (`line 50`) uses bare `fetch()`, and late rejections from superseded loader instances are not epoch-isolated.

3. **Seam 3 — Conflated Stock/Reference State & Unseparated Photo Relief Features (`UAT-004`, `UAT-008`, `UAT-005`, `App. A Z3`):**
   - **Stock clobbered by media selection while `EXTENDED_1` is the store default (`UAT-004`, P1):** Fresh stores initialize `workflowMode: 'EXTENDED_1'` (`400-pc` finite kit, [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) `line 297`). Because `StudioWorkflowMode` packs **Inventory Scope** (`400-pc` / custom CSV vs. `All parts`) and **Reference Input** (`None` vs. `Photo` vs. `3D Mesh`) into one enum, selecting `All parts` (`'EXTENDED_2'`) and then uploading a photo ([`PhotoComparisonPanel.tsx`](../../../frontend/src/panels/PhotoComparisonPanel.tsx) `line 22`: `setWorkflowMode('EXTENDED_3')`) silently flips [`buildInventorySnapshotPayload`](../../../frontend/src/state/verifiedDocumentSlice.ts) (`line 292`) back to `10698-nested-400`.
   - **Reference identity lost across tabs (`UAT-008`, P2):** [`GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) (`lines 204, 358`) unmounts uncontrolled `<input type="file">` nodes across tab switches without storing filenames in `useStudioStore`.
   - **Teapot spout, handle opening & ceramic colours (`UAT-005`, P1/P2, `App. A Z3`):** Beyond `UAT-004`'s silent `400-pc` stock flip, [`reconstruct_field_from_single_image`](../../../src/mixer_architect/perception/field_adapters.py) (`lines 308–350`) clamps horizontal resolution to `nx_cols = 14` (`7` studs) regardless of aspect ratio and welds a full-span `span_x × 50 × 16 LDU` base slab from `min(occupied_x)` (spout tip) to `max(occupied_x)` (handle rim). Evaluation must score **spout overhang**, **handle loop opening** (verifying the loop interior is not filled solid), and **ceramic colour accuracy** separately across front and side views, attributing colour shortfall to finite stock **only** when kit-palette oracle `ΔE_00` proves the kit lacks matching hues.

4. **Seam 4 — `"castle"` Serialized Trace Re-Certification, Tower Pillars, Failed-Snapshot Retry & Motion Specificity (`UAT-002`, `UAT-009`, `App. A Z4`):**
   - **Empirical discovery & contract precision on `"castle"` (`UAT-002`, P1):**
     1. *400-pc kit (`10698-nested-400`, `CALIBRATED`, `TABLE_FRICTION_ONLY`):* `plan-0-h0_calibrated_envelope` `(15, 15, 48)` **already passes all 8 certificates and `P1`** inside [`portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) (`lines 517–533`), then fails at final re-sealing in [`route_a_workflow.py`](../../../src/mixer_architect/workflows/route_a_workflow.py) (`line 280`) / [`final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py) (`line 270`) with `prefix_mechanics=FAIL` because `execution_trace` is omitted. As [Appendix A (`Z4`)](#appendix-a--independent-assessment-26-november-2026) notes, `VersionedCertificateArtifact` ([`independent_verifier.py`](../../../vendor/topo_brick/evaluation/independent_verifier.py) `line 523`) exposes **`execution_operations`** (not `.execution_trace`): `Z4.1` must carry the winning candidate's typed `ExecutionTrace` to final certification **and** validate/reconstruct `ExecutionTrace` from `cert_art.execution_operations` when re-certifying serialized overrides, rejecting mismatched traces!
     2. *Open catalog (`OPEN_CATALOG`, `CALIBRATED`, `TABLE_FRICTION_ONLY`):* [`portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) (`line 414`) sets `support_policy="none"` whenever `compiled.openings` exist (`main_gate`), even though `forbidden_support_boxes=forbidden_tb` (`line 412`) already keeps pillars out of gate passages. Both inventories must reach **`TerminalStatus.SUCCEEDED`** with gate clearance and stock limits independently verified.
     3. *Snapshot-bound retry (`StudioStatusBanner.tsx:220–231`):* Budget retry must compare and mutate against the **failed job's recorded settings snapshot** (even if the user changed tabs/controls afterward) so Retry never re-submits identical settings.
   - **Motion refusal vs. static gearbox control (`UAT-009`, P2, `App. A Z4`):** [`MOTION_PATTERNS`](../../../src/mixer_architect/intent_interpretation.py) (`lines 38–42`) misses `"motorised"`, `"gearbox"` mechanisms, and `"moving gears"`, and `StudioStatusBanner.tsx` renders no banner for `UNSUPPORTED_CAPABILITY`. Fixes must refuse functional motion while pairing tests with an **explicitly static gearbox display control** so `"gearbox"` is never blanket-banned as a static noun.

5. **Seam 5 — Blinded Study 3D Geometry Instrument & Reproducible Sign-Off Harness (`UAT-007`, `App. A Z5`):**
   - [`_build_interactive_trial_html`](../../../scripts/build_blinded_recognition_pack.py) (`lines 163–189`) draws `26×16` 2D rectangles instead of recursive `.dat` 3D meshes, while its existing two-stage instrument ([`usability-study-protocol.md`](../../assessments/usability-study-protocol.md) `§2.2` & [`score_blinded_responses.py`](../../../scripts/score_blinded_responses.py)) locks `verbatim_free_text` in Stage 1, reveals `Intended category` in Stage 2, and records `expectation_match_1_to_5` (`1–5`). `Z5` upgrades the canvas to self-contained 3D `.dat` WebGL geometry **preserving that exact two-stage instrument**, fixes CLI/MARC/E2E/wheel commands (`ai-ldraw-mixer serve`, `benchmarks/run_marc_suite.py`, `pytest -q tests/e2e tests/e2e_studio`, `V4` + `W5`), and provides a runnable `1440` & `768` Chromium/Firefox UAT matrix.

---

## 2. Target Remediation Architecture (`Rev 2`, `Phases Z0–Z5`)

```mermaid
flowchart TD
    Z0["Phase Z0: Behavioral Baseline Reproducers on 2be2e16 (Saved-Bytes Gates First)"]
    Z1["Phase Z1: Atomic Open, Writer-Verified 409 Sync, Hash-Gated Refresh & Naming (UAT-010, 003, 011, 001)"]
    Z2["Phase Z2: Pre-Auth Request Gate & Epoch-Isolated LDraw Loader Recovery (UAT-012, UAT-006)"]
    Z3["Phase Z3:EXTENDED_1-Default Orthogonal Stock/Media & 3-Feature Teapot Relief (UAT-004, 008, 005)"]
    Z4["Phase Z4: Typed/Serialized Trace Re-Seal, Castle SUCCEEDED, Snapshot Retry & Motion (UAT-002, 009)"]
    Z5["Phase Z5: 3D WebGL Blinded Pack (Preserved Protocol) & Runnable 1440/768 Chromium+Firefox Sign-Off (UAT-007)"]

    Z0 --> Z1
    Z1 --> Z2
    Z1 --> Z3
    Z1 --> Z4
    Z2 --> Z5
    Z3 --> Z5
    Z4 --> Z5
```

### Non-Negotiable Guardrails & Module LOC Ceiling Plan

All phases enforce existing boundary and hygiene tests ([`test_y5_kernel_contract_and_restart_recovery.py`](../../../tests/architect/test_y5_kernel_contract_and_restart_recovery.py), [`test_v4_docs_and_cli_smoke.py`](../../../tests/remediation/test_v4_docs_and_cli_smoke.py), and [`test_w5_packaging_photo_metrics_and_docs.py`](../../../tests/remediation/test_w5_packaging_photo_metrics_and_docs.py)):

| Guarded Boundary / Ceiling | Baseline (`2be2e16`) | Target (`v0.8.1`) | Allocation Strategy in `Rev 2` |
| :--- | :---: | :---: | :--- |
| `vendor/topo_brick/` (`v5.4.1`) | `80` files, `0` local edits | `80` files, `0` local edits | Zero edits in `vendor/topo_brick/`; trace reconstruction from `execution_operations` lives in `kernel_adapter.py`. |
| [`planner/portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) | `920 / 950` LOC | `<= 940 / 950` LOC | Keep `forbidden_tb`-guarded `minimal_permanent_pillars`, conservative `H1` fallback, and typed trace attachment surgical (`~16` LOC net). |
| [`verification/final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py) | `744 / 950` LOC | `<= 775 / 950` LOC | Parse `certificate_override_json` early and delegate `execution_operations -> ExecutionTrace` reconstruction/validation to `kernel_adapter.py`. |
| [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) | `700 / 800` LOC | `<= 755 / 800` LOC | Extract tab-envelope SHA-256 hydration, starter-write identity, and filename slugging into `frontend/src/state/documentEnvelope.ts`. |
| [`frontend/src/panels/GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) | `644 / 650` LOC | `<= 590 / 650` LOC | Extract photo/mesh attachment controls & persistent filename pills into `frontend/src/panels/ReferenceAttachmentControl.tsx`. |
| `frontend/dist/` == `static_ui/` | Byte-identical | Byte-identical | Rebuild `npm run build`, mirror into `src/mixer_studio_server/static_ui/`, and verify both `V4` and `W5` wheel closures. |
| Study & Physics Honesty | `"UNMEASURED"` / `"UNKNOWN"` | `"UNMEASURED"` / `"UNKNOWN"` | Preserve Stage 1 free-text -> Stage 2 `1–5` expectation instrument; keep `human_recognition_status: "UNMEASURED"` until participants run. |

---

## 3. Complete `UAT-001`–`UAT-012` Assessment & `Rev 2` Traceability Matrix

| UAT ID | Priority & Appendix Ref | Summary of UAT Defect | Verified Code Root Cause (`2be2e16`) | Phase | Automated Gate | Candidate UAT Closure Evidence |
| :--- | :---: | :--- | :--- | :---: | :--- | :--- |
| **`UAT-010`** | **P0 (Blocker)** · `App. A Z0–Z1` | Rejected `Open model…` overwrites prior document's saved source while keeping prior title & 3D scene | [`verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts) `L704–720` returns mutating patch on parse error; [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) `L415,493` & [`DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx) `L309` mutate state/handle pre-validation | `Z1.1` | `Gate Z1` (clean + dirty + post-restart `Open -> Save -> Disk -> Reopen` byte identity) | Chromium + Firefox byte check on saved `.mpd` + fresh-context reopen; native macOS dialog tracked separately |
| **`UAT-003`** | **P0 (Data Loss)** · `App. A Z1.2` | Opening `.mpd` in fresh tab after restart races starter sync (`409`) and overwrites 94-pc model with 5-pc starter | [`StudioApp.tsx`](../../../frontend/src/StudioApp.tsx) `L202–225` handles `409` on `EXPECT_SCENE_ABSENT` by loading starter `/state` over `after-restart.mpd` | `Z1.2` | `Gate Z1` (delayed-response tests for own-starter race vs. competing-writer `CONFLICT` stop) | `restart` journey (`94/94` bricks + saved bytes == `restart-original.mpd` + competing writer preserved) |
| **`UAT-011`** | **P1 (Data Loss)** · `App. A Z1.2` | Browser F5 refresh loses opened filename (`courtyard_keep.ldr`) and dirty `*` flag, skipping unsaved-changes guard | [`verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts) `L265` persists only `sceneId`; [`StudioApp.tsx`](../../../frontend/src/StudioApp.tsx) `L219` loads `/state` with `recordHistory: false` | `Z1.2` | `Gate Z1` (content-SHA-gated refresh under normal + quota-exhausted storage + cancel Open -> Save edit) | `dirty-refresh` (`airplane_tabletop_87.mpd *` + cancel replacement + saved edit bytes verified) |
| **`UAT-012`** | **P0 (Auth Blocker)** · `App. A Z2` | `--auth-token` login leaves starter & opened models at `Loaded 0 of 87`; `Retry display` fails until reload | [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) `L309` starts `authenticated: true`; [`PartGeometryLoader.ts`](../../../frontend/src/core-viewer/three/PartGeometryLoader.ts) `L40` caches rejected `initPromise` on `401`; [`PartsFileManager.ts`](../../../frontend/src/core-viewer/ldraw/PartsFileManager.ts) `L50` uses bare `fetch` | `Z2.1` | `Gate Z2` (`0` pre-login `/api/parts/*` requests + `serve --auth-token` login -> `5/5` -> `87/87` without reload) | `auth` journey at `1440` & `768` (`0` unauthorized part requests + `Loaded 87 of 87`) |
| **`UAT-006`** | **P1 (Resilience)** · `App. A Z2` | Offline drop during build -> `Retry status check` recovers result (`0 of 94`), instead of rendering `94 of 94` | Poisoned `PartGeometryLoader` / `THREE.Cache` entries and stale loader callbacks are not epoch-isolated or evicted upon reconnect | `Z2.2` | `Gate Z2` (cold + warm cache offline reconnect, retained `job_id`, part-match & visible frame capture) | `disconnect` journey (`same job_id` + `Loaded 94 of 94` + visible frame PNG) |
| **`UAT-001`** | **P1 (UX / Trust)** · `App. A Z1` | Generated builds keep starter/prior title `courtyard_keep.ldr` and export `courtyard_keep.mixer.zip` | [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) `L498–543` never updates `documentFilename` or detaches `activeHandleRef` on fresh builds | `Z1.3` | `Gate Z1` (starter + already-named doc -> fresh build vs. edit/repair save-target & CLI `verify` check) | Generate from starter & from opened file (prior disk file untouched; `<slug>.mixer.zip` passes CLI `verify`) |
| **`UAT-004`** | **P1 (Trust)** · `App. A Z3` | Selecting `All parts` then uploading a photo silently switches stock back to `400-pc` (`10698-nested-400`) | [`PhotoComparisonPanel.tsx`](../../../frontend/src/panels/PhotoComparisonPanel.tsx) `L22` sets `workflowMode = 'EXTENDED_3'`, overriding `'EXTENDED_2'` in [`verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts) `L292` | `Z3.1` | `Gate Z3` (`EXTENDED_1` default preserved + `(400-pc, All parts, Custom CSV) × (Text, Photo, Mesh)` + reopened ledger) | `photo-stock` + custom CSV round-trip (`submitted` & `reopened` bundle ledgers match) |
| **`UAT-008`** | **P2 (UX)** · `App. A Z3` | Photo/3D mesh filename disappears (`"No file chosen"`) after switching `Build -> Settings/Inspect -> Build` | [`GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) `L204,358` unmounts uncontrolled `<input type="file">` without store state | `Z3.1` | `Gate Z3` (photo + mesh filename & selection persistence across all 3 workspace tabs) | `mesh-tab` & photo tab round-trip at `1440` & `768` |
| **`UAT-005`** | **P1/P2 (Quality)** · `App. A Z3` | `teapot` photo build is a narrow multi-color slab lacking recognizable spout, handle opening & ceramic colours | Compounded `UAT-004` stock flip + [`field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py) `L309` `nx_cols=14` width clamp + `L341–346` full-span base slab filling spout/handle underside | `Z3.2` | `Gate Z3` (same crop/camera `400-pc` vs. `OPEN_CATALOG` front+side PNGs; separate spout, handle-hole & `ΔE_00` scores; oracle-gated notice) | Operator visual + metric review of retained front/side `teapot` renders under `All parts` & `400-pc` |
| **`UAT-002`** | **P1 (Synthesis + UX)** · `App. A Z4` | `"castle"` exhausts budget at `Standard` (`400-pc` & `All parts`); `"Retry at standard size"` repeats identical failed run | (1) [`route_a_workflow.py`](../../../src/mixer_architect/workflows/route_a_workflow.py) `L280` omits trace on re-seal (`VersionedCertificateArtifact` stores `execution_operations`); (2) [`portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) `L414` disables pillars when `openings` exist; (3) [`StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx) `L224` retries `'CALIBRATED'` blindly | `Z4.1` | `Gate Z4` (`"castle"` `SUCCEEDED` + independent verify + gate clearance + stock limits + mismatched-trace rejection + snapshot-diff retry) | `kit` (`"castle"` `SUCCEEDED` on `400-pc` & `All parts`) + `budget-retry` (submitted retry differs after tab/control edits) |
| **`UAT-009`** | **P2 (Guidance)** · `App. A Z4` | `"fully working motorised gearbox with moving gears"` omits motion limit and suggests photo/mesh as if moving | [`intent_interpretation.py`](../../../src/mixer_architect/intent_interpretation.py) `L38–42` misses `motorised`/`moving gears`; [`StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx) lacks `UNSUPPORTED_CAPABILITY` banner | `Z4.2` | `Gate Z4` (working-gearbox motion refusal paired with explicitly static gearbox positive control) | `unsupported` + static-gearbox control journey |
| **`UAT-007`** | **P1 (Study Blocker)** · `App. A Z5` | Blinded rotatable recognition pack renders flat `26×16` 2D `<canvas>` rectangles instead of 3D brick geometry | [`build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py) `L163–189` draws 2D rectangles without submodels, rotations, or `.dat` meshes | `Z5.1` | `Gate Z5` (3D `.dat` WebGL parity with Studio + occluded-feature orbit reveal + preserved Stage 1/Stage 2 protocol + `0` pre-lock hints) | Side-by-side Studio vs. offline trial inspection (`human_recognition_status` kept `"UNMEASURED"`) |

---

## 4. Phased Implementation Specifications & Blocking Exit Gates (`Rev 2`)

### Phase Z0 — Behavioral Pre-Change Reproducer Harness on `2be2e16` (`RED` Baseline Lock)

**Objective (`App. A Z0`):** Establish executable baseline reproducers against **unmodified `2be2e16`** using **only** existing public APIs, store methods, and UI selectors (zero imports of unimplemented helpers; a `SyntaxError`, `ImportError`, or TypeScript compile error **invalidates** `Gate Z0`). Every test must execute the user/API action and fail strictly on its behavioral `AssertionError`, recording `{ action, expected_observable, baseline_observed }` with saved-document byte corruption (`UAT-010`, `UAT-003`) tested first:

1. **Frontend Behavioral Reproducer Suite (`frontend/src/__tests__/uat26NovRegressions.test.ts`):**
   - `repro_uat010_rejected_open_corrupts_saved_mpd_bytes`: Opens `airplane_tabletop_87.mpd`, calls existing `openModelDocument('bad.ldr', '1 15 0 0 0 1 0\nmalformed')`, and asserts `useStudioStore.getState().mpdText` still equals the stamped 87-piece airplane bytes (*baseline observable on `2be2e16`: fails because `mpdText` becomes `'1 15 0 0 0 1 0\nmalformed'` while `documentFilename` stays `'airplane_tabletop_87.mpd'`*).
   - `repro_uat003_aborted_starter_sync_409_overwrites_opened_airplane`: Mounts `StudioApp` with delayed `POST /api/session/{sceneId}/sync` (`syncSeq=1`), opens `after-restart.mpd` (`94` pieces), resolves `syncSeq=1` (`200`) so `syncSeq=2` receives `409` and `GET /state` returns the `5`-piece starter, and asserts `mpdText` retains `94` pieces (*baseline observable: fails with `5` starter pieces*).
   - `repro_uat011_refresh_loses_filename_and_dirty_guard`: Opens `airplane_tabletop_87.mpd`, edits `1` brick (`isDirty === true`), re-initializes store in the same `sessionStorage` tab context, and asserts `documentFilename === 'airplane_tabletop_87.mpd'` and `selectIsDocumentDirty(state) === true` (*baseline observable: resets to `'courtyard_keep.ldr'` and `false`*).
   - `repro_uat001_generated_job_retains_courtyard_keep_filename`: Calls existing `applyCertifiedJobResult(...)` for a fresh `"airplane"` `ArchitectResult` and asserts `documentFilename` updates from `'courtyard_keep.ldr'` (*baseline observable: remains `'courtyard_keep.ldr'`*).
   - `repro_uat004_photo_upload_flips_open_catalog_to_400pc`: Selects `All parts` (`setWorkflowMode('EXTENDED_2')`), simulates photo upload handler (`PhotoComparisonPanel`), and asserts `buildInventorySnapshotPayload(getState()).mode === 'OPEN_CATALOG'` (*baseline observable: flips to `'FINITE_COLORED'` / `'10698-nested-400'`*).
   - `repro_uat008_tab_switch_drops_uploaded_mesh_and_photo_filename`: Uploads mesh/photo in `Build`, switches `activeWorkspaceTab` to `'settings'` then `'build'`, and asserts visible filename indicator remains rendered (*baseline observable: input resets to empty*).
   - `repro_uat012_and_uat006_loader_401_permanently_poisons_retry`: Mocks `401` on initial `/api/parts/ldconfig`, then `200` after login + `clearCache()`, and asserts `loadPartGeometry('3001.dat', 4)` succeeds (*baseline observable: rejects with `'Failed to initialize loader'`*).
   - `repro_uat002_standard_preset_retry_resubmits_identical_calibrated_preset`: Renders `StudioStatusBanner` on `NO_CERTIFIED_RESULT_WITHIN_BUDGET` with `scalePreset === 'CALIBRATED'` and asserts clicking the primary retry CTA changes the submitted request settings (*baseline observable: calls `onRetryBuildWithPreset('CALIBRATED')` unchanged*).

2. **Backend Behavioral Reproducer Suite (`tests/remediation/test_z0_uat_26nov_reproducers.py`):**
   - `test_uat002_castle_400pc_and_open_catalog_calibrated_tabletop_succeeded`: Invokes `execute_route_a_workflow` on `"castle"` (`scale_preset="CALIBRATED"`, `foundation_policy=TABLE_FRICTION_ONLY`) under both `10698-nested-400` and `OPEN_CATALOG`, requiring **`TerminalStatus.SUCCEEDED`** (`P1` passed, `main_gate` unobstructed, `verify_certificate_independently` passed) (*baseline observable: both return `NO_CERTIFIED_RESULT_WITHIN_BUDGET`*).
   - `test_uat005_teapot_spout_handle_opening_and_palette`: Invokes `execute_route_b_orchestration` on `marc4c_01_teapot.jpg` under `OPEN_CATALOG` and `10698-nested-400`, asserting separate spout overhang, non-filled handle loop opening, and ceramic `ΔE_00 <= 12.0` on `OPEN_CATALOG` (*baseline observable: `140 LDU` width clamp + full-span `z=0..16 LDU` base slab bridges underside*).
   - `test_uat009_working_gearbox_refused_while_static_gearbox_allowed`: Tests `"fully working motorised gearbox with moving gears"` (`FUNCTIONAL_MOTION_UNSUPPORTED` -> `UNSUPPORTED_CAPABILITY`) alongside `"static decorative gearbox sculpture with fixed non-moving gears"` (`!= FUNCTIONAL_MOTION_UNSUPPORTED`) (*baseline observable: working gearbox returns `UNSUPPORTED_SUBJECT` omitting motion scope*).
   - `test_uat007_blinded_rotatable_pack_3d_webgl_and_preserved_protocol`: Runs `build_blinded_recognition_pack` and asserts rotatable HTML uses 3D WebGL `.dat` geometry (`0` `fillRect` `26, 16` placeholders) while preserving `verbatim_free_text` + `expectation_match_1_to_5` (*baseline observable: contains 2D `ctx.fillRect(p.sx - 13, p.sy - 8, 26, 16)`*).

- **Gate Z0 (Blocking Pre-Implementation Gate):** Every test in `uat26NovRegressions.test.ts` and `test_z0_uat_26nov_reproducers.py` compiles cleanly on `2be2e16` and fails strictly on its documented behavioral `AssertionError`, recorded in the Phase Z0 execution log before any `Z1–Z5` production edit.

---

### Phase Z1 — Saved-Document Integrity, Writer-Verified Sync, Hash-Gated Refresh & Naming (`UAT-010`, `UAT-003`, `UAT-011`, `UAT-001`)

#### Z1.1 Side-Effect-Free Atomic Open & Full `Open -> Save -> Disk -> Reopen` Verification (`UAT-010` — P0 Release Blocker)
- **Files:**
  - `frontend/src/state/documentEnvelope.ts` *(new pure helper module)*
  - [`frontend/src/state/verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts)
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - [`frontend/src/components/DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx)
- **Design (`App. A Z1`):**
  1. Separate **Live Source-Editor Typing (`applyEditorSourceChange`)** from **Atomic Document Open (`validateAndBuildOpenDocumentTransition`)**:
     - `validateAndBuildOpenDocumentTransition` pre-stamps (`ensureDeterministicInstanceTags`) and runs `parseMPDDocument` (plus `.mixer.zip` / loose-triad validation) **before** constructing any store patch.
     - On any parse or bundle error, return `{ ok: false, error }` and set **only** `fileErrorMsg` — leaving `mpdText`, `parsedDoc`, `documentFilename`, `documentOrigin`, `mutationSeq`, `lastSavedMutationSeq`, `lockedInstanceIds`, `verifiedBundleComponents`, `certifiedBundleResultForExport`, and `activeHandleRef.current` **100% unchanged**.
  2. Remove the pre-validation `set({ lockedInstanceIds: ... })` mutation in [`useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts) (`lines 415–416`), and bind `activeHandleRef.current = writableHandle` in [`DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx) (`line 309`) **strictly after** `await openModelDocument(...)` returns `true`.

#### Z1.2 Writer-Identified `409` Resolution & Content-Hash-Verified Refresh Recovery (`UAT-003`, `UAT-011`, `App. A Z1.2`)
- **Files:**
  - `frontend/src/state/documentEnvelope.ts`
  - [`frontend/src/state/verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts)
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - [`frontend/src/StudioApp.tsx`](../../../frontend/src/StudioApp.tsx)
  - [`frontend/src/components/StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx)
- **Design (`App. A Z1.2`):**
  1. **Eliminate Starter Overwrite Without Clobbering Competing Writers (`UAT-003`):**
     - Probe `GET /api/session/{sceneId}/state` on tab startup **before** seeding `INITIAL_STARTER_MPD`, and skip starter seeding entirely if `userHasEditedOrOpenedScene || documentOrigin !== 'starter' || mutationSeq > 0`.
     - When this tab *does* issue an initial starter sync, record `inFlightStarterStampedSha256 = sha256(stampedStarterMpd)`. For every subsequent sync, capture `(capturedMpdText, capturedMutationSeq, capturedFilename)` at dispatch time.
     - If `POST /api/session/{sceneId}/sync` returns `HTTP 409` while `initialExpectedRev === 'EXPECT_SCENE_ABSENT'`:
       - Fetch `GET /api/session/{sceneId}/state`.
       - **Automatic CAS Retry (`expected_base_revision = stateJson.scene_revision`) is permitted ONLY when ALL THREE hold:**
         1. `thisTabIssuedStarterSync === true`,
         2. `sha256(stateJson.stamped_mpd_text) === inFlightStarterStampedSha256` (proving the server revision was written by **this tab's own superseded starter write**, never another tab/process!), **and**
         3. current store `(mpdText, mutationSeq, documentFilename)` still equals `(capturedMpdText, capturedMutationSeq, capturedFilename)` (no edit or open happened while `GET /state` was pending!).
       - **If local state changed while `GET /state` was pending:** Discard the stale sync attempt and let the newer `syncSeq` evaluate against `stateJson.scene_revision` (if starter-matched) without losing the newer edit.
       - **If `stateJson.stamped_mpd_text` does NOT match this tab's starter write (genuine competing writer on `sceneId`):** **Never** overwrite the server and **never** overwrite local `mpdText`! Transition `sessionSyncState` to `'CONFLICT'` (`STALE_REVISION_CONFLICT`, preserving [`test_y5_live_restart_recovery.py`](../../../tests/e2e/test_y5_live_restart_recovery.py) Journey C), retain `competingServerRevision = stateJson.scene_revision`, and surface an explicit conflict banner offering **"Save local copy As…"** (`DocumentBar` download/save-as) and **"Load server version"**.
  2. **Content-Identity-Conditional F5 Refresh Recovery (`UAT-011`):**
     - Persist `mixer_studio_tab_envelope_v1:${sceneId}` in `sessionStorage` containing `{ schemaVersion: 1, contentSha256, mpdText (optional on quota overflow), documentFilename, documentOrigin, isDirty, userHasEditedOrOpenedScene, lockedInstanceIds, workflowSettings, verifiedMeta }`.
     - On store hydration (F5 refresh):
       - **Inline `mpdText` present:** Verify `sha256(envelope.mpdText) === envelope.contentSha256` before restoring `documentFilename`, `isDirty` (`mutationSeq = envelope.isDirty ? 1 : 0, lastSavedMutationSeq = 0`), `lockedInstanceIds`, and `verifiedMeta`.
       - **Quota-exhausted metadata-only fallback (`mpdText === null`):** Fetch `GET /api/session/{sceneId}/state` and compute `serverSha256 = sha256(stateJson.stamped_mpd_text)`. Restore `documentFilename`, `verifiedMeta`, and clean status **only if `serverSha256 === envelope.contentSha256`**! If `/state` is absent or `serverSha256 !== envelope.contentSha256`, **do not** attach the old filename or `Verified` badge to mismatched bytes; mark recovery incomplete via a visible banner (`"Session storage was full during refresh; verify recovered model before saving"`), mark any recovered server geometry dirty/unverified under a `recovered-<filename>` copy name, and preserve all recoverable bricks.

#### Z1.3 Subject-Based Naming on Fresh Builds vs. Preserved Target on Edits/Repairs (`UAT-001`, `App. A Z1`)
- **Files:**
  - `frontend/src/state/documentEnvelope.ts`
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - [`frontend/src/components/DocumentBar.tsx`](../../../frontend/src/components/DocumentBar.tsx)
  - [`src/mixer_architect/planner/portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) & [`src/mixer_architect/perception/field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py)
- **Design:**
  1. **Fresh Build (`existing_mpd_text == null`, i.e., Route A / Route B new generation — whether launched from starter OR from an already-named opened document):**
     - Derive deterministic `<slug>.mpd` (`airplane.mpd`, `gable_cottage.mpd`, `teapot.mpd`) from `recognized_subject_span` / `macro_template_id` / uploaded reference stem, set `documentOrigin: 'generated'`, **and detach `activeHandleRef.current = null` (`hasWritableFileHandle: false`)** so clicking `Save MPD` after generating a new build **never** overwrites the previously opened file on disk!
     - Align the exported `.mpd` root `0 FILE <slug>.ldr` header with `<slug>` before `verify_and_seal_final_artifact` seals the bundle so `.mpd`, `.cert.json`, `.sidecar.json`, and `<slug>.mixer.zip` agree end-to-end.
  2. **Transactional Edit or Structural Repair (`existing_mpd_text != null`, i.e., `IMPORTED_SCENE_EDIT` / `REPAIR_STABILIZE`):**
     - Preserve `documentFilename` and `activeHandleRef.current` so subsequent `Save MPD` writes back to the intended edited document.

- **Gate Z1 (Blocking Exit Gate — Saved Contents First):**
  1. **Rejected Open Full Path (`UAT-010`):** Tested on **both** a clean verified model and a dirty edited model, **both** pre-restart and **immediately post-restart**: capture active bytes before `Open`, reject malformed `.ldr` and malformed `.mixer.zip`, execute `Save MPD`, verify saved download **and** original on-disk file match pre-Open bytes `100%`, and reopen the saved file in a fresh browser context (`Loaded 87 of 87`).
  2. **Delayed Sync Races (`UAT-003`):** Tested with delayed responses on **both** (a) this tab's superseded starter write (`after-restart.mpd` `94` pieces wins on both client and server; saved file equals `94`-piece original) and (b) a competing external writer on `sceneId` (`CONFLICT` banner shown; client retains `94`-piece local work, server retains competing scene, `"Save local copy As…"` saves exact `94`-piece local file).
  3. **Hash-Gated Refresh & Unsaved Prompt (`UAT-011`):** Tested immediately after brick edit under normal `sessionStorage` **and** simulated `QuotaExceededError` (both matching and mismatched server bytes); verify `airplane_tabletop_87.mpd *`, trigger next `Open`, **cancel** `unsaved-changes-guard`, click `Save MPD`, and verify saved file contains the edit.
  4. **Fresh Generation vs. Edit Save Targets (`UAT-001`):** Open `airplane_tabletop_87.mpd`, generate fresh `"gable cottage"`, verify `DocumentBar` shows `gable_cottage.mpd`, `Download verified bundle` produces `gable_cottage.mixer.zip` passing standalone `ai-ldraw-mixer verify`, and `Save MPD` leaves `airplane_tabletop_87.mpd` on disk untouched; then open `airplane_tabletop_87.mpd`, run an imported edit, and verify `Save MPD` targets `airplane_tabletop_87.mpd`.

---

### Phase Z2 — Zero-Pre-Auth Asset Gate & Epoch-Isolated Reconnect Pipeline (`UAT-012`, `UAT-006`)

#### Z2.1 Pre-Auth Network Gate, Epoch-Isolated `PartGeometryLoader` & Credentialed Fetches (`UAT-012` — P0 Auth Blocker)
- **Files:**
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - [`frontend/src/StudioApp.tsx`](../../../frontend/src/StudioApp.tsx)
  - [`frontend/src/components/StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx)
  - [`frontend/src/core-viewer/three/PartGeometryLoader.ts`](../../../frontend/src/core-viewer/three/PartGeometryLoader.ts)
  - [`frontend/src/core-viewer/three/LDrawLoaderModule.ts`](../../../frontend/src/core-viewer/three/LDrawLoaderModule.ts)
  - [`frontend/src/core-viewer/ldraw/PartsFileManager.ts`](../../../frontend/src/core-viewer/ldraw/PartsFileManager.ts)
- **Design (`App. A Z2`):**
  1. **Zero Unauthorized Protected Requests While Auth Is Unresolved or Locked:**
     - Initialize `authBootChecked: false, authRequired: false, authenticated: false` in `useStudioStore` (fixing `authenticated: true` at `useStudioStore.ts:309`).
     - Gate **all** protected network calls (`/api/parts/ldconfig`, `/api/parts/*`, `/api/session/*`, `/api/architect/preflight`) behind `authBootChecked && (!authRequired || authenticated)` so `0` unauthorized `401` geometry/session requests fire while authentication is unresolved or locked!
  2. **Epoch-Isolated, Lazy, Self-Healing `PartGeometryLoader`:**
     - Remove eager `this.initPromise = this.initialize()` from `PartGeometryLoader.constructor()`.
     - Assign a monotonically increasing `private loaderEpoch = 0` incremented on every `clearCache()`.
     - Inside `ensureInitialized()`, capture `const myEpoch = this.loaderEpoch`. If `initialize()` rejects, mutate `this.initPromise = null; this.initialized = false; this.loader = null` **only if `this.loaderEpoch === myEpoch`** — guaranteeing a late rejection from a superseded pre-login or pre-disconnect loader **leaves the replacement loader completely usable** (`App. A Z2`)!
     - Upgrade `clearCache()` to increment `this.loaderEpoch++`, clear `this.geometryCache`, call `THREE.Cache.clear()`, and reset `this.loader = null; this.initPromise = null; this.initialized = false`.
  3. **Credentialed Same-Origin Requests Everywhere:**
     - Route [`PartsFileManager.ts`](../../../frontend/src/core-viewer/ldraw/PartsFileManager.ts) (`line 50`) through `studioFetch` and configure `LDrawLoader`'s `THREE.FileLoader` with `setWithCredentials(true)`.

#### Z2.2 Post-Login & Cold/Warm Offline Reconnect Recovery (`UAT-006`, `UAT-012`, `App. A Z2`)
- **Files:**
  - [`frontend/src/StudioApp.tsx`](../../../frontend/src/StudioApp.tsx)
  - [`frontend/src/components/StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx)
  - [`frontend/src/panels/JobMonitorController.ts`](../../../frontend/src/panels/JobMonitorController.ts)
- **Design:**
  1. When `authenticated` transitions `false -> true`, `StudioViewport` calls `clearPartGeometryCache()` and reconciles the active scene immediately so the starter (`Loaded 5 of 5`) and subsequent opened models (`Loaded 87 of 87`) draw without reload.
  2. When `Retry status check` resumes monitoring `statusDisconnectedJobId`:
     - Retain the **exact original `job_id`** (`statusDisconnectedJobId`), reset poisoned geometry caches (`clearPartGeometryCache()`), fetch terminal job state, apply its certified `.mpd`, and verify rendered instance poses/counts match that job's delivered `.mpd` under **both cold browser/Three caches and warm caches** (even if an earlier pre-disconnect asset request rejects late!).

- **Gate Z2 (Blocking Exit Gate):**
  1. **`serve --auth-token` E2E (`UAT-012`):** Launch `ai-ldraw-mixer serve --auth-token <test-token>`, record all `/api/*` network requests while the unlock modal is open, assert **`0` requests to `/api/parts/*` or `/api/session/*` pre-login**, unlock with `<test-token>`, assert starter reaches `Loaded 5 of 5` (`LOADED_COMPLETE`), then open `airplane_tabletop_87.mpd` and assert `Loaded 87 of 87` with `0` reloads.
  2. **Cold + Warm Reconnect & Late-Loader-Failure E2E (`UAT-006`):** Submit `"airplane"`, drop network mid-job (`DISCONNECTED`), exercise **both** cold-cache (no `.dat` cached yet) and warm-cache reconnects plus a simulated delayed pre-disconnect `.dat` failure arriving after `Retry status check`; assert retained `job_id` equals the submitted job, rendered parts match the job's `.mpd` (`Loaded 94 of 94`), and save the visible WebGL frame PNG.

---

### Phase Z3 — `EXTENDED_1`-Default Orthogonal Stock/Media State & 3-Feature Teapot Fidelity (`UAT-004`, `UAT-008`, `UAT-005`)

#### Z3.1 Separate `inventoryScope` from `referenceMode` While Preserving `EXTENDED_1` Store Default (`UAT-004`, `UAT-008`, `App. A Z3`)
- **Files:**
  - [`frontend/src/state/verifiedDocumentSlice.ts`](../../../frontend/src/state/verifiedDocumentSlice.ts)
  - [`frontend/src/state/useStudioStore.ts`](../../../frontend/src/state/useStudioStore.ts)
  - `frontend/src/panels/ReferenceAttachmentControl.tsx` *(new component extracted from `GenerativeArchitectPanel.tsx` so `GenerativeArchitectPanel.tsx` stays `< 590 / 650` LOC)*
  - [`frontend/src/panels/GenerativeArchitectPanel.tsx`](../../../frontend/src/panels/GenerativeArchitectPanel.tsx)
  - [`frontend/src/panels/PhotoComparisonPanel.tsx`](../../../frontend/src/panels/PhotoComparisonPanel.tsx)
- **Design (`App. A Z3`):**
  1. **Preserve `EXTENDED_1` (`400-pc` Finite Kit) Default While Separating Axes:**
     - Add orthogonal state fields to `useStudioStore` and `StudioWorkflowSettingsSnapshot`:
       - `inventoryScope: 'FINITE_KIT' | 'OPEN_CATALOG'` — **default `'FINITE_KIT'`** (matching current `workflowMode: 'EXTENDED_1'` default on `useStudioStore.ts:297` so existing default behavior is preserved!).
       - `referenceMode: 'NONE' | 'PHOTO' | 'MESH'` — **default `'NONE'`**.
     - Drive [`buildInventorySnapshotPayload`](../../../frontend/src/state/verifiedDocumentSlice.ts) (`line 292`) and `computeUiSettingsFingerprint` strictly from `inventoryScope` + `activeInventoryFormat` (`PRESET_SET` `10698-nested-400` vs. custom `REBRICKABLE_CSV` / `BRICKLINK_XML` / `DICT` when `inventoryScope === 'FINITE_KIT'`; `OPEN_CATALOG` when `inventoryScope === 'OPEN_CATALOG'`).
     - Selecting/uploading a Photo (`setReferenceMode('PHOTO')` in `PhotoComparisonPanel.tsx`) or 3D Mesh (`setReferenceMode('MESH')`) **never** alters `inventoryScope` or `activeInventoryFormat`!
  2. **Persistent Reference Filenames Across Tabs (`UAT-008`):**
     - Store `uploadedPhotoFilename`, `uploadedMeshFilename`, and `uploadedMeshUploadId` in `useStudioStore` and render `ReferenceAttachmentControl.tsx` with explicit filename badges (`data-testid="active-reference-badge"`) and `Clear` buttons that survive `Build <-> Settings <-> Inspect` tab switches.

#### Z3.2 Aspect-Proportional, Loop-Opening-Preserving Teapot Relief & Evidence-Gated Kit Palette Notice (`UAT-005`, `App. A Z3`)
- **Files:**
  - [`src/mixer_architect/perception/field_adapters.py`](../../../src/mixer_architect/perception/field_adapters.py)
  - [`frontend/src/components/StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx)
  - [`frontend/src/panels/PhotoComparisonPanel.tsx`](../../../frontend/src/panels/PhotoComparisonPanel.tsx)
- **Design (`App. A Z3`):**
  1. **Preserve Wide Aspect Ratio, Spout Overhang, and Interior Handle Loop Cutout (`field_adapters.py:308–355`):**
     - Scale horizontal grid columns proportionally with foreground aspect ratio (`aspect = cw / max(1, ch)` -> `nx_cols` up to `22` half-stud `10 LDU` columns = `220 LDU` width) and `nz_rows` (`14..18` plate rows) so spout, rounded body, and loop handle occupy distinct lateral stud zones.
     - Detect interior background holes (`scipy.ndimage.binary_fill_holes(fg_crop) & ~fg_crop`) inside the foreground bounding box (specifically the teapot's loop-handle aperture!) and **explicitly carve/forbid solid occupancy and support pillars** (`clearance_boxes` / `forbidden_support_boxes`) through interior silhouette cutouts so neither cell quantization nor pillar repair fills the handle loop solid!
     - Replace the full-span `span_x = (max_ix - min_ix + 1) * dx_cell` base plinth (`lines 341–346`) with grounding restricted **solely** to actual bottom-row (`z_row <= 1`) belly contact columns, keeping elevated spout and handle overhangs completely unbridged underneath.
  2. **Oracle-Backed Kit Palette Diagnosis Only (`App. A Z3`):**
     - Emit both `oracle_kit_palette_min_delta_e00` (best possible `CIEDE2000` achievable using hues present in the finite kit) and `open_catalog_oracle_min_delta_e00` in `reprojection_metrics`.
     - Display Studio's finite-kit palette notice + `"Rebuild with All parts"` CTA **strictly when `inventoryScope === 'FINITE_KIT'` AND `oracle_kit_palette_min_delta_e00 >= 12.0` AND `(oracle_kit_palette_min_delta_e00 - open_catalog_oracle_min_delta_e00) >= 5.0`** — attributing colour error to the kit **only** when the kit's available palette mathematically lacks matching hues!

- **Gate Z3 (Blocking Exit Gate):**
  1. **Stock × Media × Custom CSV Matrix (`UAT-004`, `UAT-008`):** Verify fresh store starts in `FINITE_KIT` (`EXTENDED_1`); run `(400-pc preset, All parts OPEN_CATALOG, Custom Rebrickable CSV) × (Text, Photo, 3D Mesh)` across `Build -> Settings -> Inspect -> Build` tab switches, asserting visible stock selection, visible reference filename, submitted `inventory_snapshot`, and the **reopened `.mixer.zip` bundle's `InventoryLedgerReport`** all agree `100%`.
  2. **Three-Feature Teapot Evaluation (`UAT-005`):** Compare the **same `marc4c_01_teapot.jpg` source, crop, and camera views** under `10698-nested-400` and confirmed `OPEN_CATALOG`, saving **front and side PNGs** for both and scoring separately:
     - **Feature 1 (Spout protrusion):** Unbridged lateral overhang above `z >= 16 LDU` (`0` plinth bricks beneath spout tip),
     - **Feature 2 (Handle opening):** Non-zero background through-hole inside the handle loop region in the front silhouette render (handle **not** filled solid),
     - **Feature 3 (Ceramic colours):** Warm neutral ceramic allocation (`source_photo_mean_delta_e00 <= 12.0` on `OPEN_CATALOG`) and kit-palette notice shown on `10698-nested-400` **only** when backed by `oracle_kit_palette_min_delta_e00` gap, while `MARC-4B` / `MARC-4C` pass with zero regressions.

---

### Phase Z4 — `"castle"` Trace Carry-Through & `SUCCEEDED`, Snapshot-Diff Retry & Motion Specificity (`UAT-002`, `UAT-009`)

#### Z4.1 Carry Typed Candidate Trace + Validate `execution_operations`, Achieve `"castle"` `SUCCEEDED` & Diff Retry Against Failed Job Snapshot (`UAT-002`, `App. A Z4`)
- **Files:**
  - [`src/mixer_architect/kernel_adapter.py`](../../../src/mixer_architect/kernel_adapter.py)
  - [`src/mixer_architect/contracts.py`](../../../src/mixer_architect/contracts.py)
  - [`src/mixer_architect/planner/portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py)
  - [`src/mixer_architect/workflows/route_a_workflow.py`](../../../src/mixer_architect/workflows/route_a_workflow.py)
  - [`src/mixer_architect/verification/final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py)
  - [`frontend/src/components/StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx)
  - [`frontend/src/StudioApp.tsx`](../../../frontend/src/StudioApp.tsx)
- **Design (`App. A Z4`):**
  1. **Typed Candidate `ExecutionTrace` Carry-Through + Validated `execution_operations` Reconstruction:**
     - `VersionedCertificateArtifact` ([`independent_verifier.py`](../../../vendor/topo_brick/evaluation/independent_verifier.py) `line 523`) serializes **`execution_operations: Tuple[Dict[str, Any], ...]`** (not `.execution_trace`).
     - Attach the winning candidate's runtime `execution_trace` (`PrivateAttr` `_execution_trace` on `CandidateResult` populated in `portfolio_search.py`) and pass it explicitly into `call_final_artifact_gate(..., execution_trace=best_exec_trace)` in `route_a_workflow.py:280`.
     - **Additionally**, add `KernelCapabilityAdapter.reconstruct_execution_trace_from_operations(execution_operations, placed_parts)` and invoke it inside `verify_and_seal_final_artifact` (`final_artifact_gate.py`) whenever `execution_trace is None and certificate_override_json is not None`:
       - Validate that `execution_operations` is non-empty under sequential profiles (`CERT_CORE_STATIC_BUILD` / `CERT_EMPIRICAL_STUD_CALIBRATED`), covers the exact `placed_parts` instance IDs/part IDs/poses (`1:1` bijection, zero extra/missing/mutated steps), and reconstructs a typed `ExecutionTrace` before `kernel.certify(...)` and `verify_certificate_independently(...)` run. If `execution_operations` mismatches `placed_parts` or fails prefix equilibrium, fail closed (`TRACE_OPERATIONS_MISMATCH` / `MANDATORY_CERT_FAILED: prefix_mechanics=FAIL`)!
  2. **Gate-Clearance-Safe Tower Support & Conservative `CALIBRATED` Fallback (`"castle"` -> `SUCCEEDED`):**
     - In `portfolio_search.py:414`, use `"support_policy": "minimal_permanent_pillars"` alongside `"forbidden_support_boxes": forbidden_tb` (`line 412`, which strictly protects `compiled.openings` such as `main_gate` from support pillars while allowing legal load-bearing support beneath tall corner watchtowers on `TABLE_FRICTION_ONLY`), with `repair_assembly(..., forbidden_support_boxes=forbidden_tb)` fallback if needed, plus a second deduplicated conservative plan (`H1`) under `scale_preset == "CALIBRATED"`.
     - Both `10698-nested-400` and `OPEN_CATALOG` builds of `"castle"` at `CALIBRATED` + `TABLE_FRICTION_ONLY` must achieve **`TerminalStatus.SUCCEEDED`** (resolving the `Rev 1` `Z0`/`Z4` `CERTIFIED_PARTIAL` discrepancy).
  3. **Failed-Job Snapshot-Bound Recovery CTA (`StudioStatusBanner.tsx`):**
     - Record `failedRequestSnapshot: { scalePreset, foundationPolicy, inventoryScope, inventorySnapshot }` on `lastTerminalJob` when `NO_CERTIFIED_RESULT_WITHIN_BUDGET` is recorded.
     - Compute the banner's primary recovery action **against `failedRequestSnapshot` AND current store controls** so even if the user switched to `Settings`/`Inspect` and tweaked controls after the failure, clicking the banner's Retry button applies and submits a deterministic setting strictly more conservative than (and never equal to!) `failedRequestSnapshot` (`MEGASTRUCTURE/MAX_HOLLOW_SHELL -> CALIBRATED`, `CALIBRATED/AUTO -> MINI`, `MINI + TABLE_FRICTION_ONLY -> CLUTCHED_BASEPLATE`, `MINI + CLUTCHED_BASEPLATE + FINITE_KIT -> OPEN_CATALOG`).

#### Z4.2 Functional-Motion Refusal Paired With Explicit Static Gearbox Control (`UAT-009`, `App. A Z4`)
- **Files:**
  - [`src/mixer_architect/intent_interpretation.py`](../../../src/mixer_architect/intent_interpretation.py)
  - [`frontend/src/components/StudioStatusBanner.tsx`](../../../frontend/src/components/StudioStatusBanner.tsx)
- **Design (`App. A Z4`):**
  1. Expand `MOTION_PATTERNS` (`intent_interpretation.py:38–46`) to detect mechanism-action phrases (`motori[sz]ed`, `clockwork`, `wind-up`, `working/functional ... gearbox/gears/winch/rotors/...`, `moving/spinning/rotating/turning/meshing + gears/blades/wheels/pistons/mechanisms/...`) **without** blanket-matching the bare noun `"gearbox"` when explicitly qualified as non-moving/static (e.g., `"static display gearbox"`, `"non-moving decorative gear sculpture"`).
  2. Route all `RequiredMotionMode.FUNCTIONAL_MOTION` requests (unless `accept_static_pose_substitute=True`) to `IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED` -> `TerminalStatus.UNSUPPORTED_CAPABILITY` with explicit static-certification scope copy and static-only `proposed_alternatives`, rendered prominently in `StudioStatusBanner.tsx` (`data-testid="banner-unsupported-capability"`).

- **Gate Z4 (Blocking Exit Gate):**
  1. **`"castle"` Full Verification (`UAT-002`):** `pytest` verifies `"castle"` (`CALIBRATED` + `TABLE_FRICTION_ONLY`) returns **`TerminalStatus.SUCCEEDED`** on both `10698-nested-400` and `OPEN_CATALOG`; standalone `verify_persisted_artifact_bundle` + `verify_certificate_independently` pass on the exported artifacts; `OPENING_PASSABILITY` (`main_gate`) and `0` bricks inside `forbidden_support_boxes` are verified; 5-bucket stock conservation (`0` overruns) passes; and an adversarial **mismatched-`execution_operations` certificate test** fails closed!
  2. **Tab-Edit-Resilient Retry Diff (`UAT-002`):** Automated Playwright/Vitest test fails a `CALIBRATED` job (`NO_CERTIFIED_RESULT_WITHIN_BUDGET`), switches `Build -> Settings -> Inspect -> Build` (including mutating controls back and forth), clicks the banner Retry CTA, and asserts the newly submitted `POST /api/architect/jobs` payload **strictly differs** from the failed job's `failedRequestSnapshot`.
  3. **Paired Gearbox Motion vs. Static Control (`UAT-009`):** Verify `"fully working motorised gearbox with moving gears"` returns `UNSUPPORTED_CAPABILITY` (`FUNCTIONAL_MOTION_UNSUPPORTED`) with visible `StudioStatusBanner` static-limit disclosure, while `"static decorative gearbox sculpture"` (with `--accept-static-pose` or uploaded static reference mesh/photo) is **not** refused as `FUNCTIONAL_MOTION_UNSUPPORTED`.

---

### Phase Z5 — 3D WebGL Blinded Recognition Pack (Preserved Protocol) & Reproducible Sign-Off (`UAT-007` + `UAT-001..012`)

#### Z5.1 Upgrade Blinded Rotatable Viewer to 3D `.dat` WebGL While Preserving Published Study Instrument (`UAT-007`, `App. A Z5.3`)
- **Files:**
  - [`scripts/build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py)
  - [`src/mixer_architect/verification/dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py) *(reuse official `.dat` mesh & `LDConfig.ldr` colour/edge extraction)*
- **Design (`App. A Z5.3`):**
  1. **True Recursive 3D `.dat` Mesh + Edge WebGL Viewer:**
     - Extract world-transformed 3D `.dat` triangle meshes and LDraw structural edge lines for every leaf in the scrubbed `.mpd` (resolving submodel hierarchies and `3×3` orientations via `parse_mpd_world_instances` + `dual_renderer`) and embed opaque binary/JSON geometry buffers (`0` part IDs, `0` `.dat` filenames, `0` subject strings, `0` external network fetches) into a self-contained WebGL (`gl.DEPTH_TEST`) viewer starting at Studio's exact `fov=45°`, `azimuth=215°`, `elevation=28°` NDC fit with pointer orbit, wheel zoom, and `"Reset view"`.
  2. **Preserve Exact Published Two-Stage Study Sequence & JSON Schema ([`usability-study-protocol.md`](../../assessments/usability-study-protocol.md) `§2.2` & [`score_blinded_responses.py`](../../../scripts/score_blinded_responses.py)):**
     - **Stage 1:** Participant enters a `1–4` word spontaneous free-text guess (`#freeText`) and clicks **Lock Answer & Continue** (`readOnly = true`, button disabled, `0` category/filename hints visible in DOM, title, URL, or canvas prior to lock).
     - **Stage 2 (revealed strictly after Stage 1 lock):** Displays `Intended category: <intended_category>` and the `1–5` expectation-match selector (`#expectScore`, `1 = Does not match at all` .. `5 = Unmistakable`), exporting `{ trial_id, condition: "ROTATABLE_WEBGL", verbatim_free_text, expectation_match_1_to_5 }` directly consumable by `scripts/score_blinded_responses.py`.
     - Keep `human_recognition_status: "UNMEASURED"` everywhere until human participants complete the protocol.

#### Z5.2 Runnable Cross-Browser UAT Sign-Off Matrix & Corrected Qualification Suite (`App. A Z5.1–Z5.4`)
- **Files:**
  - `scripts/run_uat_26nov_matrix.py` *(new tracked reproducible cross-browser UAT runner supporting `--browser {chromium,firefox}` and `--width {1440,768}` across all 12 `UAT-001`–`UAT-012` journeys against the packaged server, plus optional extension of `UAT/scripts/run_browser.py` when `UAT/` is present)*
  - `tests/e2e/test_z5_uat_26nov_signoff.py` *(tracked Playwright E2E regression gate)*
  - `frontend/dist/`, `src/mixer_studio_server/static_ui/`, `pyproject.toml`, `src/mixer_architect/__init__.py`, `frontend/package.json`, [`docs/INDEX.md`](../../INDEX.md)
- **Runnable Sign-Off Matrix & Exact Qualification Commands (`Gate Z5`):**
  1. **LOC Ceiling, AST Import-Direction & Vendor Lock Check:**
     ```bash
     .venv/bin/python scripts/sync_upstream_topo_brick.py --check
     .venv/bin/pytest tests/architect/test_y5_kernel_contract_and_restart_recovery.py -q
     ```
  2. **Frontend Unit Suite, Production Build & `static_ui/` Mirror:**
     ```bash
     cd frontend && npm test && npm run build
     # Mirror frontend/dist/* -> src/mixer_studio_server/static_ui/ (byte-for-byte parity)
     ```
  3. **Dual-Runtime Python Suites + Explicit Browser E2E Suites (`App. A Z5.2`):**
     ```bash
     OMP_NUM_THREADS=1 .venv/bin/pytest --ignore=tests/e2e -q
     MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest --ignore=tests/e2e -q
     OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q tests/e2e tests/e2e_studio
     ```
  4. **Authenticated Server & Runnable `1440` + `768` Chromium/Firefox UAT Matrix (`App. A Z5.1–Z5.2`):**
     ```bash
     # Start packaged candidate server (and auth-enabled instance for UAT-012):
     .venv/bin/ai-ldraw-mixer serve --host 127.0.0.1 --port 8765
     .venv/bin/ai-ldraw-mixer serve --host 127.0.0.1 --port 8766 --auth-token <test-token>

     # Execute full 12-item UAT matrix at 1440x900 and 768x900 across Chromium and Firefox:
     .venv/bin/python scripts/run_uat_26nov_matrix.py \
       --target-build v0.8.1-rc1 \
       --browsers chromium firefox \
       --widths 1440 768 \
       --url http://127.0.0.1:8765 \
       --auth-url http://127.0.0.1:8766
     ```
     - Records `{ build, browser, viewport, attempt_id, uat_id, expected, observed, evidence_paths, byte_check_sha256 }` for every `UAT-001`–`UAT-012` item.
     - Separately tracks: (a) **Chromium + Firefox browser download/save byte checks**, (b) **Studio vs. offline 3D trial comparison** (including orbiting to expose an occluded feature on the same assembly), and (c) **native macOS OS save-dialog** & **external hosted-origin** checks (explicitly reported as `PENDING_OPERATOR_TARGET` until exercised interactively on target, never conflated with headless automation).
  5. **MARC Suite, Ablations & Paired `V4` + `W5` Isolated Wheelhouse Closure (`App. A Z5.2`):**
     ```bash
     OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py
     OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
     OMP_NUM_THREADS=1 .venv/bin/pytest \
       tests/remediation/test_v4_docs_and_cli_smoke.py \
       tests/remediation/test_w5_packaging_photo_metrics_and_docs.py -q
     ```
     - Records which wheel verification path executed (`isolated_dependency_closure` vs. `offline_asset_smoke_only`), verifies version alignment (`0.8.1`) across `pyproject.toml`, `mixer_architect.__version__`, `create_studio_server_app().version`, and `frontend/package.json`, and confirms `human_recognition_status == "UNMEASURED"` and `physical_validation_status == "UNKNOWN"`.
  6. **Candidate-Evidence Backlog Closure Rule (`App. A Z5.4`):**
     - Keep release sign-off **OPEN** until each of `UAT-001`–`UAT-012` has an operator-reviewed candidate attempt, retained evidence folder, and independent SHA-256 byte verification on both wrong-file Save cases (`UAT-003` and `UAT-010`).

---

## 5. Recommended Execution Order & Dependency Summary (`Rev 2`)

| Order | Phase | Items Addressed | Why This Sequence Minimizes Risk |
| :---: | :--- | :--- | :--- |
| **1** | **Phase Z0** | Behavioral baseline reproducers (`UAT-001`–`UAT-012`) | Compiles against unmodified `2be2e16` and records exact failing observables (saved-bytes corruption first) before any code changes. |
| **2** | **Phase Z1** | `UAT-010`, `UAT-003`, `UAT-011`, `UAT-001` | Makes saved document contents the first release gate: atomic Open, writer-verified `409` sync vs. competing-writer conflict preservation, content-SHA refresh recovery, and safe fresh-build vs. edit naming. |
| **3** | **Phase Z2** | `UAT-012`, `UAT-006` | Eliminates pre-login protected requests (`authenticated: false` until verified) and makes `PartGeometryLoader` epoch-isolated across `401` and cold/warm offline reconnects. |
| **4** | **Phase Z3** | `UAT-004`, `UAT-008`, `UAT-005` | Preserves `EXTENDED_1` (`400-pc`) store default while separating stock from photo/mesh/CSV, keeps `GenerativeArchitectPanel.tsx < 590` LOC, and upgrades `teapot` spout, handle-loop opening & oracle-backed palette fidelity. |
| **5** | **Phase Z4** | `UAT-002`, `UAT-009` | Carries typed `ExecutionTrace` + validates `execution_operations` on re-seal (`"castle"` -> `SUCCEEDED`), diffs Retry against `failedRequestSnapshot`, and pairs motion refusal with a static-gearbox positive control. |
| **6** | **Phase Z5** | `UAT-007` + full `UAT-001..012` candidate sign-off | Upgrades blinded rotatable viewer to 3D `.dat` WebGL (preserving Stage 1/Stage 2 study protocol), runs `1440` & `768` Chromium/Firefox UAT + `E2E` + `MARC` + `V4/W5` gates, and closes backlog items strictly on candidate evidence. |

---

## Appendix A — Independent assessment, 26 November 2026

**Proceed with Z0 and retain Z1 as the first repair phase. Keep release sign-off open.** The plan assigns all twelve backlog items to phases and correctly puts document integrity ahead of visual quality. Two Z1 failures already produced wrong files through ordinary Save actions. Z1.2 introduces a different overwrite risk, Z4.1 relies on a missing certificate field, and several Z5 gates cannot be run as written. These are amendments to the plan. This review assessed the design against the source and retained evidence for local build `2be2e16`. It did not exercise a fix candidate. [UAT backlog](../../../UAT/backlog.md) · [25 November qualification report](../../../UAT/reports/2026-11-25-comprehensive.md)

### Z0–Z1. Make saved document contents the first release gate

The strongest evidence is the pair of downloads. A 94-piece airplane became a five-piece starter under the same name. In a separate run, the viewport still showed the previous 87-piece airplane after Open rejected malformed text, and Save downloaded that text under the airplane’s name. For each Z0 reproducer, record the action and failing observable on the baseline. A missing helper or a test that fails to compile does not establish reproduction. Original airplane (`UAT/evidence/2026-11-25/restart-original.mpd`) · Restart re-save (`UAT/evidence/2026-11-25/restart-resave.mpd`) · Download after rejected Open (`UAT/evidence/2026-11-25/rejected-open-saved-as-airplane.mpd`)

- **Correct Z1.2 before implementation.** A 409 followed by a GET proves another revision exists. It does not identify its writer. Reposting the captured local snapshot against the returned revision can overwrite another session’s work or discard an edit made while the GET was pending. Retry automatically only when the client can identify its own superseded starter write and the active document and edit sequence still match. Otherwise retain the local work, preserve the server revision, and expose the conflict with a way to save a separate copy. Test both races with delayed responses and assert the contents on both sides. [Existing competing-revision regression](../../../tests/e2e/test_y5_live_restart_recovery.py)
- **Exercise the full Open → Save → reopen path.** Run rejected Open against both a clean verified file and a dirty edited file. Compare the resulting file with the active contents captured immediately before Open, check the original on disk, and reopen the saved file in a fresh context. Repeat immediately after restart. For fresh generation from an already named document, check the document bar, suggested name, actual bundle contents and independent verification. A later Save must leave the previously opened file intact. For an edit or repair, check that Save still targets the intended document.
- **Make refresh recovery conditional on content identity.** Test refresh immediately after an edit and with session storage exhausted. A metadata-only envelope can restore the old name against unrelated server bytes. Check the restored content against the saved fingerprint before restoring filename, verification or clean status. If recovery is incomplete, make that visible and preserve recoverable edits. Verify the unsaved-changes prompt by cancelling the next Open and saving the edit.

### Z2–Z4. Tie each repair to the outcome users experienced

| Area | Required amendment and acceptance evidence |
| --- | --- |
| Login and reconnect · UAT-006/012 | A zero-prelogin-500 assertion misses unauthorized part requests. Observe protected geometry requests while authentication is unresolved or locked. After successful login, require the starter and then the opened airplane to draw without reload. For reconnect, retain the original job ID, compare rendered parts with that job’s result, and capture the visible frame. Exercise both cold and warm caches. Recovery was intermittent in the baseline. A late failure from the old loader must leave the replacement usable. Recorded attempts (`UAT/evidence/2026-11-25/attempts.json`) |
| Stock and references · UAT-004/008 | Z3 calls All parts the current default. A fresh store starts in `EXTENDED_1`, the finite-kit path. Preserve that default while separating the two choices, or record a deliberate product change. Exercise both inventory scopes with text, photo and mesh, plus a custom CSV. Check the visible selection and filename after tab switches, the submitted inventory, and the reopened bundle’s ledger. [Store initialization](../../../frontend/src/state/useStudioStore.ts) · [Inventory payload](../../../frontend/src/state/verifiedDocumentSlice.ts) |
| Teapot fidelity · UAT-005 | The recorded 37-piece build rendered and reopened. Its spout, handle opening and ceramic colours were the problem users could see. Compare the same source, crop and camera views under the 400-piece kit and confirmed open stock. Retain front and side images and score those three features separately. Width and mean colour error can improve while the handle stays filled. Attribute a colour shortfall to the kit only when the available palette supports that diagnosis. Front view (`UAT/evidence/2026-11-25/teapot-front.png`) · Side view (`UAT/evidence/2026-11-25/teapot-side.png`) |
| Castle, retry and motion · UAT-002/009 | The shipped `VersionedCertificateArtifact` exposes `execution_operations`. Z4.1’s proposed `cert_art.execution_trace` access would fail. Carry the selected candidate’s typed trace to final certification, or validate and reconstruct it from the serialized operations. Independently verify the exported model, gate clearance and stock limits under both inventories, and include a mismatched-trace rejection. Resolve the Z0/Z4 disagreement over `CERTIFIED_PARTIAL` before testing. Compare Retry’s actual submitted settings with the failed job’s settings, even if the user changed tabs or controls in between. Pair the working-gearbox prompt with an explicitly static gearbox display to catch blanket noun-based refusal. [Certificate contract](../../../vendor/topo_brick/evaluation/independent_verifier.py) · [Kernel trace contract](../../../vendor/topo_brick/kernel/kernel_contracts.py) · [Final certification](../../../src/mixer_architect/verification/final_artifact_gate.py) |

### Z5. Make the sign-off reproducible

1. **Publish a runnable matrix.** The browser runner accepts `open`, `airplane`, `settings`, `recovery`, `kit` and `reference`, and launches Chromium. Of the seven named reruns, only `kit` is a valid argument. Add the missing journeys and browser selection, or supply repeatable operator cards for each uncovered path. Use the packaged candidate at 1440 and 768 pixels. Record build, browser, attempt ID, expected outcome, observed outcome and evidence for every backlog item. Keep Firefox download coverage and the native macOS save-dialog check separately identifiable. [Browser runner](../../../UAT/scripts/run_browser.py)
2. **Correct the qualification commands.** Use `ai-ldraw-mixer serve --auth-token <test-token>` for Z2 and `.venv/bin/python benchmarks/run_marc_suite.py` for the MARC suite. Add an explicit `.venv/bin/python -m pytest -q tests/e2e tests/e2e_studio` run to cover the browser regressions excluded by the two broad runs. Pair the V4 wheel/static-parity test with the W5 isolated-wheelhouse closure check and record which packaging path ran. [Studio CLI](../../../src/mixer_architect/cli.py) · [Benchmark runner](../../../benchmarks/run_marc_suite.py) · [Wheel and parity test](../../../tests/remediation/test_v4_docs_and_cli_smoke.py) · [Isolated closure test](../../../tests/remediation/test_w5_packaging_photo_metrics_and_docs.py)
3. **Preserve the recognition instrument.** The published study locks a free-text guess, reveals the intended category and records a 1–5 expectation-match rating. Z5 describes an eight-choice question and confidence rating as existing behaviour. Keep the published sequence and response fields for comparable results. Compare the offline trial with Studio using the same assembly and views, including an occluded feature exposed by orbit. Check for visible label or filename hints before answer lock. Keep human recognition unmeasured until participants complete the study. [Study protocol](../../assessments/usability-study-protocol.md)
4. **Close findings on candidate evidence.** The baseline had 44 browser attempts, including repeat runs and three invalid expectations. Nine browser regression tests passed while ordinary Save still produced wrong downloads. Require an operator-reviewed candidate attempt and retained artifact for each closure, with independent byte checks for both wrong-file cases. Report hosted and native-dialog coverage as pending until each has been exercised on its intended target. Attempt ledger (`UAT/evidence/2026-11-25/attempts.json`) · [Backlog closure rules](../../../UAT/backlog.md)

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Appendix A Finding | `Rev 2` Plan Disposition | Amended Sections & Gates |
| :--- | :--- | :--- |
| **`Z0` — Behavioral baseline reproduction (no missing-helper/compile failures) & saved-bytes priority** | Restricted all `Z0` tests to existing `2be2e16` public APIs/store actions/selectors, requiring clean compilation and recorded `(action, expected_observable, baseline_observed)` `AssertionError`s with wrong-file `Save` reproducers (`UAT-010`, `UAT-003`) first; kept release sign-off explicitly **OPEN**. | Header, §4 `Phase Z0`, **`Gate Z0`** |
| **`Z1.2a` — Safe `409` writer identification vs. competing-writer / mid-`GET` edit races (`UAT-003`)** | Replaced unconditional `409` + `GET` repost with strict 3-way check: auto-retry CAS **only** when `sha256(stateJson.stamped_mpd_text)` matches this tab's own `inFlightStarterStampedSha256` **and** `(mpdText, mutationSeq, documentFilename)` is unchanged since dispatch; otherwise preserve both local work and competing server revision (`CONFLICT` + `"Save local copy As…"`). Added delayed-response tests for both races. | §1 Seam 1, §3 `UAT-003`, §4 `Z1.2`, **`Gate Z1`** |
| **`Z1.1 / Z1.3` — Full `Open -> Save -> Disk -> Reopen` matrix across clean, dirty, post-restart, fresh generation from named doc, and edit/repair (`UAT-010`, `UAT-001`)** | Added clean + dirty + immediate post-restart rejected-Open byte & fresh-context reopen tests; detached `activeHandleRef` on fresh builds so generating from an opened file leaves the prior on-disk file intact while preserving the handle/filename on edits and repairs. | §1 Seam 1, §3 `UAT-010`/`UAT-001`, §4 `Z1.1`, `Z1.3`, **`Gate Z1`** |
| **`Z1.2b` — Content-SHA-conditional refresh recovery & quota-exhausted fallback (`UAT-011`)** | Stored `contentSha256` in `mixer_studio_tab_envelope_v1:${sceneId}` and gated restoration of `documentFilename`, `verifiedMeta`, and clean status on `sha256(restoredMpd) === contentSha256`; surfaced incomplete-recovery warning on quota/server mismatch; verified `unsaved-changes-guard` via cancel `Open` -> `Save` edit. | §1 Seam 1, §3 `UAT-011`, §4 `Z1.2`, **`Gate Z1`** |
| **`Z2` — Zero unauthorized pre-login geometry/session requests + cold/warm reconnect & stale-loader epoch isolation (`UAT-012`, `UAT-006`)** | Changed initial `authenticated` store default to `false` until `authBootChecked` resolves, asserting **`0` pre-login `/api/parts/*` or `/api/session/*` requests**; added monotonic `loaderEpoch` so late failures from old loaders leave replacements intact; verified retained `job_id`, part parity, and visible frame across cold & warm caches. | §1 Seam 2, §3 `UAT-012`/`UAT-006`, §4 `Z2.1–Z2.2`, **`Gate Z2`** |
| **`Z3a` — Preserve `EXTENDED_1` (`400-pc`) store default + custom CSV & reopened ledger matrix (`UAT-004`, `UAT-008`)** | Preserved `inventoryScope: 'FINITE_KIT'` (`EXTENDED_1`) as initial store default while separating `inventoryScope` from `referenceMode`; added `(400-pc, All parts, Custom CSV) × (Text, Photo, 3D Mesh)` tests verifying tab-switch UI, submitted `inventory_snapshot`, and reopened `.mixer.zip` `InventoryLedgerReport`. | §1 Seam 3, §3 `UAT-004`/`UAT-008`, §4 `Z3.1`, **`Gate Z3`** |
| **`Z3b` — Separate teapot spout, handle-opening & ceramic colour evaluation + oracle-backed kit notice (`UAT-005`)** | Carved interior foreground holes (`binary_fill_holes(fg) & ~fg`) so handle loops stay open; required retained front + side PNGs on identical source/crop/camera across `400-pc` and `OPEN_CATALOG` scoring spout overhang, handle opening, and `ΔE_00` separately; gated kit-palette notice strictly on `oracle_kit_palette_min_delta_e00` gap. | §1 Seam 3, §3 `UAT-005`, §4 `Z3.2`, **`Gate Z3`** |
| **`Z4` — `VersionedCertificateArtifact.execution_operations` vs. typed `ExecutionTrace`, `"castle"` `SUCCEEDED`, mismatched-trace rejection, snapshot-diff retry & static gearbox control (`UAT-002`, `UAT-009`)** | Replaced invalid `cert_art.execution_trace` reference with typed candidate trace carry-through **plus** validated reconstruction from `cert_art.execution_operations` (with adversarial mismatched-trace rejection test); aligned `Z0` & `Z4` on `TerminalStatus.SUCCEEDED` with independent gate-clearance & stock checks; diffed Retry against `failedRequestSnapshot` across tab/control edits; paired working-gearbox refusal with an explicitly static gearbox control. | §1 Seam 4, §3 `UAT-002`/`UAT-009`, §4 `Z0`, `Z4.1–Z4.2`, **`Gate Z4`** |
| **`Z5.1–Z5.4` — Runnable `1440`/`768` Chromium+Firefox matrix, corrected `serve` / `run_marc_suite.py` / `tests/e2e` / `V4+W5` commands, preserved Stage 1/Stage 2 study protocol & candidate-evidence closure (`UAT-007`)** | Added `scripts/run_uat_26nov_matrix.py` (`--browsers chromium firefox --widths 1440 768`); corrected CLI (`ai-ldraw-mixer serve --auth-token`), benchmark (`benchmarks/run_marc_suite.py`), E2E (`pytest -q tests/e2e tests/e2e_studio`), and `V4+W5` wheel closure commands; preserved Stage 1 `verbatim_free_text` -> Stage 2 `Intended category` + `expectation_match_1_to_5` (`1–5`) protocol with occluded-feature orbit parity check; mandated candidate-attempt + byte-check closure rules and separate native-dialog/hosted status tracking. | §1 Seam 5, §3 `UAT-007`, §4 `Z5.1–Z5.2`, §5 Order, **`Gate Z5`** |
