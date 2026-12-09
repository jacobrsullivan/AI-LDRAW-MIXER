# AI-LDRAW-MIXER v0.5.0 assessment — 21 November 2026

**Reviewed commit:** `b26a84bac80b416f4d65d4bfb868c1f50e7757c6` (`main`, package version `0.5.0`). GitHub `main` matched the local checkout when checked for this review. The working tree was clean before assessment work. The implementation immediately preceding this documentation commit is `fea5ed0`.

**Scope:** current implementation, the v0.4.0 assessment and v0.5.0 remediation claims, Python orchestration and certification, persisted bundles and CLI inheritance, browser state, live scene transactions, server operation, packaging, tests, and photograph qualification. This is a new assessment; the [v0.4.0 assessment](assessment-21Nov-v040.md) remains the historical record.

## 1. Judgment

**v0.5.0 makes substantial improvements, but it does not yet justify closing all twelve previous findings or describing scene and constraint handling as one unified transaction.** Strict geometry import, explicit imported-edit evidence, exact ledger-to-scene checks, browser authentication, and workflow separation are valuable changes. The normal generated-artifact path has considerably more protection than in v0.4.0.

The principal remaining risk is inconsistency between individually plausible checks. The verifier validates a ledger while ignoring the input snapshot that the next edit inherits. The browser checks a geometry revision while assigning the arriving result the current, potentially different, constraint hash. The server commits its authoritative revision separately from publishing its warm physics state. Worker termination is implemented but disabled by default.

This review identified nine findings: five P1 correctness/operational issues and four P2 verification, observability, and runtime-qualification issues. A01–A08 have targeted reproductions; A09 was observed in the full test run and depends on the cached-provider/import environment. Several are extensions of the earlier findings rather than unrelated new defects. Passing the existing test suite in another environment would not invalidate these reproductions: the added release gates generally exercise the intended branches, while these probes change the timing, omit required material, or alter fields that the gates do not inspect.

My release recommendation is to retain v0.5.0 as a development release and resolve A01–A05 before presenting the saved-artifact lifecycle, interactive verification badge, or execution limits as dependable guarantees. A06–A09 should be part of the same hardening work because they affect verification evidence, observability, and supported runtime behavior. This assessment does not establish that ordinary generated models are physically unstable; it identifies specific failures in the surrounding evidence and state contracts.

## 2. Evidence and limits

The review traced the relevant call paths and ran the repository checks plus separate adversarial probes. The host was macOS 26.7.2, arm64, Python 3.12.13, Node.js 24.18.0, and npm 11.16.0. BLAS/OpenMP thread counts were pinned to one for Python execution.

The checkout contains approximately 17,090 lines in 50 first-party Python files, 53,530 lines in 42 vendored `topo_brick` Python files, and 8,769 lines in 36 frontend TypeScript/TSX files, including frontend tests. These counts describe scope, not complete line-by-line coverage. The vendored kernel is the dependency actually used here; conclusions from a separate upstream checkout must not automatically be transferred to this snapshot.

| Validation | Result in this review |
| --- | --- |
| Ruff on `src`, `tests`, `benchmarks`, `scripts` | Passed |
| Existing frontend suite | 10 tests passed across 4 files |
| TypeScript check and production Vite build | Passed; existing large-chunk warning remains |
| Documentation links, knowledge-base structure, and path-hygiene gate | Passed after adding this assessment and its index entry |
| Full suite with `MIXER_DISABLE_MLX=1`, sandboxed | Incomplete: 35 passes and 1 MLX skip before native abort, exit 134, in cached BiRefNet/`einops` → MLX initialization (A09) |
| Same full suite with normal MLX detection, sandboxed | Incomplete: same 35 passes, 1 skip, and native abort at the same test; not a complete-suite pass |
| Browser journeys, authenticated Studio, and wheel/server round-trip with localhost access | 4 passed in 106.20 seconds |
| Backend/remediation follow-up with Metal and localhost access | 36 passed, 2 deselected in 452.05 seconds; the 2 deselected cases passed in the separate localhost run |
| Affected photo test alone, MLX-disabled sandbox | Passed in 7.38 seconds; demonstrates the full-run failure is state/order dependent |
| Extra frontend delayed-result probe | Reproduced A04 using the real Zustand store |
| Extra artifact and imported-edit probes | Reproduced A01, A02, A06, A07 using real gates and generated certificates |
| Extra scene synchronization probes | Reproduced both A03 cases using the real reconstructor and revision store |
| Extra worker probes | Reproduced A05 and A08 with bounded synthetic workers |
| Full standalone MARC benchmark/ablation rerun | Not performed; committed results and implementation inspected |

The extra tests were temporary review probes, not changes to product code. The concurrency probe inserted a barrier at exposure-map computation solely to make an otherwise valid thread interleaving deterministic. It did not replace reconstruction, CAS, scene storage, or certification. Worker probes used short, controlled callables rather than leaving a real kernel job hung. The frontend probe exercised store behavior and matched the real panel's call sequence; it was not a second full browser journey.

