# Engineering Assessment: `LDRAW-CORE-VIEWER`

**Upstream Repository:** `jacobrsullivan/LDRAW-CORE-VIEWER` (`v1.0.4`, Public, MIT License)  
**Role in `AI-LDRAW-MIXER`:** Interactive browser-based 3D WebGL viewport, gizmo manipulation layer, and live Monaco LDraw code editor (consumed unmodified).

---

## 1. Executive Summary

`LDRAW-CORE-VIEWER` is a clean, modular TypeScript + React + Three.js web application (~3,800 LOC across `src/` plus 21 Vitest test suites) for viewing, inspecting, and editing LDraw `.ldr` models in the browser. It pairs a 60/40 split-pane Three.js WebGL viewport (`Canvas3D.tsx`) and a Monaco code editor (`LDrawEditor.tsx`) around a single Zustand state store (`useModelStore.ts`), backed by an Express static/parts server (`server.cjs`) and Vite dev middleware that resolve `.dat` part files dynamically from an external ~478 MB LDraw parts library.

As a foundation for `AI-LDRAW-MIXER`, its **greatest strengths** are its decoupled Three.js manager classes, mathematically sound LDraw-to-Three.js coordinate reflection (`LDrawTransforms.ts`), promise-cached part geometry loader (`PartGeometryLoader.ts`), and unified group-transform gizmo architecture. Its **primary limitations** are that it operates purely as an unconstrained geometric scene editor: it parses only flat Type-1 lines (no `.mpd` submodels or `0 STEP` timelines), regenerates piece UUIDs on every text parse, lacks direct piece add/delete/undo store actions, and has zero awareness of connector ports, integer LDU lattices, part collisions, or gravity stability.

---

## 2. Technology Stack & Runtime Architecture

| Layer | Implementation in `LDRAW-CORE-VIEWER` | Notes for `AI-LDRAW-MIXER` |
| :--- | :--- | :--- |
| **UI & Split Layout** | React `17.0.2`, TypeScript `~5.7.2`, `ResizablePaneContainer.tsx`, `AppHeader.tsx` | Lightweight React tree; note React 17 (`react-dom` legacy root) if wrapping in a newer host shell. |
| **3D Engine** | Three.js `^0.179.1` (`LDrawLoader`, `OrbitControls`, `TransformControls`, `LDrawConditionalLineMaterial`) | Requires Three.js `r175+` where `LDrawLoader` populates `material.userData.code` for color inheritance. |
| **Code Editor** | `@monaco-editor/react` `^4.7.0` with custom Monarch `ldraw` tokenizer | Highlights selected piece lines via `deltaDecorations`; debounces text-to-3D re-parses by `2,000 ms`. |
| **State Management** | Zustand `^4.4.1` (`src/state/useModelStore.ts`) | Clean immutable store with granular selector hooks (`useModel`, `usePieces`, `useSelection`, `useActions`). |
| **Parts & Scene Server** | Express `^5.1.0` (`server.cjs`) in prod; custom Vite middlewares (`vite.config.ts`) in dev | Serves `/api/parts/ldconfig`, `/api/parts/*`, `/ldraw/*`, `/api/scenes`, and `POST /api/save` from `LDRAW_DIR`. |
| **Testing** | Vitest `^3.1.1` + `happy-dom` (`21` test files across Phases 2–5) | Strong unit/integration coverage across transforms, selection groups, parser/serializer, and reconciliation. |

---

## 3. Core Subsystem Analysis

### 3.1 LDraw Data Model, Parser & Serializer (`src/ldraw/`)
- **Data Structures (`LDrawDataModels.ts`):**
  - `LDrawPiece`: `{ id: string, partId: string, position: THREE.Vector3, rotationMatrix: RotationMatrix (9-tuple), colorCode: number, specialBoxes?: [...] }`. Notice `specialBoxes` (`"Collision" | "Boundary" | "Stud" | "Receiver"`) is already typed in the interface as an unused hook for future snapping/collision features.
  - `LDrawModel`: `{ pieces: LDrawPiece[], name?, author?, description?, submodels?: LDrawModel[] }`.
- **Parser (`LDrawParser.ts`):**
  - Splits text line-by-line, extracts `Name:`, `Author:`, and `Description:` from Type-0 lines, and parses 15-token Type-1 lines (`1 <color> <x> <y> <z> <a..i> <partId>`), assigning a fresh `uuidv4()` to every piece.
