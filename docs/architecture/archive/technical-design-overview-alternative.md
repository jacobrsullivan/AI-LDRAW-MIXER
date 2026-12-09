# Technical Design Overview (Alternative): Integrated Open-Source Architecture

This document explores how **`AI-LDRAW-MIXER`** should be designed if we **remove the "Extend Without Forking" constraint** and build a **deeply integrated, standalone open-source application**—while still leaving your original `LDRAW-CORE-VIEWER` and `topographical-tensors` repositories untouched on GitHub as separate projects.

---

## 1. The Core Shift (In Simple Terms)

In the first design ([`technical-design-overview.md`](technical-design-overview.md)), we treated `LDRAW-CORE-VIEWER` and `topographical-tensors` like two sealed appliances—building an external "translator box" around them so we wouldn't touch a single line of their code. That protects upstream purity, but forces us to run two servers, maintain fragile ID-matching tables, ship unrelated chess code (`topo_chess`), and send every mouse-hover brick snap over a network socket.

**If we remove "Extend Without Forking" and aim for a great open-source product, everything gets simpler, faster, and cleaner:**

- Because you own the **MIT copyright** on both upstream projects, we bring `LDRAW-CORE-VIEWER`'s frontend code and **only the `topo_brick` brick-building engine** (leaving `topo_chess` behind) directly into `AI-LDRAW-MIXER` as one unified codebase.
- Instead of working *around* viewer quirks from the outside, we fix them directly at the root in a few dozen lines of code.
- We teach the browser itself how brick ports and bounding boxes snap together (for **instant, zero-lag 60 FPS dragging**), while a **single local Python server** serves the web app, the `.dat` brick geometry files, the heavy 3D physics/sculpting math, and optional AI models—all launched by **one terminal command**.

---

## 2. Side-by-Side: Wrapper Design vs. Integrated Open-Source Design

| Dimension | Original Design (No Forking / Submodules) | Alternative Design (Integrated Open-Source) |
| :--- | :--- | :--- |
| **Codebase Layout** | Wrapper shell around two read-only `vendor/` Git submodules | Unified monorepo (`frontend/` + `backend/topo_brick/` + `catalog/`) |
| **Servers Needed to Run** | **2 processes** (Node Express `server.cjs` + Python FastAPI bridge) | **1 process** (Single Python FastAPI app serves UI, `.dat` parts & kernel) |
| **3D Drag & Port Snapping** | WebSocket round-trip to Python (`~10–30 ms` latency) | **0 ms, 60 FPS in-browser snapping** using a lightweight client port index |
| **Brick IDs, `.mpd` & Undo** | External "sidecar" maps working around UUID churn on re-parse | **Native** stable IDs, `.mpd` submodels, `0 STEP` & `Cmd+Z` undo in core store |
| **Viewer Bugs (Colors / Scale)** | Patched externally via wrapper overrides | **Fixed directly** (`LDConfig.ldr` parser, clean color swap, no `2x` brick stretch) |
| **Python Install Size** | Pulls `torch`, `transformers`, and `python-chess` (`~2.5+ GB`) | **Core install `~80 MB`** (`NumPy`/`SciPy`/`HiGHS` only); PyTorch/AI is an optional `[ai]` extra |
| **End-User Setup UX** | Multi-step developer setup (`npm` + `venv` + env vars) | **One command:** `uvx ai-ldraw-mixer` / `pipx run ai-ldraw-mixer` / `docker run` |
| **Maintenance Trade-Off** | Easy `git submodule` pulls, high glue-code maintenance | Zero glue-code hacks; changes between `AI-LDRAW-MIXER` and upstreams are cherry-picked |

---

## 3. High-Level Integrated System Design

### 3.1 Clean Monorepo Structure (Chess-Free, Brick-Focused)

