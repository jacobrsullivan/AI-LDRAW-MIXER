---
title: Primary use cases
type: product
status: current
created: 2026-11-21
last-verified: 2026-12-17
verified-against: v0.8.1 (a4c1442)
---

# Primary use cases

Who uses `AI-LDRAW-MIXER` and the concrete workflows the studio and CLI are built to deliver. Full scenario narratives live in [five-use-cases.md](../../docs/overview/five-use-cases.md) and [extended-use-cases.md](../../docs/overview/extended-use-cases.md).

## Actors

- **Physical LEGO Kit Owners:** Builders with a finite set or personal collection (e.g., LEGO Classic `10698-1`, Rebrickable CSV, or BrickLink XML) who want buildable custom creations using only parts they own.
- **Digital LDraw MOC Designers:** Creators using the open `16,089`-part LDraw catalog in the 3D Studio to co-design multi-submodel scenes, scrub `0 STEP` instructions, save/reopen `.mpd` or certified `v3.1` `.mixer.zip` bundles, and export BrickLink Wanted lists.
- **Coding & Automation Agents:** Scripts and AI agents invoking `ai-ldraw-mixer build|edit|verify` or the `/api/*` REST/SSE endpoints for batch synthesis and independent verification.

## Use cases

### 1. Finite-Kit Text-to-Brick Studio Build (`Extended-1`)
- **Actor:** Physical LEGO Kit Owner.
- **Goal:** Turn a text prompt (e.g., *"stone castle with a single watchtower and arched gate"*) + a finite part inventory into a certified build with step-by-step instructions.
- **Flow:** Keep the default `My kit · 400 pcs` stock scope in `Build` (or import a custom CSV/XML/JSON parts list via `Inspect`) -> view `< 80 ms` pre-flight scale/deficit preview -> run `Route A` synthesis -> inspect `0 STEP` build guide, X-ray internal `CORE` filler, and 5-bucket inventory ledger -> save `<slug>.mpd`, download verified `<slug>.mixer.zip`, export BrickLink Wanted XML, or choose **Export instructions** for a PDF booklet with numbered steps and a parts list (beta; building from it with real bricks is `UNMEASURED`).
- **Success:** `Verified` build with `0` `(part_id, color_code)` overruns, `<= 0.5 LDU` `.dat` joint seating, passable archway, and complete `0 STEP` assembly sequence.

### 2. Open-Catalog Multi-Submodel Co-Building (`Extended-2`)
- **Actor:** Digital LDraw MOC Designer.
- **Goal:** Synthesize a modular `.mpd` creation across the `16,089`-part catalog (optionally restricted to commercial-safe `CC-BY-4.0` parts) and iteratively refine individual submodels without disturbing sibling structures.
- **Flow:** Select `All parts` (`OPEN_CATALOG`), toggle `ATTRIBUTION_ONLY_CATALOG` in `Settings` if needed -> generate multi-submodel `.mpd` (`airplane`, `castle`, `cog ship`, `swept-wing airliner`) -> select a single submodel in `SubmodelTreePanel`, lock sibling poses, and re-prompt or nudge pieces with Copy-on-Write (`__cow_N.ldr`) isolation and `Undo/Redo`.
- **Success:** Jointly certified multi-submodel `.mpd` where locked submodels maintain bit-exact world poses (`<= 0.05 LDU`) and zero `CC-BY-SA` records appear under `ATTRIBUTION_ONLY_CATALOG`.

### 3. Single-Photo to Colored Brick Relief (`Extended-3`)
- **Actor:** Physical LEGO Kit Owner or MOC Designer.
- **Goal:** Convert a photograph of a single subject into a de-lit, color-matched 2.5D sculptural brick relief within either an owned finite kit or `All parts` (`OPEN_CATALOG`—kept orthogonal to photo attachment).
- **Flow:** Click **+ Add reference** -> **Photo Reference** in `Build` and upload photo (active filename persists across `Build · Settings · Inspect`) -> server stages `upload_id`, peels letterbox mats, extracts `BiRefNet_lite` `coverage_matte` with co-located loop-aperture holes, runs Spherical-Harmonics + Retinex de-lighting, and constructs a domed `Depth-Anything-V2` 2.5D bilateral relief -> `topo_brick` (`v5.4.1`) realizes and chromatics-refines the assembly -> inspect camera-locked Split-View alongside `source_photo_silhouette_iou_2d`, `source_photo_mean_delta_e00`, and oracle-gated kit-palette shortfall notices.
- **Success:** Certified sculptural relief preserving spout/handle overhangs, enclosed handle through-holes, domed belly depth, cohesive support-pillar colors, and `0` inventory overruns.

### 4. Interactive 3D Port-Snapping, Hollowing & Structural Repair (`UC1`-`UC4`)
- **Actor:** Digital LDraw MOC Designer.
- **Goal:** Condition an uploaded 3D mesh (`.stl`/`.obj`/`.glb`) into a ribbed hollow shell (`HollowShellPolicy`), or manually reposition bricks in the 3D viewport with real-time port-snapping and structural auto-repair.
- **Flow:** Drag pieces with `TransformControls` or click `Move`/`Rotate 90°` controls -> `WS /api/session/{scene_id}/live` highlights valid stud/tube port snaps in `< 25 ms` -> `/validate-trial` reverts colliding drops cleanly or `repair` stabilizes weak spans while keeping hero-locked bricks fixed.
- **Success:** `~37%` interior brick volume savings on hollowed shells with table-friction static stability preserved.

### 5. Transactional Imported `.mpd` Edit & Portable `.mixer.zip` Verification (`UC5`)
- **Actor:** Coding/Automation Agent or Designer.
- **Goal:** Apply a localized prompt edit to an imported `.mpd` file or reopen a shared `.mixer.zip` bundle and independently verify every cryptographic and static-equilibrium obligation.
- **Flow:** Run `ai-ldraw-mixer edit --mpd in.mpd --prompt ... -o out.mpd` followed by `ai-ldraw-mixer verify out.mpd` (or open `<stem>.mixer.zip` / loose companion files via `Open model…` in Studio `DocumentBar`).
- **Success:** Full certificate + `execution_operations` trace + delta-trace + ledger replay succeeds in an isolated verifier without trusting client metadata.

## Non-goals

- **Functional Moving `Technic` Mechanisms (`FUNCTIONAL_MOTION`):** Motorised gearboxes, linkages, and dynamic swept-path actuation are rejected fail-closed (`UNSUPPORTED_CAPABILITY`) with explicit static-pose guidance.
- **Multi-Object `HYBRID_COMPOSITE` Scene Layout:** Unconstrained multi-subject diorama layout is deferred outside Tier V1.
- **Photorealistic Ray-Traced Studio Rendering:** The viewport prioritizes responsive interactive CAD inspection, X-ray filler cutaways, and structural overlays over offline path tracing.
