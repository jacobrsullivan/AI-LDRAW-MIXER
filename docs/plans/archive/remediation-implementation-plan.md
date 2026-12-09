# Remediation & Hardening Implementation Plan (`Milestones M1–M4`)

**Target Baseline:** `v0.3.0` (`commit 96d11b8`) -> **`v0.4.0` (Fail-Closed, Interactive & Distributable Release)**  
**Source Audit:** [`assessment-20Nov.md`](../../assessments/archive/assessment-20Nov.md) (`F01`–`F19`, §3.3 Maintainability, §6 Capability Honesty, §8 Benchmark Qualification, §9 Revision-Bound UX)  
**Scope Constraints:**
- **Zero upstream mutations:** Never modify or push to `jacobrsullivan/topographical-tensors` or `jacobrsullivan/LDRAW-CORE-VIEWER`. (`Phase E0` upstream `topo_brick` cutover & `UPSTREAM_LOCK.json` remain gated on internal `topo_brick` Phase 11 landing upstream, and are tracked explicitly as open until that cutover occurs.)
- **Fail-closed invariant:** No API response, CLI command, or Studio badge may report `SUCCEEDED`, `GREEN`, or `0 Inventory Overruns` unless the **exact current scene revision**, **complete leaf brick set**, **active inventory/license constraints**, and **final artifact certificate** were verified together without silent drops or stale state.

---

## 1. Finding-to-Milestone Traceability Matrix

Every finding (`F01`–`F19`), maintainability concern (§3.3), and benchmark qualification gap (§8) in [`assessment-20Nov.md`](../../assessments/archive/assessment-20Nov.md) is assigned to an explicit milestone and automated exit gate:

| Finding / Gap | Severity | Summary | Target Milestone | Verification Gate |
| :--- | :---: | :--- | :---: | :--- |
| **`F01`** | **P1** | `/sync` & `/certify` drop colliding/unknown bricks, snap arbitrary poses silently, and report `is_stable=true` (`GREEN`) on a reduced subset scene | **M1** | `Gate M1` |
| **`F02`** | **P1** | `final_artifact_gate.py` accepts `certificate_override_json` without binding `cert.placed_parts` (part, color, pose, grounding) to `assembly` | **M1** | `Gate M1` |
| **`F03`** | **P1** | Route A (`full_orchestrator.py`) ignores `gate_final.passed == False` during final resealing and still delivers `mpd_text` as `SUCCEEDED` | **M1** | `Gate M1` |
| **`F04`** | **P1** | `SceneRevisionStore.commit_if_revision_matches()` is unused; tabs share `studio-main`; completed jobs overwrite mid-job user edits/undos | **M1** | `Gate M1` |
| **`F05`** | **P1** | Submodel re-prompt/repair hardcodes `OPEN_CATALOG` / `FULL_COMPILED_CATALOG` / `OFFLINE`; `Undo/Redo` & Monaco edits leave stale `0 Overruns` badges | **M1** | `Gate M1` |
| **`F06`** | **P1** | `updateBrickInMPDText()` mutates shared `.ldr` definition blocks in place, moving unlocked/locked sibling instances that reference the same block | **M1** | `Gate M1` |
| **`F07`** | **P2** | Python & TS `0 !MIXER_INST` stampers start counters at `0` without reserving existing IDs, causing duplicate-tag errors; pre-`0 FILE` preamble dropped | **M1** | `Gate M1` |
| **`F09`** *(delivery)* | **P1** | `coordinator._run_job` does not enforce `max_wall_clock_s` deadline after `to_thread` returns; `UnifiedMemoryScheduler` & job queue unbounded | **M1** *(+ M3)* | `Gate M1` & `Gate M3` |
| **§3.3** | **Arch** | Duplicated assembly reconstruction, gate sealing, and edit logic across `1,100`-line `full_orchestrator.py`, `ws_session.py`, `cli.py`, and `default_pipeline.py` (`except ImportError` masking internal errors) | **M1** | `Gate M1` |
| **`F08`** | **P1** | `StudioViewport.tsx` does not wire `InputEventHandler`, `TransformControlsManager`, `WS /live`, `/constrain`, or `updateBrickTransformOrColor()` | **M2** | `Gate M2` |
| **`F11`** | **P2** | `default_pipeline.py` leaves `use_local_mlx=False` on normal Route-A requests; `llm_synthesizer.py` ignores LLM-selected `macro_id` beyond `has_gate` | **M2** | `Gate M2` |
| **`F12`** | **P2** | Named SSE stage events are ignored by `EventSource.onmessage`; `Last-Event-ID` & `EventSource.close()` cleanup incomplete | **M2** | `Gate M2` |
| **`F13`** | **P2** | `ws_session.py` reads `max_utilization` instead of `peak_utilization`, fabricates height stresses, uses AABB support shortcut as green cert, lacks per-session trial lock | **M2** | `Gate M2` |
| **`F14`** | **P2** | `StudioViewport.tsx` omits `SceneManager.dispose()` on unmount, leaking `requestAnimationFrame` loops and listeners under `StrictMode` | **M2** | `Gate M2` |
| **`F10`** | **P2** | `ArchitectJobCoordinator` restart marks unfinished jobs failed but loses completed jobs, events, idempotency keys, and lacks TTL retention | **M3** | `Gate M3` |
| **`F16`** | **P2** | Wildcard CORS, HTTP filesystem `image_path`/`mesh_path` inputs, missing WebSocket origin/token guard, and post-read upload/MPD expansion bounds | **M3** | `Gate M3` |
| **`F17`** | **P2** | `resolve_local_hf_snapshot()` picks `sorted()[-1]` instead of pinned commit SHA + digest verification; Depth/DINO bypass `require_provider()` | **M3** | `Gate M3` |
| **`F18`** | **P2** | Built wheel omits `frontend/dist`, `DATA_LICENSE.md`, and `THIRD_PARTY_NOTICES.md`; hardcoded `$HOME` & personal Ollama URLs; port `8787` vs `8765` mismatch | **M3** | `Gate M3` |
| **`F19`** | **P2** | CLI `build`/`edit`/`verify` omit complete verification bundle (profile, foundation, ledger, sidecar, provenance) and `CERT_IMPORTED_EDIT_STATIC` delta-trace check | **M3** | `Gate M3` |
| **`F15`** | **P2** | Route-B photo metrics compare against conditioned `14×15` mesh rather than input photo/matte, omit fitted 2D framing, and are not recomputed after `repair()` | **M4** | `Gate M4` |
| **§6 / §8 / §9** | **P2** | `.dat` cache lacks library hash & fallback provenance; `ru_maxrss` vs live macOS `ri_phys_footprint`; `MARC-2`/VQA ablation framing; `all_six_release_gates_passed` gaps; README/UI badge calibration | **M4** | `Gate M4` |

