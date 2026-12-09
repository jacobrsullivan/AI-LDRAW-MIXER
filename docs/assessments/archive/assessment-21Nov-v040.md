# AI-LDRAW-MIXER v0.4.0 — independent engineering assessment

**Assessment date:** 2026-11-21  
**Reviewed commit:** `13084b2480c59a40cd0fda891c2f6c9ded25821a` (`13084b2`)  
**Scope:** Current checkout, including first-party Python, Studio frontend, relevant vendored kernel/verifier boundaries, tests, packaging, benchmarks, and repository knowledge base.  
**Method:** Source inspection, existing automated checks, and targeted executable probes. No application-source fixes or dependency upgrades were made. This assessment and its documentation-index entry are the intended repository changes.

## 1. Judgment

The project contains a substantial working implementation, and v0.4.0 materially improves on the [20 November assessment](assessment-20Nov.md). The central delivery helper now withholds failed artifacts; certificate records are compared with the assembly; warm reconstruction diagnoses colliding and unsupported parts; the browser has real transform wiring and copy-on-write editing; jobs and events survive restart; and the wheel includes the Studio bundle.

However, the claim that all certification, concurrency, and distribution concerns are closed is too broad. This review reproduced failures at the seams between those improvements:

- The final gate accepts exported coordinates that the strict importer rejects.
- Imported-edit verification accepts missing traces, a wrong catalog digest, and an unsupported certificate schema.
- A self-consistent but incorrect inventory ledger passes standalone verification.
- Two concurrent first builds for an absent scene both commit successfully.
- Browser verification state survives some policy changes and invalid-source edits, and Undo can restore an old verification badge under a different kit.
- CLI edits silently switch to open-catalog stock unless a preset is supplied again; a valid spare-bin artifact cannot be independently re-verified from its emitted bundle.
- WebSocket origin validation accepts attacker-controlled lookalike hostnames.

**Recommended release posture:** Continue treating this as a capable experimental local Studio with qualified workflows. Before strengthening the “every build and edit,” “independent replay,” and “zero overruns” guarantees, close the P1 findings below and qualify the complete build → edit → export → verify lifecycle under the same scene and constraint context.

This is an engineering assessment of the implemented contracts. Passing a rigid-brick static-equilibrium model is not evidence of physical testing, wear resistance, dynamic mechanism safety, or unrestricted real-world buildability. The repository's explicit exclusions for functional motion, hybrid scenes, and full 360° photo reconstruction are useful and should remain prominent.

## 2. Evidence and coverage

The starting worktree was clean. The review read the repository `AGENTS.md`, `.kb/INDEX.md`, relevant architecture/operations/investigation documents, the previous audit and remediation plan, and the implementation behind the principal user journeys. No GitHub service or local network hardware access was needed.

Source-size measurements at the reviewed commit:

| Area | Files measured | Lines |
| --- | ---: | ---: |
| First-party Python, `src/` | 43 `.py` | 15,170 |
| Frontend, `frontend/src/` | 34 `.ts` / `.tsx` | 8,275 |
| Python tests | 17 `.py` | 4,334 |
| Vendored kernel | 42 `.py` | 53,530 |

These are scope indicators, not a claim that every vendored algorithm received a mathematical audit. Review emphasis was on observable contracts, cross-layer consistency, and what the release evidence actually establishes.

The execution environment was macOS 26.7.2 on arm64, Python 3.12.13, Node 24.18.0, and npm 11.16.0, using installed dependencies. Source references below identify files and relevant line numbers at `13084b2`; they will move as fixes land.

Evidence labels:

- **Reproduced:** Executed against real repository functions, the CLI, or the in-process ASGI/WebSocket application.
- **Isolated reproduction:** Injected a simple pipeline or captured a request to isolate coordinator/CLI semantics; does not claim a full generative journey was run for that probe.
- **Source-confirmed:** Directly supported by the inspected control flow, with any untested consequence stated separately.

The full validation record is in §8. Existing benchmark JSON is historical evidence unless explicitly identified as rerun. This review did not rerun the standalone full MARC and seven-ablation runners or conduct a new real-photo/model-quality study.

## 3. Architecture and implementation quality

### 3.1 What is coherent

The main decomposition is appropriate for this problem:

1. [Contracts and routing](../../../src/mixer_architect/contracts.py) distinguish generation routes, stock modes, locality, catalog policy, foundation assumptions, certification profiles, and budget limits.
2. [Route A](../../../src/mixer_architect/dsl/llm_synthesizer.py) converts intent into a typed DSL, checked CSG, and a bounded portfolio of quantized candidates. Deterministic macros provide useful reproducibility; the optional local VLM genuinely participates in selection and can emit a limited freeform DSL.
3. [Route B](../../../src/mixer_architect/perception/field_adapters.py) has implemented mesh conditioning and image-to-relief pathways. Separating foreground coverage from material opacity and checking post-repair metrics are sound choices.
4. [Inventory accounting](../../../src/mixer_architect/inventory_ledger.py) tracks colored lots and distinguishes total stock from additional spare stock. Policy-filtered inventory is passed into realization, not merely reported afterward.
5. [Artifact delivery](../../../src/mixer_architect/verification/artifact_delivery.py) makes successful output dependent on a passing final gate and a provenance manifest.
6. [Studio sessions](../../../src/mixer_studio_server/ws_session.py) provide warm solver state and serialized trial mutation; the frontend preserves instance identity and forks shared definitions for instance-only edits.