The bundle digests are consistency checks, not signatures establishing a trusted author. A01 and A02 do not assume that an attacker is unable to rewrite hashes: they demonstrate acceptance of changed or missing material even when the existing hashes are left untouched.

Both sandboxed full runs skipped the direct MLX end-to-end test. The aborting stacks did enter the cached BiRefNet model, but that does not qualify the separate Qwen/MLX path. Normal provider detection can select a fallback. The checked-in benchmark report is historical evidence for its recorded provider configuration, not a fresh performance measurement from this review. No physical build or material-strength experiment was performed.

Across the completed portions and follow-up runs, **73 distinct tests passed and the direct MLX test was skipped**, covering all 74 collected tests. Two early Route B tests overlap between the initial and follow-up runs, so the pass counts should not simply be added. This is segmented coverage, not a successful uninterrupted full-suite run. Some runs overlapped; their timings are diagnostic execution records, not controlled performance measurements. Final relative-link checks and `git diff --check` passed.

## 3. What improved

### 3.1 The export boundary is substantially stronger

The [final gate](../../../src/mixer_architect/verification/final_artifact_gate.py) now starts from the same [strict reconstructor](../../../src/mixer_architect/scene_reconstructor.py) used for imported scenes. Off-grid positions, non-cubic rotations, unsupported inline geometry, unknown parts, collisions, and catalog-shadowing submodels have explicit rejection paths. The frontend parser now has corresponding negative tests. This directly addresses the earlier disagreement between import and export validation.

Imported edits now carry `ImportedEditEvidence`: the before-document, its digest, retained/removed/added identity partitions, edit kind, and delta groups. The gate checks retained world poses and runs an independent static path. The inventory comparison now checks actual normalized scene consumption rather than accepting conservation arithmetic alone. The artifact delivery helper refuses successful artifact delivery when the gate fails.

These changes are meaningful defenses. A06 and A07 describe narrower remaining problems inside the new imported-edit verifier; they do not erase the benefit of the new schema, catalog, partition, and inventory checks.

### 3.2 Several lifecycle fixes are real

`EXPECT_SCENE_ABSENT` closes the earlier first-build CAS hole. Empty-scene synchronization advances the authoritative revision. Gizmo trial validation uses a non-mutating endpoint. Kit and policy changes invalidate an existing verified badge, and undo checks the current constraint context. CLI edits now inherit finite inventory from a valid prior bundle, and spare-bin edit evidence can accompany standalone verification.

The remaining defects arise when those improvements are combined with asynchronous work or incomplete persisted metadata. In particular, invalidating an existing badge does not prevent a later result from creating a new incorrect badge.

### 3.3 Authentication and operational hygiene improved

HTTP and WebSocket origin checks now share [parsed hostname validation](../../../src/mixer_studio_server/security.py). The previous lookalike-host prefix acceptance is addressed. The browser has a token exchange and `HttpOnly; SameSite=Strict` cookie flow, with centralized transport for HTTP, SSE, WebSocket, and LDraw asset requests. This is a substantial usability improvement over requiring authentication that the shipped UI could not supply.

The coordinator adds active async deadlines, terminal-time retention eviction, task reaping, and a cancellable process worker helper. Upload recovery and streamed body counting also have tests. The process helper is useful infrastructure, but A05 establishes that ordinary server jobs still use the non-terminable thread branch.

### 3.4 Separation and documentation are better

The former large orchestration module is now a small dispatch facade with separate Route A, Route B, imported-edit, repair, and common workflow modules. This makes the control flow easier to inspect and reduces the risk of editing unrelated workflows together. The main remaining concentration is the roughly 765-line imported-edit workflow and the complex final gate.

The release adds CI, executable documentation checks, UI bundle parity checks, an attribution-only wheel transformation, and a distinct real-photograph benchmark. These provide useful coverage. Their qualifications are discussed below; their existence alone does not establish the stronger closure claims in the [v0.5.0 investigation](../../../.kb/investigations/2026-11-21-v050-seam-unification.md).

## 4. Prioritized findings

P1 means the issue can defeat an advertised state, constraint, or resource boundary in a supported workflow. P2 means a material evidence or operational weakness with a narrower demonstrated impact. None of these labels implies a demonstrated remote compromise.

| ID | Priority | Finding | Evidence |
| --- | --- | --- | --- |
| A01 | P1 | Next-edit inventory context is persisted but not verified | Real finite bundle mutation and inheritance probe |
| A02 | P1 | Required sidecar and ledger material can disappear while bundle verification passes | Real bundle deletion probe |
| A03 | P1 | Live sync can roll back revisions and publish stale warm physics state | Two deterministic reproductions |
| A04 | P1 | A result arriving after a kit change is labelled verified under the new kit | Real frontend store reproduction and panel source |
| A05 | P1 | Default job deadlines leave synchronous workers running | Bounded worker reproduction and default wiring |
| A06 | P2 | Unsupported certificate assembly modes skip independent equilibrium | Floating-brick helper probe and full imported-edit gate probe |
| A07 | P2 | Imported delta replay ignores operation part, pose, and grounding fields | Full imported-edit gate mutation |
| A08 | P2 | Enabling process supervision drops all pipeline progress events | Thread/process comparison |
| A09 | P2 | The documented MLX-disabled sandbox path can still abort through a vision dependency | Full-suite native abort; isolated test passes |

