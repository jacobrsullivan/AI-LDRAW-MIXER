# Python Source Index (`src/`)

This directory houses the two first-party Python packages shipped inside the `ai-ldraw-mixer` (`v0.8.1`) wheel:

1. **`mixer_architect/`** — Semantic intent compiler, 2D/3D target conditioner, conserved 5-bucket inventory planner, modular workflow orchestrators, fail-closed verifier, and 1-command Studio launcher / CLI (`ai-ldraw-mixer`).
2. **`mixer_studio_server/`** — FastAPI + SSE + WebSocket + session auth + bundled static 3D Studio UI server (`ai-ldraw-mixer` or headless `ai-ldraw-mixer serve`).

Both packages build on top of the certified 3D brick construction kernel in [`../vendor/topo_brick/`](../vendor/INDEX.md).

---

## Directory Structure

```text
src/
├── INDEX.md                           # This navigation guide
├── mixer_architect/                   # Core generative & verification engine
│   ├── cli.py                         # Typer 1-command Studio launcher & CLI (build, edit, verify, instructions, critique, serve, bootstrap-ldraw, models, catalog)
│   ├── contracts.py                   # Canonical LDU, IntentInterpretation, 4-family VisualCritiqueScores & request schemas
│   ├── intent_interpretation.py       # Shared preflight/CLI/build intent resolver, synonym map & motion honesty
│   ├── router.py                      # Intent classifier (Route A vs. Route B vs. deferred blocks)
│   ├── coordinator.py                 # Durable job queue, supervised deadlines, eviction & SceneRevisionStore CAS
│   ├── default_pipeline.py            # Unified pipeline entrypoint dispatching to workflows/
│   ├── full_orchestrator.py           # Public compatibility facade (<75 lines) re-exporting workflows/
│   ├── workflows/                     # Modular Route A, Route B, UC5 imported-edit & structural-repair workflows
│   ├── scene_reconstructor.py         # Single-walker strict .mpd <-> AssemblyState / Certificate reconstructor
│   ├── identity_and_locks.py          # Strict .mpd grammar, 0 !MIXER_INST tags, world locks & EXPECT_SCENE_ABSENT CAS
│   ├── inventory_ledger.py            # 5-bucket colored conservation (unified alias accounting) & kit parsers
│   ├── kernel_adapter.py              # Explicit KernelBoundaryContract, topo_brick.api & non-conflated catalog funnel (v5.4.1)
│   ├── assets/                        # Pinned LDConfig.ldr, Set 10698-1 kits & model-provenance-lock.json
│   ├── dsl/                           # Route A JSON BrickSceneDSL, 40 macro templates (library + multi_domain_macros), CSG & sanity filter
│   ├── instructions/                  # Building instructions: build order, steps, drawing jobs, parts list & Typst booklet
│   ├── perception/                    # Route B mesh conditioning, bounded de-lighting, 3D photo field, route_b_sculptor & chromatic refiner
│   ├── planner/                       # EnvelopeSizer, H0/H1/H2 portfolio_search, landmark_seating, clutch_stitcher, aircraft_sculpting & domain_sculpting
│   ├── runtime/                       # SHA-verified ProviderRegistry, MLX Metal probe & cancellable spawn workers
│   └── verification/                  # FinalArtifactGate, imported_edit_verifier, clutch_overlay_renderer, expressiveness_telemetry, two_pass_vlm_critic & v3.1 bundles
└── mixer_studio_server/               # Unified HTTP, SSE & warm WebSocket Studio server
    ├── app.py                         # FastAPI app, pure-ASGI security/413 guards, auth routes & upload store
    ├── vercel_entry.py                # Vercel Fluid Compute container ASGI entrypoint (`public_demo=True`, `workers=1`)
    ├── security.py                    # Shared exact-hostname urlparse Origin policy & HttpOnly session cookie auth
    ├── ws_session.py                  # Per-scene warm sessions, non-mutating /validate-trial & off-loop WS snapping
    ├── routes_bundle_io.py            # Built-in examples + .mixer.zip pack & full backend verify-bundle routes
    ├── routes_preflight.py            # < 80 ms instant feasibility, envelope & deficit pre-flight preview
    ├── routes_instructions.py         # Instruction plan, Studio-drawn pictures, PDF & stepped .mpd export
    ├── routes_inventory.py            # Kit upload parsing & BrickLink XML / Rebrickable CSV BOM export
    ├── routes_ldraw_assets.py         # LDraw .dat geometry & LDConfig.ldr resolver (/api/parts & /ldraw)
    └── static_ui/                     # Compiled production bundle of frontend/ for standalone wheel serving
```

