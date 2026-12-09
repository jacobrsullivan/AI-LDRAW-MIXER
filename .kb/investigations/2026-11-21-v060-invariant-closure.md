---
title: How v0.6.0 closed A01-A09 and R01-R09 across five unified invariants
type: investigation
status: current
created: 2026-11-21
last-verified: 2026-11-21
verified-against: e8775ec
---

# How v0.6.0 closed A01-A09 and R01-R09 across five unified invariants

## Question

How did `v0.6.0` eliminate the nine boundary defects (`A01`–`A09`), four qualification gaps (`§6.1`–`§6.4`), and nine readiness-review findings (`R01`–`R09`) identified in [assessment-21Nov-v050.md](../../docs/assessments/archive/assessment-21Nov-v050.md) and [remediation-v060-plan.md](../../docs/plans/archive/remediation-v060-plan.md)?

## Answer

Each defect in `v0.5.0` arose from presence-conditioned verification checks, dual non-atomic state caches, or opt-in worker flags. `v0.6.0` ([remediation-v060-plan.md](../../docs/plans/archive/remediation-v060-plan.md)) replaced them with five unconditional architectural invariants enforced by `Gates W1–W5` (`26` new pytest cases, `2` new Vitest cases, isolated `--no-index` wheelhouse closure, and dual-arm camera-registered + Kantorovich stock-oracle `MARC-4C` qualification).

## Evidence

1. **Canonical Hash-Bound Constraint Context & Versioned Bundle Levels (`W1`: `A01`, `A02`, `R02`, `R03`, `Gate W1`):**
   - Added `VerifiedConstraintContext` (`constraint_context_sha256` with golden UTF-8 JSON vectors) and `VerificationLevel` (`COMPLETE_V3_BUNDLE`, `LEGACY_V2_BUNDLE`, `STANDALONE_MPD_CERT_PAIR`).
   - `FinalArtifactGate` reconstructs a reference `SceneInventoryLedger` from `(inventory_input_snapshot, catalog_license_policy)`, verifying 6-field equality plus bounded `reserved` and exact `used`/`remaining` across total-stock (`is_total_stock=True`) and spare-stock (`is_total_stock=False`) modes; `verify_persisted_artifact_bundle()` enforces mandatory external `<stem>.sidecar.json` parity and `cli.py edit` fails closed on corrupt or tampered `.bundle.json` inputs.
2. **Transactional Scene Sync & Submission-Bound UI Context (`W2`: `A03`, `A04`, `R03`, `Gate W2`):**
   - `sync_scene()` computes candidate reconstruction, exposure, and equilibrium in Phase 1 outside `scene_lock(scene_id)` and commits `SceneRevisionStore` + warm `_sessions[scene_id]` atomically in Phase 2 (`expected_base_revision` mandatory; verified under a concurrent `X=80` vs. `X=160` interleaving barrier).
   - `useStudioStore.ts` captures `submittedUiSettingsFingerprint` at job submission (never recomputing from live form state at completion) and rejects certified server responses missing `constraint_context_sha256`.
3. **Default Session-Leader Worker Supervision, Bounded Event IPC & Startup Provider Isolation (`W3`: `A05`, `A08`, `A09`, `R05`–`R07`, `Gate W3`):**
   - `run_in_cancellable_worker()` runs by default across server and CLI jobs using non-daemonic session-leader `spawn` workers (`daemon=False`, `os.setsid()`, `os.killpg`), a `("READY", pid)` startup handshake, and 4 KB non-blocking event IPC (`MAX_EVENT_BYTES=4096`, `0` post-`TERMINAL` events).
   - Worker-startup `_BlockedMLXMetaPathFinder` keeps `"mlx"` out of `sys.modules` when disabled or Metal-denied without mutating `sys.modules` globally, verified end-to-end with `torch` + `einops.rearrange` + `segment_foreground_rgba()` (`0` `SIGABRT`).
4. **Contract-Exact `1.2.0` Certificate Schema & Color-Complete Constructive Replay (`W4`: `A06`, `A07`, `R01`, `R04`, `R08`, `Gate W4`):**
   - Bumped `CERTIFICATE_SCHEMA_VERSION` to `"1.2.0"` with `color_id` serialized on every `AtomicBuildStep`, enforced `assembly_mode == "cubic_ldu"`, `FoundationPolicySpec.to_kernel_value()`, and `tolerances <= 1e-4`, constructively replayed `execution_operations` payloads (preserving final-state equilibrium for multi-step `STRUCTURAL_REPAIR`), and verified 4-way bijection across `replay_asm`, `cert_art.placed_parts`, `assembly`, and `strict_rec`.
5. **Isolated Wheelhouse Closure & Camera-Registered / Stock-Oracle `MARC-4C` (`W5`: `§6.3`, `§6.4`, `R09`, `Gate W5`):**
   - `scripts/verify_wheel_closure.py` verified both standard and attribution-only `0.6.0` wheels in `system_site_packages=False` virtualenvs (`--no-index`, zero `zz_deps.pth` or external `.pth` bridges).
   - `MARC-4C` (`SINGLE_SUBJECT_MUSEUM_PHOTOGRAPH_REGRESSION_CC0`) verified both `OFFLINE` and `--require-neural-providers` `LOCAL_ONLY` arms (`0.611` open / `0.631` `10698-1` camera-registered 2D IoU, `0.619` / `0.647` bbox-aligned 2D IoU, `11.72 ΔE_00` open, `12.59 ΔE_00` finite-kit excess above Kantorovich physical-volume stock oracle).

## Reproduce

```bash
.venv/bin/ruff check src tests benchmarks scripts
cd frontend && npm test && npm run build && cd ..
.venv/bin/python scripts/verify_wheel_closure.py --build-wheelhouse
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py --require-neural-providers
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```