### A01 — Persisted next-edit inventory is outside the verified context

**Locations:** [artifact_delivery.py](../../../src/mixer_architect/verification/artifact_delivery.py), bundle writer around lines 136–191 and verifier from line 198; [cli.py](../../../src/mixer_architect/cli.py), `_restore_inventory_from_prior_bundle()` around lines 143–169 and edit loading around lines 422–472.

The bundle stores both `inventory_input_snapshot` and `inventory_ledger`. Its field named `inventory_snapshot_sha256` actually hashes the ledger report. Neither that digest nor the provenance manifest binds `inventory_input_snapshot`, even though the CLI preferentially restores its constraints from that snapshot.

**Reproduction:** build a valid one-brick core artifact with finite stock `{"3001:4": 2}`, usage one, remaining one. Verify it successfully. Change only:

```json
"inventory_input_snapshot": {"mode": "OPEN_CATALOG"}
```

Leave every stored digest, MPD, certificate, ledger, and provenance field unchanged. `verify_persisted_artifact_bundle()` still returns `passed: true` with no reasons. `_restore_inventory_from_prior_bundle()` then returns `OPEN_CATALOG`.

This establishes a disagreement between what “verified bundle” suggests and the constraints the next edit will use. The probe did not need to recompute any digest. It does not establish that the original one-brick certificate exceeds its finite bounds; it establishes that the same verified bundle silently supplies a different constraint regime to the next operation.

The CLI also catches errors reading the prior bundle and substitutes an empty dictionary. With no explicit inventory option, that eventually means open catalog. A corrupt file should not be indistinguishable from an intentional unbounded inventory selection.

**Required change:** define a versioned constraint-context record and bind its canonical serialization into the bundle. Include the inventory input semantics, policy choices, and inherited locks. Verify consistency between that record and the ledger used for certification. Distinguish “plain MPD without an attached bundle” from “attached bundle exists but is malformed or inconsistent.” Do not silently convert the latter into open catalog.

**Regression:** mutate only the input snapshot's mode, counts, preset, and `is_total_stock`; each conflicting change must fail verification or require an explicit new operation under changed constraints. Add a corrupt-prior-bundle CLI test.

### A02 — Missing hashed members disable checks instead of failing

**Location:** [artifact_delivery.py](../../../src/mixer_architect/verification/artifact_delivery.py), optional sidecar loading around lines 239–257, ledger fallback around lines 276–285, and conditional checks around lines 294–382.

Several digest checks require both a claimed digest and an available object. If the object disappears, the comparison is skipped. Missing ledger data becomes an open-catalog ledger. The sidecar and scene revision comparisons similarly stop when no sidecar object can be loaded. The provenance block repeats these conditional patterns.

**Reproduction:** starting from the valid finite bundle above:

1. Delete its `.sidecar.json` file.
2. Remove `instance_sidecar_json` and `inventory_ledger` from the bundle.
3. Leave the bundle's sidecar/inventory hashes, scene revision, and provenance manifest untouched.
4. Run standalone bundle verification.

Result: `passed: true`, no reasons. The verifier does not report that the digest-bearing bundle lost the objects those digests identify.

The certificate still carries finite inventory bounds in this example, so this is not a demonstrated over-stock assembly. It is a demonstrated loss of the five-bucket ledger, identity sidecar, and associated consistency checks while retaining an unqualified successful bundle result.

**Required change:** validate bundle version and required fields before checking values. A present digest must require its object. A version-2 bundle claiming finite certification must require its ledger and context. If a reduced MPD-plus-certificate compatibility mode is needed, give it an explicit verification level and state which claims it cannot establish; do not silently downgrade a complete-bundle request.

**Regression:** delete each required object and each required digest independently. Include missing physical sidecar with and without an embedded replacement, null values, missing provenance, and missing finite ledger. Preserve a separate positive test for any deliberately supported legacy format.

### A03 — Live scene sync still has two mutation authorities

**Locations:** [ws_session.py](../../../src/mixer_studio_server/ws_session.py), `sync_scene()` around lines 209–285 and HTTP route around line 583; [identity_and_locks.py](../../../src/mixer_architect/identity_and_locks.py), `initialize_scene()` around line 433; [StudioApp.tsx](../../../frontend/src/StudioApp.tsx), sync effect around lines 146–194.

There are two independently reproduced problems.

**Unconditional overwrite:** `expected_base_revision` is optional. If it is absent, sync calls `initialize_scene()`, which unconditionally replaces an existing authoritative record. The real browser sync effect omits the expected revision. Ignoring a stale HTTP response in React does not undo the mutation already performed by the server.

A one-brick scene at X=0 was synced, then moved to X=80 with a valid CAS. Re-sending the old X=0 document without an expected revision succeeded and restored the old authoritative revision. The revisions were distinct:

```text
initial:  rev-6971d16cd1ba93fefb6c7f4c
newer:    rev-d489209c0dde7a7eeebc041a
late old: rev-6971d16cd1ba93fefb6c7f4c
```

This call sequence represents a delayed old sync reaching the server after a newer one. The client-side response guard cannot protect it.

**Split publication even with CAS:** authoritative revision advancement occurs before exposure calculation and before `_sessions[scene_id]` is replaced. The synchronous HTTP endpoint runs these calls without the per-scene async lock used by WebSocket operations.

The deterministic thread probe paused sync A after its successful CAS and before publishing the warm session. Sync B used A's authoritative revision, successfully committed X=160, and published its warm session. A then resumed and published X=80. Both CAS operations were valid, but the final state was:

```text
authoritative: rev-b05aabdaf2d862aa44c1e10f  # B
warm physics:  rev-d489209c0dde7a7eeebc041a  # A
```

Consequently, subsequent snapping or certification can inspect geometry that disagrees with the authoritative job revision. `certify_scene()` also obtains the session by ID, so concurrent publication can make a sync response combine its local revision with another session's physics summary.

**Required change:** make creation explicit and require a revision for all updates. Carry the browser's expected revision. Publish authoritative and warm state through one transaction, or attach a revision to computed warm state and conditionally publish it only if that revision remains current. Use a locking protocol shared by HTTP, WebSocket, and coordinator commits. Avoid retaining locks through unnecessarily expensive computation: compute a candidate first, then perform a short conditional publication.

**Regression:** test reordered requests through the HTTP path, not only the store primitive; interleave two valid CAS syncs; interleave sync with a successful build commit; verify that returned metrics, warm state, and authoritative state identify the same document.

### A04 — Delayed results acquire the wrong constraint hash

**Locations:** [useStudioStore.ts](../../../frontend/src/state/useStudioStore.ts), `loadMPDScene()` lines 458–488; [GenerativeArchitectPanel.tsx](../../../frontend/src/panels/GenerativeArchitectPanel.tsx), request capture around line 167 and result application around line 235; [SubmodelTreePanel.tsx](../../../frontend/src/panels/SubmodelTreePanel.tsx), equivalent result application.

The new invalidation setters correctly clear an existing verification badge. However, job submission captures only the expected geometry revision for later result application. On arrival, `loadMPDScene()` assigns `verifiedConstraintHash` using the current store state, not the request's verified context. Kit and policy controls remain usable during a job.

**Reproduction:** load a one-brick scene under `10698-nested-400`, capture its geometry revision and constraint hash, switch the active kit to `adversarial-monochrome`, then apply an old-kit result using the panel's options and the unchanged expected geometry revision.

```json
{
  "applied": true,
  "requestedHash": "ctx-4f156a46",
  "currentHash": "ctx-ddc761ed",
  "verified": true,
  "assignedHash": "ctx-ddc761ed"
}
```

The guard accepts the result because the geometry revision is unchanged. The result is then described as verified under a context it never evaluated. A kit-only change makes the reproduction independent of any foundation-policy sync response.

**Required change:** capture both geometry revision and constraint context at submission. Return or retain that immutable context with the result. Compare it at application time and preserve it as the result's verification identity. Reject the stale result or display it as a result for the previous settings; never recompute its verification identity from whatever settings happen to be current.

**Regression:** for both generation and submodel editing, delay completion, change inventory/policy, and deliver the result. Also test a setting change followed by undo, and a local-to-server geometry revision transition while a job is pending.

### A05 — Default timeout completes the job record but not the worker

**Locations:** [coordinator.py](../../../src/mixer_architect/coordinator.py), constructor line 222, execution branches around lines 542–554, timeout handling and finalization; [scheduler.py](../../../src/mixer_architect/runtime/scheduler.py), `run_in_cancellable_worker()` around line 237; [app.py](../../../src/mixer_studio_server/app.py), default API/coordinator construction.

`supervise_in_subprocess` defaults to `False`. The ordinary server construction does not enable it, and no production caller found in `src` opts in. Synchronous pipelines therefore execute under `asyncio.wait_for(asyncio.to_thread(...))`. Expiring that await does not terminate the worker thread. Setting the cooperative cancellation event cannot interrupt a synchronous operation that does not inspect it.

**Reproduction:** submit a synchronous callable that sleeps for 0.35 seconds, then marks completion and emits a progress event. Give the ordinary coordinator a 0.03-second wall-clock budget.

At terminal result delivery:

```text
status: NO_CERTIFIED_RESULT_WITHIN_BUDGET
worker_finished: false
supervision_enabled: false
```

After the worker finishes:

```text
events: ADMITTED, TERMINAL, late-stage
```

This proves both continued computation and mutation of the event record after terminalization. A final scene commit is still guarded by the coordinator, so the probe does not show a late scene overwrite. The operational problem is that timed-out work can continue occupying CPU, memory, or a model backend after the concurrency slot is released, allowing effective work to exceed the configured active-job limit.

