# Studio Candidate Qualification & Release Matrix Report (`v0.8.1-kernel5.4.1-uif57b5a96e1fb-backend76c491bb8374ebd7616e3015f814950a42c23ee11b2dfe993db5d1e7f5e0e1f2`)

**Generated UTC**: `2026-11-27T18:31:11.232919+00:00` · **Profile**: `candidate`

## 1. Candidate Build & Environment Binding

| Field | Observed Value |
| --- | --- |
| Candidate Digest | `v0.8.1-kernel5.4.1-uif57b5a96e1fb-backend76c491bb8374ebd7616e3015f814950a42c23ee11b2dfe993db5d1e7f5e0e1f2` |
| Backend package SHA-256 | `76c491bb8374ebd7616e3015f814950a42c23ee11b2dfe993db5d1e7f5e0e1f2` |
| Application Version | `0.8.1` |
| Vendored Kernel Version | `5.4.1` |
| Packaged `static_ui/index.html` SHA-256 | `223d93bb0332e9d00afd4685c3b14bb420931cfd3cf06f0efa4dbddc5d8a64cc` |
| Harness Git Commit | `2be2e1685cc9e1c7da28262628624b522c7b322a` |
| Scenario Selection | `Full profile` |
| Planned Cells | `80` |
| Executed Attempt Directories | `76` |
| All Planned Cells Satisfied (`PASS`) | `False` |
| Release Sign-Off Gate Status | `OPEN_PENDING_OUTSTANDING_CELLS_AND_REVIEWS` |

## 2. Disposition Counts & Honest Scope Boundaries

| Disposition | Cell Count | Meaning |
| --- | --- | --- |
| `PASS` | `59` | Required assertions, byte/manifest verification, and required human reviews all passed on this candidate |
| `PENDING_REVIEW` | `15` | Mechanical checks & artifacts passed; awaiting identified human visual/moderator sign-off |
| `FAIL` | `2` | Broken user outcome, failed assertion, or failed reviewer verdict |
| `BLOCKED` | `0` | Missing environment prerequisite or unavailable target/engine |
| `INCOMPLETE` | `0` | Interrupted mid-execution (`start.json` without finalized `result.json`) |
| `NOT_RUN` | `4` | Planned release cell not yet executed (kept explicitly visible) |

### Capability & Non-Inferable Boundary Status

| Capability / Boundary | Derived Status |
| --- | --- |
| Login Pre-Auth Zero Request Leak (`UAT-012`) | `True` |
| Chromium Browser Download & Save Verified | `True` |
| Chromium OPFS Delayed Handle Race Verified (`UAT-013`) | `True` |
| Firefox Browser Download & Save Verified | `True` |
| Native macOS OS File Picker (`installed`) | `PENDING_OPERATOR_INTERACTIVE_TARGET` |
| External Deployed Hosted Origin (`deployed`) | `PENDING_DEPLOYED_HOST_TARGET` |
| First-Time Usability Study (`moderated`) | `UNMEASURED` |
| Blinded Human Recognition (`moderated`) | `UNMEASURED` |
| Physical Brick Build Validation | `UNKNOWN` |

## 3. Planned Cell Ledger (Executions vs. Dispositions)

