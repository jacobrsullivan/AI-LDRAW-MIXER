# Engineering Assessment: `topographical-tensors` (`topo_brick` Subsystem)

**Upstream Repository:** `jacobrsullivan/topographical-tensors` (`v5.1.0`, Public, MIT Code License; `CC-BY-4.0` / `CC-BY-SA-4.0` Bundled Catalog Data)  
**Local Checkout on `apple-silicon-m4-pro`:** `~/Developer/topographical-tensors` (`main` @ `4d8eaa8`, Python `3.13.14` `.venv` ready)  
**Role in `AI-LDRAW-MIXER`:** Certified 3D brick synthesis, open-catalog sculptural retrieval, port-manifold snapping, AI/LLM legality masking, structural repair, and 6-DoF static equilibrium verification engine (consumed unmodified).

---

## 1. Executive Summary

`topographical-tensors` (`v5.1.0`) is a dual-domain geometric planning and optimization monorepo uniting searchless chess (`src/topo_chess/`) and certified 3D digital brick assembly (`src/topo_brick/`). Both domains share a single foundational thesis: **strictly separate exact deterministic domain invariants (local-frame kinematics, port reachability, socket CSG, and static equilibrium mechanics) from spatial/combinatorial search and learned representations.**

Within `src/topo_brick/` (verified across **64/64 passing pytest suites** and **Gates 1–8B** on both Apple Silicon and Linux x86_64), the brick builder is exposed through a clean, PEP 562 lazy-loaded Python package centered on the four-operation **`TopoBrickKernel`**:
1. **`realize()`** — Blind whole-target synthesis from 3D triangle meshes or voxel fields across up to `16,085` parts (`50–400 ms` typical single-core latency).
2. **`constrain()`** — Incremental frontier candidate expansion and hard physical legality masking (`~5–16 ms/step`) for interactive UI tools, code agents, and autoregressive LLMs.
3. **`repair()`** — Domain-scoped structural surgery that stabilizes, de-collides, or inventory-bounds existing builds while respecting user-locked hero bricks (`locked_instance_ids`).
4. **`certify()`** (+ standalone **`verify_certificate_independently()`**) — 6-domain mechanical/geometric certification backed by `highspy` 6-DoF contact-wrench linear programs and a zero-planner-import `2 LDU` (`0.8 mm`) CSG replay verifier.

---

## 2. Subsystem & Capability Breakdown

### 2.1 Dual Kinematic & Collision Engine (`topo_brick.interface`)
- **Discrete Integer Cubic Lattice (`ldu_frames.py`, `port_manifold.py`):**
  - Operates in $\mathbb{Z}_{\text{LDU}}^3 \rtimes SO(3)_{\text{cubic}}$ (`1 LDU = 0.4 mm`, `1 stud = 20 LDU`, `half-stud = 10 LDU`, `1 plate = 8 LDU`, `1 brick = 24 LDU`, preserving the exact `5:5:6` SNOT closure `5 plates = 40 LDU = 2 studs`) with **right-handed `+Z` up** (`WORLD_GRAVITY = (0, 0, -1)`).
  - Precomputes $O(1)$ composition/inversion tables over all `24` proper cubic rotations, strict open-interior `LDUBox` collision checks (so flush walls touch cleanly), socket-pocket CSG containment (preventing internal-wall collisions and over-inserted pins/bars), and **`O(1)` zero-copy trial rollback** (`push_trial_part` / `pop_trial_part`) for fast search.
- **Continuous $SE(3)$ Articulated Engine (`se3_kinematics.py`):**
  - `ContinuousAssemblyState` handles off-grid hinges (`[-115°, +115°]` continuous or `22.5°` detents), smooth/friction pins, cross-axles, turntables, ball joints (`≤ 42°` cone), 15-axis Gottschalk OBB SAT, `CoACD` `ConvexPolytope3D` SAT for nesting inside arches/concavities, damped Gauss-Newton closed kinematic loop solving (`< 10⁻³ LDU` residual), and recursive `.mpd` submodel flattening (`flatten_omr_mpd_to_se3`).

### 2.2 Compiled `16,085`-Part Open Catalog & `2 ms` Mold Retrieval
- **Catalog Scale & Connector Breadth (`brick_catalog.py`, `ldraw_shadow_catalog_compiler.py`):**
  - Combines `213` curated parametric `TIER_A` parts with `15,872` additional compiled official LDraw (`2610`) + LDCad Shadow parts (`COMBINED_BRICK_CATALOG = 16,085` unique parts; `6.29 MiB` total bundled compressed data), achieving **`99.52%` instance coverage** and **`100%` SE(3) round-trip fidelity** across `26` human Official Model Repository (`.mpd`) sets.
  - Supports **19 `ConnectorType`s across 6 families**: `STUD_TUBE`, `TECHNIC_PIN_HOLE`, `TECHNIC_AXLE_HOLE`, `BAR_CLIP`, `BALL_SOCKET`, and `HINGE_DETENT`, plus `320` deduplicated `CoACD` convex hull decompositions covering `6,828` non-convex parts.