The v0.5.0 test kills an infinite synchronous worker only after explicitly constructing the coordinator with `supervise_in_subprocess=True`; it does not establish the default server guarantee.

**Required change:** use terminable workers for the synchronous production path, or explicitly narrow the advertised deadline to cooperative completion and hold resource accounting until workers really exit. Suppress events after terminalization. Preserve cancellation, progress, provider initialization, and cleanup semantics when changing the default; A08 shows that simply flipping the flag is incomplete.

**Regression:** exercise the default server configuration with a controlled non-cooperative worker; assert actual exit, no late events, no post-terminal writes, and an accurate active-worker count. Include repeated timeouts and cancellation during a running stage.

### A06 — Unsupported assembly modes skip independent equilibrium

**Locations:** [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), `verify_static_certificate_independently()` lines 65–147, especially line 136; [independent_verifier.py](../../../vendor/topo_brick/evaluation/independent_verifier.py), `VersionedCertificateArtifact.from_json_dict()`.

The independent helper invokes its equilibrium LP only when `assembly_mode == "cubic_ldu"`. An unsupported string is not rejected; it simply bypasses that block. The artifact parser stores the mode as an unrestricted string.

**Reproduction:** take a valid one-brick certificate, move the brick to Z=240, clear its grounding flag, and call the independent static helper with tabletop support. With `cubic_ldu`, the helper correctly rejects it with `independent_static_lp_failed`, `stable=False`, and infinite residuals. Change only the mode to `not_a_supported_mode`: the same floating brick returns `(True, [])`.

A second probe used a valid, stable imported-edit result and changed only its certificate mode to that unsupported value. The complete final artifact gate also returned `passed=True` with no reasons.

**Impact boundary:** the producer kernel still performs a static check in the full gate. This review did not demonstrate that an unstable final assembly bypasses the complete gate. It did demonstrate that the advertised independent equilibrium check can be silently omitted and that an unsupported certificate mode is accepted by the public verification path.

**Required change:** reject unsupported modes before geometry or physics checks. If multiple modes are supported, require each to have an explicit complete verifier implementation. Validate numeric fields and tolerances under a verifier-owned schema rather than relying on permissive dictionary conversion.

**Regression:** unknown, missing, empty, and wrong-supported-mode certificates; require that every accepted mode executes an independent equilibrium check and rejects a floating tabletop brick.

### A07 — Delta replay reads final geometry instead of validating operation payloads

**Location:** [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), imported operation checks around lines 425–450 and replay around lines 482–525.

The imported-edit branch checks operation types, referenced IDs, and agreement with evidence ID groups. It then replays placements by reading the final assembly's part, pose, and grounding for each ID. It does not compare those values against the corresponding operation fields.

**Reproduction:** generate the existing two-brick tower plus red turret-cap edit using the real offline pipeline and finite inventory. Its control certificate passes. Keep all operation IDs and evidence groups unchanged, but change every operation to:

```json
{
  "part_id": "not_a_part",
  "rot_id": 987,
  "pos": [99999, 99999, 99999],
  "is_grounded": true
}
```

The final gate still passes with no reasons. It is checking a reconstruction derived from final placement records, not the recorded placement instructions.

The final geometry still receives static and inventory checks. Therefore the demonstrated failure is acceptance of contradictory execution evidence, not a demonstrated unsafe final object. The distinction matters because the result claims a checked delta trace, and that trace may be consumed separately from the final scene.

**Required change:** choose a single canonical trace representation. If operations include part/pose/grounding fields, validate and replay those fields and compare the replayed final state to the intended delta and final assembly. If operations are intended to be ID-only references, remove redundant fields from that schema and bind the referenced placement records explicitly. Also define group cardinality and placement semantics for `PLACE_PART` versus `PLACE_SUBASSEMBLY`.

**Regression:** independently mutate operation part, rotation, position, grounding, group type, and duplicate references while preserving IDs and counts. Require precise rejection reasons.

### A08 — Process-supervised jobs lose pipeline progress

**Location:** [coordinator.py](../../../src/mixer_architect/coordinator.py), `_subprocess_pipeline_entry()` lines 157–163 and process dispatch around lines 545–552; [scheduler.py](../../../src/mixer_architect/runtime/scheduler.py), worker communication.

The child process creates `JobExecutionContext` without an emission callback. The default callback is a no-op, and the worker pipe transports only the final result or error. Pipeline stage events therefore never reach the parent's persisted event stream.

**Reproduction:** run the same top-level callable with supervision disabled and enabled. The callable emits `INNER_PROBE` and returns a normal result. Both executions finish, but their event sequences differ:

```text
thread:  ADMITTED, INNER_PROBE, TERMINAL
process: ADMITTED, TERMINAL
```

This is currently an opt-in operational regression, but it becomes the ordinary user experience if process supervision is enabled to address A05. Long-running jobs then lose the stage information used by the Studio's progress log and SSE reconnect history.

**Required change:** implement a typed worker event/result channel. Have the parent assign persistent sequence numbers, enforce terminal ordering, and forward stage events before finalizing the result. Keep progress transport bounded and ensure worker cancellation cannot block on it.

