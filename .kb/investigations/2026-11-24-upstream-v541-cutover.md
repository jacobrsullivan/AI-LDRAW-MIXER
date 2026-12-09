---
title: How AI-LDRAW-MIXER v0.8.0 incorporated published topo_brick v5.4.1 with torch-free consumer API and MPD round-trip verification
type: investigation
status: current
created: 2026-11-24
last-verified: 2026-11-24
verified-against: b530b63
supersedes: 2026-11-22-phase-x0-upstream-v521-cutover.md
---

# How AI-LDRAW-MIXER v0.8.0 incorporated published topo_brick v5.4.1 with torch-free consumer API and MPD round-trip verification

**Question:** Does published `jacobrsullivan/topographical-tensors@v5.4.1` (`079733a8e337cbb75f45b4f7f3999752cf7bf2ba`) drop cleanly into `vendor/topo_brick/` with zero local shims while preserving `v0.8.0` structural, `.dat`-alignment, conservation, and bundle invariants, and what new upstream `Phase 15`–`Phase 16.1` capabilities become active?

**Conclusion:** Yes — `topo_brick` `v5.4.1` (`80` files, `0` local edits) verifies 100% byte-for-byte via `scripts/sync_upstream_topo_brick.py --check`, activates the 45-symbol torch-free `topo_brick.api` consumer boundary, target-bound `build_relying_party_obligations()`, `verify_exported_mpd_roundtrip()` (`SO(3)` + inherited color `16` submodel checks), and origin-invariant `(10, 10, 2) LDU` world workbench frames, while keeping `7 / 8` `Gate Y0` golden builds bit-for-bit identical in SHA-256 and upgrading `route_b_photo_relief`'s open-catalog sandstone plinth from obscure LEGO color `68` (`Very_Light_Orange`) to standard `solid_54_default` color `19` (`Tan`) at `0.0 LDU` joint gap.

## Why now

Following the `v0.8.0` release (`b530b63`), upstream `jacobrsullivan/topographical-tensors` published `v5.4.1` (`Phase 15`–`Phase 16.1`: modular sculpted kernel stages, `topo_brick.api` lazy torch-free exports, world-to-workbench frame transforms, `RealizeRequestSpec` route provenance, relying-party verification builders, and fail-closed `.mpd` round-trip verification). Incorporating `v5.4.1` via the established zero-shim cutover pattern keeps `AI-LDRAW-MIXER` pinned to the latest upstream release.

## Method

Executed on top of `b530b63` (2026-11-24):

