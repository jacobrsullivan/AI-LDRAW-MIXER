# Brick Building Instructions: Analysis for a PDF Instruction Booklet Feature

**Project:** `AI-LDRAW-MIXER`
**Date:** 2026-12-16
**Code read:** `main @ af00b3b`
**Status:** Research and recommendation. Nothing here is implemented.
**Related:** [`primary-use-cases.md`](../../.kb/product/primary-use-cases.md) (use case 1 already promises "step-by-step instructions") · [`mixer_architect-system-design.md`](../architecture/mixer_architect-system-design.md) · [`issue-18` plan](../plans/archive/issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md)

**How to read the evidence.** Web claims are linked. A dagger (†) marks a claim seen only in search-result text because the page could not be opened; check it before relying on it. "Measured" means it was run or measured for this document. "Judgement" means it is a recommendation, not a finding.

---

## 1. Summary

**The feature is feasible, and most of the hard inputs already exist.** The project has exact part positions, a connection graph, a certified placement order, real part geometry with edge lines, and a parts export. What it lacks is the thing that makes a booklet usable: an order and a grouping designed for a person.

Four conclusions drive the rest of this document.

1. **The main work is planning steps, not producing a PDF.** The certified order is correct for physics but poor for people. Measured across 48 recent models, the median model has 12 unconnected clusters of bricks sitting on the table at some point in its build.
2. **The recognisable look comes from a small, strict set of rules.** These are a fixed parts box, a large step number, one steady camera angle, black edge lines, an outline around new parts, and very few arrows. They are listed with measurements in section 2.
3. **Build it on the existing Three.js viewer.** Plan the steps in Python, draw the images in the Studio's own renderer, and lay out the PDF with Typst. LPub3D is the only free command-line alternative found, and it cannot create steps.
4. **The parts list had a defect, now fixed.** The BrickLink export sent the wrong colour when a colour had no mapping, so brown was exported as green. It affected 25 of the 48 models measured (section 5.3).

**Recommended first release:** a landscape PDF with a cover, a parts list, numbered steps with parts boxes and outlined new parts, and a finished-model page, for models of up to about 150 parts. Sub-assembly boxes, model rotation and print imposition come next.

---

## 2. The look: what makes a page read as building instructions

### 2.1 What was examined

