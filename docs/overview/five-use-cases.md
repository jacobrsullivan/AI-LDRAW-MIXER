# Five Top-Level Use Cases to Explore (`AI-LDRAW-MIXER`)

These five top-level use cases map out how **`AI-LDRAW-MIXER`** connects **`LDRAW-CORE-VIEWER`** (the interactive 3D studio) with **`topographical-tensors` / `topo_brick`** (the geometric, sculptural, and physical construction kernel) to unlock workflows neither project can deliver alone.

---

## Use Case 1: Sculpted 3D Mesh & AI-Shape-to-Brick Realization
**Core Kernel Capabilities:** `TopoBrickKernel.realize()`, `CATALOG_RETRIEVAL_INDEX` (`Top-K` over `16,085` parts), `HierarchicalMacroBlockPlanner`, Option 3B `CIEDE2000` Color & `"smooth_studless"` Tile Skinning

### User Experience
A creator imports any 3D triangle mesh (`.glb`, `.obj`, `.stl`—either hand-modeled or generated from text/image via a 3D AI model) into `AI-LDRAW-MIXER`, sets the target stud footprint, optionally draws "keep-clear" bounding boxes for doorways, arches, or hollow interiors, and chooses:
- **Detail Tier:** Fast 27-part brick/plate/slope skinning (`~50 ms`), Sculpted Open-Catalog `Top-48` (`~150–400 ms` across curved slopes, wedges, arches, half-stud jumpers, and SNOT brackets), or Megastructure Macro-Blocks (`250–1,000+` pieces in `< 1 s`).
- **Finish & Licensing:** Standard studded vs. **Smooth Studless** tile finish (`~87%` exposed-stud reduction), automatic perceptual LDraw color matching from mesh vertex colors, and **All Parts (`16,085`)** vs. **Commercial-Safe (`CC-BY-4.0` only)**.

### Result in the Studio
Within a fraction of a second, the certified LDraw assembly materializes inside `LDRAW-CORE-VIEWER`'s 3D viewport and Monaco editor, complete with a Semi-Transparent Ghost Mesh overlay showing target fit (`IoU`), a parts bill-of-materials, and a playable `0 STEP` building sequence ready for manual refinement.

---

## Use Case 2: Smart Port-Snapped Interactive Building & Ghost Previews
**Core Kernel Capabilities:** `AssemblyState.get_active_frontier()`, `TopoBrickKernel.constrain()`, `COMBINED_BRICK_CATALOG` (`6` Connector Families), Socket-Pocket CSG

### User Experience
Instead of manually nudging floating-point `X/Y/Z` gizmos and guessing LDraw coordinates in text, the user opens a searchable `16,085`-part catalog drawer (filterable by category: Bricks, Plates, Curved Slopes, SNOT Brackets, Technic Pins/Axles, Clips/Bars, Hinges) and drags a part over the 3D scene:
- Nearby compatible exposed ports (`STUD_TUBE`, `TECHNIC_PIN_HOLE`, `TECHNIC_AXLE_HOLE`, `BAR_CLIP`, `BALL_SOCKET`, `HINGE_DETENT`) illuminate on the model.
- As the cursor approaches a port, a translucent **3D Ghost Brick** snaps cleanly into legal orientations (`R` key cycles valid $C_4$ / roll / hinge poses).
- Color-coded feedback shows **Green** (collision-free, clear insertion path, gravity-stable), **Amber** (fits geometrically, but causes tipping unless counterweighted), or **Red** (plastic wall collision or blocked insertion corridor).

### Result in the Studio
Clicking commits the snapped official `-Y`-up Type-1 line into the Zustand store and Monaco editor at interactive frame rates (`~5–15 ms` per frontier query), bringing CAD-grade multi-connector snapping to `LDRAW-CORE-VIEWER` across System, SNOT, and Technic parts.

---

## Use Case 3: Live Structural X-Ray, Stress Heatmap & Certified Build Steps
**Core Kernel Capabilities:** `flatten_omr_mpd_to_se3()`, `TopoBrickKernel.certify()`, `SparseStaticEquilibriumValidator` (`patch_utilizations`), `PerturbationCert`, `verify_certificate_independently()`

