# AI-LDRAW-MIXER architecture assessment

**22 November 2026 · Mixer 0.7.0 · local `main` at `d6af74c` · vendored topo_brick 5.2.1**

Mixer’s strongest architectural decision is to verify the **delivered LDraw document**. A generated assembly must survive export, strict reconstruction, inventory accounting and the checks for its declared certificate profile. The largest gap is earlier in the pipeline. The application can choose the wrong object, verify its construction correctly and tell the user that the build succeeded.

I reproduced that distinction with the offline CLI. **“Violin” selected a walled courtyard, produced a 100-piece model and returned `SUCCEEDED`.** Standalone verification passed on the saved files, including official part geometry and joint checks for all 100 pieces. I also tested the other end of the pipeline. Chromium displayed the saved 87-piece airplane at two viewport sizes and displayed a newly generated biplane after a deliberately delayed initial sync. A universal render-timeout explanation is inconsistent with this checkout. [Intent router](../../../src/mixer_architect/router.py) · [Artifact gate](../../../src/mixer_architect/verification/final_artifact_gate.py) · [Browser test](../../../tests/e2e/test_x5_airplane_and_everyday_workspace.py)

## System boundaries and ownership

Mixer is a workstation application with three cooperating runtimes. The browser owns the editable document and camera. A FastAPI process owns the current server-side scene revision, warm physics session and job queue. Spawned Python workers own expensive generation and return candidate assemblies and evidence. The CLI enters the same generation engine through its own supervised worker and can independently verify saved files. These boundaries fit a single-host product and allow the user to keep editing while generation runs. [Server assembly](../../../src/mixer_studio_server/app.py) · [CLI](../../../src/mixer_architect/cli.py) · [Worker supervision](../../../src/mixer_architect/runtime/scheduler.py)

| Boundary | Input and output | Architectural consequence |
| --- | --- | --- |
| Request and routing | `ArchitectRequest` carries input, stock, foundation, locality, model/catalog policies and budget. The router selects a route, a subject template and any checkable semantic predicates. | What gets lost here is invisible to every downstream test that uses the selected target as its reference. [Contracts](../../../src/mixer_architect/contracts.py) · [Router](../../../src/mixer_architect/router.py) |
| Generation | Route A compiles a typed procedural brick-scene description into constructive solid geometry, colour samples, openings and an occupancy field. Route B conditions a mesh or image. Its default single-photo representation is a 2.5D relief. Existing MPDs enter a separate edit workflow with stable instance IDs and locks. | All three paths can deliver LDraw, but they start with different evidence about the intended shape and build history. [Dispatcher](../../../src/mixer_architect/full_orchestrator.py) · [Route A](../../../src/mixer_architect/workflows/route_a_workflow.py) · [Conditioned fields](../../../src/mixer_architect/perception/field_adapters.py) · [Imported edits](../../../src/mixer_architect/workflows/imported_edit_workflow.py) |
| Search and realization | Mixer chooses scale, candidates, kit, supports and landmarks. The vendored kernel places parts and evaluates geometry, mechanics and insertion. Mixer handles candidate comparison, additions or omissions, and final export. | A kernel upgrade can change part choices, coordinates or trace contents even when the API still imports. Several first-party modules call the kernel directly. [Portfolio search](../../../src/mixer_architect/planner/portfolio_search.py) · [Capability adapter](../../../src/mixer_architect/kernel_adapter.py) |
| Verification and delivery | The gate compares reconstructed MPD instances with certificate data, validates the applicable mechanics/trace, checks the ledger and evaluates delivered DAT alignment. A v3 bundle binds the MPD, certificate, identity sidecar, constraint context and inventory with hashes. | A recipient can verify a saved artifact independently of the original browser session. Verification scope depends on the profile, supplied assets and obligations. [Strict reconstruction](../../../src/mixer_architect/scene_reconstructor.py) · [DAT and joints](../../../src/mixer_architect/verification/ldraw_datum_guard.py) · [Bundle format and verification](../../../src/mixer_architect/verification/artifact_delivery.py) |
| Studio document and viewport | Studio loads and edits canonical MPD text, derives a submodel tree and visible build step, resolves part geometries and reconciles them into Three.js. The server also reconstructs the document for live physics and revision-controlled edits. | An accepted build, an accepted document revision and a visible frame are separate events. A user reporting a blank viewport needs the last successful event and the next recovery action. [Studio store](../../../frontend/src/state/useStudioStore.ts) · [Viewport](../../../frontend/src/components/StudioViewport.tsx) · [Warm sessions](../../../src/mixer_studio_server/ws_session.py) |