---

## Key Module Responsibilities (`mixer_architect`)

| Subsystem | Key Files | Responsibility |
| :--- | :--- | :--- |
| **Contracts & Routing** | [`mixer_architect/contracts.py`](mixer_architect/contracts.py), [`mixer_architect/router.py`](mixer_architect/router.py) | Integer `LDU` unit laws (`1 stud = 20 LDU`, `1 plate = 8 LDU`, `-Y` up), `ImportedEditEvidence`, certification profiles, policy enums, and deterministic routing. |
| **Scene & Inventory Authority** | [`mixer_architect/scene_reconstructor.py`](mixer_architect/scene_reconstructor.py), [`mixer_architect/inventory_ledger.py`](mixer_architect/inventory_ledger.py), [`mixer_architect/identity_and_locks.py`](mixer_architect/identity_and_locks.py) | Strict `.mpd` grammar & `<= 0.05 LDU` pose reconstruction, `EXPECT_SCENE_ABSENT` CAS, unified mold-alias `(part_id, color_code)` conservation, and `0 !MIXER_INST` tracking. |
| **Modular Workflows** | [`mixer_architect/workflows/route_a_workflow.py`](mixer_architect/workflows/route_a_workflow.py), [`mixer_architect/workflows/route_b_workflow.py`](mixer_architect/workflows/route_b_workflow.py), [`mixer_architect/workflows/imported_edit_workflow.py`](mixer_architect/workflows/imported_edit_workflow.py), [`mixer_architect/workflows/repair_workflow.py`](mixer_architect/workflows/repair_workflow.py) | Dedicated workflow orchestrators for procedural `Route A`, `Route B` mesh/photo conditioning, transactional `UC5` frontier/submodel edits, and hero-locked structural repair. |
| **Perception & Photo-to-Brick (`Route B`)** | [`mixer_architect/perception/field_adapters.py`](mixer_architect/perception/field_adapters.py), [`mixer_architect/perception/delighting.py`](mixer_architect/perception/delighting.py), [`mixer_architect/perception/route_b_sculptor.py`](mixer_architect/perception/route_b_sculptor.py), [`mixer_architect/perception/chromatic_refiner.py`](mixer_architect/perception/chromatic_refiner.py) | Aspect-exact 3D single-image solid-of-revolution & chordal-axis ellipsoidal field reconstruction, `24-LDU` bilateral/unilateral loop-handle & multi-branch air-slot topology, bounded chroma-safe de-lighting, pure geometric sculptural mold filtering, camera-projected focal `6141` eye/spot seating, and curved-slope resurfacing. |
| **Sizing, Search & Runtime** | [`mixer_architect/planner/envelope_sizer.py`](mixer_architect/planner/envelope_sizer.py), [`mixer_architect/planner/portfolio_search.py`](mixer_architect/planner/portfolio_search.py), [`mixer_architect/planner/clutch_stitcher.py`](mixer_architect/planner/clutch_stitcher.py), [`mixer_architect/planner/aircraft_sculpting.py`](mixer_architect/planner/aircraft_sculpting.py), [`mixer_architect/planner/domain_sculpting.py`](mixer_architect/planner/domain_sculpting.py), [`mixer_architect/runtime/provider_registry.py`](mixer_architect/runtime/provider_registry.py), [`mixer_architect/runtime/scheduler.py`](mixer_architect/runtime/scheduler.py) | Diaphragm-aware $O(s^2)+O(s^3)$ volume sizing, `H0/H1/H2` scale search, table-excluded single-component brick clutch stitching & orphan pillar pruning, `OPEN_CATALOG` aerospace (`A2a` + `A2b`) and multi-domain (`F-04`–`F-06`) vertical `-Z` slope/wedge/canopy/tile resurfacing, isolated subprocess `is_mlx_metal_usable()` probe, and cancellable `spawn` worker supervision. |
| **Fail-Closed Verification** | [`mixer_architect/verification/final_artifact_gate.py`](mixer_architect/verification/final_artifact_gate.py), [`mixer_architect/verification/artifact_delivery.py`](mixer_architect/verification/artifact_delivery.py), [`mixer_architect/verification/dual_renderer.py`](mixer_architect/verification/dual_renderer.py), [`mixer_architect/verification/clutch_overlay_renderer.py`](mixer_architect/verification/clutch_overlay_renderer.py), [`mixer_architect/verification/expressiveness_telemetry.py`](mixer_architect/verification/expressiveness_telemetry.py), [`mixer_architect/verification/two_pass_vlm_critic.py`](mixer_architect/verification/two_pass_vlm_critic.py) | Step-1 strict `.mpd` validation, planner-free `verify_static_certificate_independently()`, authenticated `ImportedEditEvidence` delta replay, exact `used`/`remaining` scene equality, ghosted clutch/`.dat`-gap diagnostic overlay rendering, browser-free 3D LDU & `15,684`-mold expressiveness telemetry, calibrated two-pass advisory VLM critique, and full SHA-256 `.bundle.json` sealing. |
| **Building Instructions** | [`mixer_architect/instructions/service.py`](mixer_architect/instructions/service.py), [`mixer_architect/instructions/sequencer.py`](mixer_architect/instructions/sequencer.py), [`mixer_architect/instructions/step_grouping.py`](mixer_architect/instructions/step_grouping.py), [`mixer_architect/instructions/drawing.py`](mixer_architect/instructions/drawing.py), [`mixer_architect/instructions/booklet.py`](mixer_architect/instructions/booklet.py), [`mixer_architect/verification/instruction_plan_verifier.py`](mixer_architect/verification/instruction_plan_verifier.py) | Finds a build order that stays in one piece, groups it into steps, decides every camera, and lays out the PDF. The verifier replays the plan without importing the planner. |