---

## 2. Milestone M1: Fail-Closed Certification, Scene Integrity & Atomic Revision Authority

**Objective:** Eliminate every correctness and silent-corruption defect (`F01`–`F07`, `F09` delivery, and §3.3 service consolidation) so no API, CLI, or UI path can certify a partial scene, accept a mismatched certificate, lose finite-inventory constraints, mutate aliased siblings, or overwrite concurrent user edits.

### M1.1 Consolidate Authoritative Reconstruction & Delivery Services (§3.3, `F01`, `F02`, `F03`)
1. **Create `src/mixer_architect/scene_reconstructor.py`:**
   - Replace the duplicated `.mpd` -> `AssemblyState` and `cert_json["placed_parts"]` -> `AssemblyState` loops in `full_orchestrator.py`, `ws_session.py`, `final_artifact_gate.py`, and `cli.py` with two single-source-of-truth functions:
     - `reconstruct_assembly_from_mpd_strict(mpd_text: str, *, max_expanded_leaves: int = 10_000, pos_tol_ldu: float = 0.5, rot_tol: float = 1e-3) -> StrictSceneReconstruction`
     - `reconstruct_assembly_from_certificate_strict(cert_json: Dict[str, Any]) -> AssemblyState`
   - **Fail-closed rules (`F01`):**
     - Any unknown/unsupported `part_id`, non-cubic continuous rotation (`max_abs_err > rot_tol`), fractional off-grid position (`> pos_tol_ldu`), or pairwise `AssemblyState.place_root_part` collision records structured diagnostics (`unknown_leaf_ids`, `off_grid_leaf_ids`, `colliding_leaf_ids`) and sets `reconstruction.is_complete_and_valid = False`.
     - Remove direct mutations of private `asm._next_instance_id` where public `AssemblyState` placement order suffices, or encapsulate an explicit `InstanceBijectionMap` (`brick_instance_id <-> tb_instance_id`).
   - Narrow `default_pipeline.py:78–84` (`except ImportError`) to explicit module-availability detection (`importlib.util.find_spec("mixer_architect.full_orchestrator")`) so internal `ImportError`s inside `full_orchestrator` propagate with full tracebacks instead of silently falling back to the Stage-B slice.
2. **Create `src/mixer_architect/verification/artifact_delivery.py` (`F02`, `F03`):**
   - Harden `verify_and_seal_final_artifact()` in `final_artifact_gate.py` (`F02`):
     - Whenever `certificate_override_json` is supplied, construct canonical part signatures `(canonical_part_id, int(color_id), (x, y, z), rot_id, bool(is_grounded))` for **all three** representations—`cert_art.placed_parts`, `assembly.placed_parts`, and reparsed `(flat_mpd, mpd_leaves)`—and assert **exact triple equality** (`cert == assembly == mpd`). Any color, part, pose, or grounding discrepancy returns `passed=False` with `CERTIFICATE_ASSEMBLY_MISMATCH`.
   - Enforce mandatory final-gate sealing (`F03`):
     - Introduce `build_verified_architect_result(..., gate_outcome: FinalArtifactGateOutcome, ctx: JobExecutionContext) -> ArchitectResult`.
     - Wire **all** terminal delivery paths (`Route A` in `full_orchestrator.py:1072`, `UC5` edit/repair in `full_orchestrator.py`, `Route B` in `field_adapters.py`, and Stage-B fallback in `default_pipeline.py`) through `build_verified_architect_result()`.
     - If `not gate_outcome.passed`, `build_verified_architect_result()` **never** sets `SUCCEEDED` or `CERTIFIED_PARTIAL` and **never** exposes `mpd_text` as certified; it returns `TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET` (or `FAILED`) with `gate_outcome.reasons`.

