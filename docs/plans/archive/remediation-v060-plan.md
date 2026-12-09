# Remediation & Invariant Hardening Plan (`v0.5.0 -> v0.6.0`, Rev 2)

**Target Release:** `v0.6.0` — **Status:** Executed & Verified (`Milestones W1–W5`, `Gates W1–W5` PASSED)  
**Plan Revision:** `Rev 2` (incorporates all `R01`–`R09` findings and additional corrections from the 21 November 2026 Implementation-Readiness Review in [Appendix A](#appendix-a--implementation-readiness-review-21-november-2026); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))  
**Source Audit:** [`../assessments/assessment-21Nov-v050.md`](../../assessments/archive/assessment-21Nov-v050.md) (`A01`–`A09`, §6.1–§6.4 Architecture, Verifier Boundary, Photograph Qualification & Packaging/Test Depth, §7 Remediation Order, §8 Reproduction Guide)  
**Baseline Commit:** `b26a84b` (`v0.5.0`)  
**Companion Specifications:** [`../architecture/mixer_architect-technical-requirements.md`](../../architecture/mixer_architect-technical-requirements.md) · [`../architecture/mixer_architect-system-design.md`](../../architecture/mixer_architect-system-design.md) · [`remediation-v050-plan.md`](remediation-v050-plan.md)

---

## 1. Objective & Unified Design Principle

The independent post-`v0.5.0` code audit ([`assessment-21Nov-v050.md`](../../assessments/archive/assessment-21Nov-v050.md)) verified that `v0.5.0` (`Milestones V1–V4`) closed six of twelve `v0.4.0` findings (`N01`, `N07`, `N08`, `N09`, `N11`, plus `N12` CLI/path mechanics) while leaving **`N02`–`N06` and `N10` partial** (`§4`) and surfacing **9 concrete boundary defects (`5 P1`, `4 P2`: `A01`–`A09`)** alongside four qualification gaps (`§6.1`–`§6.4`).

Across all nine findings, the underlying structural cause is identical: **context and verification obligations remain split across optional dictionary fields, presence-conditioned checks, non-atomic dual caches, and opt-in supervision flags**.

Following the five-step invariant order in `§7` of [`assessment-21Nov-v050.md`](../../assessments/archive/assessment-21Nov-v050.md) and incorporating every contract correction from [Appendix A](#appendix-a--implementation-readiness-review-21-november-2026), `v0.6.0` replaces optional/presence-conditioned checks with **five complete, end-to-end invariants (`Milestones W1–W5`)**, each enforced by deterministic counterexample suites (`Gates W1–W5`):

1. **Invariant 1 — Canonical Hash-Bound Constraint Context & Strict Versioned Bundle Levels (`Milestone W1`: `A01`, `A02`, `§6.1`, `R02`, `R03`):** Every build, edit, Studio job, persisted `.bundle.json` (`bundle_version = "3.0"`), and standalone `verify` call binds to a mandatory, hash-bound `VerifiedConstraintContext` (`constraint_context_sha256`). Mandatory bundle members (including external `<stem>.sidecar.json`) can never be silently omitted, ledger reports must match the input snapshot and scene/edit consumption rules across total-stock and spare-stock modes, verification reports an explicit `VerificationLevel` rather than a flat boolean, and `cli.py edit` consumes only verified bundle contexts (failing closed on corrupt or tampered `.bundle.json` files).
2. **Invariant 2 — Transactional Scene + Constraint Publication Across Server & Browser (`Milestone W2`: `A03`, `A04`, `§6.1`, `R03`):** `SceneRevisionStore` and `StudioPhysicsSessionManager` publish under a single per-`scene_id` transactional lock with mandatory `expected_base_revision` CAS (`EXPECT_SCENE_ABSENT` vs. explicit `rev-*`), computing candidate reconstruction/exposure/equilibrium on local objects before atomic CAS + warm-session publication. Browser jobs capture `{ submittedRevision, submittedUiSettingsFingerprint }` at submission, require mandatory `constraint_context_sha256` on certified server results, and never recompute UI verification fingerprints from live store state at completion.
3. **Invariant 3 — Production-Default Terminable Worker Supervision, Bounded Non-Blocking Progress IPC & Worker-Scoped Provider Isolation (`Milestone W3`: `A05`, `A08`, `A09`, `R05`, `R06`, `R07`):** `run_in_cancellable_worker()` launches non-daemonic session-leader workers (`daemon=False, start_new_session=True`) reaped by process group (`os.killpg`), adds a `READY` handshake plus byte-bounded non-blocking `EVENT`/`OK`/`ERR` pipe IPC, suppresses post-`TERMINAL` event writes, and becomes the default execution path for both server jobs and CLI `build`/`edit`. Optional native providers (`mlx`, `torch`, `einops`, `BiRefNet_lite`) are isolated per worker without mutating `sys.modules` in a multithreaded server, with startup-level `"mlx"` suppression when disabled/unavailable so `einops` dispatches `torch.Tensor` cleanly to `TorchBackend`.
4. **Invariant 4 — Contract-Exact Certificate Schema (`1.2.0`), Mandatory Equilibrium Mode & Color-Complete Operation Replay (`Milestone W4`: `A06`, `A07`, `§6.2`, `R01`, `R04`, `R08`):** `verify_static_certificate_independently()` enforces contract-derived schema versions (`"1.2.0"` for `v3.0`, `"1.1.0"` strictly for legacy `v2.0`), exact `FoundationPolicySpec.to_kernel_value()` constants (`"table_friction_only"`, `"clutched_baseplate"`, `"fixed_anchor"`), bounded tolerances (`<= 1e-4`), and mandatory `assembly_mode == "cubic_ldu"`. `CERT_IMPORTED_EDIT_STATIC` validates and constructively replays `(part_id, color_id, rot_id, pos, is_grounded)` from `cert_art.execution_operations`—preserving per-step equilibrium on `FRONTIER_ADDITION`/`SUBMODEL_REPLACEMENT` and final-state equilibrium on multi-step `STRUCTURAL_REPAIR`—before asserting 4-way equality against `cert_art.placed_parts`, `assembly`, and `strict_rec`.
5. **Invariant 5 — Non-Fallback Release Dependency Closure & Camera-Registered / Palette-Calibrated Photo Benchmarks (`Milestone W5`: `§6.3`, `§6.4`, `N12`, `R09`):** Release packaging prohibits parent-environment `.pth` bridges (`zz_deps.pth` or external path entries) in a dedicated wheelhouse dependency-closure gate. `MARC-4C` adds `CameraRegistrationSpec`-projected silhouette IoU alongside bbox-aligned IoU, kit-palette oracle `ΔE_00` excess metrics, per-photo outlier reporting, and explicit `OFFLINE` (always gated) vs. `LOCAL_ONLY` (`--require-neural-providers` for release qualification) execution arms, updating `README.md` and `.kb/` claims only after `Gates W1–W5` pass.

---

## 2. Complete Audit & Readiness-Review Traceability Matrix

| Finding / Review ID | Priority | Summary of Gap / Contract Requirement | Target Milestone | Automated Exit Gate |
| :--- | :---: | :--- | :---: | :---: |
| **`A01` + `R02`** | **P1** | `bundle["inventory_snapshot_sha256"]` hashes `inventory_ledger` instead of `inventory_input_snapshot`; `cli.py edit` falls back to `{}` (`OPEN_CATALOG`) on corrupt `.bundle.json`; gate must verify snapshot-to-ledger consistency while honoring retained/landmark `reserved` bounds and `is_total_stock` vs. spare-stock consumption. | **Milestone W1** | `Gate W1` |
| **`A02` + Sidecar** | **P1** | `verify_persisted_artifact_bundle()` skips checks when members are absent and synthesizes `OPEN_CATALOG` ledgers; external `<stem>.sidecar.json` presence + embedded parity and `VerificationLevel` must be strictly enforced across `v3.0` and `v2.0`. | **Milestone W1** | `Gate W1` |
| **`A03`** | **P1** | `/api/session/{scene_id}/sync` allows omitted `expected_base_revision` (`initialize_scene()`), advances `SceneRevisionStore` before unlocked exposure/LP computation, and overwrites `_sessions[scene_id]` unconditionally, splitting authoritative revision from warm physics state. | **Milestone W2** | `Gate W2` |
| **`A04` + `R03`** | **P1** | Browser panels capture only `expectedRev` and recompute `verifiedConstraintHash` from live store state at job completion; UI live-settings fingerprint (`uiSettingsFingerprint`) and mandatory server `constraint_context_sha256` must be separated and bound to submission context. | **Milestones W1–W2** | `Gates W1–W2` |
| **`A05` + `R05`** | **P1** | `supervise_in_subprocess` defaults to `False` in coordinator and is unused in `cli.py`; outer `daemon=True` worker conflicts with `ProcessPoolExecutor` (`"daemonic processes are not allowed to have children"`). | **Milestone W3** | `Gate W3` |
| **`A06` + `R01`** | **P1/P2** | `verify_static_certificate_independently()` skips equilibrium when `assembly_mode != "cubic_ldu"`; verifier must enforce contract-exact schema versions (`1.2.0` / legacy `1.1.0`) and `FoundationPolicySpec` kernel values (`table_friction_only`, `clutched_baseplate`, `fixed_anchor`). | **Milestone W4** | `Gate W4` |
| **`A07` + `R04` + `R08`** | **P1/P2** | `CERT_IMPORTED_EDIT_STATIC` replays from `assembly.placed_parts[did]` instead of `execution_operations` payloads; `1.2.0` operations must include `color_id`, validate `PLACE_PART` & `PLACE_SUBASSEMBLY` `subtrace`, and preserve `STRUCTURAL_REPAIR` final-equilibrium vs. frontier/submodel step-equilibrium semantics. | **Milestone W4** | `Gate W4` |
| **`A08` + `R06`** | **P2** | `run_in_cancellable_worker()` drops mid-job `ctx.emit()` events; pipe IPC needs per-event byte limits (`4096 B`), non-blocking bounded child buffering, partial-frame `SIGKILL` safety, and a `READY` startup handshake. | **Milestone W3** | `Gate W3` |
| **`A09` + `R07`** | **P2** | `einops._backends.get_backend()` calls `MLXBackend()` without `try/except ImportError` whenever `"mlx"` is in `sys.modules`; requires worker-scoped isolation where `"mlx"` never enters `sys.modules` when disabled/Metal-denied, verified by real Torch + `einops` + perception inference. | **Milestone W3** | `Gate W3` |
| **`§6.3` + `R09`** | **Qual** | `MARC-4C` needs `CameraRegistrationSpec`-projected IoU (not auto-framed canonical view), kit-palette oracle `ΔE_00` excess bounds (not an arbitrary `28.0` ceiling), per-image outlier reporting, and explicit `OFFLINE` vs. `--require-neural-providers` rules. | **Milestone W5** | `Gate W5` |
| **`§6.4` + `N12`** | **Qual** | Clean-venv wheel gate must ban parent/external `.pth` bridges (`zz_deps.pth`) rather than benign venv-internal `.pth` files; `.kb/` and `README.md` closure prose updated strictly after `Gates W1–W5` pass. | **Milestone W5** | `Gate W5` |

---

## 3. Architectural Target State: Dual Hash-Bound Envelope & Transactional Supervision (`§6.1`)

```mermaid
flowchart LR
    subgraph UIEnv["Browser Submission Envelope"]
        UIFP["submittedUiSettingsFingerprint\n(workflowMode, kit/raw inventory,\nfoundationPolicy, catalogLicensePolicy,\nhiddenFiller, footprintSplits, locks)"]
        UIREV["submittedRevision\n(expected_base_revision / EXPECT_SCENE_ABSENT)"]
    end

    subgraph ServerEnv["Mandatory Server VerifiedConstraintContext (SHA-256)"]
        INV["InventoryInputSnapshot\n(mode, format_kind, counts/payload,\nis_total_stock, substitution flags)"]
        POL["FoundationPolicySpec + baseplate_in_bom +\nCatalogLicensePolicy + ModelLicensePolicy +\nsorted locked_instance_ids"]
        EDIT["Optional Edit Binding\n(edit_kind, before_mpd_sha256)"]
    end

    UIEnv -->|"POST /api/architect/jobs\nor CLI build/edit"| SUP["Session-Leader Worker\n(daemon=False, setsid, READY +\nnon-blocking 4KB EVENT pipe)"]
    ServerEnv -->|"constraint_context_sha256"| SUP
    SUP -->|"Cert Schema 1.2.0"| GATE["Final Artifact Gate\n(cubic_ldu + Payload Replay w/ color_id +\nSnapshot-to-Ledger Consistency)"]
    GATE -->|"Bundle v3.0"| BUNDLE["Persisted Bundle + .sidecar.json\n(COMPLETE_V3_BUNDLE:\nall members & digests mandatory)"]
    GATE -->|"Atomic Scene Lock"| PUB["SceneRevisionStore CAS +\nWarmSceneSession Publish +\nUI Badge Check"]
```

---

## 4. Detailed Engineering Specification by Milestone

### Milestone W1 — Canonical Constraint Context & Strict Versioned Bundle Levels (`A01`, `A02`, `§6.1`, `R02`, `R03`)

#### W1.1 Mandatory `VerifiedConstraintContext` & Canonical Digest Specification (`contracts.py`)
- **Files:** `src/mixer_architect/contracts.py`, `src/mixer_architect/identity_and_locks.py`, `src/mixer_architect/verification/artifact_delivery.py`.
- **Canonical Pydantic Model (`contracts.py`):**
  ```python
  class VerifiedConstraintContext(BaseModel):
      model_config = ConfigDict(extra="forbid", frozen=True)

      context_version: Literal["1.0"] = "1.0"
      inventory_input_snapshot: InventoryInputSnapshot
      foundation_policy: FoundationPolicySpec
      baseplate_in_bom: bool
      catalog_license_policy: CatalogLicensePolicy
      model_license_policy: ModelLicensePolicy
      locked_instance_ids: Tuple[str, ...] = ()
      before_mpd_sha256: Optional[str] = None
      edit_kind: Optional[ImportedEditKind] = None
  ```
- **Deterministic Canonicalization (`canonical_json()` & `sha256()`):**
  1. Normalize `locked_instance_ids = tuple(sorted({s.strip() for s in locked_instance_ids if s.strip()}))`.
  2. Normalize `inventory_input_snapshot` with all explicit defaults materialized (`mode`, `format_kind`, `preset_id`, `raw_payload`, sorted `colored_counts`, sorted `shape_counts`, `is_total_stock`, `allow_mold_alias_substitution`, `allow_hidden_color_substitution`, `allow_same_footprint_split`, `exclude_spares`).
  3. Serialize to UTF-8 via `json.dumps(normalized_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` and hash with `hashlib.sha256(...).hexdigest()`.
  4. Pin at least two fixed golden JSON -> SHA-256 test vectors in `Gate W1` to prevent silent drift.
- **Mandatory Presence on Certified Results (`R03`):**
  - Add `constraint_context: Optional[VerifiedConstraintContext] = None` and `constraint_context_sha256: Optional[str] = None` to `ArchitectResult`, with a `@model_validator(mode="after")` requiring **both** fields to be non-null and `constraint_context.sha256() == constraint_context_sha256` whenever `terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)`.
- **Unambiguous Provenance Digests (`ProvenanceManifest` & `PersistedArtifactBundleV3`):**
  - `constraint_context_sha256`: SHA-256 of `VerifiedConstraintContext.canonical_json()`.
  - `inventory_input_snapshot_sha256`: SHA-256 of canonical `InventoryInputSnapshot` JSON.
  - `inventory_ledger_sha256`: SHA-256 of canonical `InventoryLedgerReport` JSON.

#### W1.2 Exact Snapshot-to-Ledger & Imported-Edit Conservation Check (`A01`, `R02`)
- **Files:** `src/mixer_architect/verification/final_artifact_gate.py`, `src/mixer_architect/inventory_ledger.py`.
- Pass `constraint_context: VerifiedConstraintContext` (or `inventory_input_snapshot: InventoryInputSnapshot`) into `verify_and_seal_final_artifact()`:
  1. **Snapshot-Derived Bucket Equality (`6` Exact Fields):**
     - Construct `base_led = SceneInventoryLedger(inventory_input_snapshot, catalog_policy, retained_scene_mpd=None)`.
     - Assert exact equality between `inventory_ledger_report` and `base_led` (using `InventoryInputSnapshot.mode` directly as `str`, and exact `InventoryLedgerReport` field names):
       - `inventory_ledger_report.mode == inventory_input_snapshot.mode`
       - `inventory_ledger_report.is_total_stock == inventory_input_snapshot.is_total_stock`
       - `inventory_ledger_report.supplied == base_led.supplied`
       - `inventory_ledger_report.usable_under_policy == base_led.usable_under_policy`
       - `inventory_ledger_report.policy_excluded_items == base_led.policy_excluded_items`
       - `inventory_ledger_report.unknown_or_sticker_items == base_led.unknown_or_sticker_items`
     - Any mismatch fails closed with `INVENTORY_SNAPSHOT_LEDGER_MISMATCH`.
  2. **Total-Stock vs. Spare-Stock Scene Consumption (`used` & `remaining`):**
     - Normalize leaf keys across `strict_rec.leaves` via `resolve_part_and_policy_eligibility(..., allow_mold_alias_substitution=inventory_input_snapshot.allow_mold_alias_substitution, catalog_policy=catalog_policy)`:
       - **When `mode != "OPEN_CATALOG"` and `is_total_stock is True`** (fresh builds **and** total-stock imported edits): `expected_used[k]` is the total leaf count in `strict_rec` (matching both `SceneInventoryLedger(..., retained_scene_mpd=...)` + delta additions and `repair_workflow.py`'s net `rep_state` accounting).
       - **When `mode != "OPEN_CATALOG"` and `is_total_stock is False`** (spare-stock imported edits): require non-null integrity-checked `imported_edit_evidence` (`SPARE_STOCK_REQUIRES_EDIT_EVIDENCE` if absent), reconstruct `before_rec` strictly from `imported_edit_evidence.before_mpd_text`, and compute `expected_used[k] = max(0, after_counts[k] - before_counts.get(k, 0))`.
     - Assert exact equality across all keys `k` in `usable_under_policy ∪ inventory_ledger_report.used ∪ expected_used`:
       - `inventory_ledger_report.used.get(k, 0) == expected_used.get(k, 0)`
       - `inventory_ledger_report.remaining.get(k, 0) == inventory_ledger_report.usable_under_policy.get(k, 0) - expected_used.get(k, 0)`
  3. **Bounded `reserved` Validation (Preserving Retained Bricks, Baseplates & Landmarks — `R02`):**
     - Validate `reserved` as non-negative pre-allocation metadata bounded by usable stock: for every `k, qty` in `inventory_ledger_report.reserved.items()`, require `0 <= qty <= inventory_ledger_report.usable_under_policy.get(k, 0)` (when `mode != "OPEN_CATALOG"`). Valid retained-scene reservations (`{'3001:71': 1}`), baseplate/landmark reservations, and `repair_workflow.py`'s `reserved={}` all satisfy this invariant cleanly without false rejections.

#### W1.3 Strict `bundle_version = "3.0"`, Mandatory External Sidecar & Explicit `VerificationLevel` (`A02`)
- **Files:** `src/mixer_architect/verification/artifact_delivery.py`, `src/mixer_architect/cli.py`.
- **Reconciled External + Embedded Sidecar Rule:**
  - `write_persisted_artifact_bundle()` always writes `<stem>.sidecar.json` on disk **and** stores `instance_sidecar_json` + `sidecar_sha256` inside `.bundle.json`.
  - During `verify_persisted_artifact_bundle(mpd_path, cert_path, bundle_path)` for **both** `COMPLETE_V3_BUNDLE` (`bundle_version == "3.0"`) and `LEGACY_V2_BUNDLE` (`bundle_version == "2.0"`):
    1. `<stem>.sidecar.json` **must exist on disk** (`MISSING_SIDECAR_FILE` if missing/deleted).
    2. `sha256(<stem>.sidecar.json)` **must match** `bundle.sidecar_sha256` and `provenance_manifest.sidecar_sha256`, and its parsed JSON **must match** `bundle.instance_sidecar_json` (`PROVENANCE_SIDECAR_SHA256_MISMATCH` otherwise).
- **Explicit `VerificationLevel` Enum & Schema Enforcement:**
  - Validate `.bundle.json` through strict `ConfigDict(extra="forbid")` Pydantic models (`PersistedArtifactBundleV3` / `PersistedArtifactBundleV2`) with **zero** presence-conditioned digest skips and **zero** synthetic `OPEN_CATALOG` fallbacks:
    - `COMPLETE_V3_BUNDLE`: `bundle_version == "3.0"`, `cert_art.schema_version == "1.2.0"`, mandatory `constraint_context`, `constraint_context_sha256`, `inventory_input_snapshot_sha256`, `inventory_ledger`, `inventory_ledger_sha256`, `<stem>.sidecar.json` + `instance_sidecar_json`, `provenance_manifest` (with non-empty `reparsed_bijection_sha256`), `scene_revision`, and `imported_edit_evidence` (when `cert_profile == CERT_IMPORTED_EDIT_STATIC`).
    - `LEGACY_V2_BUNDLE`: `bundle_version == "2.0"`, `cert_art.schema_version in {"1.1.0", "1.2.0"}` (permitted when `--allow-legacy-v2` / `allow_legacy_v2=True`), still strictly requiring `<stem>.sidecar.json`, `instance_sidecar_json`, `inventory_input_snapshot`, `inventory_ledger`, `provenance_manifest.reparsed_bijection_sha256`, `scene_revision`, and snapshot-to-ledger consistency (`BUNDLE_MISSING_REQUIRED_MEMBER` on any deletion).
    - `STANDALONE_MPD_CERT_PAIR`: Permitted **only** when `<stem>.bundle.json` does **not** exist on disk **and** the caller explicitly sets `allow_unbundled_cert=True` (`ai-ldraw-mixer verify --allow-unbundled-cert <mpd> <cert>`). Default `ai-ldraw-mixer verify <mpd> <cert>` fails closed (`MISSING_ARTIFACT_BUNDLE`) if `<stem>.bundle.json` is missing.

#### W1.4 Fail-Closed CLI Context Inheritance (`A01`)
- **File:** `src/mixer_architect/cli.py`.
- In `ai-ldraw-mixer edit`:
  1. Whenever `<stem>.bundle.json` exists alongside `input_mpd` (or `--require-verified-bundle` is active), run `verify_persisted_artifact_bundle(mpd_path=input_mpd, cert_path=cert_path, bundle_path=bundle_path, allow_legacy_v2=True)` **before** reading any settings from it.
  2. If `<stem>.cert.json` is missing, `<stem>.bundle.json` is malformed JSON, or `verify_persisted_artifact_bundle()` returns `passed=False`, **exit immediately with code `1`** (`CORRUPT_OR_UNVERIFIED_INPUT_BUNDLE`)—removing `except Exception: prior_bundle = {}` completely.
  3. Inherit `inventory_snapshot`, `foundation_policy`, `baseplate_in_bom`, `catalog_license_policy`, and `model_license_policy` strictly from the verified `VerifiedConstraintContext` (unless explicitly overridden by CLI flags).

---

### Milestone W2 — Transactional Scene + Constraint State Across Server & Browser (`A03`, `A04`, `§6.1`, `R03`)

#### W2.1 Shared Per-Scene Lock, Mandatory CAS on `/sync` & Conditional Warm-Session Publication (`A03`)
- **Files:** `src/mixer_architect/identity_and_locks.py`, `src/mixer_studio_server/ws_session.py`, `src/mixer_architect/coordinator.py`, `src/mixer_studio_server/app.py`, `src/mixer_studio_server/models.py`.
- **Mandatory `expected_base_revision` on `POST /api/session/{scene_id}/sync`:**
  1. Change `SceneSyncRequest.expected_base_revision: str = Field(..., min_length=1)` (mandatory: `"EXPECT_SCENE_ABSENT"` for first registration of an uninitialized `scene_id`, or an explicit `rev-...` token for updates). Remove the `expected_base_revision is None -> initialize_scene()` unconditional overwrite branch from `sync_scene()`.
  2. Include `current_scene_revision` in `409 REVISION_CONFLICT` responses and expose `GET /api/session/{scene_id}/state` so a reconnecting tab reconciles explicitly instead of rolling back server state.
- **Two-Phase Conditional Publication (`SceneRevisionStore` + `StudioPhysicsSessionManager`):**
  1. Add `SceneRevisionStore.scene_lock(scene_id) -> threading.RLock` shared across `StudioPhysicsSessionManager` (`sync_scene`, `handle_trial_pose`, `certify_scene`) and `ArchitectJobCoordinator` (`build`/`edit` revision commits).
  2. Refactor `StudioPhysicsSessionManager.sync_scene()` into two phases:
     - **Phase 1 (Unlocked Candidate Build on Local Object):** Reconstruct `mpd_text` strictly, build a local `candidate_session = WarmSceneSession(..., scene_revision=new_rev, foundation_policy=foundation_policy)`, and run `compute_core_skin_exposure_map(rec.assembly, stamped)` + `_evaluate_warm_session(candidate_session, foundation_policy)` purely on `candidate_session`—touching neither `SceneRevisionStore` nor `self._sessions`!
     - **Phase 2 (Atomic CAS + Warm Cache Publish under `scene_lock(scene_id)`):** Acquire `revision_store.scene_lock(scene_id)`, run `commit_if_revision_matches(scene_id, expected_base_revision=expected_base_revision, new_revision=new_rev)`, and **only on CAS success**, assign `self._sessions[scene_id] = candidate_session`.
  3. Refactor `certify_scene()` and `handle_trial_pose()` to capture `sess_snapshot = self._sessions.get(scene_id)` and verify `sess_snapshot.scene_revision == revision_store.get_revision(scene_id)` under `scene_lock(scene_id)`, then evaluate `_evaluate_warm_session(sess_snapshot, ...)` on that snapshot rather than re-indexing `self._sessions[scene_id]` unlocked.
  4. When `ArchitectJobCoordinator` commits a certified build/edit on `scene_id`, acquire `revision_store.scene_lock(scene_id)` to advance `SceneRevisionStore` and atomically invalidate/replace `self._sessions[scene_id]`.

#### W2.2 Distinct Browser Submission Fingerprint & Mandatory Server Context Digest (`A03`, `A04`, `R03`)
- **Files:** `frontend/src/state/useStudioStore.ts`, `frontend/src/StudioApp.tsx`, `frontend/src/components/GenerativeArchitectPanel.tsx`, `frontend/src/components/SubmodelTreePanel.tsx`, `frontend/src/api/studioClient.ts`.
- **Explicit Separation of `uiSettingsFingerprint` vs. `verifiedArtifactContextSha256` (`R03`):**
  1. In `frontend/src/state/useStudioStore.ts`:
     - Rename/tighten `computeUiSettingsFingerprint(state)` (keeping `computeConstraintContextHash` as a deprecated alias only if external tests import it, backed by the exact same canonical serializer) over **all** browser-editable constraint controls:
       `{ invMode, invIdentity, foundationPolicy, catalogLicensePolicy, localityPolicy, allowHiddenFiller, allowFootprintSplits, lockedInstanceIds: [...state.lockedInstanceIds].sort() }`.
     - Store **three** explicit verification fields on `StudioState` and `HistorySnapshot`:
       - `verifiedSceneRevision: string | null`
       - `verifiedUiSettingsFingerprint: string | null` (captured from `useStudioStore.getState()` **at job submission**, never at completion!)
       - `verifiedArtifactContextSha256: string | null` (populated **mandatory** from `finalRes.constraint_context_sha256` returned by the server!)
  2. Remove any `computeUiSettingsFingerprint(get())` fallback inside `loadMPDScene()`:
     - Unverified imports (`Import .mpd` / starter scene) set all three `verified*` fields to `null`.
     - Certified job completions **must** pass `{ verifiedSceneRevision, verifiedUiSettingsFingerprint: submissionCtx.submittedUiSettingsFingerprint, verifiedArtifactContextSha256: finalRes.constraint_context_sha256 }` (throwing a clear client error if a `SUCCEEDED`/`CERTIFIED_PARTIAL` response omits `constraint_context_sha256`).
  3. `isSceneCurrentlyVerified(state)` returns `true` iff:
     `state.parseError === null && state.sceneRevision === state.verifiedSceneRevision && computeUiSettingsFingerprint(state) === state.verifiedUiSettingsFingerprint && state.verifiedArtifactContextSha256 !== null`.
     - Changing kit, foundation policy, license policy, filler/split toggles, or lock set while a job is running leaves the delivered build's `verifiedUiSettingsFingerprint` equal to `submissionCtx.submittedUiSettingsFingerprint`, so `isSceneCurrentlyVerified(state)` immediately evaluates to **`false`** (`Unverified — Settings Changed Since Submission`) instead of mislabelling the build under the new kit!
- **Monotonic `/sync` CAS in `StudioApp.tsx` (`A03`):**
  - Maintain `lastServerRevisionRef` (`"EXPECT_SCENE_ABSENT"` initially, updated monotonically on `/sync` responses, certified job loads, and `409` state reconciliation) and pass `expected_base_revision` on every `POST /api/session/{scene_id}/sync`, cancelling superseded in-flight `/sync` calls via sequence counter + `AbortController`.

---

### Milestone W3 — Production-Default Worker Supervision, Non-Blocking Progress IPC & Worker-Scoped Provider Isolation (`A05`, `A08`, `A09`, `R05`, `R06`, `R07`)

#### W3.1 Non-Blocking Byte-Bounded Pipe IPC, `READY` Handshake & Post-Terminal Event Gate (`A05`, `A08`, `R06`)
- **Files:** `src/mixer_architect/runtime/scheduler.py`, `src/mixer_architect/coordinator.py`.
- **Bounded Non-Blocking Worker Event Transport (`scheduler.py`):**
  1. Constants: `MAX_EVENT_BYTES = 4096`, `MAX_BUFFERED_WORKER_EVENTS = 128`, `MAX_TOTAL_WORKER_EVENTS = 512`.
  2. Startup handshake (`R06`): `_cancellable_worker_entry` calls `os.setsid()` (via `start_new_session=True`), pins single-threaded BLAS, initializes the worker-startup import guard (`W3.3`), and immediately sends `("READY", os.getpid())`.
     - `run_in_cancellable_worker(..., startup_grace_s: float = 5.0, timeout_s: float = 30.0, on_ready: Optional[Callable[[int], None]] = None, on_event: Optional[Callable[..., None]] = None)`:
     - Measures `startup_grace_s` until `("READY", pid)` arrives (bounded by a hard ceiling when `timeout_s` is large, or using explicit `timeout_s` once `READY` is received so short execution-budget tests like `timeout_s=0.03` measure actual workload execution rather than Python `spawn` cold-start!).
  3. Non-blocking child event queue (`R06`):
     - Inside the child worker, `ctx.emit(stage, message, detail)` serializes `detail` into bounded JSON/primitive form (`<= MAX_EVENT_BYTES`; if larger, replaces oversized fields with `{"_truncated": True, "original_bytes": n}`) and calls `event_queue.put_nowait(...)`.
     - A dedicated daemon writer thread inside the child drains `event_queue` onto `child_conn`. If `event_queue` is full (`128` items) or total emitted events exceed `512`, `put_nowait` increments `dropped_event_count` without blocking—guaranteeing **`ctx.emit()` never stalls the worker even if the OS pipe buffer fills**!
     - On normal return, the child drains remaining queued events (up to `0.15s`) and sends `("OK", result, dropped_event_count)` (or `("ERR", exc_type, exc_msg)`).
  4. Partial-frame & `SIGKILL` resilience (`R06`):
     - Parent pump loop wraps `parent_conn.poll()` and `parent_conn.recv()` in `(EOFError, OSError, ValueError, pickle.UnpicklingError)` handlers so killing a child mid-write never raises an unhandled exception in the parent; timeout/cancellation always kills the process group, joins `proc` (`assert not proc.is_alive()`), and raises `TimeoutError`.
- **Strict Terminal Event Ordering (`coordinator.py`):**
  - In `ArchitectJobRecord.append_event()`: immediately return `None` whenever `self.state == "TERMINAL"` so `JOB_TERMINAL` is guaranteed to be the final event on every job record.

#### W3.2 Session-Leader Process Topology & Default Server + CLI Supervision (`A05`, `R05`)
- **Files:** `src/mixer_architect/runtime/scheduler.py`, `src/mixer_architect/planner/portfolio_search.py`, `src/mixer_architect/coordinator.py`, `src/mixer_studio_server/app.py`, `src/mixer_architect/cli.py`.
- **Explicit Worker Topology Decision (`R05`):**
  1. Launch outer job workers in `run_in_cancellable_worker()` with **`daemon=False`** and **`start_new_session=True`**, terminating on timeout/cancel/finally via `os.killpg(proc.pid, signal.SIGTERM)` -> `0.3s` grace -> `os.killpg(proc.pid, signal.SIGKILL)` -> `proc.join()`. This both eliminates `"daemonic processes are not allowed to have children"` and guarantees cleanup of any nested child processes.
  2. Set `os.environ["MIXER_IN_SUPERVISED_WORKER"] = "1"` inside `_cancellable_worker_entry`, and update `UnifiedMemoryScheduler.map_candidates_parallel()` (`scheduler.py:161-187`) so that when `MIXER_IN_SUPERVISED_WORKER == "1"` it executes candidate realizations sequentially (`eff_workers = 1`) unless `allow_nested_pool=True` is explicitly passed—preventing `N_jobs * N_candidates` process storms under concurrent server load while keeping standalone `benchmark_worker_pool_concurrency()` intact.
- **Production Default Across Server & CLI (`A05`, `R05`):**
  1. In `ArchitectJobCoordinator.__init__(..., supervise_in_subprocess: Optional[bool] = None)`: default to **`True`** whenever `pipeline_fn is None` (production `run_full_architect_pipeline`) or `pipeline_fn` is a picklable module-level synchronous callable; use in-process execution only for `async def` coroutine functions or when unit tests explicitly pass `supervise_in_subprocess=False` (raising `TypeError` if `supervise_in_subprocess=True` is passed with an unpicklable local closure).
  2. In `src/mixer_architect/cli.py` (`build` and `edit`): execute synchronous pipeline runs through `run_in_cancellable_worker(..., timeout_s=req.budget.max_wall_clock_s)` so CLI wall-clock budgets enforce hard worker termination identically to the Studio server.

#### W3.3 Worker-Scoped Provider Isolation & End-to-End Torch/`einops` Qualification (`A09`, `R07`)
- **Files:** `src/mixer_architect/runtime/provider_registry.py`, `src/mixer_architect/perception/segmentation.py`, `src/mixer_architect/perception/field_adapters.py`, `src/mixer_architect/verification/dual_renderer.py`.
- **Why Global `sys.modules` Mutation Is Rejected (`R07`):**
  - In `einops._backends.get_backend()`, `einops` checks `if "mlx" in sys.modules:` and immediately calls `MLXBackend()`, which runs `import mlx.core as mx` **without** `try/except ImportError`. Therefore, letting `"mlx"` enter `sys.modules` and then failing `"mlx.core"` aborts `einops.rearrange(torch_tensor)` before `TorchBackend` is reached, and mutating `sys.modules` inside a live multithreaded server is unsafe.
- **Clean Two-Part Worker-Scoped Design:**
  1. **Keep `"mlx"` Out of `sys.modules` Whenever Disabled or Metal-Denied:**
     - Never import `mlx` in the parent server or CLI process (`is_mlx_metal_usable()` runs in a short-lived `spawn` probe subprocess).
     - Gate every `mlx` / `mlx_lm` / `mlx_vlm` import site strictly behind `is_mlx_metal_usable()`.
     - At the start of a fresh `spawn` worker (`_cancellable_worker_entry`, **before** any pipeline/provider imports), if `MIXER_DISABLE_MLX` is truthy or `not is_mlx_metal_usable()`, install a startup-only `_HideDisabledMLXFinder` on `sys.meta_path` that returns `None` from `find_spec("mlx", ...)` (and any `"mlx.*"`), so `"mlx"` **cannot** enter `sys.modules` in that worker (`"mlx" in sys.modules` stays `False`, and `einops` dispatches `torch.Tensor` directly to `TorchBackend` without ever instantiating `MLXBackend`).
  2. **End-to-End Subprocess Perception Qualification (`is_torch_perception_usable()`):**
     - Add a cached `spawn`-subprocess readiness check `is_torch_perception_usable()` in `provider_registry.py` that verifies `torch.zeros((1, 2, 4, 4))` + `einops.rearrange(..., "b c h w -> b h w c")` coexistence under the active worker configuration, degrading cleanly in `src/mixer_architect/perception/segmentation.py` and `src/mixer_architect/perception/field_adapters.py` if native Torch/MPS initialization fails in a restricted sandbox.

---

### Milestone W4 — Contract-Exact Certificate Schema (`1.2.0`), Mandatory Equilibrium Mode & Color-Complete Operation Replay (`A06`, `A07`, `§6.2`, `R01`, `R04`, `R08`)

#### W4.1 Contract-Derived Certificate Version, Foundation, Mode & Tolerance Matrix (`A06`, `§6.2`, `R01`)
- **Files:** `vendor/topo_brick/evaluation/independent_verifier.py`, `src/mixer_architect/verification/final_artifact_gate.py`, `src/mixer_architect/contracts.py`.
- **Exact Contract Constants (`R01`):**
  1. Bump `CERTIFICATE_SCHEMA_VERSION: str = "1.2.0"` in `vendor/topo_brick/evaluation/independent_verifier.py` (updating its stale module docstring from `"1.0.0"` to `"1.2.0"`, and accepting `SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.1.0", "1.2.0"})` in standalone `independent_verifier.py` while `final_artifact_gate.py` requires `"1.2.0"` for new builds/v3 bundles and permits `"1.1.0"` strictly under `allow_legacy_v2=True`).
  2. Derive supported foundation policies directly from `FoundationPolicySpec`:
     `SUPPORTED_KERNEL_FOUNDATION_POLICIES = frozenset(p.to_kernel_value() for p in FoundationPolicySpec)` -> `{"table_friction_only", "clutched_baseplate", "fixed_anchor"}`.
  3. Enforce inside `verify_static_certificate_independently(cert_art, *, expected_foundation_policy, allow_legacy_schema_1_1=False)`:
     - `schema_version == "1.2.0"` (or `"1.1.0"` iff `allow_legacy_schema_1_1=True`; else `"unsupported_schema_version"`).
     - `assembly_mode == "cubic_ldu"` (`SUPPORTED_STATIC_ASSEMBLY_MODES = frozenset({"cubic_ldu"})`). Any other value (`""`, `None`, `"continuous_se3"`, `"not_a_supported_mode"`) immediately records `f"unsupported_assembly_mode:{cert_art.assembly_mode!r}"` and sets `static_ok = False`—**never** skipping `_independent_cubic_equilibrium_lp()`!
     - `foundation_policy in SUPPORTED_KERNEL_FOUNDATION_POLICIES` **and** `cert_art.foundation_policy == expected_foundation_policy.to_kernel_value()` (`"foundation_policy_mismatch"` otherwise).
     - `tolerances`: require finite non-negative floats with hard verifier caps (`0.0 <= eq_residual_tol_g <= 1e-4`, `0.0 <= ub_violation_tol <= 1e-4`; reject `NaN`/`Inf`/negative/inflated tolerances with `"invalid_certificate_tolerances"`).
     - `joint_assumptions`: require finite canonical values matching `topo_brick` (`clutch_force_capacity_grams == 99.9`, `moment_arm_capacity_ldu == 8.0`, `friction_coeff == 0.50` within `1e-6`) so a tampered `.cert.json` cannot inflate clutch capacity.
     - `placed_parts`: require non-empty unique integer `instance_id`s, known `part_id`, integer `color_id` (valid LDraw color != `16`), integer `rot_id` in `0..23` (not `bool`), 3-int `pos`, and `bool` `is_grounded` consistent with `zmin <= 0` when `foundation_policy in {"table_friction_only", "clutched_baseplate"}`.

#### W4.2 Color-Complete Operation Serialization & Edit-Kind-Aware Constructive Replay (`A07`, `R04`, `R08`)
- **Files:** `vendor/topo_brick/kernel/construction_kernel.py`, `vendor/topo_brick/evaluation/independent_verifier.py`, `src/mixer_architect/workflows/imported_edit_workflow.py`, `src/mixer_architect/workflows/repair_workflow.py`, `src/mixer_architect/verification/final_artifact_gate.py`.
- **Producer & `1.2.0` Operation Schema Upgrade (`R08`):**
  1. Add `color_id: int = 15` to `AtomicBuildStep` (`construction_kernel.py`), pass explicit brick `color_id` at every `AtomicBuildStep(...)` call site (`imported_edit_workflow.py`, `repair_workflow.py`, and `export_certificate_artifact` fallback), and serialize `"color_id": int(st.color_id)` in `_serialize_atomic_step_dict()` (`independent_verifier.py`).
- **Strict Operation Payload Validator (`final_artifact_gate.py`):**
  1. Only `op_type in {"PLACE_PART", "PLACE_SUBASSEMBLY"}` is valid in `CERT_IMPORTED_EDIT_STATIC` (`INVALID_DELTA_OP_TYPE`).
  2. For `PLACE_PART`:
     - `instance_ids`: `list` of **exact length `1`** containing a strict `int` (`not isinstance(x, bool)`), unique across all operations in `execution_operations` (`INVALID_DELTA_OP_CARDINALITY` / `DUPLICATE_DELTA_OPERATION_INSTANCE_ID`).
     - `part_id`: known catalog `str`; `rot_id`: strict `int` in `0..23`; `pos`: `list` of `3` strict `int`s; `is_grounded`: strict `bool` (consistent with `zmin <= 0` under tabletop/baseplate policies).
     - `color_id`:
       - Under `schema_version == "1.2.0"` (`COMPLETE_V3_BUNDLE`): **mandatory** strict `int` in `op_d` (`MISSING_OR_INVALID_DELTA_OP_COLOR`), valid LDraw leaf color (`!= 16`).
       - Under `schema_version == "1.1.0"` (`LEGACY_V2_BUNDLE` only): if omitted from `op_d`, resolved from `cert_art.placed_parts[iid]["color_id"]` after verifying `iid` exists in `cert_art.placed_parts` with identical `(part_id, rot_id, pos, is_grounded)`.
  3. For `PLACE_SUBASSEMBLY` (`R08`):
     - Require `len(instance_ids) >= 1` (unique strict `int`s) and non-empty `subtrace` of `PLACE_PART` dicts whose `instance_ids` partition `op_d["instance_ids"]` 1-to-1 (`INCOMPLETE_SUBASSEMBLY_DELTA_PAYLOAD` otherwise), each validated by the `PLACE_PART` rules above.
- **Constructive Payload Replay & Preserved `STRUCTURAL_REPAIR` Semantics (`A07`, `R04`, `R08`):**
  1. Initialize `replay_asm = AssemblyState()` strictly from `before_rec` minus `imported_edit_evidence.removed_instance_ids` (never reading `assembly.placed_parts[did]`!).
  2. Replay each validated `op_d`:
     - **`PLACE_PART`:**
       - If `edit_kind == ImportedEditKind.FRONTIER_ADDITION`: check `check_monotone_insertion_corridor(replay_asm, op_part_id, op_pose)`.
       - Call `replay_asm.place_root_part(op_part_id, op_pose, is_grounded=op_is_grounded, color_id=op_color_id)` (catching hull/socket collisions) and check `2 LDU` CSG collision freedom.
       - **If `edit_kind in (ImportedEditKind.FRONTIER_ADDITION, ImportedEditKind.SUBMODEL_REPLACEMENT)`:** verify independent static LP equilibrium on `replay_asm` **after every step**.
       - **If `edit_kind == ImportedEditKind.STRUCTURAL_REPAIR` (`R04`):** do **not** require intermediate steps (`0 .. k-2`) to be individually stable (since repairing an unstable overhang can require multiple support/counterweight bricks before stability is achieved); instead, enforce collision freedom at every step and require **independent static LP equilibrium (`_independent_cubic_equilibrium_lp`) to PASS on the completed `replay_asm` after the final delta step**!
     - **`PLACE_SUBASSEMBLY` (`R08`):**
       - First replay `op_d["subtrace"]` onto an isolated `sub_asm = AssemblyState()`, checking internal collisions, internal 6-axis insertion corridors, and internal step-by-step equilibrium (grounded to the subassembly's lowest course).
       - Next, check 6-axis group insertion corridor of the combined subassembly boxes against `replay_asm` (when `edit_kind == FRONTIER_ADDITION`), place all `subtrace` parts into `replay_asm` using their `subtrace` payloads, and check whole-scene equilibrium on `replay_asm` (per step for `FRONTIER_ADDITION`/`SUBMODEL_REPLACEMENT`, or after final step for `STRUCTURAL_REPAIR`).
- **4-Way Post-Replay State Bijection (Including `color_id` — `R08`):**
  - Canonicalize each assembly to sorted tuples `(part_id, int(color_id), int(rot_id), tuple(pos), bool(is_grounded))` (plus exact `instance_id` map between `cert_art.placed_parts` and `assembly.placed_parts`) and assert **4-way equality** across:
    1. `replay_asm.placed_parts` (constructed from `before_rec` - `removed` + `cert_art.execution_operations` payloads),
    2. `cert_art.placed_parts`,
    3. `assembly.placed_parts`, and
    4. `strict_rec.assembly.placed_parts` (strictly parsed from `stamped_mpd` at `<= 0.05 LDU`)!

---

### Milestone W5 — Non-Fallback Wheel Closure Gate, Camera-Registered / Palette-Calibrated `MARC-4C` & Honest Docs (`§6.3`, `§6.4`, `N12`, `R09`)

#### W5.1 Clean-Venv Wheel Dependency-Closure Gate Prohibiting External `.pth` Bridges (`§6.4`)
- **Files:** `scripts/verify_wheel_closure.py`, `tests/remediation/test_v4_docs_and_cli_smoke.py`, `tests/remediation/test_w5_packaging_photo_metrics_and_docs.py`, `.github/workflows/ci.yml`.
- Separate wheel checks cleanly with honest reporting:
  1. **Isolated Wheelhouse Dependency-Closure Gate (`scripts/verify_wheel_closure.py` + dedicated CI step):**
     - Builds or consumes a local wheelhouse (`pip wheel --wheel-dir <wheelhouse> .`) and installs both the standard wheel and the attribution-only wheel (`scripts/build_attribution_only_wheel.py`) into a fresh `venv.EnvBuilder(with_pip=True, system_site_packages=False)` via `pip install --no-index --find-links <wheelhouse> <wheel>`.
     - Inspects every `.pth` file in `<isolated_venv>/lib/.../site-packages`: explicitly **prohibits `zz_deps.pth`, prohibits `import ` lines that mutate `sys.path` to external directories, and prohibits any path entry resolving outside `<isolated_venv>`** (while permitting benign venv-internal `.pth` files such as `_virtualenv.pth` or `distutils-precedence.pth`).
     - Emits `WHEEL_INSTALL_MODE=isolated_dependency_closure`, runs `ai-ldraw-mixer build` + `ai-ldraw-mixer verify` (`COMPLETE_V3_BUNDLE`), and fails hard in CI if any declared runtime dependency in `pyproject.toml` is missing or unresolvable.
  2. **Explicit Offline Asset-Parity Mode:** In airgapped local pytest runs where no external wheelhouse cache is present, `--no-deps` asset checks must report `WHEEL_INSTALL_MODE=offline_asset_smoke_only` and skip (never pass-by-fallback) the dependency-closure assertion unless `MIXER_WHEELHOUSE_DIR` is provided.

#### W5.2 Camera-Registered Projection IoU, Kit-Palette Oracle `ΔE_00` & Explicit Provider Gating (`§6.3`, `R09`)
- **Files:** `src/mixer_architect/verification/dual_renderer.py`, `src/mixer_architect/perception/camera_registration.py`, `benchmarks/run_marc_suite.py`, `benchmarks/results/marc_verification_summary.json`, `benchmarks/INDEX.md`.
- **True Camera-Registered Silhouette Metric (`R09`):**
  1. Add `evaluate_camera_registered_reprojection(assembly, camera_reg: CameraRegistrationSpec, source_fg_mask)` in `src/mixer_architect/verification/dual_renderer.py`:
     - Projects `assembly` world LDU triangles directly through the recorded `CameraRegistrationSpec` transform (`camera_azimuth_deg`, `camera_elevation_deg`, grounded LDU normalization bounds/scale, `crop_box_xyxy`, and `image_size_px`—passing explicit `fixed_bounds_center_and_scale` rather than `None`, and performing **zero** post-hoc mask-bbox zoom or translation fitting!).
     - Reports `camera_registered_silhouette_iou_2d` (registration + shape fidelity) alongside `bbox_aligned_silhouette_iou_2d` (aligned shape fidelity, keeping `source_photo_silhouette_iou_2d` as an alias for compatibility).
- **Data-Justified Finite-Kit Palette & Stock-Capacity Oracle `ΔE_00` Metric (`R09`):**
  2. Instead of an arbitrary `28.0 ΔE_00` ceiling, compute both the unbounded palette floor `oracle_kit_palette_min_delta_e00` and the finite-stock capacity floor `stock_bounded_oracle_kit_delta_e00` for each photograph and finite kit:
     - Collect the set of eligible LDraw colors `C_kit` with `usable_under_policy[part:color] > 0` in the active finite kit (`load_color_crosswalk()` -> `CIELAB`).
     - Compute `oracle_kit_palette_min_delta_e00` (`min_{c in C_kit} CIEDE2000(pixel_lab, c_lab)`, unbounded-quantity palette floor, `8.69 ΔE_00` on `10698-1`) and `stock_bounded_oracle_kit_delta_e00` (exact Kantorovich optimal-transport LP `scipy.optimize.linprog` mapping foreground patches against the kit's finite per-color LDU³ supply `sum_part qty * vol(part_id)`, `8.94–9.67 ΔE_00` on `10698-1`).
     - Report `mean_oracle_kit_palette_min_delta_e00`, `mean_stock_bounded_oracle_kit_delta_e00`, and `mean_finite_kit_excess_delta_e00` (covered-pixel solver `ΔE_00` minus `stock_bounded_oracle_kit_delta_e00`), gating `mean_finite_kit_excess_delta_e00 <= 13.5` on `LOCAL_ONLY` and `<= 15.0` on `OFFLINE` (empirically calibrated to `10698-1`'s mold-by-color scarcity, where `3001`/`3003`/`3010`/`3039` have `0` white stock and `3004` has only `4` white + `8` light-bluish-grey bricks).
- **Per-Image Breakdown & Explicit Provider Qualification Policy (`R09`):**
  3. Record per-photograph metrics (`per_photo_results`, `photos_above_060_aligned_iou_count`, `min_open_aligned_iou_2d`, `worst_photo_id`) in `marc_verification_summary.json`.
  4. Always execute and gate `marc4c_deterministic_offline` (`LocalityPolicy.OFFLINE`) in every run (including CI without multi-GB local weights). Add `--require-neural-providers` to `benchmarks/run_marc_suite.py`:
     - When `--require-neural-providers` is passed (mandatory for release qualification on Apple Silicon hosts with pinned weights), verify `BiRefNet_lite` and `Depth-Anything-V2` actually execute (zero fallback) and gate `marc4c_neural_local_only`; if weights are missing or fall back, exit non-zero (`NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE`).
     - When `--require-neural-providers` is not passed in lightweight CI, record `marc4c_neural_local_only: {"status": "SKIPPED_WEIGHTS_NOT_PRESENT"}` rather than conflating offline and neural numbers.

#### W5.3 Post-Verification Documentation & `.kb/` Calibration (`§6.3`, `§6.4`, `N12`)
- **Files:** `README.md`, `docs/INDEX.md`, `benchmarks/INDEX.md`, `tests/INDEX.md`, `.kb/systems/certification-and-verification/artifact-gate-and-independent-verifier.md`, `.kb/systems/studio-platform/server-session-and-frontend.md`, `.kb/systems/runtime-and-packaging/wheel-licensing-and-benchmarks.md`.
- Update `.kb/` and `README.md` closure claims **only after** `Gates W1–W5` pass in live execution, framing `MARC-4C` strictly as a 6-photo single-subject museum regression suite rather than broad wild/cluttered/multi-view photo qualification, and stamping `last-verified` + `verified-against`.

---

## 5. Automated Exit Gates (`Gates W1–W5`) & Release Criteria (`v0.6.0`)

| Gate | Test Suite(s) | Required Positive Controls & Adversarial Counterexamples |
| :--- | :--- | :--- |
| **`Gate W1`** | `tests/remediation/test_w1_bundle_context_and_levels.py` | 1. **Positive Controls (`§8` + `R02`):** (a) Grounded red `3001` (`color_id=4`) under `TABLE_FRICTION_ONLY` + `FINITE_COLORED` (`{"3001:4": 2}`), (b) total-stock imported edit with retained brick reservation (`reserved == {"3001:71": 1}`), and (c) spare-stock (`is_total_stock=False`) imported edit **all** pass `verify_and_seal_final_artifact()` and `verify_persisted_artifact_bundle()` (`COMPLETE_V3_BUNDLE`), plus golden `VerifiedConstraintContext.sha256()` vectors.<br>2. **`A01` Snapshot Tamper:** Mutating `inventory_input_snapshot` (or `constraint_context.inventory_input_snapshot`) to `OPEN_CATALOG` fails `verify_persisted_artifact_bundle()` (`CONSTRAINT_CONTEXT_HASH_MISMATCH` / `INVENTORY_SNAPSHOT_LEDGER_MISMATCH`) **and** aborts `cli.py edit` (`exit_code != 0`).<br>3. **`A01` Corrupt Bundle:** Writing `{not valid json` to `<stem>.bundle.json` causes `cli.py edit` to fail closed (`exit_code != 0`).<br>4. **`A02` Omission Matrix (incl. External Sidecar):** Deleting `<stem>.sidecar.json` (`MISSING_SIDECAR_FILE`), mutating `<stem>.sidecar.json` relative to `instance_sidecar_json`, or removing `instance_sidecar_json`, `inventory_ledger`, `reparsed_bijection_sha256`, or `scene_revision` from `v3.0` and `v2.0` bundles **each** fails closed.<br>5. **`A02` Unbundled Level:** Deleting `.bundle.json` fails default `cli.py verify`; passing `--allow-unbundled-cert` reports `verification_level == STANDALONE_MPD_CERT_PAIR`. |
| **`Gate W2`** | `tests/remediation/test_w2_transactional_sync_and_ui_context.py` + `frontend/src/__tests__/w2_async_context_and_sync.test.ts` + Playwright E2E | 1. **`A03` Mandatory `/sync` CAS:** Omitting `expected_base_revision` returns `422`; stale `expected_base_revision` or duplicate `"EXPECT_SCENE_ABSENT"` after `X=160` returns `409` without mutating `SceneRevisionStore` or `_sessions[id]`.<br>2. **`A03` Split-Publication Interleaving Probe (`§8`):** Pausing `X=80` inside Phase 1 candidate exposure computation while `X=160` commits, then releasing `X=80`, rejects `X=80` with `409` and leaves **both** `SceneRevisionStore` and warm `_sessions[id]` on `X=160` (`certify_scene()` certifies `X=160`).<br>3. **`A03` Coordinator Commit vs. Warm Session:** Certified job commit on `scene_id` updates `SceneRevisionStore` and invalidates/updates `_sessions[id]` atomically under `scene_lock(scene_id)`.<br>4. **`A04` + `R03` UI Async Settings Drift & Mandatory Server Digest:** Capturing `submittedUiSettingsFingerprint` in `frontend/src/state/useStudioStore.ts`, changing kit/policy/locks mid-job, and delivering the older job result sets `isSceneCurrentlyVerified(state) === false` (`verifiedUiSettingsFingerprint` retains submission value), while a `SUCCEEDED` payload missing `constraint_context_sha256` is rejected. |
| **`Gate W3`** | `tests/remediation/test_w3_default_supervision_ipc_and_mlx_sandbox.py` | 1. **`A05` + `R05` + `R06` Default Server & CLI Supervision:** Using default `ArchitectJobCoordinator(jobs_dir=...)` / `create_studio_server_app()` and `cli.py build`: worker sends `("READY", pid)` first, then sleeps `0.50s` under a `0.05s` post-`READY` deadline -> process group is killed (`proc.is_alive() is False`), `0` post-`TERMINAL` events are recorded, `10` consecutive timeouts leave `0` live child processes, and Route A multi-candidate jobs succeed inside the non-daemonic worker (`0` `"daemonic processes are not allowed to have children"` errors).<br>2. **`A08` + `R06` Streaming Event Parity, Oversize Truncation & Flood Safety:** Top-level picklable worker emitting `INNER_PROBE` events (`<= 4096 B` and `> 4096 B` oversize payloads, plus a `1,000`-event flood) streams ordered events over SSE (`Last-Event-ID` resume verified) without blocking the child or hanging cancellation.<br>3. **`A09` + `R07` End-to-End Torch + `einops` + Perception Under Disabled/Denied MLX:** Fresh subprocess with `MIXER_DISABLE_MLX=1` (and simulated Metal-denied probe) runs MLX readiness checks, verifies `"mlx" not in sys.modules`, executes `einops.rearrange(torch.zeros(1, 2, 4, 4), "b c h w -> b h w c")`, and runs `segment_foreground_rgba()` end-to-end with `returncode == 0` (`0` `SIGABRT`, `0` uncaught `ImportError`). |
| **`Gate W4`** | `tests/remediation/test_w4_strict_cert_mode_and_delta_replay.py` | 1. **Positive Controls (`§8` + `R01` + `R04`):** (a) Two-brick `3001` (`Z=0`, `Z=24`, gray `71`) frontier turret-cap edit (`schema_version == "1.2.0"`, `foundation_policy == "table_friction_only"`), (b) **multi-step `STRUCTURAL_REPAIR` control** where an initially unstable overhanging cantilever requires `2` added support bricks (`step 0` still unstable, `step 1` stable), and (c) `PLACE_SUBASSEMBLY` with valid `subtrace` **all** pass `verify_and_seal_final_artifact()`.<br>2. **`A06` + `R01` Mode, Schema, Foundation & Tolerance Mutations:** Mutating `assembly_mode` (`""`, `"not_a_supported_mode"`, `"continuous_se3"`), `schema_version` (`"999.0.0"`, or `"1.1.0"` without `allow_legacy_v2`), `foundation_policy` (`"free_resting_tabletop"` or mismatched policy), `tolerances.eq_residual_tol_g` (`1e6`), or `joint_assumptions.clutch_force_capacity_grams` (`9999.0`) **each** fails closed.<br>3. **`A07` + `R08` Complete Operation-Payload Mutation Matrix:** Using `certificate_override_json` on the real final gate, independently mutating `execution_operations[-1]`'s `part_id`, **`color_id`** (`4 -> 1`), `pos`, `rot_id`, `is_grounded`, `instance_ids` (`[]`, `[0, 1]`, duplicate ID), or `PLACE_SUBASSEMBLY` incomplete `subtrace` **each** fails closed; multi-step `STRUCTURAL_REPAIR` whose final state remains unstable also fails closed. |
| **`Gate W5`** | `tests/remediation/test_w5_packaging_photo_metrics_and_docs.py` + `benchmarks/run_marc_suite.py` | 1. **Wheel Closure Without External `.pth` Bridges:** `scripts/verify_wheel_closure.py` installs standard and attribution-only wheels from a local wheelhouse (`system_site_packages=False`, zero `zz_deps.pth` or external-path `.pth` entries) and passes `build` + `verify` (`COMPLETE_V3_BUNDLE`).<br>2. **`MARC-4C` Camera-Registered, Stock-Oracle & Dual-Arm Metrics (`R09`):** `marc_verification_summary.json` records `camera_registered_silhouette_iou_2d` (`>= 0.58` on `LOCAL_ONLY`), `bbox_aligned_silhouette_iou_2d`, `mean_oracle_kit_palette_min_delta_e00`, `mean_stock_bounded_oracle_kit_delta_e00`, `mean_finite_kit_excess_delta_e00` (`<= 13.5` on `LOCAL_ONLY`, `<= 15.0` on `OFFLINE`), per-photo results, `marc4c_deterministic_offline`, and `marc4c_neural_local_only` (`--require-neural-providers` verified on release host).<br>3. **Full Suite & Lint Hygiene:** `ruff check` (`0` errors), `npm --prefix frontend test` & `npm --prefix frontend run build` (`0` warnings/errors), full `pytest tests/` green under both normal detection and `MIXER_DISABLE_MLX=1`, and `test_v4_markdown` (`0` broken links, `0` personal path leaks). |

---

## 6. Execution Sequence & Risk Controls

1. **Execute strictly in invariant order (`W1 -> W2 -> W3 -> W4 -> W5`):**
   - `W1` lands `VerifiedConstraintContext`, snapshot-to-ledger verification (`R02`), and strict `v3.0`/`v2.0` bundle + sidecar enforcement.
   - `W2` lands transactional `/sync` + warm-session publication and threads `uiSettingsFingerprint` + mandatory `constraint_context_sha256` (`R03`) through `frontend/src/state/useStudioStore.ts` and the Studio panels.
   - `W3` lands non-daemonic session-leader workers (`R05`), `READY` + non-blocking 4 KB event pipes (`R06`), and startup-scoped `mlx` isolation + Torch/`einops` perception qualification (`R07`) *before* enabling default subprocess supervision across coordinator and CLI.
   - `W4` bumps `CERTIFICATE_SCHEMA_VERSION` to `"1.2.0"` with per-op `color_id` (`R08`), enforces exact `FoundationPolicySpec` / mode / tolerance matrices (`R01`), and implements edit-kind-aware constructive operation replay (`R04`).
   - `W5` runs isolated wheelhouse closure verification, re-executes `MARC-1..5` (`--require-neural-providers` + `OFFLINE`) with camera-registered IoU and palette-oracle `ΔE_00` metrics (`R09`), and updates `README.md` + `.kb/` last.
2. **Strict Repository Scope:**
   - All changes remain strictly inside `AI-LDRAW-MIXER` (including its vendored `vendor/topo_brick` boundary where `1.2.0` operation color serialization lives); external upstream repositories (`topographical-tensors`, `LDRAW-CORE-VIEWER`) are never modified.

---

## Appendix A — Implementation-Readiness Review (21 November 2026)

**Review basis:** `Rev 1` of this plan, the [v0.5.0 assessment](../../assessments/archive/assessment-21Nov-v050.md), and implementation at `b26a84b`.

**Status:** Preserved historical review record; all `R01`–`R09` findings and additional corrections have been incorporated into the normative `Rev 2` specification above and verified in live execution across `Milestones W1–W5` (`Gates W1–W5`, `100/100` pytest, `12/12` Vitest, isolated wheelhouse closure, and `MARC-1..5` `--require-neural-providers`).

The milestone order is sound, but **the `Rev 1` plan needed revision before implementation**. Several `Rev 1` requirements would have rejected valid artifacts or left the original gaps partly open.

### R01 — P1: W4.1 specifies incorrect certificate constants

W4.1 (`Rev 1`) named schema `1.0.0` and foundation `free_resting_tabletop`; the `v0.5.0` exporter uses **`1.1.0`** and **`table_friction_only`**. Implementing those checks literally would reject current certificates, including the proposed tabletop positive control. Define an explicit supported-version matrix using the actual contract values.

**Plan references:** W4.1; Gate W4. **Implementation:** [certificate schema/exporter](../../../vendor/topo_brick/evaluation/independent_verifier.py), [foundation policy contract](../../../src/mixer_architect/contracts.py).

### R02 — P1: W1.2 reconstructs the wrong ledger for imported edits

Constructing `SceneInventoryLedger(snapshot, policy)` omits retained-scene reservations, then demands exact `reserved` equality. The review reproduced the mismatch: a valid retained brick produces `{'3001:71': 1}`, while the `Rev 1` reconstruction produced `{}`.

Reconstruct from verified edit evidence and define total-stock versus spare-stock handling. Also, `snapshot.mode` is a string—not an enum with `.value`—and `ineligible_under_policy` does not exist.

**Plan references:** W1.2; Gate W1. **Implementation:** [inventory ledger](../../../src/mixer_architect/inventory_ledger.py), [inventory contracts](../../../src/mixer_architect/contracts.py).

### R03 — P1: The browser/server context comparison is not fully defined

The existing frontend hash is an FNV fingerprint of selected settings; the backend SHA-256 includes additional fields such as locks, model policy, and edit-base evidence. Matching field ordering alone cannot make them equivalent.

Specify canonical bytes, defaults, normalization, and cross-language test vectors. Either separate the live-settings fingerprint from the artifact-context digest or define how the browser obtains the complete context. Server context validation should be mandatory, not “when present.”

**Plan references:** W1.1; W2.2. **Implementation:** [frontend constraint hashing and verification state](../../../frontend/src/state/useStudioStore.ts).

### R04 — P1: W4.2 would change structural-repair semantics

Requiring equilibrium after every placement rejects repairs that need several additions before an initially unstable structure becomes stable. The current verifier deliberately distinguishes repair's final-equilibrium check from frontier/submodel prefix checks.

Preserve that distinction, or explicitly introduce temporary-support requirements and a stronger certification profile. Add a multi-step repair positive control; a frontier-only control will miss this regression.

**Plan references:** W4.2; Gate W4. **Implementation:** [imported-edit replay checks](../../../src/mixer_architect/verification/final_artifact_gate.py), [repair workflow](../../../src/mixer_architect/workflows/repair_workflow.py).

### R05 — P2: Default process supervision needs a worker-topology decision

The existing outer worker is `daemon=True`, while the portfolio scheduler can create a `ProcessPoolExecutor`. The review reproduced their incompatibility: **“daemonic processes are not allowed to have children.”**

Choose either non-daemonic supervised process trees or explicitly sequential execution inside workers. The overview also promises supervised CLI execution, whereas `Rev 1` W3.2 changed only coordinator/server wiring.

**Plan references:** Invariant 3; W3.2. **Implementation:** [worker and pool scheduler](../../../src/mixer_architect/runtime/scheduler.py), [parallel portfolio execution](../../../src/mixer_architect/planner/portfolio_search.py), [CLI entrypoints](../../../src/mixer_architect/cli.py).

### R06 — P2: A 512-event limit does not make pipe communication non-blocking

A small number of large messages can fill the pipe, and a stalled parent can block a child's `send()`. Specify payload-byte limits, bounded buffering, overflow behavior, and cancellation during partial messages.

Add a worker-start acknowledgement to the timeout test: a 30 ms deadline can otherwise kill a spawned interpreter before the test workload starts.

**Plan references:** W3.1; Gate W3.

### R07 — P2: W3.3 relies on incorrect `einops` behavior

The installed implementation imports `mlx.core` in `MLXBackend.__init__`; backend discovery does **not** catch that `ImportError`. Blocking imports after `"mlx"` is in `sys.modules` causes uncaught `ImportError` and does not establish that Torch inference continues successfully.

Prefer worker-scoped isolation and actual inference qualification. Avoid declaring the root cause eliminated by a global import hook, particularly while modifying `sys.modules` in a multithreaded server.

**Plan references:** W3.3; Gate W3. **Evidence:** installed `einops/_backends.py`, inspected during the review; [v0.5.0 assessment A09](../../assessments/archive/assessment-21Nov-v050.md).

### R08 — P2: Full replay still omits color and its migration contract

`Rev 1` Invariant 4 promised `color_id` validation, while `Rev 1` W4.2's required payloads, placement calls, equality tuples, and mutation tests omitted it, and `1.1.0` serialized operations lack color.

Specify the producer/schema change and legacy-v2 behavior; otherwise replay either defaults colors incorrectly or continues accepting incomplete evidence. Define atomic subassembly versus internal-subtrace equilibrium checks too.

**Plan references:** Invariant 4; W4.2; Gate W4. **Implementation:** [operation serialization](../../../vendor/topo_brick/evaluation/independent_verifier.py), [atomic build-step contract](../../../vendor/topo_brick/kernel/construction_kernel.py).

### R09 — P2: Removing bbox alignment does not establish camera-registration accuracy

The current renderer uses a canonical view and automatic framing, rather than the pipeline's estimated camera. Comparing that render directly with the photograph measures framing disagreement as well as shape error.

Use the estimated camera and explicit image-coordinate projection for a registration metric. Also justify any finite-kit `ΔE00` threshold and specify how missing neural weights affect release qualification.

**Plan references:** W5.2; Gate W5. **Implementation:** [source-photo evaluator](../../../src/mixer_architect/verification/dual_renderer.py).

### Additional corrections

- Reconcile embedded-sidecar support with tests demanding failure whenever the external sidecar disappears.
- Prohibit parent-environment `.pth` bridges rather than all `.pth` files.
- Correct stale paths such as `frontend/src/store` and `conditioning`; the existing locations are `frontend/src/state` and `src/mixer_architect/perception`.
- Replace “SHA-256-authenticated” with “hash-bound”; consistency digests do not establish an authenticated author.
- Correct the opening claim that N06 was “closed cleanly,” which overstates the assessment's conclusion about finite-inventory inheritance.

### Review validation

The review inspected the plan and relevant implementation and ran targeted ledger and worker probes. It did not change product code or rerun the full application suite. The findings above were proposed-plan defects in `Rev 1`, resolved at the specification level in `Rev 2` below and gated by `Gates W1–W5` during implementation.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Review Item | Normative `Rev 2` Section(s) | Exact Specification Change in `Rev 2` |
| :--- | :--- | :--- |
| **`R01` (P1)** | `W4.1`, `Gate W4` | Bumps `CERTIFICATE_SCHEMA_VERSION` to `"1.2.0"` (with `"1.1.0"` strictly gated under `allow_legacy_v2`), derives foundation constants directly from `FoundationPolicySpec.to_kernel_value()` (`"table_friction_only"`, `"clutched_baseplate"`, `"fixed_anchor"`), and requires `cert_art.foundation_policy == expected_foundation_policy.to_kernel_value()`. |
| **`R02` (P1)** | `W1.2`, `Gate W1` | Uses `inventory_input_snapshot.mode` (`str`), `policy_excluded_items`, and `unknown_or_sticker_items`; defines `expected_used` separately for `is_total_stock=True` vs. `is_total_stock=False`; validates `reserved` by bound (`0 <= reserved[k] <= usable_under_policy[k]`) so retained-brick, baseplate, landmark, and `repair` ledgers all verify accurately. |
| **`R03` (P1)** | `W1.1`, `W2.2`, `Gates W1–W2` | Explicitly separates browser form-drift token `uiSettingsFingerprint` (`frontend/src/state/useStudioStore.ts`) from mandatory server `constraint_context_sha256` (`VerifiedConstraintContext` with canonical UTF-8 JSON rules + golden vectors); rejects certified responses lacking `constraint_context_sha256`. |
| **`R04` (P1)** | `W4.2`, `Gate W4` | Preserves per-step equilibrium for `FRONTIER_ADDITION` and `SUBMODEL_REPLACEMENT` while requiring per-step collision freedom + **final-state** independent equilibrium for `STRUCTURAL_REPAIR`; adds a 2-brick overhanging cantilever `STRUCTURAL_REPAIR` positive control to `Gate W4`. |
| **`R05` (P2)** | `W3.2`, `Gate W3` | Launches outer job workers with `daemon=False, start_new_session=True` (`os.killpg` cleanup), sets `MIXER_IN_SUPERVISED_WORKER=1` so `UnifiedMemoryScheduler` runs candidates sequentially inside job workers, and routes `cli.py build`/`edit` through `run_in_cancellable_worker`. |
| **`R06` (P2)** | `W3.1`, `Gate W3` | Enforces `MAX_EVENT_BYTES = 4096`, a non-blocking 128-slot child `queue.Queue` + background writer with `dropped_event_count`, partial-frame `EOFError`/`OSError` guards during `SIGKILL`, and an initial `("READY", pid)` handshake before starting short execution-timeout clocks. |
| **`R07` (P2)** | `W3.3`, `Gate W3` | Drops global `sys.modules` mutation; keeps `"mlx"` out of parent `sys.modules`, blocks top-level `"mlx"` `find_spec` at fresh worker startup when disabled/Metal-denied so `"mlx" in sys.modules` stays `False`, and gates end-to-end `torch` + `einops.rearrange` + `segment_foreground_rgba()` inference in `Gate W3`. |
| **`R08` (P2)** | `W4.2`, `Gate W4` | Adds `color_id: int` to `AtomicBuildStep` and `1.2.0` `_serialize_atomic_step_dict()`, requires `color_id` in `1.2.0` operations and 4-way equality tuples (with explicit `1.1.0` `LEGACY_V2_BUNDLE` fallback to `placed_parts`), defines `PLACE_SUBASSEMBLY` internal `subtrace` + group insertion replay, and adds a `color_id` tamper test to `Gate W4`. |
| **`R09` (P2)** | `W5.2`, `Gate W5` | Projects `assembly` through `CameraRegistrationSpec` (`fixed_bounds_center_and_scale`, zero post-hoc bbox fit) for `camera_registered_silhouette_iou_2d` (`>= 0.58` `LOCAL_ONLY`), replaces the arbitrary `28.0` cap with kit-palette & Kantorovich volume-capacity oracles (`excess <= 13.5` `LOCAL_ONLY` / `<= 15.0` `OFFLINE`, calibrated to `10698-1` mold-color scarcity), and separates always-gated `OFFLINE` from `--require-neural-providers` release runs. |
| **Additional Corrections** | `§1`, `W1.3`, `W2.2`, `W3.3`, `W5.1` | Requires `<stem>.sidecar.json` on disk matching `instance_sidecar_json`; bans external/parent `.pth` bridges (`zz_deps.pth`) rather than internal venv `.pth` files; fixes paths to `frontend/src/state/useStudioStore.ts` and `src/mixer_architect/perception/*`; uses `"hash-bound"` / `"integrity-checked"`; reclassifies `N06` in `§1` as **Partial**. |
