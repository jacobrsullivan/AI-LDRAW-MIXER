# AI-LDRAW-MIXER — Engineering Assessment

**Assessment date:** 20 November 2026  
**Reviewed revision:** `96d11b85f7b1792542ba4de01299b9a3d0480be0` (`v0.3.0`)  
**Scope:** Local repository implementation, Studio integration, certification boundaries, inventory and identity handling, model execution, benchmarks, tests, packaging, and operational readiness.

## 1. Executive assessment

AI-LDRAW-MIXER is a substantial working prototype with a credible architectural foundation. It contains real procedural geometry compilation, finite coloured inventory accounting, kernel-backed generation, independent certificate replay, mesh/image conditioning, a FastAPI service, and a React/Three.js Studio. This is considerably more than a UI mock-up or a design-only repository.

The strongest engineering choices are the explicit contracts, the separation between semantic intent and physical realization, the distinction between imported-scene and construction-trace certification, the use of standard LDraw interchange, and the decision to reparse exported artifacts before delivery. The deterministic path makes development and testing possible without downloading large models.

However, **the current implementation does not support the full strength of the README's “complete”, “certified”, “transactional”, “lossless”, and release-qualified claims**. Several critical components exist in isolation but are not connected to the application paths that are supposed to enforce them. In particular:

- Live Studio physics can report a scene stable after silently omitting colliding geometry.
- The final artifact gate can accept a supplied certificate for a different coloured assembly, and Route A does not check the outcome of its final resealing gate.
- The scene revision store is not used to commit edits, so the claimed atomic optimistic concurrency protection is absent from the integrated workflow.
- Move/Rotate controls and port snapping are not wired into actual viewport editing.
- Submodel re-prompting discards the user's finite inventory and catalog policy.
- The normal Route A API/CLI path never enables the local language model, despite the UI offering a neural inference mode.
- Several benchmark results measure narrower scenarios than their labels imply.

**Readiness judgment:** suitable for continued local development and carefully scoped demonstrations; not yet ready to be presented as a complete, generally reliable certified brick studio. The next milestone should close correctness and integration gaps before adding more generators, model providers, or catalog breadth.

The findings below distinguish directly reproduced failures from source-level findings and limitations of the available evidence. A passing existing test suite would not invalidate the reproduced failures: those scenarios are not covered by the current tests.

## 2. Review method and evidence boundaries

The working tree was clean at the beginning of the review. I inspected the implementation under `src/`, the Studio frontend and its imported viewer modules, the vendored kernel interfaces used by the application, project configuration, tests, benchmark runners and saved summaries, licensing/provenance declarations, and the vision and implementation documents. Existing assessments were treated as background rather than evidence that the current code works.

Validation used the existing Python environment and frontend dependencies on macOS 26.7.2, ARM64, Python 3.12.13. It included Python tests, frontend tests, type-checking and production compilation, Ruff, a wheel build, fixture hash verification, and small isolated reproduction probes. The probes did not change application source. The production frontend was rebuilt as part of validation.

This is an implementation review, not an exhaustive mathematical audit of every vendored solver, a physical brick load-testing exercise, a legal opinion on third-party licensing, or a dependency vulnerability audit. No upstream repositories, current model cards, or remote hardware were consulted. Statements about license handling concern what the code enforces against its declared metadata, not independent confirmation of every upstream license declaration.

The full MARC benchmark and seven-ablation runners were inspected but were not rerun to overwrite the checked-in result files. Their saved numbers are historical repository evidence, not fresh measurements from this assessment. The automated validation results and reproduction details are recorded in Section 11.

## 3. Architecture and implementation quality

### 3.1 The implemented system

| Layer | Principal implementation | Assessment |
| --- | --- | --- |
| Contracts and routing | `contracts.py`, `router.py`, `kernel_adapter.py` | Explicit units, policies, budgets, profiles, and terminal statuses are useful foundations. Some guarantees are declarations rather than end-to-end enforcement. |
| Procedural generation | `dsl/schema.py`, `dsl/macros/library.py`, `dsl/csg_compiler.py`, `dsl/llm_synthesizer.py` | A typed, non-executable JSON DSL and deterministic templates are sound choices. General freeform neural generation is not active in the normal application path. |
| Inventory and planning | `inventory_ledger.py`, `planner/envelope_sizer.py`, `planner/portfolio_search.py` | Real coloured stock accounting and bounded candidate selection exist. The UI can bypass those constraints during edits. |
| Perception | `perception/` | Useful mesh conditioning and silhouette/depth relief generation. Organic text generation is a small procedural archetype system; single-image reconstruction is not general full-object recovery. |
| Certification | `verification/final_artifact_gate.py`, vendored `topo_brick` | Strong intended separation of geometry, mechanics, construction history, and artifact integrity. Missing bindings and unchecked outcomes undermine that separation. |
| Jobs and scheduling | `coordinator.py`, `runtime/scheduler.py` | Async submission and cancellation flags are implemented. Durable recovery, atomic scene commits, hard deadlines, and aggregate admission control remain incomplete. |
| Studio service | `mixer_studio_server/` | Convenient unified API, inventory tools, asset serving, and warm physics. The interactive certification path is weaker than the export path. |
| Browser Studio | `frontend/src/` | Generation, panels, MPD inspection, history, and overlays provide a useful shell. Interactive editing and scene transaction integration are incomplete. |

The normal generation path is:

```text
ArchitectRequest
  -> intent/capability checks
  -> inventory ledger
  -> Route A: DSL -> CSG -> candidate portfolio -> kernel realization
     or Route B: conditioned mesh/relief -> kernel realization
  -> semantic/visual evaluation
  -> export and artifact verification
  -> ArchitectResult
  -> browser replaces local scene
```