### M1.2 Fail-Closed Warm Physics Status (`F01`)
1. **Update `src/mixer_studio_server/ws_session.py` (`sync_scene` & `certify_scene`):**
   - Store `reconstruction_valid: bool`, `omitted_leaf_ids: Tuple[str, ...]`, `colliding_leaf_ids: Tuple[str, ...]`, and `pose_quantization_warnings: Tuple[str, ...]` on `WarmSceneSession`.
   - If `not reconstruction_valid` (e.g., `collision_skips > 0`, unknown parts, or non-orthogonal/fractional poses), `certify_scene()` MUST return:
     - `"certification_state": "INVALID_SCENE_GEOMETRY"` (distinct from `"CERTIFIED_STABLE"` and `"UNSTABLE"`),
     - `"is_stable": False`,
     - Full diagnostic arrays (`colliding_leaf_ids`, `omitted_leaf_ids`, `pose_warnings`).
2. **Update `frontend/src/StudioApp.tsx` & `StudioViewport.tsx`:**
   - Parse both `/sync` and `/certify` responses; map `INVALID_SCENE_GEOMETRY` to `RED` (`Port Snap / Scene: COLLISION OR UNSUPPORTED PART`) so a two-brick coincident collision (`3001.dat` × 2 at identical pose) can **never** show green.

