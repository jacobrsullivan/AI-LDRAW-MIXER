---
title: Engineering best practices
type: architecture
status: current
created: 2026-11-21
last-verified: 2026-12-12
verified-against: v0.8.1 (87e021a)
---

# Engineering best practices

Repo-specific engineering rules enforced by CI (`.github/workflows/ci.yml`), automated releases (`.github/workflows/release.yml`), and release gates (`Gates M1–M4`, `V1–V4`, `W1–W5`, `E0`, `X0–X5`, `Y0–Y5`, `Z0–Z5`, `R0–R5`, `27 Nov UAT Stages 1–4`, and `OSS v0.8.1`) when modifying `AI-LDRAW-MIXER`.

## Toolchain and layout

- **Python (`>= 3.11`):** Managed via `uv` (`pyproject.toml` + `uv.lock`) with `setuptools >= 77.0` (PEP 639 `license = "MIT"` + `license-files = [...]`). First-party packages live in `src/mixer_architect/` (with workflow modules split under `src/mixer_architect/workflows/`) and `src/mixer_studio_server/`; vendored `topo_brick` (`v5.4.1`, `80` files, torch-free `topo_brick.api`) lives in `vendor/topo_brick/` with zero local edits (`scripts/sync_upstream_topo_brick.py --check`).
- **Frontend (`Node.js 20+`):** React 18.3 + Three.js 0.179 + TypeScript 5.7 + Vite 6 + Vitest 3 under `frontend/`. `npm --prefix frontend run build` runs `tsc --noEmit && vite build` and automatically mirrors `frontend/dist/` byte-for-byte into `src/mixer_studio_server/static_ui/` via `postbuild` (`test_v4` enforces exact byte parity; note that rebuilding `frontend/dist` updates `static_ui_index_sha256` and `/api/health`'s `candidate_digest`).
- **Linting & Upstream Lock:** `.venv/bin/python scripts/sync_upstream_topo_brick.py --check`, `.venv/bin/ruff check src tests benchmarks scripts UAT` (`line-length = 108`, rules `E4, E7, E9, F`), and `npm --prefix frontend run build`.
- **Directory Indexes:** Every top-level code/doc directory (`docs/`, `src/`, `frontend/`, `tests/`, `benchmarks/`, `scripts/`, `vendor/`), every `docs/` subfolder, and every `.kb/` folder maintains an `INDEX.md`, with `UAT/` navigated via [UAT/README.md](../../UAT/README.md).

## Testing

Full test map and commands live in [tests/INDEX.md](../../tests/INDEX.md):

- **Full backend, server, remediation & Playwright WebGL Chromium E2E suite:** `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`176` tests passing across `tests/architect` [`64`], `tests/server` [`8`], `tests/e2e` [`10`], `tests/e2e_studio` [`2`], and `tests/remediation` [`92`]).
- **Sandboxed / Metal-disabled verification:** `MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`175 passed, 1 skipped`; `is_mlx_metal_usable()` probes MLX in an isolated child process and respects `MIXER_DISABLE_MLX=1` so Metal-restricted sandboxes and Linux CI never hit native `SIGABRT`).
- **UAT v2 Traceability, `10×` Commissioning & Offline Verifier (`UAT/`):** All UAT journeys in `UAT/uat_harness/` use `AssertionRecorder` (`0` Python `ast.Assert` statements so `python -O` never strips checks), preallocate `planned_ledger.json` from `UAT/catalogue/scenarios.v1.json`, set both `AI_LDRAW_MIXER_DATA_DIR` and `MIXER_DATA_DIR`, pass `10×` critical race commissioning across all `5` race scenarios × `2` browser engines (`100 / 100` in `UAT/scripts/run_race_commissioning.py` + `6 / 6` seeded bad-oracle faults), and pass `.venv/bin/python -O UAT/scripts/verify_evidence.py --run-dir <pack> --import-legacy-corpus`. Keep retained historical archives under `UAT/evidence/` and prior `UAT/reports/` read-only.
- **Frontend unit, 4-clock viewport load tracker, framing, post-open `/sync`, document epoch, strict MPD & WebGL disposal lifecycle:** `npm --prefix frontend test` (`50` Vitest tests across `16` files, required to pass with `0` `act(...)` or `ECONNREFUSED` warnings).
- **Module LOC Ceilings & AST Import-Direction Gate (`Gate Y5` & `Phase R4`):** `test_y5_kernel_contract_and_restart_recovery.py` enforces `portfolio_search.py <= 950`, `final_artifact_gate.py <= 950` (`800`), `useStudioStore.ts <= 800` (`748`, `<= 750` sub-target), and `GenerativeArchitectPanel.tsx <= 650` (`506`, `<= 535` sub-target) LOC, plus `ast.parse` boundaries ensuring independent verifiers (`final_artifact_gate.py`, `imported_edit_verifier.py`, `instruction_plan_verifier.py`, `ldraw_datum_guard.py`) never import `planner.*`, `dsl.llm_synthesizer`, `workflows.*`, or `kernel_adapter`, and first-party modules outside `kernel_adapter.py`, `scene_reconstructor.py`, `final_artifact_gate.py`, and `imported_edit_verifier.py` never import `topo_brick.kernel.*` or `topo_brick.evaluation.*` directly.
- **Isolated Wheelhouse Closure & Automated Release Publishing (`Gate W5` & `release.yml`):** `.venv/bin/python scripts/verify_wheel_closure.py` verifies both the standard `torch`-free wheel (`38`-wheel closure) and the `0 CC-BY-SA` PEP 427 attribution-only wheel (`scripts/build_attribution_only_wheel.py`, build tag `0attribution_only`) inside clean `system_site_packages=False` virtualenvs (`COMPLETE_V3_1_BUNDLE`). Pushing a `v*` tag triggers `.github/workflows/release.yml` to build and verify all distributions, attach all 4 artifacts + `SHA256SUMS.txt` to GitHub Releases, and publish to PyPI via OIDC Trusted Publishing (`environment: pypi`).
- **Critical Test Path Depth Rule:** Test files under `tests/e2e/`, `tests/e2e_studio/`, and `tests/remediation/` resolve `repo_root` via `Path(__file__).resolve().parents[2]`. Keep test modules at depth `tests/<category>/test_*.py`.
- **Single-Threaded BLAS in Workers & Benchmarks:** Always run benchmarks and multiprocessing tests with `OMP_NUM_THREADS=1` (`MKL_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`).
- **Building Instructions:** `instruction_plan_verifier.py` may import only `instructions/contracts.py` and `scene_reconstructor.py`. Search limits in `sequencer.py` are counts, never clock time, so one model always gives one plan. Pictures are drawn in raw LDraw coordinates with the cameras from `drawing.py`.

