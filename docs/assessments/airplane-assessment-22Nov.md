# What does AI-LDRAW-MIXER build from “airplane”?

**Assessment date:** 22 November 2026 · **Version:** 0.6.0 · **Commit:** `19cbae90f13acdb4b3af64e13e977b9d34c7c860`

**The Studio’s initial view did not show a recognizable airplane in a browser reproduction. When the whole exported model is framed in a three-quarter view, I would expect a user to see a crude toy biplane. I would be less confident that they would spontaneously name it from the side or straight ahead.** Two broad wings sit one above the other, with a visible gap and struts between them. From an angle you can also see the narrow body crossing the wings and a raised tail. End-on, the same pieces look like two shelves on posts. The nose is blunt, the tail is small, and there is no distinct propeller, cockpit, pair of wheels or horizontal tailplane to settle the interpretation. Someone picturing a passenger jet would see little resemblance to that particular kind of airplane.

That is a visual judgment from the exported build. Confidence is high about what this revision produced under the settings below. Confidence is lower about what an unprompted viewer would call it. I knew the prompt, and there are no blinded user responses in this assessment.

![Four views of the 87-piece tabletop export. The angled views show two stacked wings crossing a short fuselage. A thin vertical piece appears above the model.](airplane-assessment-22Nov.png)

*The project's four-view renderer, applied to the verified tabletop build using local LDraw part meshes. The panel labels give camera directions. This is a render of the delivered part placements, not an artist’s impression or a browser screenshot.*

## What the Studio actually displayed

**The scale preset changes the answer.** The local Studio job history contains two open-catalog “airplane” submissions at `MEGASTRUCTURE` (job IDs `job-0806e31caeb8` and `job-a248be7ccd28`). Both selected a 28 × 26 × 24 target and stopped at the backend’s 90-second generation limit. Both returned `NO_CERTIFIED_RESULT_WITHIN_BUDGET` with no MPD. The viewport had no new model to draw. The saved open-catalog `CALIBRATED` job (`job-a7754b3c2878`) finished in 8.12 seconds using local Qwen and returned the same 87 part placements, colors and poses as the tabletop assessment export. These records establish the backend outcomes. They do not record the users’ browser frames.

I also submitted “airplane” in a fresh production Studio session using headless Chromium with WebGL, an isolated data directory and the official LDraw library. After initial scene sync, the calibrated job succeeded. The UI reported 87/87 visible bricks, and the scene update logged 87 additions in 223 ms. Ten seconds after completion, with no camera interaction, the screenshot showed a close-up of studs and the grid. There was no whole-airplane silhouette to identify. The viewport updates the individual pieces via `reconcileScene`; it does not call the camera-fitting code used by `SceneManager.loadModel`. This explains how a successful build can appear missing. Some asset requests also returned HTTP 404 during this test, but the screenshot confirms that brick geometry reached the canvas. [Viewport update](../../frontend/src/components/StudioViewport.tsx) · [Initial camera and model fitting](../../frontend/src/core-viewer/three/SceneManager.ts)

![Actual Chromium Studio viewport after the calibrated build. The counter reads 87/87, but only a close-up of grey studs and the grid is visible.](airplane-studio-22Nov.png)

A separate submission immediately after opening a fresh tab returned `STALE_REVISION_CONFLICT`: the initial five-brick scene synced while the job was running. That run kept the starter scene. The frontend also has a distinct `TIMED_OUT` badge for job-status polling. It waits up to 650 polls at 150 ms intervals plus request time and can show the same badge after an unsuccessful HTTP status. Neither the stored Megastructure jobs nor the successful browser reproduction shows evidence of a WebGL render timeout. [Job polling and result application](../../frontend/src/panels/GenerativeArchitectPanel.tsx) · [Backend budget and revision checks](../../src/mixer_architect/coordinator.py)

## What came out of the exact prompt

I supplied the single word `airplane`, no image, mesh or finite kit. The installed combined catalog contained **16,085 part IDs**. Each run used `OPEN_CATALOG` inventory and `FULL_COMPILED_CATALOG` licensing. The Studio and CLI have different foundation defaults, so I checked both. [Studio defaults](../../frontend/src/state/useStudioStore.ts) · [Studio request and budget](../../frontend/src/panels/GenerativeArchitectPanel.tsx) · [CLI build](../../src/mixer_architect/cli.py)

