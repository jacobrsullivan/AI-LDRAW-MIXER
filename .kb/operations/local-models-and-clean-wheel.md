---
title: Provision local models and build attribution-only wheels
type: operations
status: current
created: 2026-11-21
last-verified: 2026-12-11
verified-against: v0.8.1 (a4c1442)
---

# Provision local models and build attribution-only wheels

**Use when:** Setting up SHA-verified local MLX/vision weights on a workstation for `LOCAL_ONLY` operation, or building a commercial-safe `CC-BY-4.0` + `MIT` Python wheel stripped of `CC-BY-SA-4.0` LDCad Shadow records.

## Preconditions

- Clean working tree of `AI-LDRAW-MIXER` (`v0.8.1`, `topo_brick` `v5.4.1`) with Python `>= 3.11` `.venv` installed (`uv sync --extra dev --extra mlx --extra vision-permissive` on Apple Silicon, or `uv sync --extra dev --extra vision-permissive` on Linux).
- Outbound HTTPS access to `huggingface.co` (required only during `models setup --download`; zero network access needed afterward).
- Confirm lockfile and upstream vendor parity before starting:
  ```bash
  .venv/bin/python scripts/sync_upstream_topo_brick.py --check
  cmp -s model-provenance-lock.json src/mixer_architect/assets/model-provenance-lock.json && echo "OK: lockfiles match"
  ```

## Steps

1. **Inspect current local model cache and pinned snapshot/config SHA-256 status:**
   ```bash
   .venv/bin/ai-ldraw-mixer models status
   ```
   `ProviderRegistry` checks `<data_dir>/models/hub` (`AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR`) and `$HF_HOME/hub` for each pinned 40-char snapshot revision directory and verifies its `config.json` SHA-256 digest against `model-provenance-lock.json`.

2. **Preview (dry-run) and download permissive local snapshots (`--download`):**
   ```bash
   # Preview eligible MIT/Apache-2.0 downloads without network writes:
   .venv/bin/ai-ldraw-mixer models setup --policy STRICT_PERMISSIVE_DEFAULT --dry-run

   # Download pinned revisions into <data_dir>/models/hub:
   .venv/bin/ai-ldraw-mixer models setup --policy STRICT_PERMISSIVE_DEFAULT --download
   ```
   Re-run `.venv/bin/ai-ldraw-mixer models status` to confirm cached permissive providers report verified snapshot paths.

3. **(Optional) Export a standalone attribution-only catalog JSON.gz:**
   ```bash
   .venv/bin/ai-ldraw-mixer catalog export-attribution-only --output /tmp/catalog_attribution_only.json.gz
   ```

4. **Build and audit a self-contained attribution-only Python wheel (`DATA_LICENSE.md` compliance):**
   ```bash
   .venv/bin/python scripts/build_attribution_only_wheel.py --out-dir dist-attribution-only
   ```
   `build_attribution_only_wheel.py` strips all `TIER_B_*` (`CC-BY-SA-4.0` LDCad Shadow) records from `topo_brick/interface/compiled_ldraw_catalog.json.gz`, stamps `attribution_only_catalog_lock.json` (`S8` `trusted_custom_catalog_sha256` for schema `1.1.1` independent verification), updates `compiled_catalog_manifest.json`, builds the wheel, and verifies inside the `.whl` zip that `cc_by_sa_records_included == 0` while leaving the repository working tree clean. (On tagged GitHub Releases, `.github/workflows/release.yml` also publishes this wheel with a valid PEP 427 build tag as `ai_ldraw_mixer-<version>-0attribution_only-py3-none-any.whl` alongside automated OIDC Trusted Publishing to PyPI under `environment: pypi`.)

## Verify

Run the isolated wheelhouse dependency-closure gate (`scripts/verify_wheel_closure.py`), which installs both the standard `0.8.1` wheel and the attribution-only `0.8.1` wheel into fresh `system_site_packages=False` virtual environments via `--no-index --find-links <wheelhouse>`, audits `site-packages` to forbid external `.pth` path/hook bridges, and runs `build` + `verify` (`COMPLETE_V3_1_BUNDLE`):

```bash
# Populate/update the local wheelhouse and verify isolated dependency closure for both wheels:
.venv/bin/python scripts/verify_wheel_closure.py --build-wheelhouse

# Qualify neural Route B providers (BiRefNet_lite + Depth-Anything-V2-Small) with zero fallback:
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py --require-neural-providers
```

## Rollback

- Remove `dist-attribution-only/` if discarding a wheel build (`rm -rf dist-attribution-only`).
- To clear a corrupted HuggingFace snapshot, delete the offending `models--*` folder under `<data_dir>/models/hub/` and re-run Step 2 with `--download`.

## Failure modes

- **Dry-run only (`dry_run: true`) when running `models setup` without `--download`:** By design, `models setup` defaults to `--dry-run` so license disclosures are shown before fetching multi-GB weights; pass `--download` explicitly to download.
- **`config.json` SHA-256 mismatch:** Delete the corrupted `snapshots/<revision>` folder and re-run `models setup --policy STRICT_PERMISSIVE_DEFAULT --download`.
