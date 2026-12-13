# Implementation Plan (`Rev 2`) — Issue #16: Upgrade Open-Catalog (`OPEN_CATALOG`) Aircraft Synthesis & Replace Pre-`v5.2.1` Floating-Antenna `AIRPLANE_87_FIXTURE`

- **Document ID:** `issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade` (`Rev 2` — incorporates all kernel-insertion, catalog-mold, DSL-primitive, finite-kit, baseline-metric, and UAT-scope amendments from [Appendix A](#appendix-a--independent-assessment-2026-12-13); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))
- **GitHub Issue:** [#16 — Upgrade open-catalog (OPEN_CATALOG) aircraft synthesis & replace pre-v5.2.1 floating-antenna AIRPLANE_87_FIXTURE](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/issues/16)
- **Labels:** `enhancement`, `backlog`
- **Date:** 2026-12-13
- **Status:** **EXECUTED & VERIFIED (2026-12-13 — `Rev 2` — Ready for `/goal` Execution After `#19a` Telemetry Lands)**
- **Prerequisite Module:** Track **`#19a`** (`src/mixer_architect/verification/expressiveness_telemetry.py` in [`issue-19-uat-expressiveness-telemetry-and-vlm-critique.md`](issue-19-uat-expressiveness-telemetry-and-vlm-critique.md)) lands first so `Phase A0` imports the single shared 3D mold-taxonomy & planform telemetry module (`0` duplicate metric definitions).
- **Baseline Audited:** `ai-ldraw-mixer` `v0.8.1` (`main @ 38dc3e6`) + vendored `topo_brick` `v5.4.1` (`80` files, `0` local edits; `15,684` `.dat`-calibrated open-catalog parts under `FULL_COMPILED_CATALOG`, `2,690` under `ATTRIBUTION_ONLY_CATALOG`)
- **Companion Plans:** [`issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md`](issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md) · [`issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md`](issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md) · [`issue-19-uat-expressiveness-telemetry-and-vlm-critique.md`](issue-19-uat-expressiveness-telemetry-and-vlm-critique.md)

---

## 1. Problem Diagnosis & Verified Code Root Causes (`Rebased on 38dc3e6`)

Empirical inspection of `main @ 38dc3e6` (post-`PR #22` clutch stitching) alongside the retained 11 December UAT run establishes the exact geometric, kernel-realization, and fixture causes:

1. **Boxy Proportions, Buried `WedgeSlopeOp` Volumes, Full-Brick Wing Slabs, and `95.05%` Rectangular Molds at `38dc3e6`:**
   - **Exact `38dc3e6` baseline metrics (`App. A A.3.8`):** At `38dc3e6`, [`route_a_biplane_open.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_open.json) and [`route_a_biplane_attribution.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_attribution.json) each have **`101` parts** (`14` distinct molds under `FULL_COMPILED_CATALOG`, `16` under `ATTRIBUTION_ONLY_CATALOG`), of which **`96 / 101` (`0.9505`)** are plain `RECTANGULAR_BOX` bricks/plates and only `5` (`2× 3070b`, `2× 85984` [or `1× 3039 + 1× 85984` in attribution], and `1× 3957b` upper-wing antenna) are non-rectangular. *(The `90 / 94 = 0.9468` `RECTANGULAR_BOX` model from the 11 December UAT run was pre-`PR #22`.)*
   - **Which archetypes actually fail wingspan aspect at `38dc3e6` (`App. A A.3.8`):** In [`src/mixer_architect/dsl/macros/library.py`](../../../src/mixer_architect/dsl/macros/library.py) (`lines 1047–1243`), `macro_swept_wing_airliner` (`22 : 4 = 5.5 : 1`, `2`-plate wings) and `macro_sailplane_glider` (`24 : 4 = 6.0 : 1`, `3`-plate flat wings) already exceed `5 : 1` nominal span, whereas **`macro_biplane_aircraft` (`14 : 4 = 3.5 : 1`, `height_plates = 3` wings, plus `LandmarkAST(id="radio_mast", role="BAR_POLE_ANTENNA", anchor_to="top_wing_center.apex_center")` at `line 1103`)** and **`macro_delta_jet_aircraft` (`18 : 4 = 4.5 : 1`)** fall below `5 : 1` and exhibit low sculpted-part shares.
   - **Exact line-level reason why `open_catalog_sculpted` emitted only `2` slopes on `macro_biplane_aircraft` (`App. A A.3.6`):**
     1. In `macro_biplane_aircraft` (`lines 1081–1083`), `nose_cowl` (`WedgeSlopeOp`, `x = 5..9, y = 0..3, z = 3..9`) is **boolean-overwritten** across `y = 2..3` by `fuselage` (`SolidBoxOp`, `x = 5..9, y = 2..14, z = 3..9`) and across `x = 6..8, y = 0..1` by `prop_hub` (`SolidBoxOp`, `x = 6..8, y = 0..1, z = 4..8`) — burying the entire ramp except the two `1×2` outer corners `(x = 5, y = 0..1)` and `(x = 8, y = 0..1)`, which is why `realize_open_catalog_sculpted` ([`open_catalog_realizer.py`](../../../vendor/topo_brick/kernel/open_catalog_realizer.py)) placed literally `2 × 85984` + `2 × 3070b`!
     2. `low_wing`, `top_wing`, `top_wing_center`, and `fuselage` all have `height_plates ∈ {3, 6}` (`0 mod 3`, full `24 LDU` brick courses), so `ErodedCorePlanningStage` packs them with `24 LDU`-tall `CORE_BRICK` parts (`3001`, `3004`, `2456`, `3010`), leaving **zero top `CORE_PLATE` layer** for `SmoothTileAndSlabPortfolioStage` (`PLATE_TO_SMOOTH_TILE_MAP`) to cap with smooth tiles and **zero lateral `XY_WEDGE_ROUND` taper** because `WedgeSlopeOp` ([`schema.py`](../../../src/mixer_architect/dsl/schema.py) `lines 166–180`, [`csg_compiler.py`](../../../src/mixer_architect/dsl/csg_compiler.py) `lines 182–196`) is strictly a vertical `Z`-ramp (`height` rising along `slope_dir`), not an `XY` planform wedge!
     3. [`landmark_detail_index.py`](../../../vendor/topo_brick/interface/landmark_detail_index.py) (`lines 26–35`) has `8` fixed architectural roles and `0` aerospace roles.

2. **Empirical Kernel Insertion Findings on Side-Stud, `4617a` Propeller, and Underslung Parts (`App. A A.3.1–A.3.2`, `A.4.2` — Pre-Verified in `.venv`):**
   - Read-only kernel probes against `topo_brick` `v5.4.1` established three concrete facts that govern `Phase A1` and `Phase A2`:
     1. **Ungrounded underslung parts are pruned by `-Z` canonicalization (`NO`):** [`canonicalize_monotone_assembly_and_trace()`](../../../src/mixer_architect/perception/chromatic_refiner.py) (`lines 342–390`) sorts parts bottom-up by `(zmin, zmax)` for `-Z` top-down insertion. Any brick/wheel/nacelle hanging at `0 < zmin < wing_zmin` without a grounded `z = 0` column beneath it is placed *before* the wing in prefix order, fails `prefix_mechanics` (floating at `zmin > 0`), and is **pruned**. Therefore, landing gear and underwing engine pods **must reach `z = 0` (`is_grounded = True`)** rather than hanging ungrounded in mid-air!
     2. **`4617a` (`CC-BY-4.0` propeller) cannot mate to `87087`'s side stud (`NO` on `87087`, requires `connector_type = 4` pinhole):** `87087` (`Brick 1×1 with Stud on 1 Side`) exposes a **male `STUD_TUBE` (`connector_type = 0, polarity = +1`)** side port at `LDUFrame(rot_id=23, pos=(10, 0, 16))`. `4617a` (`Propeller 3 Blade 5.5 Diameter with Freestyle Pinhole`, the sole calibrated `CC-BY-4.0` propeller) exposes a single **male `PIN` (`connector_type = 4, polarity = +1`)** port, so two male ports (`0/+1` vs `4/+1`) cannot mate on `87087` (mating `4617a` requires a female Technic pinhole brick such as `3700` `Technic Brick 1×2 with Hole`). Conversely, under `FULL_COMPILED_CATALOG`, `2479` (`Propeller 4 Blade 5 Diameter`, `17` ports including female `STUD_TUBE`/`BAR`) **does** mate sideways onto `87087` and survives `canonicalize_monotone_assembly_and_trace()` (`3 / 3` parts retained) provided no overhanging brick sits directly above the blade sweep in `+Z`!
     3. **Top-down `-Z` surface substitutions (`Phase A2a`) have zero insertion conflict (`YES`):** Wedge plates (`3504` / `3505`, `8 LDU` tall, `CC-BY-4.0`), curved slopes (`11477`, `93273`), standard/cheese slopes (`85984`, `54200`, `3039`, `3040b`, `4286`), vertical windscreens (`103918`, `5241` in `CC-BY-4.0`; `18990`, `2337` in `FULL_COMPILED_CATALOG`), and smooth tiles (`PLATE_TO_SMOOTH_TILE_MAP`) all mate vertically via bottom `-Z` tubes onto exposed upward `+Z` studs (`connector_type = 0`) and pass `-Z` insertion natively.

3. **Pre-`v5.2.1` `AIRPLANE_87_FIXTURE` (`85.4 LDU` Floating Mast + `16 LDU` Floating Slope) & Blast-Radius Discipline (`App. A A.3.11–A.3.12`):**
   - [`tests/fixtures/airplane_v060_baseline/manifest.json`](../../../tests/fixtures/airplane_v060_baseline/manifest.json) records **`85.4 LDU`** of vertical gap under `3957b.dat` in [`airplane_tabletop_87.mpd`](../../../tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd), alongside two detached `85984` nose slopes (`1` floating `16 LDU` clear, `1` touching unclutched).
   - Because `airplane_tabletop_87.mpd` is also bound into byte-identity save/recovery journeys ([`p0_recovery.py`](../../../UAT/uat_harness/journeys/p0_recovery.py) at `6` sites, [`p0_document_persistence.py`](../../../UAT/uat_harness/journeys/p0_document_persistence.py), [`run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py)'s `100 / 100` race archive), four unit/E2E suites (`test_x5`, `test_r0`, `test_z0`, `test_uat27_stage2`), and the `v060_baseline_biplane` control arm of [`build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py), **`Phase A3` must NOT rewrite existing `airplane_tabletop_87.mpd` byte-identity / race-commissioning journeys or delete the `v060_baseline_biplane` study baseline arm**. Instead, `Phase A3` adds the calibrated aircraft stimulus as an explicit `scenarios.v2.json` visual cell and an **added** arm in the blinded recognition pack alongside a side-by-side human comparison cell (`App. A A.4.6`, `A.5`).

---

## 2. Target Architecture & Non-Negotiable Guardrails (`Rev 2`)

```mermaid
flowchart TD
    P19A["Prerequisite (#19a): expressiveness_telemetry.py (3D Mold Taxonomy + Studded Area + Span Aspect)"]
    A0["Phase A0: Rebased 38dc3e6 xfail(strict=True) Reproducers (Open, Attribution & 400-pc Kit) + SNOT/Pinhole Spike"]
    A1["Phase A1: Redesign Aircraft Macros (Stepped Lap-Jointed SolidBoxOp Wings + Unburied WedgeSlopeOp Ramps)"]
    A2A["Phase A2a (Core Gate): Vertical -Z Aerospace Planner (3504/3505 Wing Wedges, Curved Slopes, Canopy & Tile Caps)"]
    A2B["Phase A2b (Spike-Gated Bonus): Nose Propeller (3700+4617a / 87087+2479) & Grounded z=0 Wheel Fairings"]
    A3["Phase A3: Narrow Visual Fixture Addition (scenarios.v2.json + Added Study Arm + Side-by-Side Review Cell)"]
    A4["Phase A4: Refresh Biplane v541 Golden Fixtures, MARC-1..5, Wheel Closure & Cross-Browser Verification"]

    P19A --> A0 --> A1 --> A2A --> A3 --> A4
    A2A --> A2B --> A3
```

### Guardrails & `Gate Y5` Module Budgets

| Boundary / Invariant | Current (`38dc3e6`) | `Rev 2` Target | Enforcement Strategy |
| :--- | :---: | :---: | :--- |
| `vendor/topo_brick/` (`v5.4.1`) | `80` files (`0` edits) | `80` files (`0` edits) | Zero edits in `vendor/topo_brick/`; `aircraft_sculpting.py` uses public `topo_brick` catalog & port primitives via `KernelCapabilityAdapter`. |
| [`planner/portfolio_search.py`](../../../src/mixer_architect/planner/portfolio_search.py) | `940 / 950` LOC | `<= 944 / 950` LOC | Zero inline aerospace logic in `portfolio_search.py`; invoke `planner/aircraft_sculpting.py` from [`planner/landmark_seating.py`](../../../src/mixer_architect/planner/landmark_seating.py). |
| [`verification/final_artifact_gate.py`](../../../src/mixer_architect/verification/final_artifact_gate.py) | `800 / 950` LOC | `<= 805 / 950` LOC | Zero `mixer_architect.planner` imports inside `verification/*` (`Gate Y5` AST guard). |
| Finite-Kit Compatibility (`10698-nested-400`) | `~15` rect plates total | `SUCCEEDED`, `clutch_component_count == 1` | Mode-conditional wing thickness: `10698-nested-400` uses brick-backed `height_plates = 3` (`24 LDU`) or kit-feasible `EnvelopeSizer` scaling (`App. A A.3.5`), while `OPEN_CATALOG` realizes `2`-plate (`16 LDU`) lapped wings + `A2a` wedge/slope/tile sculpting. |
| Single Metric Authority (`#19a`) | Split definitions | Imported from `expressiveness_telemetry.py` | Use unified field names `rectangular_box_fraction`, `sculpted_slope_wedge_tile_fraction`, `exposed_upward_studded_area_fraction`, and `wingspan_to_fuselage_width` (`check_bilateral_wingspan_aspect`). |
| CI-Green `RED` Lock (`App. A A.3.13`) | Bare failing tests break CI | `@pytest.mark.xfail(strict=True)` | Mark `Phase A0` reproducers `xfail(strict=True)` on `38dc3e6` and remove `xfail` in `Phases A1/A2a/A3` when each gate turns green. |
| Non-Aircraft Golden Fixtures ([`manifest.json`](../../../tests/fixtures/kernel_contract_v541/manifest.json)) | `8 / 8` passing | `6 / 6` non-aircraft bit-identical + `2` biplane fixtures refreshed | Scope `aircraft_sculpting.py` strictly to `semantic_role == "VEHICLE_AIRCRAFT"` under `OPEN_CATALOG`. |

---

## 3. Phased Implementation Specifications & Blocking Exit Gates (`Rev 2`)

### Phase A0 — Rebased `38dc3e6` Reproducers (`xfail(strict=True)`) & SNOT/Pinhole Kernel Spike

- **New Test Suite:** `tests/remediation/test_issue16_aircraft_expressiveness_and_fixture.py` (importing `extract_silhouette_and_catalog_telemetry` from `#19a`'s `src/mixer_architect/verification/expressiveness_telemetry.py` and `check_bilateral_wingspan_aspect` / `check_aft_tail_empennage` from [`semantic_checks.py`](../../../src/mixer_architect/verification/semantic_checks.py)).
- **Genuinely Red Baseline Reproducers on `38dc3e6` (`@pytest.mark.xfail(strict=True)` until `A1/A2a`):**
  1. `test_a0_biplane_and_delta_jet_wingspan_aspect_at_least_5_to_1`: Asserts `check_bilateral_wingspan_aspect(assembly)[2] >= 5.0` on `biplane_aircraft` (*`38dc3e6` observed: `3.5 < 5.0`*) and `delta_jet_aircraft` (*`38dc3e6` observed: `4.5 < 5.0`*), while guarding non-regression `>= 5.5` on `swept_wing_airliner` and `>= 6.0` on `sailplane_glider`.
  2. `test_a0_open_catalog_aircraft_sculpted_fraction_and_studded_area`: Across all `4` aircraft archetypes under `OPEN_CATALOG` (`FULL_COMPILED_CATALOG` and `ATTRIBUTION_ONLY_CATALOG`):
     - `rectangular_box_fraction <= 0.72` and `sculpted_slope_wedge_tile_fraction >= 0.22` (*`38dc3e6` biplane observed: `0.9505` rectangular / `0.0495` non-rectangular*),
     - `sculpted_nontile_slope_wedge_count >= 8` and `exposed_upward_studded_area_fraction <= 0.45` (preventing trivial compliance via `1×1` tile spam without slopes/wedges, addressing `App. A A.5` & `#19 A.3.5`!),
     - `distinct_mold_count >= 18` under `FULL_COMPILED_CATALOG` and `>= 18` under `ATTRIBUTION_ONLY_CATALOG` (*`38dc3e6` observed: `14` and `16`*),
     - `0` `3957b` parts attached above `top_wing` (`z >= 96 LDU`).
  3. `test_a0_post_stitch_wing_thickness_and_finite_kit_compatibility` *(non-`xfail` continuous invariant + post-`A1` thickness check)*:
     - Under `OPEN_CATALOG`: post-stitch (`reconcile_single_clutch_component`) outboard wing section thickness `<= 16.0 LDU` (`<= 2` plates) across all `4` archetypes (`clutch_component_count == 1`).
     - Under `10698-nested-400` (`FINITE_COLORED`, where only `~15` rectangular plates exist in stock): verifies `macro_biplane_aircraft` (and any finite-kit-scheduled aircraft build) achieves `TerminalStatus.SUCCEEDED` with `clutch_component_count == 1` and `0` stock overruns by allowing `height_plates = 3` (`24 LDU` brick-backed) wing fallback when `inventory_mode != "OPEN_CATALOG"`!
- **Recorded Empirical Kernel Spike (`test_a0_snot_propeller_and_underslung_kernel_spike`):**
  - Codifies the three deterministic unit assertions against `TopoBrickKernel`:
    1. `2479` (`FULL_COMPILED_CATALOG`) mates sideways onto `87087` and passes `canonicalize_monotone_assembly_and_trace()` when unoccluded above in `+Z`,
    2. `4617a` (`CC-BY-4.0`) has male `connector_type = 4` (`PIN`) and mates to `3700` (`Technic Brick 1×2 with Hole`, `CC-BY-4.0`) — **not** `87087` — passing `-Z` canonicalization when nose-mounted with zero `+Z` overhang above its blade sweep, and
    3. Any ungrounded underslung brick (`zmin > 0` beneath an overhang) is pruned by bottom-up `-Z` canonicalization, proving all landing gear/nacelles must be grounded to `z = 0`.
- **Gate A0:** `pytest tests/remediation/test_issue16_aircraft_expressiveness_and_fixture.py -q` passes in CI (`strict xfail` on the 3 genuinely red `38dc3e6` assertions, `PASS` on the finite-kit & kernel-spike assertions).

---

### Phase A1 — Redesign Aircraft Macros Using Overlapping Stepped `SolidBoxOp`s & Unburied `WedgeSlopeOp`s

- **Target File:** [`src/mixer_architect/dsl/macros/library.py`](../../../src/mixer_architect/dsl/macros/library.py) (`lines 1047–1243`) *(zero new DSL AST primitives — keeping `schema.py`, `csg_compiler.py`, `sanity_filter.py`, `llm_synthesizer.py`, and `v3.1` target replay untouched per `App. A A.3.3`!)*.
- **Planform Taper & Explicit Panel Lap-Joint Design (`App. A A.3.3–A.3.5`):**
  - Express `XY` leading/trailing chord taper using **stepped `SolidBoxOp` panels that overlap vertically (`Δz = 1` plate) over at least a `2 × 2` (`>= 4` stud) lap zone** so `1`-plate and `2`-plate wing panels are **natively clutch-connected** before `reconcile_single_clutch_component()` runs (preventing `clutch_stitcher.py` from adding `3rd`-plate tie bridges that would violate `<= 16 LDU` outboard wing thickness!).
  - Keep `WedgeSlopeOp` vertical ramps (`nose_cowl`, `cockpit_windshield`, `tail_cone`, `tailfin`) **completely unburied** (`0` overlapping `SolidBoxOp` boxes sharing their sloped `(x, y, z)` cells) so `realize_open_catalog_sculpted` sees true sloped surface cells.
  - Add an optional `thin_wings: bool = True` parameter (or `EnvelopeSizer` / `Route A` `inventory_mode == "OPEN_CATALOG"` dispatch in [`route_a_workflow.py`](../../../src/mixer_architect/workflows/route_a_workflow.py)) that sets `wing_plates = 2` (`16 LDU`, two lapped `1`-plate courses) in `OPEN_CATALOG` and `wing_plates = 3` (`24 LDU` brick-compatible) when `inventory_mode != "OPEN_CATALOG"` (`10698-nested-400` kit conservation!).
- **Specific Archetype Updates:**
  1. **`macro_biplane_aircraft` (`22 × 18` studs, `wingspan : fuselage_width = 22 : 4 = 5.5 : 1`):**
     - Unburied `WedgeSlopeOp` nose cowling (`y = 0..3, z = 3..9`), main fuselage (`y = 3..13, z = 3..9`, `nx = 4`) stepping to tapered `2`-stud aft tailboom (`y = 13..17, z = 4..8`), recessed `2×2` cockpit coaming + unburied `WedgeSlopeOp` windscreen (`y = 6..8, z = 9..11`), lapped `2`-plate lower (`span = 20`) & upper (`span = 22`) stepped-chord wings (`ny = 4` inboard stepping to `ny = 3` outboard), grounded `z = 0..4` main gear struts (`2×2` stud overlap under lower wing root) + grounded `z = 0..4` rear tailwheel skid, `8`-stud horizontal tailplane (`height_plates = 2`) + unburied `WedgeSlopeOp` vertical tailfin, and **`0` upper-wing `radio_mast` landmark**.
  2. **`macro_delta_jet_aircraft` (`22 × 20` studs, `wingspan : fuselage_width = 22 : 4 = 5.5 : 1`):**
     - Elongated unburied `WedgeSlopeOp` radome (`y = 0..5`), unburied `WedgeSlopeOp` canopy spine (`y = 4..8, z = 7..9`), `3`-tier lapped `2`-plate stepped delta planform (`inboard` `z = 4..6` overlapping `mid_delta` `z = 4..5` + `upper_strake` `z = 5..6` and `outer_delta`, keeping total wing thickness `<= 16 LDU` with `100%` stud lap connectivity), grounded `z = 0..4` intake/gear pylons, and swept vertical tailfin.
  3. **`macro_sailplane_glider` (`26 × 18` studs, `wingspan : fuselage_width = 26 : 4 = 6.5 : 1`) & `macro_swept_wing_airliner` (`24 × 22` studs, `6.0 : 1`):**
     - Upgrade `sailplane_glider` wings from `3`-plate flat boxes to lapped `2`-plate (`16 LDU`) stepped-chord panels (`ny = 3 -> 2` outboard) under `OPEN_CATALOG`; ensure unburied `WedgeSlopeOp` nose/canopy/tailfin ramps and grounded `z = 0` underwing nacelles/pads on both.
- **Verified Semantic Predicates (`App. A A.3.9`):** Assert [`PredicateKind.BILATERAL_WINGSPAN_ASPECT`](../../../src/mixer_architect/verification/semantic_checks.py) (`>= 5.0`) and `PredicateKind.AFT_TAIL_EMPENNAGE` pass across all `4` redesigned templates.

---

### Phase A2 — Explicit Aerospace Post-Realization Planner (`Split Into Core A2a & Spike-Gated A2b`)

- **New Module:** `src/mixer_architect/planner/aircraft_sculpting.py` (invoked from [`src/mixer_architect/planner/landmark_seating.py`](../../../src/mixer_architect/planner/landmark_seating.py) strictly when `cand_ledger.mode == "OPEN_CATALOG"` and `semantic_role == "VEHICLE_AIRCRAFT"`).
- **Track `A2a` — Deterministic Vertical (`-Z`-Insertable) Aerospace Resurfacing Planner *(Sufficient on Its Own for `Gate A2`, `App. A A.3.7` & `A.4.5`)*:**
  - **Exact Tiling & Port-Mating Algorithm (`refine_aircraft_vertical_sculpting`):**
    1. **Build Exposed Top-Layer Occupancy & Port Map:** Extract all placed parts in `assembly` whose upper hull face is `100%` stud-unmated from above (`0` matched upward male studs in `assembly.get_matched_port_pairs()` — automatically protecting lower-wing interplane strut mounts, tailfin bases, and canopy mounts!).
    2. **Pass 1 — Bilateral Wing Leading/Trailing Wedge-Plate Substitution (`3504` Left / `3505` Right, `CC-BY-4.0`, `8 LDU` tall):**
       - Scan top/single-layer wing-step corners along the `-Y` leading edge of `-X` (port) and `+X` (starboard) wing panels for contiguous `2 × 5` (`40 × 100 LDU`, `dz = 8 LDU`) rectangular plate footprints (`1` or more coplanar `CORE_PLATE` parts whose union equals a `2 × 5` corner rectangle).
       - Check handedness: place `3504` (`Wedge 2 × 5 Straight Left`) on `-X` leading edges and mirrored `3505` (`Wedge 2 × 5 Straight Right`) on `+X` leading edges at the exact `rot_id` aligning the hypotenuse outward-and-aft, **requiring `>= 2` bottom `-Z` female tube ports mated to lower-course `+Z` studs** (`compute_mechanical_clutch_components(trial_asm)[0] == 1`) and `0` hull collisions.
    3. **Pass 2 — Fuselage Cowling, Canopy & Tailfin Slope Resurfacing (`CC-BY-4.0` & `FULL_COMPILED_CATALOG`):**
       - On exposed top courses of the fuselage spine, nose cowling, engine nacelles, and vertical tailfin, greedily match `2 × 1` / `4 × 1` / `2 × 2` exposed bricks/plates against calibrated vertical-insertion slopes in priority order:
         - Cockpit coaming (`y` in cockpit zone): calibrated windscreen `103918` (`4×4×2`, `CC-BY-4.0`) or `5241` (`6×4×1.667`, `CC-BY-4.0`, or `18990` under `FULL_COMPILED_CATALOG`) in dark stone / trans-smoke color when footprint & `>= 4` bottom tube mates fit cleanly; fallback to paired `11477` (`Slope Brick Curved 2 × 1`, `CC-BY-4.0`).
         - Cowling & spine edges: `11477` (`CC-BY-4.0`), `93273` (`Slope Brick Curved 4 × 1 Double`, `FULL_COMPILED_CATALOG`), `85984` (`1 × 2 × 2/3`, `CC-BY-4.0`), `54200` (`1 × 1 × 2/3`, `CC-BY-4.0`), and `3039` / `3040b` / `4286` (`CC-BY-4.0`).
    4. **Pass 3 — Bounded Wing-Deck Smooth Tile Capping (`PLATE_TO_SMOOTH_TILE_MAP`):**
       - Replace remaining exposed upward-facing wing/stabilizer top `CORE_PLATE`s with their exact `1:1` footprint match in `topo_brick.PLATE_TO_SMOOTH_TILE_MAP` (`3795 -> 69729`, `3020 -> 87079`, `3666 -> 6636`, `3710 -> 2431`, `3623 -> 63864`, `3023 -> 3069b`, `3022 -> 3068b`) whenever the lower plate layer already holds the panel together (`clutch_component_count == 1`). Because multi-stud `2×6`/`2×4`/`1×6` tiles replace equal-footprint plates `1:1`, this reduces `exposed_upward_studded_area_fraction` without inflating piece count with `1×1` tiles!
    5. **Single End-of-Pass Re-Certification:** Run `reconcile_single_clutch_component()`, `canonicalize_monotone_assembly_and_trace()`, and `verify_delivered_mpd_dat_and_joints()` (`max_joint_gap_ldu <= 0.5`). Any individual swap that increases `clutch_component_count > 1`, drops parts during `-Z` canonicalization, or exceeds `0.5 LDU` `.dat` gap is atomically rolled back.

- **Track `A2b` — Pre-Spiked Nose Propeller & Grounded `z = 0` Wheel-Fairing Attachment *(Non-Blocking Enhancement Layered After `A2a`)*:**
  - Uses only the two empirically verified `-Z`-surviving mechanisms from §1.2:
    1. **Nose Propeller (`biplane_aircraft`):**
       - Under `FULL_COMPILED_CATALOG`: place `87087` at the forward nose apex (`y = min_y`, unoccluded above in `+Z`) and mate calibrated `2479` (`Propeller 4 Blade 5 Diameter`, verified `rot_id=16` side-stud mate with `z_min >= 4 LDU` table clearance).
       - Under `ATTRIBUTION_ONLY_CATALOG` (`cc_by_4_0_only`): place `3700` (`Technic Brick 1×2 with Hole`, `CC-BY-4.0`) at the nose apex and mate `4617a` (`Propeller 3 Blade 5.5 Diameter with Freestyle Pinhole`, `connector_type = 4` male pin -> female Technic pinhole). If `.dat` joint gap or table clearance fails at `MINI` scale, omit cleanly and retain `A2a`'s sloped spinner cone.
    2. **Grounded Landing-Gear Fairings:** Never hang ungrounded side wheels in mid-air (`zmin > 0`); use `z = 0` table-grounded curved-slope wheel spats (`11477` / `85984` capping `z = 0..24` landing-gear struts) that assemble bottom-up natively!

- **Gate A2:** `A2a` (with `A2b` active where `.dat`-verified) passes all `Phase A0` assertions (`wingspan_to_fuselage_width >= 5.0`, `rectangular_box_fraction <= 0.72`, `sculpted_slope_wedge_tile_fraction >= 0.22`, `sculpted_nontile_slope_wedge_count >= 8`, `exposed_upward_studded_area_fraction <= 0.45`, `distinct_mold_count >= 18`, `wing_outbound_thickness_ldu <= 16.0`, `clutch_component_count == 1`, `max_joint_gap_ldu <= 0.5`) across all `4` archetypes under both `FULL_COMPILED_CATALOG` and `ATTRIBUTION_ONLY_CATALOG`, while `10698-nested-400` builds remain `SUCCEEDED` with `clutch_component_count == 1`.

---

### Phase A3 — Narrow Visual Fixture Addition (`scenarios.v2.json` + Added Blinded Arm + Side-by-Side Human Review)

- **Blast-Radius Preservation Rule (`App. A A.3.12` & `A.4.6`):**
  - **Leave untouched (`0` churn to non-visual regression & commissioning evidence):**
    - [`tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd`](../../../tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd) and all byte-identity / persistence / recovery / race-commissioning callers ([`p0_recovery.py`](../../../UAT/uat_harness/journeys/p0_recovery.py), `save.*` and `restart.*` in [`p0_document_persistence.py`](../../../UAT/uat_harness/journeys/p0_document_persistence.py), [`run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py), `test_e0`, `test_x1`, `test_x5`, `test_z0`, `test_r0`, `test_uat27_stage2`), **and** keep the `v060_baseline_biplane` arm in [`scripts/build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py) so longitudinal baseline-vs-upgraded recognition comparisons remain valid!
- **Targeted Additions for Human-Viewed Scenarios Only:**
  1. **Freeze `tests/fixtures/airplane_v082_calibrated/airplane_calibrated_tabletop.mpd` (+ `.cert.json` & `manifest.json`):**
     - Generated from the `Rev 2` `OPEN_CATALOG` `biplane_aircraft` (`clutch_component_count == 1`, `max_joint_gap_ldu <= 0.5`, `0` floating antenna/slope parts), with an uncertified raw `.mpd`-only copy used when testing honest raw-import status pills.
  2. **Bump Scenario Catalogue to `UAT/catalogue/scenarios.v2.json` (Keeping `scenarios.v1.json` Read-Only for Legacy Archive Verification):**
     - Replace `open.pinned-87-and-fit` in the active `v2` `candidate` profile with `open.calibrated-aircraft-and-fit` (exercising `airplane_calibrated_tabletop.mpd` with exact settled piece count assertions and unclipped NDC framing), update `recognition.stimulus-chirality-and-pack-hygiene` ([`p1_inventory_editing_a11y.py`](../../../UAT/uat_harness/journeys/p1_inventory_editing_a11y.py)) and [`UAT/scripts/run_browser.py`](../../../UAT/scripts/run_browser.py) (`open` visual starter card) to use `airplane_calibrated_tabletop.mpd`, and add an **`upgraded_v082_sculpted_biplane` arm** alongside `v060_baseline_biplane` in [`scripts/build_blinded_recognition_pack.py`](../../../scripts/build_blinded_recognition_pack.py).
  3. **Side-by-Side Human Visual Comparison Artifact (`App. A A.5`):**
     - In `airplane.generate-bundle-reopen` (and a standalone comparison generator in `scripts/`), emit a side-by-side `PENDING_REVIEW` contact-sheet comparison (`pre_issue16_boxy_airplane` vs. `rev2_sculpted_airplane` at matched camera & scale) so an identified human reviewer explicitly judges recognizability improvement while `human_recognition_status` remains `"UNMEASURED"`.

---

### Phase A4 — Golden Fixture Refresh, Benchmark & Cross-Browser Qualification

1. **Refresh Active Biplane `v5.4.1` Golden Fixtures & Remove `A0` `xfail` Markers:**
   - Remove `@pytest.mark.xfail(strict=True)` from all `Phase A0` tests in `tests/remediation/test_issue16_aircraft_expressiveness_and_fixture.py`.
   - Regenerate [`route_a_biplane_open.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_open.json), [`route_a_biplane_attribution.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_attribution.json), and their SHA-256 digests in [`manifest.json`](../../../tests/fixtures/kernel_contract_v541/manifest.json); verify `git diff` on the other `6` `kernel_contract_v541` fixtures and all `v5.2.1` / `v30_baseline` / `airplane_v060_baseline` files is completely empty.
2. **Full Qualification Gate (`Gate A4`):**
   ```bash
   .venv/bin/python scripts/sync_upstream_topo_brick.py --check
   .venv/bin/ruff check src tests benchmarks scripts UAT
   (cd frontend && npm test && npm run build)
   MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
   OMP_NUM_THREADS=1 .venv/bin/python benchmarks/run_marc_suite.py
   .venv/bin/python scripts/verify_wheel_closure.py
   ```
   - All `pytest` + `Vitest` suites, `MARC-1..5`, `Gate V4`/`W5` wheel closures (`0` `CC-BY-SA` leakage in `ATTRIBUTION_ONLY_CATALOG`), and Chromium + Firefox visual UAT aircraft cells pass `100%`.

---

## Appendix A — Independent Assessment (2026-12-13)

- **Reviewer:** Claude (Fable 5.2), requested by Jacob. **Tree read:** `main @ 38dc3e6` local Apple Silicon working copy.
- **Method:** Read the cited source, fixtures, UAT harness and vendored kernel; ran two read-only probes in the project `.venv` (catalog lookup of every part ID named in §3, and clutch-component reconstruction of the fixtures). No project file other than this appendix was changed.

### A.1 Verdict

**The problem is real and Phase A1 is the right first move, but the plan is not ready to execute as written.** Phase A2 is the bulk of the work and the least specified, three of its five detail families conflict with how the kernel certifies insertion, and several Phase A0 thresholds are already met at `38dc3e6`, so the "RED lock" would not lock. Recommended: fix the items in A.4, run A0 and A1, and split A2 into a low-risk half (tiles, slopes, wedge plates) and a spike-gated half (propeller, wheels, underslung parts).

### A.2 Claims that checked out

| Claim | Evidence |
| :--- | :--- |
| Aircraft macros at `library.py` lines `1047–1243`; biplane `14 × 14`, `height_plates=3` wings, mast at line `1103` | Confirmed line for line. |
| Vendored landmark roles are architectural only | [`landmark_detail_index.py`](../../../vendor/topo_brick/interface/landmark_detail_index.py) lines `26–35`: eight roles, none aerospace. |
| `15,684` calibrated molds (`2,690` attribution-only) | `get_calibrated_open_catalog_part_ids()` returns exactly these counts. |
| Fixture call sites at `helpers.py:23`, `run_browser.py:28`, `build_blinded_recognition_pack.py:569` | Confirmed. |
| `portfolio_search.py` at `940 / 950` LOC, `final_artifact_gate.py` at `800 / 950` | Confirmed. |
| `3504` / `3505` are plate-height, `CC-BY-4.0` wedge molds | Hull boxes are `8 LDU` tall; tier `cc_by_4_0`. |

### A.3 Findings, most important first

1. **Side-mounted and underslung details conflict with the `-Z` insertion model.** [`canonicalize_monotone_assembly_and_trace()`](../../../src/mixer_architect/perception/chromatic_refiner.py) (lines `342–352`) builds a bottom-up, `-Z`-insertable trace and *prunes* "downward-hanging undercut bricks", returning `None` below `75%` retention. The vendored kernel has no insertion-direction field. A propeller pushed onto the side stud of `87087`, wheels on side pins, and nacelles "stud-mated under the inboard wing" are all non-vertical or undercut insertions. They will be pruned or fail the mandatory `insertion` certificate. The plan runs this canonicaliser after every detail placement (§A2, step 2) without noting the conflict.
2. **The propeller named for the attribution-only catalog cannot be stud-mounted as described.** `4617a` is the only `CC-BY-4.0` propeller (`1` of `20` calibrated). Its title is "with Freestyle Pinhole" and it exposes a single port, so the stud-on-side mount in §A2.3 needs a stud-to-pinhole mate that the port model may not allow. Not verified either way; it needs a spike before it is a gate.
3. **`WedgeSlopeOp` cannot express the planform taper A1 asks for.** It is a vertical ramp: height rises along `slope_dir` ([`schema.py`](../../../src/mixer_architect/dsl/schema.py) lines `166–180`, [`csg_compiler.py`](../../../src/mixer_architect/dsl/csg_compiler.py) lines `182–196`). "Leading-edge / wingtip chord taper (`ny_studs = 4` tapering to `3`)" needs either stepped `SolidBoxOp`s or a new planform primitive. A new primitive touches the schema, both compiler paths (occupancy and manifold), symmetry mirroring, the sanity filter, the LLM synthesiser grammar and target replay. None of those files are in the plan.
4. **One-plate wing panels are not clutch-connected unless they are lapped.** Plates laid side by side share no studs. A `height_plates = 1` outer panel beside a two-plate inboard panel is a separate clutch component, and `reconcile_single_clutch_component()` will bridge it with tie plates, which thickens the wing again. This collides with the A0 assertion `wing_outbound_thickness_ldu <= 16.0`. The macro needs explicit stud overlap between panels, and the thickness assertion should be measured after stitching.
5. **The finite kit cannot build thin wings.** `10698-nested-400` holds about `15` rectangular plates (`3023 × 5`, `3710 × 5`, `3020 × 3`, `3031 × 2`). The current open-catalog biplane uses `63` plates. The guardrail table requires `clutch_component_count == 1` for this kit on all four redesigned macros, but A0 only tests the two open-catalog policies. Wing thickness has to be mode-conditional, and the kit needs its own A0 case.
6. **The root-cause explanation for low slope usage is incomplete.** The current biplane already contains two `WedgeSlopeOp`s (`nose_cowl`, `tailfin`) and realises with `surface_refinement="open_catalog_sculpted"`, yet the golden fixture has only two `85984` slopes. Adding more wedge primitives in A1 will not by itself raise the sculpted fraction. A0 should first record why the kernel's sculpting pass emits so few slopes on the wedges that exist. If the answer is "it cannot", the whole `>= 0.22` target rests on A2.
7. **A2 is a new planner, not a call into the existing attacher.** `attach_verified_landmarks_post_realization()` asks the vendored index for a role's molds ([`landmark_seating.py`](../../../src/mixer_architect/planner/landmark_seating.py) line `200`). The vendored role list is fixed, so a propeller or canopy cannot go through it. `aircraft_sculpting.py` must do its own pose search, port mating, handedness (left and right wedges) and tiling pattern-match. The plan specifies the palette but not the algorithm. This is the largest piece of work in the plan.
8. **Baseline numbers are from a build older than the stated baseline.** `90 / 94` (`95.7%`) is the 11 December UAT airplane. At `38dc3e6` the golden biplane has `101` parts, five of them non-rectangular (`2 × 85984`, `2 × 3070b`, `1 × 3957b`). Other A0 assertions are already green: the airliner is `22 : 4 = 5.5 : 1` and the glider `24 : 4 = 6.0 : 1`; airliner wings are already two plates; the attribution-only biplane already has `16` distinct molds against a target of `>= 12`. Only the biplane (`3.5 : 1`) and delta jet (`4.5 : 1`) fail the span ratio.
9. **Three predicate names do not exist.** `BILATERAL_WING_SYMMETRY`, `FUSELAGE_CONTINUITY` and `TAIL_EMPENNAGE_PRESENT` are not in the code. The real predicates are `BILATERAL_WINGSPAN_ASPECT` and `AFT_TAIL_EMPENNAGE` ([`semantic_checks.py`](../../../src/mixer_architect/verification/semantic_checks.py) lines `601–624`).
10. **Some named parts are not in the catalog or are misdescribed.** `43722` / `43723` are absent. `2421` is a 4-diameter propeller and `2479` a 4-blade one. There are no calibrated attribution-only "Wing" molds beyond `3504` / `3505`, no attribution-only tyres, and the `12` attribution-only wheels are motorcycle rims and stub-axle centres.
11. **The floating gap is about twice the stated size.** The fixture's own [`manifest.json`](../../../tests/fixtures/airplane_v060_baseline/manifest.json) records `85.4 LDU` of daylight under `3957b`, not `~40 LDU`. Reconstruction also shows two more detached parts in that fixture: a `85984` slope floating `16 LDU` clear and another touching but unclutched.
12. **Phase A3 touches far more than it lists, and one swap removes a study arm.**
    - [`p0_recovery.py`](../../../UAT/uat_harness/journeys/p0_recovery.py) uses the fixture at six sites and is not listed.
    - The filename is asserted in the document badge, the scenario ID is `open.pinned-87-and-fit`, and a required assertion is `settled_drawable_87_of_87`.
    - Four test modules outside the two named also load the file (`test_x5`, `test_r0`, `test_z0`, `test_uat27_stage2`).
    - Changing the stimulus in [`run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py) invalidates the `100 / 100` commissioning evidence, which would have to be re-run.
    - In the blinded pack the legacy file is deliberately the `v060_baseline_biplane` arm of a baseline-versus-upgraded comparison. Replacing it deletes the baseline.
13. **A0 as written turns CI red.** CI runs `pytest tests/ -q`. Tests that "fail strictly on the baseline" need `xfail(strict=True)` until their phase gate, or they must stay on a branch.

### A.4 Recommended changes

1. Rebase every A0 number on `38dc3e6` output and drop assertions that already pass, so each remaining one is genuinely red.
2. Add an A0 spike that answers three yes/no questions with the kernel: can a part be placed and certified on a side stud; can `4617a` mate to anything in the palette; does an ungrounded underslung part survive canonicalisation. Gate A2.3 and A2.5 on the answers.
3. Decide taper representation in A1: stepped boxes plus wedge-plate substitution, or a new planform primitive with its full file list.
4. Specify panel overlap in the macros and add the finite kit to A0 with mode-conditional wing thickness.
5. Split A2 into **A2a** (tiles, slopes, wedge plates; vertical insertion only) and **A2b** (propeller, canopy, wheels), with A2a alone sufficient for Gate A2.
6. Narrow A3 to the scenarios a human looks at (`open.pinned-87-and-fit`, the recognition scenario, the blinded pack as an *added* arm). Leave byte-identity journeys and race commissioning on the legacy file. Add the new stimulus as a new scenario ID with a catalogue version bump instead of aliasing.
7. Take the mold-family metrics from the telemetry module in the Issue `#19` plan rather than defining `sculpted_aerospace_fraction` separately here. That module then has to land before this plan's A0, which reverses the order in [`INDEX.md`](INDEX.md).

### A.5 Open question for the owner

The fraction targets can be met by capping wings with tiles without making the aircraft more recognisable. If the goal is recognisability, the acceptance evidence should include a side-by-side human review cell (old against new), since `human_recognition_status` stays `"UNMEASURED"`.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Appendix A Finding | `Rev 2` Plan Disposition | Amended Sections & Gates |
| :--- | :--- | :--- |
| **`A.3.1` & `A.3.2` — `-Z` canonicalizer prunes ungrounded underslung parts; `4617a` (`CC-BY-4.0`) cannot stud-mate to `87087`** | Verified via `.venv` kernel probe: (1) ungrounded underslung parts (`zmin > 0` beneath an overhang) sort before the wing in `canonicalize_monotone_assembly_and_trace()` and get pruned, so all landing gear & nacelles in `A1`/`A2b` are grounded to `z = 0`; (2) `4617a` has male `connector_type = 4` (`PIN`) and mates to `3700` (`Technic Brick 1×2 with Hole`, `CC-BY-4.0`), whereas `2479` (`FULL_COMPILED_CATALOG`) mates sideways onto `87087`. Split `A2` into core vertical-only **`A2a`** and pre-spiked **`A2b`**. | §1.2, §2 Diagram, §3 `Phase A0`, `Phase A2a`/`A2b`, **`Gate A2`** |
| **`A.3.3` — `WedgeSlopeOp` is a vertical `Z`-ramp, not an `XY` planform primitive** | Replaced `WedgeSlopeOp` wing-chord taper claims in `A1` with stepped `SolidBoxOp` planform panels (`ny = 4 -> 3 -> 2`) paired with `A2a` `3504` / `3505` `2 × 5` wedge-plate leading-edge substitution — zero new DSL AST primitive or schema/compiler/replay churn. | §1.1, §3 `Phase A1`, `Phase A2a` |
| **`A.3.4` — Side-by-side `1`-plate wing panels lack clutch overlap and trigger thickening tie plates** | Required `>= 2 × 2` (`>= 4`-stud) vertical lap joints (`Δz = 1` plate) between adjacent stepped wing panels in `A1`, and measured `wing_outbound_thickness_ldu <= 16.0` **after** `reconcile_single_clutch_component()`. | §3 `Phase A0` (#3), `Phase A1` |
| **`A.3.5` — `10698-nested-400` kit holds only `~15` rectangular plates and cannot build `60+`-plate thin wings** | Made wing thickness mode-conditional (`wing_plates = 2` in `OPEN_CATALOG` vs. `wing_plates = 3` brick-backed under finite kits) and added an explicit `10698-nested-400` `SUCCEEDED` + `clutch_component_count == 1` test in `Phase A0`. | §2 Guardrails, §3 `Phase A0` (#3), `Phase A1` |
| **`A.3.6` — Explain why `open_catalog_sculpted` emitted only `2` slopes on existing `WedgeSlopeOp`s** | Traced exact coordinates in `library.py:1081–1083` + `open_catalog_realizer.py`: `fuselage` (`y=2..14`) and `prop_hub` (`x=6..8, y=0..1`) boolean-overwrote `nose_cowl` (`y=0..3`) everywhere except the two `1×2` outer corners (`2× 85984 + 2× 3070b`), while `height_plates ∈ {3, 6}` left zero top plate layer for `PLATE_TO_SMOOTH_TILE_MAP`. `A1` unburies all `WedgeSlopeOp` ramps and `A2a` runs explicit resurfacing. | §1.1, §3 `Phase A1`, `Phase A2a` |
| **`A.3.7` — `A2` is a dedicated resurfacing planner, not a call into `LANDMARK_DETAIL_INDEX`** | Specified `refine_aircraft_vertical_sculpting()`'s 5-step occupancy, handedness (`3504` `-X` / `3505` `+X`), `>= 2`-tube clutch mating, and atomic per-swap rollback algorithm in `Phase A2a`. | §3 `Phase A2a` |
| **`A.3.8` & `A.3.9` — Rebase `A0` on `38dc3e6` (`101` parts, `96/101 = 0.9505`, airliner/glider already `>= 5.5:1`) & use real predicate names** | Rebased all `A0` numbers on `38dc3e6` (`101` parts, `14`/`16` distinct molds -> target `>= 18`), scoped span-ratio red reproducers to `biplane` (`3.5`) & `delta_jet` (`4.5`) with non-regression guards on `airliner`/`glider`, and referenced real `PredicateKind.BILATERAL_WINGSPAN_ASPECT` and `PredicateKind.AFT_TAIL_EMPENNAGE`. | §1.1, §3 `Phase A0`, `Phase A1` |
| **`A.3.10` — Remove absent `43722` / `43723` and align part descriptions with catalog tiers** | Removed nonexistent `43722` / `43723`; anchored `A2a`/`A2b` strictly on verified calibrated molds (`3504`/`3505`, `11477`, `93273`, `85984`, `54200`, `103918`, `5241`, `18990`, `3700`+`4617a`, `87087`+`2479`, and `PLATE_TO_SMOOTH_TILE_MAP`). | §1.2, §3 `Phase A2a`/`A2b` |
| **`A.3.11` & `A.3.12` — `85.4 LDU` gap + `2` detached `85984` slopes in `v060` fixture; narrow `A3` to visual cells & keep `v060_baseline_biplane` study arm** | Corrected `v060` diagnosis (`85.4 LDU` mast gap + `16 LDU` floating slope + `1` touching unclutched slope); left all byte-identity, `p0_recovery.py`, race-commissioning, unit-test, and `v060_baseline_biplane` study-arm callers untouched; added calibrated fixture via `scenarios.v2.json` (`open.calibrated-aircraft-and-fit`) and an **added** `upgraded_v082_sculpted_biplane` study arm. | §1.3, §3 `Phase A3` |
| **`A.3.13`, `A.4.7` & `A.5` — Keep CI green (`xfail(strict=True)`), import `#19a` telemetry first, and prevent tile-spam gaming with studded-area & side-by-side human review** | Marked red `A0` baseline tests `@pytest.mark.xfail(strict=True)`, scheduled `#19a` before `#16`, added `sculpted_nontile_slope_wedge_count >= 8` + `exposed_upward_studded_area_fraction <= 0.45`, and required a side-by-side old-vs-new human `PENDING_REVIEW` comparison artifact. | Header, §2 Guardrails, §3 `Phase A0`, `Phase A3` |
