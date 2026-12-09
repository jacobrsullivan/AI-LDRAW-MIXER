# Technical Design Overview: `AI-LDRAW-MIXER`

This document sets out the high-level system design, key technical requirements, fundamental assumptions, and practical implications for **`AI-LDRAW-MIXER`**, explained in plain, straightforward terms.

---

## 1. The Big Picture (In Simple Terms)

Think of building `AI-LDRAW-MIXER` like pairing an **architect's drafting table** with a **structural engineer**:

- **`LDRAW-CORE-VIEWER` is the Drafting Table (in your web browser):** It draws 3D bricks on screen, lets you spin the camera, lets you click and drag pieces, and shows the plain-text LDraw file alongside the 3D view. However, it has no idea how real bricks work—it happily lets two bricks pass right through each other or float in midair.
- **`topographical-tensors` (`topo_brick`) is the Master Builder & Structural Engineer (in Python):** It knows the exact 3D shape and connector sockets of **16,085 brick types**, knows how to turn a 3D shape into a tight brick sculpture in less than half a second, knows which connectors fit together, and uses physics math to check whether a model will stand up or tip over. However, it has no screen, camera, or user interface.
- **`AI-LDRAW-MIXER` is the Workbench and Translator between them:** Because we want to leave both `LDRAW-CORE-VIEWER` and `topographical-tensors` completely untouched, `AI-LDRAW-MIXER` wraps around them. It adds smart building tools, visual overlays, and AI assistants on the browser side, and runs a lightweight Python bridge service on **`apple-silicon-m4-pro`** that translates every user or AI action into `topo_brick` calls and sends standard LDraw bricks back to the screen.

---

## 2. High-Level System Design

### 2.1 Keeping Both Original Projects Untouched

`AI-LDRAW-MIXER` lives in `~/Developer/AI-LDRAW-MIXER` on `apple-silicon-m4-pro` and brings in the two public projects as **read-only building blocks** (pinned Git submodules under `vendor/`):

```text
AI-LDRAW-MIXER/
├── vendor/
│   ├── LDRAW-CORE-VIEWER/        # Read-only upstream (TypeScript + Three.js + Monaco)
│   └── topographical-tensors/    # Read-only upstream (Python topo_brick engine)
├── apps/
│   └── mixer-studio/             # Browser UI shell + 3D overlays + catalog & AI panels
├── services/
│   └── mixer-bridge/             # Python FastAPI + WebSocket server wrapping topo_brick
└── shared/
    └── schemas/                  # JSON contracts for scenes, ports, stress maps & diffs
```

Neither folder inside `vendor/` is ever edited. All new features, bug workarounds, coordinate translators, and AI workflows live in `apps/mixer-studio/` and `services/mixer-bridge/`.

### 2.2 How the Pieces Talk to Each Other

```mermaid
flowchart LR
    subgraph Browser["Web Browser (Mixer Studio UI)"]
        UI["New Mixer Panels\n• Part Catalog & Inventory\n• Mesh Import & AI Chat\n• Lock / Repair / Step Bar"]
        Core["LDRAW-CORE-VIEWER (Unmodified)\n• Three.js 3D Viewport\n• Gizmos & Multi-Select\n• Monaco LDraw Editor"]
        Overlay["3D Scene Overlays\n• Snap Ports & Ghost Bricks\n• Stress Heatmap & Diffs"]
    end

    subgraph BobsMini["apple-silicon-m4-pro (M4 Pro / 64 GB Unified Memory)"]
        Bridge["Mixer Bridge Service\n(Python FastAPI + WebSockets)\n• Session State Cache\n• Coordinate & ID Adapter\n• AI Agent / LLM Orchestrator"]
        Topo["topographical-tensors: topo_brick\n(Unmodified Python Package)\n• realize()  • constrain()\n• repair()   • certify()\n• 16,085-Part Compiled Catalog"]
        LDrawLib["Shared LDraw Parts Library\n(~478 MB .dat Geometry Files)"]
    end

    UI <-->|"REST (Build / Repair / Mesh)\nWebSocket (Live Snapping)"| Bridge
    UI <--> Core
    Overlay -->|"Mounts into SceneManager.scene"| Core
    Core -->|"Fetches .dat Meshes"| LDrawLib
    Bridge <-->|"In-Process Python Calls"| Topo
```

### 2.3 Two-Lane Communication Pattern

Different actions need different speeds, so the bridge uses two lanes:
1. **The Fast Interactive Lane (`< 50 ms`, WebSocket / Warm Session):** Used while hovering a brick near a stud (`constrain`) or toggling the gravity stress heatmap (`certify`). The Python bridge keeps the current model loaded in memory (`AssemblyState`) on `apple-silicon-m4-pro`, so checking a snap or stability update takes **1 to 25 milliseconds**.
2. **The Builder Job Lane (`0.15 s – 3 s`, Async HTTP + Progress Events):** Used when converting an uploaded 3D mesh into hundreds of sculpted bricks (`realize`), repairing an unstable cantilever (`repair`), or asking an AI co-builder to redesign a castle wall. Results come back as a proposed LDraw update (with visual `+added` / `-removed` highlights) that the user can accept or undo.

