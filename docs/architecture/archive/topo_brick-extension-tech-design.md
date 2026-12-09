# Technical Design: Extending `topo_brick` & `AI-LDRAW-MIXER` for Generative Text- & Image-to-Brick

This document explains—in plain, practical terms alongside concrete module boundaries—how we leverage **`topo_brick`'s existing capabilities to their fullest** while adding the **new upstream AI components** and **five targeted `topo_brick` kernel extensions** needed to accomplish [`extended-use-cases.md`](../../overview/extended-use-cases.md) (`Extended-1`, `Extended-2`, and `Extended-3`).

---

## 1. Core Architectural Principle: Never Ask an AI to Do Physics Math

When people try to build Text-to-LEGO or Image-to-LEGO systems by asking an LLM or diffusion model to spit out raw LDraw coordinates (`1 4 20 -24 10 ...`), it fails almost every time on models above ~30 bricks: walls miss studs, bricks intersect, arches collapse, and part counts exceed the user's inventory (`0 / 50` qualified builds for standalone AI agents in `topo_brick`'s `Gate 5` benchmark).

**Our core rule is a strict division of labor:**
1. **New Upstream AI ("The Architect & Art Critic"):** Understands words (`"castle with a single tower"`), understands 2D pictures, plans 3D shapes and color zones, scales the target to fit the user's brick budget, and visually checks rendered drafts.
2. **Extended `topo_brick` ("The Master Engineer"):** Takes those 3D targets, color maps, opening boxes, and exact `(part_id, color_id, count)` inventories, and handles **100% of mold retrieval, port snapping, hollow-core interlocking, color allocation, 6-DoF gravity certification, and `.mpd` LDraw emission.**

---

## 2. End-to-End Generative Pipeline

All three extended use cases flow through a single four-stage pipeline hosted on `apple-silicon-m4-pro` (Apple M4 Pro, 64 GB unified memory):

```mermaid
flowchart TB
    subgraph Inputs["User Inputs in AI-LDRAW-MIXER"]
        Text["Text Prompt\n('castle with a single tower')"]
        Img["2D Picture / Photo"]
        Inv["Part Constraint\n• Finite List: (part_id, color_id, qty)\n• OR Open Catalog (16,085 parts)"]
    end

    subgraph Stage1["Stage 1: Multimodal Generative Architect (New Component)"]
        Router["Intent & Domain Router\n(Architectural/Structured vs. Organic/Photo)"]
        RouteA["Route A: LLM Spatial Blueprint\n(BrickSceneDSL: Named CSG Submodels,\nClear Openings, Symmetry & Landmark Tags)"]
        RouteB["Route B: 2D/Text -> 3D Mesh Generator\n(Subject Seg + Albedo De-Lighting +\nTextured Mesh + Upright Grounding)"]
        Text --> Router
        Img --> RouteB
        Router -->|"Buildings / Vehicles / Mech"| RouteA
        Router -->|"Creatures / Statues / Props"| RouteB
    end

    subgraph Stage2["Stage 2: Inventory-Aware Scale & Shell Planner (New + Ext 3)"]
        Budget["Plastic Volume & Color Feasibility Sizer\n• Scales (X, Y, Z) to fit finite inventory\n• Carves ribbed hollow interiors if budget-tight"]
        RouteA & RouteB & Inv --> Budget
    end

    subgraph Stage3["Stage 3: Extended TopoBrickKernel (Leveraged + Exts 1–5)"]
        Kernel["Extended topo_brick Realizer\n• Ext 2: Inventory-Masked Top-K Retrieval & Sparse Tiling\n• Ext 4: Multi-Submodel (.mpd) & Landmark Port Attachment\n• Ext 1 & 5: Core/Skin Color Flow + Camera-View Priority\n• Existing: 2-LDU CSG + HiGHS 6-DoF LP + Step Trace"]
        Budget --> Kernel
    end

    subgraph Stage4["Stage 4: Closed-Loop Render & VLM Critic (New Component)"]
        Critic["Headless 4-View LDraw Renderer + VLM / Vision Critic\n• Checks prompt semantics ('exactly 1 tower?', 'gate clear?')\n• Checks photo silhouette & color match (Extended-3)\n• Adjusts DSL / scale (max 2–3 fast loops)"]
        Kernel --> Critic
        Critic -.->|"Refine scale / proportions"| Budget
        Critic -.->|"Fix missing semantic feature"| RouteA
    end

    Critic ==>|"100% Certified .mpd + BOM / Inventory Ledger"| Studio["LDRAW-CORE-VIEWER Studio"]
```