Four current official booklets from lego.com were rendered and measured: [40762](https://lego.com/cdn/product-assets/product.bi.core.pdf/6560443.pdf), [40761](https://www.lego.com/cdn/product-assets/product.bi.core.pdf/6572618.pdf), [40757](https://lego.com/cdn/product-assets/product.bi.core.pdf/6548404.pdf) and the Technic sheet [30735](https://www.lego.com/cdn/product-assets/product.bi.core.pdf/6610677.pdf). The first three share one template, and the figures below come from them unless noted.

This is a small sample. It contains no 4+, DUPLO, large 18+ or large Technic booklet. LEGO publishes no style guide and calls its current process a business secret ([LEGO history](https://www.lego.com/en-us/history/articles/d-lego-building-instructions-through-time)).

### 2.2 Page anatomy

```text
+------------------------------------------------------------+
| +--------------------+       |  +--------------------+     |
| | [part]   [part]    |       |  | [part]             |     |   Parts box: fixed
| |  1x       2x       |       |  |  4x                |     |   width and corner
| +--------------------+       |  +--------------------+     |
|  12                          |   13                        |   Step number: large
|                              |                             |
|          ______              |          ______             |
|         /     /|  <- new     |         /  ^  /|            |   Model: same camera,
|        /_____/ |     parts   |        /__|__/ |            |   scale and position
|        |     | /     outlined|        |     | /            |   in both columns
|        |_____|/              |        |_____|/             |
|                              |                             |
| 24  ======O--------------------------------------------    |   Progress bar
+------------------------------------------------------------+
```

| Element | Observed convention | Why it helps |
|---|---|---|
| Parts box | Top-left of the step. About 54 mm wide in all three booklets, whatever the page size. Height grows with content. | The reader never has to look for it. |
| Quantity | `1x`, `2x`, always shown, small, below-left of the part | Tells the reader when they have collected everything |
| Part images | Same camera and shading as the model, at one constant scale of about 45% of real size | Size can be compared by eye |
| Step number | About 6.4 mm high, light weight, directly under the parts box, no word "Step" | Keeps the reader's place |
| Steps per page | One or two numbered steps. Never more in this sample. | Avoids losing place |
| Two-step pages | Model at the identical position in both columns | The eye can flick between them and see the change |
| New parts | Thin outline around the new group. Red, yellow or green, chosen per booklet. One booklet has none. | Answers "what changed?" |
| Earlier parts | Full colour, not dimmed | Colour stays usable as a cue |
| Arrows | Thin and straight. Only where the position or direction is not obvious. | They stay meaningful because they are rare |
| Sub-assembly | White box with its own small step numbers, joined to the target by an elbow line | Separates "make this" from "attach this" |
| Repeat | `2x` beside the sub-assembly | Used only for identical copies. Mirrored pairs are drawn in full. |
| Rotation | Icon of two circular arrows, beside the model | Warns that the view has changed |
| Length aid | Circled stud length on axles, with a 1:1 drawing at the page foot | Stops wrong-length errors |
| Progress | Thin bar along the bottom of the spread | Motivation and orientation |
| Words | None on building pages | No translation needed |

Background colour varies by product line. The three matching booklets use a flat mid-grey of about `#899093`; the Technic sheet uses light grey.

### 2.3 Drawing style

- **Camera.** On the page measured, the view is about 35° above horizontal and turned about 35°. It is very close to orthographic, with about 3% scale change across an 8 × 6 plate.
- **Edges.** Thin, even black lines on every part boundary, including seams between neighbours. There are no cast shadows, and each face has one flat tone.
- **Studs.** Stud sides are near-black on coloured parts, which makes studs easy to count.
- **Black parts.** Drawn as dark grey (about `#2C2C2C`) with *light* edge lines. This one exception is what keeps black assemblies readable.
- **Realism is avoided on purpose.** LEGO says its simplified style makes colours and shades easy to tell apart ([LEGO history](https://www.lego.com/en-us/history/articles/d-lego-building-instructions-through-time)).

### 2.4 Page order

Cover, sorting and bag guidance, bag opener, figures, numbered steps with repeated bag openers, finished model, parts inventory, then back matter. The inventory shows each part, its quantity and its LEGO element number, roughly grouped by colour.

### 2.5 How the conventions developed

Step density has fallen sharply, so "more steps, fewer parts" is the modern expectation.

| Set | Year | Pieces | Steps | Pieces per step |
|---|---|---|---|---|
| 323 Train | 1964 | 253 | 6 | about 42 |
| 6054 Forestmen's Hideout | 1988 | 201 | 23 | about 9 |
| 40567 Forest Hideout | 2022 | 258 | 52 | about 5 |
| 40761 and 40757 (measured) | 2025 | 175 and 204 | 59 and 68 | about 3 |

The first three rows come from [BrickNerd](https://bricknerd.com/home/how-lego-instructions-have-changed-over-time-a-forest-of-discovery-10-17-22), which also dates the per-step parts box to about 2003. Not everyone likes the trend: some adult builders find one-part steps tedious ([Brickset comments](https://brickset.com/article/110723/the-simplification-of-the-lego-building-experience-what-s-up-with-that)). That argues for a density setting rather than one fixed value.

---

## 3. The order and flow of assembly

### 3.1 How professionals decide it

LEGO's instruction team starts once the model is final. It then chooses the steps, the pieces per step and the viewing angle by building the model many times with real bricks ([LEGO help](https://www.lego.com/en-us/service/help-topics/article/how-we-design-our-building-instructions)). No numeric rules are published.

The patterns observed in the booklets are consistent:

1. **Start with a base.** The first step is tiny, about two parts, and gives everything else something to attach to.
2. **Work upward in layers, sweeping around the model.** Consecutive steps add neighbouring parts.
3. **Keep one connected object.** New parts attach to what is already built.
4. **Structure first, detail last,** within each stage.
5. **Break into stages.** These booklets have roughly 50 to 85 parts per bag, and each stage ends with something recognisable, such as finished walls or a roof.
6. **Use a sub-assembly** when a section repeats, is built in a different orientation, or would be awkward to reach in place.
7. **Rotate rarely.** The three booklets rotate the main model 4 times in 41 steps, 2 in 59 and 4 in 68. After turning, they do as much as possible before turning back.
8. **Use colour to orient the builder.** A former LEGO designer says hidden filler bricks are brightly coloured so they are quick to find ([Brickset](https://brickset.com/article/107900/bright-coloured-filler-bricks-what-s-up-with-that)).

### 3.2 What the research supports

The closest published blueprint is Agrawala et al., [*Designing Effective Step-by-Step Assembly Instructions*](https://www.tc.columbia.edu/faculty/bt2158/faculty-profile/files/signingeffectivestepbystepassemblyinstructions.pdf) (SIGGRAPH 2003). It takes parts in their final positions and plans an ordered set of diagrams, including one for a 61-part LEGO car. Each step is the largest set of parts that stays sufficiently visible.

| Finding | Evidence | Design consequence |
|---|---|---|
| New parts must be visible. The authors' thresholds: new parts at least 50% visible, earlier parts 10%, and change the camera below 35%. | Agrawala 2003. Tuned by eye, not derived from user data. | Good starting values; tune them. |
| Look-alike parts cause errors: 1.70 rising to 3.27 with more distractors. | [Yang 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6668604), brick tasks, n = 89 | Limit similar parts in one step. Label colours and lengths. |
| Novel or rotated sub-assemblies raised errors from 0.20 to 1.00 and roughly tripled thinking time. | Same study | Show the sub-assembly's orientation before it is joined. |
| Gaps between bricks raised errors from 0.33 to 2.06 on asymmetric models. | [Zimmerman 2007](https://www.scitepress.org/Papers/2007/20843/20843.pdf), n = 18 | Prefer adding parts next to existing ones. |
| More than half of children missed parts added to the main model when the same step also showed a sub-assembly. | [Martin 2007](https://vtechworks.lib.vt.edu/items/6c10a951-441d-457b-83b4-664284d6a3f5), abstract only | Keep "make" and "attach" in separate panels. |
| Step-by-step diagrams beat a single picture of the result. | [Wiking 2016](https://www.gwern.net/doc/psychology/2015-wiking.pdf), n = 80, furniture | Never rely on a finished view alone. |

**A common claim to avoid.** The Agrawala work is often cited as "35% faster with 50% fewer errors". The test used a TV stand with 10 people per condition. Against the factory manual, errors were 0.5 versus 0.6; most of the error gain was against hand-drawn instructions ([Heiser 2004](https://www.tc.columbia.edu/faculty/bt2158/faculty-profile/files/esforautomatedgenerationofassemblyinstructions.pdf)).

**What nobody has measured.** No controlled study was found on the best number of bricks per step, the cost of changing the view, or highlighting new bricks on its own. No automatic score has been shown to predict human errors. The numbers in section 6 are therefore starting points to test.

### 3.3 What builders complain about

- Black, dark grey and dark brown look alike ([Brickset comments](https://brickset.com/article/110723/the-simplification-of-the-lego-building-experience-what-s-up-with-that)).
- The viewing angle hides where a part goes ([review of Mould King 13135](https://customizeminifiguresintelligence.wordpress.com/2020/01/19/review-of-mould-king-13135-lego-moc-of-imperial-star-destroyer-monarch/)).
- Parts do not exist in the stated colour ([Brickset forum](https://forum.brickset.com/discussion/32255/custom-lego-moc-instructions-discussion)†).
- The design was never physically built ([CraftedBricks](https://craftedbricks.com/2024/02/27/8-mistakes-to-avoid-when-buying-lego-custom-model-moc-instructions/)).

The last two matter most here, because generated models are exposed to both.

---

## 4. Where the project stands today

### 4.1 What already exists

| Need | Existing capability | Location |
|---|---|---|
| Exact part positions | Certified `placed_parts` | `.cert.json` in each bundle |
| Connections between parts | `matched_port_pairs` | Same |
| A valid order | `execution_operations`, checked for insertion and for stability at every stage | Same |
| Sub-assemblies, temporary supports and reorientation | Operation types exist in the kernel: `PLACE_SUBASSEMBLY`, `ADD_TEMP_SUPPORT`, `REORIENT_ASSEMBLY` | `vendor/topo_brick/kernel/kernel_contracts.py` |
| Real geometry and edge lines | Three.js with the LDraw loader and conditional edge lines | `frontend/src/core-viewer/three/` |
| Fixed-camera capture of partial builds | Filmstrip capture from the Issue #18 work | `stepFilmstripCapture.ts` |
| Parts export | BrickLink XML and Rebrickable CSV | `routes_inventory.py` |
| Step slider | `0 STEP Build Instruction Scrubber` | `InspectDiagnosticsCard.tsx` |

### 4.2 What was measured

A read-only probe ran over the 48 bundles in `UAT/runs/2026-12-15-50-variations-cohort2` (4,862 parts). The method is in Appendix A.

| Measure | Result | Meaning |
|---|---|---|
| Parts per model | 37 to 278, median 93 | About 31 steps for a typical model at 3 parts per step, and about 93 for the largest |
| Distinct part-and-colour lots | 6 to 42, median 31.5 | The parts list fits on one or two pages |
| Operation types used | `PLACE_PART` only, 4,862 of 4,862 | No generated model uses a sub-assembly or a rotation yet |
| `0 STEP` markers | None in 42 models; one after *every* part in the other 6 | Neither is usable as instructions |
| Most loose clusters on the table at once | Median 12, up to 26 | The bottom course is laid out as separate bricks |
| Share of the build with two or more loose clusters | Median 55% | The model cannot be picked up for half the build |
| Distance between consecutive placements | Median 81 LDU, about 4 studs | The builder's attention jumps around |
| New parts under 25% visible from one fixed camera | 149 of 4,862 (3.1%) | One camera works for almost everything |

### 4.3 Can the order be improved and still be certified?

This is the central technical question, so it was tested on 16 models of varied type. Each result was checked by the existing kernel.

| Order | Loose clusters | Insertion check | Stability check |
|---|---|---|---|
| Today's certified order | 3 to 21 | 16 of 16 pass | 16 of 16 pass |
| Connected parts first | 2 to 10 | 16 of 16 pass | 4 of 16 pass |
| Connected *and* stable at each step, greedy | 3 to 5 where it finished | 7 of 7 pass | 7 of 7 pass; the other 9 models reached a dead end |

Three conclusions follow:

- **Better orders exist and the kernel can certify them.** Checking a complete order took 0.01 to 1.3 seconds, so the kernel can act as the referee for an instruction planner.
- **A simple greedy planner is not enough.** It needs to look ahead and back up when stuck.
- **Reordering alone never reached a single connected object.** The bottom bricks are usually joined only by the layer above, so pressing everything down from above always leaves some of them loose. When parts could also be pressed on from below, the simple planner kept 14 of the 48 models in one piece throughout, before any stability check. The practical answers are a baseplate, a sub-assembly, or a base that is built upside down and turned over.

A stability failure here means the partial model would tip if left standing on a table. A person can often hold it, so some failures could become a "hold this" note instead of being ruled out.

### 4.4 Gaps to close

- No step planner, grouping, sub-assembly detection or view selection.
- The filmstrip camera is a 45° perspective view on dark navy. Instructions need a near-orthographic view on a light or mid-grey page.
- LDraw's default edge colours fail on some dark parts. The contrast between edge and body is about 1.0 on Dark Blue and Dark Red, where 3.0 is the usual minimum for meaningful graphics ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)).
- No check that a part was ever made in the chosen colour.
- No PDF library is installed. Playwright is only in the `e2e` extra.

---

## 5. The required parts list

### 5.1 What it should contain

Each entry needs a picture, a quantity such as `4x`, the part name, the part number, and a colour swatch **with the colour name in words**. The name is essential: it is the simplest fix for the most common complaint, and it helps colour-blind builders.

Recommended layout (judgement, since LEGO publishes no rules):

- **Two placements.** Put a one-page summary at the front with total pieces, lots, colours and export links, because users of this product must gather the bricks before they start. Put the full illustrated list at the back, where LEGO puts it.
- **Sort by colour, then category, then size, then part number.** Sort the whole list before splitting it across pages.
- **One picture scale for the whole list.** Mark any part that had to be shrunk.
- **Length badges** on long plates, bricks and axles.
- **Totals that reconcile.** Print the piece and lot counts. The sum of all step boxes must equal the list exactly.
- **A column for the user's kit.** In finite-kit mode, show what is owned and what is missing. The ledger already holds this.

### 5.2 Part and colour numbers

There are four numbering systems, and they are not interchangeable.

| System | Identifies | Note |
|---|---|---|
| LDraw part and colour | Shape, plus a separate colour code | The project's key. Keep it as the master. |
| BrickLink | Shape, plus BrickLink's own colour ID | Needed for buying |
| Rebrickable | Shape, plus Rebrickable's colour ID | Needed for building lists |
| LEGO element number | Shape *and* colour together | Cannot be calculated from the other two ([Brickset](https://brickset.com/article/54327/understanding-lego-part-numbers)) |

Colour names must never be matched across systems. LEGO's "Dark Green" (28) is LDraw's "Green", and LDraw's "Dark Green" is LEGO's "Earth Green".

LDraw's own files provide some cross-references. A part file lists a BrickLink number only when it differs, so a missing entry means "probably the same", not "verified" ([LDraw forum](https://forums.ldraw.org/printthread.php?tid=28778)). In the 48 models, 4 of the 52 part shapes have a different BrickLink number listed (`3070b`, `3069b`, `3040b`, `59900`). They account for 200 of 4,862 pieces. Three common parts (`3023`, `3660`, `3665`) are now redirects in the LDraw library, so names must be read from the part they point to.

### 5.3 Defects in the current export

These were confirmed by calling the existing export function. The first has since been fixed; the other two remain open.

1. **Wrong colours in BrickLink XML (fixed 2026-12-16).** When a colour had no BrickLink mapping, `routes_inventory.py` sent the LDraw number as if it were a BrickLink number. Brown (6) became Green, Light Turquoise (11) became Black, and Salmon (12) became Trans-Clear. Nine colours used in the corpus were unmapped, which affected 187 pieces across 25 of 48 models. The table now covers 164 colours, including all nine. A colour with no match is left unset and reported to the user.
2. **No part-number translation.** The LDraw number is sent unchanged.
3. **Undocumented XML.** The export adds an XML declaration and the tags `ALTERNATE` and `EXTRA`. BrickLink's [upload help](https://www.bricklink.com/help.asp?helpID=207) lists neither tag. It also says any error cancels the whole upload. Test one real upload.

### 5.4 Colours that cannot be bought

A booklet that lists a part never made in that colour fails its main purpose. The corpus also uses old colours such as Brown (6), Light Grey (7) and Dark Grey (8), 172 pieces in all. LEGO retired these around 2004 (background knowledge, not checked for this document).

Rebrickable publishes part-and-colour data for download. Its terms reportedly allow commercial use with credit ([downloads page](https://rebrickable.com/downloads/)†), but the site blocked automated reading, so **a person must read the terms first**. The best place for this check is the generator, with the booklet as a final warning.

---

## 6. Recommended design

### 6.1 Pipeline

```text
Certified bundle (.mpd + .cert.json)
   |
   v
1. Step planner (Python)  -- proposes an order --> kernel certifies it
   |
   v
2. InstructionPlan (JSON): stages > steps > parts, view, arrows, sub-assemblies
   |
   +--> 3. Renderer (Studio Three.js): step images, part thumbnails
   |
   v
4. Page layout (Typst): real text, vector boxes and numbers, raster model images
   |
   v
5. Booklet.pdf  +  parts export  +  optional stepped .mpd
```

**Keep the plan separate from the certified model.** Adding `0 STEP` lines changes the sealed `.mpd` bytes. Store `InstructionPlan` as its own artifact tied to the model's digest, and treat a stepped `.mpd` as a separate export.

**One plan, several outputs.** The same data can drive the PDF, the step slider in the Studio, alternative text and, later, a spoken version. LEGO generates its audio and braille instructions from model data in the same way ([LEGO](https://www.lego.com/en-gb/aboutus/discover/stories/audio-braille-instructions)).

### 6.2 Step planner

1. **Choose the base.** Use a baseplate if the foundation policy allows one. Otherwise find the first layer that ties the bottom bricks together, and either build that section upside down and turn it over, or make each foot a sub-assembly.
2. **Find sub-assemblies.** Candidates are groups that are strongly connected inside but weakly attached outside, identical repeats, and sections built in another orientation. `PLACE_SUBASSEMBLY` can already carry them.
3. **Order the parts.** Search with look-ahead and back-tracking. Every placement must pass insertion, attachment and stability. Among legal choices, prefer the nearest, the lowest, the same part type, and the second half of a symmetric pair.
4. **Group into steps.** Add parts until a limit in the table below is reached.
5. **Choose the view.** Keep one camera. If a new part is hidden, try splitting or reordering first, then an arrow or inset, and rotate only as a last resort.
6. **Divide into stages** that each end in something recognisable.
7. **Certify the final order** with the kernel before anything is drawn.

| Setting | Starting value | Basis |
|---|---|---|
| New parts per step | 3 to 4 standard, 1 to 2 beginner, up to 8 expert | Measured average is about 3 |
| Different part types per step | 3 | Observed typical range 1 to 3 |
| Visibility of each new part | At least 50% | Agrawala 2003 |
| Trigger for changing the view | Below 35% | Agrawala 2003 |
| Parts per stage | 50 to 85 | Measured in three booklets |
| Numbered steps per page | 2, or 1 for large views | Observed; same [advice](https://thelegocarblog.com/interviews/become-a-lego-professional/saperpl/) from an experienced maker |
| Camera | Orthographic, 35° up, 35° around | Measured on one page |

### 6.3 Drawing rules

- Use one scale per stage, with the model in the same place on the page.
- Draw LDraw edge lines at a fixed width on *paper*, starting near 0.5 pt, so they do not change with resolution.
- Choose a light or dark edge per part colour so contrast reaches 3:1. Lighten black parts to dark grey.
- Outline new parts in a colour that contrasts with both the model and the page, chosen per booklet. Keep earlier parts in full colour.
- Use arrows only for sideways, upward or long-distance placements.
- Leave studs blank, with no logo.
- Render at 300 pixels per inch at final size, as PNG. Keep boxes, numbers and text as real vector PDF content.

### 6.4 Where images are rendered

**Recommendation: render in the user's open Studio tab first.** The product runs locally with a browser already open, and the viewer already has capture hooks. This adds no dependency and guarantees that the booklet matches the screen.

The trade-off is that output depends on the user's graphics hardware. For the command line and for automated tests, add headless Chromium later as an optional extra using the same drawing code. Software rendering must now be [switched on explicitly](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/docs/gpu/swiftshader.md).

### 6.5 PDF engine

| Option | Licence | Assessment |
|---|---|---|
| **[Typst](https://pypi.org/project/typst/)** 0.15.2 | Apache-2.0 | **Recommended.** One prebuilt wheel, accessible tagging by default, and a fixed timestamp for repeatable output. |
| [WeasyPrint](https://pypi.org/project/weasyprint/) 70.0 | BSD | Good fallback if HTML/CSS, print bleed or CMYK is needed. Requires system libraries. Pin 70.0 or later for security fixes. |
| [ReportLab](https://pypi.org/project/reportlab/) 5.1.3 | BSD | Solid, but automatic tagging is documented only for the paid edition. |
| [jsPDF](https://www.npmjs.com/package/jspdf) 4.2.1 | MIT | Works entirely in the browser. Suited to a quick preview. |
| [PyMuPDF](https://pypi.org/project/pymupdf/), [borb](https://pypi.org/project/borb/) | AGPL | Avoid, given the project's MIT licence. |

None of these was installed or timed.

### 6.6 Format

- **Screen version:** landscape, pale or mid-grey page, bookmarks for each stage.
- **Print version:** A4 or Letter, white page, margins of at least 10 mm. LEGO itself reportedly moved away from black backgrounds because dark parts were hard to tell apart ([Brickset](https://brickset.com/article/58147/lego-to-ditch-the-black-backgrounds-in-instruction-manuals)).
- **Size target:** under 25 MB for a 100-step booklet (judgement). Rebrickable's direct upload limit is reportedly [100 MB](https://rebrickable.com/help/uploading-large-moc-building-instructions/)†.
- **Accessibility:** a tagged PDF, with alternative text built from the plan, such as "Step 12 of 48. Add two Dark Red 2 x 4 plates."

---

## 7. Build, reuse or export

| Option | For | Against |
|---|---|---|
| **Build on the Studio viewer** | Same drawing code, MIT, full control of steps and style | We own planning, layout and print quality |
| [LPub3D](https://github.com/trevorsandy/lpub3d) from the command line | Goes from a stepped `.mpd` to a paginated PDF; rich parts lists and callouts | GPLv3; last stable release January 2025; needs a virtual display on Linux; steps must already exist |
| Export to [BrickLink Studio](https://studiohelp.bricklink.com/hc/en-us/articles/6502277722647-Import-formats) | Users get a full layout editor | Manual work; no command line or API found |

**Recommendation:** build on the viewer, and also offer a stepped `.mpd` so enthusiasts can finish the job in LPub3D or Studio. All three options need the step planner, which confirms where the effort belongs.

Points to know when implementing:

- Only `0 STEP` and submodels are official LDraw. Rotation (`0 ROTSTEP`) is a de facto extension, and tools disagree about its `ADD` mode. Write only `ABS` or `REL`.
- Three.js's `LDrawLoader` ignores `ROTSTEP` and numbers steps in one flat run across submodels. The project's own parser does the same with `globalStepIndex`, so a repeated sub-assembly would be counted each time.
- Useful open references are [BrickBench](https://github.com/xiujunma/brickbench) (MIT; React, Three.js and jsPDF; about a month old), [Snapwright](https://github.com/geastham/snapwright) (MIT; clear step-planning rules) and [buildinginstructions.js](https://github.com/LasseD/buildinginstructions.js) (public domain). Do not copy from [Web Lic](https://github.com/remig/web_lic), which is visible but not open source.

---

## 8. Brand and licensing

*This is not legal advice.*

### 8.1 Brand and style

- **Do not use** the LEGO logo, logo-marked studs, minifigure artwork, LEGO's fonts or icons, or "LEGO" in the feature name. LEGO's [Fair Play policy](https://www.lego.com/en-us/legal/notices-and-policies/fair-play/) covers non-commercial websites and does not grant software any permission.
- **Use** "brick building instructions", and keep the trademark notice already in `THIRD_PARTY_NOTICES.md`.
- **Design an original page.** Numbered steps, parts boxes, `2x` counts and arrows appear across unrelated brands, so they look like general conventions. No court decision on the style of brick instructions was found either way. Use our own typeface, icons, colours and progress marker.

### 8.2 Data and content

- LDraw says rendered images need no attribution, though it asks for credit ([LDraw legal](https://library.ldraw.org/documentation/licenses-and-legal/legal-information)). Print one credit line anyway.
- Do not use BrickLink images or collect data from its pages; its [terms](https://v2.bricklink.com/terms-of-service) forbid it. Draw our own thumbnails.
- Rebrickable reportedly rejects low-effort designs made by mosaic generators "or similar automation" ([rules](https://rebrickable.com/help/mocs-submit/)†). Do not suggest that users can list generated models there as their own work.
- Print an honest status line: "Digitally checked. Not physically built." Add a small-parts notice. The US rules read for this document apply to physical toys, but the notice costs nothing.

---

## 9. Quality checks

**Automatic, on every booklet.** Fail rather than export if any of these is not met:

1. Every part appears in exactly one step, and the step totals equal the parts list.
2. The kernel certifies the final order for insertion and stability, or the step carries an explicit "hold" or support instruction.
3. Every new part attaches to something already placed, or begins a declared sub-assembly or base.
4. Every new part meets the visibility limit, or has an arrow, inset or rotation.
5. No step exceeds the part and type limits for the chosen density.
6. Edge contrast is at least 3:1 for every colour used.
7. Every part and colour maps to an export number, or is listed as unresolved.

**Warnings:** look-alike parts or colours in one step, a part with no neighbour beside it, and a part not known to exist in that colour.

**With people.** Software cannot show that a booklet is easy to follow. Give three to five printed booklets to people who have not seen the models, with real bricks. Record time, errors and hesitations for each step, then adjust the limits. The project has a usability protocol that could be extended ([`usability-study-protocol.md`](../assessments/usability-study-protocol.md)).

---

## 10. Suggested sequence of work

| Phase | Delivers | Done when |
|---|---|---|
| **0. Foundations** | One hand-made page printed to settle the style | A printed page with black and dark grey parts is readable |
| **1. Planner** | `InstructionPlan`, forward ordering with look-ahead, step grouping, kernel certification | All 48 corpus models produce a certified plan, or a clear reason why not |
| **2. First booklet** | Cover, parts list, steps, finished model; Studio rendering; Typst PDF; "Export instructions" button | Checks 1 to 7 pass, and one person builds a model from print without help |
| **3. Better flow** | Sub-assembly boxes, repeats, rotation, arrows, stages | Loose clusters fall to one for most models |
| **4. Reach** | Stepped `.mpd`, command-line export, booklet printing, accessibility check | The stepped file opens correctly in LPub3D and Studio |

Phase 1 carries the most risk and can be tested without drawing anything, so it should come first after the foundations.

### Decisions needed

1. **Who is the booklet for first?** The recommendation is adult kit owners at standard density, because it matches use case 1.
2. **Is a baseplate acceptable by default for tabletop models?** It would remove most loose bricks at a stroke, but it adds a part the user may not own.
3. **May a step say "hold this in place"?** Allowing it widens the choice of orders. Forbidding it keeps today's strict guarantee.

---

## 11. Limits of this analysis

- **Small booklet sample.** Three similar booklets and one sheet. Measurements are approximate, about ±0.5 mm.
- **Blocked sources.** Rebrickable, Eurobricks and LEGO Ideas refused automated access. Claims about them come from search text.
- **Unread papers.** Several relevant studies could not be opened, including *Legolization* and Funk's Duplo comparison of instruction displays.
- **Nothing was prototyped.** No PDF tool was installed, no page was produced, and no rendering time or file size was measured.
- **Simplified probe.** Visibility was estimated from bounding boxes. The 16-model ordering test used a basic planner, so its failures show the limits of that planner, not of the models.
- **Generated models only.** Imported models, moving parts, flexible parts and stickers were not considered.

---

## Appendix A. How the project measurements were made

All probes were read-only and ran in the project's own environment against existing certified bundles.

- **Loose clusters:** parts were added in certified order, and connected groups were counted from `matched_port_pairs` after each one.
- **Placement distance:** distance between the centres of consecutive parts. With connected-first ordering, the median fell from 81 to 31 LDU.
- **Pressing from below:** a separate run on all 48 models let a part be added from above or below, with no stability check. The simple planner finished 14 and reached dead ends on the rest.
- **Visibility:** each part's visible share when placed, from one orthographic view 30° up and 45° around, using bounding boxes.
- **Reordering:** parts were chosen so that everything directly below was already placed. Connected parts came first, then the lowest, then the nearest. Results were checked with `kernel.certify(verify_prefix=True, verify_insertion=True)` under each model's own foundation policy.
- **Parts export:** `export_bom_endpoint` was called directly with one brick in each unmapped colour, before the fix.

## Appendix B. Main sources

**Official design and history:** [LEGO: building instructions through time](https://www.lego.com/en-us/history/articles/d-lego-building-instructions-through-time) · [LEGO: how we design our instructions](https://www.lego.com/en-us/service/help-topics/article/how-we-design-our-building-instructions) · [LEGO audio and braille instructions](https://legoaudioinstructions.com) · [BrickNerd: how instructions changed](https://bricknerd.com/home/how-lego-instructions-have-changed-over-time-a-forest-of-discovery-10-17-22) · [BrickNerd: instruction symbols](https://bricknerd.com/home/the-meaning-of-lego-instructions-symbols-10-11-23) · [Brick Architect: fan day notes](https://brickarchitect.com/2020/lego-house-virtual-fan-day/)

**Research:** [Agrawala 2003](https://www.tc.columbia.edu/faculty/bt2158/faculty-profile/files/signingeffectivestepbystepassemblyinstructions.pdf) · [Heiser 2004](https://www.tc.columbia.edu/faculty/bt2158/faculty-profile/files/esforautomatedgenerationofassemblyinstructions.pdf) · [Yang 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6668604) · [Zimmerman 2007](https://www.scitepress.org/Papers/2007/20843/20843.pdf) · [Testuz 2013](https://infoscience.epfl.ch/record/189856) · [MEPNet 2022](https://www.ecva.net/papers/eccv_2022/papers_ECCV/papers/136970663.pdf) · [BrickGPT 2025](https://arxiv.org/html/2505.05469v3)

**Formats and tools:** [LDraw file format](https://library.ldraw.org/documentation/ldraw-file-format/ldraw-file-format-specification) · [MLCad specification (ROTSTEP)](https://www.lm-software.com/mlcad/Specification_V2.0.pdf) · [LPub3D metacommands](https://trevorsandy.github.io/lpub3d/assets/docs/lpub3d/metacommands.html) · [Studio: divide into steps](https://studiohelp.bricklink.com/hc/en-us/articles/7123910550039-Automatic-instructions-Divide-into-steps) · [Typst PDF output](https://typst.app/docs/reference/pdf/)

**Parts and licensing:** [BrickLink upload format](https://www.bricklink.com/help.asp?helpID=207) · [LDraw colour file](https://library.ldraw.org/library/official/LDConfig.ldr) · [LEGO Fair Play](https://www.lego.com/en-us/legal/notices-and-policies/fair-play/) · [LDraw legal information](https://library.ldraw.org/documentation/licenses-and-legal/legal-information)