---

## 3. Key Technical Requirements

During our code review of both upstream repositories, we identified **seven specific technical requirements** that `AI-LDRAW-MIXER` must get right for the integration to work seamlessly:

### 1. Accurate "Which Way Is Up?" & Brick-Origin Translation
- **The Problem in Plain Terms:** Standard LDraw files (and `LDRAW-CORE-VIEWER`) treat **`-Y` as Up** (negative Y goes toward the sky) and measure a standard `2×4` brick's position from the **center of its top studs**. Internally, `topo_brick` treats **`+Z` as Up**, and measures `213` of its core parts from a **bottom corner stud** while measuring its other `15,872` compiled parts from their **original LDraw point**.
- **The Requirement:** `mixer-bridge` must **always** use `topo_brick`'s official LDraw translators—`AssemblyState.to_ldraw_mpd()` (for output) and `flatten_omr_mpd_to_se3(..., catalog=COMBINED_BRICK_CATALOG)` (for input)—and **never** use `topo_brick`'s internal training exporter (`export_state_to_ldr_text`). Otherwise, bricks will appear sideways and shifted half a stud off-grid in the viewer.

### 2. Persistent Brick IDs ("Remembering Which Brick Is Which")
- **The Problem in Plain Terms:** Every time `LDRAW-CORE-VIEWER` re-reads LDraw text, it throws away all existing brick IDs and invents brand-new random IDs. If IDs change on every edit, the app forgets which bricks the user "locked," loses selection, and cannot map `topo_brick`'s stress scores onto the right 3D meshes.
- **The Requirement:** `AI-LDRAW-MIXER` must maintain a **stable ID sidecar map** (matching Type-1 line fingerprints and optional `0 !MIXER ID <uuid>` comment tags in LDraw files) so every brick keeps a consistent identity across the 3D scene, the Monaco text editor, undo/redo history, and `topo_brick`'s `instance_id`.

### 3. Full LDraw Color Palette & Multi-Part (`.mpd`) Handling
- **The Problem in Plain Terms:** `LDRAW-CORE-VIEWER`'s `ColorManager` only knows 27 basic color numbers and paints newer LEGO colors gray or purple—even though `topo_brick`'s perceptual color matcher outputs 32 official LDraw colors (like Dark Tan `28` or Reddish Brown `70`). Also, `LDRAW-CORE-VIEWER`'s parser ignores `.mpd` submodel blocks (`0 FILE`) and `0 STEP` markers, and has a small bug when changing a piece's color in place.
- **The Requirement:** `mixer-studio` must parse colors directly from `LDConfig.ldr` for accurate color rendering, replace piece containers cleanly on color edits, and flatten/manage `.mpd` submodels and `0 STEP` build steps in the Mixer state layer before passing flat world-space Type-1 pieces to `LDRAW-CORE-VIEWER`.

### 4. Rigid Brick Discipline (No Stretched Plastic)
- **The Problem in Plain Terms:** `LDRAW-CORE-VIEWER` includes a `Scale` gizmo (`2x`, `0.5x`) and free-floating drag handles. Real plastic bricks cannot stretch to `2x` size, and `topo_brick` rightly rejects stretched rotation matrices or bricks floating `0.37` units between studs.
- **The Requirement:** In physics-assisted build modes, `mixer-studio` will hide arbitrary scaling, offer optional LDU grid/port snapping on gizmo drags, and provide a one-click **"Snap Loose Bricks to Nearest Valid Ports"** helper when importing hand-edited scenes.

### 5. Non-Blocking Worker Execution on `apple-silicon-m4-pro`
- **The Problem in Plain Terms:** `topo_brick`'s benchmark scripts lock Python to a single CPU thread for reproducible scientific timing. Doing that inside a live web server would freeze mouse-hover snapping while a large mesh is being sculpted.
- **The Requirement:** `mixer-bridge` will instantiate `TopoBrickKernel` directly (without running benchmark thread-pinners on the main web loop) and run heavy `realize()` / `repair()` / AI tasks in a separate worker pool on `apple-silicon-m4-pro`'s 14-core M4 Pro CPU.

### 6. Commercial vs. ShareAlike Catalog Switch
- **The Problem in Plain Terms:** Out of `topo_brick`'s `16,085` parts, `15,154` use connector snap points adapted from a ShareAlike library (`CC-BY-SA-4.0`), while `1,131` core and geometric parts are pure `MIT` / `CC-BY-4.0`.
- **The Requirement:** Expose a simple **"License Mode"** toggle in the UI (**Full Open Catalog: 16,085 parts** vs. **Commercial-Safe `CC-BY-4.0`: 1,131 parts**), wired directly to `topo_brick`'s `license_filter` parameter.

