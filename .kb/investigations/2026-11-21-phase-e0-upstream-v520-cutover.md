---
title: How Phase E0 cut over to verbatim published topo_brick v5.2.0 with zero local shims
type: investigation
status: superseded
created: 2026-11-21
last-verified: 2026-11-21
verified-against: 4f6ce3e
superseded-by: 2026-11-22-phase-x0-upstream-v521-cutover.md
---

# How Phase E0 cut over to verbatim published topo_brick v5.2.0 with zero local shims

## Question

How did `Phase E0` ([extension-implementation-plan.md](../../docs/plans/archive/extension-implementation-plan.md)) retire the interim `vendor/topo_brick/kernel/phase11_extensions.py` prototype and bind `AI-LDRAW-MIXER` directly to the published `jacobrsullivan/topographical-tensors@v5.2.0` (`ab45192988829c4ee5607446549bc2df13470b4a`) release with zero local modifications inside `vendor/topo_brick/`?

## Answer

`scripts/sync_upstream_topo_brick.py` replaced `vendor/topo_brick/` byte-for-byte from `src/topo_brick/` at tag `v5.2.0` (`58` files, locked in `vendor/UPSTREAM_LOCK.json` and enforced by `Gate E0` in `tests/architect/test_e0_upstream_kernel_parity.py`), while first-party `mixer_architect` adapters reconciled upstream `v5.2.0` signatures, `schema_version == "1.1.0"` color-complete `VerificationObligations`, `HierarchicalMacroBlockPlanner` (`< 0.3 s` `873`-piece megastructure realization), and `LDConfig.ldr` full-crosswalk chromatic refinement (`src/mixer_architect/perception/chromatic_refiner.py`).

## Evidence

1. **Verbatim 58-File Upstream Sync & Zero-Shim Lock (`scripts/sync_upstream_topo_brick.py`, `vendor/UPSTREAM_LOCK.json`, `Gate E0`):**
   - Permanently deleted `vendor/topo_brick/kernel/phase11_extensions.py` and synced upstream `colored_inventory_allocator.py`, `subassembly_realizer.py`, `view_priority.py`, `open_catalog_stages.py`, `phase11_five_extensions_gates.py`, and `set_10698_1_rebrickable_inventory.json`.
   - `verify_vendor_lock()` asserts exact SHA-256 byte-parity across all `58` files and zero untracked files inside `vendor/topo_brick/`.
2. **Authoritative Phase 11 & Phase 12 Contract Reconciliation (`kernel_adapter.py`, `portfolio_search.py`, `final_artifact_gate.py`):**
   - Bound `VerificationObligations`, `CERTIFICATE_SCHEMA_VERSION == "1.1.0"` (with mandatory per-operation `color_id` under `COMPLETE_V3_BUNDLE`), `InventoryShortfallReport` (`exhausted_critical_molds` & `suggested_minimum_additions`), parent-to-child insertion carving + `suppress_studless_capping_boxes` under `SMOOTH_STUDLESS`, and `HierarchicalMacroBlockPlanner` (`873` parts certified in `0.26 s`).
   - Updated `scripts/build_attribution_only_wheel.py` for upstream `v5.2.0`'s `records`-list `compiled_landmark_detail_index.json.gz` schema (`verified` in `scripts/verify_wheel_closure.py`).
3. **Full-Crosswalk Chromatic Refinement & Monotone Prefix Canonicalization (`chromatic_refiner.py`):**
   - Handled retail Set `10698-1` color codes outside upstream's 24-color solid table (`191`, `212`, `226`, `322`, `326`, `330`, `484`) via per-mold Hitchcock `milp` assignment against `color_id_crosswalk.json` and sculptural-preserving palette filtering, passing all `MARC-1..5 --require-neural-providers` gates (`94.0%` `MARC-2`, `30/30` `MARC-4A` at `0.864` IoU, `12.59 ΔE_00` `MARC-4C` excess) and all 7 ablations (`+22.76 ΔE_00` `ViewPrioritySpec` gain).

## Reproduce

```bash
.venv/bin/python scripts/sync_upstream_topo_brick.py --check
.venv/bin/ruff check src tests benchmarks scripts
cd frontend && npm test && cd ..
.venv/bin/python scripts/verify_wheel_closure.py
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py --require-neural-providers
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```