## Errors, logging and observability

- **Fail Closed With Unified Boundaries:** Never bypass `parse_mpd_world_instances()`, `verify_delivered_mpd_dat_and_joints()`, or `verify_and_seal_final_artifact()`, and never add bespoke coordinate rounding loops outside `scene_reconstructor.py`.
- **Runtime Provider & Metric Honesty:** `ProviderRegistry` verifies pinned HuggingFace snapshot directory SHA + `config.json` SHA-256 and records `active_providers` plus structured `provider_selection_diagnostics`. Never fabricate non-evaluated metrics (`vlm_evaluated: false` -> `vqa_advisory_score: null`; `physical_validation_status: "UNKNOWN"`; `human_recognition_status: "UNMEASURED"`).
- **Centralized Browser Transport (`frontend/src/api/studioClient.ts`):** All frontend `fetch`, `EventSource`, and `WebSocket` calls route through `studioClient.ts` (`credentials: 'same-origin'`) behind `isStudioSessionAuthorized` so `--allow-lan --auth-token` session cookies work uniformly with `0` pre-auth protected leaks.

## Dependencies

- **Keep Heavy / Non-Permissive Libraries Out of Core `dependencies`:** Platform- or license-specific stacks belong in optional extras (`mlx`, `vision-permissive`, `extended-weights`, `e2e`).
- **Lockfile, Upstream Vendor & Static UI Parity (`Gates E0, X0, M3 & V4`):** Keep `vendor/topo_brick/` byte-identical to `vendor/UPSTREAM_LOCK.json`, `model-provenance-lock.json` identical to `src/mixer_architect/assets/model-provenance-lock.json`, and `frontend/dist/` identical to `src/mixer_studio_server/static_ui/`.
- **Zero Personal Paths or Hostnames (`Gates M3 & V4`):** Automated tests scan `src/`, `frontend/src/`, `README.md`, active `docs/`, `UAT/`, and `.kb/` to forbid hardcoded developer paths or private Tailscale hostnames.
- **Untouched Upstream Repositories:** Never modify or push to `jacobrsullivan/topographical-tensors` or `jacobrsullivan/LDRAW-CORE-VIEWER`; `vendor/topo_brick/` must contain zero local shims.

## Change checklist

1. Run `.venv/bin/python scripts/sync_upstream_topo_brick.py --check` and `.venv/bin/ruff check src tests benchmarks scripts UAT` (`0` errors).
2. If `frontend/` changed: run `npm --prefix frontend run build && npm --prefix frontend test` (auto-syncs `src/mixer_studio_server/static_ui/`), plus `.venv/bin/python scripts/verify_wheel_closure.py`.
3. Run both `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`176 passed`) and `MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`175 passed, 1 skipped`), and clean any temporary `build/` or `dist*/` artifacts.
4. Update matching `.kb/` docs (`last-verified` + `verified-against`), `README.md`, and folder `INDEX.md` files (`test_v4` verifies CLI commands, relative Markdown links, and `.kb/INDEX.md` registration automatically).