```text
AI-LDRAW-MIXER/
├── LICENSE                         # MIT License (all source code)
├── DATA_LICENSE.md                 # Clear CC-BY-4.0 vs. CC-BY-SA-4.0 catalog terms
├── THIRD_PARTY_NOTICES.md          # LDraw, LDCad Shadow, CMU StableLego notices
├── pyproject.toml                  # Single installable package (`ai-ldraw-mixer`)
├── catalog/                        # Shared source of truth for parts, colors & ports
│   ├── compiled_ldraw_catalog.json.gz
│   ├── compiled_coacd_hulls.npz
│   ├── compiled_mold_retrieval_index.npz
│   └── browser_port_pack.bin.gz    # Compact port + box summary for 60 FPS browser snapping
├── frontend/                       # Evolved directly from LDRAW-CORE-VIEWER (React + Three.js)
│   └── src/
│       ├── ldraw/                  # Upgraded parser/serializer (stable IDs, MPD, 0 STEP, LDConfig)
│       ├── three/                  # Native port-snap gizmos, ghost bricks, stress shader overlays
│       ├── state/                  # Unified Zustand store with Undo/Redo, locks & build steps
│       └── panels/                 # Part browser, Mesh sculptor, X-Ray inspector, AI Co-Builder
└── backend/                        # Single Python server + extracted topo_brick engine
    └── ai_ldraw_mixer/
        ├── cli.py                  # `ai-ldraw-mixer` CLI + first-run LDraw library downloader
        ├── server.py               # FastAPI serving built frontend, /ldraw/*.dat, REST & WebSocket
        ├── topo_brick/             # Focused brick kernel (realize, constrain, repair, certify)
        └── ai_providers/           # Pluggable Ollama / MLX / HuggingFace / Cloud API adapters
```

### 3.2 "Fast Reflexes in the Browser, Deep Physics in Python"

By integrating both codebases, we split the work cleanly between the browser and Python based on what each does best:

```mermaid
flowchart TB
    subgraph Browser["Browser Studio (TypeScript + Three.js + Monaco)"]
        Store["Unified Scene Store (Zustand)\n• Stable Brick IDs & Undo/Redo\n• Locked Hero Set & 0 STEP Timeline\n• Synchronized Monaco LDraw Text"]
        Snap["60 FPS Client-Side Reflexes (0 ms)\n• Magnetic Stud / Pin / Clip / SNOT Snapping\n• Integer LDU Grid & 24-Pose Rotation Lock\n• Instant Box Overlap Preview"]
        View["Three.js Viewport\n• Official LDConfig Colors\n• Ghost Bricks & Stress Heatmaps\n• Visual Diffs (+Added / -Removed)"]
        Store <--> Snap <--> View
    end

    subgraph Python["Single Local Backend (`ai-ldraw-mixer` Python Server)"]
        Assets["LDraw .dat File Server\n& First-Run Cache Manager\n(~/.cache/ai-ldraw-mixer/ldraw)"]
        Kernel["Integrated topo_brick Engine\n(NumPy + SciPy + HiGHS — No GPU Required)\n• certify(): 6-DoF Gravity & Tipping LP (<25 ms)\n• realize(): 16,085-Part Mesh Sculpting (50–400 ms)\n• repair(): Hero-Locked Structural Surgery"]
        AI["Optional AI Layer (`[ai]` Extra or Local/Cloud API)\n• Local Ollama / Apple MLX / HuggingFace\n• BrickGrammarLogitsProcessor (100% Legal Tokens)\n• Text/Image-to-3D Mesh Hooks"]
    end

    View -->|"Loads .dat Geometry"| Assets
    Store <-->|"Auto-Certify on Drop (<25 ms)\nSculpt / Repair / Remix Jobs"| Kernel
    Store <-->|"Natural-Language Build Requests"| AI
    AI <-->|"Hard Physical Guardrails"| Kernel
```

1. **While dragging a brick (Browser, `0 ms`):** The browser already has a compact summary of part bounding boxes and connector ports (`browser_port_pack`). As you move your mouse, the brick magnetically snaps onto valid studs, pinholes, clips, or SNOT brackets at 60 FPS with zero network calls.
2. **The moment you let go of the mouse (Python, `< 25 ms`):** The backend runs `topo_brick`'s exact `2 LDU` socket-cavity check and `HiGHS` 6-DoF static equilibrium solver in the background, updating the joint-stress heatmap and stability badge almost instantly.
3. **When sculpting a 3D mesh, auto-repairing, or prompting AI (Python, `0.15–3 s`):** Background worker threads run `realize()`, `repair()`, or constrained LLM generation and return a clean transaction you can preview, accept, or `Cmd+Z` undo.

---

## 4. Key Technical Requirements (Integrated & Open-Source)

