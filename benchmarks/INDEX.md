# Benchmarks & Ablations Index (`benchmarks/`)

This directory contains the frozen evaluation fixtures, executable benchmark runners, and recorded `v0.8.1` (Rev 5 + per-family provenance) verification results for the **`MARC-1`–`MARC-5` Release Gates** and the **7 Controlled Matched-Budget Ablations** (`human_recognition_status: "UNMEASURED"`).

For full requirement definitions of `MARC-1..5`, see [`../docs/architecture/mixer_architect-technical-requirements.md`](../docs/architecture/mixer_architect-technical-requirements.md) (§5) and [`../docs/plans/archive/remediation-v060-plan.md`](../docs/plans/archive/remediation-v060-plan.md) (`W5.2`).

---

## Running the Benchmarks

Run from the repository root with single-threaded BLAS (`OMP_NUM_THREADS=1`) for deterministic timing and memory profiling:

```bash
# Release qualification on hosts with pinned local weights (enforces zero non-neural fallback)
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py --require-neural-providers

# Offline / clean-room CI run (always executes and gates marc4c_deterministic_offline)
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py

# Run all 7 matched-budget architectural, hollowing & perceptual ablations (writes benchmarks/results/ablation_summary.json)
OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_ablations.py
```

---

## Directory Structure

```text
benchmarks/
├── INDEX.md                                   # This navigation guide
├── run_marc_suite.py                          # Executable MARC-1..5 (Rev 5) release verification runner
├── run_ablations.py                           # Executable 7-arm (Rev 5) controlled ablation runner
├── fixtures/                                  # SHA-256 frozen held-out inputs (never tuned against)
│   ├── frozen_fixtures_sha256.json            # Integrity hashes for all JSON + MARC-4C photo/mask fixtures
│   ├── marc1_adversarial_mutations.json       # 6 post-export .mpd / certificate / ledger tamper specs
│   ├── marc2_heldout_50_prompts.json          # 50 held-out architectural prompts + 3 motion blocks
│   ├── marc4_30_reference_subjects.json       # 30 stratified synthetic lit 3D reference subjects
│   ├── marc4c_real_photos/                    # 6 CC0-1.0 single-subject museum photos + GT masks + manifest.json
│   └── spike_s1_measurements.json             # Measured Apple M4 Pro model latency/memory profile
└── results/                                   # Latest verified v0.8.1 JSON outputs
    ├── marc_verification_summary.json         # Full MARC-1..5 results (all_release_gates_passed = true)
    └── ablation_summary.json                  # Full 7-ablation comparison metrics
```

---

## Latest Verified Results (`v0.8.1`, Rev 5)

| Suite | Gate Criterion | Measured Result | Status |
| :--- | :--- | :--- | :---: |
| **`MARC-1`** | `100%` tamper rejection (`n = 6` post-export mutations) | **`6 / 6` (`100.0%`) rejected** | PASS |
| **`MARC-2`** | `>= 80%` held-out architectural predicates (`n = 50`, matched `3/2` budget), `>= +15 pp` macro lift, `3/3` motion blocked | **`100.0%` full success** (`50/50`) vs. `70.0%` zero-macro (**`+30.0 pp` lift**), **`3/3` motion blocked** | PASS |
| **`MARC-3`** | `6/6` certified, `0` colored overruns across `150 ⊂ 400 ⊂ 790` + `3` adversarial kits; monotone volume | **`6 / 6` certified, `0` overruns** (`2.71M <= 5.27M <= 5.29M LDU³`) | PASS |
| **`MARC-4A`** | `30/30` certified synthetic 3D subjects, `0` overruns, `>= 0.80` 2D silhouette IoU (`100%` `.dat` mesh coverage) | **`30 / 30` certified**, **`0.896` mean 2D IoU** (`1.00` `.dat` coverage) | PASS |
| **`MARC-4B`** *(Synthetic Rendered Image Regression)* | `6/6` certified rendered RGB images (`OPEN_CATALOG` & `10698-1`), `0` overruns, `>= 0.68` `source_photo_silhouette_iou_2d`, `<= 20.0` `ΔE_00` | **`6 / 6` certified**, **`0.698` IoU / `15.61 ΔE_00`** (`0.704` IoU on `10698-1`, `0` overruns) | PASS |
| **`MARC-4C` (`LOCAL_ONLY`)** *(Single-Subject Museum Photo Regression)* | `6/6` certified `CC0-1.0` museum photos (`OPEN_CATALOG` & `10698-1`), `0` overruns, `>= 0.58` camera-registered IoU, `>= 0.60` bbox-aligned IoU, `<= 22.0` open `ΔE_00`, `<= 13.5` finite-kit excess `ΔE_00` over Kantorovich stock oracle | **`6 / 6` certified**, **`0.694` open / `0.654` `10698-1` camera-registered IoU**, **`0.690` / `0.627` bbox-aligned IoU**, **`11.57 ΔE_00` open**, **`17.82 ΔE_00` `10698-1`** (`9.34` stock oracle, **`8.07 ΔE_00` excess**; `BiRefNet_lite` + `Depth-Anything-V2-Small`) | PASS |
| **`MARC-4C` (`OFFLINE`)** *(Deterministic Photo Regression)* | `6/6` certified `CC0-1.0` museum photos (`OPEN_CATALOG` & `10698-1`), `0` overruns, `>= 0.54` bbox-aligned IoU, `<= 22.0` open `ΔE_00`, `<= 15.0` finite-kit excess `ΔE_00` over Kantorovich stock oracle | **`6 / 6` certified**, **`0.676` open / `0.639` `10698-1` bbox-aligned IoU**, **`13.75 ΔE_00` open**, **`9.57` stock oracle**, **`7.89 ΔE_00` excess** (`0` overruns) | PASS |
| **`MARC-5`** | `0` license policy leaks; `topo_brick 5.4.1` (`schema 1.1.1`); `<= 32 GB` ceiling & `<= 256 MB` live `ri_phys_footprint` drift over `10` jobs | **`0` leaks**, **`topo_brick 5.4.1` (`schema 1.1.1`)**, **`+47.32 MB` live footprint drift** (`1,307.6 MB` peak live footprint; `113.7 MB` worker RAM) | PASS |

> **Scope Notes:**
> - **`MARC-4C` Scope (`SINGLE_SUBJECT_MUSEUM_PHOTOGRAPH_REGRESSION_CC0`):** Evaluates `n = 6` studio-lit single-subject museum object photographs against independent ground-truth masks; wild/cluttered backgrounds and multi-view 360° photography remain outside default `2.5D` relief scope. On `10698-1`, finite-kit `ΔE_00` excess reflects mold-by-color scarcity (`0` white `3001`/`3003`/`3010`/`3039` bricks and only `4` white + `8` light-bluish-grey `3004` bricks across `790` pieces).
> - **Ablation 6 Scope (`ablation_6_direct_field_vs_simulated_coarse_uv_bake`):** Compares direct vertex-field sampling (`10.22 ΔE_00`) against a simulated `8x8` coarse UV atlas round-trip with adjacent-texel seam blur (`20.42 ΔE_00`, `-10.21 ΔE_00` reduction) rather than an external third-party GLB exporter; `ablation_7` confirms `+22.76 ΔE_00` camera-face improvement from `ViewPrioritySpec`.
