---
title: How v0.8.1-rc3 closed post-open sync races, cross-document mesh reconciliation, Firefox chooser throttling, and ceramic support colors across 100x commissioning and the 80-cell UAT matrix
type: investigation
status: current
created: 2026-11-28
last-verified: 2026-11-29
verified-against: e9ca040
supersedes: 2026-11-26-v081-uat-signoff-remediation.md
---

# How v0.8.1-rc3 closed post-open sync races, cross-document mesh reconciliation, Firefox chooser throttling, and ceramic support colors across 100x commissioning and the 80-cell UAT matrix

**Question:** Why did the corrected 27 November UAT v2 harness (`UAT/reports/2026-11-27-remediated-candidate.md`) still record Firefox `1440×900` post-open `STALE_REVISION_CONFLICT` failures (`UAT-001` & `UAT-009`), stale cross-document meshes on rapid opens (`UAT-007`), Firefox file-chooser popup throttling under `10×` shared-origin commissioning (`UAT-013`), and neutral support-pillar color clashes under the `OPEN_CATALOG` teapot handle (`UAT-005`)—and how does `v0.8.1-rc3` (`e9ca040`) close all `13` backlog items?

**Conclusion:** All five residual fault classes were resolved in `mixer_architect` and `frontend/src/` (`0` edits in `vendor/topo_brick/` at `v5.4.1`) and verified on candidate `v0.8.1-kernel5.4.1-ui0487ae5563a4-backend8928457f008df653fb197f1d47fc1aa37aebfbc20655bc5bae0a76a42361a825` (`commit e9ca040`) with **`100 / 100` (`10×` per browser engine across `5` race scenarios)** critical race commissioning passes (`0` disagreements, `6 / 6` seeded bad-oracle faults detected), **`60 PASS / 16 PENDING_REVIEW / 4 NOT_RUN / 0 FAIL / 0 BLOCKED / 0 INCOMPLETE`** across the `80`-cell Chromium + Firefox (`1440×900` & `768×900`) matrix ([2026-11-27-v0.8.1-rc3-candidate-matrix.md](../../UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md)), `167` passing `pytest` tests, and `50 / 50` passing `Vitest` tests.

## Method

Executed against `HEAD` (`e9ca040`, `2026-11-28` / re-verified `2026-11-29`):

```bash
.venv/bin/python scripts/sync_upstream_topo_brick.py --check
.venv/bin/ruff check src tests benchmarks scripts UAT
(cd frontend && npm test && npx tsc --noEmit)
.venv/bin/python UAT/scripts/run_race_commissioning.py --browsers chromium firefox --repetitions 10
.venv/bin/python scripts/run_uat_26nov_matrix.py --target-build v0.8.1-rc3 --profile candidate --browsers chromium firefox --widths 1440 768 --include-out-of-band-cells --output-dir UAT/evidence/2026-11-27-v0.8.1-rc3
.venv/bin/python UAT/scripts/rehearse_study_and_cleanroom_verify.py --candidate-run-dir UAT/evidence/2026-11-27-v0.8.1-rc3 --commissioning-json UAT/evidence/2026-11-27-v0.8.1-rc3/commissioning_summary.json --publish-report UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md
.venv/bin/python -O UAT/scripts/verify_evidence.py --run-dir UAT/evidence/2026-11-27-v0.8.1-rc3 --expected-candidate v0.8.1-kernel5.4.1-ui0487ae5563a4-backend8928457f008df653fb197f1d47fc1aa37aebfbc20655bc5bae0a76a42361a825 --import-legacy-corpus
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```

## Root causes and architectural fixes

1. **Same-Tab Post-Open `/sync` Single-Flight Joining & Writer-Provenance `409` Reconciliation (`UAT-001`, `UAT-003`, `UAT-009`):**
   - *Root cause:* Opening an 87-piece `.mpd` immediately triggers `StudioApp.tsx`'s `POST /api/session/{sceneId}/sync` (running HiGHS warm equilibrium on the server) while leaving `lastKnownServerRevision === 'EXPECT_SCENE_ABSENT'` until the HTTP response arrives. Clicking **Build** during that window caused `resolveSubmissionSceneRevision()` in [sessionSyncHelper.ts](../../frontend/src/api/sessionSyncHelper.ts) to issue a second concurrent `EXPECT_SCENE_ABSENT` `/sync` that received `HTTP 409` once the first write committed `rev-c0ed1c15a5515a7208749764`.
   - *Fix:* Added per-`sceneId` active tab auto-sync registration (`registerActiveTabAutoSync` / `getActiveTabAutoSync`) and dispatched SHA-256 provenance tracking (`recordDispatchedTabSyncSha`, `hasUnconfirmedTabSyncSha`, `confirmTabSyncSucceeded`) across [sessionSyncHelper.ts](../../frontend/src/api/sessionSyncHelper.ts) and [StudioApp.tsx](../../frontend/src/StudioApp.tsx). `resolveSubmissionSceneRevision()` joins the in-flight auto-sync and reconciles `409` cleanly whenever `GET /state` matches the tab's current stamped MPD SHA-256 or own unconfirmed write, while still raising `STALE_REVISION_CONFLICT` / `'CONFLICT'` on genuine foreign competing writers.