### M1.3 Authoritative Per-Session `SceneRevisionStore` CAS & Tab Isolation (`F04`)
1. **Server-side revision authority (`coordinator.py`, `ws_session.py`, `contracts.py`):**
   - Add `scene_id: str = "default"` to `ArchitectRequest`.
   - Generate a unique `scene_id` per browser tab (`crypto.randomUUID()` stored in `sessionStorage`, not shared `"studio-main"`).
   - Register the authoritative scene revision in `coordinator.revision_store` (`SceneRevisionStore`) on `/api/session/{scene_id}/sync` and on job admission:
     - When `req.existing_mpd_text` or `req.base_scene_revision` is submitted, verify `base_scene_revision` against `revision_store.get_current_revision(req.scene_id)` at admission **and** atomically execute `revision_store.commit_if_revision_matches(scene_id, expected_rev=req.base_scene_revision, new_rev=result.new_scene_revision, mpd_text=result.mpd_text)` before committing the result!
     - If the user modified the scene while the job was running, `commit_if_revision_matches` returns `False`, and the job finishes with `TerminalStatus.STALE_REVISION_CONFLICT` (preserving the user's newer edits untouched).
2. **Client-side CAS & unified job guard (`useStudioStore.ts`, `GenerativeArchitectPanel.tsx`, `SubmodelTreePanel.tsx`):**
   - Move `activeJobId` into `useStudioStore` so generation and submodel edit/repair share one mutex busy lock.
   - Capture `submittedFromRevision = store.sceneRevision` when launching any job; on completion, verify `useStudioStore.getState().sceneRevision === submittedFromRevision` before applying `loadMPDScene`, otherwise surface a non-destructive `"Scene changed while job ran — click to review or discard"` banner instead of overwriting newer edits or undos.

### M1.4 End-to-End Constraint Persistence & Honest Revision-Bound Badges (`F05`, §9)
1. **Scene-level `ConstraintContext` in `useStudioStore.ts`:**
   - Centralize `foundationPolicy`, `catalogLicensePolicy`, `localityPolicy`, `surfaceStyle`, `scalePreset`, and `inventorySnapshot` in `useStudioStore` (instead of local `useState` inside `GenerativeArchitectPanel.tsx`).
   - Update `SubmodelTreePanel.tsx` (`ADD_OR_REPROMPT` & `REPAIR_STABILIZE`) to read the store's active `ConstraintContext` (`inventory_snapshot` with `is_total_stock: true` so locked retained bricks are subtracted from finite kit stock via `SceneInventoryLedger(retained_scene_mpd=...)`, `catalog_license_policy`, `foundation_policy`, and `locality_policy`) instead of hardcoding `OPEN_CATALOG`!
   - Update `SubmodelTreePanel.tsx` result handler to pass `inventoryReport: res.inventory_ledger`, `certificateJson: res.certificate_json`, and `verifiedRevision: res.new_scene_revision` into `loadMPDScene`.
2. **Revision-bound verification status & full `Undo/Redo` snapshots:**
   - Include `inventoryReport`, `coreSkinExposureMap`, `utilizationByInstanceId`, `reprojectionMetrics`, and `verifiedSceneRevision` inside every `HistorySnapshot` pushed to `undoStack` / `redoStack`.
   - In `InventoryLedgerPanel.tsx`, replace `zeroOverruns: true` fallback with a 4-state revision-bound badge:
     - `VERIFIED: 0 Inventory Overruns` (only when `inventoryReport !== null && verifiedSceneRevision === sceneRevision && !hasOverrun`)
     - `OVERRUN DETECTED` (`hasOverrun === true`)
     - `OPEN CATALOG (Unbounded Stock)` (`mode === 'OPEN_CATALOG'`)
     - `UNVERIFIED (Edited Since Last Check)` (`verifiedSceneRevision !== sceneRevision` after manual Monaco/gizmo edits).

### M1.5 Copy-on-Write Shared Submodel Instance Edits & Collision-Free Tagging (`F06`, `F07`, §9)
1. **Copy-on-write submodel unsharing (`frontend/src/ldraw-mpd/mpdSerializer.ts` & `src/mixer_architect/identity_and_locks.py`, `F06`):**
   - In `updateBrickInMPDText(mpdText, brickInstanceId, updates, { scope: 'INSTANCE_ONLY' | 'SHARED_DEFINITION' = 'INSTANCE_ONLY' })`:
     - Walk `leaf.submodelInstancePath` from root to `leaf.definitionBlock`. If any ancestor `.ldr` block along that path is instantiated **more than once** across `doc.submodelInstances`, clone that `.ldr` definition block into a fresh unique block name (e.g., `child__inst_1.ldr`), update only the targeted parent Type-1 reference line to point to `child__inst_1.ldr`, preserve all sibling `0 !MIXER_INST` leaf IDs unchanged, and check `lockedInstanceIds` across all world leaves before committing!
2. **Collision-free `0 !MIXER_INST` allocation & preamble preservation (`F07`, §9):**
   - In both Python `stamp_persistent_instance_tags()` and TypeScript `stampMissingMixerInstanceTags()`:
     - Pre-scan the entire document with `/^0\s+!MIXER_INST\s+(\S+)/gm` into `existingIds: Set<string>` (plus max numeric suffix) before stamping, advancing `counter` past any existing `${prefix}_${NNNNN}` ID so mixed tagged/untagged `.mpd`s have **zero** ID collisions.
   - Preserve header/preamble lines before the first `0 FILE` block in `ParsedMPDDocument.preambleLines` so `serializeMPDDocument()` round-trips file headers without dropping pre-`0 FILE` comments, and document 4-decimal Type-1 canonicalization accurately as **structure-preserving canonical `.mpd` serialization** (replacing `"lossless byte-for-byte"` wording).

### M1.6 Post-Execution Deadline Enforcement & Memory/Queue Admission (`F09` delivery)
1. **Deadline check before commit (`coordinator.py`):**
   - Immediately after `await asyncio.to_thread(fn, ctx)` returns in `_run_job()`, invoke `ctx.check_cancelled_or_expired()` **before** `_finalize_job()` so a job that overran `max_wall_clock_s` inside its final call transitions to `NO_CERTIFIED_RESULT_WITHIN_BUDGET` instead of `SUCCEEDED`.
   - Pre-decrement `ctx.consume_llm_vlm_call()` **before** invoking any VLM/LLM provider call rather than after return.
   - Add `max_queued_jobs: int = 16` and `max_concurrent_jobs: int = 2` bounded semaphore/admission checks in `ArchitectJobCoordinator.submit_job()` (returning HTTP `429 Too Many Requests` when full) and invoke `UnifiedMemoryScheduler.check_memory_budget()` before each portfolio candidate and Route-B stage.

### Milestone M1 Exit Gate (`Gate M1`)
- **`tests/remediation/test_m1_fail_closed_integrity.py` & `frontend/src/__tests__/m1_cow_and_constraints.test.ts`:**
  1. Two coincident `3001.dat` bricks -> `/sync` & `/certify` return `is_stable == False`, `certification_state == "INVALID_SCENE_GEOMETRY"`, `collision_skips == 1` (`F01`).
  2. Red `3001` `certificate_override_json` + yellow `3001` assembly/MPD -> `verify_and_seal_final_artifact` returns `passed == False` with `CERTIFICATE_ASSEMBLY_MISMATCH` (`F02`).
  3. Fault-injected `gate_final.passed = False` in Route A -> `execute_architect_pipeline` refuses to deliver `mpd_text` and returns `NO_CERTIFIED_RESULT_WITHIN_BUDGET` (`F03`).
  4. Concurrent scene edit / `Undo` while job runs -> `SceneRevisionStore.commit_if_revision_matches` rejects stale commit (`STALE_REVISION_CONFLICT`) and client preserves newer revision (`F04`).
  5. Submodel re-prompt & repair on finite `10698-nested-150` + `ATTRIBUTION_ONLY_CATALOG` -> enforces finite kit & `CC-BY-4.0`, updates ledger, invalidates badge to `UNVERIFIED` on manual Monaco edit, and restores exact report on `Undo` (`F05`).
  6. `child.ldr` instantiated at `X=0` and `X=100` -> moving instance 1 to `X=20` copy-on-write clones `child__inst_1.ldr`, resulting in world `X=20` and `X=100` (`F06`).
  7. Partially tagged `.mpd` with existing `inst_00000` + untagged Type-1 line -> both Python & TS stampers assign `inst_00001` with `0` collisions (`F07`).
  8. Pipeline sleeping `100 ms` under `10 ms` `max_wall_clock_s` -> returns `NO_CERTIFIED_RESULT_WITHIN_BUDGET`, never `SUCCEEDED` (`F09`).

---

## 3. Milestone M2: Trustworthy Interactive Viewport Loop, SSE & Neural Route A Wiring

**Objective:** Connect the 3D viewport's interactive selection, rigid gizmo dragging/rotation, live WebSocket port snapping, named SSE progress streaming, viewport disposal, and local MLX Route-A model selection (`F08`, `F11`, `F12`, `F13`, `F14`).

### M2.1 Connect Interactive Selection, Rigid Gizmos & Live Snap (`F08`)
1. **Wire `SelectionManager`, `TransformControlsManager` & `InputEventHandler` in `StudioViewport.tsx`:**
   - Instantiate `TransformControlsManager` (configured strictly for `'translate'` with `20 LDU` XY / `8 LDU` Y-vertical snap increments and `'rotate'` with `90°` (`Math.PI / 2`) snap increments; `scale` gizmo axis permanently disabled) and `StudioInputController` bound to `useStudioStore`.
   - Sync `useStudioStore.gizmoMode` (`'translate' | 'rotate'`) to `transformControls.setMode(gizmoMode)` via `useEffect`.
   - Block gizmo attachment when any selected brick is in `lockedInstanceIds` (displaying a `"Locked Instance"` tooltip).
2. **Live WebSocket `/constrain` Ghost Preview & Transactional Commit:**
   - Open `WS /api/session/${sceneId}/live` per tab in `StudioApp.tsx`.
   - During gizmo drag (`objectChange`), throttle (`30 ms`) `{"action": "constrain", "part_id", "rot_id", "pos"}` messages over the WebSocket, updating a translucent ghost mesh & `portSnapStatus`:
     - `SOLVER_VERIFIED_GREEN` (collision-free, mated port, solver-certified equilibrium)
     - `HEURISTIC_AMBER` (collision-free & supported, equilibrium pending full commit)
     - `COLLISION_OR_UNSTABLE_RED` (blocked on release; snaps back to pre-drag pose!).
   - On legal `dragging-changed: false` release, call `updateBrickTransformOrColor(pieceId, { worldPosLDraw, worldRotLDraw })` -> triggers `/sync` + `/certify`, pushes an atomic `HistorySnapshot` for `Cmd+Z` Undo, and marks finite-inventory status accurately.

### M2.2 Honest Solver Stress & Thread-Safe Warm Sessions (`F13`)
1. **Fix `EquilibriumResult` field mapping & remove fabricated stresses (`ws_session.py`):**
   - Read `eq.peak_utilization` (matching `topo_brick/evaluation/static_equilibrium.py`) instead of nonexistent `eq.max_utilization`.
   - When `patch_utilizations` is unavailable/empty, return `utilization_available: False` and `{}` (disabling the stress heatmap toggle with `"Per-joint utilization unavailable for this solver mode"` instead of fabricating height-based numbers).
   - Remove the axis-aligned `support_xy_bounds` shortcut from `CERTIFIED` status: `constrain_placement` runs actual `kernel.validator.evaluate(sess.assembly)` on the trial placement (or labels any fast pre-check explicitly as `ESTIMATED_ONLY`), guarded end-to-end by a per-session `sess.trial_lock = threading.RLock()` around `place_root_part` -> `evaluate` -> `remove_part`.

### M2.3 Named SSE Progress Consumption & Cleanup (`F12`)
1. **Fix SSE framing & client listener (`coordinator.py`, `GenerativeArchitectPanel.tsx`, `SubmodelTreePanel.tsx`):**
   - Update `/api/architect/jobs/{job_id}/events` in `coordinator.py` to honor the standard `Last-Event-ID` HTTP header (in addition to `after_seq`) and emit a unified `event: stage_event` (with `stage` inside JSON `data`) alongside default `data:` messages so both `addEventListener('stage_event', ...)` and `onmessage` fire reliably on every stage transition (`ADMITTED`, `ROUTING`, `PORTFOLIO_REALIZING`, `CRITIQUE_REFINING`, `TERMINAL`).
   - Wrap polling/streaming in `try ... finally { es?.close(); setActiveJobId(null); }` and transition timed-out polls explicitly to `DISCONNECTED_OR_TIMED_OUT`.

### M2.4 Wire Local Neural Route A (`use_local_mlx`) & Provider Disclosure (`F11`)
1. **Connect `LOCAL_ONLY` to Route-A MLX synthesis & VQA (`default_pipeline.py`, `full_orchestrator.py`, `llm_synthesizer.py`):**
   - Pass `use_local_mlx=(req.locality_policy != LocalityPolicy.OFFLINE)` from `default_pipeline.py` into `execute_full_architect_orchestrator()` when `qwen3_vl_8b_mlx` is cached and allowed by `ProviderRegistry.require_provider()`.
   - Fix `synthesize_initial_dsl()` in `llm_synthesizer.py`: when the MLX model returns a valid `macro_id` in `ALL_MACRO_REGISTRY` (plus extracted dimensional/boolean parameters `has_gate`, `tower_courses`, `symmetry`, etc.), instantiate **that selected macro** with the model's parameters (and raise `max_tokens` on freeform JSON AST synthesis from `160` to `768` with schema validation).
   - Expose `active_providers` (`e.g., qwen3_vl_8b_mlx` vs `deterministic_macro_fallback` + exact fallback reason) in `ArchitectResult` and render a visible **Provider Provenance Pill** in `GenerativeArchitectPanel.tsx`.

### M2.5 Viewport Resource Disposal (`F14`)
1. **Fix `StudioViewport.tsx` & `SceneManager.ts` cleanup:**
   - Call `sm.dispose()` inside `StudioViewport`'s `useEffect` cleanup, ensuring `cancelAnimationFrame(this.animationId)`, `window.removeEventListener('resize', ...)`, `controls.dispose()`, `transformControls.dispose()`, and `renderer.dispose()` all execute cleanly (including under React 18 `StrictMode` double-invocation).

### Milestone M2 Exit Gate (`Gate M2`)
- **`tests/remediation/test_m2_sse_mlx_and_ws_safety.py`, `frontend/src/__tests__/m2_viewport_lifecycle.test.tsx` & `tests/e2e_studio/test_m2_interactive_gizmo_and_snap.py`:**
  1. Playwright E2E selects a brick in the 3D viewport, drags/rotates it onto a colliding brick (`RED` -> rejected), drags it onto a legal stud (`SOLVER_VERIFIED_GREEN` -> committed), verifies `.mpd` coordinates updated, verifies a locked shared-definition sibling stayed at its exact world pose, and presses `Cmd+Z` to restore original `.mpd` (`F08`).
  2. Public `POST /api/architect/jobs` with `locality_policy="LOCAL_ONLY"` invokes `qwen3_vl_8b_mlx` (verified via recorded `active_providers["intent_and_dsl"]` and macro selection affecting realized geometry) and discloses fallback cleanly when `OFFLINE` (`F11`).
  3. Browser E2E asserts live intermediate SSE stage messages (`PORTFOLIO_REALIZING`) appear in `job-stage-message` *before* `TERMINAL` and `EventSource` closes cleanly on error/cancel (`F12`).
  4. Concurrent WebSocket `constrain` calls on a cantilevered assembly report exact `peak_utilization` with zero race conditions on `sess.assembly` (`F13`).
  5. Mounting/unmounting `StudioViewport` 10× under React `StrictMode` leaves `0` active `requestAnimationFrame` callbacks or leaked `resize` listeners (`F14`).

---

## 4. Milestone M3: Self-Contained Distribution, Durable Recovery, Runtime Provenance & Local Security

**Objective:** Make `ai-ldraw-mixer` cleanly installable from a standalone Python wheel outside the source checkout, recoverable across restarts, strict on local HTTP/WebSocket boundaries, and cryptographically pinned on model weights and CLI verification bundles (`F10`, `F16`, `F17`, `F18`, `F19`).

### M3.1 Durable Job Persistence, Atomic Writes & Retention (`F10`)
1. **Upgrade `ArchitectJobCoordinator` (`coordinator.py`):**
   - Write `status.json`, `result.json`, and append-only `events.jsonl` atomically (`write to .tmp` + `os.fsync` + `os.replace`).
   - On startup, `_load_persisted_jobs()` reloads both `TERMINAL` jobs (restoring `self._jobs[job_id]`, `rec.events`, `rec.result`, and `self._idempotency_map[request_id] = job_id`) and marks interrupted in-flight jobs `FAILED (interrupted_by_service_restart)`.
   - Add configurable retention/eviction (`max_retained_jobs = 200`, `warm_session_ttl_s = 3600`, `upload_ttl_s = 3600`) so disk and RAM usage stay bounded.

### M3.2 Localhost Origin/Token Security & Pre-Work Quotas (`F16`)
1. **Harden HTTP & WebSocket boundaries (`mixer_studio_server/app.py`, `ws_session.py`, `contracts.py`):**
   - Replace `allow_origins=["*"]` with strict loopback origin allowlisting (`http://127.0.0.1:<port>`, `http://localhost:<port>`) by default; verify WebSocket `Origin` headers on `WS /api/session/{scene_id}/live`.
   - Require an explicit `--allow-lan --auth-token <token>` (or `MIXER_STUDIO_TOKEN`) if `--host` is bound to a non-loopback address (`0.0.0.0`), enforcing `Authorization: Bearer <token>` on all `/api/*` and WebSocket routes.
   - Remove raw filesystem `image_path` / `mesh_path` acceptance from HTTP endpoints (`POST /api/architect/jobs` and `/preflight` accept only `upload_id` tokens returned by `/api/architect/upload-media` or size-bounded `image_base64` with `max_length = 16_000_000`; raw local `Path` inputs remain available only to direct Python/CLI `cli.py` callers).
   - Enforce streaming `Content-Length <= 25 MB` middleware before reading request bodies, `max_length = MAX_MPD_BYTES` on `/sync`, and `MAX_EXPANDED_MPD_LEAVES = 10_000` inside `parse_mpd_world_instances` (blocking exponential DAG bomb expansion even within depth `16`).

### M3.3 Content-Verified Runtime Model Provenance (`F17`)
1. **Pin snapshot revisions & SHA-256 digests (`contracts.py`, `runtime/provider_registry.py`, `model-provenance-lock.json`):**
   - Replace `"main"` revisions in `model-provenance-lock.json` with exact 40-char commit SHAs and `config_or_weight_sha256` digests for every registered local model (`Qwen3-VL-8B-Instruct-4bit`, `BiRefNet_lite`, `Depth-Anything-V2-Small-hf`, `dinov2-base`).
   - Update `resolve_local_hf_snapshot(repo_id, required_revision, expected_sha256)` to resolve `snapshots/<required_revision>` directly (never `sorted()[-1]`) and verify the primary safetensors/config SHA-256 header before loading.
   - Route **all** model loads (`segmentation.py`, `field_adapters.py` Depth-Anything, `dual_renderer.py` DINOv2, `llm_synthesizer.py` / `vqa_critic.py` Qwen) through `ProviderRegistry.require_provider(...)`, recording exact loaded commit SHAs and any fallback reasons in `ProvenanceManifest`.
   - Add an automated test asserting byte-for-byte identity between root `model-provenance-lock.json` and `src/mixer_architect/assets/model-provenance-lock.json`.

### M3.4 Self-Contained Studio Wheel, Notices & Portable Defaults (`F18`)
1. **Package `frontend/dist` & all data/third-party notices (`pyproject.toml`, `app.py`):**
   - Add `license-files = ["LICENSE", "DATA_LICENSE.md", "THIRD_PARTY_NOTICES.md"]` in `pyproject.toml`.
   - Output/sync production Vite assets into `src/mixer_studio_server/static_ui/` and include `mixer_studio_server = ["static_ui/**/*", "static_ui/*"]` in `[tool.setuptools.package-data]` so `importlib.resources.files("mixer_studio_server") / "static_ui"` serves the complete Studio UI from an installed wheel anywhere on disk.
   - Add `scripts/build_attribution_only_wheel.py` option for stripping `CC-BY-SA-4.0` Tier-B shadow records when building an attribution-only distribution.
   - Remove all `~/...` hardcoded paths (`dual_renderer.py`, `routes_ldraw_assets.py`, `contracts.py`) and personal Ollama URLs, standardizing on `AI_LDRAW_MIXER_DATA_DIR` / `LDRAW_DIR` -> platform-standard user data directories (`~/Library/Application Support/ai-ldraw-mixer` on macOS, `~/.local/share/ai-ldraw-mixer` on Linux) and unifying the default server & `vite.config.ts` proxy port on **`8765`**.

### M3.5 Complete CLI Verification Bundles & `CERT_IMPORTED_EDIT_STATIC` Delta-Trace Replay (`F19`)
1. **Versioned `.bundle.json` export & `verify` restoration (`cli.py`, `final_artifact_gate.py`):**
   - Both `ai-ldraw-mixer build` and `ai-ldraw-mixer edit` emit `<output>.mpd`, `<output>.cert.json`, `<output>.sidecar.json`, and `<output>.bundle.json` (containing `schema_version`, `cert_profile`, `foundation_policy`, `catalog_license_policy`, `model_license_policy`, `inventory_ledger`, `provenance_manifest`, and SHA-256 bindings).
   - `ai-ldraw-mixer verify <mpd>` loads `<mpd>.bundle.json` (allowing stricter `--catalog-policy` / `--foundation` CLI overrides) and verifies the exact profile, finite inventory conservation, sidecar identity locks, and provenance hashes.
   - Implement **Delta-Trace Replay Verification** in `final_artifact_gate.py` for `CERT_IMPORTED_EDIT_STATIC`: start from the locked/retained base `AssemblyState` and replay every newly appended `AtomicBuildStep` (verifying monotone insertion corridors, collision freedom, and intermediate static equilibrium for all newly added parts!).

### Milestone M3 Exit Gate (`Gate M3`)
- **`tests/remediation/test_m3_packaging_recovery_security_and_provenance.py`:**
  1. Restarting `ArchitectJobCoordinator` on an existing `jobs_dir` restores `get_job(old_id)` + idempotency key and marks mid-flight jobs `FAILED` (`F10`).
  2. Cross-origin POST/WS and HTTP `image_path="/etc/hosts"` or DAG-expanded `> 10,000`-leaf `.mpd` бомbs are rejected with `403`/`422` (`F16`).
  3. Planting an unapproved `snapshots/zzzz_fake` directory in `HF_HUB_CACHE` is ignored/rejected in favor of the pinned SHA in `model-provenance-lock.json` (`F17`).
  4. `uv build --wheel` produces a wheel containing `static_ui/index.html`, `LICENSE`, `DATA_LICENSE.md`, and `THIRD_PARTY_NOTICES.md`; installing that wheel into an isolated `/tmp` virtualenv outside the repository starts `ai-ldraw-mixer serve` (`GET /` returns 200 HTML) and completes `build -> edit -> verify` end-to-end (`F18`, `F19`).

---

## 5. Milestone M4: Honest Photo Reprojection, Live Memory Profiling & Benchmark Re-Qualification

**Objective:** Close the remaining perceptual metric, renderer-cache, macOS memory-sampling, and benchmark-harness gaps (`F15`, §6, §8, §9) and align every claim in `README.md` with reproducible, apples-to-apples measurements.

### M4.1 Source-Photo Reprojection Fidelity & Post-Repair Re-Measurement (`F15`)
1. **Separate `source_photo_*` vs `target_mesh_*` metrics (`field_adapters.py`, `dual_renderer.py`, `PhotoComparisonPanel.tsx`):**
   - Retain the input photograph's foreground `coverage_matte` (`BiRefNet_lite` or silhouette mask) and de-lighted `sRGB` foreground crop through `execute_route_b_orchestration`.
   - Fit 2D bounding scale & principal-point alignment in `CameraRegistrationSpec` between the input foreground mask and rendered assembly silhouette, and report **both**:
     - `source_photo_silhouette_iou_2d` & `source_photo_mean_delta_e00` (measured directly against the uploaded photograph's foreground mask & de-lighted pixels!)
     - `target_mesh_silhouette_iou_2d` & `target_mesh_mean_delta_e00` (measured against the conditioned 3D target).
   - Move metric, `DINOv2` (`recording actual provider vs fallback`), and `evaluate_post_realization_predicates` computation **after** any `kernel.repair()` call so delivered numbers always describe the **final delivered assembly**.
   - Label the browser split-view button honestly as **`Align to Estimated View`** (with projection mode disclosed) rather than claiming exact photographic pixel registration.

### M4.2 Content-Hashed `.dat` Cache & Geometry Provenance (§6.3)
1. **Update `src/mixer_architect/verification/dual_renderer.py` & `routes_preflight.py`:**
   - Key persistent `.npy` `.dat` mesh caches by `(part_id, sha256(dat_file_bytes)[:12], renderer_schema_v3)` so updating `LDRAW_DIR` automatically invalidates stale cached meshes.
   - Return `geometry_source: "OFFICIAL_LDRAW_DAT" | "PARAMETRIC_BRICK_FALLBACK"` from `extract_assembly_world_triangles` and record `.dat` coverage % in benchmark & artifact metadata.
   - Compute preflight hidden-core-filler savings in `routes_preflight.py` from actual `(interior_volume / total_volume)` geometry ratios and inventory color entropy, labeled clearly as an **Estimate**.

### M4.3 Live macOS `ri_phys_footprint` & Honest Benchmark Runners (§8)
1. **Fix macOS live memory measurement (`runtime/scheduler.py`):**
   - Use `ctypes` `libproc.proc_pid_rusage(os.getpid(), RUSAGE_INFO_V4)` on macOS to report **both** `current_phys_footprint_mb` (`ri_phys_footprint`, live current RAM) and `peak_rss_mb` (`ru_maxrss`), so `MARC-5` measures genuine post-job memory drift rather than a monotonic high-water mark.
2. **Harden `benchmarks/run_marc_suite.py` & `benchmarks/run_ablations.py`:**
   - Make `MARC-2` macro-vs-zero-macro comparison strictly **matched-budget** (`3` realizations / `2` iterations on both arms).
   - Split `MARC-4` reporting into `MARC-4A (30 Synthetic Lit/Shadowed 3D Subjects)` and `MARC-4B (Real Photograph End-to-End Reconstruction Holdout)` so synthetic-mesh metrics are never conflated with raw photograph segmentation/depth recovery.
   - Run the `Deterministic+VQA vs VQA-Only` ablation with **live `Qwen3-VL-8B-4bit` VQA enabled** (recording model SHA; skipping with `"UNQUALIFIED_OFFLINE"` rather than faking VQA when weights are absent).
   - Tighten `all_release_gates_passed` in `run_marc_suite.py` to require the full conjunction: `MARC-1 == 100%`, `MARC-2` thresholds + `3/3` negative motion blocks, `MARC-3` `6/6` certified + `0` overruns + monotone volume, `MARC-4A == 30/30` certified + `0` overruns, `MARC-4B` real-photo pass, and `MARC-5` live-footprint drift `<= 256 MB` + `0` license leaks.
3. **Calibrate `README.md` & Documentation:**
   - Update `README.md` to state exact qualified capabilities, distinguish deterministic templates vs. `Qwen3-VL-8B` MLX Route A and `14×15` 2.5D photo relief vs. full 360° multiview reconstruction, and explicitly list `Phase E0` (upstream `topo_brick` cutover) and `Phase E6` as separate milestones.

### Milestone M4 Exit Gate (`Gate M4`)
- **`tests/remediation/test_m4_photo_metrics_and_benchmark_honesty.py` + Fresh Benchmark Re-Run:**
  1. Perturbing the conditioned mesh while holding the input photo fixed degrades `source_photo_silhouette_iou_2d` (proving independence from target-mesh error sharing), and `repair()` triggers post-repair metric recomputation (`F15`).
  2. Modifying a `.dat` file invalidates its content-hashed `.npy` cache automatically (§6.3).
  3. Allocating and freeing a `256 MB` array on macOS increases and decreases `current_phys_footprint_mb` in `scheduler.py` (§8).
  4. `run_marc_suite.py` and `run_ablations.py` complete cleanly with full provenance manifests, and `README.md` contains zero unqualified claims.

---

## 6. Execution Order & Verification Protocol

1. **Execute strictly in order `M1 -> M2 -> M3 -> M4`:** Do not wire interactive gizmos (`M2`) before `M1`'s copy-on-write submodel unsharing (`F06`), collision-free stamping (`F07`), and fail-closed `/sync` (`F01`) are green.
2. **Isolate native MLX/MPS accelerator tests** in subprocesses (`pytest` subprocess wrapper) so sandboxed environments without Metal access report clean `SKIPPED` / isolated outcomes instead of `SIGABRT` (`exit 134`, §11.1).
3. **Final Release Gate (`v0.4.0`):**
   - `100%` pass across existing `Stages A–G` + `Phases E1–E5` + new `Gates M1–M4` (`pytest`, `vitest`, `tsc --noEmit && vite build`, `ruff`, Playwright Chromium E2E, and out-of-tree `.whl` installation on both `apple-silicon-m4-pro` `arm64` macOS and `linux-x86_64-host` `x86_64` Linux).
