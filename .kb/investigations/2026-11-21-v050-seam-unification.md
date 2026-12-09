---
title: How v0.5.0 unified certification, transactions, LAN auth, and real-photo gates across N01-N12
type: investigation
status: current
created: 2026-11-21
last-verified: 2026-11-21
verified-against: fea5ed0
---

# How v0.5.0 unified certification, transactions, LAN auth, and real-photo gates across N01-N12

## Question

How did `v0.5.0` eliminate the twelve cross-component seam gaps (`N01`–`N12`) and architectural recommendations (§3.2, §3.3, §6.1–§6.4) identified in [assessment-21Nov-v040.md](../../docs/assessments/archive/assessment-21Nov-v040.md), and what automated gates prevent their recurrence?

## Answer

Every finding traced to a split boundary where two components validated slightly different subsets of `.mpd` grammar, certificate profiles, scene/constraint revisions, or server auth modes. `v0.5.0` ([remediation-v050-plan.md](../../docs/plans/archive/remediation-v050-plan.md)) collapsed each split into a single shared authority verified by `Gates V1–V4` (`13` new pytest suites + `2` new Vitest suites + `MARC-4C` real-camera photograph holdout).

## Evidence

1. **Unified `.mpd` Grammar & Planner-Free Static/Edit Gate (`N01`–`N03`, `Gate V1`):**
   - `identity_and_locks.py`, `scene_reconstructor.py`, `final_artifact_gate.py` (Step 1), and `mpdParser.ts` now enforce one strict `.mpd` contract (`<= 0.05 LDU` pose tolerance, `<= 10^-3` cubic `SO(3)` check, rejecting inline `Type 2..5` geometry, embedded `.dat` blocks, catalog-shadowing submodels, and malformed `Type 1` lines), and `full_orchestrator.py` was split into modular `src/mixer_architect/workflows/` modules removing UC5's duplicate rounding loop.
   - `final_artifact_gate.py` runs planner-free `verify_static_certificate_independently()` (`schema_version`, `catalog_sha256`, `2 LDU` CSG, ports, witness residuals, independent `linprog` LP) plus mandatory `ImportedEditEvidence` (`before_mpd_text` SHA-256 + `ExecutionTrace`) on all `CERT_IMPORTED_EDIT_STATIC` paths, enforces exact `ledger.used`/`remaining` scene equality, and seals all bundle digests via `verify_persisted_artifact_bundle()`.
2. **Atomic Scene + Constraint Transactions & CLI Inheritance (`N04`–`N07`, `Gate V2`):**
   - `SceneRevisionStore` enforces `EXPECT_SCENE_ABSENT` on first builds and updates revisions on `EMPTY_SCENE` clears; `StudioViewport.tsx` validates gizmo drops via side-effect-free `POST /api/session/{id}/validate-trial`.
   - `useStudioStore.ts` binds badges to `verifiedConstraintHash` (clearing on policy/kit switches, `Undo` after kit changes, and parse errors).
   - `.bundle.json` persists `inventory_input_snapshot` and `imported_edit_evidence` so `ai-ldraw-mixer edit` inherits finite kits automatically and spare-bin (`--spare-stock`) edits pass standalone `ai-ldraw-mixer verify`.
3. **Exact-Hostname Origin Policy, Browser Cookie Auth & Process Supervision (`N08`–`N10`, §6.1, `Gate V3`):**
   - `src/mixer_studio_server/security.py` validates HTTP and WebSocket `Origin` headers via `urllib.parse.urlparse` exact hostnames and pairs `Authorization: Bearer` with `HttpOnly; SameSite=Strict` session cookies (`/api/auth/session` + `StudioApp.tsx` unlock dialog, verified end-to-end in headless Chromium).
   - `coordinator.py` and `app.py` enforce active `asyncio.wait_for` + `run_in_cancellable_worker()` `spawn` process termination, finalization-time job eviction, `_tasks` reaping, restart-resilient `UploadMediaStore`, streamed `36 MiB` (`HTTP 413`) ASGI body counting, and cached subprocess `is_mlx_metal_usable()` probing.
4. **Real-Camera `MARC-4C` Holdout, `0 CC-BY-SA` Wheel Audit & Executable Doc Gate (`N11`–`N12`, `Gate V4`):**
   - Renamed synthetic `MARC-4B` to `MARC_4B_synthetic_rendered_image_regression` (with enforced `source_photo_*` gates), added `MARC_4C_real_photograph_holdout` (`6` `CC0-1.0` optical camera photographs + independent ground-truth masks in `benchmarks/fixtures/marc4c_real_photos/`), fixed `scripts/build_attribution_only_wheel.py` to strip `compiled_ldraw_catalog.json.gz` (`0` `TIER_B` / `CC-BY-SA` records), added `.github/workflows/ci.yml`, and added `test_v4_docs_and_cli_smoke.py`.

## Reproduce

```bash
.venv/bin/ruff check src tests benchmarks scripts
cd frontend && npm test && npm run build && cd ..
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```
