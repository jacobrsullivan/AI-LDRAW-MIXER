# Extended Use Cases: Generative Text- & Image-to-Brick Synthesis (`AI-LDRAW-MIXER`)

Whereas [`five-use-cases.md`](five-use-cases.md) focuses on workflows where the user supplies explicit 3D geometry (an uploaded 3D mesh, an existing `.ldr` scene, or localized edits), the **three Extended Use Cases** below ask the system to synthesize complete, physically certified LDraw creations **directly from open-ended text descriptions or 2D photographs**—either across the entire `16,085`-part catalog or strictly bounded by a finite list of LDraw parts the user owns.

Accomplishing these use cases requires **both** a new upstream **Multimodal Generative Architect** component (capable of spatial planning, 2D-to-3D perception, and visual self-critique) **and** targeted extensions to `topo_brick` itself (most notably **color-coupled `(part_id, color_id)` finite inventories**, **ribbed hollow-shell volume budgeting**, **sparse-kit mold retrieval**, and **multi-submodel `.mpd` composition**).

---

## Summary Comparison Matrix

| Use Case | User Inputs | Part & Color Constraint | Primary New Challenge Beyond Current `topo_brick` | Target Studio Output |
| :--- | :--- | :--- | :--- | :--- |
| **`Extended-1`**<br>*Finite-Inventory Text-to-Brick* | 1. Finite LDraw parts list `(part_id, color_id, qty)`<br>2. Text prompt *(e.g., `"castle with a single tower"`)* | **Strict Hard Cap:** Must use $\le$ supplied `(part, color)` counts (`0` overruns) | Turning text into 3D architecture **scaled to fit** a fixed brick budget, hiding off-color surplus bricks inside the core, and surviving missing standard brick sizes | Certified `.mpd`, `0 STEP` build guide, and exact **Inventory Usage Ledger** (used vs. remaining pieces) |
| **`Extended-2`**<br>*Open-Catalog Text-to-Brick* | 1. Text prompt *(e.g., `"castle with a single tower"`)*<br>*(Optional: scale, studless style, `CC-BY-4.0` filter)* | **Unbounded Open Catalog:** Any of `16,085` parts (`32+` official LDraw colors) | Synthesizing crisp architectural structure + sculptural detail without "melted voxel blob" artifacts, plus attaching non-volumetric detail parts (flags, windows, hinges) | High-detail modular `.mpd` (named submodels), `0 STEP` guide, and purchasable **Bill of Materials** |
| **`Extended-3`**<br>*Finite-Inventory Image-to-Brick* | 1. Finite LDraw parts list `(part_id, color_id, qty)`<br>2. 2D picture / photograph | **Strict Hard Cap:** Must use $\le$ supplied `(part, color)` counts (`0` overruns) | Inferring 3D shape + true surface colors (ignoring lighting shadows) from one 2D view, and prioritizing scarce matching slopes/colors on the camera-facing front | Certified `.mpd` matched to the photo's silhouette & palette, side-by-side visual comparison, and **Inventory Usage Ledger** |

---

## `Extended-1`: Finite-Inventory Text-to-Brick Construction

> **Problem Statement:** *Given a finite list of LDraw parts and a text description (for example, `"castle with a single tower"`), an AI system constructs a physically buildable LDraw creation that matches the description using only the provided parts.*

### User Journey in `AI-LDRAW-MIXER`
1. **Supply Inventory & Prompt:** The user uploads a part list (LDraw `.ldr` parts bin, Rebrickable CSV, BrickLink XML, or a preset retail box like LEGO Classic `10698`) and types: `"castle with a single tower"`.
2. **Pre-Flight Budget & Scale Preview:** Before building, the studio calculates the total plastic volume and height capacity of the part list and proposes a realistic target scale (e.g., *"Your 380 pieces can build a hollow-walled `16×16`-stud courtyard castle with one `20`-course corner tower"*), offering a toggle for **"Allow Hidden Off-Color Filler Bricks Inside Core."**
3. **Interactive Result:** Within seconds, a certified LDraw castle appears in `LDRAW-CORE-VIEWER` with four perimeter walls, a clear arched gate, crenellations, and **exactly one** tall watchtower—using gray/tan bricks on the visible exterior, burying leftover bright yellow/pink bricks invisibly inside thick wall cores, and reporting **`0` inventory overruns**.

### Why Current `topo_brick` Alone Cannot Do This (And What Must Extend)
- **No Text-to-3D Spatial Planner:** `topo_brick.realize()` requires an input 3D mesh or `SparseTiledTargetField`; an AI architect must first translate `"castle with a single tower"` into explicit 3D geometry + clear doorway boxes (`forbidden_support_boxes`), and verify via visual critique that it generated *one* tower rather than zero or four.
- **Color-Blind `inventory_counts`:** Today, `topo_brick` tracks `inventory_counts` by `part_id` (mold shape) alone and assigns LDraw colors *after* building. `Extended-1` requires tracking **`(part_id, color_id)` pairs** jointly, saving matching colors for exterior skinning while routing mismatched colors to occluded interior support cells.
- **Solid Interiors Exhaust Small Part Lists:** Filling a castle solid wastes most of a user's bricks underground. `topo_brick` needs a **ribbed hollow-shell target mode** and **sparse-kit tiling fallbacks** when common `1×1` filler parts (`3005` / `3024`) run out.