| Scenario ID | Profile | Browser/OS | Viewport | Evidence Method | Findings | Automation | Review | Disposition | Attempt ID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `open.pinned-87-and-fit` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | — | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180727Z-chromium-1440-open-pinned-87-and-fit-56166d` |
| `open.pinned-87-and-fit` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | — | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180739Z-chromium-768-open-pinned-87-and-fit-626524` |
| `open.pinned-87-and-fit` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | — | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180750Z-firefox-1440-open-pinned-87-and-fit-577cb4` |
| `open.pinned-87-and-fit` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | — | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180753Z-firefox-768-open-pinned-87-and-fit-a6fbb7` |
| `airplane.generate-bundle-reopen` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-001 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180757Z-chromium-1440-airplane-generate-bundle-reopen-989341` |
| `airplane.generate-bundle-reopen` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-001 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T180818Z-chromium-768-airplane-generate-bundle-reopen-2881a1` |
| `airplane.generate-bundle-reopen` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-001 | `FAIL` | `PENDING_REVIEW` | **`FAIL`** | `20261127T180836Z-firefox-1440-airplane-generate-bundle-reopen-70a7f8` |
| `airplane.generate-bundle-reopen` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-001 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T181009Z-firefox-768-airplane-generate-bundle-reopen-e06021` |
| `settings.compact-estimate-tabs-orbit` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181022Z-chromium-1440-settings-compact-estimate-tabs-orbit-75c6fa` |
| `settings.compact-estimate-tabs-orbit` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181033Z-chromium-768-settings-compact-estimate-tabs-orbit-b991b5` |
| `settings.compact-estimate-tabs-orbit` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181044Z-firefox-1440-settings-compact-estimate-tabs-orbit-4a1cf1` |
| `settings.compact-estimate-tabs-orbit` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181052Z-firefox-768-settings-compact-estimate-tabs-orbit-d1baa1` |
| `save.switch-document-during-write` | `candidate` | `chromium/macOS` | `1440x900` | `chromium_opfs (observed OPFS_FILESYSTEM_FILE_HANDLE)` | UAT-013 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181059Z-chromium-1440-save-switch-document-during-write-79e8e6` |
| `save.switch-document-during-write` | `candidate` | `chromium/macOS` | `768x900` | `chromium_opfs (observed OPFS_FILESYSTEM_FILE_HANDLE)` | UAT-013 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181149Z-chromium-768-save-switch-document-during-write-130d08` |
| `save.switch-document-during-write` | `candidate` | `firefox/macOS` | `1440x900` | `writable_handle_shim (observed WRITABLE_HANDLE_SHIM)` | UAT-013 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181236Z-firefox-1440-save-switch-document-during-write-25448c` |
| `save.switch-document-during-write` | `candidate` | `firefox/macOS` | `768x900` | `writable_handle_shim (observed WRITABLE_HANDLE_SHIM)` | UAT-013 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181242Z-firefox-768-save-switch-document-during-write-c86ff5` |
| `save.rejected-open-clean-and-dirty` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181248Z-chromium-1440-save-rejected-open-clean-and-dirty-7651ad` |
| `save.rejected-open-clean-and-dirty` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181314Z-chromium-768-save-rejected-open-clean-and-dirty-9b37b3` |
| `save.rejected-open-clean-and-dirty` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181337Z-firefox-1440-save-rejected-open-clean-and-dirty-7bec30` |
| `save.rejected-open-clean-and-dirty` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181341Z-firefox-768-save-rejected-open-clean-and-dirty-6aabdf` |
| `save.dirty-refresh-and-guard` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-011 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181346Z-chromium-1440-save-dirty-refresh-and-guard-277b12` |
| `save.dirty-refresh-and-guard` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-011 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181407Z-chromium-768-save-dirty-refresh-and-guard-b43c4a` |
| `save.dirty-refresh-and-guard` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-011 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181424Z-firefox-1440-save-dirty-refresh-and-guard-844e4e` |
| `save.dirty-refresh-and-guard` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-011 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181428Z-firefox-768-save-dirty-refresh-and-guard-70a425` |
| `restart.starter-sync-409-and-competing-writer` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181433Z-chromium-1440-restart-starter-sync-409-and-competing-writer-dd2532` |
| `restart.starter-sync-409-and-competing-writer` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181443Z-chromium-768-restart-starter-sync-409-and-competing-writer-71f89c` |
| `restart.starter-sync-409-and-competing-writer` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181453Z-firefox-1440-restart-starter-sync-409-and-competing-writer-e53919` |
| `restart.starter-sync-409-and-competing-writer` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181457Z-firefox-768-restart-starter-sync-409-and-competing-writer-701328` |
| `restart.same-store-service-restart` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181501Z-chromium-1440-restart-same-store-service-restart-98205b` |
| `restart.same-store-service-restart` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181519Z-chromium-768-restart-same-store-service-restart-bb9d3c` |
| `restart.same-store-service-restart` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181535Z-firefox-1440-restart-same-store-service-restart-6e43a1` |
| `restart.same-store-service-restart` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-003 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181544Z-firefox-768-restart-same-store-service-restart-fa810e` |
| `recovery.auth-valid-and-invalid-first` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-012 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181552Z-chromium-1440-recovery-auth-valid-and-invalid-first-472315` |
| `recovery.auth-valid-and-invalid-first` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-012 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181559Z-chromium-768-recovery-auth-valid-and-invalid-first-ed3e8f` |
| `recovery.auth-valid-and-invalid-first` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-012 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181604Z-firefox-1440-recovery-auth-valid-and-invalid-first-ded9b7` |
| `recovery.auth-valid-and-invalid-first` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-012 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181608Z-firefox-768-recovery-auth-valid-and-invalid-first-ffcfe6` |
| `recovery.poll-drop-and-cold-offline` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-006 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181611Z-chromium-1440-recovery-poll-drop-and-cold-offline-806ec9` |
| `recovery.poll-drop-and-cold-offline` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-006 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181625Z-chromium-768-recovery-poll-drop-and-cold-offline-9b0e28` |
| `recovery.poll-drop-and-cold-offline` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-006 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181638Z-firefox-1440-recovery-poll-drop-and-cold-offline-12e4de` |
| `recovery.poll-drop-and-cold-offline` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-006 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181649Z-firefox-768-recovery-poll-drop-and-cold-offline-d83a76` |
| `recovery.invalid-zip-missing-library-and-cancel` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-006, UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181700Z-chromium-1440-recovery-invalid-zip-missing-library-and-cancel-d774c9` |
| `recovery.invalid-zip-missing-library-and-cancel` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-006, UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181723Z-chromium-768-recovery-invalid-zip-missing-library-and-cancel-2828d7` |
| `recovery.invalid-zip-missing-library-and-cancel` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-006, UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181743Z-firefox-1440-recovery-invalid-zip-missing-library-and-cancel-774d26` |
| `recovery.invalid-zip-missing-library-and-cancel` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-006, UAT-010 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181751Z-firefox-768-recovery-invalid-zip-missing-library-and-cancel-601bca` |
| `recovery.castle-kit-and-acyclic-budget-ladder` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-002 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181759Z-chromium-1440-recovery-castle-kit-and-acyclic-budget-ladder-1ffdb4` |
| `recovery.castle-kit-and-acyclic-budget-ladder` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-002 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181842Z-chromium-768-recovery-castle-kit-and-acyclic-budget-ladder-a3f234` |
| `recovery.castle-kit-and-acyclic-budget-ladder` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-002 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181921Z-firefox-1440-recovery-castle-kit-and-acyclic-budget-ladder-a9d6a7` |
| `recovery.castle-kit-and-acyclic-budget-ladder` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-002 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T181942Z-firefox-768-recovery-castle-kit-and-acyclic-budget-ladder-9655b2` |
| `recovery.gearbox-motion-refusal-vs-static-stl` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-009 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182003Z-chromium-1440-recovery-gearbox-motion-refusal-vs-static-stl-659d48` |
| `recovery.gearbox-motion-refusal-vs-static-stl` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-009 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182020Z-chromium-768-recovery-gearbox-motion-refusal-vs-static-stl-42796c` |
| `recovery.gearbox-motion-refusal-vs-static-stl` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-009 | `FAIL` | `NOT_APPLICABLE` | **`FAIL`** | `20261127T182037Z-firefox-1440-recovery-gearbox-motion-refusal-vs-static-stl-4c34d2` |
| `recovery.gearbox-motion-refusal-vs-static-stl` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-009 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182056Z-firefox-768-recovery-gearbox-motion-refusal-vs-static-stl-b88085` |
| `kit.preset-400-custom-csv-and-xml-lots` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-004, UAT-008 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182104Z-chromium-1440-kit-preset-400-custom-csv-and-xml-lots-2fb60a` |
| `kit.preset-400-custom-csv-and-xml-lots` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-004, UAT-008 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182133Z-chromium-768-kit-preset-400-custom-csv-and-xml-lots-e80155` |
| `kit.preset-400-custom-csv-and-xml-lots` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-004, UAT-008 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182154Z-firefox-1440-kit-preset-400-custom-csv-and-xml-lots-aa485e` |
| `kit.preset-400-custom-csv-and-xml-lots` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-004, UAT-008 | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182210Z-firefox-768-kit-preset-400-custom-csv-and-xml-lots-c83459` |
| `reference.teapot-paired-and-second-silhouette` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-005, UAT-008 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T182226Z-chromium-1440-reference-teapot-paired-and-second-silhouette-2efc56` |
| `reference.teapot-paired-and-second-silhouette` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-005, UAT-008 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T182303Z-chromium-768-reference-teapot-paired-and-second-silhouette-628076` |
| `reference.teapot-paired-and-second-silhouette` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-005, UAT-008 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T182335Z-firefox-1440-reference-teapot-paired-and-second-silhouette-eb5e26` |
| `reference.teapot-paired-and-second-silhouette` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-005, UAT-008 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T182358Z-firefox-768-reference-teapot-paired-and-second-silhouette-9d81ec` |
| `editing.submodel-cow-lock-undo-collision-step` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182422Z-chromium-1440-editing-submodel-cow-lock-undo-collision-step-365fa8` |
| `editing.submodel-cow-lock-undo-collision-step` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182426Z-chromium-768-editing-submodel-cow-lock-undo-collision-step-085c3b` |
| `editing.submodel-cow-lock-undo-collision-step` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182430Z-firefox-1440-editing-submodel-cow-lock-undo-collision-step-421546` |
| `editing.submodel-cow-lock-undo-collision-step` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182434Z-firefox-768-editing-submodel-cow-lock-undo-collision-step-a5c215` |
| `editing.bundle-loose-legacy-and-cli-reopen` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182439Z-chromium-1440-editing-bundle-loose-legacy-and-cli-reopen-3f653d` |
| `editing.bundle-loose-legacy-and-cli-reopen` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182605Z-chromium-768-editing-bundle-loose-legacy-and-cli-reopen-d3bb58` |
| `editing.bundle-loose-legacy-and-cli-reopen` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182729Z-firefox-1440-editing-bundle-loose-legacy-and-cli-reopen-fe80b4` |
| `editing.bundle-loose-legacy-and-cli-reopen` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182836Z-firefox-768-editing-bundle-loose-legacy-and-cli-reopen-fc759f` |
| `accessibility.framing-clocks-and-keyboard-walk` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T182943Z-chromium-1440-accessibility-framing-clocks-and-keyboard-walk-efaa71` |
| `accessibility.framing-clocks-and-keyboard-walk` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T183002Z-chromium-768-accessibility-framing-clocks-and-keyboard-walk-8a5703` |
| `accessibility.framing-clocks-and-keyboard-walk` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T183019Z-firefox-1440-accessibility-framing-clocks-and-keyboard-walk-5af3d9` |
| `accessibility.framing-clocks-and-keyboard-walk` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | — | `PASS` | `NOT_APPLICABLE` | **`PASS`** | `20261127T183028Z-firefox-768-accessibility-framing-clocks-and-keyboard-walk-e48762` |
| `recognition.stimulus-chirality-and-pack-hygiene` | `candidate` | `chromium/macOS` | `1440x900` | `browser_download` | UAT-007 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T183038Z-chromium-1440-recognition-stimulus-chirality-and-pack-hygiene-060e74` |
| `recognition.stimulus-chirality-and-pack-hygiene` | `candidate` | `chromium/macOS` | `768x900` | `browser_download` | UAT-007 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T183046Z-chromium-768-recognition-stimulus-chirality-and-pack-hygiene-1f8042` |
| `recognition.stimulus-chirality-and-pack-hygiene` | `candidate` | `firefox/macOS` | `1440x900` | `browser_download` | UAT-007 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T183053Z-firefox-1440-recognition-stimulus-chirality-and-pack-hygiene-16eaa7` |
| `recognition.stimulus-chirality-and-pack-hygiene` | `candidate` | `firefox/macOS` | `768x900` | `browser_download` | UAT-007 | `PASS` | `PENDING_REVIEW` | **`PENDING_REVIEW`** | `20261127T183057Z-firefox-768-recognition-stimulus-chirality-and-pack-hygiene-5ab66a` |
| `save.native-workstation-picker` | `installed` | `workstation_browser/macOS` | `1440x900` | `native_os_picker` | UAT-003, UAT-010, UAT-013 | `NOT_RUN` | `PENDING_REVIEW` | **`NOT_RUN`** | — |
| `deployed.disposable-hosted-smoke` | `deployed` | `chromium/macOS` | `1440x900` | `hosted_session` | UAT-006, UAT-012 | `NOT_RUN` | `PENDING_REVIEW` | **`NOT_RUN`** | — |
| `study.first-time-usability` | `moderated` | `moderated_session/macOS` | `1440x900` | `moderated_study` | — | `NOT_RUN` | `PENDING_REVIEW` | **`NOT_RUN`** | — |
| `study.blinded-recognition` | `moderated` | `moderated_session/macOS` | `1440x900` | `moderated_study` | UAT-007 | `NOT_RUN` | `PENDING_REVIEW` | **`NOT_RUN`** | — |

