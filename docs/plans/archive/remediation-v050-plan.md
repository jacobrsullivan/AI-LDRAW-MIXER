# Remediation & Architectural Unification Plan (`v0.4.0 -> v0.5.0`)

**Target Release:** `v0.5.0`  
**Source Audit:** [`../assessments/assessment-21Nov-v040.md`](../../assessments/archive/assessment-21Nov-v040.md) (`N01`–`N12`, §3.2 Competing Authorities, §3.3 Portfolio & Latency Qualification, §6.1–§6.4 Testing, Packaging, Provenance & Maintainability)  
**Baseline Commit:** `13084b2` (`v0.4.0`)  
**Companion Specifications:** [`../architecture/mixer_architect-technical-requirements.md`](../../architecture/mixer_architect-technical-requirements.md) · [`../architecture/mixer_architect-system-design.md`](../../architecture/mixer_architect-system-design.md) · [`remediation-implementation-plan.md`](remediation-implementation-plan.md)

---

## 1. Objective & Design Principle

While `v0.4.0` (`Milestones M1–M4`) introduced a centralized delivery gate, warm collision diagnostics, Copy-on-Write submodel editing, durable restart recovery, and a self-contained Studio wheel, the independent 21 November assessment ([`assessment-21Nov-v040.md`](../../assessments/archive/assessment-21Nov-v040.md)) reproduced 12 seam failures (`7 P1`, `5 P2`) caused by **competing representations of scene geometry, revision identity, and active constraints**.

Rather than patching individual call sites with ad-hoc assertions, `v0.5.0` unifies those authorities across four milestones (`Milestones V1–V4`), each gated by deterministic automated counterexample suites (`Gates V1–V4`):

1. **One Validated Scene & Grammar Authority (`V1`):** Export, import, `UC5` edits, warm sessions, and standalone `verify` all pass through a single strict `.mpd` grammar and pose validator (`<= 0.05 LDU` position, `<= 10^-3` rotation, `0` silent inline primitives), backed by first-class `ImportedEditEvidence`, planner-free independent static verification on imported edits, exact ledger-to-scene usage binding, and full bundle digest verification.
2. **One Scene + Constraint Transaction Identity (`V2`):** Revision CAS distinguishes `EXPECT_ABSENT` from updates, separates non-mutating trial validation (`/validate-trial`) from CAS-guarded commits (`/sync`), binds browser verification badges to both geometry **and** active policy/kit/parse context, and preserves finite/spare inventory context across `cli.py build -> edit -> verify`.
3. **Complete Server Security, Browser Auth & Supervised Execution (`V3`):** Shares one `urlparse` exact-hostname Origin policy across HTTP and WebSockets, implements an `HttpOnly; SameSite=Strict` browser session bootstrap for `--allow-lan --auth-token`, supervises bounded worker cancellation/retention/uploads/streamed body limits, offloads blocking WebSocket solver work from the event loop, and probes MLX/Metal in an isolated subprocess before import.
4. **Honest Real-Photo Qualification, Clean-Env Packaging & Executable Docs (`V4`):** Separates synthetic image regressions from a new frozen real-photograph holdout (`MARC-4C`) with predeclared `source_photo_*` thresholds, adds clean-venv + attribution-only wheel verification and CI workflow definitions, eliminates frontend test warnings, and smoke-tests `README.md` and `.kb/` commands directly in pytest.

---

## 2. Complete Audit Traceability Matrix

