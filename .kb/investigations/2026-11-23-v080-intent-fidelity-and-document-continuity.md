---
title: How v0.8.0 unified intent interpretation, per-family visual provenance, v3.1 target replay, progressive 4-clock framing, and post-restart continuity across Phases Y0-Y5
type: investigation
status: current
created: 2026-11-23
last-verified: 2026-11-23
verified-against: d6af74c
---

# How v0.8.0 unified intent interpretation, per-family visual provenance, v3.1 target replay, progressive 4-clock framing, and post-restart continuity across Phases Y0-Y5

## Question

How did `v0.8.0` resolve the six cross-cutting architectural findings and independent `Appendix A` review items documented in [assessment-current-architecture.md](../../docs/assessments/archive/assessment-22Nov-v070-architecture.md) and [remediation-current-architecture-plan.md](../../docs/plans/archive/remediation-current-architecture-plan.md) (`Rev 2`, `Phases Y0–Y5`) while keeping `vendor/topo_brick/` verbatim at `v5.2.1` (`d3b974f4061991055d35fa5c3f5afaaba966a472`, `61` files, `0` local edits)?

## Answer

`v0.8.0` first froze `8` paired per-instance `(brick_instance_id, submodel_instance_path, part_id, resolved_color_id, world_R_rounded, world_t_rounded)` + `100%` `.dat`-verified `v5.2.1` golden snapshots and genuine `3.0` bundle fixtures on unmodified `d6af74c` (**`Phase Y0` / `Gate Y0`**), then executed **`Phases Y1–Y5` (`Gates Y1–Y5`)**:

1. **Unified Intent Interpretation (`Phase Y1`):** Shared `interpret_request_intent()` (`src/mixer_architect/intent_interpretation.py`) drives `/api/architect/preflight`, `router.py`, `llm_synthesizer.py`, `field_adapters.py`, `imported_edit_workflow.py`, and `cli.py` so unsupported prompts (`"violin"`, media-less `"owl"`) fail closed with nearest-archetype alternatives rather than silently compiling courtyards, `"plane"` resolves consistently to `biplane_aircraft`, `FUNCTIONAL_MOTION` remains blocked unless `--accept-static-pose` (`accept_static_pose_substitute=True`) is explicitly passed, and both `accepted_archetype_id` and post-synthesis `executed_target_id` are persisted.
2. **Per-Family Optional Visual Provenance & Mechanical-First Ranking (`Phase Y2`):** `visual_measurement.py` splits `VisualCritiqueScores` into 4 provenance families (`3D mesh`, `2D target reprojection`, `2D source-photo`, `advisory VLM`), migrates every optional-score caller (`portfolio_search.py`, `vqa_critic.py`, `field_adapters.py`, `run_marc_suite.py`, `run_ablations.py`) with `0` `float(None)` calls, distinguishes `MEASURED` `0.0` from `UNAVAILABLE` (`None`) and `MALFORMED_RESPONSE`, and enforces `cert_ok`-first dominance in `CandidateResult.lexicographic_key()`.
3. **Versioned `3.1` Bundles, `LDU` Target Replay & Race-Safe Re-Export (`Phase Y3`):** `PersistedArtifactBundleV3_1` (`COMPLETE_V3_1_BUNDLE`, alongside `3.0` `COMPLETE_V3_BUNDLE` and opt-in `2.0`) binds `IntentInterpretation` and `TargetFidelityRecord` (`5x5x6 LDU` deterministic `Route A` CSG overlap replay vs. `Route B` `"RECORDED_MEDIA_CONDITIONED"` vs. `CERT_IMPORTED_EDIT_STATIC` `"NOT_APPLICABLE"`), restores custom CSV/XML/JSON finite kits + `locked_instance_ids` on open, and supports verified `.mixer.zip` & loose-companion server repacking (`/api/architect/pack-bundle`) even after the producing `job_id` is gone.
4. **Instance-Exact Drawable Accounting, `onAfterRender` Frame Gate & Four-Clock Separation (`Phase Y4`):** `viewportLoadTracker.ts` and `SceneManager.ts` track `reusedDrawableInstances`, `newlyDrawableInstances` (`+K` on shared `.dat` molds), `failedInstances`, and distinct `missingPartIds`, gate `"First pieces visible"` on actual `SceneManager.onAfterRender` WebGL frames before late molds finish, preserve user camera orbit/Fit during slow loads, and separate `workerBuildClock`, `jobStatusPollClock`, `sessionSyncClock`, and `viewportAssetClock` in `Inspect`.
5. **Explicit `KernelBoundaryContract`, 4-Module Decomposition, AST Import Guard & Post-Restart Continuity (`Phase Y5`):** First-party `topo_brick` realization, repair, warm equilibrium, port-snap, and non-conflated `get_catalog_population_summary()` calls route through `kernel_adapter.py`; all 4 target modules stay below LOC ceilings (`portfolio_search.py` `920 <= 950`, `final_artifact_gate.py` `744 <= 950`, `useStudioStore.ts` `700 <= 800`, `GenerativeArchitectPanel.tsx` `644 <= 650`) with `ast.parse`-enforced verifier/kernel import boundaries; `cli.py` and `app.py` enforce `workers == 1` (`SINGLE_AUTHORITY_VIOLATION`); and `sessionSyncHelper.ts` + `StudioApp.tsx` recover seamlessly across `uvicorn` restarts on both unedited and locally edited tabs while stopping on genuine competing revisions.

`human_recognition_status` remains `"UNMEASURED"` and `physical_validation_status` remains `"UNKNOWN"`.

## Evidence & Reproducible Commands

```bash
# Upstream topo_brick v5.2.1 61-file verbatim lock check + Ruff + Frontend build & Vitest
.venv/bin/python3 scripts/sync_upstream_topo_brick.py --check
.venv/bin/ruff check src tests benchmarks scripts
npm --prefix frontend run build && npm --prefix frontend test

# Blocking Architecture Remediation Gates (Gates Y0-Y5)
OMP_NUM_THREADS=1 .venv/bin/pytest \
  tests/architect/test_y0_baseline_fixture_integrity.py \
  tests/architect/test_y1_intent_coverage_and_interpretation.py \
  tests/architect/test_y2_visual_measurement_availability_and_ranking.py \
  tests/remediation/test_y3_bundle_v31_and_target_replay.py \
  tests/e2e/test_y3_verified_bundle_reexport_and_fidelity.py \
  tests/e2e/test_y4_progressive_framing_and_stalled_dat_clocks.py \
  tests/architect/test_y5_kernel_contract_and_restart_recovery.py \
  tests/e2e/test_y5_live_restart_recovery.py -q

# Isolated wheelhouse closure, 7 matched-budget ablations, MARC-1..5 neural qualification & full pytest
.venv/bin/python3 scripts/verify_wheel_closure.py
OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_ablations.py
OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_marc_suite.py --require-neural-providers
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```