### User Experience
A user loads any existing `.ldr` or multi-submodel `.mpd` creation—or edits lines live in Monaco—and toggles **"Physics & Buildability X-Ray"**, switching freely between **Clutched Baseplate** mode and **Free-Standing Tabletop** (`TABLE_FRICTION_ONLY`) mode:
- **Joint Stress Heatmap:** `LDRAW-CORE-VIEWER` tints bricks/joints from cool blue (`0%` load) to bright red (`≥ 90%` clutch/fulcrum utilization), pinpointing the exact weakest seam or tipping fulcrum before a single physical brick is bought.
- **Diagnostic Badges:** Flags intersecting plastic walls (`2 LDU` CSG), off-lattice floats, un-insertable trapped cavities, or floppy multi-joint mechanisms (negative gravitational Hessian eigenvalues).
- **Step-by-Step Build Scrubber:** Decomposes or replays the build step-by-step (`0 STEP`), verifying that every intermediate partial assembly stands up on its own without collapsing mid-build, and exports a standalone `VersionedCertificateArtifact` JSON proof.

### Result in the Studio
Designers get instant mechanical engineering telemetry (`< 25 ms` for hundreds of bricks) directly on top of their 3D model, turning `LDRAW-CORE-VIEWER` into a physical-buildability workbench.

---

## Use Case 4: Hero-Locked Structural Auto-Repair & Inventory-Bounded Remixing
**Core Kernel Capabilities:** `TopoBrickKernel.repair()`, `locked_instance_ids`, Finite `inventory_counts` (e.g., Retail Set `10698` / Custom Part Lists), Domain Infeasibility Proofs (`PROVEN_INFEASIBLE`)

### User Experience
A builder crafts a dramatic cantilevered wing, stone arch, or sculptural facade in `LDRAW-CORE-VIEWER` that fails the Tabletop X-Ray—or uses rare molds they do not physically own. Using `LDRAW-CORE-VIEWER`'s multi-select (`Shift+Click`), they select the visible "hero" exterior bricks and click **"Lock Selected"**, optionally attach a **Finite Inventory** (such as LEGO Classic `10698` or an uploaded BrickLink XML/CSV), and run **"Auto-Stabilize & Remix"**:
- `topo_brick` re-staggers internal seams, substitutes available inventory parts inside unlocked regions, or synthesizes minimal internal counterweights/support piers within a user-chosen edit budget (`max_edits`).
- The 3D viewport displays a **Visual Diff** (green = newly added/substituted bricks, red wireframe = removed bricks, gold outline = untouched locked hero bricks) for one-click Accept or Revert.
- If the locked bricks themselves collide or exceed the maximum possible counterweight moment, the UI surfaces `topo_brick`'s mathematical impossibility proof (`PROVEN_INFEASIBLE`) and highlights the exact offending overhang rather than silently deleting locked work.

### Result in the Studio
Users can sculpt freely with zero fear of physics early on, lock the aesthetics they love, and let `topo_brick` engineer the hidden structural core or adapt the build to parts they actually have on their desk.

---

## Use Case 5: Conversational AI Co-Builder With Hard Physical Guardrails
**Core Kernel Capabilities:** `BrickGrammarLogitsProcessor` + `TopoBrickKernel` (`constrain`, `realize`, `repair`, `certify`) as Tool/Token Guardrails for Local (`apple-silicon-m4-pro` MPS) or Cloud LLMs/Agents

### User Experience
Alongside the 3D viewport and Monaco editor, the user opens an **AI Co-Builder Drawer**, selects a sub-region of their model in 3D, and types natural-language build or modification requests—such as:
> *"Extend this castle wall 8 studs east, add a 4-stud wide arched gatehouse with a hinged drawbridge, cap the battlements with smooth dark-bluish-gray tiles, and keep my existing tower locked."*
- Or requests **Creative Variations**: *"Show me 3 structurally distinct ways to bridge this 12-stud canyon using Technic or SNOT arches"* (leveraging `topo_brick`'s multi-modal `D3PMBatchSampler` / portfolio search).

### Result in the Studio
Unlike raw LLMs that hallucinate intersecting or floating LDraw coordinates (`0%` standalone physical qualification in `Gate 5` benchmarks), the AI agent in `AI-LDRAW-MIXER` never writes unchecked Type-1 lines directly. Instead, it emits structured region targets, constructive tool calls, or grammar-masked token streams (`BrickGrammarLogitsProcessor`) mediated by `TopoBrickKernel` (`94–100%` certified qualification)—streaming physically valid, gravity-certified LDraw edits live into the 3D studio with full undo/redo history.