The last step matters: an independently returned result is not currently an atomic update to a server-owned scene. Similarly, warm Studio `/sync` and `/certify` operate through a separate, lossy reconstruction path; their green status should not be conflated with a final artifact certificate.

### 3.2 Strengths worth preserving

1. **Explicit physical and semantic contracts.** Integer LDU conventions, named foundation policies, structured predicates, and certification non-claims make assumptions inspectable.
2. **Constrained generation.** A Pydantic DSL is materially easier to validate than executing model-generated Python. Geometry sanity checks can reject bad candidates before expensive realization.
3. **Deterministic baseline.** Offline generation and fixed inventories support reproducible development without requiring every optional model.
4. **Artifact-focused validation.** MPD reparsing, colour/pose comparisons, inventory checks, and independent replay are the right layers to retain and strengthen.
5. **Useful inventory interoperability.** CSV/XML/MPD inputs, colour mappings, BOM export, and safe XML parsing are practical product features.
6. **Separation of coverage and material opacity.** Foreground matting does not automatically turn anti-aliased edges into translucent bricks.
7. **Real test investment.** Tests exercise meaningful geometry, finite stock, edits, servers, and browser workflows rather than only importability.
8. **Explicit deferred capabilities.** Hybrid composition and functional-motion exclusions help keep static certification from claiming kinematic validation.

### 3.3 Maintainability concerns

`full_orchestrator.py` exceeds 1,100 lines and includes several quite different edit algorithms, scene reconstruction, repair, submodel replacement, certification, and result assembly. `field_adapters.py` and `portfolio_search.py` each approach 800 lines. Reconstructing assemblies from certificates and assembling result payloads is repeated across modules.

That repetition contributes to inconsistent policy propagation, omitted checks, and stale derived data. Extract one authoritative scene reconstruction service, one artifact verification/result-delivery service, and one transactional edit service. The current broad `except ImportError` around execution of the full pipeline can also hide an internal dependency failure and switch to an older fallback path (`default_pipeline.py:78–84`). Capability detection should be explicit; implementation failures should retain their diagnostics.

Vendored kernel and viewer code are sensible integration choices, but the “extend without forking” objective needs an auditable upstream revision manifest and repeatable import/diff process. Package versions alone do not establish that vendored files are unmodified. The adapter layer also reaches into kernel internals such as `_next_instance_id`, increasing upgrade risk.

This is an explicit unfinished qualification item in the project's own extension plan: Phase E0 calls for `vendor/topo_brick/UPSTREAM_LOCK.json`, `scripts/sync_upstream_topo_brick.py`, and an upstream-parity test. None is present. The `phase11_extensions.py` file that the plan identifies as an interim prototype remains and is imported by application code. Without consulting upstream, this review cannot establish its current parity; the repository itself does not provide the planned cutover evidence. Phase E6's mixed-session/cross-host qualification should likewise remain a separate open milestone rather than being inferred from completion of E1–E5.

## 4. Priority findings: certification and scene integrity

Priority definitions: **P1** = fix before relying on the affected correctness/release claim; **P2** = significant reliability, product, or qualification gap; **P3** = lower-impact maintainability or presentation issue. These are engineering priorities, not CVSS scores.

### F01 — P1: Live physics certifies a reduced or quantized scene

**Evidence:** `src/mixer_studio_server/ws_session.py:112–176`, especially the placement loop at lines 121–145; `frontend/src/StudioApp.tsx:20–43`.

`sync_scene()` drops unknown/unsupported leaves, rounds positions to integer LDU, maps every rotation to the nearest one of 24 discrete rotations without an acceptance tolerance, and skips parts whose insertion raises `ValueError`. It then evaluates the surviving assembly. Collision omissions are exposed as `collision_skips`, but the frontend ignores the sync response and subsequently maps `is_stable` to a green badge.

**Reproduced:** an MPD containing two identical `3001.dat` placements at the same pose returned:

```json
{"num_parts": 1, "collision_skips": 1, "is_stable": true}
```

The displayed two-brick scene and evaluated one-brick assembly are different. A valid stability result for the subset is not a valid result for the input scene.

**Required change:** reject incomplete reconstruction, or return an explicit invalid/unsupported status that cannot become green. Report all omitted IDs and pose adjustments. Require a one-to-one validated mapping between displayed leaves and evaluated parts. Add tests for collisions, unknown parts, arbitrary rotations, fractional positions, and empty scenes.

### F02 — P1: A supplied certificate is not bound to the supplied assembly

**Evidence:** `src/mixer_architect/verification/final_artifact_gate.py:205–289`.

When `certificate_override_json` is provided, the gate independently verifies that certificate and compares its trace coverage/count. Separately, it compares the exported MPD to the caller's assembly. It does not compare the certificate's complete placed-part records to that assembly.

**Reproduced:** generate a valid certificate for one grounded red (`4`) `3001` brick. Pass that certificate back with a yellow (`14`) `3001` assembly and its matching yellow MPD. The gate returns `passed=True`, no reasons, and a certificate that still records red.

This is an internal gate integrity defect. It does **not** establish that the current CLI accepts every such substitution: the CLI constructs its comparison assembly from certificate records, which closes this particular substitution route there. It does establish that callers of the reusable gate can seal an inconsistent artifact set.

**Required change:** bind certificate records, assembly records, MPD leaves, and sidecar identities to a single canonical scene representation. Compare part, colour, pose, identity mapping, grounding, profile, and relevant trace metadata. Include same-count, valid-but-different certificate substitution in tamper tests.

