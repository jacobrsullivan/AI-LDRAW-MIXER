---
title: UX overview
type: product
status: current
created: 2026-11-21
last-verified: 2026-12-11
verified-against: v0.8.1 (a4c1442)
---

# UX overview

Users and agents interact with `AI-LDRAW-MIXER` (`v0.8.1`) across three synchronized surfaces designed around an uncluttered `Build`-first workspace, orthogonal stock/reference controls, unified `IntentInterpretation` disclosures, `documentEpoch`-isolated saving, complete `v3.1` `.mixer.zip` & loose-companion round-trips, progressive `onAfterRender` 3D framing, and explicit 4-clock recovery paths.

## Surfaces

- **Browser 3D Virtual Brick Studio (`http://127.0.0.1:8765`, `frontend/src/StudioApp.tsx`):**
  - **Persistent Document Bar (`DocumentBar.tsx`):** Native `<label htmlFor>` `Open model…` (`.ldr`, `.mpd`, `.mixer.zip`, or loose `.mpd` + `.cert.json` + `.sidecar.json` + `.bundle.json` companions; atomic pre-commit parse validation leaves active document bytes and handles untouched on malformed files) + built-in starter examples, `<slug>.mpd` filename + `*` dirty indicator (`mutationSeq !== lastSavedMutationSeq`, persisted across F5 reloads via content-SHA `sessionStorage` envelopes), `documentEpoch`-isolated `Save MPD` / `Save MPD As…` (or `Download MPD` fallback), `Verified` / `Unverified` status pill, and `Download verified bundle` (`<slug>.mixer.zip`, repacking verified loose bundles via `/api/architect/pack-bundle` even when `job_id` is absent).
  - **Persistent Status & Recovery Banner (`StudioStatusBanner.tsx`):** `aria-live` banner visible across tab switches during active builds, transient status disconnects (`Retry status check`), 5-rung acyclic budget-exhaustion recovery (`banner-budget-exhausted` -> `banner-budget-ladder-exhausted` + `Edit prompt to simplify`), Tier V1 static-scope motion refusals (`banner-unsupported-capability`), competing external writer conflicts (`Save local copy As…` / `Load server version`), mid-job edit conflicts (`Save generated MPD copy`), and degraded viewport modes.
  - **Three Focused Workspace Tabs (`Build · Settings · Inspect`):**
    - **`Build` (default):** Reserves `>= 65%` of viewport width for the 3D scene (`StudioViewport.tsx` with progressive `SceneManager.onAfterRender` framing, status pill `"Loading parts" -> "First pieces visible" -> "Loaded X of Y"`, persistent **Fit model**, **Retry display**, and **Save MPD** buttons, camera orbit ownership preserved while late `.dat` molds load, and `Undo` / `Redo`), paired with prompt input, **Build** button, orthogonal stock pills (`My kit · 400 pcs` default / `All parts`), persistent `ReferenceAttachmentControl` (`+ Add reference` for Photo Reference or 3D Mesh `.stl`/`.obj`, keeping active filenames visible across tab switches), and compact settings summary.
    - **`Settings`:** Scale preset (`MINI`, `CALIBRATED`, `MAX_HOLLOW_SHELL`, `MEGASTRUCTURE`), surface style, foundation policy, catalog license (`FULL_COMPILED_CATALOG` / `ATTRIBUTION_ONLY_CATALOG`), locality (`OFFLINE` / `LOCAL_ONLY`), and live `< 80 ms` pre-flight preview driven by the shared `IntentInterpretation` contract.
    - **`Inspect`:** `IntentInterpretationCard` + `TargetFidelityRecord` provenance (`Route A` `5x5x6 LDU` replayable target vs. `Route B` `"Recorded at build time"`), `InspectDiagnosticsCard` & revision-bound `SceneClockDiagnosticsCard` (`workerBuildClock`, `jobStatusPollClock`, `sessionSyncClock`, `viewportAssetClock`, `reused`/`newlyLoaded`/`failed` instances, `missingPartIds`, `stalledPartIds`), 5-bucket conserved `InventoryLedgerPanel` + custom CSV/XML/JSON parts-list import + BrickLink XML export, `SubmodelTreePanel` (per-submodel lock & re-prompting), X-ray core cutaway & stress heatmap toggles, and raw `.mpd` source inspection.