## 1. Intent coverage is the highest-priority correctness issue

The deterministic router makes known subjects repeatable. “Airplane” selected `biplane_aircraft` and attached two geometric checks, bilateral wingspan and an aft tail. The same router mapped “plane”, “desk lamp” and “violin” to `walled_courtyard` with zero hard predicates. Those three observations are from the router. For “violin” I also ran a complete build and independent replay with open stock and the offline provider.

| Offline “violin” evidence | Result |
| --- | --- |
| Route and target | Procedural DSL, walled courtyard, 16 × 16 studs by 15 plates |
| Build outcome | `SUCCEEDED`, zero achieved predicates, zero unmet predicates |
| Persisted artifact | `COMPLETE_V3_BUNDLE`, 100 of 100 DAT leaves verified, maximum reported joint gap 0.0 LDU |
| Other available evidence | VLM evaluation false, physical validation unknown, human recognition unmeasured |

The causal chain is explicit. The router has a courtyard fallback. The semantic evaluator returns a hard-predicate pass fraction of 1.0 for an empty set. Route A assigns `SUCCEEDED` to a certified candidate with a fraction of at least 0.9999. Every subsystem followed its local contract. Together they equated “nothing requested was tested” with “the request was satisfied”. Merely adding more subject names will leave the same failure for the next unfamiliar noun. [Template selection](../../../src/mixer_architect/router.py) · [Predicate aggregation](../../../src/mixer_architect/verification/semantic_checks.py) · [Terminal status](../../../src/mixer_architect/workflows/route_a_workflow.py)

**Change the handoff from intent to generation.** Record which subject was recognized, which interpretation was assumed and which prompt requirements can be checked. An unrelated fallback should lead to an unsupported result or a proposed alternative that the user can choose. Persist the interpretation with the outcome so Inspect can explain it after reopening. Keep mechanical certification available for the geometry actually built. Acceptance cases should include a known subject, an ordinary synonym, an unsupported object and a supported object with an unsupported modifier. A blind naming study remains the appropriate test of airplane recognizability. [Aircraft predicates and counterexamples](../../../tests/architect/test_x3_aircraft_archetypes_and_predicates.py) · [Recognition protocol](../usability-study-protocol.md)

## 2. A failed visual measurement can improve a candidate’s rank

I constructed the same calibrated offline airplane candidate twice. On the second run I made only the reference-image measurement function raise an exception. Both runs produced 94 pieces and passed the certificate gate. The following values came from the returned candidate and its ranking method.

| Same candidate | Silhouette IoU | Precision | Recall | Geometric ranking component |
| --- | ---: | ---: | ---: | ---: |
| Reference image measured | 0.8388 | 0.9444 | 0.8823 | 0.633542 |
| Reference image measurement raised | 0.8500 | 0.8500 | 0.8500 | 0.636342 |

Route A initializes all three fields to 0.85 and silently preserves them on an exception. Its ranking uses the silhouette value after certification and hard predicates. An unavailable measurement can therefore influence which equally certified candidate wins. The experiment demonstrates a ranking change for one candidate. It does not estimate how often rendering fails or how often a production portfolio changes winners. [Measurement block](../../../src/mixer_architect/planner/portfolio_search.py) · [Ranking contract](../../../src/mixer_architect/contracts.py)

Give each visual measurement an availability state, source and failure reason. Compare candidates with an explicit policy for missing measurements. Keep the cause available to Inspect and benchmarks. A regression test can repeat the controlled exception above and require that it creates no numeric silhouette observation and confers no ranking advantage.

## 3. What a verified build establishes

The five inventory buckets distinguish supplied stock, stock usable under policy, reservations, parts used and parts remaining. The final gate compares actual part/colour usage with the input snapshot and delivered document. This is stronger than having the planner report that it respected its own remaining count. Imported edits similarly have their own profile, allowing changed operations and a final state to be checked without pretending to know the original assembly sequence. [Inventory ledger](../../../src/mixer_architect/inventory_ledger.py) · [Bundle and snapshot tests](../../../tests/remediation/test_w1_bundle_context_and_levels.py) · [Imported-edit replay tests](../../../tests/remediation/test_w4_strict_cert_mode_and_delta_replay.py)

**The Route A certificate is narrower than a target-fidelity guarantee.** Candidate sealing explicitly passes `target_field=None`. Sequence replay requires static and prefix mechanics, monotone insertion and inventory. The verified constraint context binds stock, foundation, baseplate accounting, license policies and edit restrictions. It has no canonical prompt or target-field digest. Shape and appearance are evaluated elsewhere against the chosen procedural target. If repeatable shape fidelity is a product requirement, persist the chosen target’s identity, frame, overlap threshold and measured result separately from the mechanical certificate. For intentionally scaled or hollow builds, record which transformation the user accepted. [Candidate sealing](../../../src/mixer_architect/planner/portfolio_search.py) · [Verification obligations](../../../src/mixer_architect/verification/final_artifact_gate.py) · [Constraint context](../../../src/mixer_architect/contracts.py)