**Regression:** compare meaningful stage order for thread/process execution, verify persisted events and SSE resume, and test event delivery near timeout and cancellation.

### A09 — MLX disablement does not cover indirect imports from the vision stack

**Locations:** [provider_registry.py](../../../src/mixer_architect/runtime/provider_registry.py), `is_mlx_metal_usable()` around lines 36–63; [segmentation.py](../../../src/mixer_architect/perception/segmentation.py), cached BiRefNet execution around lines 80–123; [engineering runbook](../../../.kb/architecture/engineering-best-practices.md), sandbox verification instructions.

The direct MLX provider guard is useful, but the documentation's broader sandbox-safety claim is not established. In the full `MIXER_DISABLE_MLX=1` run, 35 tests passed and the direct MLX test skipped before Python aborted with exit 134 during `test_f2_coverage_matte_never_triggers_glass_and_organic_predicates_preserved`. The normal-detection sandbox run subsequently reached the same abort after the same pass/skip prefix.

The captured stack traversed the real photo-conditioning path:

```text
extract_foreground_coverage_matte → cached BiRefNet forward
→ image2patches → einops.rearrange → get_backend
→ MLXBackend.__init__ → import mlx.core → native abort
```

The installed `einops` implementation enumerates backends for framework namespaces already in `sys.modules`; its MLX backend imports `mlx.core` without consulting the mixer's environment flag. Thus disabling the mixer's own MLX selection is not a process-wide prohibition on transitive MLX imports. A Python `except Exception` around model inference cannot recover from a native abort.

**Scope:** the same affected pytest test passed alone in the sandbox in 7.38 seconds. The failure therefore depends on earlier process/import state, and this review does not claim that every photo request or every platform crashes. The full-run trace nevertheless directly contradicts the unconditional claim that the prescribed MLX-disabled suite is safe in this Metal-restricted environment. A minimal dependency probe also confirmed that preloading the `mlx` namespace makes `einops` attempt a Metal import while rearranging a Torch tensor, although that smaller probe raised a catchable `ImportError` rather than reproducing the native abort.

**Required change:** qualify the optional vision stack as a process-level runtime, including indirect backend discovery and mixed-provider import order. Isolate risky native providers in supervised workers and provide a controlled fallback when initialization fails. Do not promise sandbox-safe execution from the direct MLX flag alone. Keep the isolated provider probe, but extend it to the actual inference path.

**Regression:** run the complete sequence with cached vision weights and MLX installed, with Metal unavailable and `MIXER_DISABLE_MLX=1`; exercise mixed Torch/MLX namespace initialization in subprocesses and assert a supported result, explicit unavailable status, or safe fallback, never termination of the test/server process.

## 5. Status of the previous twelve findings

“Addressed” below means the original failure is specifically covered by inspected changes and tests; it is not a claim that the whole surrounding subsystem is complete.

| Previous finding | v0.5.0 assessment |
| --- | --- |
| N01 — strict export/import geometry disagreement | Addressed in the reviewed paths: shared strict reconstruction and explicit frontend grammar tests |
| N02 — imported evidence bypass | Substantially improved; unsupported modes and contradictory operation payloads remain accepted (A06, A07) |
| N03 — ledger/provenance not binding artifacts | Actual usage equality improved; next-edit context and mandatory-object completeness remain open (A01, A02) |
| N04 — scene CAS and sync | First-create sentinel, empty revision update, and non-mutating trial checks improved; real sync remains non-transactional (A03) |
| N05 — badge context | Immediate invalidation and history checks improved; delayed result application still assigns the wrong context (A04) |
| N06 — CLI drops finite stock | Valid prior snapshots are inherited; verification and malformed-input handling do not protect that inheritance (A01) |
| N07 — spare-bin standalone replay | Explicit before-document evidence and round-trip regression added; no new failure of the original case identified |
| N08 — origin prefix acceptance | Shared exact-host parsing addresses the original lookalike-host case |
| N09 — browser authentication absent | Browser cookie exchange and unified transport implemented, with a real authenticated browser journey in the suite |
| N10 — deadlines/retention | Retention and async deadline coverage improved; production synchronous termination remains incomplete (A05), with a progress gap in the alternative branch (A08); sandbox runtime qualification also remains incomplete (A09) |
| N11 — photograph evidence | Real-photo fixtures and source-fidelity gates added; useful but limited qualification, described below |
| N12 — operational documentation drift | CLI/documentation and link checks added; broad “all seams unified” claims still exceed the reproduced behavior |

The [remediation plan](../../plans/archive/remediation-v050-plan.md) and current knowledge-base investigation should distinguish implemented mechanisms from established end-to-end guarantees. In particular, availability of a process-kill helper is different from default server process supervision, and a locally computed constraint hash is different from a verified result carrying its original constraint context.

## 6. Architecture and capability assessment

### 6.1 The next improvement should unify ownership

The current high-level pipeline is coherent:

```text
Request + inventory + policies
       ↓
Intent / capability gate
       ↓
Route A DSL and portfolio | Route B conditioning | imported edit / repair
       ↓
Kernel realization and validation
       ↓
Strict final artifact gate → certificate, ledger, edit evidence, provenance
       ↓
CLI bundle or coordinator scene commit
       ↓
Browser result application and warm physics synchronization
```

The weak points are the last transitions and the interpretation of persisted context. Adding more independent booleans or hashes is unlikely to settle them. A verified result should identify one immutable record:

```text
verified result = geometry revision + constraint-context digest
                + certificate profile + artifact/evidence digests
```

The same record should travel through job submission, result delivery, bundle persistence, CLI restoration, frontend application, and warm-state publication. Constraints need their own canonical revision semantics; geometry-only CAS cannot detect a kit change. Derived physics caches should declare which geometry and foundation policy they describe and be publishable only for that revision.

The final gate should produce a typed verified artifact rather than requiring downstream layers to infer validity from a collection of optional fields. Distinct verification levels can accommodate plain imported MPD, legacy certificate pairs, and complete version-2 bundles without silently promoting one to another.

### 6.2 Keep the kernel contract narrow and explicit

The [capability adapter](../../../src/mixer_architect/kernel_adapter.py) is a useful compatibility boundary, and the shared artifact gate is the correct place to enforce mixer-specific guarantees. The imported static verifier currently reaches into a private vendored equilibrium helper and shares catalog infrastructure with the producer. That is planner-independent verification, but not a separate physical model or independently sourced catalog.

Prefer a stable public verifier interface with explicit supported modes and structured failures. A Boolean “verified” result must not hide a skipped physics branch. Certificate claims also remain limited to the selected support/joint assumptions; physical buildability, material variation, and arbitrary motion are not established merely by a successful static solve.

The project appropriately exposes unsupported capability outcomes for deferred hybrid and motion workflows. Those exclusions should stay visible as the supported generator and importer grow.

### 6.3 Photograph evidence is more useful, but its scope is small

[MARC-4C](../../../benchmarks/fixtures/marc4c_real_photos/manifest.json) adds six repository-pinned photographs, masks, source identifiers, and declared CC0 provenance. The [benchmark code](../../../benchmarks/run_marc_suite.py) supplies the photograph to the generation pipeline and uses the separate mask for scoring. It is a meaningful improvement over calling synthetic renderings real-photo validation. This review inspected the repository evidence; it did not independently re-audit the external licensing of each source image.

The committed [verification summary](../../../benchmarks/results/marc_verification_summary.json) records the local BiRefNet/Depth-Anything route with:

| Recorded MARC-4C measure | Value |
| --- | --- |
| Photographs | 6 |
| Certified open-catalog results | 6/6 |
| Certified finite-kit results | 6/6 |
| Colored inventory overruns | 0 |
| Mean open-catalog source silhouette IoU | 0.6185 |
| Mean finite-kit source silhouette IoU | 0.6468 |
| Mean open-catalog delighted-reference ΔE00 | 11.7211 |
| Mean finite-kit delighted-reference ΔE00 | 24.4387 |

The release gate uses mean silhouette thresholds of 0.60 with cached vision providers or 0.54 offline, plus an open-catalog mean color-error threshold of 22.0. The finite-kit color error is recorded but does not have the same acceptance threshold. Several individual open-catalog image scores fall below 0.60 while the mean passes.

These are modest single-view fidelity results on a narrow set dominated by isolated ceramic objects. They do not qualify arbitrary scenes, occlusion, clutter, multi-view reconstruction, or the unseen side of a sculpture. The [source-photo evaluator](../../../src/mixer_architect/verification/dual_renderer.py), around lines 650–727, fits isotropic scale and translation using the reference mask's bounding box. That makes its score useful for aligned shape/color comparison, but it does not independently establish camera-registration accuracy. Its delighted reference also uses the same de-lighting implementation family, so it is not ground-truth material albedo.

Next qualification should add a frozen, separately selected object/background set, per-image failure reporting, explicit neural/offline results, an unassisted registration score, and a finite-kit color tradeoff metric. Keep the existing six-image suite as a regression test rather than describing it as broad photo-generation validation.

### 6.4 Packaging and test depth need precise claims

The attribution-only wheel builder now stages a copy and transforms catalog, retrieval, and landmark assets together. The v0.5.0 packaging test checks catalog records and UI byte parity, then runs a CLI build and verification from an installed wheel. This is useful integration coverage.

However, the clean-venv test has two modes. It first attempts an offline dependency install. On failure it installs the wheel without dependencies and writes `zz_deps.pth` pointing to the parent's site-packages. **The attribution-only wheel follow-up in this review used that fallback**, confirmed by inspecting its generated environment. It proves a narrower wheel smoke test; it cannot independently prove complete declared dependency installation or isolation from the development environment. CI should report which path ran, and a genuinely isolated release-install job should fail if it cannot install the declared dependency closure.

The existing Python suite contains substantial real-workflow coverage; individual tests often execute many generated models and are much deeper than their count suggests. The new failure modes show where to add precision: omission tests for complete bundles, state-machine tests for asynchronous UI behavior, interleaving tests across real server entry points, and production-default worker tests. A source-file line-count assertion or a helper-level CAS test cannot substitute for those behavioral invariants.