The [independent verifier](../../../vendor/topo_brick/evaluation/independent_verifier.py) performs substantive work: schema/catalog checks, inventory checks, fine CSG collision checks, operation replay, and a separate equilibrium formulation. Its existence is a strength. The imported-edit branch bypassing that verifier is consequently more significant than a missing cosmetic check.

### 3.2 The main structural weakness: competing authorities

The same conceptual state is represented repeatedly:

- Python's world-instance parser, the kernel's MPD flattener, and the frontend parser each interpret MPD independently.
- The strict scene reconstructor validates poses, but UC5 still contains a separate reconstruction loop that rounds translations and selects the nearest cubic rotation without applying the strict tolerance checks.
- The final artifact gate uses another rounded signature comparison.
- Warm sessions, `SceneRevisionStore`, browser revisions, verification metadata, and job results each carry overlapping scene state.
- Inventory and foundation/catalog policies live outside the browser's geometry revision and outside much of Undo history.

The duplicated logic explains several findings below. Adding one more assertion at each call site will be less durable than introducing a shared validated scene representation and a transaction identity covering both geometry and constraints.

### 3.3 Generation breadth and performance should remain qualified

The catalog's 16,085-part retrieval universe is not equivalent to equal synthesis quality across all those parts. Much of the public text path is controlled macro/parameter synthesis, and the image path uses a fixed 14 × 15 foreground grid with bounded relief thickness and a grounding keel. These are useful practical approximations, but broad “open-domain” or arbitrary-photo claims need a wider independent evaluation.

The portfolio path is predominantly synchronous candidate evaluation; `map_candidates_parallel()` exists in the scheduler and is exercised by worker benchmarking, but is not called by `planner/portfolio_search.py`. Do not interpret the presence of a spawn-worker abstraction as proof that normal Studio portfolios execute in parallel.

Warm `<25 ms` measurements should be labeled by operation, scene size, cache state, foundation policy, and whether a real solver was used. The implementation distinguishes `SOLVER_CERTIFIED` from `DIRECT_GROUNDED_PLUMB_ESTIMATE`, which is good. Cold reconstruction, HTTP scheduling, browser rendering, and concurrent model inference are different latency envelopes.

## 4. Prioritized findings

**P1** means correctness, trust, or a supported security boundary should be fixed before asserting broad release guarantees. **P2** means a material workflow, operational, or evidence gap. No P0 finding is asserted.

| ID | Priority | Finding | Evidence |
| --- | --- | --- | --- |
| N01 | P1 | Final gate does not enforce the strict exported-geometry contract | Reproduced |
| N02 | P1 | Imported-edit certificates bypass independent schema/catalog/trace checks | Reproduced + source |
| N03 | P1 | Ledger and provenance checks do not bind all claimed artifact contents | Reproduced |
| N04 | P1 | Scene CAS has an absent-scene overwrite hole; sync is not transactional | Isolated reproduction + source |
| N05 | P1 | Browser verification is not bound to the complete current context | Reproduced |
| N06 | P1 | CLI edits drop finite inventory by default | Isolated reproduction + source |
| N07 | P2 | Spare-bin edit bundles cannot reproduce successful verification | Reproduced |
| N08 | P1 | WebSocket origin check accepts hostname prefixes | Reproduced |
| N09 | P2 | Authenticated Studio server has no matching browser authentication flow | Source-confirmed |
| N10 | P2 | Deadlines and retention are weaker than the operational claims | Reproduced + source |
| N11 | P2 | Photo release gates do not gate photo fidelity or qualify real photos | Source-confirmed |
| N12 | P2 | Quick-start and knowledge-base instructions diverge from implementation | Reproduced + source |

### N01 — Export validation accepts geometry rejected by strict reconstruction

**Locations:** [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), lines 308–370; [scene_reconstructor.py](../../../src/mixer_architect/scene_reconstructor.py), lines 79–142; [full_orchestrator.py](../../../src/mixer_architect/full_orchestrator.py), lines 193–236; [identity_and_locks.py](../../../src/mixer_architect/identity_and_locks.py), lines 152–178.

A real one-brick assembly was exported through `AssemblyState.to_ldraw_mpd()` and passed the baseline gate. Changing its type-1 X coordinate by **0.4 LDU** produced:

```text
Final artifact gate: passed=True, reasons=()
Strict reconstruction: is_complete_and_valid=False
Off-grid leaf IDs: ['inst_00000']
```

The gate rounds MPD translations to integers before comparing them with the assembly, whereas strict import uses a 0.05-LDU tolerance. Its module header actually advertises a wider 0.5-LDU bound: this is a conflicting contract as well as an implementation mismatch. UC5's separate reconstruction loop also rounds positions and picks the nearest rotation without rejecting the deviation. A follow-up through the real public pipeline, editing two imported gray bricks at X=0.4 with `add red turret cap`, returned `SUCCEEDED`; the delivered MPD then failed strict reconstruction.