### F03 — P1: Route A ignores the final gate's failure

**Evidence:** `src/mixer_architect/full_orchestrator.py:1054–1112`.

The final Route A reseal calls `verify_and_seal_final_artifact()` and immediately constructs a successful or certified-partial result from it. There is no `if not gate_final.passed` check. An earlier candidate gate passing is useful, but it does not justify ignoring a later verification failure after reconstruction/resealing.

**Reproduced with fault injection:** let the earlier candidate checks run normally, then replace only the orchestrator's final gate outcome with `passed=False` and no provenance manifest. A one-candidate offline watchtower request still returns `SUCCEEDED` and delivers an MPD. This verifies failure handling; it does not claim that an unmodified normal watchtower run naturally fails its final gate.

**Required change:** delivery must depend on the final outcome, with no MPD exposed as certified on failure. Add a regression that makes the candidate gate pass and the final gate fail, then checks the public result. Ideally make the shared result constructor require a successful gate outcome.

### F04 — P1: “Transactional” edits have no authoritative atomic commit

**Evidence:** `coordinator.py:169–176`, `identity_and_locks.py:312–353`, `full_orchestrator.py:151–172`, and the two frontend result-loading paths.

`SceneRevisionStore.commit_if_revision_matches()` exists, but application code never calls it. The coordinator stores the object without using it. The edit path compares `base_scene_revision` with a hash of the **request's own submitted MPD**, not an authoritative current scene, and does not perform the promised post-realization commit check.

Both generation and re-prompting eventually load their returned MPD unconditionally in the browser. A user can edit or undo while a job runs; a late result can replace that newer scene. The separate generation and submodel panels also have separate busy states. All browser tabs use the same warm physics scene ID, `studio-main`, so physics state can be overwritten across tabs.

**Required change:** add explicit session/scene IDs and a persistent revision authority. Capture the expected revision at submission, atomically commit after final verification, and reject stale results. The browser must independently verify the expected current revision before applying a result. Test concurrent edits, two tabs, undo during a job, and cancellation immediately before commit.

### F05 — P1: Finite inventory and catalog restrictions disappear during Studio edits

**Evidence:** `frontend/src/panels/SubmodelTreePanel.tsx:35–50,73–81`; `frontend/src/state/useStudioStore.ts:247–251,350–399`.

The re-prompt/repair payload hardcodes `OPEN_CATALOG`, `FULL_COMPILED_CATALOG`, `TABLE_FRICTION_ONLY`, and `OFFLINE`. It does not inherit the active finite inventory, catalog restriction, or foundation settings. Its result-loading call does not replace the inventory report. Undo/redo snapshots also omit inventory and other derived reports.

Consequently, a finite-kit scene can be edited using unlimited stock while the old finite-stock report remains visible. Changing geometry through source editing similarly leaves the previous inventory result in state. The inventory panel even treats the absence of an inventory report as a zero-overrun case.

**Required change:** preserve a scene-level constraint context across every operation; return and apply inventory/certification reports for the exact resulting revision; invalidate badges when geometry changes; restore or recompute derived state on undo. An unavailable check should display “not checked”, not “0 overruns”.

### F06 — P1: Editing one repeated submodel instance edits its siblings

**Evidence:** `frontend/src/ldraw-mpd/mpdSerializer.ts:121–165`.

The API accepts a leaf **instance** ID, but changes the line in its shared **definition** block. If two instances reference that block, both change. Checking only the selected leaf's lock does not protect a sibling instance that shares the definition.

**Reproduced:** instantiate `child.ldr` at X=0 and X=100, each referencing the same brick definition. Move the first leaf to X=20. The resulting positions are X=20 and X=120, rather than X=20 and X=100.

**Required change:** distinguish “edit this instance” from “edit every use of this definition”. For instance edits, clone the affected definition path before mutation and preserve unaffected identities. Check all affected locked world poses. Include repeated and nested shared definitions in tests.

### F07 — P2: Persistent-ID stamping collides with existing IDs

**Evidence:** `frontend/src/ldraw-mpd/mpdSerializer.ts:89–112`; the same algorithm appears in `src/mixer_architect/identity_and_locks.py:232–253`.

Both stampers start the counter at zero and do not reserve IDs already present. A partially tagged model containing `inst_00000` plus an untagged line is assigned another `inst_00000`.

**Reproduced:** the frontend parser rejects the stamped result with `Duplicate persistent 0 !MIXER_INST tag 'inst_00000' within block 'main.ldr'`. This affects the natural workflow of adding a new type-1 line to an already tagged document.

**Required change:** collect existing IDs before allocation, use a collision-free namespace, and test mixed tagged/untagged documents, intervening comments, and repeated submodels. “Zero UUID churn” should cover incremental edits, not just fully tagged round-trips.

## 5. Priority findings: application integration and runtime

### F08 — P1: The Studio's manipulation controls are not connected

**Evidence:** `frontend/src/components/StudioViewport.tsx`; `frontend/src/core-viewer/three/InputEventHandler.ts`; `TransformControlsManager.ts`; `StudioApp.tsx`.

The viewport creates a `SceneManager` and an overlay manager, then reconciles a read-only model into the scene. Move/Rotate buttons change `gizmoMode` in the Studio store, but no effect applies that mode to transform controls. The component does not instantiate the viewer's input/transform managers or bind viewport changes to `updateBrickTransformOrColor()`.

The frontend also never calls `/constrain` or opens the live session WebSocket. Its “Port Snap” badge is actually derived from whole-scene stability, initially defaults to green, and is unrelated to a hovered candidate placement.

