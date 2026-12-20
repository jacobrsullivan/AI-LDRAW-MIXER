# Utility & Qualification Scripts Index (`scripts/`)

This directory contains standalone maintenance, packaging, dataset-pinning, and hardware-qualification scripts used during release engineering and benchmark preparation. Normal users do **not** need these scripts to run `ai-ldraw-mixer` (use the `ai-ldraw-mixer` CLI documented in [`../README.md`](../README.md) instead).

---

## Directory Structure

```text
scripts/
├── INDEX.md                                   # This navigation guide
├── audit_ldraw_dat_frames.py                  # Audits all 16,089 catalog IDs against official LDraw .dat frames & studs
├── build_attribution_only_wheel.py            # Builds a CC-BY-4.0 + MIT wheel (zero CC-BY-SA shadow records)
├── build_blinded_recognition_pack.py          # Generates unbadged static & rotatable WebGL blinded recognition packs
├── build_bricklink_part_numbers.py            # Extracts BrickLink part numbers from LDraw !KEYWORDS lines
├── build_pinned_inventories_and_crosswalk.py  # Regenerates pinned Set 10698-1 kits & color crosswalk JSONs
├── calibrate_two_pass_vlm_critic.py           # Phase V2-cal 12-sheet x 3-repeat Qwen3-VL-8B calibration benchmark
├── capture_kernel_contract_fixtures.py        # Freezes paired instance/pose/color + 100% .dat v5.4.1 golden fixtures
├── freeze_marc_benchmarks.py                  # Generates & SHA-256 freezes MARC-1/2/4 benchmark fixtures
├── render_aircraft_side_by_side_comparison.py # Renders v0.8.1 vs. v0.8.2 sculpted biplane side-by-side comparison PNG
├── run_uat_26nov_matrix.py                    # Reproducible 1440/768 Chromium+Firefox candidate UAT sign-off matrix
├── score_blinded_responses.py                 # Computes Clopper-Pearson 95% CIs & confusion tables by condition/archetype
├── sync_upstream_topo_brick.py                # Verbatim sync & SHA-256 parity verifier for vendor/topo_brick (v5.4.1)
├── verify_wheel_closure.py                    # Isolated --no-index wheelhouse dependency-closure & .pth bridge gate
└── spikes/
    └── profile_route_b_providers.py           # Profiles local MLX & MPS vision models on Apple Silicon
```

---

## Script Reference