- **Typer 1-Command Launcher & CLI (`ai-ldraw-mixer`, `src/mixer_architect/cli.py`):** Zero-subcommand `uvx ai-ldraw-mixer` / `ai-ldraw-mixer` Studio launcher (`LDRAW-CORE-VIEWER` parity: auto-downloads official LDraw `complete.zip` on first run, starts Studio on `:8765`, opens browser once `/api/health` is ready; `--port`, `--no-open`, `--ldraw`, `--version`) plus scriptable subcommands (`build`, `edit`, `verify`, `serve`, `bootstrap-ldraw`, `models status|setup`, `catalog export-attribution-only`) emitting Rich/JSON summaries and `.mpd` + `.cert.json` + `.sidecar.json` + `.bundle.json` (`v3.1`) artifact sets.
- **Local HTTP + SSE + Warm WebSocket API (`src/mixer_studio_server/`):** REST endpoints (`/api/health`, `/api/auth/*`, `/api/architect/*`, `/api/inventory/*`, `/api/parts/*`), `EventSource`-compatible SSE progress streams (`/api/architect/jobs/{id}/events`), and `< 25 ms` warm physics WebSockets (`WS /api/session/{scene_id}/live`).

## Key journeys

1. **Cold Open -> Prompt -> Unclipped 3D Build -> `<slug>.mixer.zip` Round-Trip:**
   Opening Studio (after `POST /api/auth/session` when `--auth-token` is enabled, with `0` pre-auth asset leaks) frames the starter model cleanly inside `[-0.90, +0.90]` NDC without camera touches. Submitting a prompt—even immediately after `Open model…` while `/sync` is still running HiGHS on the backend—joins the in-flight `/sync` via `sessionSyncHelper.ts` without spurious `409` conflicts, names fresh builds `<slug>.mpd`, auto-frames the generated `.dat` brick assembly, flips the Document Bar pill to **`Verified`**, and exports `<slug>.mixer.zip` for fresh-session reopen.
2. **Direct 3D Manipulation & Epoch-Isolated File Saving:**
   Clicking a brick reveals `Move` / `Rotate 90°` controls and `TransformControls` gizmos while preserving the user's manual camera orbit across edits, tab switches, and background `"rev-local-*" -> "rev-*"` sync promotions. Editing a shared submodel transparently forks `__cow_N.ldr`, marks the document dirty (`*`), and transitions **`Verified`** to **`Unverified`** immediately. `SaveOperationToken` prevents a delayed `Save MPD As…` on document A from mutating a newly opened document B, and F5 refresh preserves both `<filename> *` and the Save/Discard/Cancel replacement guard.
3. **Graceful Recovery From Disconnects, Budget Limits, Unsupported Motion & Missing Parts:**
   Transient poll or cold-offline outages surface **Retry status check** (reconnecting to the same `jobId` and evicting failed `.dat` loader epochs); budget exhaustion walks the 5-step conservative retry ladder (`MEGASTRUCTURE -> CALIBRATED -> MINI` -> terminal `Edit prompt to simplify`); motorised/moving-gear prompts explain the Tier V1 static scope while preserving the active editable document; and missing `.dat` files render explicit **`0 of N`** or **`Loaded K of N`** states with **Retry display** and deterministic keyboard focus return.

## Conventions

- **Submission-Bound Trust Pills:** Never display `Verified` or `0 Inventory Overruns` unless `verifiedSceneRevision === sceneRevision`, `verifiedArtifactContextSha256` is present, and `verifiedUiSettingsFingerprint` matches.
- **Explicit Provider & Evidence Disclosure:** Surfaces report `active_providers`, `provider_selection_diagnostics`, `dat_alignment_status`, `physical_validation_status: "UNKNOWN"`, `vlm_evaluated`, and `human_recognition_status: "UNMEASURED"` without conflating distinct verification layers.