- **Vectorized `uint64` Sculptural Retrieval (`catalog_retrieval_index.py`):**
  - Deduplicates `16,085` parts into `6,825` canonical mechanical molds (`849` flush System buildable molds across `12` taxonomy classes: curved/planar/steep/inverted slopes, arches, wedges, jumpers, SNOT brackets, smooth tiles, etc.), packing each `20×20×24 LDU` cell (`4×4×4` sub-voxels of `5×5×6 LDU`) into a single `uint64` bitmask + 6-D surface-normal signature.
  - Retrieves guaranteed-nested `Top-K` (`Top-16 ⊂ Top-32 ⊂ Top-48 ⊂ Top-64`) sculptural part kits in **`1.39–2.00 ms` p50**.
- **Built-In Commercial License Filter (`DATA_LICENSE.md`):**
  - Because `15,154` `TIER_B` parts adapt connector metadata from LDCad Shadow (`CC-BY-SA-4.0` ShareAlike), `topo_brick` provides `license_filter="cc_by_4_0_only"`, restricting synthesis strictly to `1,131` `TIER_A` (`MIT`) + `TIER_C` (`CC-BY-4.0` pure LDraw geometry) parts with **zero ShareAlike output**.

### 2.3 Solvers, Sculpting & Selective-Learning Architecture (`topo_brick.kernel` & `models`)
A vital architectural finding from inspecting the codebase and verification ledgers: **no pre-trained `.pt`/`.ckpt` neural weight files are bundled or required at runtime.** Under `topo_brick`'s **Dynamic Promotion Gate (`Gate 5`)**, every neural module (`SparsePortIPAEncoder`, `DescriptorFrameEncoder` `M1`, `LearnedCatalogAndPortFilter` `M2`, `PairwiseSynergyValueModel` `M3`, and `CandidateGraphDenoiser` `D3PM`) was benchmarked head-to-head against deterministic geometric/combinatorial controls on unseen topologies. Because deterministic solvers matched `100%` solve rates faster with zero training overhead, **0-parameter deterministic solvers are the production defaults**, while neural/LLM pathways serve specialized opt-in and guardrail roles:

| Engine / Mode | Default Status | Verified Capability & Latency (`Apple M4 Pro` / `arm64`) |
| :--- | :--- | :--- |
| **`OpenCatalogSculptedRealizer`** (`realize(..., part_retrieval="open_catalog_top_k")`) | **Production Sculptor (`0` params)** | `Top-48` retrieval + `10 LDU` jumper + `24`-pose SNOT + slope/arch/wedge `ΔIoU` sculpting (`0.9064` mean / `0.9295` median original-mesh IoU, `80/80` certified in **`134–205 ms` p50**), plus Option 3B **`CIEDE2000` perceptual color quantization** (`32` LDraw solid colors) and **`"smooth_studless"` tile finishing** (`-87.5%` exposed studs). |
| **`AdaptivePlateSlopeSkinning`** (`surface_refinement="adaptive_plate_slope"`) | **Fast `27`-Part Skinning (`0` params)** | `24 LDU` structural core + `8 LDU` plate terraces + `45°`/`30°` slopes (`0.8503` mean IoU, `80/80` certified in **`49–69 ms` p50**). |
| **`HierarchicalMacroBlockPlanner`** (`macro_block_mode="auto"`) | **Megastructure Planner (`0` params)** | Scales `263–1,008`-piece multi-arch/cantilever megastructures to `100%` certification (`0.9994` target IoU) in **`140–548 ms` p50** (`< 1.0 s` max). |
| **`S1` (`CoverAndRepairSolver`) & `S2` (`PairSeededLocalSearch`)** | **Core Course Solvers (`0` params)** | Deterministic single-thread `highspy` MILP (`threads=1, leaves=64, seed=0`) with canonical no-good cuts and opening-safe support pillars (`53–112 ms` p50). |
| **`BrickGrammarLogitsProcessor` & Agent `constrain()`** | **AI / LLM Guardrail Layer** | Compiles `kernel.constrain()` into a `128,256`-token BPE prefix trie (`~15.2 ms/step`, `100%` action validity) and lifts external AI code agents (`bricklayer-sdk`) from **`0%` to `94–100%`** certified 6-DoF builds. |
| **PyTorch Modules (`SparsePortIPAEncoder`, `M2`, `M3_Pairwise_Sparse`, `S4` `D3PM`)** | **Opt-In / Multi-Modal Sampling** | Compact (`6K–718K` param) $SE(3)_{\text{cubic}}$-invariant networks trainable in seconds on `apple-silicon-m4-pro`; `S4` `D3PMBatchSampler` retained specifically when a user wants **$K > 1$ diverse structural variations** of the same target. |

