# Implementation Plan — Brick Building Instructions (PDF Booklet and Parts List)

- **Document ID:** `brick-building-instructions-implementation-plan`
- **Date:** 2026-12-16
- **Status:** **IMPLEMENTED AS BETA** (2026-12-17), except the printed-page check in Gate I0/I5, the BrickLink upload in Phase 4 and the build study in Phase 7, which need people. See [Results](#9-results).
- **Baseline:** `ai-ldraw-mixer` `v0.8.1`, code as of `af00b3b` plus the BrickLink colour fix (`d137178`)
- **Research behind this plan:** [`brick-building-instructions-analysis.md`](../../research/brick-building-instructions-analysis.md)

---

## 1. Goal

A user with a verified model clicks **Export instructions** and gets a PDF they can build from: a cover, the required parts, numbered steps in the familiar visual style, and the finished model.

**In scope for the first release**

- Verified generated models, up to 300 parts.
- A build order designed for people, with sub-assemblies and turn-overs where the model needs them.
- A landscape screen PDF and a white-background print PDF (A4 or Letter).
- A parts list in the booklet that matches the BrickLink and Rebrickable exports.
- The Studio button, an API and a `--plan-only` command-line option.

**Out of scope for the first release**

- Imported or hand-edited models without a full certificate.
- PDF export from the command line, which needs a headless browser.
- Booklet imposition, bleed and CMYK.
- Moving parts, flexible parts and stickers.
- Spoken or braille output. The data model leaves room for it.

---

## 2. What the planning spike proved

The analysis left one large unknown: can a *human* build order be found automatically and still be certified? A read-only spike answered it on the 48 bundles from the 15 December UAT run. [Appendix A](#appendix-a--spike-method-and-limits) has the method.

| Approach | Result over 48 models |
|---|---|
| Today's certified order | Up to 26 loose clusters on the table; median 12 |
| Build the base upside down, then turn it over once | Certified on only 5 |
| Grow one piece outward, adding parts from above **or** below | A complete order for 35; 34 of those certified |
| The same, splitting off a sub-assembly when stuck | **A complete order for all 48**, with 0 to 2 sub-assemblies |

- **Speed:** at most 1.3 seconds of search per model with sub-assemblies, and at most 1.5 seconds for the kernel to check an order.
- **Turn-overs:** a median of 3 and a maximum of 8 in the 35 single-piece orders.
- **Certification:** the main assembly passed the kernel on 45 of 48, and every sub-assembly passed. The three failures are models `07`, `17` and `32`. Model `07` passed in an earlier run that started from a different brick, so trying more starting points should help.

**What this changes.** The analysis placed sub-assemblies and turn-overs after the first booklet. The spike shows they cannot wait. When every part was pressed on from above, none of the 48 models stayed in one piece from start to finish. Both features move into the first release.

---

## 3. Decisions

### 3.1 Decisions this plan makes

| # | Decision | Reason |
|---|---|---|
| D1 | Grow the model as **one held piece**, adding from above or below, and split off sub-assemblies only when stuck. | The only approach that covered all 48 models |
| D2 | Keep `InstructionPlan` as a **separate artifact**. Never write `0 STEP` into the certified `.mpd`. | Changing those bytes breaks every bundle digest |
| D3 | The plan is checked by an **independent verifier** that cannot import the planner. | Matches the repo's fail-closed pattern (`Gate Y5`) |
| D4 | Draw step images **in the user's Studio tab**, in a separate offscreen scene. | No new dependency, and the booklet matches the viewer |
| D5 | Lay out the PDF on the server with **Typst**. Numbers, boxes and text are real PDF content; only model images are pictures. | Apache-2.0, one wheel, accessible tagging, repeatable output |
| D6 | One orthographic camera, 35° up and 35° around, held for a whole assembly. | Measured on an official booklet; fewest view changes |
| D7 | **Fail closed.** No booklet is produced from a plan that does not pass its checks. | An instruction error wastes a person's evening |

### 3.2 Decisions needed from the owner

The implementation follows the recommendations below. Each can still be changed.

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| Q1 | Should Typst be a core dependency? Its wheel is 30 to 37 MB. | Yes, so the button works after `uvx ai-ldraw-mixer`. The alternative is an `instructions` extra. | Phase 5 |
| Q2 | May a step assume the builder is **holding** the model? | Yes. The single-piece method depends on it, and it is how people build. The booklet says so once at the start. | Phase 1 |
| Q3 | Who is the default reader? | Adults at standard density: 3 to 4 parts per step | Phase 2 |

**On Q2.** The kernel checks a held piece as if its first brick were fixed in place. Eight of the 48 models are too wide for that, so their bottom course may also rest on the table, and the plan records it (`main_support`). That is weaker than today's free-standing guarantee. The existing certificate is unchanged and still covers the finished model on the table.

---

## 4. Design

### 4.1 Flow

```mermaid
flowchart LR
  B["Verified bundle<br/>.mpd + .cert.json"] --> S["sequencer.py<br/>order + sub-assemblies"]
  S --> G["step_grouping.py<br/>steps, stages, views"]
  G --> P["InstructionPlan (JSON)"]
  P --> V["instruction_plan_verifier.py<br/>independent checks + kernel"]
  V -->|pass| R["Studio offscreen renderer<br/>step images, thumbnails, visibility"]
  V -->|fail| X["Clear reason, no booklet"]
  R --> Q["Visibility check on real geometry"]
  Q --> T["Typst layout"]
  T --> D["booklet.pdf"]
```

### 4.2 New and changed files

| File | Purpose |
|---|---|
| `src/mixer_architect/instructions/build_model.py` | The certified model, with each part matched to its `.mpd` instance ID |
| `src/mixer_architect/instructions/contracts.py` | `InstructionPlan` and its parts (Pydantic, `extra="forbid"`) |
| `src/mixer_architect/instructions/sequencer.py` | Build order and sub-assembly splitting |
| `src/mixer_architect/instructions/held_certifier.py` | Kernel check for each candidate order |
| `src/mixer_architect/instructions/step_grouping.py`, `visibility.py` | Steps, stages, views, density settings |
| `src/mixer_architect/instructions/drawing.py` | Every camera, frame and scale, sent to the Studio as drawing jobs |
| `src/mixer_architect/instructions/service.py`, `stepped_mpd.py` | Entry point; stepped LDraw copy |
| `src/mixer_architect/instructions/parts_list.py` | One parts list shared by the booklet and the existing exports |
| `src/mixer_architect/instructions/booklet.py` | Typst data preparation and compile |
| `src/mixer_architect/assets/instructions/` | Typst template, icons and an open-licence font. Already covered by the `assets/**/*` package rule. |
| `src/mixer_architect/verification/instruction_plan_verifier.py` | Independent checks |
| `src/mixer_architect/kernel_adapter.py` | Add `build_place_subassembly_step()` and `certify_trace()` |
| `src/mixer_studio_server/routes_instructions.py` | API |
| `frontend/src/core-viewer/three/instructionStepRenderer.ts` | Offscreen drawing and visibility measurement |
| `frontend/src/panels/InstructionExportDialog.tsx` | Options, progress, errors |

Only `kernel_adapter.py` may import `topo_brick.kernel`. Keep new modules under about 600 lines. Do not add state to `useStudioStore.ts`, which is at 748 of its 800-line limit.

### 4.3 The plan artifact

```text
InstructionPlan
  schema_version, planner_version
  source:      mpd_sha256, certificate_sha256, scene_revision
  options:     density, page size, theme
  assemblies:  [main, then each sub-assembly]
     id, title, repeat_count, camera_quarter_turn
     steps: [
        number
        kind:          ADD_PARTS | ATTACH_SUBASSEMBLY
        instance_ids:  brick instance IDs from the .mpd
        lots:          [part, colour, quantity]
        pressed_from:  ABOVE | BELOW
        turn_over:     true when the side differs from the previous step
        subassembly_id, arrows, notes
     ]
  stages:      [title, first step, last step]
  parts_list:  [lots with names and export numbers]
  checks:      results from the verifier
```

The same inputs must always give byte-identical JSON. Sort every collection, and use no clock or random values.

### 4.4 API

| Method and path | Does |
|---|---|
| `POST /api/instructions/plan` | Takes a verified bundle (zip or unpacked) plus options, and verifies it again. Returns a checked plan with drawing jobs, or a reason. |
| `PUT /api/instructions/{plan_id}/images/{image_id}` | Receives one PNG from the Studio |
| `POST /api/instructions/{plan_id}/pdf` | Checks that every image is present and no hidden part lacks an arrow, then returns the PDF |
| `GET /api/instructions/{plan_id}/stepped.mpd` | Returns the stepped LDraw copy |

Uploading images one at a time keeps each request well below the 36 MiB body limit. Plans and images expire like existing uploads (`UploadMediaStore`). These routes need the same authentication and origin checks as `/api/architect`.

---

## 5. Phases

Each phase ends with a gate. Do not start the next dependent phase until its gate passes.

### Phase 0 — Settle the unknowns

1. **Freeze the test corpus.** `UAT/runs/` is git-ignored, so the spike models are not in the repository. Copy 12 representative bundles (about 20 KB each) to `tests/fixtures/instruction_corpus/`. Include the three certification failures, an airliner, a robot, the bus, the pickup and the largest castle. Keep the full 48 for a local benchmark.
2. **Try line weight on paper.** Print one step two ways, using a model with black, dark grey, dark blue and dark red parts:
   - ordinary one-pixel edge lines at 150 pixels per inch with antialiasing, which print at about 0.5 pt;
   - thick-line geometry at 300 pixels per inch.

   Official step images in the booklet inspected were 150 pixels per inch, so the simpler option may be enough.
3. **Try Typst.** Compile a 100-step dummy booklet on macOS and Linux. Record time, file size, whether a repeated image is stored once, and whether two runs give identical bytes.

**Gate I0:** the corpus is committed, one line method is chosen from a printed page, and the Typst measurements are written into this plan.

### Phase 1 — Build order

1. Build the connection graph from `matched_port_pairs`, and "blocked from above" and "blocked from below" tables from part boxes.
2. Search forward from several starting parts. Each choice must:
   - attach to the piece already built;
   - have a clear path from above or below;
   - leave every remaining part reachable, so nothing becomes trapped.

   Prefer staying on the same side, then the nearest layer, then the nearest part.
3. When the search is stuck, turn each leftover connected group into a sub-assembly if it can slide in as a unit. Solve it the same way, to a depth of 2.
4. Score complete orders by fewest sub-assemblies, then fewest turn-overs, then shortest distance between consecutive parts. **Require the main assembly to be the largest one.** In the spike, the pickup came out as a 4-part core with a 111-part "sub-assembly", which is backwards.
5. Certify candidates in score order and keep the first that passes. The kernel accepts only single parts inside a sub-assembly's trace, so check in two parts:
   - each held assembly on its own, part by part;
   - an outer trace that joins the finished assemblies.

   The spike did not test the joins, so do this early.
6. If nothing passes within 10 seconds, return a reason that names the parts involved.

**Tests:** every part placed exactly once; one connected piece after every step inside each assembly; identical output from two runs; no import of `topo_brick.kernel` outside the adapter.

**Gate I1:** all 48 corpus models produce a certified plan, joins included, or the exceptions are listed here with a cause. The 12 fixtures run in CI in under 60 seconds in total.

### Phase 2 — Steps, stages and views

1. Group consecutive parts into steps. Start a new step when any limit is reached, when the side changes, or when a sub-assembly is attached.

   | Density | Parts per step | Part types per step |
   |---|---|---|
   | Beginner | 2 | 2 |
   | **Standard** | **4** | **3** |
   | Expert | 8 | 4 |

2. Never put a part and another part that hides it in the same step. Keep mirrored pairs together when the limit allows.
3. Choose one of four quarter-turn cameras per assembly: the one whose worst-hidden new part is most visible. Estimate this from part boxes in Python.
4. If a new part is under 35% visible, first move it to its own step, then add an arrow showing it lifted away.
5. Divide the main assembly into stages of 50 to 85 parts, ending at a layer change or a sub-assembly join.
6. Detect identical sub-assemblies by part, colour and relative position, and show them once with `2x`. Draw mirrored ones in full.

**Gate I2:** on the corpus at standard density, no step exceeds its limits. By the box estimate, no more than 3% of new parts are under 25% visible (today's order: 3.1%), and each part under 35% has its own step or an arrow.

### Phase 3 — Independent checks

`instruction_plan_verifier.py` rebuilds the model from the certificate and rejects a plan unless:

1. the source digests match the bundle;
2. every instance appears in exactly one step, and the step lots add up to the parts list;
3. each step attaches to what came before;
4. the kernel passes the order rebuilt from the plan itself, not from planner data;
5. density and visibility limits hold, or the step has an arrow;
6. turn-over flags match the change of side.

Add the file to `verifier_files` in `test_y5_kernel_contract_and_restart_recovery.py` in the same commit.

**Gate I3:** a good plan passes, and eight tampered plans are each rejected for the right reason: a missing part, a duplicated part, swapped order, wrong digest, wrong count, floating part, removed turn-over flag, and oversized step.

### Phase 4 — Parts list

1. Move the counting in `export_bom_endpoint` into `parts_list.py`, so the booklet, XML and CSV share one source.
2. Read names from the LDraw part files, following `~Moved to` redirects. Use the compiled catalogue title when the library is missing.
3. Resolve BrickLink part numbers from each part's `!KEYWORDS`. Mark each row `confirmed`, `assumed same number` or `unresolved`, and use the confirmed number in the XML.
4. Show a colour name beside every swatch.
5. Sort by colour, category, size, then part number. Add a length label to long plates, bricks and tiles.
6. In kit mode, mark parts the user does not own.
7. Upload one exported XML file to a real BrickLink account, by hand, and remove undocumented tags if they cause trouble.

**Gate I4:** totals match between booklet, XML, CSV and model on the whole corpus. `3070b`, `3069b`, `3040b` and `59900` export with their listed BrickLink numbers.

### Phase 5 — Drawing and layout

**Step images** (`instructionStepRenderer.ts`)

1. Copy the needed parts into a separate scene so the live view never changes or flickers. Share geometry; give materials their own copies.
2. Use flat colours, dark edge lines, no shadows and blank studs. Lighten black parts to dark grey and give them light edges. Choose a light or dark edge per colour for at least 3:1 contrast. LDraw's default is about 1:1 on Dark Blue and Dark Red.
3. Hold one scale per assembly. For steps pressed from below, draw the model turned over.
4. Outline new parts by drawing them into a mask and tracing its edge. Choose red, yellow or green per booklet, whichever contrasts best with the model and page.
5. Measure real visibility from the same mask and return it with each image. The server rejects a step that is under the limit and has no arrow.

**Layout** (Typst)

1. Cover, parts summary, steps, finished model, full parts list, then a credits page.
2. Two steps per page, or one when the image needs the room. The model sits in the same place in both columns. The parts box is at the top-left with a fixed width, and the step number is under it.
3. Draw sub-assemblies in a bordered box that shows the finished piece first, with their own small step numbers. Attach them in a separate step.
4. Show a turn-over icon whenever the side changes.
5. Use our own icons, colours and font. No LEGO logo, minifigure or LEGO typeface.
6. Print an honest status line: "Digitally checked. Not physically built." Add a small-parts notice, the trademark notice from `THIRD_PARTY_NOTICES.md`, and an LDraw credit.
7. Set document language, bookmarks per stage, and alternative text built from the plan.

**Gate I5:** two exports of one plan with the same images give identical PDF bytes; a 100-step booklet is under 25 MB; all text is selectable; and a person can tell black, dark grey, dark blue and dark red apart on a printed page.

### Phase 6 — Studio, API and command line

1. Add **Export instructions** to `DocumentBar`, enabled only when the model is verified. Explain why when it is disabled.
2. The dialog offers density, page size and screen or print style. It shows progress as steps are drawn, and can be cancelled.
3. If the scene changes during export, stop and say so. Compare `sceneRevision` and `documentEpoch` before and after.
4. Add `ai-ldraw-mixer instructions model.mixer.zip --plan-only -o plan.json`.
5. Let the existing step slider follow the plan when one exists.
6. Offer a separate stepped `.mpd`, named `<stem>.instructions.mpd` and clearly not the certified file. Use `0 STEP` and `0 ROTSTEP ... ABS` only. Open it once in LPub3D and BrickLink Studio.

**Gate I6:** a Playwright journey in Chromium and Firefox generates a model, exports a PDF, and confirms its page count and part totals. Cancelling and editing during export leave no partial file.

### Phase 7 — Prove that people can build from it

1. Print three booklets: a small piece of furniture, an aircraft with turn-overs, and a robot with two sub-assemblies.
2. Ask at least three people who have not seen the models to build them with real bricks and no help. Record time, errors and hesitations for each step.
3. Adjust density, visibility limits and layout from what they did, then repeat with the worst step types.
4. Extend [`usability-study-protocol.md`](../../assessments/usability-study-protocol.md) with this task. Report it as `UNMEASURED` until it is done.

**Gate I7:** every participant finishes at least one model unaided, and no step defeats two people in the same way. The feature may ship as "beta" after Gate I6, and drops the label after Gate I7.

---

## 6. Order of work

```mermaid
flowchart LR
  P0["0 Unknowns"] --> P1["1 Build order"]
  P1 --> P2["2 Steps and views"]
  P2 --> P3["3 Checks"]
  P0 --> P4["4 Parts list"]
  P0 --> P5a["5a Step drawing"]
  P3 --> P5b["5b Layout"]
  P4 --> P5b
  P5a --> P5b
  P5b --> P6["6 Studio and API"]
  P6 --> P7["7 People"]
```

Phases 4 and 5a do not depend on the planner, so they can go ahead at once. Phase 4 also improves today's exports on its own.

---

## 7. Risks

| Risk | Likelihood | Response |
|---|---|---|
| Sub-assembly joins fail certification | Medium, untested | Tested early in Phase 1; try other starting parts and splits |
| Certified orders are still awkward by hand | Medium | Phase 7 measures it. Turn-overs and distance are already in the score. |
| New model types get stuck | Medium | Fail with named parts. Add each failure to the corpus. |
| Output differs between graphics cards | Medium | Compare counts and visibility in tests, not pixels. Only PDF assembly is byte-checked. |
| Typst makes installation too large | Low | Switch to an optional extra (Q1) |
| Parts not made in the chosen colour | High today | Out of scope here. The booklet warns that colours may vary. Needs part-and-colour data whose terms must be read first. |

---

## 8. Definition of done

- Gates I0 to I6 pass.
- `ruff`, the full `pytest` suite, Vitest, the frontend build and `verify_wheel_closure.py` pass.
- `THIRD_PARTY_NOTICES.md` lists Typst and the font.
- `.kb/architecture/system-design.md`, `.kb/architecture/data-model.md`, `.kb/product/primary-use-cases.md`, `README.md`, `CHANGELOG.md` and the folder indexes are updated.
- This plan is moved to [`archive/`](INDEX.md) with its results filled in.

---

## 9. Results

Measured on 2026-12-17 on the 48 models from the 15 December UAT run, unless noted.

| Gate | Result |
|---|---|
| I0 Unknowns | **Partly met.** 12 fixtures are in `tests/fixtures/instruction_corpus/`. Typst laid out a 100-step dummy booklet in under 0.1 s, stored a repeated picture once, and gave identical bytes twice (macOS only; Linux not tried). Lines are about 2 pixels at 300 ppi, which is 0.5 pt. **No page has been printed.** |
| I1 Build order | **Met.** All 48 models get a certified order, with every sub-assembly join included: 40 with one brick held, 8 also resting on the table. The slowest (278 parts) takes about 10 s. |
| I2 Steps and views | **Met.** No step exceeds its limits. 2.7% of new parts are under 25% visible by the box estimate, and each part under 35% has its own step and an arrow. |
| I3 Independent check | **Met.** Ten kinds of damaged plan are rejected for the right reason, and a wrong order is rejected by the kernel alone. |
| I4 Parts list | **Met in software.** Booklet, XML, CSV and model agree on the 12 fixtures, and the four part numbers export correctly. **No list has been uploaded to BrickLink**, so the undocumented tags are still there. |
| I5 Drawing and layout | **Partly met.** Repeat exports are byte-identical. The 91-step castle is 58 pages and 10 MB. Text is real and tagged. **Telling dark colours apart on paper has not been checked.** |
| I6 Studio, API, command line | **Met.** Chromium and Firefox both export, cancel cleanly, and stop when the model is edited. The stepped `.mpd` has not been opened in LPub3D or BrickLink Studio. |
| I7 People | **Not started.** The protocol is Part 3 of the [study protocol](../../assessments/usability-study-protocol.md). |

**What turned out differently**

- **The live viewport shows models mirrored.** It flips one axis, so lettering on a part reads backwards. Step pictures therefore use their own scene in true orientation, and decision D4's "the booklet matches the viewer" holds for parts and colours but not for left and right.
- **The server decides the cameras.** Python sends complete drawing jobs, so the estimate and the picture cannot drift apart.
- **The Studio can add an arrow.** If the real geometry hides a part that the box estimate thought was visible, the Studio draws it lifted with an arrow and says so. This happened in 21 of the 563 steps drawn for the 12 fixtures.
- **Verifying a large bundle takes longer than planning it** (22 s for the castle). The export sends the unpacked files so this happens once.
- **No exported model used a repeated sub-assembly.** The two robot arms are mirror images, so they are drawn in full.
- **Live visual UAT (2026-12-18, `V1`–`V5`).** Auditing 8 exported booklets (`215` rasterized pages across `Route A` templates and unseen `Route B` Photo-to-Brick 2.5D sculptures) confirmed `100%` part conservation and dark-colour 3D separation (`Black`, `Dark Bluish Gray`, `Dark Blue`, `Dark Red`), and prompted five refinements: selective occluded-part lifting on multi-part `ADD_PARTS` steps (`V1`), rigid sub-assembly lifting with visible-rim / top-press arrow anchoring (`V2`), contiguous inner-before-outer booklet page layout for depth-2 nested sub-assemblies (`V3`), forwarding finite coloured kit `owned` quantities from the Studio UI and bundle ledgers (`V4`), and a two-column `What you need` colour summary above `12` colours (`V5`).

---

## Appendix A — Spike method and limits

**Method.** Each bundle was rebuilt with `reconstruct_assembly_from_certificate_strict()`. Connections came from `matched_port_pairs`, and blocking from part boxes. The search ran forward from up to 16 starting parts, trying at most three choices at each point within a fixed budget. Orders were checked with `TopoBrickKernel.certify(verify_prefix=True, verify_insertion=True)`.

**Limits**

- The spike code was temporary and is not in the repository. Phase 1 writes it properly, with tests.
- Joins between a sub-assembly and the main assembly were checked for a clear path but not certified.
- Blocking was checked only upward and downward, not sideways.
- The held check fixes the first brick in place. It does not model hand strength or access.
- Many of the 48 models share a template, so they are fewer than 48 independent designs.
- No images, PDF or physical build were produced.