## 4. Commissioning Gate: 10× Critical Race Repetitions & Seeded Fault Oracles

- **Repetitions per critical race per engine**: `10`
- **Total race executions**: `80`
- **First-pass mechanical passes**: `80`
- **Unexplained contradictory outcomes**: `0`
- **Seeded bad-oracle faults detected**: `6 / 6`

| Scenario ID | Engine | Runs | Triggered Barrier Count | Passes | Failures | Disagreements |
| --- | --- | --- | --- | --- | --- | --- |
| `save.switch-document-during-write` | `chromium` | `10` | `10` | `10` | `0` | `0` |
| `save.switch-document-during-write` | `firefox` | `10` | `10` | `10` | `0` | `0` |
| `restart.starter-sync-409-and-competing-writer` | `chromium` | `10` | `10` | `10` | `0` | `0` |
| `restart.starter-sync-409-and-competing-writer` | `firefox` | `10` | `10` | `10` | `0` | `0` |
| `recovery.auth-valid-and-invalid-first` | `chromium` | `10` | `10` | `10` | `0` | `0` |
| `recovery.auth-valid-and-invalid-first` | `firefox` | `10` | `10` | `10` | `0` | `0` |
| `recovery.poll-drop-and-cold-offline` | `chromium` | `10` | `10` | `10` | `0` | `0` |
| `recovery.poll-drop-and-cold-offline` | `firefox` | `10` | `10` | `10` | `0` | `0` |