### 1. Decouple `topo_brick`'s Core Kernel from PyTorch (`~80 MB` Base Install)
- **Why It Matters for Open-Source:** In `topographical-tensors`, `pyproject.toml` requires `torch>=2.4.0`, `transformers`, and `chess` for every install (`~2.5+ GB`), even though `topo_brick`'s default production solvers (`realize`, `constrain`, `repair`, `certify`, `Top-K` mold retrieval, and `HiGHS` LPs) use **zero neural network weights**!
- **Requirement:** Make `numpy`, `scipy`, `highspy`, and `fastapi`/`uvicorn` the **only** core Python dependencies (`pip install ai-ldraw-mixer`), and move `torch` + `transformers` (`SparsePortIPAEncoder`, `D3PM`, `BrickGrammarLogitsProcessor`) into an optional `pip install "ai-ldraw-mixer[ai]"` extra. Every user gets a lightning-fast install, and power users opt into local neural models when needed.

### 2. Upgrade the Core LDraw Data Model at the Source
- **Requirement:** Refactor `LDRAW-CORE-VIEWER`'s `src/ldraw/` and `src/state/` directly to support:
  - **Stable Piece IDs:** Optional `0 !MIXER ID <short-id>` comments (or deterministic line diffing) so editing text in Monaco never destroys 3D selection, locked bricks, or undo history.
  - **First-Class `.mpd` & `0 STEP` Support:** Parse and preserve Multi-Part Document submodels (`0 FILE` / `0 NOFILE`) and instruction steps (`0 STEP`) natively instead of stripping them.
  - **Full `LDConfig.ldr` Color Engine:** Parse official RGB, edge complement, and alpha values directly from `LDConfig.ldr` so all 32+ `CIEDE2000` colors from `topo_brick` match Three.js rendering identically, and fix `PieceManager.updatePiece()`'s inverted-mesh color bug directly.
  - **Command-Stack Undo/Redo & Delete:** Add proper `undo()`, `redo()`, `addPieces()`, `removePieces()`, and `toggleLock()` actions to `useModelStore.ts`, and replace the `Scale` (`2x`/`0.5x`) gizmo with a **Snap Toggle** (Free Move vs. LDU Grid vs. Port Snap).

### 3. Standardize on Official `-Y`-Up LDraw Across All Boundaries
- **Requirement:** Retire `ldraw_decomposer.py`'s internal `+Z`-up text exporter from application code. Standardize the entire codebase on **official `-Y`-up LDraw Type-1 poses** at the API boundary, with `topo_brick`'s `_ldraw_pose_to_topo_brick_se3` and `_topo_brick_se3_to_ldraw_line` (covering both the `213` bottom-stud `TIER_A` parts and the `15,872` native-origin compiled parts) acting as the single tested internal bridge—and export the exact same transformed port coordinates into `browser_port_pack` so browser snapping and Python physics agree to `< 10⁻⁴ LDU`.

### 4. Resilient First-Run LDraw Parts Library Bootstrapper (`~478 MB`)
- **Why It Matters for Open-Source:** Shipping 478 MB of `.dat` meshes inside Git or PyPI wheels is impractical, and `LDRAW-CORE-VIEWER`'s old `npm postinstall` `git clone` silently left users with a broken viewer if Git wasn't configured.
- **Requirement:** Build a clean asset manager into the single Python server:
  1. Auto-detect existing LDraw installations on the user's machine (`--ldraw-dir`, `LDRAW_DIR`, BrickLink Studio, LDCad, LeoCAD, or `$LDRAW_DIR` on `apple-silicon-m4-pro`).
  2. If none is found, show a friendly one-click **"Download Official LDraw Parts Library (~180 MB zip)"** progress bar in the browser UI (or `ai-ldraw-mixer setup` CLI), downloading and caching the official `complete.zip` from `ldraw.org` (or mirror) into `~/.cache/ai-ldraw-mixer/ldraw/`.

