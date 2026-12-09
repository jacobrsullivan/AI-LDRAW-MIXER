---
title: How v0.4.0 closed all 19 certification, concurrency, and packaging audit findings
type: investigation
status: current
created: 2026-11-20
last-verified: 2026-11-21
verified-against: 919afb2
---

# How v0.4.0 closed all 19 certification, concurrency, and packaging audit findings

**Question:** Which structural, concurrency, security, packaging, and benchmark-integrity vulnerabilities existed in `v0.3.0` ([assessment-20Nov.md](../../docs/assessments/archive/assessment-20Nov.md) `F01`-`F19`), and how are they closed and verified in `v0.4.0`?

**Conclusion:** All 19 findings (`F01`-`F19`, plus maintainability §3.3, capability honesty §6, benchmark qualification §8, and revision-bound UX §9) were remediated across `Milestones M1-M4` ([remediation-implementation-plan.md](../../docs/plans/archive/remediation-implementation-plan.md)) and verified at commit `919afb2` across `61/61` pytest + Playwright Chromium E2E tests, `8/8` Vitest tests, and `6/6` `MARC-1..5` release gates.

## Why now

An independent engineering audit on 2026-11-20 ([assessment-20Nov.md](../../docs/assessments/archive/assessment-20Nov.md)) audited `v0.3.0` (`commit 96d11b8`) and identified failure paths where warm `/sync` reconstruction could drop colliding bricks, background jobs could overwrite concurrent browser edits, shared submodel edits could mutate sibling instances, `cli.py` wheels omitted `static_ui/`, and single-image benchmarks needed matched-budget and direct source-photo verification.

## Method

Commands executed from repository root at commit `919afb2` (2026-11-21):

- `.venv/bin/pytest tests/remediation -q` — `17 passed`: exercises `Gate M1` (`F01`-`F05`, `F07`, `F09`), `Gate M2` (`F11`-`F13`), `Gate M3` (`F10`, `F16`-`F19`), and `Gate M4` (`F15`, §6.3, §8).
- `cd frontend && npm test` — `8 passed` across 3 Vitest suites (`m1_cow_and_constraints.test.ts`, `m2_viewport_lifecycle.test.tsx`, `mpd_and_store.test.ts`).
- `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` — `61 passed` (includes out-of-tree standalone `.whl` install + `build -> verify -> edit -> verify` and Playwright headless Chromium journeys).
- `OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py` & `run_ablations.py` — recorded in `benchmarks/results/marc_verification_summary.json` (`all_six_release_gates_passed: true`) and `benchmarks/results/ablation_summary.json`.

## Findings

- **Fail-Closed Scene & Certificate Authority (`F01`-`F03`, `F05`, `F07`):**
  - `src/mixer_architect/scene_reconstructor.py` enforces `reconstruct_kernel_from_mpd_strict()` (`0` silent drops on collisions, unknown parts, or off-grid coordinates; `MAX_EXPANDED_MPD_LEAVES = 10,000`).
  - `src/mixer_architect/verification/final_artifact_gate.py` enforces triple multiset equality (`cert_art.placed_parts == assembly.placed_parts == mpd_leaves`), AST-isolated `verify_certificate_independently()`, and `CERT_IMPORTED_EDIT_STATIC` delta-trace replay.
- **Concurrency, Revision CAS & Copy-on-Write (`F04`, `F06`, `F08`, `F09`, `F13`, `F14`):**
  - `SceneRevisionStore.commit_if_revision_matches()` in `src/mixer_architect/coordinator.py` blocks stale background job commits with `STALE_REVISION_CONFLICT`.
  - `frontend/src/ldraw-mpd/mpdSerializer.ts` forks `<submodel>__cow_N.ldr` before mutating shared `.mpd` submodels, and `frontend/src/components/StudioViewport.tsx` disposes WebGL renderers, `TransformControls`, and window listeners cleanly across 10 StrictMode mount/unmount cycles.
- **Security, Provenance & Standalone Packaging (`F10`, `F16`-`F19`):**
  - `src/mixer_studio_server/app.py` enforces loopback `Origin` checks, `--allow-lan --auth-token` Bearer auth, `26 MiB` upload caps, and server-staged `upload_id` tokens.
  - `src/mixer_architect/runtime/provider_registry.py` verifies exact snapshot SHA + `config.json` SHA-256 against `model-provenance-lock.json`, and `pyproject.toml` ships `static_ui/` + legal notices inside standalone wheels.
- **Matched-Budget Benchmarks & Independent Photo Metrics (`F15`, §6.3, §8):**
  - `MARC-2` (`n = 50`, matched `3` realizations / `2` iterations on both arms) achieved **`92.0%` vs. `70.0%` (`+22.0 pp` macro lift)**.
  - `src/mixer_architect/verification/dual_renderer.py` computes direct `source_photo_silhouette_iou_2d` (`0.750` mean on `MARC-4B`) post-repair using content-hashed `{part_id}_{sha12}_v3.npy` caches.

## Recommendations / follow-ups

- Standing invariants from this remediation are maintained in [architecture/system-design.md](../architecture/system-design.md), [architecture/data-model.md](../architecture/data-model.md), [architecture/engineering-best-practices.md](../architecture/engineering-best-practices.md), and [operations/sre-best-practices.md](../operations/sre-best-practices.md).
- Track upstream `topo_brick` `v5.2.0` wheel publication (`Phase E0`) to retire `vendor/topo_brick/` once tagged upstream.