- **Serializer (`LDrawSerializer.ts`):**
  - Formats coordinates and rotation entries to 5 decimal places (stripping trailing zeros) and optionally returns `pieceLineMapping: Array<{ pieceId, lineNumber }>` so Monaco can highlight lines matching the 3D selection.

### 3.2 Coordinate Math & 3D Rendering Pipeline (`src/three/`)
- **Exact Strategy-2 Change of Basis (`LDrawTransforms.ts`):**
  - LDraw is right-handed with **`-Y` up** and row-major $3\times 3$ matrices; Three.js is right-handed with **`+Y` up** and column-major $4\times 4$ matrices.
  - `LDrawTransforms.ts` applies the reflection $S = \text{diag}(1, -1, 1)$ ($S = S^{-1}$) consistently across both positions and $3\times 3$ transform matrices:
    - $\mathbf{v}_{\text{Three}} = S\,\mathbf{v}_{\text{LDraw}} = (x, -y, z)$
    - $M_{\text{Three}} = S\,M_{\text{LDraw}}\,S^{-1}$ (negating elements `[1], [3], [5], [7]` of the row-major 9-tuple).
  - Simultaneously, `PieceManager.addPiece()` applies `partGroup.scale.set(1, -1, 1)` to each loaded `LDrawLoader` geometry group so mesh vertices match the reflected basis.
- **Part Loading & Color Inheritance (`PartGeometryLoader.ts`, `LDrawLoaderModule.ts`, `PartsFileManager.ts`):**
  - Initializes Three.js `LDrawLoader` against `/api/parts/ldconfig`, validates part existence via `/api/parts/<partId>`, caches `Promise<GeometryData>` case-insensitively, and clones colored instances (`createColoredPartInstance`) implementing LDraw color `16` (main color inheritance) and color `24` (edge complement color inheritance).
- **Scene Reconciliation (`reconcileScene.ts`, `SceneManager.ts`, `PieceManager.ts`):**
  - Diffs `newModel.pieces` against `sceneManager.getPieces()` by `piece.id`, removing deleted IDs, adding unseen IDs asynchronously in parallel, and updating existing pieces only when `positionsEqual` ($\epsilon = 10^{-3}$ LDU), `transformsEqual` ($\epsilon = 10^{-4}$), `colorCode`, or `partId` change.

### 3.3 Selection, Group Transforms & Bidirectional Sync
- **Unified Group Gizmos (`SelectionGroupManager.ts`, `TransformControlsManager.ts`, `InputEventHandler.ts`):**
  - Every non-empty selection (`1` or $N$ pieces) creates a temporary `THREE.Group` at the selection bounding-box centroid, reparents selected `PieceContainer` objects via `group.attach(obj)` (preserving world transforms), attaches Three.js `TransformControls` (`Move`, `Rotate`, `Scale`, plus `90°` X/Y/Z step buttons), and on `mouseUp` detaches children back to `modelGroup`, cleans near-zero matrix noise (`1e-9`), and commits batch `updatePieceTransforms` to Zustand.

---

## 4. Code-Level Findings, Divergences from Docs & Integration Gaps

Direct inspection of the source code surfaced several important discrepancies (including places where `docs/Architecture.md` describes planned rather than actual code) that `AI-LDRAW-MIXER` must account for externally:

1. **No MPD Submodel or `0 STEP` Support in `LDrawParser.ts`:**
   - Although `docs/MPD.MD` documents Multi-Part Documents and `LDrawModel` declares `submodels?`, `parseLDraw()` ignores `0 FILE` / `0 NOFILE` boundaries and `0 STEP` commands. Loading a hierarchical `.mpd` dumps all submodel Type-1 lines flatly at the origin without applying parent submodel transforms, and re-serializing strips all comments, `0 STEP` markers, and unknown meta-commands.