---

## 3. Leveraging Existing `topo_brick` Capabilities to the Fullest

Before writing any new solver logic, we reuse **`topo_brick` `v5.1.0`'s battle-tested subsystems** directly for the hardest geometric and mechanical problems:

| Existing `topo_brick` Module | How It Powers `Extended-1`, `Extended-2`, and `Extended-3` As-Is |
| :--- | :--- |
| **`CATALOG_RETRIEVAL_INDEX`** (`catalog_retrieval_index.py`) | Instant (`1.4–2.0 ms`) `uint64` sub-voxel + surface-normal retrieval across `6,825` canonical System molds (`12` classes: arches, curved/steep/inverted slopes, wedges, half-stud jumpers, SNOT brackets, smooth tiles)—directly powering **`Extended-2`**'s open-catalog sculpting. |
| **`realize_open_catalog_sculpted`** (`open_catalog_realizer.py`) | Multi-wave `5×5×6 LDU` sub-voxel sculptor (`0.906` mean / `0.930` median mesh IoU in `~135–205 ms`), `license_filter="cc_by_4_0_only"`, and `"smooth_studless"` tile finishing (`-87.5%` exposed studs). |
| **`forbidden_support_boxes`** (`TopoBrickKernel.realize`) | Guarantees that architectural openings emitted by the AI planner (castle gates, windows, archways, bridge spans) stay `100%` clear of stray support bricks. |
| **`HierarchicalMacroBlockPlanner`** (`adaptive_surface_and_macro_planner.py`) | Scales large **`Extended-2`** castles and monuments (`250–1,000+` bricks) in `< 500 ms` with phase-shifted `8×8`-stud seam interlocking. |
| **`SparseStaticEquilibriumValidator` & `independent_verifier.py`** | Certifies every generated build under 6-DoF gravity (`CLUTCHED_BASEPLATE` or `TABLE_FRICTION_ONLY`), verifies monotone straight-line part insertion corridors, emits `0 STEP` build traces, and replays `2 LDU` CSG + LP proofs independently. |
| **`CIEDE2000` Color Engine** (`srgb_to_cielab`, `ciede2000_delta_e`) | Perceptual color-distance math in CIE $L^*a^*b^*$ space—reused directly as the cost matrix when matching finite colored brick inventories to target meshes/photos. |
| **`se3_kinematics.py` & `port_manifold.py`** | Exact `-Y`-up official LDraw `.mpd` export (`to_ldraw_mpd`), `19` connector types across `6` families, and $O(1)$ `push_trial_part` / `pop_trial_part` rollback for fast candidate probing. |

---

## 4. New System Component: The Multimodal Generative Architect (`mixer_architect`)

Because `topo_brick` begins at 3D geometry, we introduce **`mixer_architect`**—a modular AI front-end + visual critic that runs ahead of and around `topo_brick`:

### 4.1 Dual-Route 3D Target Generation (Why One AI Model Isn't Enough)
1. **Route A — LLM Architectural Blueprint (`BrickSceneDSL`) for Structured Prompts (`Extended-1` & `Extended-2`):**
   - Prompts like `"castle with a single tower"`, `"suspension bridge"`, or `"biplane"` have crisp flat walls, symmetry, hollow rooms, and countable parts (*"a **single** tower"*). Raw Text-to-3D mesh generators often blur walls and melt doorways.
   - Instead, an LLM emits a compact JSON/Python **`BrickSceneDSL`** describing named 3D primitives (boxes, cylinders, prisms, gable roofs, battlements), boolean cutouts (`forbidden_support_boxes` for gates/windows), target RGB colors per module, and semantic attachment tags (e.g., `tag="spire_tip"` or `tag="hinged_gate"`).
   - A deterministic CSG mesher turns each module into clean `(verts, faces, vertex_colors_rgb)` for `topo_brick`.
2. **Route B — Image/Text-to-3D Textured Mesh Reconstruction (`Extended-3` & Organic `Extended-1`/`2`):**
   - For **`Extended-3` (input picture)**—or organic text prompts like `"sitting golden retriever"` or `"gnarled bonsai tree"`—the pipeline runs:
     1. **Subject Segmentation (`rembg` / `SAM 2`):** Strips background clutter from the input photo.
     2. **Albedo De-Lighting:** Normalizes harsh cast shadows and glossy highlights so a shaded white wall in a photo isn't misread as dark gray plastic.
     3. **Single-Image / Text-to-3D Generator (Local on `apple-silicon-m4-pro` MPS or Pluggable API):** Generates a watertight textured 3D mesh `(verts, faces, vertex_colors_rgb)` (e.g., `TRELLIS` / `Hunyuan3D-2` / `TripoSG`) and rotates its flattest stable base onto `topo_brick`'s `+Z`-up ground plane while recording the **input photo's camera direction $\hat{\mathbf{v}}_{\text{cam}}$**.

