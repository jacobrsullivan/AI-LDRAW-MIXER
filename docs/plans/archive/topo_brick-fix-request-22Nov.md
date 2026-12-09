# Upstream `topo_brick` Kernel Fix & Enhancement Request (`Rev 2`, 22 November 2026)

**Target Upstream Repository:** `jacobrsullivan/topographical-tensors` (`topo_brick`)  
**Audited Upstream Release:** `v5.2.0` (tag `v5.2.0`, commit `ab45192988829c4ee5607446549bc2df13470b4a`)  
**Target Upstream Patch Release:** `v5.2.1`  
**Plan Revision:** `Rev 2` (integrates all factual corrections, acceptance gates, and cutover requirements from the 22 November 2026 Coverage Review in [Appendix A](#appendix-a--coverage-review-against-the-airplane-and-studio-ux-assessments); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))  
**Downstream Consumer:** `jacobrsullivan/AI-LDRAW-MIXER` (`vendor/topo_brick/` verbatim SHA-256 parity lock via `vendor/UPSTREAM_LOCK.json`)  
**Originating Evidence:** [`../assessments/airplane-assessment-22Nov.md`](../../assessments/airplane-assessment-22Nov.md) · [`../assessments/studio-ux-assessment-22Nov.md`](../../assessments/studio-ux-assessment-22Nov.md) · [`remediation-plan-22Nov.md`](remediation-plan-22Nov.md)

---

## 1. Executive Summary, Scope Ownership & Priority Matrix

During post-cutover visual and geometric auditing of `topo_brick` `v5.2.0` (`ab451929`), we confirmed one **demonstrated LDraw export/import frame defect (`TB-FIX-01`)** and one **large-build solver/support bottleneck (`TB-FIX-02`)**, alongside three targeted palette/finish, landmark-seating, and imported-datum improvements (`TB-FIX-03`–`TB-FIX-05`).

**Clear Ownership Boundary:**
- **`topo_brick` (`topographical-tensors`) owns:** **`TB-FIX-01`** and **`TB-FIX-02`** (primary upstream handoff), **`TB-FIX-03`** (corrected missing color `57` & non-opaque finish lookup), and supporting improvements **`TB-FIX-04`** (landmark uprightness/centering) and **`TB-FIX-05`** (explicit nonzero ground-plane datum in certificates). Neither `TB-FIX-04` nor `TB-FIX-05` caused a failed Studio workflow.
- **`AI-LDRAW-MIXER` owns (and ships independently without waiting on `v5.2.1`):** Studio camera framing, model file Open/Save/Save As lifecycle, `Build · Settings · Inspect` tabs, actionable status & fault recovery, 3D CSG fuselage/wing color assignment, aircraft archetype geometry, independent exported-MPD `.dat`/joint verification, and blinded human recognition evaluation ([`remediation-plan-22Nov.md`](remediation-plan-22Nov.md)).

| Request ID | Priority & Role | Component (`topo_brick/*`) | Summary | Required Upstream Acceptance Evidence |
| :--- | :---: | :--- | :--- | :--- |
| **`TB-FIX-01`** | **`P0` Primary Defect** | `interface/se3_kinematics.py`, `interface/tier_a_catalog.py` | Calibrate per-part LDraw `.dat` SE(3) export/import frames against independent `.dat` + connector-seating fixtures across hand-authored & shadow catalog molds. | Closes `85.4 LDU` daylight gap on assembled `"airplane"` export; passes signed joint separation + connector axis/polarity checks on (1) assembled airplane, (2) rotated asymmetric mold, and (3) nested `.mpd` at non-identity pose. |
| **`TB-FIX-02`** | **`P1` Primary Dependency** | `kernel/adaptive_surface_and_macro_planner.py`, `evaluation/static_equilibrium.py` | Enforce shared wall-clock deadline across **both** native HiGHS and SciPy fallback LP paths, terminate timed-out work, return a distinguishable budget status, and pre-screen cantilevered supports respecting `forbidden_support_boxes`. | Separate profiles of exact open-catalog tabletop `MEGASTRUCTURE` `"airplane"` and synthetic cantilever; verified solver termination on deadline; preserved biplane interplane wing gap. |
| **`TB-FIX-03`** | **`P2` Finish & Lookup Fix** | `kernel/colored_inventory_allocator.py`, `kernel/open_catalog_realizer.py` | Add missing `LDConfig.ldr` color `57` (`Trans_Orange`, `ALPHA 128`) to `_palette_maps()` and add explicit finish-aware handling for transparent (`36`, `47`, `57`) and pearlescent (`297`) parts vs. `54`-entry `LDRAW_SOLID_PALETTE_SRGB`. | `0` unmapped color IDs across `set_10698_1_790.json` (`33` IDs) and full `LDConfig.ldr`; transparent/pearlescent finishes never silently map to opaque `Light Bluish Gray (71)`. |
| **`TB-FIX-04`** | **`P2` Supporting Placement** | `kernel/subassembly_realizer.py` | Enforce upright `+Z` orientation for `BAR_POLE_ANTENNA` on upward ports and deterministic centroid-nearest stud tie-breaking. | Evaluated *after* `TB-FIX-01`: seated (`0.0 LDU`) upright mast on odd- and even-width upper wings + regression check preserving intentional non-upright attachments on other roles. |
| **`TB-FIX-05`** | **`P2` Adjacent Import** | `evaluation/static_equilibrium.py`, `evaluation/independent_verifier.py` | Deliver explicit `ground_plane_z_ldu: float = 0.0` in `SparseStaticEquilibriumValidator` and `CERTIFICATE_SCHEMA_VERSION = "1.1.1"` (preserving `"1.1.0"` default `0.0`). | Pose-preserving re-export and independent verifier replay on both a legacy `0.0`-datum fixture and a `-24.0`-datum (`LDraw Y=0`) fixture. |

---

## 2. Detailed Technical Specifications, Reproducers & Acceptance Gates

### `TB-FIX-01` (`P0` Primary Defect) — Independent `.dat` & Connector-Seated SE(3) Frame Calibration

#### Problem Statement & Three Distinct Empirical Measurements
In `topo_brick/interface/se3_kinematics.py` (`lines 1635–1678`, `_topo_brick_se3_to_ldraw_line`), `is_ldraw_native_frame=True` parts export in LDraw's native origin frame (`t_ld = _C_LDRAW_TO_ZUP.T @ t_tb`), whereas hand-authored `EXTENDED_BRICK_CATALOG` parts (`tier_a_catalog.py`, `is_ldraw_native_frame=False`) fall into a 3-branch port heuristic whose default branch assumes the `.dat` origin `(0, 0, 0)` lies at `c_top = (0.5*(xmin+xmax), 0.5*(ymin+ymax), zmax)` with `_R_TB_TO_LDRAW_ZUP.T` (`90°` Y rotation in LDraw).

For `3957b` (`Antenna 4H with Flat Top`, `hull_boxes` `z = [0..96]`, `Port 0: ANTI_STUD STANDARD_STUD` + `Ports 1–2: BAR_3_18MM`), three distinct measurements characterize the bug on locked `v5.2.0` (`ab451929`):
1. **`+96 LDU` Identity Export Translation:** At `Identity` (`t_tb = (0, 0, 0), R_tb = I`), `_topo_brick_se3_to_ldraw_line("3957b", ident, 15)` emits:
   ```text
   1 15 0 -96 0 0 0 -1 0 1 0 1 0 0 3957b.dat
   ```
   applying `Y_ldraw = -96` (`+96 LDU` upward shift in `+Z`-up) with a `90°` yaw matrix.
2. **`+93.0 LDU` Lowest Triangle at Identity:** Official `3957b.dat` places its LDraw `(0, 0, 0)` datum near the base step, with its lowest bottom-rim triangles at `y_local = +3.0 LDU` and its tip at `y_local = -88.0 LDU`. Under `Y_ldraw = -96`, the rendered `.dat` mesh spans `Y_world = [-184.0 .. -93.0]`, i.e., **`Z_up = [+93.0 .. +184.0] LDU`** instead of seating on `z = 0`.
3. **`85.4 LDU` Daylight Gap in the Assembled Tabletop Airplane:** In the delivered `"airplane"` build (`1 15 110 -216 70 -1 0 0 0 1 0 0 0 -1 3957b.dat`, placed at `uz = 120` with `180°` yaw), the antenna's lowest rendered `.dat` vertex sits at `213.0 LDU` (`216 - 3`) while the highest vertex of every other brick (including `4 LDU` upper-wing studs above `z = 120`) reaches `127.6 LDU`, leaving **`85.4 LDU` (`> 10` plates) of visible empty air**.

#### Why Current Round-Trip & AABB Checks Are Insufficient Alone
- **Self-inverse cancellation:** `_ldraw_line_to_topo_brick_se3` subtracts the exact same `c_top` offset during `.mpd` import, so `to_ldraw_mpd() -> flatten_omr_mpd_to_se3()` reports `0.0 LDU` round-trip error even when the `.dat` mesh floats `96 LDU` away.
- **Outer-bounds ambiguity:** Matching an outer AABB alone can still pass an inverted bar/antenna (`180°` flip) or a `90°`/`180°`-misrotated asymmetric slope/hinge/door whose bounding box happens to be square! Therefore, expected replacement transforms **must not be hand-prescribed from AABBs alone**; they must be derived from and validated against an **independent `.dat` subfile + connector-seating fixture** (`stud.dat` / `stud4a.dat` / axle / pin / clip subfile primitives inside official `.dat` files).

#### Minimal Executed Reproducer (`v5.2.0` @ `ab451929`)
```python
import numpy as np
from topo_brick.interface.se3_kinematics import ContinuousSE3Pose, _topo_brick_se3_to_ldraw_line

ident = ContinuousSE3Pose.from_matrix_and_pos(np.eye(3), (0.0, 0.0, 0.0), orthonormalize=False)
print(_topo_brick_se3_to_ldraw_line("3957b", ident, 15))
# Emits: 1 15 0 -96 0 0 0 -1 0 1 0 1 0 0 3957b.dat
```

#### Preliminary `.dat` Audit Summary & Required Full-Catalog Scope
An initial scan of `289` `.dat`-backed parts in `BRICK_CATALOG ∪ EXTENDED_BRICK_CATALOG ∪ LANDMARK_DETAIL_INDEX` flagged `98` hand-authored (`is_ldraw_native_frame=False`) parts and `1` shadow-compiled (`is_ldraw_native_frame=True`) part (`58176`) with `> 6.0 LDU` AABB discrepancy (spanning Technic axles/liftarms `3705`–`3708`/`32524`, doors/windows `60621`/`60607`, antennas/bars `3957b`/`30374`, cheese slopes `54200`/`85984`, reference-stud slopes/corners `3039`/`4286`/`2357`, and hinges/brackets `3937`/`99207`).

Because `289` is a subset of the **`16,085` compiled catalog IDs**, `TB-FIX-01` requires:
1. **Pinned Official LDraw Library & Full `16,085`-Part Audit:** Record the exact official LDraw `complete.zip` release tag and SHA-256 digest, audit **all** catalog IDs (both `is_ldraw_native_frame=False` and `is_ldraw_native_frame=True`), and classify every discrepancy across unified bands (`0–4.5 LDU`, **`4.5–6.0 LDU`**, and `> 6.0 LDU`) into:
   - *(a)* Expected physical stud/pin protrusions (`4.0 LDU` stud height),
   - *(b)* Intentional conservative `hull_boxes` collision envelopes vs. `.dat` visual chamfers, or
   - *(c)* Genuine SE(3) datum/orientation frame errors.
2. **Per-Primitive Calibrated Frame (`ldraw_export_rot_matrix`, `ldraw_export_offset_ldu`):** Calibrate `(R_tb_to_ld, t_tb_to_ld)` against official `.dat` connector subfile positions (`stud*.dat`, anti-stud tubes, pin/axle axes) and apply the exact inverse in `_ldraw_line_to_topo_brick_se3` and `export_compositional_mpd`.
3. **Mandatory Upstream Acceptance Gates:**
   - **Assembled Airplane Fixture:** Exported tabletop airplane places `3957b.dat` with `0.0 LDU` signed vertical separation (`<= 0.5 LDU` numerical tolerance) and coaxial stud-to-antistud seating on the upper wing.
   - **Rotated Asymmetric Mold Fixture:** Non-identity (`90°`, `180°`, `270°`) placements of asymmetric slopes/corners/doors (`3039`, `4286`, `2357`, `60621`) match both `.dat` triangle envelopes and mated stud/tube coordinates.
   - **Nested Compositional `.mpd` Fixture:** Multi-level child submodel at non-identity world offset & rotation preserves exact world `.dat` triangle positions and joint contact across export and `flatten_omr_mpd_to_se3` round-trip.

---

### `TB-FIX-02` (`P1` Primary Dependency) — Deadline Enforcement Across HiGHS & SciPy + Cantilever Support Pre-Screening

#### Problem Statement & Empirical Scope
Two recorded Studio open-catalog `"airplane"` jobs at `MEGASTRUCTURE` (`job-0806e31caeb8` and `job-a248be7ccd28`) entered `H0_PRESET_MEGASTRUCTURE` (`28 × 26 × 24`) at `~3.5 s` and expired at the `90.0 s` job wall-clock limit with `NO_CERTIFIED_RESULT_WITHIN_BUDGET` and no `.mpd`. While those event logs identify the active candidate rather than attributing every second to HiGHS, standalone profiling of `macro_block_mode="force"` on the rescaled `28 × 26 × 9`-course (`560 × 520 × 216 LDU`) cantilevered biplane spent `29+ s` inside `HiGHS 1.16.0` LP solves under `foundation_policy="table_friction_only"`.

#### Required Upstream Changes & Acceptance Gates
1. **Separate Profiling Before & After Patch:** Profile and report stage breakdowns separately for (a) the exact open-catalog tabletop `MEGASTRUCTURE` `"airplane"` target and (b) the synthetic cantilevered macro-block benchmark.
2. **Unified Deadline Across Both LP Backends (`evaluation/static_equilibrium.py` & `construction_kernel.py`):**
   - Accept `deadline_monotonic_s: Optional[float] = None` / `max_wall_clock_s: Optional[float] = None` on `TopoBrickKernel.realize()` and `SparseStaticEquilibriumValidator`.
   - Enforce the **exact same deadline** on **both** the native `highspy` solver (`time_limit`) and the `scipy.optimize.linprog` fallback (`options={"time_limit": ...}`), returning a **distinguishable budget status** (e.g., `RealizationStatus.BUDGET_EXCEEDED` / `EquilibriumStatus.BUDGET_EXCEEDED`, distinct from physical infeasibility) and asserting in tests that timed-out solver calls **actually stop executing** within bounded grace (`<= 250 ms`).
3. **Forbidden-Volume-Safe Cantilever Support Columns:**
   - When `foundation_policy == "table_friction_only"` and `support_policy == "minimal_permanent_pillars"`, ensure any pre-screened support pillars **strictly avoid `forbidden_support_boxes`** and **preserve intentional architectural air gaps** (specifically verifying that a biplane's visible interplane gap between lower and upper wings is not filled into a solid brick wall!).
   - Record elapsed time, remaining fallback budget, achieved scale, and certification outcome; treat any `< 1.5 s` latency target as a benchmark requirement tied to a named workload and reference hardware (e.g., Apple M4 Pro `64 GB`), not an unqualified universal constant.

---

### `TB-FIX-03` (`P2` Corrected Baseline) — Missing `LDConfig` Color `57` & Finish-Aware Transparent / Pearlescent Handling

#### Corrected Empirical Baseline (`v5.2.0` @ `ab451929`)
*(Note: The airplane's grey fuselage occurred under `OPEN_CATALOG` unlimited stock due to `AI-LDRAW-MIXER`'s `csg_compiler.py` Z-slab color mask—not `topo_brick`'s palette table.)*

Direct inspection of `topo_brick` `v5.2.0` against `AI-LDRAW-MIXER`'s checked-in Set `10698-1` (`790`-piece) inventory (`33` distinct color IDs in `colored_counts`) and bundled `LDConfig.ldr` establishes:
- `LDRAW_SOLID_PALETTE_SRGB` (`open_catalog_realizer.py`) already contains **`54` solid entries** (including `4` Red, `19` Tan, and `27` Lime).
- Exactly **`4`** of the kit's `33` color IDs are absent from `LDRAW_SOLID_PALETTE_SRGB`:
  - `36` (`Trans_Red`, `ALPHA 128`),
  - `47` (`Trans_Clear`, `ALPHA 128`),
  - `57` (`Trans_Orange`, `ALPHA 128`), and
  - `297` (`Pearl_Gold`, `PEARLESCENT`).
- After `_palette_maps()[0]` supplements in `colored_inventory_allocator.py`, **only color `57` (`Trans_Orange`, `VALUE #F08F1C`, `ALPHA 128`)** is missing from the allocator lookup! Because `57` is a **transparent** finish, an opaque-only palette expansion cannot fix that miss.

#### Proposed Upstream Fix & Acceptance Checks
1. Add color `57` (`Trans_Orange`, `#F08F1C`, `alpha=128`) and audit all official `LDConfig.ldr` retail color IDs so `_palette_maps()` has **`0` unmapped fallback-to-gray misses** across official `LDConfig.ldr` codes.
2. Add explicit **finish metadata (`SOLID`, `TRANSPARENT`, `PEARLESCENT`, `METALLIC`)** to `_palette_maps()` and `ColoredInventorySpec` (e.g., `trans_substitution_penalty_de00: float = 12.0` when `enable_translucency=False`) so transparent (`36`, `47`, `57`) and pearlescent (`297`) bricks are matched accurately by sRGB+finish rather than either collapsing to `Light Bluish Gray (71)` or substituting silently for opaque structural masonry without finish awareness.

---

### `TB-FIX-04` (`P2` Supporting Improvement) — Upright `+Z` Orientation & Deterministic Centroid Tie-Breaking in `attach_semantic_landmarks`

#### Problem Statement & Dependency on `TB-FIX-01`
In `topo_brick/kernel/subassembly_realizer.py`:
- `lines 218–225` enforce `pose_c.z_axis == (0, 0, 1)` for cones, domes, windows, doors, and masonry, omitting `BAR_POLE_ANTENNA`.
- `lines 182–201` (`_port_sort_key`) tie-break equal-`Z` candidate ports by `(ep.x, ep.y)` (minimum `X`, minimum `Y`) rather than proximity to the XY center of `req.anchor_box_ldu`.

*(Note: An upright mast that still floats `+96 LDU` fails the airplane case; `TB-FIX-04` must be validated **after** `TB-FIX-01` frame calibration.)*

#### Acceptance Checks
1. **Odd- & Even-Width Upper Wing Seating:** After `TB-FIX-01`, verify a **seated (`0.0 LDU` gap), upright (`+Z`)** `3957b` mast on the nearest legal stud to the wing center—including an **even-width wing** (e.g., `14` studs wide where exact `cx` lies between two stud columns) with deterministic tie-breaking.
2. **Non-Upright Role Regression Check:** Verify an **intentionally non-upright attachment** outside `BAR_POLE_ANTENNA` (e.g., lateral `HINGED_PANEL_MOUNT` or side-clip `CLIP_FLAG_BANNER`) still succeeds unimpeded.

---

### `TB-FIX-05` (`P2` Adjacent Import Capability) — Explicit `ground_plane_z_ldu` Certificate & Verifier Support

#### Single Concrete Deliverable Specification
*(Note: Studio's everyday UX opens, displays, and saves `.mpd` models—including `Unchecked` imports—independently of this change. To avoid ambiguity between a diagnostic-only change and a certificate extension, `v5.2.1` specifies the explicit ground-plane parameter below.)*

1. Add `ground_plane_z_ldu: float = 0.0` to `SparseStaticEquilibriumValidator`, `TopoBrickKernel.certify()`, and `CERTIFICATE_SCHEMA_VERSION = "1.1.1"` (while `SUPPORTED_CERTIFICATE_SCHEMAS` continues to accept `"1.1.0"` certificates with implicit `ground_plane_z_ldu = 0.0`).
2. Replace hardcoded `abs(z_g) <= 0.25` checks in `static_equilibrium.py` and `_independent_cubic_equilibrium_lp` (`independent_verifier.py`) with `abs(z_g - ground_plane_z_ldu) <= 0.25`.
3. **Acceptance Checks:**
   - Certifying and re-exporting an imported LDraw `Y = 0` (`zmin = -24.0`) model with `ground_plane_z_ldu = -24.0` preserves `0.000 LDU` Type-1 poses without external translation wrappers.
   - Replay **both** a legacy `"1.1.0"` (`ground_plane_z_ldu = 0.0`) fixture and a `"1.1.1"` (`ground_plane_z_ldu = -24.0`) fixture through `verify_certificate_independently`.

---

## 3. Upstream Handoff & Evidence-Gated Downstream Cutover Protocol

Before `AI-LDRAW-MIXER` executes `Phase X0` ([`remediation-plan-22Nov.md`](remediation-plan-22Nov.md)) against tagged `jacobrsullivan/topographical-tensors@v5.2.1`:
1. **Published Audit & Library Provenance:** Commit the pinned LDraw `.dat` library version + archive SHA-256, the reproducible `.dat` + connector-seating audit script, and per-ID results across all `16,085` catalog IDs (explicitly covering `is_ldraw_native_frame=True` outliers such as `58176` and every mold in the `4.5–6.0 LDU` band, separating stud protrusions and conservative collision hulls from frame errors).
2. **Verbatim Lock Sync & Schema Backward Compatibility:** Sync via `scripts/sync_upstream_topo_brick.py --ref v5.2.1 --check` (`100%` SHA-256 parity in `vendor/UPSTREAM_LOCK.json`) and verify both legacy `"1.1.0"` certificates and `"1.1.1"` certificates in `tests/architect/test_e0_upstream_kernel_parity.py`.
3. **Per-Mold Quarantine Release & Assembled Airplane Closure:** Release individual molds from `AI-LDRAW-MIXER`'s `v5.2.0` quarantine **only** when they pass `AI-LDRAW-MIXER`'s independent exported-MPD `.dat` + joint-seating checks, and confirm the preserved assembled-airplane fixture (`3957b.dat` on upper wing) closes the `85.4 LDU` visible gap to `0.0 LDU`.

---

## Appendix A — Coverage review against the airplane and Studio UX assessments

**Verdict, 22 November 2026.** Send TB-FIX-01 and TB-FIX-02 upstream with the acceptance checks below. They address a demonstrated export defect and a plausible bottleneck on the large-build path. Correct TB-FIX-03 before handoff. TB-FIX-04 improves placement and TB-FIX-05 supports imported models, but neither was established as the cause of a failed Studio workflow. Mixer owns camera framing, model files, settings, status and recovery, aircraft design, and user evaluation. Those changes can proceed independently. [Airplane evidence](../../assessments/airplane-assessment-22Nov.md) · [Studio UX requirements](../../assessments/studio-ux-assessment-22Nov.md) · [Mixer plan and companion review](remediation-plan-22Nov.md#appendix-a--coverage-review-against-the-airplane-and-studio-ux-assessments)

| Request | Assessment and evidence needed for acceptance |
| --- | --- |
| **01 · Export and import frames** | **Direct coverage, incomplete gate.** The recorded antenna had 85.4 LDU of daylight above the rest of the exported model. The identity reproducer on the locked kernel actually emits `1 15 0 -96 0 0 0 -1 0 1 0 1 0 0 3957b.dat`. Its translation confirms the datum problem; the rotation differs from the example above. The identity part’s lowest triangle at +93, the +96 translation, and the assembled model’s 85.4 gap are three different measurements. Establish the expected connector seating from an independent DAT/connector fixture before prescribing an exact replacement Type-1 line. Test the exported airplane assembly, a rotated asymmetric mold, and a nested MPD at non-identity pose. Measure signed separation and connector orientation at the intended joint. A self-inverse import/export pair or matching outer bounds can pass with a wrongly oriented connector. [Export and inverse](../../../vendor/topo_brick/interface/se3_kinematics.py) |
| **02 · Solver budget and supports** | **Direct coverage of a dependency.** Two actual Studio Megastructure jobs expired at 90 seconds without an MPD. Their event logs locate the last active candidate; they do not attribute every second to HiGHS. Profile the exact open-catalog tabletop request and the synthetic cantilever separately. Exercise native HiGHS and the SciPy fallback with the same deadline, return a distinguishable budget outcome, and check that timed-out work stops. Record elapsed time, remaining fallback budget, achieved scale and certification. Confirm added pillars respect forbidden volumes and preserve the biplane’s visible wing gap. Treat the 1.5-second target as a benchmark requiring a named workload and machine. [Solver paths](../../../vendor/topo_brick/evaluation/static_equilibrium.py) |
| **03 · Palette** | **Baseline contradicted.** The vendored solid table has **54 entries**, including red 4, tan 19 and lime 27. The checked-in 790-piece inventory has **33 distinct color IDs** in `colored_counts`. Four are absent from the solid table (36, 47, 57, 297). After allocator supplements, **only 57** is absent from the lookup, and the bundled LDConfig identifies it as transparent orange. An opaque-only expansion cannot fix that particular miss. Reframe this request around measured missing IDs and handling of transparent finishes. The airplane’s grey fuselage occurred with unlimited stock. Mixer X1.3 should test color placement on the fuselage and wings. [Palette](../../../vendor/topo_brick/kernel/open_catalog_realizer.py) · [Allocator](../../../vendor/topo_brick/kernel/colored_inventory_allocator.py) · [Kit](../../../src/mixer_architect/assets/inventories/set_10698_1_790.json) · [LDConfig](../../../src/mixer_architect/assets/LDConfig.ldr) |
| **04 · Landmark direction and centering** | **Supporting improvement.** An upright but floating mast still fails the airplane case. After frame calibration, test a seated, upright mast on the nearest legal stud to the center of the upper wing. Include an even-width wing where the exact center lies between studs, deterministic tie-breaking, and an intentionally non-upright attachment outside this role. |
| **05 · Ground-plane datum** | **Adjacent import capability.** The UX requirement is to open, display and save a model, including one whose verification is unknown. It does not require every imported file to pass static verification. An explicit ground-plane value and a diagnostic-only change have different outcomes. Specify which the release delivers. For a changed certificate, preserve poses on re-export and replay both a legacy zero-plane fixture and a nonzero-plane fixture through the independent verifier. |

**Cutover decision.** The request reports 289 DAT-backed molds checked, 98 hand-authored outliers and one native-frame outlier (`58176`). That is a subset of the 16,085 catalog IDs. Publish the pinned DAT library identity, audit script, per-ID results and exceptions, including native-frame parts, before declaring an allowlist. Distinguish conservative collision envelopes, stud protrusions and genuine frame errors. Confirm the remaining 4.5–6.0 LDU band explicitly because the audit and release thresholds differ. Verify old certificates and the chosen new schema across Mixer’s version-pinned parity tests. Release individual molds from quarantine when they pass the independent exported-geometry checks. A tag and a matching vendor hash establish provenance. The assembled-airplane fixture establishes whether the visible gap closed. [Current parity tests](../../../tests/architect/test_e0_upstream_kernel_parity.py)

**Review scope.** The vendor lock check passed for all 58 files at `ab451929`. The palette counts above compare the kit IDs with `LDRAW_SOLID_PALETTE_SRGB` and the keys of `_palette_maps()[0]` in that checkout. The identity reproducer was executed. The wider 289-mold audit, proposed patch and performance targets were not independently rerun for this document review.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Review Item | `Rev 2` Integration in Main Specification |
| :--- | :--- |
| **Ownership & priority split** | §1 separates primary upstream defects (`TB-FIX-01`, `TB-FIX-02`) from corrected finish lookup (`TB-FIX-03`, `P2`) and supporting/adjacent requests (`TB-FIX-04`, `TB-FIX-05`, `P2`), and states `AI-LDRAW-MIXER`'s independent ownership of framing, files, UX, CSG color, aircraft design, and user studies. |
| **01 · Export/import frames** | §2 (`TB-FIX-01`) updates the identity reproducer to the exact `1 15 0 -96 0 0 0 -1 0 1 0 1 0 0 3957b.dat` line, distinguishes `+96` translation vs. `+93` lowest triangle vs. `85.4 LDU` assembled gap, removes the unverified replacement line, and mandates independent `.dat` + connector-seating checks (signed separation + connector orientation) across the assembled airplane, rotated asymmetric molds, and nested non-identity `.mpd`s. |
| **02 · Solver budget & supports** | §2 (`TB-FIX-02`) separates event-log timeout facts from HiGHS attribution, requires profiling the exact tabletop `MEGASTRUCTURE` airplane and synthetic cantilever separately, mandates shared deadlines + verified termination + distinguishable status across **both** HiGHS and SciPy fallback, checks `forbidden_support_boxes` and preserved biplane wing gap, and qualifies `< 1.5 s` by workload and hardware. |
| **03 · Palette baseline** | §2 (`TB-FIX-03`) replaces the erroneous 24-color claim with the verified `54`-entry `LDRAW_SOLID_PALETTE_SRGB` and `33`-color `set_10698_1_790.json` baseline (`36`, `47`, `57`, `297` absent from solid; only `57` `Trans_Orange` absent from `_palette_maps()[0]`), reframing `TB-FIX-03` around missing ID `57` and finish-aware handling of transparent/pearlescent parts. |
| **04 · Landmark direction & centering** | §2 (`TB-FIX-04`) gates evaluation *after* `TB-FIX-01` and adds odd/even-width upper-wing seated mast tests plus a non-upright attachment regression test for other roles. |
| **05 · Ground-plane datum** | §2 (`TB-FIX-05`) commits to one concrete deliverable (`ground_plane_z_ldu: float = 0.0` in `"1.1.1"` with `"1.1.0"` backward compatibility), requiring pose-preserving re-export and independent verifier replay on `0.0` and `-24.0` fixtures. |
| **Cutover gates** | §3 requires pinned `.dat` library version/digest, committed full-`16,085`-part audit script & per-ID results (including `is_ldraw_native_frame=True` parts and the `4.5–6.0 LDU` band), schema parity tests, per-mold quarantine release gated on independent geometry/joint checks, and assembled-airplane gap closure. |
