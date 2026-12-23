# Studio user acceptance testing

Start here to answer “Can a person open Studio, build something, see it, and take their work away?” The starter harness runs through the compiled Studio in a browser. It captures the whole window before anyone touches the camera, reads the same Inspect panel a user can open, and reopens a file downloaded through the document bar. An operator reviews those captures before signing off. [Build plan and release criteria](PLAN.md) · [Scenario cards](SCENARIOS.md)

[Comprehensive UAT results, 25 November 2026](reports/2026-11-25-comprehensive.md) · [26 November independent remediation verification](reports/2026-11-26-remediation-verification.md) · [27 November `v0.8.1-rc2` unified v2 candidate matrix report](reports/2026-11-27-v0.8.1-rc2-candidate-matrix.md) · [Remediated harness candidate report](reports/2026-11-27-remediated-candidate.md) · [27 November `v0.8.1-rc3` backlog remediation candidate matrix report](reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md) · [Open findings](backlog.md)

## Run against the intended build

Use the Studio URL and version or image digest supplied by the deployment owner for release evidence. The harness commit identifies the scripts on the tester’s machine. The target build identifies the application being tested. Record both even when they differ. Use a designated UAT instance or test session with the same production UI, provider configuration and parts library. A local rehearsal is labelled separately.

From the repository root, use the project Python environment with its Playwright extra and matching Chromium installed. On a new checkout run `uv sync --extra e2e` and `.venv/bin/python -m playwright install chromium`. For a target requiring a token, provide it via the environment variable `UAT_STUDIO_TOKEN` through your normal secret manager. The runner fills the normal Studio login form in each new session. Leave the variable unset on an open loopback Studio. Keep credentials out of URLs and notes.

For an isolated local rehearsal, first point `LDRAW_DIR` at the official library directory containing `parts/` and `p/`. In one terminal run:

```sh
export LDRAW_DIR=/path/to/official/ldraw
export AI_LDRAW_MIXER_DATA_DIR="$(mktemp -d)"
.venv/bin/ai-ldraw-mixer serve --host 127.0.0.1 --port 8765
```

This serves the packaged UI and isolates the job store. If the release requires pinned local models, provision the same provider/cache configuration in this test environment and record the active providers from Inspect. Keep the data directory for a restart scenario. Stop this instance with Ctrl-C when finished. A staging run starts at the staging URL and uses its existing configuration. [Studio launch instructions](../README.md) · [Model provisioning](../.kb/operations/local-models-and-clean-wheel.md)

In another terminal, choose a browser journey from the table below. Substitute the actual release URL and build label when testing a deployment.

```sh
studio_url=http://127.0.0.1:8765
build_id="local-$(git rev-parse --short HEAD)"
.venv/bin/python UAT/scripts/run_browser.py open --url "$studio_url" --target-build "$build_id"
.venv/bin/python UAT/scripts/run_browser.py airplane --url "$studio_url" --target-build "$build_id"
.venv/bin/python UAT/scripts/run_browser.py airplane --width 768 --url "$studio_url" --target-build "$build_id"
```

| Scenario | How to run it today |
| --- | --- |
| `open`, `airplane` | Browser runner opens the fixed MPD or generates the exact prompt and reopens its bundle. |
| `settings` | Browser runner changes Standard to Compact, reads the estimate, follows the same job through three tabs, captures the new model and orbits it. A moderator can separately measure whether a first-time user finds the controls. |
| `recovery` | Browser runner opens an invalid ZIP, checks the error and original document, dismisses the error, then opens a differently named valid file. Disconnect, missing-library and cancellation variants have operator cards. |
| `kit` | Browser runner selects the 400-piece kit, builds a watchtower, checks the visible ledger, downloads the BrickLink XML, compares total quantity with the displayed piece count and checks the reopened kit. Use `--kit-prompt castle` to repeat the budget-exhaustion observation. Custom inventory and per-colour lot comparisons have an operator card. |
| `reference` | Browser runner uploads the teapot photograph, checks its preview, builds the relief, reads the comparison measure and reopens the bundle. The side-view and mesh checks have an operator card. |
| `save`, `restart` | Guided run in the real workstation browser or operator-controlled test deployment. The operator uses the native save dialog or restarts the service and records what happened in Studio. |
| `usability`, `recognition` | Guided moderator run with participants using the linked study protocol. Prepare the blinded stimuli for the intended candidate before a recognition session. Show the card only to the moderator. |

Each browser case takes the same arguments as `airplane`. For `settings` and `kit`, a labelled `CERTIFIED_PARTIAL` can complete the control or inventory checks if Studio applies a new revision and the remaining checks succeed. The terminal status is recorded for review. A budget failure that leaves the starter scene visible fails the build journey.