The local vendor lock pins 61 files to topo_brick **5.2.1** at `d3b974f`. I checked every listed hash. The live index reports 16,085 combined IDs, 7,178 canonical system molds, 426 active buildable molds, 378 valid sculptural molds and 1,499 pose signatures. Mixer’s DAT audit lists 351 quarantined molds. Those figures describe different populations and should never be subtracted to estimate the number available to a particular job. License filters, kit and retrieval further constrain selection. The sibling project’s 5.3.0 route provenance and consumer API are prospective integration work for this revision. Route A already builds an explicit adaptive target with shifted vertices and openings. A negative-coordinate defect in an upstream box-only adapter would need a Mixer-path reproduction before attributing it to Studio. [Vendor lock](../../../vendor/UPSTREAM_LOCK.json) · [Retrieval index](../../../vendor/topo_brick/interface/catalog_retrieval_index.py) · [Coordinate conversion](../../../src/mixer_architect/dsl/csg_compiler.py) · [DAT audit](../../../src/mixer_architect/verification/ldraw_datum_guard.py)

## 4. Studio can render the airplane. Its slowest part can delay the fit.

The production browser test passed with the local official parts library and headless Chromium. It opened the preserved 87-piece airplane at 1440 × 900 and 768 × 900 without camera input. The test checked projected bounds and foreground pixels. In a fresh tab it delayed the initial server sync by 2.2 seconds, submitted an all-parts **“biplane”** build, switched workspace tabs during the job, and observed `SUCCEEDED` followed by a fitted model. It also checked camera continuity and late assets from an older revision. This exercise distinguishes opening an old artifact from generating a new one. It cannot identify what happened on the user’s earlier installation. [Full browser journey](../../../tests/e2e/test_x5_airplane_and_everyday_workspace.py)

There are three different clocks. The worker has a build budget. The client monitors job events and also polls at 150 ms intervals for up to 650 iterations, after which it offers to retry status for the existing job. The viewport waits for the promises for newly added parts before reporting loaded counts and auto-fitting the camera. Parts can arrive individually, but one pending load can postpone the final fit and summary. The sync handshake timeout is a fourth, separate limit. Describing all of these as a render timeout makes the wrong recovery action likely. [Job monitoring](../../../frontend/src/panels/GenerativeArchitectPanel.tsx) · [Sync handshake](../../../frontend/src/api/sessionSyncHelper.ts) · [Reconciliation](../../../frontend/src/core-viewer/three/reconcileScene.ts) · [Camera fit](../../../frontend/src/components/StudioViewport.tsx)

Keep the persistent **Open, Save, Build, Settings and Inspect** structure. Put a short status beside the viewport for “loading parts”, “first pieces visible” and “loaded X of Y”. Record the job ID, scene revision, first drawable frame, fit completion, elapsed asset time and missing part IDs in Inspect. Exercise one deliberately stalled part independently of a generation timeout. A user should be able to fit what has loaded, retry display, or save the MPD without resubmitting the job.

## 5. A reopened verified bundle loses its export action

A second Chromium probe opened a freshly verified `.mixer.zip` through the normal file input in a fresh session. Studio showed **Verified** and **Save**, with **zero “Download verified bundle” buttons**. Save writes MPD text. The original archive on disk still contains the evidence. From this reopened document, the user cannot use the same export action that was available immediately after generation.

The verification API returns the model and a summary. The open handler binds that summary to the document and does not retain the archive or a repackable result. Opening clears the producing job ID. Export visibility requires either that ID or a retained result. The existing end-to-end test checks generation, export and verified reopen, then edits the file. It misses the second export. Preserve the verified archive, or a verified artifact reference independent of the job, until an edit invalidates it. Acceptance is **generate → export → fresh-session open → export again → standalone verify**, plus a plain-MPD save that remains clearly labelled. [Bundle API](../../../src/mixer_studio_server/routes_bundle_io.py) · [Open and export handlers](../../../frontend/src/components/DocumentBar.tsx) · [Document state](../../../frontend/src/state/useStudioStore.ts) · [Existing file journey](../../../tests/e2e/test_x5_airplane_and_everyday_workspace.py)

## 6. Operations and change risk