### 7. Shared Local Assets & Automated Upstream Cleanliness Check
- **The Requirement:** Point both the viewer server and `mixer-bridge` at a single shared `LDRAW_DIR` on `apple-silicon-m4-pro` (reusing the ~478 MB `.dat` library without duplicating gigabytes in Git), and include a CI check verifying `git status` inside `vendor/LDRAW-CORE-VIEWER` and `vendor/topographical-tensors` is 100% clean.

---

## 4. Fundamental Assumptions

To keep the system fast, reliable, and honest, `AI-LDRAW-MIXER` rests on five clear assumptions:

1. **"AI Proposes, Math Disposes" (No Huge Neural Checkpoints Required to Start):**
   - A surprising and powerful fact about `topographical-tensors` is that its default brick sculptor, macro-planner, repair tool, and stability checker use **exact geometry and math optimization (`0` neural network weights)**—which is why they run in milliseconds on CPU with 100% repeatability.
   - We assume AI models (LLMs for chat editing, or Text/Image-to-3D generators for meshes) act as the **creative front-end**, while `topo_brick` acts as the **strict physical compiler** that turns AI ideas into legal, stable brick builds.
2. **Grid-First Building, Continuous Angles Only for Joints:**
   - Standard System and SNOT builds live on the exact integer LDraw grid (`20 LDU` stud spacing, `8 LDU` plate height, `24` right-angle orientations). Non-90° angles are assumed to come from real articulated connectors (hinges, pins, turntables, ball joints) handled by `ContinuousAssemblyState`, rather than bent or illegal "stressed plastic" techniques.
3. **Static Tabletop Gravity, Not Drop Tests or Plastic Wear:**
   - When `topo_brick` certifies a model as "stable," it assumes rigid bricks under steady gravity (either clutched to a baseplate or resting on a flat table with friction). It does **not** simulate dropping the model on the floor, shaking it in transit, or worn-out clutch power on 30-year-old bricks.
   - Real-world pull-apart force calibration (`8/8` CMU lab tests) is proven for **standard stud-and-tube clutches**; Technic pins, clips, axles, and hinges are verified for geometric fit and force balance rather than physical breaking load.
4. **Straight-Line Part Insertion:**
   - Buildability checks assume each brick slides into place along one straight direction (`±X, ±Y, ±Z`, or the pin/stud axis). Rare builds that require twisting and threading a subassembly diagonally around an obstacle may be conservatively flagged as blocked.
5. **Single-User Homelab Workstation First:**
   - V1 assumes a trusted local/Tailscale studio environment hosted on `apple-silicon-m4-pro` (Apple M4 Pro, 64 GB RAM, local APFS storage), accessed from the MacBook Air or local browsers, before worrying about multi-tenant public cloud hosting.

---

## 5. Key Implications

These design choices and assumptions carry four important implications for how we build and use `AI-LDRAW-MIXER`:

### 1. Immediate Speed Without GPU Bottlenecks—Leaving Headroom for Local AI
Because `topo_brick`'s core realization, snapping, and physics solvers take `< 1 GB` of RAM and `50–400 ms` on a single CPU core, `apple-silicon-m4-pro`'s **64 GB of unified memory and 20-core M4 Pro GPU remain almost completely free** (`~60 GB` available) to host local LLMs (e.g., constrained `BrickGPT` / Llama / Qwen code agents) or local Image-to-3D mesh generators right alongside the brick studio.

### 2. Users Will Occasionally Hit "Physically Impossible"—So UX Matters
Unlike normal 3D editors that let you cheat physics, `topo_brick`'s `repair()` and `constrain()` functions will refuse to approve an edit if locked bricks collide or an overhang mathematically *cannot* balance without tipping (`PROVEN_INFEASIBLE`).
- **Implication:** We must design friendly, visual error explanations (highlighting the tipping edge in orange or offering *"Switch from Free-Standing Table to Clutched Baseplate?"* / *"Allow temporary scaffolding?"*) so strict physics feels like a helpful coach rather than a frustrating roadblock.

### 3. Every Generated Build Automatically Has Real Building Instructions
Because `topo_brick` does not just place bricks in space—it proves a step-by-step `ExecutionTrace` where every intermediate stage stands up on its own—`AI-LDRAW-MIXER` gets **buildable instruction steps (`0 STEP`) for free** on every generated or repaired model, ready to export to BrickLink Studio, LDCad, or physical brick assembly.

### 4. Zero Lock-In & Painless Upstream Upgrades
Because standard `.ldr`/`.mpd` files remain the ground-truth output and neither upstream repo is forked:
- Any creation made in `AI-LDRAW-MIXER` opens cleanly in plain `LDRAW-CORE-VIEWER` or any third-party LDraw tool.
- Whenever `LDRAW-CORE-VIEWER` improves its renderer or `topographical-tensors` adds new catalog or physics gates, `AI-LDRAW-MIXER` upgrades simply by bumping the submodule commit pointer and running automated bridge tests.