Start a guided attempt for any of the eight cards with operator tasks. The command prints the task and acceptance criteria and creates a worksheet with an attempt ID. Carry out the task using the target Studio or the blinded study pack. Finish that same attempt with the completed worksheet and actual evidence:

```sh
python3 UAT/scripts/record.py start save --target-build "$build_id" \
  --environment "$studio_url, macOS, Chromium, 1440x900, official parts"
# Set attempt to the directory printed above.
attempt=UAT/runs/ATTEMPT_ID
python3 UAT/scripts/record.py finish "$attempt" PASS --reviewer QA01 \
  --note 'Original and reopened edited copy checked on disk.' \
  --evidence "$attempt/worksheet.md" --evidence /path/to/reopened.png
```

Use `--headed` to watch the same actions in a browser window. Let the unattended capture finish before interacting. Default viewport is 1440 × 900. The narrow run is 768 × 900 on a desktop browser. Touch input, a platform file picker, and assistive technology each need a run on the relevant device. The default limits are 120 seconds to observe a terminal build state and 45 seconds per render wait. Set `--build-seconds` and `--render-seconds` before the run for another agreed environment. These are harness observation limits. The app’s own timeouts and the time since clicking Build are recorded separately.

## Review and record

1. Copy the attempt directory printed by the runner. Open its entry, progress, unattended and Inspect PNGs as applicable. In the airplane case, compare the generated and reopened views, visible filename and suggested download name. Inspect the actual saved file. Apply the matching [scenario card](SCENARIOS.md). A whole but unfamiliar shape can pass framing and still need a separate recognition study.
2. Record an identified operator’s verdict. An automated pass with pending review stays open. A grid, studs in close-up, clipped wings, misleading document name or a file that opens to the wrong model warrants a failure even when counters and certificates pass. Keep the original attempt on retest.
3. For each new finding, add a numbered item to the [UAT backlog](backlog.md). Put its ID in the review note. For a repeat or retest, append the attempt ID and outcome to the existing item.
4. For manual journeys, use the [observation sheet](templates/observation.md) while watching the user. Attach it and the actual captures or files with the recorder. For a blocker, record the missing prerequisite and last visible state. Use participant codes for human studies and preserve blinding.

```sh
python3 UAT/scripts/record.py review UAT/runs/ATTEMPT_ID FAIL \
  --reviewer QA01 --note 'UAT-001. Whole model visible. Download retained the starter document name.'
python3 UAT/scripts/record.py manual save PASS --target-build "$build_id" \
  --environment 'local Studio, macOS, Safari, 1440x900, official parts' --reviewer QA01 \
  --note 'Original retained. Edited copy reopened after Save.' \
  --evidence /path/to/completed-observation.md --evidence /path/to/reopened.png
python3 UAT/scripts/record.py report
```

The commands above illustrate the format. Enter actual observations. The browser runner exits 0 for completed automated checks, 1 for a journey failure and 2 for an environment blocker. An interrupted attempt can remain `INCOMPLETE`. The report lists every attempt, including pending reviews and retries. Assembly of a release decision uses the required scenario/viewport matrix in the plan.

## Files and evidence