A second probe inserted a type-3 triangle inside the model block. Both the gate and strict reconstruction accepted the file as the unchanged one-brick scene: unsupported inline geometry was outside their accounting. This establishes an acceptance gap, not a claim that the Studio renders that triangle. External LDraw consumers can interpret a richer file than the certified leaf-only model.

**Remediation:** Make exported MPD pass the same strict validation as imported MPD before equality checks. Define and enforce the supported LDraw grammar: reject unsupported inline/custom geometry, or explicitly account for it. Compare canonical poses only after validating residuals against the documented tolerance.

**Acceptance test:** A valid kernel-exported control passes; ±0.4-LDU edits, non-cubic transforms, inline geometry, and custom definitions masquerading as catalog parts fail with explicit unsupported/pose errors. Exercise CLI verification and all edit paths, not only warm `/sync`.

### N02 — Imported-edit verification accepts missing or invalid certificate evidence

**Locations:** [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), lines 125–181 and 228–305; [full_orchestrator.py](../../../src/mixer_architect/full_orchestrator.py), repair gate around line 370, submodel gate around line 669, and frontier gate around line 877.

A real total-stock UC5 edit succeeded and its emitted artifact verified. With geometry unchanged, each of these independent certificate mutations still passed the final gate under `CERT_IMPORTED_EDIT_STATIC`:

```text
execution_operations = []       -> passed=True
catalog_sha256 = '0' * 64       -> passed=True
schema_version = '999.0.0'      -> passed=True
```

`verify_certificate_independently()` runs only when `verify_seq` is true, which excludes imported edits. The replacement delta branch runs only if it discovers delta IDs. Missing operations cause no failure; the deserialized path only recognizes operation lists shorter than the final part count. It reconstructs a presumed base from final parts minus trace IDs rather than authenticating the actual before-scene. Repair and submodel replacement do not pass the explicit delta trace used by the frontier-addition path.

The gate still invokes the production kernel's static checks. The finding is **not** that an arbitrary unstable assembly necessarily passes. It is that “independent verification” and “delta-trace replay” are not established for these accepted artifacts.

**Remediation:** Give imported edits an explicit artifact schema containing a bound before-scene, typed delta operations, retained identities, and expected final state. Always validate schema/catalog/evidence integrity; run independent static verification even when full historical build-order claims are intentionally excluded. A missing required delta must be a failure, not an inferred no-op.

**Acceptance test:** Removing or corrupting the trace, changing the base, introducing unknown operation IDs, changing the catalog digest, and supplying an unsupported schema all fail. Include repair, replacement/removal, and frontier-addition artifacts.

### N03 — Conservation arithmetic is not enough to bind the ledger or provenance

**Locations:** [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), lines 381–409; [cli.py](../../../src/mixer_architect/cli.py), lines 419–494.

After a real finite-stock edit used two red `3004` bricks, changing the emitted bundle's ledger to `used['3004:4']=1` and `remaining['3004:4']=1` left the arithmetic conserved but made it inconsistent with the two bricks in the MPD. CLI verification still returned exit code 0 and `passed=true`.

The gate checks `used + remaining == usable` and checks MPD usage against available stock. It does not require the report's `used` counts to equal actual scene usage or the defined edit delta. This allows a wrong inventory report even when the actual model remains within stock.

Separately, replacing `provenance_manifest.certificate_artifact_sha256` with 64 zeroes in an otherwise valid core-build bundle also passed CLI verification. The CLI checks MPD hashes but does not compare all the stored certificate, sidecar, and inventory digests. Re-sealing a new manifest inside the gate does not validate the old manifest's integrity.

**Remediation:** Recompute and compare every promised digest, validate sidecar/revision consistency, and derive the expected ledger from the final scene plus a bound edit baseline. Preserve the distinction between consistency hashes and cryptographic authenticity; hashes alone do not authenticate who created an artifact.

**Acceptance test:** A one-count `used`/`remaining` rebalance and individual certificate, sidecar, inventory, and provenance mutations fail while the unchanged bundle passes.

### N04 — Revision authority is incomplete for first commits and interactive sync

**Locations:** [identity_and_locks.py](../../../src/mixer_architect/identity_and_locks.py), lines 340–385; [coordinator.py](../../../src/mixer_architect/coordinator.py), lines 323–336 and 451–483; [ws_session.py](../../../src/mixer_studio_server/ws_session.py), lines 109–153; [StudioViewport.tsx](../../../frontend/src/components/StudioViewport.tsx), lines 123–190.

Two asynchronous jobs were submitted for the same absent scene using an injected successful pipeline. Both captured `expected_base_revision=None`; both returned `SUCCEEDED`. The second overwrote the first because an existing scene is compared only when the expected revision is non-null. A direct store probe also returned `True, True` for two commits that both expected absence.

An independent probe synced a populated scene and then an empty scene. Warm physics correctly reported `EMPTY_SCENE`, but the authoritative store retained the previous revision because sync updates it only when leaves exist.