| Script | Purpose & Usage |
| :--- | :--- |
| [`build_attribution_only_wheel.py`](build_attribution_only_wheel.py) | Stages a clean temporary copy of the repository, strips `CC-BY-SA-4.0` Tier-B LDCad Shadow records from the compiled catalog, and builds an attribution-only (`CC-BY-4.0` + `MIT`) `.whl` (`DATA_LICENSE.md` compliance):<br>`.venv/bin/python scripts/build_attribution_only_wheel.py --out-dir dist-attribution-only` |
| [`build_bricklink_part_numbers.py`](build_bricklink_part_numbers.py) | Writes `src/mixer_architect/assets/inventories/bricklink_part_numbers.json` from the official LDraw library, keeping only parts whose BrickLink number differs. `--check` reports whether the packaged table is current. |
| [`build_pinned_inventories_and_crosswalk.py`](build_pinned_inventories_and_crosswalk.py) | Compiles `src/mixer_architect/assets/inventories/color_id_crosswalk.json`, official Set `10698-1` nested kits (`150 / 400 / 790`), and the 3 adversarial kits from `LDConfig.ldr` and raw Rebrickable CSVs (`REBRICKABLE_RAW_DIR`). |
| [`freeze_marc_benchmarks.py`](freeze_marc_benchmarks.py) | Deterministically generates the held-out `MARC-1`, `MARC-2`, and `MARC-4` JSON fixtures under [`../benchmarks/fixtures/`](../benchmarks/INDEX.md) and writes `frozen_fixtures_sha256.json`. |
| [`sync_upstream_topo_brick.py`](sync_upstream_topo_brick.py) | Syncs `vendor/topo_brick/` byte-for-byte from published `jacobrsullivan/topographical-tensors@v5.4.1` (`0` local shims), writes [`../vendor/UPSTREAM_LOCK.json`](../vendor/UPSTREAM_LOCK.json), and verifies 80-file SHA-256 parity (`--check`):<br>`.venv/bin/python scripts/sync_upstream_topo_brick.py --check` |
| [`audit_ldraw_dat_frames.py`](audit_ldraw_dat_frames.py) | Audits all `16,089` compiled catalog IDs against the pinned official LDraw library (`<= 4.5 LDU`, `4.5–6.0 LDU`, `> 6.0 LDU`, and male-stud orientation checks), writing `src/mixer_architect/assets/ldraw_dat_frame_audit.json`. |
| [`build_blinded_recognition_pack.py`](build_blinded_recognition_pack.py) & [`score_blinded_responses.py`](score_blinded_responses.py) | Generates `pack_sha256`-bound, randomized, unbadged `STATIC_STARTING_VIEW` and self-contained 3D `.dat` `ROTATABLE_WEBGL` human recognition trial packs and scores `HUMAN_PARTICIPANT` responses with exact `95%` Clopper-Pearson binomial confidence intervals while rejecting anonymous, duplicate, cross-arm, mismatched-pack, and `SCRIPTED_HARNESS_VALIDATION` / `SYNTHETIC_REHEARSAL` rows (`human_recognition_status: "UNMEASURED"` until human data is collected). |
| [`run_uat_26nov_matrix.py`](run_uat_26nov_matrix.py) | Executes `pr`, `candidate`, or `--subset` UAT qualification journeys via [`../UAT/uat_harness/`](../UAT/README.md) across `--browsers chromium firefox` and `--widths 1440 768`, preallocating `planned_ledger.json` in an exclusive output directory, indexing raw + canonical SHA-256 byte manifests, and emitting both `run_summary.v2.json` and `uat_26nov_matrix_summary.json` (verified offline by `UAT/scripts/verify_evidence.py`). |
| [`capture_kernel_contract_fixtures.py`](capture_kernel_contract_fixtures.py) | Captures the `8` paired `(brick_instance_id, submodel_instance_path, part_id, resolved_color_id, world_R_rounded, world_t_rounded)` + `100%` `.dat`-verified `v5.4.1` golden fixtures under `tests/fixtures/kernel_contract_v541/` while preserving historical `tests/fixtures/kernel_contract_v521/` (`Gate Y0`) and `tests/fixtures/bundles_v30_baseline/` (`Gate Y5`). |
| [`verify_wheel_closure.py`](verify_wheel_closure.py) | Installs both standard and attribution-only `ai-ldraw-mixer` (`v0.8.1`) wheels into isolated virtualenvs (`system_site_packages=False`, `--no-index --find-links <wheelhouse>`), prohibits `zz_deps.pth` / external `.pth` bridges, and verifies `build` + `verify` (`COMPLETE_V3_1_BUNDLE`):<br>`.venv/bin/python scripts/verify_wheel_closure.py --build-wheelhouse` |
| [`calibrate_two_pass_vlm_critic.py`](calibrate_two_pass_vlm_critic.py) | Executes the `Phase V2-cal` `12`-sheet (`4` known-good, `4` known-bad, `4` non-aircraft distractors) × `3`-repeat qualification benchmark against pinned local `Qwen3-VL-8B-Instruct-4bit` (`qwen3_vl_8b_mlx`, or `--offline` corpus smoke), enforcing Pass 1 unprimed recognition (`>= 3/4` hits, `0/4` distractor aircraft false alarms), Pass 2 monotonic `good - bad >= +0.75` margins & `bad87` floating-mast tile citation, and `max_abs_axis_diff <= 1` repeatability (`Issue #19b`). |
| [`render_aircraft_side_by_side_comparison.py`](render_aircraft_side_by_side_comparison.py) | Renders a deterministic side-by-side 4-view comparison PNG contrasting the pre-`#16` boxy biplane (`0.9468` rectangular share) against the sculpted `airplane_v082_calibrated` biplane (`111` parts, `23` molds, `0.6847` rectangular share, `Issue #16`). |
| [`spikes/profile_route_b_providers.py`](spikes/profile_route_b_providers.py) | Measures cold load, warm inference latency, and peak unified-memory footprint across `Qwen3-VL-8B-Instruct-4bit` (MLX), `BiRefNet_lite` (MPS), and `Depth-Anything-V2-Small` (MPS), writing `benchmarks/fixtures/spike_s1_measurements.json` (documented in [`../docs/research/spike-s1-provider-qualification.md`](../docs/research/spike-s1-provider-qualification.md)). |
| [`reseal_container_showcase_examples.py`](reseal_container_showcase_examples.py) | Verifies all 6 packaged showcase `.mixer.zip` archives against `/opt/ldraw` during `Dockerfile.vercel` container image builds (re-sealing platform `libm` cylinder CSG vertex digests if needed while enforcing 6-fold equilibrium, `.dat` joint seating, conserved ledgers, and `5x5x6 LDU` volumetric IoU). |