| Run | Foundation and locality | Delivered result |
| --- | --- | --- |
| Studio generation settings, executed through the backend pipeline | Table friction, local only, 90 seconds, up to 3 realizations and 2 refinements | Succeeded on the first candidate and iteration, with 0 model calls. All 87 placements, including colors and poses, matched the tabletop CLI export. |
| Supervised CLI, tabletop | Table friction, local only | 87 pieces, 16 distinct part IDs. Independent CLI verification passed at `COMPLETE_V3_BUNDLE`. Pictured above. |
| Supervised CLI, defaults | Clutched baseplate, local only, baseplate excluded from the bill of materials | 91 pieces, 16 distinct IDs. Independent CLI verification passed at the same level. |
| Supervised CLI, offline control | Clutched baseplate, offline | Succeeded. The certificate was byte-identical to the default CLI certificate. |

These runs showed the same overall design. The differences between the 87- and 91-piece builds had little effect on the measured outlines. The matching local and offline results establish repeatability on the observed provider path. They do not supply independent human judgments or sample alternative designs from a language model.

### Where the resemblance comes from

The router matches “airplane” directly to the `biplane_aircraft` template on procedural Route A. The template gives it a 14-stud span and a 13-stud nose-to-tail envelope. A four-stud-wide fuselage crosses mirrored lower and upper wings. A wedge shapes the nose, a second wedge forms the fin, and a central skid supports the body. The upper wing sits on two struts. Those choices explain both the distinctive biplane outline and its limits. The same keyword branch also handles “airliner” and “glider.” Opening the catalog gives the planner more ways to realize this geometry. It supplies no new instruction to design an airliner or add a cockpit. With a usable local MLX model the synthesizer can select a different macro or emit a freeform design. The recorded providers here were the rule-based synthesizer and deterministic critic. [Intent router](../../src/mixer_architect/router.py) · [Aircraft template](../../src/mixer_architect/dsl/macros/library.py) · [Model selection and fallback](../../src/mixer_architect/dsl/llm_synthesizer.py)

Two details in the delivered model matter more to the viewer than the template description suggests.

- **The intended red fuselage disappears.** The tabletop file has 30 white pieces (color 15) and 57 grey pieces (19 of color 7, 16 of 71 and 22 of 72). There are zero red pieces, although the router requested body RGB (180, 35, 30). The white upper wing stands out, but the grey nose and tail are harder to distinguish from the supports. The prompt required no particular color.
- **The antenna visibly floats.** I cross-checked this against the tabletop MPD independently of the four-view camera. Applying the exported Type 1 transforms to the local part-file triangles puts the lowest visible point of antenna `3957b.dat` at 213 LDraw units above the ground. The highest point on any other piece is 127.6. That leaves an 85.4-unit vertical gap, over ten plate heights. The CLI verifier still passed its geometry, static-mechanics and MPD round-trip checks and reported physical validation as `UNKNOWN`. Its modeled checks did not catch this visible separation. [Mesh loading and presentation renderer](../../src/mixer_architect/verification/dual_renderer.py) · [Artifact verification](../../src/mixer_architect/verification/final_artifact_gate.py)

## How closely do the bricks follow the intended shape?

I compared masks from the exported assemblies against the continuous, full-size biplane template. Each pair used the same camera and scale. Silhouette intersection-over-union (IoU) measures the shared foreground area divided by the area occupied by either silhouette. A value of 1 means the outlines overlap perfectly in that view. It does not measure whether a person recognizes what either outline depicts. [CSG compiler](../../src/mixer_architect/dsl/csg_compiler.py) · [Measurement renderer](../../src/mixer_architect/verification/dual_renderer.py)

| View (azimuth, elevation) | Tabletop, 87 pieces | Clutched, 91 pieces |
| --- | ---: | ---: |
| Front (180°, 12°) | 0.882 | 0.889 |
| Side (90°, 12°) | 0.927 | 0.916 |
| Near overhead (180°, 89°) | 0.962 | 0.966 |
| Three-quarter (215°, 32°) | 0.923 | 0.934 |
| Opposite three-quarter (35°, 28°) | 0.957 | 0.956 |