| Path | Purpose |
| --- | --- |
| [PLAN.md](PLAN.md) | Build sequence, acceptance rules, owners and remaining work |
| [SCENARIOS.md](SCENARIOS.md) | Preconditions, user actions, observable outcomes and evidence per journey |
| [catalogue/scenarios.v1.json](catalogue/scenarios.v1.json) & [catalogue/scenarios.v2.json](catalogue/scenarios.v2.json) | Versioned scenario catalogues (`scenarios.v1.json` preserves historical `open.pinned-87-and-fit` non-visual regressions; `scenarios.v2.json` adds `open.calibrated-aircraft-and-fit` on the `111`-part `0.0 LDU`-seated aircraft fixture) |
| [uat_harness/](uat_harness/__init__.py) | Optimization-safe `AssertionRecorder` (`0` Python `assert`s), mechanical-clutch/`.dat` gate & ghosted clutch-isolation overlay (`#18a`), grid-off 6-view WebGL contact sheet & 2D ortho-mask pixel-island detector (`#17`), dual-mode construction filmstrip (`#18b`), 3D expressiveness telemetry (`#19a`), post-verdict advisory VLM unblinding (`#19b`), paired good/bad oracles, read-only legacy importer and offline verifier |
| [scripts/run_browser.py](scripts/run_browser.py) | Six starter browser journeys with screenshots, visible diagnostics, exact BrickLink lot verification and real file operations |
| [../scripts/run_uat_26nov_matrix.py](../scripts/run_uat_26nov_matrix.py) | Full `candidate` / `pr` / `--subset` Chromium + Firefox (`1440×900` & `768×900`) matrix runner emitting `planned_ledger.json`, `run_summary.v2.json` and `uat_26nov_matrix_summary.json` |
| [scripts/verify_evidence.py](scripts/verify_evidence.py) | Offline byte/manifest/PNG-provenance verifier and read-only `25–26 Nov` archive auditor (`--run-dir`, `--import-legacy-corpus`) |
| [scripts/run_race_commissioning.py](scripts/run_race_commissioning.py) | `10×` per-engine critical race commissioning runner + `6` seeded bad-oracle controls |
| [scripts/rehearse_study_and_cleanroom_verify.py](scripts/rehearse_study_and_cleanroom_verify.py) | Blinded study `SYNTHETIC_REHEARSAL` ingestion hygiene check and cold clean-room second-reviewer pack verifier |
| [scripts/record.py](scripts/record.py) | Start and finish guided attempts (validating mandatory artifact roles), record visual reviews and list every attempt |
| [templates/observation.md](templates/observation.md) | Reusable manual task and defect record |
| [templates/native_picker_worksheet.md](templates/native_picker_worksheet.md) | `installed` workstation native OS file-picker before/after SHA-256 worksheet |
| [templates/deployed_origin_checklist.md](templates/deployed_origin_checklist.md) | `deployed` hosted-origin `/api/health` digest reconciliation and session checklist |
| `runs/<UTC>-<scenario>-<unique ID>/` | Local evidence. `result.json` and `artifact_manifest.json` record the environment, steps, byte hashes and automation outcome. PNGs and actual downloads sit beside them. `observation.json` records the operator verdict. |

Run output (`UAT/runs/`) and bulky multi-browser binary evidence archives (`UAT/evidence/`, ~138 MB across historical candidate runs) are ignored by Git to keep open-source repository clones lightweight (`~8 MiB`); the human-readable Markdown summaries remain tracked under `UAT/reports/` while binary evidence packs are archived out-of-tree / attached to release records. Copy selected attempt directories, completed matrices, and defect references into the release’s access-controlled evidence store before cleaning a test workstation. Keep failed and blocked attempts alongside their retests. Exclude credentials, unrelated browser content and identifying participant information.

## Verify a remediated candidate

Use the candidate run directory printed by the matrix command. Every local matrix cell gets its own Studio process and data store by default. The candidate identifier covers the served UI, shipped backend packages and kernel assets. Earlier candidate records retain their original UI-based identifier.

```sh
.venv/bin/python scripts/run_uat_26nov_matrix.py --profile candidate --include-out-of-band-cells --output-dir UAT/runs/candidate
.venv/bin/python UAT/scripts/verify_evidence.py --run-dir UAT/runs/candidate --require-all-satisfied
```

Strict verification of an unfiltered candidate requires both engines, both viewport widths, and the installed, deployed, and moderated cells in the catalogue. Explicit subsets qualify only their selected cells. To publish a fresh Markdown report after recording operator reviews, run the offline verifier with `--report-markdown PATH`. It reads the current observations and rechecks the evidence on disk.

Commissioning records each observed trigger separately from the final outcome. The ten-repetition gate requires all five scenarios on both engines (`100` executions), all triggers and all six seeded controls. The original 27 November run counted passing attempts as triggers. Consult runs made with the remediated barrier for evidence of event order.

## Qualify a Vercel Fluid Compute Deployment (`--profile vercel`)

Use `UAT/scripts/run_vercel_uat.py` to execute the 5 Vercel deployment scenarios (`vercel.showcase-all6-and-edge-cache`, `vercel.sse-stream-build-and-stateless-repack`, `vercel.stateless-pdf-booklet-budget-and-visual-audit`, `vercel.payload-guards-photo-downscale-and-mesh-cap`, and `vercel.security-origin-rate-limit-and-telemetry`) across Chromium and Firefox at `1440×900` and `768×900`, followed by offline evidence verification (`verify_run_directory`):

```sh
# Against live Vercel Production or a Preview URL:
.venv/bin/python UAT/scripts/run_vercel_uat.py \
  --url https://ai-ldraw-mixer.vercel.app \
  --target-build dpl_production

# Optional environment secrets (automatically scrubbed from all evidence JSONs):
#   VERCEL_AUTOMATION_BYPASS_SECRET  -> injects x-vercel-protection-bypass for protected Preview URLs
#   MIXER_UAT_BYPASS_TOKEN           -> injects x-mixer-uat-token to bypass public-demo rate limits

# Local offline rehearsal against an isolated public_demo=True server:
.venv/bin/python UAT/scripts/run_vercel_uat.py --spawn-local-demo --target-build local-demo-rehearsal
```