**Jobs and scenes have different lifetimes.** The coordinator defaults to two running jobs, a queue limit of 32, up to 200 retained terminal jobs and a 300-second queue-wait limit. It persists requests, status, results and sequenced events to disk. On restart it recovers completed jobs and marks interrupted work failed. A per-scene compare-and-swap prevents a job from replacing newer edits and keeps a detached result on conflict. Authoritative scene contents and revision locks, however, live in process memory. A restarted server needs the document resynchronized. Multiple independent server processes would also have independent scene authorities. Keep one authoritative service for the current workstation deployment. Make restart and document recovery an acceptance test before introducing more server workers. [Job lifecycle and retention](../../../src/mixer_architect/coordinator.py) · [Revision store](../../../src/mixer_architect/identity_and_locks.py) · [Session synchronization](../../../src/mixer_studio_server/ws_session.py)

**Keep the verifier independent and narrow the integration surface around it.** The capability adapter detects features and checks request compatibility, while search, perception, reconstruction, edit workflows and Studio physics use kernel types directly. At this revision the portfolio module is 1,411 lines, the final artifact gate 1,466, the UI store 1,087, and the generation panel 885. The cost is visible in the reproduced findings. A score produced by search affects ranking in the contract model. The ability to re-export depends on three owners agreeing about document state. Extract around these responsibilities first: a measured candidate result, a verified document with an exportable artifact, and a viewport load report tied to one revision. For a kernel upgrade, compare saved poses, part colours, inventory, trace, target frame and delivered DAT geometry across existing fixtures. Keep independent reconstruction on the verification side. [Kernel capabilities](../../../src/mixer_architect/kernel_adapter.py) · [Portfolio](../../../src/mixer_architect/planner/portfolio_search.py) · [Artifact gate](../../../src/mixer_architect/verification/final_artifact_gate.py) · [Studio state](../../../frontend/src/state/useStudioStore.ts)

## Decisions in priority order

| Priority | Decision | Observable acceptance criterion |
| --- | --- | --- |
| 1 | Make interpretation coverage part of build success. | An offline unsupported object cannot receive unqualified success for an unrelated macro. Studio and CLI expose the chosen subject and unchecked requirements. |
| 2 | Represent unavailable visual evidence explicitly. | A forced measurement failure supplies no silhouette score and cannot improve a candidate’s rank. |
| 3 | Preserve a verified document across open and save. | A fresh session can re-export a verified archive and pass standalone replay. Editing invalidates its evidence. |
| 4 | Report first visible frame separately from job completion and full asset loading. | A delayed DAT, a failed DAT, a lost status connection and a worker timeout each produce a distinct status and recovery action for the correct revision. |
| 5 | Make the Mixer-to-kernel contract explicit before the next vendor update. | Route A, Route B and imported-edit fixtures demonstrate coordinate, part, stock and evidence parity or document intentional changes. |

## Evidence and reproduction

| Executed on this checkout | Outcome |
| --- | --- |
| Six focused Python test files covering upstream parity, DAT and colour, aircraft predicates, bundle context, scene transactions and edit replay | **33 passed** |
| Frontend Vitest and TypeScript type check | **19 passed** across seven files. Type check passed. |
| Production Playwright airplane opening, generation, sync and framing test | **1 passed** |
| Public CLI “violin” build and standalone verify | `SUCCEEDED` and `COMPLETE_V3_BUNDLE` for the courtyard interpretation |
| Paired Route A measurement probe | The failed measurement raised the geometric ranking component by 0.002800 |
| Fresh-session verified archive probe | Verified badge visible, verified export action absent |

To reproduce the principal counterexample, run the following from the repository root with the project virtual environment. The temporary directory keeps the four companion files together.

```sh
export MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
assessment_dir=$(mktemp -d)
.venv/bin/ai-ldraw-mixer build --prompt violin --offline --output "$assessment_dir/violin.mpd"
.venv/bin/ai-ldraw-mixer verify "$assessment_dir/violin.mpd"
.venv/bin/python -m pytest -q tests/e2e/test_x5_airplane_and_everyday_workspace.py::test_x5_unattended_webgl_framing_1440_and_768_delayed_sync_late_assets_and_orbit_continuity
```

The measurement probe used the first calibrated Route A plan for “airplane” and repeated it with `portfolio_search.render_mesh_measurement_view` raising `RuntimeError`. The document probe packed the CLI companion files using `pack_persisted_bundle_to_mixer_zip`, opened the archive in a fresh Chromium page and inspected the controls after verification. The review used the checked-in application and local DAT library. It did not rerun the full release benchmark suite, qualify optional neural providers, build a physical model or collect human recognition responses.
