---
title: How Phase X0 cut over to published topo_brick v5.2.1 and re-audited 16,089 LDraw .dat frames
type: investigation
status: superseded
created: 2026-11-22
last-verified: 2026-11-24
verified-against: b530b63
supersedes: 2026-11-21-phase-e0-upstream-v520-cutover.md
superseded-by: 2026-11-24-upstream-v541-cutover.md
---

# How Phase X0 cut over to published topo_brick v5.2.1 and re-audited 16,089 LDraw .dat frames

**Question:** Does published `jacobrsullivan/topographical-tensors@v5.2.1` (`d3b974f4061991055d35fa5c3f5afaaba966a472`) satisfy `TB-FIX-01`–`TB-FIX-05` ([topo_brick-fix-request-22Nov.md](../../docs/plans/archive/topo_brick-fix-request-22Nov.md)) with zero local shims in `vendor/topo_brick/`, and which catalog molds can be safely released from `.dat`-datum quarantine on empirical evidence?

**Conclusion:** Yes — `topo_brick` `v5.2.1` (`61` files, `0` local edits) calibrates `38` curated `TIER_A` molds to `0.0 LDU` against official `.dat` geometry (including `3957b.dat`, now seated directly on the biplane upper wing at `0.0 LDU` gap under both `FULL_COMPILED_CATALOG` and `ATTRIBUTION_ONLY_CATALOG`), cuts `MARC-1..5` wall-clock runtime by `20%` (`259.64 s` -> `207.46 s`), aligns CIELAB colors to `LDConfig.ldr`, and upgrades certificates to schema `"1.1.1"` (`ground_plane_z_ldu` + `S8` wheel provenance) while `351` remaining port/hull outliers stay safely quarantined.

## Why now

`Phase X0` of [remediation-plan-22Nov.md](../../docs/plans/archive/remediation-plan-22Nov.md) gated upstream `topo_brick` adoption on empirical verification of `TB-FIX-01`–`TB-FIX-05` once the kernel team published `v5.2.1`.

## Method

Ran at commit `779adad` (2026-11-22):

1. `.venv/bin/python3 scripts/sync_upstream_topo_brick.py --ref v5.2.1` followed by `--check` -> `"verified": true, "upstream_tag": "v5.2.1", "upstream_commit": "d3b974f4061991055d35fa5c3f5afaaba966a472", "file_count": 61`.
2. `.venv/bin/python3 scripts/audit_ldraw_dat_frames.py` across all `16,089` compiled catalog IDs against the pinned official LDraw library -> updated `src/mixer_architect/assets/ldraw_dat_frame_audit.json`.
3. `.venv/bin/pytest tests/architect/test_e0_upstream_kernel_parity.py tests/architect/test_x1_dat_alignment_and_3d_csg_color.py -q` -> `Gate E0`, `Gate X0`, and `Gate X1` (`7/7` passed).
4. `.venv/bin/python3 scripts/verify_wheel_closure.py` -> `"passed": true`, `WHEEL_INSTALL_MODE=isolated_dependency_closure` for both standard and `0 CC-BY-SA` attribution-only wheels.
5. `OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_marc_suite.py --require-neural-providers` -> `all_release_gates_passed: true` in `207.46 s`.
6. Full qualification suites: `npm --prefix frontend test` (`19/19`), `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`123 passed`), and `MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`122 passed, 1 skipped`).

## Findings

1. **Per-Mold `.dat` Calibration (`TB-FIX-01`, `TB-FIX-03`):** `ldraw_calibrated_frames.py` calibrated `38` previously uncalibrated `TIER_A` molds (`113 -> 75`), including `3957b`, `3039`, `3040b`, `3037`, `30374`, `85984`, `54200`, `60481`, `2357`, `3660`, `3665`, `4286`, and `93273`. `verify_delivered_mpd_dat_and_joints()` confirms `3957b.dat` seats on `macro_biplane_aircraft` with `0.0 LDU` contact gap and `<= 0.05 LDU` export/import round-trip drift across `C4_Z_ROT_IDS`.
2. **Remaining Port/Hull Outliers Retained in Quarantine:** `351` molds (`75` `TIER_A` such as `44728`, `26604`, `4733`, `87081` + `276` shadow records such as `58176`) still carry `tier_a_catalog.py` / shadow port or hull definitions that differ from official `.dat` geometry (`> 4.5 LDU` or inverted normals) and remain automatically quarantined by `get_quarantined_mold_ids()` in `src/mixer_architect/verification/ldraw_datum_guard.py`.
3. **Solver Deadlines, `LDConfig.ldr` Palette & Schema `1.1.1` (`TB-FIX-02`, `TB-FIX-04`, `TB-FIX-05`):** Cooperative `max_wall_clock_s` deadlines are active in `open_catalog_realizer.py` and `subassembly_realizer.py`; `ldraw_palette.py` matches `LDConfig.ldr` CIELAB values (`0.0` drift); `CERTIFICATE_SCHEMA_VERSION == "1.1.1"` binds `ground_plane_z_ldu` and `S8` `attribution_only_catalog_lock.json` wheel provenance while `final_artifact_gate.py` preserves legacy `"1.1.0"` verification (`allow_legacy_schema_1_1=True`).
4. **Warm-Session Authoritative CAS Sync (`ws_session.py`, `StudioApp.tsx`, `sessionSyncHelper.ts`):** Separating `authoritative_scene_revision` (committed `SceneRevisionStore` token) from `scene_revision` (client display token) ensures uncertified/colliding manual edits neither poison subsequent job submissions with `STALE_REVISION_CONFLICT` nor weaken mid-job user-edit protection.

## Recommendations / follow-ups

- Durable architecture, data-model, and operations updates from `Phase X0` have been carried into [architecture/system-design.md](../architecture/system-design.md), [architecture/data-model.md](../architecture/data-model.md), and [operations/local-models-and-clean-wheel.md](../operations/local-models-and-clean-wheel.md).
- Keep `get_quarantined_mold_ids()` active until a future `topo_brick` release reconciles the remaining `75` `TIER_A` and `276` shadow port/hull definitions against `.dat` geometry.