2. **Cross-Document Three.js `reconcileScene` Mold/Color Replacement & In-Place `"rev-local-*"` Promotion (`UAT-007` & Interactive Nudges):**
   - *Root cause:* [reconcileScene.ts](../../frontend/src/core-viewer/three/reconcileScene.ts) called `pieceManager.setLDrawModel(newModel)` before reading existing pieces, comparing `newModel` against itself and reusing stale Three.js meshes when overlapping `inst_00000..00005` IDs changed `partId` or `colorCode` across documents; meanwhile [StudioViewport.tsx](../../frontend/src/components/StudioViewport.tsx) (`tryCommitInteractiveTransform`) compared `sceneRevision !== baseRevAtDrag` and discarded valid interactive nudges when background `/sync` promoted `"rev-local-*" -> "rev-*"` for identical `mpdText`.
   - *Fix:* Snapshotted `previousPiecesById` and `userData.{partId,colorCode}` prior to `setLDrawModel(newModel)` in [reconcileScene.ts](../../frontend/src/core-viewer/three/reconcileScene.ts) + [PieceManager.ts](../../frontend/src/core-viewer/three/PieceManager.ts), cleared `sm.clearModel()` on `documentEpoch` changes in [StudioViewport.tsx](../../frontend/src/components/StudioViewport.tsx), and guarded interactive drag commits + job revision transitions on `(mpdText, documentEpoch)` in [StudioViewport.tsx](../../frontend/src/components/StudioViewport.tsx) and [verifiedDocumentSlice.ts](../../frontend/src/state/verifiedDocumentSlice.ts).

3. **Native `<label htmlFor>` File-Chooser Activation (`UAT-013` Shared-Origin Commissioning):**
   - *Root cause:* Calling `fileInputRef.current?.click()` inside `<button onClick>` triggered Firefox's script-popup rate/count limiter (`dom.disable_open_click_delay` / `dom.popup_maximum = 20`) after 20 rapid file-chooser opens on a shared origin during `10×` commissioning.
   - *Fix:* Converted `#studio-btn-open-model` in [DocumentBar.tsx](../../frontend/src/components/DocumentBar.tsx) to a native `<label htmlFor="studio-input-open-model-files" role="button" tabIndex={0}>` (calling `e.preventDefault()` only when `isDirty` or `showOpenFilePicker` intercepts), achieving `140 / 140` zero-delay consecutive Firefox file-chooser opens and `100 / 100` commissioning passes.

4. **`OPEN_CATALOG` Ceramic Support-Pillar Color Harmonization (`UAT-005`):**
   - *Root cause:* Upstream `minimal_permanent_pillars` and foreground-matte border pixels placed neutral (`15`, `71`, `72`) support bricks under the overhanging ceramic teapot loop handle.
   - *Fix:* Added `harmonize_open_catalog_support_colors()` in [chromatic_refiner.py](../../src/mixer_architect/perception/chromatic_refiner.py) and wired it into `OPEN_CATALOG` `Route B` orchestration in [field_adapters.py](../../src/mixer_architect/perception/field_adapters.py), eliminating all neutral `15`/`71`/`72` support bricks on predominantly chromatic subjects (`8.34–8.90 ΔE_00`, verified in [test_z3_teapot_three_feature_fidelity.py](../../tests/remediation/test_z3_teapot_three_feature_fidelity.py)).

## Decision & remaining release gates

All `13` entries in [UAT/backlog.md](../../UAT/backlog.md) (`UAT-001`–`UAT-013`) are in **Ready for retest** with candidate `v0.8.1-rc3` attempt IDs and byte-verified evidence under `UAT/evidence/2026-11-27-v0.8.1-rc3/`. Moving items from **Ready for retest** to **Closed** remains strictly gated on identified human visual review of the `16` `PENDING_REVIEW` cells (`open`, `airplane`, `reference`, `recognition`) and operator execution of the `4` out-of-band `installed`, `deployed`, and `moderated` cells (`human_recognition_status: "UNMEASURED"`, `physical_validation_status: "UNKNOWN"`).
