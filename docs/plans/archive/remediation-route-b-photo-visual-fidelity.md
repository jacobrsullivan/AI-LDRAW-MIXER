# Route B Photo-to-Brick Visual Fidelity Remediation Plan (`PB-01`..`PB-05`)

**Status:** In Implementation (`feat/route-b-photo-visual-fidelity`)  
**Baseline Benchmark:** 10-Image Studio UAT (`2026-12-16`, `main @ af00b3b`): `100%` mechanical/clutch/reopen/provenance pass, `0.6627` mean 2D front `IoU`, `12.20` mean de-lighted $\Delta E_{00}$, `0 / 4` enclosed handle loops preserved, `0 / 10` blinded 6-view `Qwen3-VL-8B` Pass 1 subject recognition.

---

## 1. Root-Cause Summary

1. **`PB-01` — Anisotropic Aspect Squash & Coarse `14×15` (`140×120 LDU`) Ceiling:**  
   `reconstruct_field_from_single_image` hardcoded `nx_cols = 14, nz_rows = 15` (`140×120 LDU`, `aspect = 1.167`) whenever `aspect < 1.15` (`8 / 10` subjects), stretching tall subjects (`aspect = 0.56..0.68`) up to `2.08×` horizontally and collapsing `1`-stud branch/handle gaps on a `7`-stud-wide lattice.
2. **`PB-02` — Flat-Backed 2.5D Slab vs. True 3D Volumetric Inflation:**  
   Subjects with `aspect < 1.15` received a flat-backed `30..90 LDU` Y-slab (`y_front = 45 - 0.58 * dy`), giving narrow mushroom stems the same Y-depth as wide mushroom caps and turning cylindrical vases/jars/trophies into rectangular walls in `TOP_PLANFORM` and `RIGHT_SIDE`.
3. **`PB-03` — Open C-Hooks Instead of Closed Handle Loops (`0 / 4`):**  
   `_extract_loop_aperture_holes` rejected apertures with `0.36 < cx_u < 0.64`, `hole_collar_crop` was disabled for `aspect < 1.15`, thin `BiRefNet_lite` lower handle return straps straddled `20-LDU` stud boundaries (`< 24 / 64` sub-voxels), and underside overhang exclusions (`z = 0..lz_top`) could sever lower handle return bridges.
4. **`PB-04` — De-Lighting Hue/Luminance Collapse & Missing Full-Crosswalk Camera Recoloring:**  
   `delight_mesh_vertex_albedo` grouped dark black (`L* < 25`) with bright white (`L* > 80`) in the same `(r, g)` chromaticity bin (`gain = 3.2×`, turning black pedestals/eyes into light gray), overwrote crisp white spots (`IMG-08`) as `"specular glare"`, desaturated deep reds/greens via per-channel `255` clipping + double de-lighting, and left `OPEN_CATALOG` on `topo_brick`'s 24-color vertex mean without camera-projected `LDConfig.ldr` crosswalk recoloring or focal accent (`beak`/`eye`/`spot`) preservation.
5. **`PB-05` — Uncapped Lateral SNOT Studs & Unsculpted Top Steps:**  
   Base `OPEN_CATALOG` retrieval allowed bare side-stud SNOT bricks (`11211`, `87087`, `30414`, `4733`) with unmated sideways studs on smooth ceramic/trophy walls (misread by `Qwen3-VL-8B` as `"Toy car"` wheels) and lacked a target-gradient top-surface curved-slope/tile sculpting & `1×1` round-tile focal spot/eye pass.

---

## 2. Five-Pillar Remediation Architecture (`0` Edits in `vendor/topo_brick/`)

### Pillar 1 — Aspect-Exact High-Resolution Sculptural Sizing (`perception/field_adapters.py`)
- Preserve exact foreground crop aspect ratio `(nx_cols * dx_cell) / (nz_rows * dz_cell) ≈ cw / ch` across **all** aspect ratios (`0.30 .. 3.0`).
- Scale target physical envelope to `220..300 LDU` major span (`11–15` studs / `28–38` plates) with `>= 160..180 LDU` minor span for standard `CALIBRATED` builds (`>= 200 LDU` horizontal span whenever enclosed loop apertures or multi-branch concavities exist), aligned symmetrically around an exact `20-LDU` stud midplane `y_mid`.