**Required change:** implement the input-to-store-to-physics loop: selection, rigid grid transforms, candidate queries, ghost preview, acceptance, MPD update, history, and recertification. Until connected, label the viewport and controls according to their actual functionality. Browser tests must drag and rotate real geometry and assert the corresponding MPD and physics requests.

### F09 — P1: Wall-clock budgets and memory admission are not enforced at delivery

**Evidence:** `coordinator.py:82–109,223–225,275–325`; `runtime/scheduler.py:111–160`; `planner/portfolio_search.py:760–785`.

The coordinator uses `asyncio.to_thread()` for normal execution and checks cancellation after the call, but does not check elapsed budget at that point. There is no execution deadline or worker termination. A long kernel/model call can exceed its budget, continue consuming resources after cancellation, and potentially return success after expiry.

**Reproduced:** a coordinator pipeline that sleeps for 100 ms with a 10 ms budget returns `SUCCEEDED`. This deliberately small probe isolates the coordinator behavior without depending on a slow solver.

`UnifiedMemoryScheduler.check_memory_budget()` has no application callers. Route A candidates run serially; the spawn pool is exercised by the concurrency benchmark rather than used by the normal portfolio. Job submission has no bounded admission queue. Route B's global semaphore is useful, but covers conditioning rather than all subsequent realization and rendering work.

**Required change:** enforce deadlines before result delivery; run cancellable heavy stages in supervised workers where appropriate; bound concurrent jobs and queues; reserve aggregate CPU/accelerator memory. Distinguish cooperative cancellation from actual compute termination in API/docs. Account for attempted model calls before execution, not only after successful returns.

### F10 — P2: Job persistence does not restore jobs or idempotency

**Evidence:** `coordinator.py:179–197,199–248,327–348`.

Recovery only marks unfinished on-disk status files failed. It does not repopulate job records, events, results, task state, or the idempotency map. Previously completed jobs become unavailable through the API after restart. Reusing their request IDs starts new jobs.

**Reproduced:** finish a job, construct another coordinator using the same directory, and call `get_job(old_id)`; the result is `None` despite files on disk.

Writes are not atomic; malformed/truncated JSON can break recovery. Terminal jobs and warm sessions also lack a retention/eviction lifecycle.

**Required change:** restore durable job metadata and replayable events, use atomic writes or a small transactional database, define retention limits, and test restart during each state transition. If restart replay is intentionally deferred, remove the current recovery/idempotency guarantee across restarts.

### F11 — P2: Local neural Route A is unreachable through normal requests

**Evidence:** `default_pipeline.py:78–82`; `full_orchestrator.py:897–950`; `dsl/llm_synthesizer.py:415–486`; the inference selector in `GenerativeArchitectPanel.tsx`.

`execute_full_architect_orchestrator()` defaults `use_local_mlx=False`. The normal pipeline never overrides it. Selecting `LOCAL_ONLY` therefore does not enable Route A language-model synthesis or VQA; generation remains rule-based. The parameter is available to direct Python callers, but there is no equivalent connected request/CLI setting.

Even in the optional model path, a returned `macro_id` is checked for being a string but is not used to select that macro: synthesis is rerun from the prior intent, with only `has_gate` copied. The freeform branch is restricted and has a 160-token generation budget, which deserves separate qualification before claiming general blueprint synthesis.

**Required change:** make provider selection explicit, enforce its policy and budget, use the selected output, and expose actual provider/fallback status to the user. Test a request through the public API that proves a model was called and that its selected macro affects geometry. Keep deterministic mode as a first-class supported option.

### F12 — P2: Progress events are not consumed by the UI

**Evidence:** `coordinator.py:378–398`; `frontend/src/panels/GenerativeArchitectPanel.tsx:196–207`.

The server sends named SSE events using stages such as `ADMITTED` and `PORTFOLIO_REALIZING`. The browser only installs `EventSource.onmessage`, which receives unnamed/default message events. Stage messages therefore do not update through this subscription. Polling masks the problem by eventually retrieving the final result.

Reconnect handling also relies on `after_seq` rather than reading the browser's `Last-Event-ID`. Error paths can leave an EventSource open; polling exhaustion can leave the displayed job status as running without an active job handle.

**Required change:** use a common event name or register all supported event listeners; implement cursor-based reconnection and unconditional cleanup; show an explicit timeout/disconnection state. Add a browser test for progress before completion and reconnect without duplicates.

### F13 — P2: Warm snap status and stress overlays overstate their evidence

**Evidence:** `ws_session.py:192–212,289–320`.

The snap path marks a candidate stable without solving the trial assembly when its boxes lie inside the axis-aligned bounding rectangle of grounded support and the existing assembly is stable. That rectangle is not generally the actual support polygon, and containment does not by itself establish connector load capacity or stability for arbitrary assemblies. This is a useful heuristic, not a general certificate.

When patch utilization values are unavailable, the heatmap fabricates per-part values from height and a fallback maximum. Those values are presented in the same structure as measured stresses.

There is also a concrete adapter mismatch: `EquilibriumResult` defines `peak_utilization`, while the server reads `max_utilization`. The reported top-level maximum therefore falls back to `0.0`, and fallback heatmap values do not use the solver's actual peak (`vendor/topo_brick/evaluation/static_equilibrium.py:85–95`; `ws_session.py:205–220`).

**Required change:** separate estimated and solver-validated statuses; use a rigorously qualified fast path only within its documented domain. Show unavailable utilization honestly. Add adversarial tests for sparse support footprints, cantilevers, weak connector paths, and concurrent snap trials. The shared assembly's push/pop trial operations also need per-session synchronization; the dictionary lock does not protect the full trial sequence.