The high side-view score is especially revealing. The bricks reproduce the template’s side outline closely even though that view gives a viewer little evidence of wingspan. Likewise, the slender floating antenna costs relatively few silhouette pixels despite drawing the eye. The template’s colors, the arrangement of visible surfaces inside the outline, and the viewer’s expectation of an airplane all fall outside this metric.

**Measurement method.** I compiled the router-selected DSL, applied `build_exact_ldu_adaptive_target` to obtain the shifted vertices, and reconstructed each assembly from its certificate. All 87 and 91 placements respectively had a local official DAT file according to the renderer’s provenance check. For each assembly I centered the camera on the combined target and rendered-part bounds, setting its scale to 115 divided by the greatest vertex distance from that center (256 × 256 pixels). This keeps the antenna in frame and avoids independently aligning or resizing the two masks. I called `render_mesh_measurement_view` and `evaluate_measurement_reprojection` directly for every row. The target is the template body mesh. The planner attaches the antenna as a separate landmark. The renderer simplifies part meshes, so these values apply to this renderer and framing.

## What the existing success signals establish

| Signal | What it tells us for “airplane” |
| --- | --- |
| `SUCCEEDED` and a verified bundle | The exact prompt yields **zero hard semantic predicates**. An empty set receives a pass fraction of 1.0. A certified open-catalog candidate can end the search immediately. There is no required check for wings, tail, cockpit or aircraft identity. [Semantic checks](../../src/mixer_architect/verification/semantic_checks.py) · [Candidate selection](../../src/mixer_architect/planner/portfolio_search.py) · [Route A completion](../../src/mixer_architect/workflows/route_a_workflow.py) |
| Visual critic | With no VLM call, the advisory score is **0.92 for any nonempty reconstructed assembly**. The optional VLM sees the prompt and its score is advisory. Neither supplies a calibrated probability that a viewer will say “airplane.” [Critic implementation](../../src/mixer_architect/verification/vqa_critic.py) |
| Aircraft coverage in Phase E1 | Five aircraft-themed prompts occur among 40 mixed subjects and inventories. None is exactly “airplane.” The test counts successful exports and requires 85% across all 40. Even if all five aircraft failed, 35/40 would pass. It collects no recognition labels. [Phase E1 test and assertions](../../tests/architect/test_phase_e1_open_domain_and_submodel_edit.py) |
| Published release benchmarks | MARC-2’s 47/50 measures architectural predicate success. MARC-4 compares models generated from meshes or images with their source geometry or masks. Neither benchmark measures free naming of an airplane generated from text. [Benchmark definitions and results](../../benchmarks/INDEX.md) |

## What would establish user recognition?

Show the exact export in the Studio’s ordinary starting view to people who have not seen the prompt. Mix it with similarly sized brick models of other subjects, randomize order, hide names and badges, and ask **“What is this?”** before revealing any choices. Predefine “plane,” “airplane,” “aeroplane” and “biplane” as aircraft-category hits. Retain verbatim answers so that “biplane,” “jet,” “shelves” and “unsure” remain distinguishable. Use a separate randomized group for a rotatable view to measure what rotation adds without teaching the answer on the first exposure.

Report the number of correct first responses over all viewers in each condition, with a binomial confidence interval, plus the most frequent alternative labels. Then reveal the prompt and ask how closely the object matches the airplane each person pictured. Those two questions distinguish **recognizing a biplane** from **getting the airplane one expected**. Until that test is run, the defensible finding is strong outline agreement with a simple biplane template and plausible, view-dependent recognition by a user.

## Reproduce the exports

Run from the repository root with the project environment installed. The tabletop example uses the same foundation as the Studio. The local LDraw library supplies official part meshes for the figure and measurements.

```sh
out=$(mktemp -d)
tool=.venv/bin/ai-ldraw-mixer
"$tool" build --prompt airplane --output "$out/local.mpd"
"$tool" build --prompt airplane --offline --output "$out/offline.mpd"
"$tool" build --prompt airplane --foundation TABLE_FRICTION_ONLY --output "$out/table.mpd"
"$tool" verify "$out/local.mpd"
"$tool" verify "$out/table.mpd"
shasum -a 256 "$out/local.cert.json" "$out/offline.cert.json"
```

The matching clutched-baseplate certificate SHA-256 in this assessment was `92b14c1476bafa9b3f5d192d788d91bcf39c20ee90aab67252989f29f1e785c9`. The bundle’s `active_providers` field identifies the generation and critic paths on another installation.