More generally, `/sync` has no expected-revision field and calls unconditional `initialize_scene()`. The viewport uses that mutating endpoint to validate a trial before committing it locally, then may restore an old snapshot on rejection. Out-of-order requests can therefore replace server authority independently of job CAS. This last race is source-confirmed; an exhaustive browser interleaving test was not performed.

**Remediation:** Represent “expect absent” distinctly from “no concurrency check”; use CAS for creation and updates. Separate non-mutating trial validation from committed sync. Empty scenes and constraints must advance transaction identity. Tie responses and browser commits to the revision on which they were evaluated.

**Acceptance test:** Exactly one concurrent first build commits. Clear-scene, Undo, rejected trials, delayed sync responses, and job completion preserve the latest accepted scene without overwriting it.

### N05 — Verification badges survive changes to what was verified

**Locations:** [useStudioStore.ts](../../../frontend/src/state/useStudioStore.ts), lines 249–264, 317–328, 375–384, and 540–588; [InventoryLedgerPanel.tsx](../../../frontend/src/panels/InventoryLedgerPanel.tsx), badge computation near the start of the component.

Executable probes used the actual bundled Zustand store:

1. Start with equal `sceneRevision` and `verifiedSceneRevision`; change foundation/catalog policy. Both revisions remain equal.
2. Start verified, make an edit, select the 150-piece kit, then Undo. The active kit remains the 150-piece kit while the old verified revision is restored.
3. Start verified, introduce duplicate instance tags. `loadMPDScene()` returns false and preserves the invalid raw text, but also preserves both old revision fields. With a previous non-null inventory report, the inventory badge's revision predicate can still indicate verification.

The parser has another mismatch: malformed type-1 lines become `OTHER` rather than parse errors in the frontend, whereas the backend rejects malformed type-1 records. The probe replacing a valid line with `1 BAD LINE` was accepted by the frontend parser. Warm physics failures can then leave stale status because errors are swallowed.

**Remediation:** Bind verification to geometry **and** inventory, foundation, catalog, and other relevant constraints. Invalidate on every input or parse-state change. Either restore the entire context in Undo/Redo or deliberately invalidate verification when historical geometry is restored under a different context. Align parser rejection rules.

**Acceptance test:** Policy changes, kit changes followed by Undo/Redo, duplicate tags, truncated records, nonfinite numbers, and failed sync never leave a current green verification badge.

### N06 — CLI edit silently drops finite stock

**Location:** [cli.py](../../../src/mixer_architect/cli.py), lines 325–379.

`edit` reads the previous bundle and restores its foundation/catalog policy. It constructs `InventoryInputSnapshot(mode='OPEN_CATALOG')` whenever `--inventory-preset` is omitted, regardless of the prior bundle's finite inventory.

An isolated CLI request-capture probe supplied a prior bundle marked `FINITE_COLORED`, invoked `edit` without an inventory option, and observed `inventory_mode='OPEN_CATALOG'`. The generation function was replaced only to inspect the constructed request; no claim is made that this capture-only probe generated an overrun.

The practical consequence is clear from the source: the documented build → edit sequence can lose the user's stock constraint while still producing a successfully certified result under the new unlimited-stock policy.

**Remediation:** Persist a reusable inventory input/context in the artifact and inherit it on edit. Make an intentional switch to open catalog explicit. Define inheritance for model/locality policies and locks as well.

**Acceptance test:** Build with finite stock, edit without repeating inventory flags, and assert that the same total/spare semantics and colored limits survive into the request, output ledger, and verification bundle.

### N07 — A valid spare-bin edit fails standalone verification

**Locations:** [cli.py](../../../src/mixer_architect/cli.py), bundle writer lines 66–109 and verify call lines 480–491; [final_artifact_gate.py](../../../src/mixer_architect/verification/final_artifact_gate.py), lines 186–193 and 384–395.

A real edit retained two `3001:71` bricks and added two `3004:4` bricks from a spare-only inventory (`is_total_stock=False`). Generation returned `SUCCEEDED`. Writing the standard CLI artifact bundle and running `verify` returned:

```text
passed=false
INVENTORY_LEDGER_OVERRUN: exported .mpd uses 2x '3001:71' > usable 0
```

The in-memory gate adds retained-stock counts from `before_edit_mpd_text`. The bundle does not preserve that baseline, and CLI verification does not supply it. The valid imported bricks consequently look like a stock overrun after export.

**Remediation:** Serialize a verifiable retained-stock/base-scene context and use the same accounting rules during generation and standalone verification. Do not solve this by simply weakening stock checks.

**Acceptance test:** Both total-stock and spare-stock edits round-trip through serialization and a fresh-process verifier; removing or altering the retained baseline fails.

### N08 — WebSocket origin validation accepts lookalike hosts

**Location:** [ws_session.py](../../../src/mixer_studio_server/ws_session.py), lines 449–470.

The unauthenticated loopback WebSocket guard uses string prefixes rather than parsed host equality. In-process WebSocket handshakes were accepted for all three origins:

```text
http://localhost.evil.example
http://127.0.0.1.evil.example
http://test-attacker.example
```

Each connection could send a message and receive a protocol response. The arbitrary test-host prefix is present in production code. The HTTP middleware's hostname parsing does not protect WebSocket traffic.

