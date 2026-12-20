# Browser 3D Studio Index (`frontend/`)

This directory contains the **AI-LDRAW-MIXER** (`v0.8.1`) interactive 3D virtual brick studio built with **React 18**, **Three.js 0.187**, **Zustand**, **TypeScript 5.9**, and **Vite 6**, incorporating and extending the [`LDRAW-CORE-VIEWER`](https://github.com/jacobrsullivan/LDRAW-CORE-VIEWER) (`v1.0.4`) 3D viewport engine.

When built (`npm run build`), Vite outputs `frontend/dist/`, which is mirrored byte-for-byte into [`../src/mixer_studio_server/static_ui/`](../src/mixer_studio_server/static_ui) so `ai-ldraw-mixer serve` works out-of-the-box from a single Python wheel.

---

## Common Commands

```bash
cd frontend

# Install dependencies
npm install

# Run Vitest unit, strict MPD parser, diagnostic contact-sheet/filmstrip & viewport lifecycle tests (65 tests across 20 files, 0 warnings)
npm test

# Type-check and build production bundle into frontend/dist/
npm run build

# Start Vite dev server (proxies /api and /ldraw to http://127.0.0.1:8765)
npm run dev
```

---

## Directory Structure

```text
frontend/
├── INDEX.md                           # This navigation guide
├── index.html                         # Studio HTML entrypoint
├── package.json                       # Scripts & dependencies (React 18.3, Three 0.187, TypeScript 5.9, Vitest 3)
├── tsconfig.json                      # Strict TypeScript configuration
├── vite.config.ts                     # Dev proxy (/api, /ldraw) & production bundling config
├── vitest.config.ts                   # Vitest test runner configuration
└── src/
    ├── main.tsx                       # React root mount
    ├── StudioApp.tsx                  # Top-level Studio layout, --auth-token unlock modal, SSE/WS & Monaco drawer
    ├── studio.css                     # Studio dark-theme layout, HUD & auth modal styles
    ├── api/
    │   ├── analytics.ts               # Public-host-only GA4 (G-K4FJV9YXPR) & Vercel Web Analytics helper
    │   ├── photoDownscale.ts          # Client-side <=1600px photo downscaler (<4.5 MB Vercel Function body cap)
    │   ├── instructionExport.ts       # Booklet export: checked plan, pictures one at a time, then the PDF
    │   ├── studioClient.ts            # Centralized fetch, EventSource, WebSocket & session auth client
    │   └── sessionSyncHelper.ts       # Single-flight auto-sync joining, SHA-256 409 provenance & EXPECT_SCENE_ABSENT reseed
    ├── components/
    │   ├── DocumentBar.tsx            # Native <label htmlFor> Open / documentEpoch Save MPD As… / .mixer.zip & loose repack bar
    │   ├── IntentInterpretationCard.tsx  # Shared IntentInterpretation & TargetFidelityRecord provenance card
    │   ├── SceneClockDiagnosticsCard.tsx # Revision-bound 4-clock & instance-exact asset telemetry card
    │   ├── StudioStatusBanner.tsx     # Persistent aria-live recovery, timeout/disconnect & degraded display banner
    │   └── StudioViewport.tsx         # Progressive onAfterRender framing, orbit ownership while loading & /validate-trial
    ├── panels/
    │   ├── GenerativeArchitectPanel.tsx  # Prompt input, kit selector, <100ms preflight & SSE progress (506 LOC <= 650)
    │   ├── InstructionExportDialog.tsx   # Export instructions: options, progress, cancel & errors
    │   ├── InspectDiagnosticsCard.tsx    # Verification, .dat seating, joint-stress heatmap & 0 STEP scrubber card
    │   ├── ReferenceAttachmentControl.tsx # Persistent photo/mesh reference drawer & cross-tab filename badges
    │   ├── JobMonitorController.ts       # Build submission, SSE/poll job monitor & upload staging helpers
    │   ├── InventoryLedgerPanel.tsx      # Context-bound 5-bucket ledger, deficit badges & BOM XML/CSV export
    │   ├── SubmodelTreePanel.tsx         # .mpd submodel hierarchy, Hero-Locks, CoW diff & re-prompting
    │   └── PhotoComparisonPanel.tsx      # Reference photo upload, de-lit preview & split-view metrics
    ├── ldraw-mpd/
    │   ├── mpdParser.ts               # Strict 0 FILE ... 0 NOFILE parser (rejects Type-2..5 & malformed Type-1)
    │   ├── mpdSerializer.ts           # Structure-preserving serializer, 0 !MIXER_INST & __cow_N unsharing
    │   ├── ldconfigColors.ts          # Full LDConfig.ldr sRGB, alpha & CIEDE2000 color table
    │   └── ldconfigSeed.json          # Bundled official LDraw color definitions
    ├── overlays/
    │   └── StudioOverlays.ts          # 3D port-snap markers, load-utilization tint, diff & diagnostic clutch highlights
    ├── state/
    │   ├── documentEnvelope.ts        # SHA-256 tab envelope hydration, SaveOperationToken & filename slugging
    │   ├── useStudioStore.ts          # Zustand store (748 LOC <= 800) coordinating documentEpoch, clocks & history
    │   └── verifiedDocumentSlice.ts   # Custom kit + lock restoration, in-place rev-local promotion & state builders
    ├── core-viewer/                   # Integrated LDRAW-CORE-VIEWER (MIT) Three.js engine + reconcileScene.ts + viewportLoadTracker.ts + diagnosticContactSheet.ts + stepFilmstripCapture.ts
    └── __tests__/                     # 56 Vitest unit & component lifecycle tests across 19 files
```

---

## Key Architectural Guarantees

1. **Copy-on-Write Submodel Unsharing ([`src/ldraw-mpd/mpdSerializer.ts`](src/ldraw-mpd/mpdSerializer.ts)):** Dragging or editing one instance of a shared `.mpd` submodel automatically forks `<submodel>__cow_N.ldr` so locked or repeated sibling instances never mutate unexpectedly.
2. **Submission-Bound UI Fingerprint & Server Artifact Context ([`src/state/useStudioStore.ts`](src/state/useStudioStore.ts)):** `isSceneCurrentlyVerified()` requires `parseError === null`, `verifiedSceneRevision === sceneRevision`, non-empty `verifiedArtifactContextSha256` (mandatory on server `SUCCEEDED`/`CERTIFIED_PARTIAL` responses), and `verifiedUiSettingsFingerprint === computeUiSettingsFingerprint(state)` captured at job submission (never recomputed from live store state at completion).
3. **Side-Effect-Free Gizmo Trial & Session Cookie Auth ([`src/components/StudioViewport.tsx`](src/components/StudioViewport.tsx), [`src/api/studioClient.ts`](src/api/studioClient.ts)):** Gizmo drops validate against non-mutating `/api/session/{id}/validate-trial` before committing, and `--allow-lan --auth-token` unlocks cleanly via an `HttpOnly; SameSite=Strict` session cookie.