2. **Fresh UUIDs on Every Parse Break Incremental Diffing & Selection:**
   - Contrary to `docs/Architecture.md` (*"The serializer includes IDs as comments for round-trip stability"*), `LDrawSerializer.ts` emits no ID comments and `LDrawParser.ts` calls `uuidv4()` unconditionally on every parse. Whenever `loadModel(ldrawText)` runs (e.g., after a 2-second Monaco edit or external backend update), all piece IDs churn, selection resets, and `reconcileScene()` destroys and recreates every Three.js `PieceContainer` (mitigated only by `PartGeometryLoader`'s geometry cache).
3. **Store Actions Are Minimal (`useModelStore.ts`) & Delete/Undo Are Unimplemented:**
   - Actual `AppActions` only mutate the model via `loadModel(ldrawText)` and `updatePieceTransforms(updates)`. `addPiece` and `deletePiece` (listed in `Architecture.md`) do not exist in `useModelStore.ts`, `Delete`/`Backspace` in `InputEventHandler.ts` (`L238–L242`) logs `"not implemented"`, and there is no undo/redo history stack.
4. **Hardcoded 27-Color Map & In-Place Color Update Bug:**
   - `ColorManager.ts` hardcodes only color codes `0..26` (plus `32..47` translucent offsets) and maps unknown codes (such as LDraw System colors `28, 70, 71, 72, 85, 191, 320` emitted by `topo_brick`'s 32-color `CIEDE2000` palette) to flat gray `0x7F7F7F` or purple `0x8a00a8`, instead of reading RGB/alpha definitions from `LDConfig.ldr`.
   - Furthermore, `PieceManager.updatePiece()` (`L286–L329`) replaces a recolored piece with a bare `partGroup` instead of a `pieceContainer`, omitting `partGroup.scale.set(1, -1, 1)` and `userData = { type: 'piece', pieceId }` (which inverts the mesh and breaks raycast selection).
   - Minor cleanup mismatch: `Canvas3D.tsx` (`L96`) checks `child.userData.isLDrawPiece` when clearing an empty model, whereas `PieceManager` sets `child.userData.type === 'piece'`.
5. **Continuous Floating-Point Gizmos & Arbitrary Scaling:**
   - `TransformControls` moves and rotates pieces continuously without LDU grid or port snapping, and exposes `Scale` (`2x`, `0.5x`) which embeds non-unit scale factors into the $3\times 3$ LDraw matrix—producing scaled matrices outside $SO(3)$ that `topo_brick` intentionally rejects.
6. **Packaging Structure (`package.json`):**
   - `LDRAW-CORE-VIEWER` is packaged as a standalone CLI/Express app (`"main": "server.cjs"`, `"bin": "ldraw-core-viewer"`) with `react`, `three`, `zustand`, and `@monaco-editor/react` declared under `devDependencies` rather than library `peerDependencies`/`exports`. Therefore, `AI-LDRAW-MIXER` should consume `LDRAW-CORE-VIEWER` via a **pinned Git submodule + Vite source alias** (reusing its TypeScript modules `SceneManager`, `PartGeometryLoader`, `LDrawTransforms`, `reconcileScene`, etc. directly) rather than importing its compiled `dist/` bundle.

---

## 5. Extension Seams for `AI-LDRAW-MIXER` (Zero Upstream Edits Required)

Despite the gaps above, `LDRAW-CORE-VIEWER`'s internal class boundaries make non-invasive extension straightforward:

- **Direct Three.js Scene Injection (`SceneManager.scene` & `modelGroup`):** `SceneManager` exposes `scene`, `camera`, `renderer`, `getModelGroup()`, `getPieceManager()`, and typed `SceneEvents`. `AI-LDRAW-MIXER` can mount sibling `THREE.Group` overlay layers (for active port dots, ghost candidate previews, collision boxes, and contact-stress heatmaps) directly inside the same Three.js scene without touching `SceneManager.ts`.
- **Reusable Transform & Loader Primitives:** `LDrawTransforms.ts` (`createLDrawToThreeJsMatrix`, `extractLDrawTransform`) and `PartGeometryLoader.ts` can be imported directly by `AI-LDRAW-MIXER`'s ghost-preview and step-playback renderers so preview bricks share the exact geometry cache and coordinate math as placed pieces.
- **Shared Local LDraw Library (`LDRAW_DIR`):** Both `LDRAW-CORE-VIEWER`'s parts API (`/api/parts/*`, `/ldraw/*`) and `AI-LDRAW-MIXER` can point via environment variable to a single shared LDraw parts installation on `apple-silicon-m4-pro` (e.g., `~/Developer/remixthebricksMAX/ML-LDRAW-VIEWER/ldraw`), avoiding duplicate 478 MB downloads.