This demonstrates a server-side cross-origin acceptance defect. The probe did not attempt exploitation from an external website; browser local-network protections may add restrictions, but should not be the server's trust boundary.

**Remediation:** Share one parsed, exact origin policy across HTTP and WebSocket entrypoints. Keep test-only origins explicitly scoped to tests. Preserve authenticated LAN behavior and test IPv4, IPv6, allowed ports, malformed URLs, and lookalike hostnames.

**Acceptance test:** All three origins above are rejected before accepting the socket; legitimate configured origins and authenticated connections continue to work.

### N09 — Authenticated server mode is not usable by the shipped browser flow

**Locations:** [app.py](../../../src/mixer_studio_server/app.py), lines 170–179; [ws_session.py](../../../src/mixer_studio_server/ws_session.py), lines 454–460; [StudioApp.tsx](../../../frontend/src/StudioApp.tsx), lines 28–35 and API calls; [GenerativeArchitectPanel.tsx](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) and [SubmodelTreePanel.tsx](../../../frontend/src/panels/SubmodelTreePanel.tsx).

The server requires a Bearer token on API requests when configured. WebSockets accept a token header or query parameter. The frontend has no token-entry/session bootstrap or shared authenticated transport: its fetch calls send only content type, EventSource URLs carry no authenticated session, and the WebSocket URL has no token.

Consequently the advertised `--allow-lan --auth-token` mode serves the shell but the browser's API calls lack credentials. This is source-confirmed; a full authenticated-browser journey was not run.

**Remediation:** Implement one deliberate browser authentication flow covering fetch, SSE, WebSocket, and asset requests. Prefer a session design that avoids scattering bearer secrets through URLs and components. Add an authenticated Studio E2E journey.

### N10 — Execution limits and durable retention are only partial

**Locations:** [coordinator.py](../../../src/mixer_architect/coordinator.py), lines 215, 298–312, 394–449 and 509–529; [app.py](../../../src/mixer_studio_server/app.py), `UploadMediaStore` lines 47–93 and size guard lines 150–158.

Confirmed behaviors:

- A 300-ms injected async stage with a 10-ms job budget took **303 ms** and only then returned `NO_CERTIFIED_RESULT_WITHIN_BUDGET`. The late-result rejection is correct; it is not execution termination. Real synchronous stages run through `asyncio.to_thread`, and queue waiting occurs before the context clock starts.
- With `max_retained_jobs=8`, twelve sequential injected jobs left nine job records and twelve `_tasks` entries. Eviction happens at submission, not finalization, and completed task entries are never removed. The probe establishes unbounded task-index growth, not a measured large-payload memory leak.
- Recreating `UploadMediaStore` against its existing directory made a previous upload ID return 404 while its file remained on disk. Cleanup iterates only the in-memory registry, so restart orphans are not covered by TTL eviction.

Additional source-confirmed limits: the HTTP size guard trusts `Content-Length` rather than counting streamed bytes; the 25-MiB decoded-media limit is inconsistent with a 26-MiB JSON envelope after base64 expansion. The warm WebSocket handler performs synchronous solver/reconstruction work directly inside its async receive loop. These were not load-tested in this review.

**Remediation:** Document separate queue, stage, and total deadlines; supervise heavy work in cancellable processes where bounded interruption is required. Reap task entries, evict at finalization, persist or reconcile upload metadata, enforce streamed size limits, and move blocking WebSocket work off the event loop with appropriate session serialization.

**Acceptance test:** Slow/hung work and cancellation have measured bounds; retention plateaus over many jobs/restarts; orphan files are reclaimed; oversized chunked input is rejected; one heavy WebSocket request does not stall unrelated clients.

### N11 — Photo certification gates do not establish photo fidelity

**Locations:** [run_marc_suite.py](../../../benchmarks/run_marc_suite.py), lines 450–512 and 583–600; [field_adapters.py](../../../src/mixer_architect/perception/field_adapters.py), lines 109–131 and 290–342.

MARC-4B selects one synthetic subject from each shape family, renders it to a 192 × 192 PNG, and runs the image pipeline with `LocalityPolicy.OFFLINE`. This is a useful end-to-end image-path regression, but it does not qualify the cached BiRefNet/depth-model route or independently collected photographs. The output key `MARC_4B_real_image_pipeline_holdout` is especially easy to overinterpret.

The release boolean requires all six images to certify with zero overruns, but imposes **no minimum source-photo IoU and no maximum source-photo color error**. All six physically valid models could have very poor likeness while this part of the release gate remained green.

Ablation 6 also compares the direct field with an explicitly simulated 8 × 8 coarse atlas and seam blur, not a production UV exporter. Its recorded advantage supports that particular synthetic comparator, not a general conclusion about all UV workflows.

**Remediation:** Keep deterministic synthetic regressions, label them precisely, and add immutable real-photo inputs, independent masks/camera annotations where appropriate, per-item results, predeclared fidelity thresholds, and provider-specific qualification. Include renderer coverage/fallback rates in the pass conditions when claims require actual `.dat` geometry.

### N12 — Operational documentation is not yet an executable specification