| Finding / Section | Priority | Summary of Reproduced Gap | Target Milestone | Exit Gate |
| :--- | :---: | :--- | :---: | :---: |
| **`N01`** | **P1** | Final gate rounds `.mpd` positions via `int(round(...))` (`±0.5 LDU`) while strict import requires `<= 0.05 LDU`; `UC5` has its own rounding loop; inline Type-2..5 primitives are ignored rather than rejected. | **Milestone V1** | `Gate V1` |
| **`N02`** | **P1** | `CERT_IMPORTED_EDIT_STATIC` skips `verify_certificate_independently()` (`schema_version='999.0.0'`, zeroed `catalog_sha256`, and `execution_operations=[]` pass); base scene is inferred by subtraction; repair/submodel gates omit explicit delta traces. | **Milestone V1** | `Gate V1` |
| **`N03`** | **P1** | Gate checks `used + remaining == usable` and `mpd_used <= avail` without requiring `ledger.used == actual_scene_used`; `cli.py verify` checks `mpd_sha256` but ignores stored certificate, sidecar, and ledger SHA-256 digests. | **Milestone V1** | `Gate V1` |
| **`N04`** | **P1** | `SceneRevisionStore.commit_if_revision_matches(expected_base_revision=None)` allows two concurrent first builds on an absent `scene_id` to both succeed; empty sync leaves stale store revision; `/sync` mutates unconditionally during viewport trials. | **Milestone V2** | `Gate V2` |
| **`N05`** | **P1** | Browser `verifiedSceneRevision === sceneRevision` ignores foundation/catalog policy changes, kit changes followed by `Undo`, failed duplicate-tag loads, and malformed Type-1 lines (`1 BAD LINE` parsed as `OTHER`). | **Milestone V2** | `Gate V2` |
| **`N06`** | **P1** | `ai-ldraw-mixer edit` resets inventory to `OPEN_CATALOG` unless `--inventory-preset` is repeated, silently dropping prior `FINITE_COLORED` bounds. | **Milestone V2** | `Gate V2` |
| **`N07`** | **P2** | Valid spare-bin (`is_total_stock=False`) edits succeed in memory but fail standalone `ai-ldraw-mixer verify` (`INVENTORY_LEDGER_OVERRUN`) because `before_edit_mpd_text` is not persisted in `.bundle.json`. | **Milestone V2** | `Gate V2` |
| **`N08`** | **P1** | Unauthenticated WebSocket Origin check uses `.startswith(...)` and accepts `http://localhost.evil.example`, `http://127.0.0.1.evil.example`, and production `http://test-attacker.example`. | **Milestone V3** | `Gate V3` |
| **`N09`** | **P2** | `--allow-lan --auth-token` enforces Bearer auth on API routes, but the shipped React Studio has no authentication bootstrap for `fetch`, `EventSource`, `WebSocket`, or `/ldraw` requests. | **Milestone V3** | `Gate V3` |
| **`N10`** | **P2** | `max_wall_clock_s` rejects late results post-hoc without cancelling worker processes; eviction runs at submit (`9` left for limit `8`) and leaks `_tasks` keys; `UploadMediaStore` orphans files across restarts; `Content-Length` trusts headers and base64 cap mismatches (`26 MiB` vs `25 MiB`); WS loop blocks synchronously. | **Milestone V3** | `Gate V3` |
| **`N11`** | **P2** | `MARC-4B` renders synthetic `192×192` PNGs in `OFFLINE` mode under the key `MARC_4B_real_image_pipeline_holdout` with **no** minimum `source_photo_silhouette_iou_2d` or maximum `ΔE_00` threshold in the release gate; Ablation 6 uses a synthetic `8×8` blurred UV comparator. | **Milestone V4** | `Gate V4` |
| **`N12`** | **P2** | `README.md` uses nonexistent `--inventory <file>` and omits `--download` on `models setup`; `.kb/` cites `MIXER_STATE_DIR` and `Three.js 0.168 / TS 5.6` instead of `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR` per-job files and `Three.js 0.179 / TS 5.7`. | **Milestone V4** | `Gate V4` |
| **§3.2 & §6.4** | **Arch** | `1,139`-line `full_orchestrator.py` duplicates reconstruction/edit logic; browser components duplicate job/SSE/fetch wrappers; `StudioViewport.tsx` commits edits as warm-verified on HTTP exceptions. | **Milestones V1–V3** | `Gates V1–V3` |
| **§3.3 & §6.1–6.3** | **Qual** | Native MLX `SIGABRT` (`exit 134`) in Metal-restricted sandboxes; `test_m3` wheel check uses `--no-deps` + `.pth`; no tracked `.github/workflows/ci.yml`; Vitest `act(...)` & `ECONNREFUSED` warnings; provenance prose overstates weight-file hashing. | **Milestones V3–V4** | `Gates V3–V4` |

---

## 3. Detailed Engineering Specification by Milestone

### Milestone V1 — Repair & Unify the Certification Boundary (`N01`, `N02`, `N03`, §3.2, §6.4 Backend)

#### V1.1 Single Validated Scene & Supported `.mpd` Grammar (`N01`)
- **Files:** `src/mixer_architect/identity_and_locks.py`, `src/mixer_architect/scene_reconstructor.py`, `src/mixer_architect/verification/final_artifact_gate.py`.
- **Supported LDraw `.mpd` Grammar Contract:**
  1. Model blocks (`0 FILE ...` / single-file `.ldr`) may contain **only** Type-0 meta/comment/step lines and valid 15-token Type-1 part/submodel reference lines (`1 <color_int> <x> <y> <z> <a> <b> <c> <d> <e> <f> <g> <h> <i> <target>`).
  2. Inline raw geometry lines (`Type 2` line, `Type 3` triangle, `Type 4` quad, `Type 5` optional line) inside `.mpd` model blocks—or submodel blocks whose normalized name collides with an official catalog part ID (`3001.dat`)—are explicitly rejected with `UNSUPPORTED_INLINE_LDRAW_GEOMETRY` / `SUBMODEL_SHADOWS_CATALOG_PART` in `parse_mpd_world_instances()` and `reconstruct_assembly_from_mpd_strict()`.
  3. Malformed Type-1 lines (fewer than 15 tokens, non-integer color codes, `NaN`/`Inf` floats) and duplicate `0 !MIXER_INST` tags raise `MPDGrammarError` immediately across every backend entrypoint.