1. `.venv/bin/python3 scripts/sync_upstream_topo_brick.py --ref v5.4.1` followed by `--check` -> `"verified": true, "upstream_tag": "v5.4.1", "upstream_commit": "079733a8e337cbb75f45b4f7f3999752cf7bf2ba", "upstream_version": "5.4.1", "file_count": 80`.
2. `.venv/bin/python3 scripts/audit_ldraw_dat_frames.py` across all `16,089` compiled catalog IDs (`15,603` checked against official `.dat` files; `13,314 <= 4.5 LDU`; `351` uncalibrated port/hull outliers retained in quarantine) -> updated `src/mixer_architect/assets/ldraw_dat_frame_audit.json`.
3. Wired `topo_brick.api`, `verify_mpd_roundtrip()`, and four `v5.4.1` capability flags (`supports_consumer_api`, `supports_relying_party_obligations`, `supports_mpd_roundtrip_verifier`, `supports_world_workbench_frame`) into `src/mixer_architect/kernel_adapter.py`, `src/mixer_architect/cli.py`, and `src/mixer_architect/verification/final_artifact_gate.py`.
4. `.venv/bin/python3 scripts/capture_kernel_contract_fixtures.py` -> froze `tests/fixtures/kernel_contract_v541/` (`8` cases, `100%` `.dat` coverage, `0.0 LDU` `max_joint_gap_ldu`) while keeping historical `tests/fixtures/kernel_contract_v521/` (`Gate Y0`) and `tests/fixtures/bundles_v30_baseline/` untouched.
5. Ran `.venv/bin/python3 scripts/verify_wheel_closure.py`, `OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_ablations.py`, `OMP_NUM_THREADS=1 .venv/bin/python3 benchmarks/run_marc_suite.py --require-neural-providers` (`all_release_gates_passed: true` in `201.37 s`; `MARC-2` `48/50` = `96.0%` (`+26.0 pp` lift); `MARC-5` spawn worker RAM cut by `55%` from `251.9 MB` to `113.4 MB` and `2.19x` faster at `589.8 ms`), `npm --prefix frontend run build && npm --prefix frontend test` (`21/21`), `OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`140 passed`), and `MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q` (`139 passed, 1 skipped`).

## Findings

1. **Torch-Free `topo_brick.api` Consumer Boundary (`45` Exports):** Clean-subprocess testing (`test_v541_torch_free_consumer_api_relying_party_obligations_and_mpd_roundtrip`) confirms that importing `topo_brick.api`, resolving all `45` `SUPPORTED_CONSUMER_EXPORTS`, instantiating `TopoBrickKernel()`, realizing a target, replaying `verify_certificate_independently()` under `build_relying_party_obligations()`, and running `verify_exported_mpd_roundtrip()` leaves `"torch" not in sys.modules`.
2. **Modular Kernel Decomposition & Origin-Invariant Workbench Frame:** `v5.4.1` decomposes `construction_kernel.py` and `open_catalog_realizer.py` into `kernel/realize_policy.py` (`RealizeRequestSpec`, `ROUTE_CONSUMED_OPTIONS`), `kernel/workbench_frame.py` (exact `(10, 10, 2) LDU` world-to-workbench frame transforms), `kernel/course_solvers.py`, `kernel/constrained_repair.py`, `kernel/insertion_corridors.py`, `kernel/design_diagnostics.py`, `kernel/sculpted_primitives.py`, and `kernel/sculpted_stages/*` (`80` total files in `vendor/topo_brick/`). Non-zero world targets (e.g., `(40, -60, 0)` LDU) preserve world coordinates end-to-end through `FinalArtifactGate`.
3. **Golden Fixture Parity (`7 / 8` Bit-Identical, `1 / 8` `solid_54_default` Palette Refinement):** Seven of the eight `Gate Y0` fixtures (`route_a_biplane_open`, `route_a_biplane_attribution`, `route_a_castle_10698_400`, `route_b_mesh_hollow`, `edit_frontier_addition`, `edit_submodel_replacement`, `edit_structural_repair`) produce identical `paired_instances_sha256` and `execution_operations_sha256` digests under `v5.4.1`. On `route_b_photo_relief`, `v5.4.1`'s default `open_color_palette_mode = "solid_54_default"` maps the `(212, 184, 138)` sandstone-tan plinth to standard LEGO color `19` (`Tan`) rather than `68` (`Very_Light_Orange`) at identical `42`-brick poses and `0.0 LDU` joint gap.
4. **Certificate Schema `1.1.1`, Sculpted Alias Mediation & Wheel Provenance Continuity:** `CERTIFICATE_SCHEMA_VERSION` (`"1.1.1"`) and `PINNED_RELEASE_CATALOG_SHA256_V111` remain unchanged, so both historical `v0.7.0`/`v0.8.0` `.cert.json` bundles and newly sealed `v5.4.1` standard + `0 CC-BY-SA` attribution-only wheels pass `verify_certificate_independently()` and `verify_wheel_closure.py` without migration breaks. In addition, `KernelCapabilityAdapter._sanitize_sculpted_inventory_kwargs()` filters non-canonical decorative/variant IDs (`CATALOG_RETRIEVAL_INDEX.resolve_canonical_mold_id(pid) != pid`, such as `33291 -> 6141` in `Set 10698-1`) out of sculpted-stage solver pools while keeping strict subset conservation against `SceneInventoryLedger`, preventing `SculptedLiveSession.verify_commit_transition` counter drift on `MARC-4C` finite-kit photo reliefs with zero edits in `vendor/topo_brick/`.

## Recommendations / follow-ups

- Durable architecture, data-model, and index references have been updated in [architecture/system-design.md](../architecture/system-design.md), [architecture/data-model.md](../architecture/data-model.md), and [architecture/engineering-best-practices.md](../architecture/engineering-best-practices.md).
- Keep `get_quarantined_mold_ids()` (`351` `.dat` port/hull outliers) active until a future upstream catalog pass reconciles the remaining `75` `TIER_A` and `276` shadow records against official `.dat` geometry.