**Locations:** [README.md](../../../README.md), Quick Start; [cli.py](../../../src/mixer_architect/cli.py), lines 180–230 and 263–289; [contracts.py](../../../src/mixer_architect/contracts.py), lines 710–770; [.kb data model](../../../.kb/architecture/data-model.md) and [SRE guide](../../../.kb/operations/sre-best-practices.md).

The README's finite-kit build command uses `--inventory <json-file>`. Executing it produced `No such option: --inventory`; the actual command exposes `--inventory-preset`. The README's model “pre-download” command omits `--download`, while `models setup` defaults to dry-run.

The knowledge base describes `MIXER_STATE_DIR`, `/tmp/ai_ldraw_mixer_state`, `idempotency.json`, and `revisions.json`. The implementation instead uses `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR`, per-job directories containing `request_meta.json`, `status.json`, `result.json`, and `events.jsonl`, and an in-memory scene revision store. The model resolver also searches the application data root rather than treating arbitrary `HF_HOME` as its lookup authority.

These are practical setup/recovery errors, despite the documents being marked `current`. Smaller toolchain drift also exists: some indexes mention Three.js 0.168/TypeScript 5.6 while the package declares Three.js 0.179/TypeScript 5.7.

**Remediation:** Run documentation commands as smoke tests, derive capability/version details from authoritative configuration, and correct the storage/recovery runbook. Reserve `last-verified` for statements actually checked against implementation.

## 5. What the previous remediation did and did not establish

The previous audit's findings should not simply be reopened wholesale. Several fixes are concrete:

| Area from the previous audit | Current evidence | Remaining qualification |
| --- | --- | --- |
| F01: silently reduced warm reconstruction | Strict reconstruction records rejected leaves and warm status fails closed | Final export and UC5 do not consistently use the same strict rules; N01 |
| F02/F03: substituted certificates and ignored final-gate failure | Triple record comparison and centralized delivery gate exist; regression tests target them | Imported profile, ledger equality, and stored hashes remain incomplete; N02/N03 |
| F04: concurrent job overwrite | Non-null revision CAS and client stale-result guard exist | Absent-scene CAS and unconditional sync remain; N04 |
| F05/F06/F07: constraints, shared instances, identity | Centralized UI inputs, copy-on-write serializer, reserved-ID stamping | Context-aware history and CLI inheritance remain; N05/N06 |
| F08/F12/F14: interaction, SSE, disposal | Transform handlers, default SSE frames, explicit disposal and lifecycle tests | Network failure and stale-response behavior need adversarial UI coverage |
| F09/F10: admission and recovery | Queue capacity, late-result rejection, terminal-job recovery | Hard execution bounds, task cleanup, upload recovery, and scene authority persistence remain partial |
| F11/F17: provider use and pinning | Public route can invoke local MLX; exact snapshot/config validation exists | Test isolation and full weight/code-file integrity are separate concerns |
| F15: photograph metrics | Source-image comparison and post-repair recomputation exist | Synthetic offline inputs and missing fidelity thresholds limit release conclusions; N11 |
| F16/F18/F19: security, wheel, standalone verify | Raw HTTP paths blocked; packaged UI and notices present; core round-trip test exists | WebSocket origin, browser auth, imported evidence, and spare-stock round-trip gaps remain |

The lesson is that a regression test proving the original exploit is fixed does not prove the broader invariant suggested by its name.

## 6. Testing, packaging, provenance, and maintainability

### 6.1 Test depth is useful but uneven

The suite combines unit tests, large multi-case integration tests, release benchmarks, cached-model checks, packaging checks, and browser journeys under a small number of pytest functions. Test counts therefore understate work performed but also hide which boundary cases are absent. A claim such as “61 tests passed” should be accompanied by the environment, skips, and the exact release contract covered.

The frontend has eight tests. They cover useful MPD/history behavior and viewport lifecycle wiring, but do not cover policy-bound certification, failed parses after verification, authenticated transport, or delayed-response races. The lifecycle test passes while emitting React `act(...)` warnings and attempted localhost fetch errors; it should mock the transport and run with a correctly configured React test environment.

A sandboxed full Python run aborted natively during MLX import through a coordinator-triggered public pipeline. The isolated optional-model test already probes accelerator availability, but that protection does not cover every public-path import. Native aborts cannot be caught by Python `except Exception`. Qualify accelerator tests in supervised processes and make CPU-only test runs deterministic about whether cached models may activate.

### 6.2 Packaging is improved; the install test has a narrower meaning

A fresh frontend build was byte-identical to the committed `static_ui` bundle. The wheel configuration includes the UI and license/data notices, and the out-of-tree test checks package import origins.

However, [the wheel test](../../../tests/remediation/test_m3_packaging_recovery_security_and_provenance.py), lines 288–319, installs with `--no-deps` and adds the parent environment's site-packages through a `.pth` file. This is a useful packaged-resource test; it does not establish a clean dependency resolution/install on a new machine. Add a separate locked clean-install job on supported macOS and Linux targets.