---

## `Extended-2`: Open-Catalog Text-to-Brick Construction

> **Problem Statement:** *Given a text description (for example, `"castle with a single tower"`), an AI system constructs a physically buildable LDraw creation that matches the description using any parts in the `16,085`-part catalog.*

### User Journey in `AI-LDRAW-MIXER`
1. **Prompt & Aesthetic Controls:** With no inventory restriction, the user types `"castle with a single tower"` and chooses optional studio dials: **Scale** (`Mini` / `Standard 250–500 pcs` / `Megastructure 800+ pcs`), **Surface Style** (`Classic Studded` vs. `Smooth Studless`), and **Catalog Scope** (`Full 16,085-Part Open Catalog` vs. `Commercial-Safe CC-BY-4.0`).
2. **Modular Sculpted Synthesis:** The system designs a multi-part `.mpd` model (`courtyard_base.ldr`, `curtain_walls.ldr`, `arched_gatehouse.ldr`, `single_watchtower.ldr`, `roof_and_crenellations.ldr`), automatically retrieving curved arches (`3659`, `6182`), inverted corbel slopes (`3665`), SNOT masonry brackets (`87087`, `99780`), half-stud jumper offsets (`15573`), smooth parapet tiles (`3069b`), and spire/flag details.
3. **Interactive Result:** The finished creation loads into `LDRAW-CORE-VIEWER` with clean submodel selection—so the user can click just `single_watchtower.ldr` and drag or re-prompt it independently—backed by a 6-DoF stability certificate, `0 STEP` building instructions, and an exportable parts shopping list.

### Why Current `topo_brick` Alone Cannot Do This (And What Must Extend)
- **Architectural Precision vs. Organic Sculpting:** Pure text-to-3D neural meshes excel at organic shapes (dragons, statues) but often produce wobbly walls and plugged arches on buildings. Open-catalog synthesis needs a **dual-route generator** (procedural/LLM architectural CSG for crisp buildings + generative 3D meshes for organic forms) feeding `topo_brick`'s `Top-K` open-catalog sculptor.
- **Submodel (`.mpd`) & Detail-Part Synthesis:** `topo_brick.realize()` currently emits a single flat model and focuses on volumetric surface fit (`IoU`), ignoring non-volumetric decorative/functional parts (flags, window frames, doors, spire cones, click-hinges). Extending `topo_brick` with **compositional `.mpd` subassembly realization** (`PLACE_SUBASSEMBLY`) and **post-core landmark port attachment** unlocks true master-builder detail across all `16,085` parts.

---

## `Extended-3`: Finite-Inventory Image-to-Brick Construction

> **Problem Statement:** *Given a finite list of LDraw parts and a 2D picture, an AI system constructs a physically buildable LDraw creation that visually matches the image using only the provided parts.*

### User Journey in `AI-LDRAW-MIXER`
1. **Upload Picture + Part List:** The user drops in a photograph or illustration (e.g., a photo of their dog, a vintage car, a lighthouse, or a sketch of a cottage) alongside their finite LDraw parts list.
2. **Subject Isolation & 3D Preview:** `AI-LDRAW-MIXER` segments the foreground subject, estimates its 3D shape and true unshadowed surface colors, scales the target volume to fit the user's part count, and locks the **Primary Camera View** matching the input photo's angle.
3. **View-Prioritized Inventory Build:** The system constructs a 6-DoF gravity-certified build that spends the user's best-matching slopes, wedges, and colors on the **camera-facing front and silhouette edges**, while using surplus/off-color bricks for back-side reinforcement and internal counterweights.
4. **Interactive Result:** The studio displays a split **Input Photo vs. 3D Brick Creation** view (locked to the matching camera angle, then rotatable a full `360°`), with `0` inventory overruns and optional `"Missing 10 Bricks That Would Most Improve This Match"` suggestions.

### Why Current `topo_brick` Alone Cannot Do This (And What Must Extend)
- **Single-View 2D-to-3D Ambiguity & De-Lighting:** A new vision front-end must segment the subject, strip cast shadows/specular highlights so dark shadows aren't misread as black bricks, reconstruct a watertight 3D mesh, and orient its flattest stable base onto `topo_brick`'s `+Z`-up ground plane.
- **Symmetric 3D `IoU` Wastes Scarce Parts on the Unseen Back:** Today, `topo_brick` treats every side of a 3D mesh equally. When parts and colors are tightly rationed (`Extended-3`), `topo_brick` needs **view-ray visibility weighting** so scarce matching colors (`CIEDE2000`) and fine sculptural slopes win placements on the photographed front face first, while unseen interior/rear cells absorb leftover stock.