Frontend production build succeeds, with a main JavaScript chunk of about 832 kB before gzip and 226 kB gzipped. This is not a release blocker from the present evidence. Lazy loading or finer separation of viewport/editor dependencies could improve startup, but correctness of the state lifecycle should take precedence.

## 7. Recommended remediation order and exit evidence

1. **Define and bind the artifact context (A01, A02).** Establish strict versioned bundle schemas, mandatory members, canonical input-context hashes, and explicit legacy verification levels. Make CLI inheritance consume only a validated context. Exit with field-deletion and snapshot-mutation tests that fail for the correct reason.
2. **Make scene/context updates transactional (A03, A04).** Require CAS for updates, carry original request context through completion, and conditionally publish warm caches. Exit with delayed HTTP, concurrent sync, job-versus-sync, and delayed UI result tests.
3. **Complete worker supervision as a production path (A05, A08, A09).** Add bounded progress IPC and terminal event ordering before enabling terminable workers by default. Isolate optional native providers and qualify mixed-backend initialization. Exit with actual worker-exit assertions under the normal server constructor, repeat-timeout resource checks, SSE resume coverage, and full-sequence sandbox/provider tests.
4. **Tighten independent certificate schemas and replay (A06, A07).** Reject unsupported modes and contradictory operations; bind final geometry to the actual replay. Exit with mutations of every semantically meaningful operation field and explicit verification-mode coverage.
5. **Separate release proof from fallback convenience.** Keep an isolated wheel-install gate and label benchmark evidence by provider, alignment assumptions, and sample domain. Update documentation closure claims once the behavioral tests establish them.

These changes should be reviewed as a small number of complete invariants across call paths. Another set of isolated checks around the same optional fields would leave the essential ambiguity intact.

## 8. Reproduction guide

Repository checks used in this review:

```bash
.venv/bin/ruff check src tests benchmarks scripts
npm --prefix frontend test
npm --prefix frontend run build

MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/pytest tests -q --tb=short

OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/pytest tests -q --tb=short
```

After identifying the sandbox limitations, the following groups were run with localhost/Metal access. The first used `MIXER_DISABLE_MLX=1`; the second used normal detection. Both retained the single-thread environment settings above:

```bash
.venv/bin/pytest tests/e2e_studio \
  tests/remediation/test_v3_server_auth_origins_and_supervision.py::test_v3_n09_authenticated_lan_studio_playwright_e2e_journey \
  tests/remediation/test_m3_packaging_recovery_security_and_provenance.py::test_f18_f19_self_contained_wheel_install_serve_and_cli_build_edit_verify_roundtrip \
  -q --tb=short

.venv/bin/pytest tests/architect/test_stage_f_route_b_qualification.py \
  tests/architect/test_stage_g_regression_and_release_gates.py \
  tests/remediation tests/server -q --tb=short \
  -k 'not test_v3_n09_authenticated_lan_studio_playwright_e2e_journey and not test_f18_f19_self_contained_wheel_install_serve_and_cli_build_edit_verify_roundtrip'
```

For A01/A02, a minimal control uses `AssemblyState.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)`, tabletop policy, a finite colored ledger with supplied/usable `{"3001:4": 2}`, used `{"3001:4": 1}`, and remaining `{"3001:4": 1}`. Pass it through `verify_and_seal_final_artifact()`, `build_verified_architect_result()`, and `write_persisted_artifact_bundle()`. Assert the control verifies before applying the individual mutations in each finding.

For A06/A07, the existing frontier-edit setup in [the V1 test module](../../../tests/remediation/test_v1_unified_certification_boundary.py) is a suitable control: two `3001` bricks at Z=0 and Z=24, gray color 71, a request to add a red turret cap, and finite stock `{"3001:71": 2, "3004:4": 2}`. Preserve its imported-edit evidence and alter only the certificate field being tested. Call the real final gate with `certificate_override_json`; do not patch the kernel to report success.

For A03, use a single tagged `3001` MPD at X=0/80/160, a real `SceneRevisionStore`, and `StudioPhysicsSessionManager`. To reproduce split publication, pause the X=80 call in `compute_core_skin_exposure_map` after its CAS, finish the X=160 call with the current revision, then release the first call. Assert authoritative revision equals the second result while warm revision equals the first.

For A04, capture `computeConstraintContextHash()` and `sceneRevision`, change only the inventory source, then call `loadMPDScene()` with the old result and only `expectedCurrentRevision`, as the real panel does. The accepted result must not acquire the new hash or a verified badge.

For A05/A08, use a temporary jobs directory and bounded workers. A 0.35-second synchronous sleep under a 0.03-second budget shows continued work after terminalization. A top-level picklable function calling `ctx.emit("INNER_PROBE", ...)` shows the missing process event when comparing identical calls with `supervise_in_subprocess=False` and `True`.

The assessment changes documentation only. Product behavior and the temporary reproduction tests are not committed as fixes.