The frontend's main production chunk is 825.70 kB (223.20 kB gzip), with Vite's >500-kB warning. Lazy-load the editor and secondary panels if startup measurements justify it. The bundled Monaco wrapper's runtime assets also deserve an explicit fully offline browser test; this review did not establish offline editor readiness.

No tracked GitHub Actions workflow was present in this checkout. This does not prove no external CI exists. It does mean repository statements that checks are “enforced by CI” are not supported by a visible workflow definition here.

### 6.3 Provenance has useful controls but should describe their exact coverage

Root and packaged model lockfiles are byte-identical, and all three frozen fixture digests match their recorded values. The provider resolver selects a pinned snapshot directory and verifies `config.json`. It does not hash every weight or remote-code file. Describe this as pinned snapshot/config verification unless a complete file manifest is added.

The attribution-only wheel builder stages a copy and strips catalog records rather than editing the working checkout, which is a sound packaging approach. Its release evidence should include inspection of the built wheel's catalog contents and imports; this review assesses that technical filtering mechanism, not the legal interpretation of the licenses.

### 6.4 Refactoring priorities

The 1,139-line `full_orchestrator.py` contains generation orchestration, imported reconstruction, repair, submodel replacement, inventory reconciliation, identity handling, and artifact construction. Extract those into operations sharing one validation/transaction boundary. Keep the independently implemented verifier independent, but eliminate accidental duplication among production adapters.

Similarly, centralize browser job submission, polling/SSE lifetime, authentication, error reporting, and revision guards. Several components implement their own versions, creating different timeout and policy behavior. Avoid using “offline unit environment” fallbacks in production interactive-validation code: [StudioViewport.tsx](../../../frontend/src/components/StudioViewport.tsx), lines 179–190, commits the edit after an HTTP failure or exception. An offline edit can be a supported feature, but it must be explicitly unverified and must not retain stale warm-physics assurances.

## 7. Recommended implementation sequence

### Step 1 — Repair the certification boundary

Address N01–N03 together. Introduce a validated scene object; define supported MPD syntax; apply one pose tolerance; bind certificate, inventory, sidecar, and provenance; define imported-edit evidence explicitly. Keep generation and standalone verification on the same contract.

**Exit criterion:** Every targeted geometry, trace, schema, catalog, ledger, and digest mutation in this assessment is rejected by both API delivery and fresh-process verification.

### Step 2 — Make scene edits and constraints one transaction

Address N04–N07. Include inventory/policy context in transaction identity. Separate trial evaluation from committed mutation, make first-create CAS exact, handle empty scenes, fix history invalidation, inherit CLI constraints, and persist the retained-stock baseline.

**Exit criterion:** Concurrent creation, delayed sync, clear-scene, Undo after kit changes, finite-kit CLI editing, and total/spare-stock export round-trips all preserve one consistent state.

### Step 3 — Complete the supported server modes

Address N08–N10. Share exact origin validation, add browser authentication, supervise bounded heavy work, and close retention/restart gaps. Test these modes through the actual browser and socket protocols.

**Exit criterion:** Lookalike origins fail, authenticated Studio journeys pass, interrupted work has bounded outcomes, and resource usage remains bounded across jobs and restarts.

### Step 4 — Requalify claims and documentation

Address N11/N12 and the testing limitations in §6. Keep current synthetic tests, add real-photo/provider qualification, set explicit fidelity thresholds, smoke-test quick-start commands, and record supported clean-install environments.

**Exit criterion:** Release prose is generated from or linked to reproducible evidence with honest scope, dates, provider modes, and skips.

## 8. Validation record

| Check | Result on 2026-11-21 |
| --- | --- |
| `.venv/bin/ruff check src tests benchmarks scripts` | **PASS:** no findings under configured Ruff rules. |
| `cd frontend && npm test` | **PASS:** 8 tests in 3 files; 461 ms reported duration. React `act(...)` and attempted localhost-fetch warnings remain. |
| `cd frontend && npm run build` | **PASS:** TypeScript checking and production build; main JS 825.70 kB / 223.20 kB gzip, with chunk-size warning. |
| Fresh `frontend/dist` versus packaged `static_ui` | **PASS:** every freshly generated file byte-matches its packaged counterpart. |
| `pytest --collect-only -q` | **PASS:** 61 tests collected. |
| Initial sandboxed `.venv/bin/pytest tests/ -q` | **INCOMPLETE:** native MLX import abort, exit 134, through a coordinator-triggered pipeline. No complete-suite result. |
| `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q`, with Metal/localhost access | **PASS:** 61 passed, no skips, in 1,017.15 s (16 min 57 s), including cached-model, browser, and out-of-tree wheel checks. |
| Frozen fixture SHA-256 checks | **PASS:** all 3 recorded hashes match. |
| Root versus packaged model provenance lock | **PASS:** byte-identical. |
| Assessment relative links and `git diff --check` | **PASS** at final review. |

The full-suite command used the real cached-model and browser environment and completed in one uninterrupted unrestricted run. The initial sandbox failure is recorded separately rather than classified as a failed application assertion. Green existing tests do not supersede the narrower counterexamples below.

### Targeted probe outcomes