- **Unified Pose Tolerance (`<= 0.05 LDU`, `<= 10^-3` Rotation):**
  1. Fix `final_artifact_gate.py` module docstring (`0.05 LDU`, never `0.5 LDU`) and invoke `reconstruct_assembly_from_mpd_strict(stamped_mpd, pos_tol_ldu=0.05, rot_tol=1e-3)` as Step 1 of `verify_and_seal_final_artifact()`.
  2. Any `unknown_leaf_ids`, `off_grid_leaf_ids` (such as a `+0.4 LDU` shift), `colliding_leaf_ids`, or grammar errors immediately fail `verify_and_seal_final_artifact()` with `MPD_STRICT_RECONSTRUCTION_FAILED` *before* canonical integer-LDU multiset bijection (`c_cert == c_asm == c_strict_mpd`) is evaluated.
  3. Allow an explicit `allow_empty_scene: bool = False` parameter on `reconstruct_assembly_from_mpd_strict` (default `False` for generative artifacts; `True` for interactive Studio `Clear Scene` sync in V2).

#### V1.2 First-Class `ImportedEditEvidence` & Independent Static Verification (`N02`)
- **Files:** `src/mixer_architect/contracts.py`, `src/mixer_architect/verification/final_artifact_gate.py`, `src/mixer_architect/verification/artifact_delivery.py`.
- **New Typed Evidence Contract (`contracts.py`):**
  ```python
  class ImportedEditKind(str, Enum):
      FRONTIER_ADDITION = "FRONTIER_ADDITION"
      SUBMODEL_REPLACEMENT = "SUBMODEL_REPLACEMENT"
      STRUCTURAL_REPAIR = "STRUCTURAL_REPAIR"

  class ImportedEditEvidence(BaseModel):
      model_config = ConfigDict(extra="forbid", frozen=True)
      edit_kind: ImportedEditKind
      before_mpd_text: str
      before_mpd_sha256: str
      retained_instance_ids: Tuple[str, ...]
      removed_instance_ids: Tuple[str, ...]
      added_instance_ids: Tuple[str, ...]
      delta_tb_iid_steps: Tuple[Tuple[int, ...], ...]
  ```