### 5. "Bring Your Own AI" Provider Architecture
- **Requirement:** Open-source users should never hit a mandatory paywall or hardcoded cloud key. Define a clean `AIProvider` interface supporting:
  - **Zero-Key Offline Mode:** Full mesh-to-brick sculpting, port snapping, X-ray physics, and structural auto-repair with no LLM needed.
  - **Local Open-Weights Mode:** Connect to local **Ollama**, **Apple MLX** (ideal on `apple-silicon-m4-pro`'s 64 GB M4 Pro), or local **HuggingFace Transformers** wrapped with `BrickGrammarLogitsProcessor` for token-level physics masking.
  - **Cloud API Mode (BYOK):** Optional user-configured keys for Gemini, Anthropic, or OpenAI driving structured `realize` / `repair` / `constrain` tool calls.

### 6. Crystal-Clear Open-Source Licensing & Trademark Hygiene
- **Requirement:** Because `AI-LDRAW-MIXER` will be distributed publicly:
  - License all first-party TypeScript and Python source code under **MIT**.
  - Exclude any GPL benchmarking harnesses (no references or wrappers for `hbmartin/legolization`).
  - Keep bundled data files in `catalog/` under an explicit `DATA_LICENSE.md` + `THIRD_PARTY_NOTICES.md`: clearly separating **`MIT` / `CC-BY-4.0` assets** (`TIER_A`, `TIER_C`, `compiled_coacd_hulls.npz`) from **`CC-BY-SA-4.0` ShareAlike connector adaptations** (`TIER_B` LDCad Shadow connectors in `compiled_ldraw_catalog.json.gz`), and keeping the UI's **"Commercial-Safe (`CC-BY-4.0` Only)"** filter prominent for studio/commercial users.
  - Display standard **LEGO®** and **LDraw™** non-affiliation trademark notices in `README.md` and the app's About modal.

---

## 5. Fundamental Assumptions

1. **Standalone Product Identity:** `LDRAW-CORE-VIEWER` and `topographical-tensors` stay untouched on GitHub as your lightweight viewer and research paper companion, respectively, while `AI-LDRAW-MIXER` becomes its own self-contained product with its own release cycle, test suite, and community contributors.
2. **Everyday Hardware Baseline:** Most open-source users will install `AI-LDRAW-MIXER` on ordinary MacBooks, Windows laptops, or Linux desktops without datacenter GPUs. Therefore, CPU-native `HiGHS` + `NumPy` + WebGL 2.0 is the guaranteed fast path everywhere, while `apple-silicon-m4-pro` (Apple M4 Pro, 64 GB RAM) serves as both our primary development workstation and our reference host for heavy local AI models.
3. **Standard `.ldr` / `.mpd` Compatibility Preserved:** Even though `AI-LDRAW-MIXER` uses custom `0 !MIXER` comment tags for stable IDs and locked pieces, LDraw treats `0 !...` lines as harmless comments—meaning every file saved by `AI-LDRAW-MIXER` still opens 100% cleanly in BrickLink Studio, LDCad, LeoCAD, Blender LDraw importers, and the original `LDRAW-CORE-VIEWER`.
4. **Honest Physics Scope:** Static equilibrium (`Clutched Baseplate` or `Tabletop Friction`) and straight-line part insertion corridors remain the mechanical contract—catching floating parts, collisions, weak seams, and tipping overhangs reliably without claiming to simulate plastic wear, drop impacts, or flexible hoses/strings.

---

## 6. Key Implications

### 1. It Will Feel Like a Native Brick Studio, Not Two Bolted-Together Tools
Removing the no-fork barrier eliminates the most noticeable seams: bricks snap smoothly at 60 FPS with zero server lag, `Cmd+Z` undoes an AI edit or auto-repair just like a manual move, colors match accurately across sculpted meshes and the 3D canvas, and `.mpd` files with build steps work out of the box.

### 2. Dramatically Easier Community Onboarding & Contribution
In open source, adoption drops sharply with every extra install step. Shrinking the architecture down to **one `pip`/`uvx` command (or one Docker container)** with an `~80 MB` core footprint and an automatic LDraw parts downloader means a newcomer can go from `git clone` (or `uvx ai-ldraw-mixer`) to sculpting a 3D mesh into certified bricks in under two minutes.

### 3. Clean Licensing Confidence for Both Hobbyists and Studios
In open source, mixing `MIT` code with `CC-BY-SA-4.0` data files in the same repository is completely standard **provided they remain distinct data files with clear attribution** (so ShareAlike applies only to modifications of that connector catalog file, not to the MIT source code or user-created `.ldr` models—especially when users enable the `CC-BY-4.0` commercial-safe filter). Setting this boundary cleanly on Day 1 avoids painful relicensing later.

### 4. You Trade Automatic Upstream Pulls for Zero Glue-Code Tax
The one real cost of integrating is that if you later improve a solver in `topographical-tensors` or tweak a shader in `LDRAW-CORE-VIEWER`, it will not flow in automatically via `git submodule update`. In practice, keeping `backend/ai_ldraw_mixer/topo_brick/` cleanly structured mirrors `src/topo_brick/` closely enough that porting improvements in either direction remains a simple file copy or `git format-patch`—a small price to pay for eliminating ~60% of the wrapper plumbing.