### F14 — P2: Viewport resources are leaked during cleanup

**Evidence:** `StudioViewport.tsx:73–85`; `SceneManager.ts:390–402`; `frontend/src/main.tsx`.

The component removes DOM children but never calls the scene manager's `dispose()`. The manager owns an animation frame loop, resize listener, and orbit controls. React StrictMode makes this especially visible during development by repeating effect setup/cleanup. Removing the canvas does not stop the loop.

**Required change:** dispose the manager on unmount and extend disposal to renderer, cached geometry/material ownership, and other event handlers as needed. Test repeated mounting, scene replacement, and long editing sessions for resource growth.

## 6. Generation quality and honest capability boundaries

### 6.1 Route A

The deterministic template/compiler approach is a good fit for architectural structures and a controlled set of vehicles and vessels. It provides predictable geometry, explainable parameters, and semantic checks such as passable openings and tower prominence.

“Open domain” currently means a broadened collection of templates plus an optional, disconnected LLM path. The 40-prompt extension test primarily counts `SUCCEEDED`; it does not independently evaluate each vehicle's recognizability, requested proportions, structural details, or user intent. Success can mean that the predicates the router extracted were satisfied, not that every requirement in the original natural-language prompt was understood.

Maintain separate claims for physical validity, finite inventory validity, recognized intent satisfaction, and visual quality. Unsupported or unrecognized requirements should be disclosed rather than disappearing into a generic template.

### 6.2 Route B

Uploaded meshes have useful geometry-size checks, grounding, repair, and distortion guards. The reported Hausdorff guard is a sampled vertex/face-centroid estimate, not an exact continuous surface bound; its name and documentation should reflect that approximation.

Organic text generation in `perception/concept_anchor_2d.py` selects among a few procedural archetypes: tree, bird, turtle-like form, mushroom/cactus, and a default quadruped. Several different subjects intentionally share geometry. This is useful stylized generation, but it does not demonstrate general organic text-to-3D synthesis.

Image reconstruction builds a fixed 14×15 grid relief with silhouette inflation and optional monocular-depth blending (`field_adapters.py:233–279`). This is a reasonable prototype strategy. It cannot establish unseen backside shape, and it resamples different photo aspect ratios into a fixed geometric grid.

### F15 — P2: Photo comparison metrics are against the conditioned mesh, not the original photo

**Evidence:** `field_adapters.py:595–607,714–720`; `camera_registration.py:69–148`; `StudioViewport.tsx:117–135`.

The reference for reported IoU, colour error, and DINO similarity is a render of the system's conditioned mesh. The original photograph/mask is not the final measurement reference at this stage. A reconstruction error can therefore be shared by both the target and realized model and remain invisible to the reported metric.

The camera registration uses default angles and an orthographic contract; the browser uses a perspective camera and a fixed distance/target. There is no fitted photographic camera in this path. “Camera locked to reference” currently means an approximate chosen view, not verified pixel registration.

If repair changes the assembly after measurement, the metrics and semantic predicates calculated before repair are not recalculated for the delivered assembly (`field_adapters.py:590–695`). The DINO-named numeric field can also contain a simple resized RGB correlation fallback, although the internal provider string records the distinction.

**Required change:** label target-fit and source-photo fidelity separately; retain and compare against the original foreground mask and de-lit image in a common fitted camera; recompute all dependent measurements after repair; display the actual metric/provider. Add real-photo tests with varied aspect ratios, backgrounds, crops, shadows, and failed segmentations.

### 6.3 Rendering and preview fidelity

The dual-rendering design is valuable: presentation views and measurement views have different purposes. However, `.dat` loading can silently fall back to parametric hull/stud geometry, and the persistent cache is keyed by part ID plus a fixed `v2` suffix rather than a source-library content hash (`dual_renderer.py:146–170`). Changing the LDraw library can leave stale cached geometry.

Expose renderer geometry provenance in benchmark output and artifact metadata. Benchmark actual `.dat` coverage separately from fallback geometry. Include library version/content hashes in cache keys.

Preflight also contains an unconditional 36% hidden-filler saving whenever substitution is enabled (`routes_preflight.py:118`). It is an illustrative heuristic, not a measured property of that inventory/shape. Treat it as such or replace it with a calculation whose assumptions are visible.

## 7. Security, provenance, and distribution

### F16 — P2: The server assumes trusted local callers without enforcing that boundary

**Evidence:** `mixer_studio_server/app.py:49–55,72–95`; `contracts.py:323–347`; `ws_session.py` routes.

The CLI's default loopback binding is appropriate for a local prototype. Nevertheless, the app enables wildcard CORS, has no authentication/session ownership, accepts arbitrary local `image_path`/`mesh_path` strings, and does not validate WebSocket origins. Binding the server to a network interface exposes powerful local processing and file-input capabilities to reachable clients. Browser reachability depends on browser protections, which are not an application authorization model.

The 25 MB upload limit is checked only after receiving the full JSON body and decoding base64. Direct `image_base64` job submissions have no corresponding encoded-size field limit. Warm sync requests have no MPD length limit, unlike the generation contract. Scene/job storage and upload retention are unbounded. MPD recursion depth limits do not by themselves bound exponentially expanded repeated submodels.

**Required change:** explicitly support trusted localhost mode with origin/token checks, or implement authentication and session isolation before network use. Use opaque upload IDs instead of caller-chosen filesystem paths at HTTP boundaries. Apply body, decoded image, expanded-instance, queue, and storage quotas before expensive work. Keep CLI file access separate from HTTP input authorization.