### 4.2 Pre-Flight Inventory Sizer & Closed-Loop Visual Critic
- **Inventory Volume Sizer (`Extended-1` & `Extended-3`):** Sums the user's part list volume $V_{\text{inv}} = \sum n_{p,c}\,\text{vol}(p)$ and picks `(max_xy_studs, max_z_courses)` + hollow-wall thickness so target brick volume lands at `~65–80%` of $V_{\text{inv}}$ (leaving slack for seam staggering and scarce shapes). Because `topo_brick.realize()` takes only `~100–300 ms`, the sizer can test **3 candidate scales in parallel** in under a second!
- **Render-and-Critique Loop:** Renders 4 orthographic/perspective views of `topo_brick`'s LDraw output and checks them with a Vision-Language Model (for `Extended-1`/`2`: *"Does this build clearly show a castle with **one** tower and a passable gate?"*) or DINOv2 + silhouette/color similarity (for `Extended-3` against the input photo). If a tower is too stubby or an inventory ran short on the roof, it adjusts the DSL/scale and re-runs `topo_brick` (`≤ 3` iterations).

---

## 5. Five Targeted Extensions Inside `topo_brick`

Inspecting `topo_brick` `v5.1.0`'s source code revealed five specific places where extending the kernel unlocks `Extended-1`, `Extended-2`, and `Extended-3` without compromising a single existing certificate:

### Extension 1: Color-Coupled Finite Inventory & Core/Skin Color Hiding (`Extended-1` & `Extended-3`)
- **Current Limitation:** `TopoBrickKernel.realize(..., inventory_counts)` only counts `part_id` (shape), ignoring brick color, and `assign_perceptual_ldraw_colors()` paints bricks *after* placement assuming infinite stock of every color.
- **How We Extend `topo_brick`:**
  1. Introduce `ColoredInventorySpec = Dict[Tuple[str, int], int]` mapping `(part_id, color_id) -> count` (derived into marginal shape bounds `shape_counts[part_id] = sum_c counts[part_id, c]` during geometric packing).
  2. Classify every placed brick in `AssemblyState` by **surface visibility** (`exterior_visible_area` vs. `100%` interior occluded core).
  3. Solve a **Minimum-Cost Network Flow** (via `scipy.optimize.milp` / `min_cost_flow` in `< 5 ms`) assigning concrete `(part_id, color_id)` stock to placed instances of each `part_id`:
     - **Occluded Core Bricks ("Filler"):** Cost `0` for *any* color—automatically burying surplus off-color bricks (pink, lime, yellow) inside hidden wall cores and foundations!
     - **Visible Exterior Bricks:** Cost = `visibility_weight * CIEDE2000(brick_color, target_surface_rgb)` + smooth neighbor-coherence bonus, plus optional 1-for-2 same-footprint swaps (e.g., substituting two `1×2` gray bricks for one `1×4` brick if `1×4` only exists in bright red).
  4. Extend `InventoryCert` in `certify()` and `independent_verifier.py` to audit exact `(part_id, color_id)` non-overrun.

### Extension 2: Inventory-Masked Mold Retrieval & Sparse-Kit Fallbacks (`Extended-1` & `Extended-3`)
- **Current Limitation:** `CATALOG_RETRIEVAL_INDEX.retrieve_top_k()` searches all `849` System molds globally, and `open_catalog_realizer.py` assumes `1×1` bricks/plates (`3005` / `3024`) are always available to fill odd single-stud gaps.
- **How We Extend `topo_brick`:**
  1. Add `allowed_part_ids` masking directly inside `retrieve_top_k()` so mold retrieval ranks only the slopes, arches, wedges, and brackets actually present in the user's part list.
  2. Replace hardcoded `3005`/`3024` gap-fill assumptions with a **Parity-Aware Sparse Tiler**: if a user owns zero `1×1` bricks (e.g., only `1×2` and `2×2` bricks), course boundaries erode/dilate by `≤ 1` stud so every course remains tileable by even-parity bricks without leaving unstable gaps.