### 2.4 Mechanics, Heatmaps & Planner-Free Verification (`topo_brick.evaluation`)
- **6-DoF Contact-Wrench LP (`SparseStaticEquilibriumValidator`):** Models asymmetric tensile stud clutch vs. compressive wall bearing, Fourier-Motzkin coplanar patch hulls, Coulomb shear friction, `CLUTCHED_BASEPLATE` vs. `TABLE_FRICTION_ONLY` tipping, coupled multi-joint gravitational potential Hessians $\lambda_{\min}(H_{\text{free}}) > 0$, and exposes per-joint **`patch_utilizations` (`0.0 .. 1.0+`)** in **`0.4–4.5 ms`** (or `< 25 ms` at `1,000` bricks via plumb primal witness caching)—directly enabling real-time 3D structural stress heatmaps in `AI-LDRAW-MIXER`.
- **Independent Replay (`independent_verifier.py`):** AST-isolated from all planner code; replays `VersionedCertificateArtifact` JSONs against an independent `2 LDU` (`0.8 mm`) plastic-solid CSG voxelizer and `scipy` LP solver (`5.06e-12 g` max residual).

---

## 3. Critical Integration Findings & Pitfalls to Avoid in `AI-LDRAW-MIXER`

1. **CRITICAL: Dual Coordinate & Dual Part-Origin Convention (`se3_kinematics.py` vs. `ldraw_decomposer.py`):**
   - Standard LDraw (and `LDRAW-CORE-VIEWER`) uses **`-Y` up** with `3001.dat`-style System bricks anchored at their **top-stud-plane center**.
   - Internally, `topo_brick` uses **`+Z` up** (`x_tb = x_ld, y_tb = z_ld, z_tb = -y_ld`) and splits parts into **two local-origin regimes** tracked by `prim.is_ldraw_native_frame`:
     - `15,872` compiled catalog parts (`is_ldraw_native_frame == True`) use native LDraw `.dat` part origins rotated by `_C_LDRAW_TO_ZUP`.
     - `213` curated `TIER_A` parts (`is_ldraw_native_frame == False`) anchor rectangular bricks/plates/slopes at **stud `(0,0)` bottom** (`c_top` offset + `90°` local XY swap `_R_TB_TO_LDRAW_ZUP`) and apply a dedicated axis permutation for Technic pins (`_R_PIN_TB_TO_LDRAW_ZUP`).
   - **Mandatory Integration Rule:**
     - **Exporting to `LDRAW-CORE-VIEWER`:** Always call **`AssemblyState.to_ldraw_mpd()`** or **`_topo_brick_se3_to_ldraw_line()`** (`se3_kinematics.py`). **Never** call `ldraw_decomposer.export_state_to_ldr_text()`, which dumps raw `+Z`-up internal coordinates without `c_top` origin conversion and would render bricks rotated `90°` and shifted off-stud in the viewer.
     - **Importing from `LDRAW-CORE-VIEWER`:** Always call **`flatten_omr_mpd_to_se3(ldr_text, catalog=COMBINED_BRICK_CATALOG)`** (`se3_kinematics.py`), which handles `.mpd` hierarchy flattening, part-ID alias normalization (`normalize_ldraw_part_id`), and exact `_ldraw_pose_to_topo_brick_se3` conversion across all `16,085` parts.
2. **Thread Pinning vs. Web Server Concurrency:**
   - Benchmark harnesses call `enforce_and_audit_single_core()` (mutating process-wide thread counts). `AI-LDRAW-MIXER`'s backend service must **not** call benchmark audit runners inside the live server process; instead, instantiate `TopoBrickKernel()` directly and run heavier `realize()` / `repair()` jobs in a bounded worker pool so interactive `constrain()` / `certify()` calls never block.
3. **Explicit Physical Scope Boundaries to Surface Honestly in UI:**
   - Empirical destructive load calibration (`8/8` CMU hardware benchmarks + `0%` false-positive holdout) applies strictly to **`STUD_TUBE`** connections; Technic pins, axles, clips, hinges, and ball joints are certified kinematically and via 6-DoF wrench topology (`PhysicalValidationCert = UNKNOWN`).
   - `InsertionCert` verifies **6-axis monotone straight-line slide-in corridors**, not complex 6-DoF twist-and-weave assembly paths.
   - `topo_brick` does not itself generate 3D meshes or natural-language designs from text prompts; rather, it serves as the **deterministic physical realizer and legality filter** for meshes or edit programs proposed by users or external/local AI models.