The parts asset route's resolved-path containment check and the use of defused XML are good existing protections. This finding does not claim a demonstrated arbitrary file-read exploit through that contained parts route.

### F17 — P2: Model “lock” metadata does not lock runtime artifacts

**Evidence:** `contracts.py:716–723`; `runtime/provider_registry.py`; model-loading calls in `segmentation.py`, `field_adapters.py`, and `dual_renderer.py`; `model-provenance-lock.json`.

The registry checks the licenses declared in its JSON records, but `resolve_local_hf_snapshot()` selects the lexicographically last cached snapshot directory rather than the revision in that registry. Some records still use `main`. No runtime file-content verification ties the loaded snapshot to an approved artifact digest.

The image path explicitly authorizes BiRefNet but loads depth and DINO models through separate helpers without equivalent per-provider registry checks. Broad exception handlers silently fall back to weaker algorithms. Thus metadata policy checks do not yet establish the claimed complete verified transitive runtime provenance.

**Required change:** resolve each provider to an exact approved snapshot, verify stored digests, authorize every actual provider load, and record actual revisions and fallback reasons in the delivered manifest. Add tests with multiple cached revisions and altered metadata. Keep policy decisions separate from model availability. The root and packaged provenance JSON copies currently match, which is good, but maintaining two copies needs an automated consistency check.

### F18 — P2: The Python wheel omits the Studio and data notices

**Evidence:** `pyproject.toml` package discovery/data configuration; `mixer_studio_server/app.py:40–41`; wheel inspection during this assessment.

A local wheel build succeeded and produced `ai_ldraw_mixer-0.3.0-py3-none-any.whl` containing 106 files. It contained **zero frontend assets**. Its notice/license paths included only the root MIT `LICENSE`, not `DATA_LICENSE.md` or `THIRD_PARTY_NOTICES.md`.

The server discovers `frontend/dist` by traversing out of its source package. That works in this checkout after a frontend build, but not as a self-contained installed Studio wheel. The wheel does include vendored kernel/catalog data through package-data patterns, so software-only MIT metadata is not an adequate description of the repository's own documented distribution distinctions.

**Required change:** package the built UI as server resources or clearly separate backend and frontend distributions; include applicable data notices; provide a deliberately filtered distribution if attribution-only packaging is offered. Test installation and startup outside the source tree. The existence of a catalog-export CLI does not automatically filter ordinary wheel contents.

Other portability issues include hardcoded `$HOME` data/library fallbacks, a personal remote inference endpoint in the optional Ollama helper, and the development proxy's default port 8787 differing from `serve`'s default 8765. These should become explicit configuration, with a portable documented default.

### F19 — P2: CLI exports do not preserve a complete verification bundle

**Evidence:** `src/mixer_architect/cli.py:242–252,288–291,306–344`.

`build` saves MPD, certificate, and identity sidecar, but not the provenance manifest or inventory report. `edit` saves only the MPD. `verify` reads no sidecar or manifest, selects an open-catalog ledger and fixed attribution-only/core-build policies, and expects a construction certificate even though `edit` explicitly produces the imported-static profile.

The API has more verification context than the files users retain from the CLI. A successful edit cannot be round-tripped through the documented verification workflow as a complete imported-static artifact bundle without additional work. The original ledger and provenance binding are not restored by verification. A certificate can still contain coloured inventory counts that its independent verifier checks; the gap is preservation and verification of the complete original request/result context, not the absence of every inventory check.

There is a related profile qualification gap: the requirements specify trace verification for newly added steps in imported-static edits, while the final gate disables sequence verification and independent replay for the entire `CERT_IMPORTED_EDIT_STATIC` profile (`final_artifact_gate.py:127,228`). This warrants an explicit delta-trace verifier and test, rather than treating unverified historical steps as a reason to omit verification of new construction.

**Required change:** define one versioned export bundle containing scene, certificate/profile, foundation, sidecar, inventory, provenance, and hashes. Write it for both build and edit, and have verification recover its declared context while allowing explicit stricter policy overrides. Test finite-stock builds and imported-static edits through export/reload/verify outside the process that created them.

## 8. Benchmark and release-evidence assessment

The repository has unusually detailed benchmark documentation and useful frozen fixtures. All three frozen fixture digests matched during review. The main problem is how far the conclusions extend beyond what the harness actually measures.

| Claim or evidence | What the implementation establishes | Qualification gap |
| --- | --- | --- |
| MARC-1: six tamper cases rejected | Six specific mutations exercise useful failure paths. | Does not cover valid same-count certificate substitution, mixed identity stamping, or a failed final reseal. |
| MARC-2: 49/50 certified, 46/50 predicate success | Saved result from a deterministic architectural fixture set. | Not evidence of neural open-domain performance; expert geometry evaluation partly reuses implementation-produced reference openings. |
| MARC-2 macro lift | Main runner allows macro path 3 realizations/2 iterations and zero-macro path 1/1. | The comparison is not strictly matched-budget. The separate 12-prompt ablation does use equal budgets and should be reported separately. |
| MARC-3: finite stock conservation | Six preset/adversarial kits exercised by the harness. | Does not cover the Studio edit payload that switches to unlimited stock. |
| MARC-4: single-image/3D qualification | Main runner builds synthetic ground-truth geometry and sends it directly through `DirectFieldAdapter`, with `CLUTCHED_BASEPLATE`. | Does not exercise photograph segmentation/depth reconstruction. The separate Phase E2 test uses table friction; its result must be distinguished from the main runner's saved summary. |
| MARC-5: memory and clean-room portability | Saved result identifies `Darwin-arm64`; sequential jobs sample process memory and test declared policies. | No Linux clean-room execution step in this runner; no aggregate concurrent CPU/accelerator peak measurement. |
| 0.0 MB sustained RSS drift | On macOS helper uses `ru_maxrss`, a high-water mark. | An unchanged historic maximum is not a current-memory leak measurement. |
| Warm physics p95 under 25 ms | Test uses 10 calls, cached certification, and method-reported times. | Does not establish full WebSocket/client latency, uncached recertification, concurrent responsiveness, or general snap safety. |
| Deterministic+VQA vs VQA-only ablation | Ablation runs offline with local VQA disabled by default. | The “VQA-only” comparator is not an actual model evaluation. |
| Direct field vs UV-bake colour improvement | Comparator simulates an 8×8 UV atlas and seam bleeding (`field_adapters.py:106–130`). | Useful sensitivity experiment, not an evaluation against a qualified production UV baking pipeline. |
| Full browser journeys | Real UI/API generation and panel interactions are exercised. | No actual dragging, snapping, sibling-coordinate inspection, visual rendering assertion, or original-photo alignment check. |