### Extension 3: Ribbed Hollow-Shell Target Mode (`Extended-1` & `Extended-3`)
- **Current Limitation:** `voxelize_triangle_mesh_to_target_field` fills closed 3D meshes `100%` solid, burning finite brick budgets on invisible interior plastic.
- **How We Extend `topo_brick`:**
  - Add `HollowShellPolicy(wall_thickness_studs=1, diaphragm_pitch_studs=6, min_roof_support_corbel=True)` to `AdaptiveSurfaceTarget`.
  - Carves interior voids while automatically retaining thin internal cross-ribs beneath tower floors and roofs so `SparseStaticEquilibriumValidator` and `InsertionCert` pass `100%`—letting a 300-brick inventory build a castle **2x–3x larger** in linear footprint and height.

### Extension 4: Compositional `.mpd` Subassembly Realizer & Semantic Landmark Attacher (`Extended-1` & `Extended-2`)
- **Current Limitation:** `realize()` emits a single flat `.ldr` file and only places volumetric surface-covering molds, skipping decorative/functional LDraw parts (flags, spire cones, window frames, doors, click-hinge drawbridges).
- **How We Extend `topo_brick`:**
  1. **`SubassemblySceneRealizer`:** Accepts a multi-component `BrickSceneDSL` graph, realizes each architectural module (`courtyard`, `curtain_walls`, `gatehouse`, `single_tower`), stitches shared stud/SNOT boundary interfaces, certifies submodel placement via `topo_brick`'s existing `AtomicOpType.PLACE_SUBASSEMBLY`, and emits a clean multi-block `.mpd` file.
  2. **`SemanticLandmarkAttacher`:** After the volumetric body is certified, queries `state.get_active_frontier()` near DSL landmark tags (e.g., tower apex studs, gate hinge ports, window recesses) and calls `kernel.constrain()` to snap decorative/functional catalog parts (`4589` cone, `2525` flag, `60592` window, hinged drawbridge) with guaranteed `2 LDU` CSG clearance and static equilibrium.

### Extension 5: Camera-Ray Visibility Priority for Single-Picture Builds (`Extended-3`)
- **Current Limitation:** `open_catalog_realizer` weights front, side, and unseen back sub-voxels equally.
- **How We Extend `topo_brick`:**
  - Accept an optional `primary_view_dir: Optional[Tuple[float, float, float]]` in `realize()`.
  - Sub-voxels and exterior faces visible along `primary_view_dir` (and silhouette rim edges) receive a **`2.5x` weight** in both `ΔIoU` slope selection and Extension 1's `(part_id, color_id)` network-flow color allocator—ensuring the user's scarcest matching slopes and colors go to the photographed front face first, while the unseen rear acts as a structural counterweight reservoir.

---

## 6. Step-by-Step Execution Summary & Honest Guardrails

| Use Case | Execution Path & Expected Latency on `apple-silicon-m4-pro` (M4 Pro) | Built-In Guardrail When Constraints Are Impossible |
| :--- | :--- | :--- |
| **`Extended-1`**<br>*(Parts List + Text)* | LLM `BrickSceneDSL` (`~1–2 s`) $\to$ Volume Sizer + Hollow Shell $\to$ Extended `realize()` w/ `ColoredInventorySpec` (`~0.2–0.5 s` × 3 scales) $\to$ VLM 1-tower check (`~1 s`) $\implies$ **`~3–6 s` total** | If the part list physically cannot build a recognizable castle + tower (e.g., `< 25` flat tiles), builds the **best certified micro-scale silhouette possible** AND outputs a **"Minimum Missing Parts Suggestion"** showing the 10–20 bricks needed to unlock full scale. |
| **`Extended-2`**<br>*(Open Catalog + Text)* | Router picks `BrickSceneDSL` (for castle) + `Top-48` Open-Catalog Sculptor + `SubassemblySceneRealizer` + `SemanticLandmarkAttacher` (`~0.4–1.2 s` kernel + `~1–3 s` AI) $\implies$ **`~2–5 s` total** | Enforces `license_filter="cc_by_4_0_only"` automatically whenever Commercial-Safe mode is toggled; guarantees `100%` `verify_certificate_independently` pass on every submodel. |
| **`Extended-3`**<br>*(Parts List + Picture)* | Segment + De-Light + Image-to-3D Mesh (`~2–6 s` on M4 Pro MPS) $\to$ Hollow Shell + Camera-Weighted `realize()` w/ `ColoredInventorySpec` (`~0.3–0.6 s`) $\to$ Photo Reprojection Check $\implies$ **`~4–9 s` total** | Separates lighting shadows from brick albedo before `CIEDE2000` matching; locks camera preview to photo angle while guaranteeing the unseen back still stands up on a real table (`TABLE_FRICTION_ONLY`). |