### Pillar 2 — Hybrid 3D Axisymmetric Revolution + Symmetric Medial-Chord 3D Inflation (`perception/field_adapters.py`)
- **Axisymmetric / Bilaterally Symmetric Core (`sym_iou_x >= 0.76`):** Reconstruct central trunk/bowl/cap/pot cross-sections as true 3D solids of revolution (`half_y = sqrt(max(0, r_core^2 - dx_axis^2))`, with square cross-section on rectangular base plinths and recessed hollow top rims on open-topped cylindrical/chalice vessels), while keeping detached side branches and handle straps on a stud-aligned `40 LDU` (`2`-stud) midplane `[y_mid - 20, y_mid + 20]`.
- **Asymmetric Profile 3D Inflation (`sym_iou_x < 0.76`):** Symmetrically inflate around `y = y_mid` using 2D medial Euclidean distance + local chord radius blended with neural `Depth-Anything-V2-Small` depth so bodies/heads form plump 3D volumes (`>= 60 LDU` belly-to-limb taper) while beaks, tails, spouts, and handles taper to centered `40 LDU` (`2`-stud) midplane features.

### Pillar 3 — Guaranteed 4-Sided Topological Loop-Handle Closure (`perception/field_adapters.py`)
- Generalize `_extract_loop_aperture_holes` across lateral, bilateral, and central/stirrup enclosed apertures (`area >= max(36, 0.005 * fg_area)`, `fill_ratio >= 0.20`).
- Snap every enclosed hole exclusion `[hx0..hx1, hz0..hz1]` to exact `20-LDU` stud × `8-LDU` plate coordinates (`>= 20 LDU` wide × `>= 24 LDU` tall), explicitly union a stud-aligned 4-sided structural loop frame (`outer post` + `upper arch bridge` + `lower return bridge`, each `>= 20 LDU` × `40 LDU` × `16 LDU`) into the target `Manifold`, and cap underside overhang exclusions below `hz0 - 16` so `forbidden_tb` never severs lower handle returns.

### Pillar 4 — Chroma-Safe De-Lighting & Camera-Projected Focal-Salience Recoloring (`perception/delighting.py`, `perception/chromatic_refiner.py`)
- Separate low-saturation chromaticity bins by luminance tier (`dark < 58`, `mid 58..145`, `bright > 145`), protect compact crisp-edged white markings/spots from specular-glare overwriting, and bound per-pixel gain below `252 / max_channel` to eliminate RGB-clipping desaturation; remove redundant second vertex de-lighting on single-image fields.
- Add `recolor_open_catalog_from_source_photo`: project every `OPEN_CATALOG` brick into the de-lighted source foreground image, preserve high-contrast minority focal accents ($\Delta E_{00} \ge 19.0$, e.g. orange beaks, black eyes/pedestals, white spots, green leaves), map to curated solid `LDConfig.ldr` colors (or `Trans-Clear 47` / `Trans-Light Blue 41` when clear glass cues are active), and preserve warm support harmonization (`test_z3` / `UAT-005`).

### Pillar 5 — Bare-SNOT Suppression, Target-Gradient Slope Sculpting & Focal `98138.dat` Eye/Spot Seating (`perception/route_b_sculptor.py`)
- Exclude bare side-stud SNOT bricks/brackets (`11211`, `87087`, `30414`, `4733`, `22885`, `32952`, `99207`, `99780`, `99781`, `44728`) from base volumetric `Route B` `allowed_part_ids`.
- Add `sculpt_and_decorate_route_b_open_catalog`:
  1. Target-gradient top-surface curved-slope (`11477`, `85984`, `54200`, `3040b`) and smooth-tile (`3069b`, `3068b`, `3070b`) atomic swaps (`_try_atomic_swap`),
  2. Automatic `1×1` round tile (`98138.dat`) seating on exposed upward cap/dome studs (e.g. white toadstool spots) and capped lateral `87087.dat + 98138.dat` symmetric eyes on profile heads when compact circular high-contrast spots are detected in the source photograph,
  3. Full `-Z` monotone trace canonicalization and `verify_delivered_mpd_dat_and_joints` guard with zero-regression fallback.

---

## 3. Verification Gates

1. **Existing Unit & Remediation Gates (`100%` Green):** `test_z3_teapot_three_feature_fidelity.py`, `test_r0_uat_rc2_reproducers.py`, `test_z0_uat_26nov_reproducers.py`, `test_m4_photo_metrics_and_benchmark_honesty.py`, `test_w5_packaging_photo_metrics_and_docs.py`, plus full `kernel_contract_v541` & `UAT50` regression suite.
2. **Wave 1 Re-Benchmark (`10` Original Images + `4` Controls):** Measure before/after delta across 2D `IoU`, de-lighted $\Delta E_{00}$, enclosed handle-void retention (`target >= 3/4` to `4/4`), Pass 2 rubric (`target >= 4.0/5.0`), and blinded 6-view `Qwen3-VL-8B` Pass 1 recognition.
3. **Wave 2+ Holdout Generalization Loop (`10` Novel Unseen Object Images):** Execute full 7-oracle Studio Playwright + `Qwen3-VL-8B` UAT on 10 unseen object photos and iterate remediations until blinded visual recognition is consistently high across both cohorts.