The all-release-gates boolean in `benchmarks/run_marc_suite.py` omits several quantities that are separately reported: it does not require every MARC-4 subject to be certified, all negative motion controls to be blocked, all MARC-3 kits to be certified, or cross-platform clean-room success. A green summary is therefore weaker than the set of written acceptance criteria.

The VQA ablation is particularly easy to misread. `run_ablations.py:140–160` calls the critic without enabling local VQA. Disabling deterministic checks in that configuration is useful to test the guard logic, but cannot support a measured claim about failures of a real VQA model.

The Phase E2 30-subject test is valuable additional evidence: it explicitly requires table-friction success, no finite-stock overruns, and mean target-render IoU of at least 0.86. It still operates on synthetic meshes, so it should not be described as a 30-photograph reconstruction test. The DINO test allows a fallback and discards its returned provider label, while the optional MLX test returns normally if its cache is absent; a passing count alone does not prove all named models were exercised.

For the next qualification run:

1. Define an executable requirement-to-test manifest; derive the release boolean from all mandatory criteria.
2. Save per-attempt results, failures, actual provider revisions, fixture hashes, code revision, host, library geometry source, foundation policy, and full timing scope.
3. Separate deterministic-template, real-model, synthetic-mesh, and real-photo results.
4. Measure cold, warm, and loaded/concurrent behavior independently, including full request latency.
5. Add an independently authored holdout set with external geometric/semantic labels and blind visual evaluation.
6. Run a fresh Linux/offline packaging job and preserve its artifacts rather than relying on a narrative cross-host claim.

## 9. Product and UX assessment

The three-column layout gives the major workflows a coherent home. Preflight estimates, inventory import/export, submodel navigation, source inspection, and diff review are useful choices. The MPD representation supports nested transforms and colour inheritance, with good initial tests.

The largest UX problem is **confidence without revision-bound evidence**. Green port badges, zero-overrun labels, cached inventory reports, approximate camera locks, fallback metric values, and heuristic stresses can all look authoritative despite referring to weaker checks or a prior scene. The product should distinguish:

- current scene checked and passed;
- current scene checked and failed;
- check unavailable or unsupported;
- estimate only;
- prior result invalidated by editing.

Preserve certification profile, foundation assumptions, inventory policy, renderer/model provenance, and the revision each result applies to. A user should not need to inspect source code to discover that a repair used unlimited stock or that a neural mode actually used templates.

The “lossless” MPD claim also needs a narrower definition. Serialization normalizes type-1 numbers to four decimal places and reconstructs block boundaries; preamble content before the first `0 FILE` can be discarded. That can be acceptable canonicalization, but it is not byte-for-byte preservation. Unsupported inline/custom geometry and general transform matrices need explicit tests and documented boundaries.

Error handling frequently swallows exceptions or displays only HTTP status codes. Surface actionable validation errors and fallback reasons. Loading indicators should resolve on timeout/disconnection; invalid edits should preserve the user's raw source for correction rather than silently retaining a previous parsed scene.

## 10. Recommended delivery plan

### Milestone 1 — Make correctness claims fail closed

Address F01–F07 and the delivery portion of F09 first. These changes protect the model the user actually sees and prevent lost or inconsistent work.

**Exit criteria:** collision/unsupported geometry cannot yield green scene certification; all artifact representations agree; failure of the last gate blocks delivery; concurrent scene edits use an atomic revision check; finite stock and catalog policies survive generation, re-prompt, repair, source edit, and undo; repeated instances and partial tags behave correctly.

### Milestone 2 — Complete one trustworthy interactive editing loop

Connect actual viewport selection, translation/rotation, snapping, MPD mutation, history, and validation. Fix named SSE consumption, resource disposal, stale status handling, and per-tab session ownership. Connect or accurately relabel neural provider selection.

**Exit criteria:** a real browser test moves and rotates a brick, rejects a collision, commits a legal candidate, preserves a locked sibling, updates inventory, and undoes the entire transaction. The test must assert source geometry and server interactions, not only badge visibility.

### Milestone 3 — Make the local application distributable and recoverable

Implement bounded admission, stage deadlines, durable job recovery, retention, explicit local security boundaries, exact model snapshot resolution, packaged UI resources, and complete distribution notices. Remove personal-machine assumptions from defaults.

**Exit criteria:** install from a wheel outside the repository; start the Studio; complete an offline build; restart during a job; reconnect and retrieve the defined outcome; verify the exported artifact with the original profile/policies; demonstrate a bounded cancellation and concurrency envelope.

