# Implementation Plan (`Rev 2`) — Issue #17: UAT Image Capture — Grid-Off 6-View WebGL Contact Sheet & 2D Pixel Floating-Island Detector

- **Document ID:** `issue-17-uat-6view-contact-sheet-and-pixel-island-detector` (`Rev 2` — incorporates the Python mechanical-clutch UAT gate, flat-material silhouette mask pass, `WebGLRenderTarget` sRGB/auto-fit isolation, real UAT harness identifiers, `ldu_per_px` resolution bounds, and chiral tile verification from [Appendix A](#appendix-a--independent-assessment-2026-12-13); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))
- **GitHub Issue:** [#17 — UAT Image Capture: Grid-off 6-view WebGL contact sheet & 2D pixel floating-island detector](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/issues/17)
- **Labels:** `enhancement`, `backlog`
- **Date:** 2026-12-13
- **Status:** **EXECUTED & VERIFIED (2026-12-13 — `Rev 2` — Ready for `/goal` Execution)**
- **Baseline Audited:** `ai-ldraw-mixer` `v0.8.1` (`main @ 38dc3e6`) + Three.js `0.187.0` (`preserveDrawingBuffer: true` in [`SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts))
- **Companion Plans:** [`issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md`](issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md) · [`issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md`](issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md) · [`issue-19-uat-expressiveness-telemetry-and-vlm-critique.md`](issue-19-uat-expressiveness-telemetry-and-vlm-critique.md)

---

## 1. Problem Diagnosis & Exact Division of Detection Responsibility (`Rev 2`)

Two distinct classes of structural/visual detachment escaped automated UAT assertions in `v0.8.1` and require **complementary** 3D-mechanical and 2D-rendered gates (`App. A A.3.1–A.3.2`):

1. **Touching-but-Unclutched Parts (`0 LDU` Separation) — Missing Python Clutch & `.dat` Gate in `UAT/uat_harness/`:**
   - In the 11 December UAT airplane (`94` parts, clutch components `91 + 1 + 1 + 1`), all three detached bricks sat at `z = 0..24 LDU` touching the main assembly at **`0 LDU` lateral separation** without sharing any mated stud/tube port. Because `0 LDU`-touching bricks project into a single contiguous 2D silhouette in every view regardless of whether the floor grid is shown, **2D pixel-island analysis cannot and is not meant to detect `0 LDU` unclutched contact**.
   - Meanwhile, [`compute_mechanical_clutch_components()`](../../../src/mixer_architect/verification/ldraw_datum_guard.py) and `verify_delivered_mpd_dat_and_joints()` already catch `91 + 1 + 1 + 1` deterministically in Python, **yet neither function is currently called anywhere under `UAT/uat_harness/` or `UAT/scripts/`**. **`Phase C0.5`** wires both directly into `UAT/uat_harness/` via [`AssertionRecorder`](../../../UAT/uat_harness/assertions.py) (shared with Track `#18a` in [`issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md`](issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md)) and freezes the 11 December `94`-part `.mpd` under `tests/fixtures/` as its canonical seeded-bad reproducer.

2. **Visibly Separated / Floating Geometry & Frontend Three.js Transform Regressions — Why Rendered 6-View Contact Sheets & Silhouette-Mask Island Detection Are Needed:**
   - Conversely, pure Python `.mpd` checks do not inspect what Studio's browser WebGL pipeline actually drew (`LDrawTransforms.ts` Strategy 2 reflections, submodel matrix composition, `.dat` loader geometry offsets), nor do single UI-cluttered `3/4` screenshots give human reviewers or `#19b`'s vision critic unobstructed multi-angle depictions:
     - `addGrid(this._scene)` ([`utils.ts`](../../../frontend/src/core-viewer/three/utils.ts), `lines 99–108`, enabled at [`StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx) `line 265`) draws an unnamed floor grid across `y = 0` that visually bridges separated ground islands.
     - `SceneManager.measureBrickVerticesInNDC()` ([`SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts), `lines 555–620`) checks outer `[-0.90, +0.90]` NDC margins only, treating a floating outlier (such as the `85.4 LDU` floating `3957b.dat` antenna in [`airplane_tabletop_87.mpd`](../../../tests/fixtures/airplane_v060_baseline/airplane_tabletop_87.mpd)) as valid bounding-box extent.
     - Thresholding lit RGB pixels against `#0f172a` (`(15, 23, 42)`) is fragile on LDraw Black (`#1B2A34` shaded to `~60%` -> `(16, 25, 31)`), Dark Blue (`~50%` -> `(12, 25, 45)`), and translucent canopies (`App. A A.3.5`). Pairing the shaded `1920 × 1280` 6-view contact sheet (for humans and `#19b` VLM critique) with an exact **unlit white-on-black `THREE.MeshBasicMaterial` silhouette mask pass** on the four orthographic views makes 2D island detection `100%` invariant to brick color, lighting, translucency, and linear-vs-sRGB tone mapping!

---

## 2. Target Architecture & Pipeline Design (`Rev 2`)

```mermaid
flowchart LR
    G0["Phase C0.5: UAT MPD Mechanical Clutch + .dat Joint Gate (Catches 0-LDU Touching Unclutched Parts)"]
    SM["Phase C1: WebGLRenderTarget 6-View Shaded Sheet + Unlit White-on-Black Ortho Mask Sheet (No Canvas Resize)"]
    CC["Phase C2: pixel_island_detector.py (scipy.ndimage.label on Exact Binary Masks + ldu_per_px Reporting)"]
    MF["Phase C3: runner.py finalize() + stamp_png_provenance() + register_artifact() + verify_evidence.py"]

    G0 --> MF
    SM --> CC --> MF
```

### Canonical 6-View Contact Sheet Layout (`1920 × 1280` Composite, `6 × 640 × 640` Tiles)

Rendered via an offscreen multisampled **`THREE.WebGLRenderTarget(640, 640, { samples: 4, colorSpace: THREE.SRGBColorSpace })`** (never resizing the live DOM `<canvas>`, avoiding `ResizeObserver` / layout reflow and `tracker.cameraTouchedByUser` side effects) with `gridHelper.visible = false`, `axesHelper.visible = false`, selection/gizmo helpers hidden, and `0` text labels inside the `640 × 640` tiles:

| Grid Tile `(col, row)` | View ID | Camera Projection | View Direction in Studio Three.js Basis `(X_3js, Y_3js, Z_3js) = (X_tb, Z_tb, Y_tb)` | Primary Visual / Renderer Defect Exposed |
| :---: | :--- | :---: | :--- | :--- |
| `(0, 0)` | `FRONT` | `THREE.OrthographicCamera` | `+Z_3js -> -Z_3js` (`az = 0°, el = 0°`, up `+Y_3js`) | Mid-air vertical floating gaps (`>= min_resolvable_gap_ldu`) & lateral wing detachments |
| `(1, 0)` | `RIGHT_SIDE` | `THREE.OrthographicCamera` | `+X_3js -> -X_3js` (`az = 90°, el = 0°`, up `+Y_3js`) | Fore/aft (`ΔZ_3js`) & vertical (`ΔY_3js`) floating parts occluded in front view |
| `(2, 0)` | `TOP_PLANFORM` | `THREE.OrthographicCamera` | `+Y_3js -> -Y_3js` (`az = 0°, el = +90°`, up `-Z_3js`) | Visibly separated (`>= min_resolvable_gap_ldu`) table-resting islands & planform chirality |
| `(0, 1)` | `BOTTOM_UNDERCARRIAGE` | `THREE.OrthographicCamera` | `-Y_3js -> +Y_3js` (`az = 0°, el = -90°`, up `+Z_3js`) | Undercarriage footing layout, support pillars, hollow/plinth underside |
| `(1, 1)` | `FRONT_ISO_3_4` | `THREE.PerspectiveCamera` (`45°`) | `az = 215°, el = 28°` (exact Studio default frustum fit) | Primary shaded + LDraw conditional-line depiction for human & VLM review |
| `(2, 1)` | `REAR_ISO_3_4` | `THREE.PerspectiveCamera` (`45°`) | `az = 35°, el = 28°` (opposite `180°` azimuth) | Rear empennage, back wall closure, occluded rear geometry |

---

## 3. Phased Implementation Specifications & Blocking Exit Gates (`Rev 2`)

### Phase C0 & C0.5 — Frozen `91+1+1+1` Reproducer, UAT Python Clutch/`.dat` Gate & Pixel-Island Oracles

1. **Freeze Canonical Touching-but-Unclutched Fixture (`App. A A.3.3`):**
   - Copy the 11 December `94`-part (`91 + 1 + 1 + 1`, `0 LDU`-touching unclutched) `.mpd` from `UAT/runs/2026-12-11-oss-v0.8.1/` into tracked `tests/fixtures/airplane_v081_touching_unclutched_94/airplane_touching_unclutched_94.mpd` (+ `manifest.json` documenting exact detached instance IDs and `0 LDU` AABB proximity).
2. **Phase C0.5 — Wire `compute_mechanical_clutch_components()` & `verify_delivered_mpd_dat_and_joints()` Into `UAT/uat_harness/` (`App. A A.3.2`, `A.4.1`):**
   - Add `assert_mpd_mechanical_clutch_and_dat_integrity(ctx_exec, mpd_text, label, expected_max_components=1)` in [`UAT/uat_harness/journeys/helpers.py`](../../../UAT/uat_harness/journeys/helpers.py) recording `ctx_exec.recorder.check_eq(f"{label}_clutch_components", observed=comp_count, expected=1)` and `ctx_exec.recorder.check_true(f"{label}_dat_and_joints_verified", dat_rep.passed, observed=dat_rep.max_joint_gap_ldu)` (`0` `ast.Assert` statements).
   - Call this helper on every generated, saved, or reopened single-object `.mpd` across UAT journeys (intentionally skipping/parameterizing `expected_max_components` on legacy `airplane_tabletop_87.mpd` negative/byte-preservation controls), and register `airplane_touching_unclutched_94.mpd` as a seeded-bad control in `_run_seeded_bad_oracle_controls()` ([`UAT/scripts/run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py)) and [`test_uat27_stage2_isolation_and_oracles.py`](../../../tests/remediation/test_uat27_stage2_isolation_and_oracles.py).
3. **Phase C0 — Pixel-Island & Chirality Oracle Tests (`tests/remediation/test_issue17_contact_sheet_and_pixel_islands.py`):**
   - **Positive Control (Including Dark & Translucent Bricks):** Single-component build containing LDraw Black (`0`), Dark Blue (`272`), and Trans-Black/Smoke (`40`) canopy bricks -> `pixel_island_count == 1` across `FRONT`, `RIGHT_SIDE`, and `TOP_PLANFORM` via the unlit silhouette mask pass (`0` dark/translucent dropouts!).
   - **Seeded Fault Control A (`airplane_tabletop_87.mpd` Specific Antenna Bounding-Box Oracle, `App. A A.3.4`):** Because `airplane_tabletop_87.mpd` has `3` detached parts (`3957b` floating `85.4 LDU` clear, one `85984` slope floating `16 LDU` clear, and one `85984` touching unclutched), assert specifically that `FRONT` and `RIGHT_SIDE` detect `pixel_island_count >= 2` **and** that a secondary island's normalized `bbox_xyxy` sits strictly above the upper-wing `Y` band at the projected `(x, y)` locus of `3957b.dat`!
   - **Seeded Fault Control B (Visibly Separated `z = 0` Ground Island):** Grounded `2×4` body + detached `1×2` plate offset `40 LDU` (`2` studs) in `+X` at `z = 0` -> `pixel_island_count == 2` in `FRONT` and `TOP_PLANFORM` (`0` floor-grid bridging).
   - **Chiral Axis-Mapping Parity Control (`App. A A.3.10`):** Project the asymmetric chiral probe assembly from [`verify_studio_screenshot_asymmetric_landmarks_oracle`](../../../UAT/uat_harness/oracles.py) across all `6` tiles and assert each tile's `+X / +Y / +Z` landmark ordering matches Studio's `(X_3js, Y_3js, Z_3js) = (X_tb, Z_tb, Y_tb)` basis (failing closed on any horizontally or vertically mirrored tile).

---

### Phase C1 — Non-Mutating `WebGLRenderTarget` Shaded + Silhouette-Mask Contact Sheet Helper

- **Files:**
  - [`frontend/src/core-viewer/three/utils.ts`](../../../frontend/src/core-viewer/three/utils.ts): Update `addGrid()` and `addAxes()` to tag `grid.name = 'StudioFloorGrid'; grid.userData.isSceneHelper = true;` and return the created helper instances.
  - `frontend/src/core-viewer/three/diagnosticContactSheet.ts` *(new module)*:
    1. **Zero Live-Canvas Resize (`App. A A.3.8`):** Allocate a reusable/disposable `THREE.WebGLRenderTarget(tileSize, tileSize, { samples: 4, format: THREE.RGBAFormat, type: THREE.UnsignedByteType })` (`tileSize = 640`) plus a single-sample resolve target if needed by WebGL2 `readRenderTargetPixels`, converting linear RGB to sRGB (or rendering via `THREE.ShaderPass` / `outputColorSpace = THREE.SRGBColorSpace`) when compositing the `1920 × 1280` **shaded contact sheet PNG** (`contact_sheet_6view.png`, background `#0f172a`).
    2. **Exact Flat-Material Silhouette Mask Pass (`App. A A.3.5` & `A.3.8`):** For the `4` orthographic tiles (`FRONT`, `RIGHT_SIDE`, `TOP_PLANFORM`, `BOTTOM_UNDERCARRIAGE`), perform a second `samples: 0` (non-antialiased crisp binary edge!) render pass with `scene.overrideMaterial = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide, transparent: false, opacity: 1.0 })`, LDraw `LineSegments` temporarily hidden (`visible = false` on non-`THREE.Mesh` children so 1-px conditional lines don't create stray pixels), and `clearColor = 0x000000` (`alpha = 1`), compositing a companion `1280 × 1280` (`2 × 2 × 640`) lossless 1-channel/RGB **binary orthographic silhouette mask PNG** (`contact_sheet_ortho_masks.png`: pure `#ffffff` brick geometry on pure `#000000` background, `0` lighting, `0` color-space ambiguity, `0` dark/translucent dropouts!).
    3. **Per-Tile Scale & Auto-Fit Isolation (`App. A A.3.7` & `A.3.9`):**
       - Suppress `StudioViewport.tsx` auto-fit callbacks for the synchronous duration of `captureDiagnosticSixViewContactSheet()` (`diagnosticCaptureInProgressRef.current = true`), **never** mutate `tracker.cameraTouchedByUser`, and restore `camera`, `controls.target`, `scene.overrideMaterial = null`, `renderer.setRenderTarget(null)`, clearColor/clearAlpha, `gridHelper.visible`, `axesHelper.visible`, overlays, and gizmos inside `try { ... } finally { sm.renderFrame(); }`.
       - Compute and return `orthoHalfSpanLdu`, `lduPerPx = (2 * orthoHalfSpanLdu) / tileSize`, and `minResolvableGapLdu = 3.0 * lduPerPx` for every orthographic tile!
  - [`frontend/src/core-viewer/three/SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts) & [`frontend/src/components/StudioViewport.tsx`](../../../frontend/src/components/StudioViewport.tsx): Expose `sm.captureSixViewContactSheet(opts?)` and `window.__MIXER_CAPTURE_DIAGNOSTIC_6VIEW__`; rebuild `frontend/dist/` -> `src/mixer_studio_server/static_ui/`.
- **Gate C1:** Vitest suite `c1_diagnostic_contact_sheet.test.ts` verifies `0` live-canvas resize events, `tracker.cameraTouchedByUser` invariance, pending auto-fit non-interference, exact camera/grid/gizmo restoration, and `lduPerPx` calculation.

---

### Phase C2 — Mask-Driven 2D Connected-Component Detector (`0` `ast.Assert`s)

- **New Module:** `UAT/uat_harness/pixel_island_detector.py`:
  - Runs `analyze_ortho_mask_pixel_islands(ortho_mask_png_path, tile_metadata)` over the pure white-on-black `contact_sheet_ortho_masks.png` (`fg_mask = tile_gray > 127` — immune to LDraw Black, Dark Blue, translucent canopies, and sRGB gamma!):
    1. Applies `1 px` `3 × 3` `scipy.ndimage.binary_closing` strictly to weld sub-pixel boundary raster seams between flush `0 LDU`-touching triangles while leaving any gap `>= min_resolvable_gap_ldu` (`>= 3 px`, e.g. `~2.4 LDU` on a `22`-stud aircraft, `~6.0 LDU` on a `55`-stud megastructure — explicitly reported in `tile_diagnostics["min_resolvable_gap_ldu"]`!) open.
    2. Labels `8`-connected components via `scipy.ndimage.label`, discards isolated raster slivers `< 8 px`, and records `{ view_id, ldu_per_px, min_resolvable_gap_ldu, foreground_px, pixel_island_count, primary_island_px, secondary_islands: [{ area_px, bbox_xyxy, centroid_xy }] }`.
    3. Records `ctx_exec.recorder.check_eq(f"contact_sheet_{view_id.lower()}_single_pixel_island", observed=pixel_island_count, expected=1)` across `("FRONT", "RIGHT_SIDE", "TOP_PLANFORM")` when `enforce_single_island=True`.
  - Register both seeded-bad controls (`airplane_touching_unclutched_94.mpd` for `C0.5` clutch gate and `airplane_tabletop_87.mpd` / lateral-island mask for `C2` pixel-island gate) in `_run_seeded_bad_oracle_controls()` ([`run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py)) and [`test_uat27_stage2_isolation_and_oracles.py`](../../../tests/remediation/test_uat27_stage2_isolation_and_oracles.py).

---

### Phase C3 — Real `runner.py` `finalize()` & Offline `verify_evidence.py` Integration (`App. A A.3.6`)

- **Files (Using Exact Existing Harness Symbols):**
  - [`UAT/uat_harness/runner.py`](../../../UAT/uat_harness/runner.py):
    - Add `self.contact_sheet_diagnostics: Optional[Dict[str, Any]] = None` on `AttemptExecutionContext`, serialized directly into the `result.json` dict built by `AttemptExecutionContext.finalize()`.
    - Add `ctx_exec.capture_six_view_contact_sheet(page, rel_shaded="contact_sheet_6view.png", rel_masks="contact_sheet_ortho_masks.png", producing_step=..., enforce_single_island=True)`: writes both PNGs, calls `stamp_png_provenance(path, attempt_id=self.attempt_id, candidate_digest=self.environment_proof.candidate_digest)` followed by `self.register_artifact(role="contact_sheet_6view", path=..., producing_step=...)` and `self.register_artifact(role="contact_sheet_ortho_masks", ...)`, runs `analyze_ortho_mask_pixel_islands()`, and records `self.recorder.check_eq(...)` assertions.
  - [`UAT/uat_harness/verifier.py`](../../../UAT/uat_harness/verifier.py): Offline `verify_evidence.py` validates `raw_sha256` and PNG `UATAttemptId` / `UATCandidate` `tEXt` provenance on both `contact_sheet_6view` and `contact_sheet_ortho_masks`, and re-runs `analyze_ortho_mask_pixel_islands()` directly on the archived mask PNG bytes to confirm `100%` reproducibility without launching a browser!
  - Wire `assert_mpd_mechanical_clutch_and_dat_integrity` (`C0.5`) and `capture_six_view_contact_sheet` (`C3`) into the settled-scene checkpoints in [`p0_document_persistence.py`](../../../UAT/uat_harness/journeys/p0_document_persistence.py), [`p0_recovery.py`](../../../UAT/uat_harness/journeys/p0_recovery.py), and [`p1_inventory_editing_a11y.py`](../../../UAT/uat_harness/journeys/p1_inventory_editing_a11y.py), and update stale `Three.js 0.179 -> 0.187` prose in [`README.md`](../../../README.md) (`App. A A.2`).

---

### Phase C4 — Cross-Browser & Headless Linux CI Qualification

- **Qualification Commands (`Gate C4`):**
  ```bash
  .venv/bin/python scripts/sync_upstream_topo_brick.py --check
  .venv/bin/ruff check src tests benchmarks scripts UAT
  (cd frontend && npm test && npm run build)
  MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest \
    tests/remediation/test_issue17_contact_sheet_and_pixel_islands.py \
    tests/remediation/test_uat27_stage1_verifier_and_legacy.py \
    tests/remediation/test_uat27_stage2_isolation_and_oracles.py \
    tests/remediation/test_uat27_stage3_and_stage4_gates.py \
    tests/e2e/test_z5_uat_26nov_signoff.py -q
  ```
- **Exit Criteria:**
  1. `C0.5` UAT Python gate deterministically rejects `airplane_touching_unclutched_94.mpd` (`0 LDU`-touching unclutched bricks), while `C2` mask-based pixel-island detector rejects visibly floating (`airplane_tabletop_87.mpd` antenna bbox) and laterally separated ground islands across dark, bright, and translucent LDraw palettes.
  2. Chromium and Firefox (macOS WebGL2 & Ubuntu `xvfb-run` Mesa `llvmpipe`) emit `1920 × 1280` shaded contact sheets + `1280 × 1280` binary ortho masks with `0` canvas resize events, `tracker.cameraTouchedByUser` unchanged, chiral tile landmarks verified, and `ldu_per_px` recorded per tile.
  3. `python -O UAT/scripts/verify_evidence.py` passes offline mask re-verification with `0` violations.

---

## Appendix A — Independent Assessment (2026-12-13)

- **Reviewer:** Claude (Fable 5.2), requested by Jacob. **Tree read:** `main @ 38dc3e6` local Apple Silicon working copy.
- **Method:** Read the cited frontend, UAT harness and verifier source; ran a read-only probe in the project `.venv` that reconstructs two airplane models and measures how far each detached part sits from the main body. No project file other than this appendix was changed.

### A.1 Verdict

**Buildable and low risk, but it does not detect the defect it is motivated by.** The contact sheet is worth having for human review and for the Issue `#19` plan. The pixel-island detector catches parts that are visibly separated. The detached bricks in the Issue `#15` airplane were not visibly separated, so this detector would have passed that model. The gate that does catch them already exists in Python and is not called anywhere in the UAT harness. Recommended: add that gate to the harness first, keep the contact sheet, and reposition the island detector as a complementary check with a mask-based foreground.

### A.2 Claims that checked out

| Claim | Evidence |
| :--- | :--- |
| Three.js `0.187.0`, `preserveDrawingBuffer: true` | [`package.json`](../../../frontend/package.json) line `17`; [`SceneManager.ts`](../../../frontend/src/core-viewer/three/SceneManager.ts) line `111`. The README's `0.179` is stale. |
| Grid enabled at `StudioViewport.tsx` line `265`; `addGrid()` at `utils.ts` lines `99–108` | Confirmed. The helper is unnamed and its handle is not kept. |
| `measureBrickVerticesInNDC()` at lines `555–620` checks the outer envelope only | Confirmed. |
| `scipy` and `pillow` are already runtime dependencies | [`pyproject.toml`](../../../pyproject.toml). No new dependency is needed. |
| CI already runs Chromium and Firefox under `xvfb` with Mesa | [`ci.yml`](../../../.github/workflows/ci.yml) lines `44–72`. |

### A.3 Findings, most important first

1. **The detector would not have caught the Issue `#15` airplane.** I reconstructed the 11 December UAT airplane (`94` parts, clutch components `91 + 1 + 1 + 1`). All three detached bricks are at `z = 0..24` and sit **`0 LDU`** from the main body on every axis. They touch it without sharing a stud. A touching part projects into the same pixel island in every view, grid or no grid. The §1 statement that these bricks "passed all automated viewport assertions" is true, but hiding the grid would not have changed the outcome.
2. **The real gate is not wired into UAT.** `compute_mechanical_clutch_components()` and `verify_delivered_mpd_dat_and_joints()` appear nowhere under `UAT/uat_harness/` or `UAT/scripts/`. Running both on every delivered or saved `.mpd` in a journey is pure Python, needs no browser, and would have failed the 11 December run directly. This is the highest-value change available and it is not in any of the four plans as a recorded assertion.
3. **The true reproducer is not under version control.** That airplane exists only in `UAT/runs/`, which is git-ignored. It should be frozen under `tests/fixtures/` as the canonical "touching but unclutched" case.
4. **Fault Control A is weaker and messier than described.** The legacy fixture has three detached parts, not one: the antenna (the manifest records `85.4 LDU` of daylight, not `~40`), a `85984` slope floating `16 LDU` clear, and a second `85984` touching but unclutched. The antenna will be detected. The floating slope may or may not separate in projection. The oracle should assert on the antenna's island specifically, with its expected bounding box.
5. **Thresholding lit colour against a dark navy background is fragile.** The mask is `max |rgb - (15, 23, 42)| > 14`. LDraw Black (`#1B2A34`) at about `60%` shading is `(16, 25, 31)`, which is inside the threshold. Dark Blue at about `50%` is `(12, 25, 45)`, almost exactly the background. Transparent canopies blend toward it too. Faces at those shading levels drop out of the mask and can split one object into several islands or erase a detached dark part. The Issue `#16` plan adds dark and translucent canopies to exactly these models. A second render per orthographic view with a flat override material on a black background gives an exact silhouette that does not depend on colour, lighting or GPU.
6. **Several harness names in the plan do not exist.**
    - `AttemptResultV2` is not a class. Attempt results are assembled in [`runner.py`](../../../UAT/uat_harness/runner.py) `finalize()`; [`schema.py`](../../../UAT/uat_harness/schema.py) defines `CellKey`, `PlannedCell`, `ArtifactManifestEntry` and proof records.
    - `run_all_paired_oracle_checks()` does not exist. Paired controls live in `_run_seeded_bad_oracle_controls()` in [`run_race_commissioning.py`](../../../UAT/scripts/run_race_commissioning.py) and in the stage-2 test.
    - `write_png_with_provenance()` does not exist. The pattern is `stamp_png_provenance()` followed by `register_artifact()`, as in `take_screenshot()`.
    - `recorder.check_equal()` is `check_eq()`.
    - `activeTrackerRef.cameraTouched` is `tracker.cameraTouchedByUser`.
7. **The gap-size claim depends on model size.** "`>= 3 px` equals `>= 2 LDU` at `640 px`" holds for a model about `22` studs wide (about `1.25 px` per LDU). At megastructure scale a `2 LDU` gap is under one pixel. The payload should record `ldu_per_px` for each tile, and the detector should report its minimum resolvable gap in LDU.
8. **The capture path is left as an either/or with a colour-space trap.** Resizing the live canvas triggers layout and resize observers, which the non-mutating requirement rules out. A `WebGLRenderTarget` avoids that, but it needs `samples` set to match the canvas anti-aliasing, and `readPixels` returns linear values, so a comparison against `#0f172a` will be off unless the output is encoded. Pick the render target, and use the mask pass from finding 5 so the detector never compares colours.
9. **Auto-fit may fight the capture.** `StudioViewport.tsx` re-fits the camera when `!tracker.cameraTouchedByUser`. The capture must not mark the camera as touched and must not let a pending auto-fit fire between tiles. Not verified against the tracker's state machine; it needs a Vitest case.
10. **The coordinate-basis row in §2 should be tested, not stated.** The table asserts a Studio-to-kernel axis mapping. The repository already has a parity oracle for this (`verify_studio_screenshot_asymmetric_landmarks_oracle`). The contact-sheet test should reuse the chiral fixture so a mirrored or swapped tile fails.

### A.4 Recommended changes

1. Add **Phase C0.5**: a harness helper that runs the clutch and `.dat` joint gates on every `.mpd` a journey generates, saves or reopens, recorded through `AssertionRecorder`. Make the frozen 11 December airplane its seeded-bad control.
2. Restate the detector's purpose in §1 as "visibly separated or floating geometry, and renderer transform faults", and remove the implication that it covers clutch disconnection.
3. Add a silhouette mask pass and run island labelling on the mask. Keep the shaded tiles for people and for the vision model.
4. Replace the non-existent names in C2 and C3 with the real ones listed in finding 6.
5. Record `ldu_per_px` per tile and store it in `contact_sheet_diagnostics`.
6. Keep C3's offline re-verification from archived PNG bytes. It is the right design, because it does not depend on re-rendering.

### A.5 Sequencing

This plan is the right foundation for the Issue `#19` plan's vision passes and for human review. For defect detection, the Issue `#18` plan's Phase F1 overlay and the C0.5 gate above deliver more and should come first.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Appendix A Finding | `Rev 2` Plan Disposition | Amended Sections & Gates |
| :--- | :--- | :--- |
| **`A.3.1`, `A.3.2` & `A.3.3` — `0 LDU`-touching unclutched parts (`91 + 1 + 1 + 1`) project into `1` pixel island; real Python clutch/`.dat` gate is missing from `UAT/uat_harness/`; freeze 11 Dec `.mpd`** | Explicitly separated detection roles in §1: added **`Phase C0.5`** (`assert_mpd_mechanical_clutch_and_dat_integrity` calling `compute_mechanical_clutch_components()` + `verify_delivered_mpd_dat_and_joints()` via `AssertionRecorder` on every generated/saved/reopened `.mpd`), froze the 11 Dec `94`-part model under `tests/fixtures/airplane_v081_touching_unclutched_94/` as its seeded-bad control, and scoped the 2D island detector to visibly separated/floating parts & Three.js transform regressions. | §1, §2 Diagram, §3 `Phase C0 & C0.5`, **`Gate C4`** |
| **`A.3.4` — `airplane_tabletop_87.mpd` has `3` detached parts (`85.4 LDU` mast + `16 LDU` slope + touching slope)** | Updated Fault Control A to assert specifically on the `85.4 LDU` `3957b.dat` antenna's projected secondary island bounding box above the upper-wing `Y` band in `FRONT` and `RIGHT_SIDE`. | §1.2, §3 `Phase C0` |
| **`A.3.5` & `A.3.8` — `#0f172a` color threshold drops dark/translucent parts; commit to `WebGLRenderTarget` without resizing DOM canvas or linear-vs-sRGB drift** | Replaced DOM canvas resizing and `#0f172a` color-distance thresholding with an offscreen `THREE.WebGLRenderTarget(640, 640)` (`sRGB` encoded for the `1920 × 1280` shaded contact sheet) **paired** with an unlit `samples: 0` `THREE.MeshBasicMaterial(0xffffff)` white-on-black (`0x000000`) orthographic silhouette mask pass (`contact_sheet_ortho_masks.png`). Added dark + translucent brick positive controls. | §1.2, §2, §3 `Phase C0`, `Phase C1`, `Phase C2` |
| **`A.3.6` — Replace nonexistent UAT harness symbol names with real codebase symbols** | Replaced `AttemptResultV2` -> `AttemptExecutionContext.finalize()`, `write_png_with_provenance()` -> `stamp_png_provenance()` + `register_artifact()`, `recorder.check_equal()` -> `recorder.check_eq()`, `activeTrackerRef.cameraTouched` -> `tracker.cameraTouchedByUser`, and `run_all_paired_oracle_checks()` -> `_run_seeded_bad_oracle_controls()` + `test_uat27_stage2_isolation_and_oracles.py`; also noted `README.md` `Three.js 0.179 -> 0.187` update. | §2, §3 `Phase C0.5`, `Phase C1`, `Phase C2`, `Phase C3` |
| **`A.3.7` — Minimum resolvable pixel gap scales with model size (`ldu_per_px`)** | Computed and recorded `orthoHalfSpanLdu`, `ldu_per_px`, and `min_resolvable_gap_ldu = 3.0 * ldu_per_px` per orthographic tile in `contact_sheet_diagnostics`. | §2 Table, §3 `Phase C1`, `Phase C2` |
| **`A.3.9` — Prevent `StudioViewport.tsx` auto-fit from racing multi-tile capture** | Added `diagnosticCaptureInProgressRef` auto-fit suppression during `captureDiagnosticSixViewContactSheet()` and added a Vitest regression case verifying `tracker.cameraTouchedByUser` and pending auto-fit state remain undisturbed. | §3 `Phase C1`, **`Gate C1`** |
| **`A.3.10` — Test Studio-to-tile coordinate basis rather than assuming it** | Added a chiral landmark-projection test across all `6` tiles reusing `verify_studio_screenshot_asymmetric_landmarks_oracle`'s asymmetric probe so any mirrored or swapped tile fails closed. | §3 `Phase C0` |