---

## Key Module Responsibilities (`mixer_studio_server`)

| File | Responsibility |
| :--- | :--- |
| [`mixer_studio_server/vercel_entry.py`](mixer_studio_server/vercel_entry.py) | Vercel Container Function ASGI entrypoint configuring single-worker Fluid Compute demo settings, cold-instance CAS creation, and per-IP rate limiting. |
| [`mixer_studio_server/app.py`](mixer_studio_server/app.py) | FastAPI factory, pure-ASGI security & streamed `36 MiB` (`HTTP 413`) body limit middlewares, `/api/auth/*` session endpoints, restart-resilient `UploadMediaStore`, and static UI serving. |
| [`mixer_studio_server/security.py`](mixer_studio_server/security.py) | Shared `is_allowed_origin()` (`urlparse` exact hostname check) and `StudioAuthManager` supporting both `Authorization: Bearer` and `HttpOnly; SameSite=Strict` signed session cookies (`Secure` under `https` / `X-Forwarded-Proto: https`) with CSRF `Origin` checks and per-IP failed-login throttling (`HTTP 429`). |
| [`mixer_studio_server/ws_session.py`](mixer_studio_server/ws_session.py) | Warm per-`scene_id` physics sessions, side-effect-free `/validate-trial`, CAS-guarded `/sync` (including `EMPTY_SCENE` updates), and off-loop `asyncio.to_thread` `WS /live` port-snapping. |
| [`mixer_studio_server/routes_preflight.py`](mixer_studio_server/routes_preflight.py) | Sub-`80 ms` `/api/architect/preflight` endpoint returning target scale envelope, estimated piece range, and part/color deficit warnings before building. |
| [`mixer_studio_server/routes_inventory.py`](mixer_studio_server/routes_inventory.py) | `/api/inventory/parse` and `/api/inventory/export-bom` endpoints for Rebrickable CSV, BrickLink Wanted XML, and LDraw `.mpd` kits. |
| [`mixer_studio_server/routes_instructions.py`](mixer_studio_server/routes_instructions.py) | `/api/instructions/plan`, `/images/{id}`, `/pdf` and `/stepped.mpd`. Verifies the model again, accepts only pictures named in the plan, and drops plans after an hour. |
| [`mixer_studio_server/routes_ldraw_assets.py`](mixer_studio_server/routes_ldraw_assets.py) | Serves official/shadow LDraw `.dat` part files and `LDConfig.ldr` colors to the Three.js browser viewport with post-symlink `is_relative_to(ld_root)` containment. |