### Milestone 4 — Requalify quality and performance honestly

Correct the benchmark criteria and labels, add the reproduced defects to permanent regression tests, and run platform-specific release jobs. Then invest in better language understanding, broader organic shapes, photographic camera fitting, and real-photo fidelity.

The order is deliberate: expanding generation breadth before fixing transaction and certification integrity would increase the number of situations in which the UI can give a misleading guarantee.

## 11. Validation record

### 11.1 Automated checks

Checks used installed dependencies; no dependency upgrade or application-source fix was made during this review. Test totals below overlap where focused reruns cover tests already reached by the broad run.

**All 43 collected Python tests completed successfully at least once across the broad run and focused runs.** This is not an uninterrupted full-suite pass: the initial sandboxed run aborted in a native MLX import. The isolated model test and remaining backend tests passed outside the sandbox, as did the separate browser journey. The frontend's four tests, production build, and Ruff also passed. These positive results coexist with the seven reproduced defects because the current tests do not cover those failure cases.

| Check | Result |
| --- | --- |
| `frontend: npm test` | **PASS:** 4 tests in 1 file. |
| `frontend: npm run build` | **PASS:** TypeScript check and Vite production build; main JS chunk 776.06 kB, 209.64 kB gzip; Vite warned about a chunk exceeding 500 kB. |
| `.venv/bin/ruff check src tests benchmarks scripts --output-format concise` | **PASS.** |
| Stage A contracts/policies | **PASS:** 7 tests in 1.30 s. |
| Server + Stage B + Stage C focused run | **PASS:** 14 tests in 92.22 s. |
| Full Python suite (`pytest -q`, 43 collected) | **Interrupted:** 33 passing test completions, then native abort/exit 134 while importing MLX in the optional Qwen test. No complete single-run pytest summary. |
| Isolated cached Qwen/MLX test, outside sandbox | **PASS:** 1 test in 38.47 s. |
| Remaining Stage F/G tests, outside sandbox | **PASS:** 6 tests in 107.38 s, including Route B, CLI export/verification/editing, and ten sequential jobs. A prior sandboxed attempt completed two tests before another native MLX import abort through Transformers. |
| Separate browser journey | **PASS:** 1 test in 52.80 s, covering the existing three UI journeys with a temporary localhost server and headless Chromium. |
| Wheel build and inspection | **Build passed; packaging gaps found:** 106 files, no frontend assets, only root MIT license in notice/license paths. |
| Frozen benchmark fixture hashes | **PASS:** all 3 match. |
| Root and packaged model provenance JSON | **PASS:** byte-identical. |

### 11.2 Targeted reproduction outcomes

| Probe | Observed result | Finding |
| --- | --- | --- |
| Two coincident `3001.dat` lines, warm sync, table friction | `num_parts=1`, `collision_skips=1`, `is_stable=true` | F01 |
| Red one-brick certificate supplied with yellow assembly and matching yellow MPD | Gate passes, certificate remains red | F02 |
| Inject failure only into Route A's final reseal outcome | `SUCCEEDED`, MPD delivered, no provenance manifest | F03 |
| Move one instance of a definition referenced at X=0 and X=100 | Positions become X=20 and X=120 | F06 |
| Existing `inst_00000` plus an untagged line, run frontend stamper/parser | Duplicate-ID exception | F07 |
| Coordinator pipeline sleeps 100 ms under 10 ms budget | `SUCCEEDED` | F09 |
| Recreate coordinator with completed job's on-disk directory | `get_job(old_id)` returns `None` | F10 |

The Python probes exercised real kernel placement/certification where relevant; the timeout/recovery probe used an injected trivial pipeline to isolate coordinator semantics. The TypeScript probes executed the real parser/serializer modules. Vite's incidental HMR listener was denied by the sandbox during that module-loading probe; both parser/serializer probes nevertheless completed and produced the results above. This environment message is not counted as an application defect. The separate browser journey was run with the permission needed to start its temporary localhost server and headless browser. The MLX aborts were not reproduced in the corresponding unrestricted runs, which supports an environment-dependent interpretation rather than a failed application assertion. Native accelerator checks should run in separately supervised test processes so an import abort cannot discard an otherwise useful suite summary.

### 11.3 Regression tests to add

- Certificate substitution across part, colour, pose, grounding, and trace; final-gate failure must block delivery.
- Collision/unknown/continuous-pose imports must not certify a reduced scene.
- Concurrent jobs, stale results, cancel-before-commit, crash recovery, and deadline exhaustion during heavy work.
- Finite-inventory edits/repair/undo and catalog/foundation policy propagation through every UI path.
- Repeated/nested MPD definitions, partial tagging, malformed matrices, metadata preservation, and bounded expansion.
- Real browser drag/rotate/snap with exact MPD assertions, including locked siblings and error handling.
- Named SSE progress, reconnection, and cleanup; viewport lifecycle/resource disposal.
- Exact approved model revision loading and explicit deterministic fallback reporting.
- Source-photo comparison independent of the reconstructed target, including post-repair metric recomputation.
- Clean installed-wheel Studio startup and independent artifact verification outside the checkout.

## 12. Final judgment

The project has enough real implementation to justify continued investment. Its combination of standard LDraw interchange, deterministic compilation, inventory-aware generation, and kernel verification is coherent and useful.

The immediate engineering task is to make those components enforce the same scene, constraints, and revision from input through editing to final delivery. Closing the reproduced integrity defects and the disconnected UI/runtime paths would materially strengthen the project. Until then, the repository should describe itself as an experimental local generative Studio with specific qualified paths, and reserve broader certification and release claims for tests that exercise the complete application boundary.