| Probe | Control / mutation | Observed result |
| --- | --- | --- |
| Export geometry | Real one-brick kernel export | Gate passes |
| Export geometry | Shift one exported X coordinate by 0.4 LDU | Gate passes; strict importer rejects |
| Public UC5 path | Edit two imported bricks at X=0.4 | Returns `SUCCEEDED`; delivered MPD fails strict reconstruction |
| Supported syntax | Add inline type-3 triangle | Gate and strict reconstruction accept one counted brick |
| Imported artifact | Real total-stock UC5 edit and CLI verify | Both succeed |
| Imported artifact | Remove operations, change catalog hash, or change schema | Each mutation passes final gate |
| Ledger binding | Change two used red bricks to one used + one remaining | CLI verify exits 0, `passed=true` |
| Provenance binding | Replace stored certificate digest with zeroes | CLI verify exits 0, `passed=true` |
| Spare-stock round-trip | Real spare-only edit, standard bundle, CLI verify | Edit succeeds; verify reports retained-stock overrun |
| First-scene CAS | Two concurrent injected successful jobs | Both return `SUCCEEDED` |
| Empty-scene authority | Populated sync followed by empty sync | Warm state empty; store revision unchanged |
| UI policy/history | Policy changes; new kit then Undo | Old verified revision remains/restores |
| UI parse failure | Duplicate persistent tag after verified load | Invalid raw source retained; verified revision also retained |
| CLI stock inheritance | Capture `edit` request with prior finite bundle | New request uses `OPEN_CATALOG` |
| WebSocket origins | Three lookalike hosts in N08 | All handshakes accepted and protocol replies received |
| Deadline | 300-ms stage with 10-ms budget | Terminal rejection after 303 ms |
| Retention | Twelve sequential jobs, retention limit eight | Nine records, twelve task entries |
| Upload restart | Recreate store with existing uploaded file | ID returns 404; file remains |
| README command | `build --inventory ...` | CLI rejects unknown option |

Temporary probes and logs were kept outside the repository in `/private/tmp/ai-ldraw-assessment-20261121/` during the assessment. The commands and case construction below describe how to reproduce the important behaviors without depending on those temporary files.

### Minimal reproduction guidance

For the coordinate discrepancy, run from the repository root in the configured environment:

```python
from topo_brick.interface.ldu_frames import LDUFrame
from topo_brick.interface.port_manifold import AssemblyState
from mixer_architect.contracts import (
    CatalogLicensePolicy, CertificationProfile, FoundationPolicySpec,
    InventoryLedgerReport, ModelLicensePolicy,
)
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact

assembly = AssemblyState()
assembly.place_root_part("3001", LDUFrame(0, (0, 0, 0)),
                         is_grounded=True, color_id=4)
mpd = assembly.to_ldraw_mpd()
lines = mpd.splitlines()
for index, line in enumerate(lines):
    if line.startswith("1 "):
        tokens = line.split()
        tokens[2] = str(float(tokens[2]) + 0.4)
        lines[index] = " ".join(tokens)
        break
mutated = "\n".join(lines) + "\n"
ledger = InventoryLedgerReport(
    mode="OPEN_CATALOG", is_total_stock=False, supplied={},
    usable_under_policy={}, reserved={}, used={}, remaining={},
)
gate = verify_and_seal_final_artifact(
    assembly=assembly, exported_mpd_text=mutated,
    required_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
    expected_foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
    inventory_ledger_report=ledger,
    catalog_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    model_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
)
print(gate.passed, gate.reasons)  # True, () at reviewed commit
print(reconstruct_assembly_from_mpd_strict(mutated).is_complete_and_valid)  # False
```

For N02/N03/N07, use the two stacked gray `3001` imported-brick setup in `tests/architect/test_stage_e_v1_core_rc.py::test_transactional_uc5_imported_edit_cas_conflict_and_stock_accounting`, prompt `add red turret cap`, `OFFLINE`, and `TABLE_FRICTION_ONLY`. Use `{'3001:71': 2, '3004:4': 2}` with total-stock semantics, then `{'3004:4': 2}` with spare-only semantics. Write each result using `_write_cli_artifact_bundle()` and invoke the real Typer `verify` command. For certificate mutation checks, reconstruct the same final assembly from the modified certificate and call the final gate with that certificate override and the original ledger. Mutate one field at a time and retain an unchanged passing control.

For N04, inject an async pipeline that yields briefly before returning distinct successful MPDs. Submit two different request IDs for the same previously absent `scene_id` before awaiting either result. The injected result isolates coordinator semantics; it is not evidence of a certification bypass by the default pipeline.

For N05, import `useStudioStore` through the existing TypeScript tooling, load a scene with equal supplied revision and verified-revision values, then invoke the actual policy setters/history methods or load a duplicate-tag MPD. Inspect both revision fields, the active kit, and `parseError`. The probes exercised store logic, not a screenshot-based badge assertion.

For N08, construct `create_studio_server_app()` with a temporary coordinator directory and no token. With FastAPI `TestClient`, call `websocket_connect('/api/session/probe/live', headers={'origin': ...})` for each origin listed in N08 and send an unknown operation; receiving a protocol error reply demonstrates that the handshake was accepted. No external host is needed.