- **Independent Static + Schema + Catalog + Delta Verification on `CERT_IMPORTED_EDIT_STATIC`:**
  1. Extract a planner-free helper `verify_static_certificate_independently(cert_art: VersionedCertificateArtifact) -> IndependentVerificationReport` (calling `topo_brick.evaluation.independent_verifier`'s existing `compute_catalog_sha256()`, `check_fine_csg_voxel_collision_2ldu()`, port-compatibility check, witness residual check, and `_solve_independent_static_lp()` with **zero** `TopoBrickKernel` imports).
  2. Run `verify_static_certificate_independently(cert_art)` unconditionally on `CERT_IMPORTED_EDIT_STATIC` so `schema_version = "999.0.0"`, mutated `catalog_sha256`, `2 LDU` CSG collisions, or LP residual violations always fail closed (`INDEPENDENT_STATIC_VERIFIER_FAILURE`).
  3. Require non-null `imported_edit_evidence: ImportedEditEvidence` whenever `required_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC`:
     - Verify `sha256(imported_edit_evidence.before_mpd_text) == imported_edit_evidence.before_mpd_sha256`.
     - Reconstruct `before_rec = reconstruct_assembly_from_mpd_strict(imported_edit_evidence.before_mpd_text)` (must be valid; this also rejects `+0.4 LDU` malformed imported scenes at entry!).
     - Require `len(imported_edit_evidence.delta_tb_iid_steps) > 0` or `len(imported_edit_evidence.removed_instance_ids) > 0` (missing/empty edit evidence fails with `MISSING_IMPORTED_EDIT_TRACE`).
     - Verify every ID in `delta_tb_iid_steps` exists in `assembly.placed_parts` (`UNKNOWN_DELTA_OPERATION_ID` otherwise), verify retained leaves keep exact world poses (`<= 0.05 LDU`) relative to `before_rec`, construct the authenticated post-removal base directly from `before_rec` minus `removed_instance_ids`, and replay `delta_tb_iid_steps` step-by-step checking collisions, static equilibrium, and (for `FRONTIER_ADDITION`) 6-axis monotone insertion corridors!
  4. Wire `ImportedEditEvidence` across all three edit workflows: `UC5` frontier addition, submodel replacement, and structural auto-repair.

#### V1.3 Exact Ledger-to-Scene Binding & Complete Digest Verification (`N03`)
- **Files:** `src/mixer_architect/verification/final_artifact_gate.py`, `src/mixer_architect/verification/artifact_delivery.py`, `src/mixer_architect/cli.py`.
- **Exact Ledger Equality (`final_artifact_gate.py`):**
  - When `inventory_ledger_report.mode != "OPEN_CATALOG"`, compute actual net scene consumption `expected_used[k]` from `mpd_leaves` (for `is_total_stock=True`: `mpd_count[k]`; for `is_total_stock=False` with authenticated `before_mpd_text`: `max(0, mpd_count[k] - before_count[k])`, plus credit any removed baseline bricks only if policy allows or keep strict spare consumption `added_count[k]`).
  - Assert for every key `k` in `usable_under_policy ∪ ledger.used ∪ expected_used`:
    - `inventory_ledger_report.used.get(k, 0) == expected_used.get(k, 0)`
    - `inventory_ledger_report.remaining.get(k, 0) == inventory_ledger_report.usable_under_policy.get(k, 0) - inventory_ledger_report.reserved.get(k, 0) - expected_used.get(k, 0)`
  - Any discrepancy (such as rebalancing `used=1, remaining=1` on a 2-brick MPD) fails closed with `INVENTORY_LEDGER_SCENE_MISMATCH`.
- **Complete Bundle & Provenance Digest Verification (`artifact_delivery.py` & `cli.py`):**
  - Centralize standalone verification in `verify_persisted_artifact_bundle(mpd_path, cert_path, bundle_path)` (`artifact_delivery.py`):
    - Recompute SHA-256 over the exact serialized bytes/canonical JSON of `.mpd`, `.cert.json`, `sidecar_json`, `inventory_ledger`, and `imported_edit_evidence.before_mpd_text`, comparing every field against **both** top-level bundle hashes and `provenance_manifest.*_sha256` (`PROVENANCE_CERTIFICATE_SHA256_MISMATCH`, `PROVENANCE_SIDECAR_SHA256_MISMATCH`, `PROVENANCE_INVENTORY_SHA256_MISMATCH`, `PROVENANCE_BEFORE_MPD_SHA256_MISMATCH`).
    - Verify `compute_scene_revision(stamped_mpd, sidecar_json) == bundle_data["scene_revision"]`.

#### V1.4 Modularize `full_orchestrator.py` (§6.4)
- Extract `src/mixer_architect/full_orchestrator.py` (`1,139` lines) into focused workflow modules under `src/mixer_architect/workflows/`:
  - `workflows/route_a_workflow.py` — `Route A` DSL synthesis, portfolio search, submodel realization, and iterative critique.
  - `workflows/route_b_workflow.py` — `Route B` mesh/photo conditioning, de-lighting, 2.5D relief, and perceptual critique.
  - `workflows/imported_edit_workflow.py` — `UC5` frontier edits & submodel replacement using `reconstruct_assembly_from_mpd_strict()` + `ImportedEditEvidence`.
  - `workflows/repair_workflow.py` — Hero-locked structural auto-repair emitting `ImportedEditEvidence(edit_kind=STRUCTURAL_REPAIR)`.
  - Keep `src/mixer_architect/full_orchestrator.py` as a clean `< 200`-line public dispatch facade preserving all existing imports.

---

### Milestone V2 — Unify Scene + Constraint Transactions, Browser Badges & CLI Edits (`N04`–`N07`)

#### V2.1 Exact First-Create CAS, Empty-Scene Authority & Non-Mutating `/validate-trial` (`N04`)
- **Files:** `src/mixer_architect/identity_and_locks.py`, `src/mixer_architect/coordinator.py`, `src/mixer_studio_server/ws_session.py`, `frontend/src/components/StudioViewport.tsx`.
- **Exact CAS Semantics (`SceneRevisionStore`):**
  - Introduce `EXPECT_SCENE_ABSENT = "__SCENE_ABSENT__"`.
  - Remove `allow_initial_if_absent` / `Optional[str]` ambiguity in `commit_if_revision_matches(scene_id, expected_base_revision: str, new_mpd_text: str, new_sidecar_json: Dict[str, Any])`:
    - If `cur is None`: commit succeeds **if and only if** `expected_base_revision == EXPECT_SCENE_ABSENT` (otherwise returns `(False, EXPECT_SCENE_ABSENT)`).
    - If `cur is not None`: commit succeeds **if and only if** `expected_base_revision == cur_rev` (never skipped!).
  - In `coordinator.py::submit_job()`: when `cur_scene is None` and `request.existing_mpd_text is None`, snapshot `expected_base_revision = EXPECT_SCENE_ABSENT`. Two concurrent initial builds on an absent `scene_id` now race cleanly through the lock: the first commits `rev_1`, and the second fails CAS with `STALE_REVISION_CONFLICT`!
- **Separate Non-Mutating Trial Validation From Committed `/sync` (`ws_session.py` & `StudioViewport.tsx`):**
  - Add `POST /api/session/{scene_id}/validate-trial`: runs `reconstruct_assembly_from_mpd_strict(trial_mpd, allow_empty_scene=True)` + static evaluation on an ephemeral state **without** mutating `WarmKernelSession` or `SceneRevisionStore`.
  - Update `POST /api/session/{scene_id}/sync` to accept `expected_base_revision: Optional[str]`, handle `0`-brick empty scenes (`allow_empty_scene=True`) by updating `SceneRevisionStore` to the empty scene's revision and clearing `WarmKernelSession`, and reject stale out-of-order syncs with `HTTP 409 Conflict` when `expected_base_revision` disagrees with server authority.
  - Update `StudioViewport.tsx` gizmo drop handler:
    1. Record `baseRev = storeNow.sceneRevision`.
    2. Call non-mutating `/validate-trial`; if collision/pose invalid, show `RED` feedback without needing a rollback `/sync`!
    3. Re-check `useStudioStore.getState().sceneRevision === baseRev` before applying `updateBrickTransformOrColor`, then send CAS-guarded `/sync`.
    4. Remove silent catch-all warm-status retention: if `/validate-trial` fails due to network/offline error, either reject or mark `sceneCertState: 'UNCHECKED_OFFLINE'` and invalidate `verifiedContextKey`.

#### V2.2 Context-Bound Browser Verification & Strict Frontend `.mpd` Parser (`N05`)
- **Files:** `frontend/src/state/useStudioStore.ts`, `frontend/src/ldraw-mpd/mpdParser.ts`, `frontend/src/panels/InventoryLedgerPanel.tsx`, `frontend/src/StudioApp.tsx`.
- **Constraint-Inclusive Verification Fingerprint (`useStudioStore.ts`):**
  - Add `computeConstraintContextHash(s)`: deterministic hash of `foundationPolicy`, `catalogLicensePolicy`, `workflowMode` (`OPEN_CATALOG` vs `FINITE_COLORED`), `activePresetId`, `uploadedInventoryFormat`, `uploadedInventoryRawText`, `allowHiddenFiller`, and `allowFootprintSplits`.
  - Add `computeVerificationKey(sceneRevision, constraintHash)` -> `${sceneRevision}::${constraintHash}` and store `verifiedKey: string | null` (replacing geometry-only badge checks).
  - Export selector `isSceneCurrentlyVerified(s): boolean`:
    `s.parseError === null && s.verifiedKey !== null && s.verifiedKey === computeVerificationKey(s.sceneRevision, computeConstraintContextHash(s))`.
  - Persist `verifiedKey` inside `HistorySnapshot` while recomputing `computeConstraintContextHash(currentState)` on `Undo/Redo`: if the user edits, switches to the `150`-piece kit, and clicks `Undo`, `computeConstraintContextHash(currentState)` no longer matches the `400`-piece `verifiedKey`, so the green `Certified` / `0 Inventory Overruns` badge stays invalidated (`Unverified — Kit/Policy Changed`)!
  - On failed `loadMPDScene(rawText)` (e.g., duplicate `0 !MIXER_INST` or syntax error), set `parseError`, clear `verifiedKey = null`, and set `sceneCertState = 'INVALID_SCENE_GEOMETRY'`.
- **Strict Frontend `.mpd` Parser Alignment (`mpdParser.ts`):**
  - Reject malformed Type-1 lines (`tokens.length < 15`, non-integer color token, `!Number.isFinite(...)` matrix/position entries), inline `Type 2..5` primitive geometry inside `.mpd` blocks, and duplicate `0 !MIXER_INST` IDs by throwing `MPDParseError` (mirroring `V1.1`).

#### V2.3 CLI Constraint Inheritance & Spare-Bin Edit Round-Trip (`N06`, `N07`)
- **Files:** `src/mixer_architect/cli.py`, `src/mixer_architect/verification/artifact_delivery.py`.
- **Persist Complete Input & Baseline Context in `<stem>.bundle.json`:**
  - Include `inventory_input_snapshot` (`InventoryInputSnapshot.model_dump()`), `locality_policy`, `model_license_policy`, `locked_instance_ids`, and `imported_edit_evidence` (containing `before_mpd_text` and `before_mpd_sha256`).
- **Inherit Finite/Spare Inventory on `ai-ldraw-mixer edit` (`N06`):**
  - Add `--inventory-file <path>` (accepting pinned `.json`, Rebrickable `.csv`, BrickLink `.xml`, or `.mpd` kit files) to both `ai-ldraw-mixer build` and `ai-ldraw-mixer edit`, plus an explicit `--open-catalog` flag on `edit`.
  - When `ai-ldraw-mixer edit` runs without `--inventory-preset`, `--inventory-file`, or `--open-catalog`, restore `InventoryInputSnapshot.model_validate(prior_bundle["inventory_input_snapshot"])` (along with `foundation_policy`, `catalog_license_policy`, `model_license_policy`, `locality_policy`, and `locked_instance_ids`) automatically!
- **Round-Trip Spare-Bin Verification (`N07`):**
  - `ai-ldraw-mixer verify` delegates to `verify_persisted_artifact_bundle()`, loading `imported_edit_evidence` from `<stem>.bundle.json` and passing `imported_edit_evidence` + `before_edit_mpd_text` into `verify_and_seal_final_artifact()`. Spare-only (`is_total_stock=False`) edits now verify cleanly in a fresh process while failing immediately if `before_mpd_text` or its SHA-256 is altered or stripped.

---

### Milestone V3 — Complete Supported Server Modes, Supervision & Accelerator Safety (`N08`–`N10`, §6.1)

#### V3.1 Shared Exact-Hostname Origin Policy (`N08`)
- **Files:** `src/mixer_studio_server/security.py` (new), `src/mixer_studio_server/app.py`, `src/mixer_studio_server/ws_session.py`.
- Implement `is_allowed_origin(origin: str, *, allow_testclient: bool = False) -> bool` using `urllib.parse.urlparse(origin)`:
  - Require `parsed.scheme in ("http", "https")` and `parsed.netloc` without credentials (`parsed.username is None`).
  - Allowed hostnames: `{"127.0.0.1", "localhost", "::1"}` (plus `"testserver"` **strictly** when `allow_testclient=True`, never via prefix matching and never `"test-attacker.example"`).
- Call `is_allowed_origin` identically in both the HTTP security middleware (`app.py`) and `websocket_live_session()` (`ws_session.py`) **before** `await websocket.accept()`, closing unauthorized sockets with `code=1008`. Configure `CORSMiddleware` dynamically via `allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$"` in loopback mode.

#### V3.2 End-to-End Browser Authentication Flow for `--allow-lan --auth-token` (`N09` & §6.4 Transport)
- **Files:** `src/mixer_studio_server/security.py`, `src/mixer_studio_server/app.py`, `src/mixer_studio_server/ws_session.py`, `frontend/src/api/studioClient.ts` (new), `frontend/src/StudioApp.tsx`, `frontend/src/panels/*.tsx`.
- **Server Session Cookie + Bearer Dual Support:**
  - Keep `Authorization: Bearer <token>` working for CLI/API scripts.
  - Add `GET /api/auth/status` (`{"auth_required": bool, "authenticated": bool}`) and `POST /api/auth/session` (validates `{"token": "..."}` via `hmac.compare_digest` and sets an `HttpOnly; SameSite=Strict; Path=/` HMAC-signed session cookie `mixer_studio_session` bound to an ephemeral per-boot server secret).
  - Accept **either** valid `Authorization: Bearer <token>` **or** valid `mixer_studio_session` cookie across all HTTP `/api/*`, `/ldraw/*` asset routes, SSE `/events`, and `WS /api/session/{scene_id}/live` (requiring matching same-host `Origin` on cookie-authenticated mutating POST/WS requests to prevent LAN CSRF!).
- **Centralized Frontend Transport & Unlock Dialog (`studioClient.ts` & `StudioApp.tsx`):**
  - Consolidate all `fetch`, `EventSource`, and `WebSocket` creation across `StudioApp.tsx`, `StudioViewport.tsx`, and the four panels into `frontend/src/api/studioClient.ts` (`credentials: 'same-origin'`).
  - On Studio boot (or any `401` response), `StudioApp.tsx` queries `/api/auth/status` and renders a modal token prompt when `auth_required && !authenticated`; submitting posts to `/api/auth/session`, sets the `HttpOnly` cookie, and connects `fetch` + `EventSource` + `WebSocket` + `LDrawLoader` seamlessly without exposing tokens in URLs.

#### V3.3 Process-Supervised Deadlines, Retention Cleanup, Upload Reconciliation & Non-Blocking WS (`N10`)
- **Files:** `src/mixer_architect/coordinator.py`, `src/mixer_architect/runtime/scheduler.py`, `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_studio_server/app.py`, `src/mixer_studio_server/ws_session.py`.
- **Cancellable Worker Supervision & Honest Deadlines (`coordinator.py` & `scheduler.py`):**
  - Record `queued_epoch_s`, `started_epoch_s`, and `finished_epoch_s` separately; enforce `max_queue_wait_s` before start and `max_wall_clock_s` during execution.
  - Run default pipeline jobs inside a supervised `multiprocessing.get_context("spawn")` worker process (`run_in_cancellable_worker()`), terminating (`proc.terminate()` -> `proc.kill()`) the worker process immediately when `asyncio.wait_for(..., timeout=request.budget.max_wall_clock_s)` expires or `cancel_job(job_id)` is called. (Keep lightweight in-process async callables supported for unit tests while still enforcing `asyncio.wait_for` cancellation.)
  - Wire `map_candidates_parallel()` into `portfolio_search.py` when `parallel_workers > 1` is requested, and document clearly that `parallel_workers = 1` sequential portfolio evaluation is the low-memory Studio default.
- **Finalization Eviction & `_tasks` Reaping (`coordinator.py`):**
  - Call `self._evict_excess_terminal_jobs_locked()` inside the job runner's `finally:` block upon transitioning to `TERMINAL` (so `12` jobs with `max_retained_jobs=8` leave **at most `8`** terminal job directories), and register `task.add_done_callback(...)` to pop completed entries from `self._tasks`.
- **Upload Persistence & Streamed Body Limit (`app.py`):**
  - Update `UploadMediaStore.__init__` to scan existing `upl_*` files in `uploads_dir`, re-populate unexpired entries from disk (`stat().st_mtime`), and delete expired orphan files on startup and TTL sweep.
  - Enforce a streaming ASGI body byte counter (`MAX_RAW_HTTP_BODY_BYTES = 36 * 1024 * 1024`, accommodating `25 MiB` raw binary after JSON base64 encoding) that aborts oversized chunked/streamed requests mid-read with `HTTP 413` regardless of whether `Content-Length` is omitted or spoofed.
- **Off-Loop WebSocket Physics (`ws_session.py`):**
  - Guard each `WarmKernelSession` with an `asyncio.Lock` and execute synchronous reconstruction/solver calls inside `await asyncio.to_thread(...)` so concurrent clients and SSE streams are never blocked on the event loop.

#### V3.4 Subprocess Accelerator Probe for Sandboxed Runs (§6.1)
- **Files:** `src/mixer_architect/runtime/provider_registry.py`, `src/mixer_architect/dsl/llm_synthesizer.py`, `src/mixer_architect/verification/vqa_critic.py`.
- Add `is_mlx_metal_usable() -> bool` (`provider_registry.py`), cached once per process:
  - Immediately returns `False` if `os.environ.get("MIXER_DISABLE_MLX") == "1"` or platform is not `darwin`/`arm64`.
  - Otherwise runs `subprocess.run([sys.executable, "-c", "import mlx.core as mx; mx.eval(mx.zeros((1,)))"], capture_output=True, timeout=8)` before the parent process ever imports `mlx`. If Metal initialization aborts (`returncode != 0`, e.g. `exit 134` inside a sandbox), `is_mlx_metal_usable()` logs a structured diagnostic and returns `False`, allowing the full pytest suite to pass `100%` even in Metal-restricted sandboxes!

---

### Milestone V4 — Requalify Photo Gates, Packaging, CI & Executable Documentation (`N11`, `N12`, §6.1–6.3)

#### V4.1 Real-Photograph Holdout (`MARC-4C`) & Enforced Fidelity Thresholds (`N11`)
- **Files:** `benchmarks/run_marc_suite.py`, `benchmarks/run_ablations.py`, `benchmarks/fixtures/marc4c_real_photos/`, `benchmarks/fixtures/frozen_fixtures_sha256.json`, `scripts/freeze_marc_benchmarks.py`.
- **Precise Labeling & Threshold Enforcement:**
  1. Rename `MARC_4B_real_image_pipeline_holdout` in `run_marc_suite.py` to `MARC_4B_synthetic_rendered_image_regression`, and enforce `mean_source_photo_silhouette_iou_2d >= 0.68` and `mean_source_photo_delta_e00 <= 20.0` in its pass boolean.
  2. Add **`MARC-4C` (`MARC_4C_real_photograph_holdout`, `n = 6`):** Six immutable, permissively licensed (`CC0` / first-party photographed) real camera photographs of physical subjects with independent ground-truth foreground masks stored under `benchmarks/fixtures/marc4c_real_photos/` and SHA-256 locked in `frozen_fixtures_sha256.json`.
  3. Run `MARC-4C` with predeclared release gate thresholds (`6/6` certified, `0` inventory overruns, `mean_source_photo_silhouette_iou_2d >= 0.60`, `mean_source_photo_delta_e00 <= 22.0`), recording active providers (`BiRefNet_lite` + `Depth-Anything-V2-Small` under `LOCAL_ONLY` when cached vs. `OFFLINE` baseline) and `.dat` mesh coverage rate (`dat_mesh_coverage_ratio`) per item.
  4. Rename Ablation 6 in `run_ablations.py` to `ablation_6_direct_field_vs_simulated_coarse_uv_bake` and state the comparator scope explicitly in `benchmarks/INDEX.md` and `README.md`.

#### V4.2 Clean-Venv Wheel Test, Attribution-Only Wheel Audit, CI Workflow & Frontend Test Hygiene (§6.1–6.3)
- **Files:** `.github/workflows/ci.yml` (new), `tests/remediation/test_m3_packaging_recovery_security_and_provenance.py`, `frontend/src/__tests__/m2_viewport_lifecycle.test.tsx`, `frontend/vitest.config.ts`.
- **Wheel & Provenance Verification:**
  - Add an automated test verifying `scripts/build_attribution_only_wheel.py` produces a `.whl` whose packaged `compiled_ldraw_catalog.json.gz` contains **`0` `CC-BY-SA` records** (`attribution_only_stripped == True`) and passes import + `ATTRIBUTION_ONLY_CATALOG` CLI build/verify.
  - Add a clean-resolution install test (`uv venv` + `uv pip install --offline --find-links ...` or full locked venv install without `.pth` parent site-packages) alongside the fast packaged-resource test.
  - Update provenance documentation in `README.md` and `.kb/` to state accurately that `ProviderRegistry` verifies **pinned snapshot revision directory + `config.json` SHA-256** (not full multi-GB `.safetensors` hashing on every load).
- **Tracked CI Workflow (`.github/workflows/ci.yml`):**
  - Add a GitHub Actions workflow running `ruff check`, `npm test`, `npm run build` + `static_ui` byte-parity check, `MIXER_DISABLE_MLX=1 pytest` (unit, server, remediation, and Playwright Chromium E2E), and documentation CLI smoke tests on every push/PR.
- **Zero-Warning Frontend Tests (`m2_viewport_lifecycle.test.tsx`):**
  - Set `(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true` in Vitest setup and stub `/api/*` + `/ldraw/*` `fetch`/`WebSocket` in `m2_viewport_lifecycle.test.tsx` so `cd frontend && npm test` completes with **`0` `act(...)` warnings and `0` `ECONNREFUSED` stderr errors**.

#### V4.3 Fix `README.md` & `.kb/` Drift + Add Executable Documentation Smoke Tests (`N12`)
- **Files:** `README.md`, `.kb/INDEX.md`, `.kb/architecture/system-design.md`, `.kb/architecture/data-model.md`, `.kb/architecture/engineering-best-practices.md`, `.kb/operations/sre-best-practices.md`, `.kb/operations/local-models-and-clean-wheel.md`, `.kb/investigations/INDEX.md`, `tests/remediation/test_v4_docs_and_cli_smoke.py` (new).
- **Concrete Documentation Fixes:**
  1. Update `README.md` Quick Start to use the real CLI flags (`--inventory-file src/mixer_architect/assets/inventories/set_10698_1_790.json` and `--inventory-preset 10698-1`, plus `ai-ldraw-mixer models setup --policy STRICT_PERMISSIVE_DEFAULT --download`).
  2. Correct `.kb/architecture/data-model.md` and `.kb/operations/sre-best-practices.md` to document the exact implementation paths and env vars: `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR`, per-job directories `job-<id>/{request_meta.json,status.json,result.json,events.jsonl}`, `jobs/uploads/`, `ProviderRegistry` data-root lookup order, and `Three.js 0.179` / `TypeScript 5.7` (`frontend/package.json`).
  3. Record a new investigation snapshot `.kb/investigations/2026-11-21-v050-seam-unification.md` summarizing the `N01`–`N12` verification evidence, and bump `last-verified` + `verified-against` across all modified `.kb/` documents only after running every verification command against the final commit.
- **Automated Doc Smoke Gate (`test_v4_docs_and_cli_smoke.py`):**
  - Execute the CLI commands from `README.md` (`build --inventory-file ...`, `edit`, `verify`, `models status`, `models setup` dry-run, `catalog export-attribution-only`) in a temporary directory during `pytest` so CLI flag drift is caught automatically.

---

## 4. Verification Suites & Release Exit Criteria (`v0.5.0`)

`v0.5.0` is ready to tag and push **if and only if** all four new gate suites (`Gates V1–V4`) and all existing suites pass simultaneously:

1. **`Gate V1` (`tests/remediation/test_v1_unified_certification_boundary.py`):**
   - Kernel-exported control passes; `+0.4 LDU` coordinate shift, non-cubic rotation, inline Type-3 triangle, custom submodel shadowing `3001.dat`, and public `UC5` edit on `+0.4 LDU` bricks all fail closed with explicit pose/grammar errors across both API delivery and `cli.py verify`.
   - Under `CERT_IMPORTED_EDIT_STATIC`: `execution_operations = []`, missing `ImportedEditEvidence`, unknown delta IDs, tampered `before_mpd_text`, `catalog_sha256 = '0'*64`, and `schema_version = '999.0.0'` all fail across frontier-addition, submodel-replacement, and structural-repair artifacts.
   - Rebalancing `used=1, remaining=1` on a 2-brick MPD and mutating any stored certificate, sidecar, inventory, or before-MPD SHA-256 digest in `.bundle.json` fail `cli.py verify`.
2. **`Gate V2` (`tests/remediation/test_v2_transactions_context_and_cli_roundtrip.py` + `frontend/src/__tests__/v2_context_and_parser.test.ts`):**
   - Two concurrent first builds on an absent `scene_id` commit **exactly one** winner (`SUCCEEDED`) and reject the second (`STALE_REVISION_CONFLICT`).
   - Empty-scene sync advances `SceneRevisionStore`; `/validate-trial` never mutates server state; stale `/sync` returns `HTTP 409`.
   - Policy changes, kit switch + `Undo/Redo`, duplicate `0 !MIXER_INST` tags, `1 BAD LINE` Type-1 records, and failed sync never leave a green verification badge in `useStudioStore`.
   - `build` with `FINITE_COLORED` -> `edit` *without* repeating inventory flags preserves `FINITE_COLORED` bounds; both `is_total_stock=True` and `is_total_stock=False` (spare-bin) edits pass fresh-process `ai-ldraw-mixer verify` and fail if retained baseline is altered.
3. **`Gate V3` (`tests/remediation/test_v3_server_auth_origins_and_supervision.py` + Playwright Auth E2E):**
   - WebSocket handshakes from `http://localhost.evil.example`, `http://127.0.0.1.evil.example`, and `http://test-attacker.example` are rejected prior to `accept()`.
   - Headless Chromium Playwright journey against `--allow-lan --auth-token` unlocks via the Studio auth dialog (`HttpOnly` session cookie) and completes preflight + SSE build + live WebSocket snap + `/ldraw` asset load.
   - Hung/slow worker stage terminates within bounded grace after `max_wall_clock_s`; `12` sequential jobs with `max_retained_jobs=8` retain `<= 8` records and `0` leaked `_tasks`; `UploadMediaStore` recovers unexpired uploads and reaps expired orphans across restart; oversized chunked upload without `Content-Length` fails `HTTP 413`; `MIXER_DISABLE_MLX=1` / sandboxed MLX probe never aborts pytest.
4. **`Gate V4` (`tests/remediation/test_v4_docs_and_cli_smoke.py` + `MARC-1..5` Rev 4):**
   - `MARC-1..5` (including `MARC-4B` synthetic regression + new `MARC-4C` real-photo holdout with enforced `source_photo_*` thresholds) and all 7 ablations pass (`all_release_gates_passed == True`).
   - Attribution-only `.whl` contains `0` `CC-BY-SA` catalog records; clean venv wheel install passes; `frontend` Vitest passes with `0` warnings; `frontend/dist` byte-matches `static_ui/`; all `README.md` & `.kb/` CLI commands pass smoke execution; `0` broken relative Markdown links across the repository.
