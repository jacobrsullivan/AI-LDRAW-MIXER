---
title: How v0.7.0 remediated airplane geometry, framing, megastructure budgets, and everyday Studio workflows across Phases X1-X5
type: investigation
status: current
created: 2026-11-22
last-verified: 2026-11-22
verified-against: 779adad
---

# How v0.7.0 remediated airplane geometry, framing, megastructure budgets, and everyday Studio workflows across Phases X1-X5

## Question

How did `v0.7.0` resolve the delivered `.mpd` floating-part (`+85.4 LDU` `3957b.dat`), Z-only color erasure, unframed Studio viewport, `MEGASTRUCTURE` `90 s` timeout, aircraft archetype/predicate gaps, and everyday file/workspace/recovery friction uncovered in [airplane-assessment-22Nov.md](../../docs/assessments/airplane-assessment-22Nov.md) and [studio-ux-assessment-22Nov.md](../../docs/assessments/studio-ux-assessment-22Nov.md), and how did `Phase X0` cut over to published `topo_brick` `v5.2.1` (`d3b974f4061991055d35fa5c3f5afaaba966a472`)?

## Answer

`v0.7.0` first shipped Phases `X1`–`X5` of [remediation-plan-22Nov.md](../../docs/plans/archive/remediation-plan-22Nov.md) independently against `topo_brick` `v5.2.0` (`c628925`), then executed **`Phase X0` (`Gate X0`)** against published `jacobrsullivan/topographical-tensors@v5.2.1` (`61`-file verbatim `UPSTREAM_LOCK.json` parity, `0` local shims, fulfilling `TB-FIX-01`–`TB-FIX-05` in [topo_brick-fix-request-22Nov.md](../../docs/plans/archive/topo_brick-fix-request-22Nov.md)): releasing `38` newly calibrated `TIER_A` molds (including `3957b.dat`, now seated directly on the biplane upper wing at `0.0 LDU` gap under both `ATTRIBUTION_ONLY_CATALOG` and `FULL_COMPILED_CATALOG`), adopting `CERTIFICATE_SCHEMA_VERSION = "1.1.1"` (`ground_plane_z_ldu` + `S8` release provenance while preserving `"1.1.0"` replay), and retaining per-mold quarantine for the `351` remaining port/hull outliers (`44728`, `58176`, etc.). Spontaneous human recognition and first-time human discoverability remain explicitly reported as **`UNMEASURED`** until human participants complete [usability-study-protocol.md](../../docs/assessments/usability-study-protocol.md).

## Evidence

1. **Delivered-MPD `.dat` & Signed Joint-Seating Verifier + 3D Chromatic CSG (`Phase X1`, `Gate X1`):**
   - Preserved the authentic `19cbae9` `v0.6.0` 87-piece tabletop and 91-piece clutched `"airplane"` artifacts under `tests/fixtures/airplane_v060_baseline/`.
   - Audited all `16,089` compiled catalog IDs against the pinned official LDraw library (`scripts/audit_ldraw_dat_frames.py` -> `ldraw_dat_frame_audit.json`), quarantining `389` uncalibrated/inverted molds (including `3957b`, `85984`, `58176`, and inverted downward bracket `44728`) with explicit `landmark_substitutions_or_omissions` and `quarantined_kit_molds_skipped` reporting.
   - `verify_delivered_mpd_dat_and_joints()` parses the delivered `.mpd` text directly (never re-exporting), composes nested `0 FILE` Type-1 transforms, verifies `<= 4.5 LDU` mesh envelopes plus `<= 0.5 LDU` signed joint seating and male-stud axis orientation, and separates `dat_alignment_status` from `physical_validation_status` (`"UNKNOWN"`).
   - `csg_compiler.py` replaced Z-only color masking with 3D `(X, Y, Z)` primitive volume/surface assignment (`>= 75%` Red on visible biplane fuselage/nose/tailfin and `>= 85%` White on both mirrored wings).
2. **Brick-Only NDC Camera Framing, Delayed-Sync Safety & Bounded `MEGASTRUCTURE` Sub-Budgets (`Phase X2`, `Gate X2`):**
   - `SceneManager.fitCameraToModelBounds` frames strictly over loaded `.dat` brick meshes (`0` NDC clipping inside `[-0.90, +0.90]` at `1440×900` and `768×900`), ignores late assets from superseded revisions, and preserves manual user orbit across edits and tab switches alongside a persistent **Fit model** button.
   - `resolveSubmissionSceneRevision()` handles both `< 1.5 s` and `> 1.5 s` delayed cold-tab starter syncs cleanly without spurious `STALE_REVISION_CONFLICT`.
   - `portfolio_search.py` & `coordinator.py` reserve `10 s` for verification/delivery, reap timed-out child process groups (`ESRCH`), report `requested_dims_studs_plates` vs. `achieved_dims_studs_plates` and `budget_exhaustion_kind` (`WALL_CLOCK_TIMEOUT` vs. `CANDIDATE_BUDGET_EXHAUSTED`), and retain `detached_bundle/` when a user edits the scene mid-job.
3. **Distinct Aircraft Archetypes, Non-Vacuous Predicates & Honest `vlm_evaluated=False` (`Phase X3`, `Gate X3`):**
   - Upgraded `macro_biplane_aircraft` and added `macro_swept_wing_airliner`, `macro_sailplane_glider`, and `macro_delta_jet_aircraft` paired with `BILATERAL_WINGSPAN_ASPECT` and `AFT_TAIL_EMPENNAGE` predicates (verified on valid builds and wingless, single-wing asymmetric, and tailless two-shelf malformed negatives), `provider_selection_diagnostics`, `vlm_evaluated=False` (`vqa_advisory_score=None`), and `human_recognition_status="UNMEASURED"`.
4. **Everyday `Build · Settings · Inspect` Workspace, `.mixer.zip` Bundles & Recovery (`Phase X4` & `X5`, `Gates X4–X5`):**
   - Added persistent `DocumentBar.tsx` (`Open model…`, built-in examples, `mutationSeq !== lastSavedMutationSeq` edit-during-save dirty tracking, `Save` / `Save As` non-mutation of original files, `Download MPD` fallback, and `.mixer.zip` export/open verified via full backend `verify_persisted_artifact_bundle()`), `StudioStatusBanner.tsx` (7 recovery paths + `"Simplified preview"`, `0 of N`, and `Loaded K of N` display states + post-error focus return), WebGL Chromium E2E tests (`test_x5_airplane_and_everyday_workspace.py`), and blinded recognition pack scripts (`build_blinded_recognition_pack.py`, `score_blinded_responses.py`).

## Reproduce

```bash
.venv/bin/python scripts/sync_upstream_topo_brick.py --check
.venv/bin/ruff check src tests benchmarks scripts
cd frontend && npm run build && npm test && cd ..
.venv/bin/python scripts/verify_wheel_closure.py
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py --require-neural-providers
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```
