# Contributing to `AI-LDRAW-MIXER`

Thank you for contributing to `AI-LDRAW-MIXER`! Before opening a pull request, please review the architectural invariants in [`.kb/INDEX.md`](.kb/INDEX.md) and [`docs/INDEX.md`](docs/INDEX.md).

## 1. Local Development Setup

Requires **Python 3.11+** (`uv` recommended) and **Node.js 22+** (when modifying `frontend/`).

```bash
# 1. Sync core + dev + Playwright E2E dependencies (torch-free core)
uv sync --extra dev --extra e2e
uv run playwright install chromium

# 2. Bootstrap the official LDraw Parts Library (CC-BY-4.0) for full .dat alignment & WebGL tests
uv run ai-ldraw-mixer bootstrap-ldraw

# 3. Install frontend dependencies
cd frontend && npm ci && cd ..
```

*(Note: Running `uv run pytest` without `LDRAW_DIR` installed will still execute the core unit and security suite cleanly while skipping full-library `.dat` and WebGL tests; CI sets `MIXER_REQUIRE_LDRAW=1` so `.dat` gates fail closed on every PR.)*

## 2. Core Engineering Guardrails

1. **Single-Authority & Fail-Closed Certification:** Never bypass `verify_and_seal_final_artifact()`, `verify_delivered_mpd_dat_and_joints()`, `SceneInventoryLedger` 5-bucket conservation, or `SceneRevisionStore` compare-and-swap (`expected_base_revision`).
2. **Verbatim `vendor/topo_brick/` Policy:** `vendor/topo_brick/` tracks published `topographical-tensors` releases recorded in `vendor/topo_brick/UPSTREAM_LOCK.json`. Do not add project-specific shims inside `vendor/topo_brick/`.
3. **Packaged `static_ui` Parity:** When modifying files in `frontend/src/`, run `cd frontend && npm test && npm run build` and sync the built assets into `src/mixer_studio_server/static_ui/` if updating the packaged wheel UI.
4. **Keep Heavy / Non-Permissive Libraries Out of Core `dependencies`:** Optional neural stacks (`torch`, `mlx`, `transformers`, `diffusers`) belong strictly in `[project.optional-dependencies]` (`vision-permissive`, `mlx`, `extended-weights`) with lazy runtime imports and entries in [`model-provenance-lock.json`](model-provenance-lock.json).
5. **Privacy & Hygiene:** Never commit personal filesystem paths, private hostnames/IPs, API keys, model weights, or raw `UAT/runs/` / `UAT/evidence/` binary packs.

## 3. Pre-PR Verification Checklist

```bash
# Python lint
uv run ruff check src tests benchmarks scripts UAT

# Frontend unit tests & production build check
cd frontend && npm test && npm run build && cd ..

# Isolated torch-free wheelhouse & attribution-only wheel closure check
uv run python scripts/verify_wheel_closure.py --wheelhouse /tmp/mixer-wheelhouse --build-wheelhouse

# Full pytest suite (with official LDraw library enforced)
MIXER_WHEELHOUSE_DIR=/tmp/mixer-wheelhouse MIXER_REQUIRE_LDRAW=1 OMP_NUM_THREADS=1 uv run pytest tests/ -q
```

## 4. Contribution Licensing

By submitting a pull request, you agree that your software contributions are licensed under the project's [`MIT` License](LICENSE) (and that any catalog/data contributions comply with [`DATA_LICENSE.md`](DATA_LICENSE.md)).