## 6. Historical Product Failure & Retest Lineage (Read-Only Preserved Archives)

| Archive | Build / Digest | Recorded Scope | Outcome Summary |
| --- | --- | --- | --- |
| `2026-11-25` exploratory | `2be2e16` | `44` attempts | `30` auto PASS, `23` review PASS, `18` review FAIL (`7` auto-PASS/review-FAIL disagreements preserved) |
| `2026-11-26-v0.8.1-rc1` + independent review | `v0.8.1-rc1` (`UNKNOWN` digest) | `48` finding cells | `48` automated passes; independent review discovered `UAT-013` cross-doc `Save MPD As…` race |
| `2026-11-26-v0.8.1-rc2` legacy matrix | `v0.8.1-rc2` (`UNKNOWN` digest) | `52` finding cells | `52` automated passes (`164` cited paths / `208` payload files audited; `UAT-005`/`UAT-007` visual review open) |
| Current v2 Candidate Pack | `v0.8.1-kernel5.4.1-uif57b5a96e1fb-backend76c491bb8374ebd7616e3015f814950a42c23ee11b2dfe993db5d1e7f5e0e1f2` | `80` planned cells | Byte-verified manifest (`0` unindexed files), explicit `PENDING_REVIEW` & `NOT_RUN` cells retained |
