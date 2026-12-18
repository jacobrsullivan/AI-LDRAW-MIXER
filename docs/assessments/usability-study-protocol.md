# First-Time Studio Usability & Blinded Recognition Study Protocol (`Phase X5.2`)

**Status (`v0.7.0`):**
- **Automated Playwright Reachability & Persistence (`Gate X5`):** `VERIFIED` (`tests/e2e/test_x5_airplane_and_everyday_workspace.py`)
- **Spontaneous Human Aircraft Recognition (`AIR-06`):** **`UNMEASURED`** (`scripts/build_blinded_recognition_pack.py` & `scripts/score_blinded_responses.py` ready; `0` human sessions recorded)
- **First-Time Human Workspace Discoverability (`UX-03` / `UX-04`):** **`UNMEASURED`** (`0` unassisted first-time user sessions recorded)

> **Evidence Honesty Rule (`Appendix A`):** Automated Playwright scripts verify functional reachability, NDC framing geometry, and persistence invariants—they **never** establish first-time human discoverability or spontaneous object naming. Until human participants complete the protocols below, all documentation, CLI summaries, and benchmark reports must label `human_recognition_status: "UNMEASURED"`.

---

## Part 1 — Five-Task First-Time Studio Usability Observation Protocol

### 1.1 Participant Criteria & Environment
- **Sample:** Minimum `N = 8` first-time participants who have **not** previously used `AI-LDRAW-MIXER` Studio (`>= 4` non-CAD casual builders, `>= 4` LDraw/BrickLink hobbyists).
- **Setup:** Standard desktop (`1440×900`) and narrow tablet/laptop (`768×900`) browser windows on a clean fresh Studio session (`sessionStorage` cleared, default `Build` tab active).
- **Moderator Rule:** Zero proactive hints. Moderator intervenes **only** if a participant explicitly gives up or stalls `> 180 s` on a task (recorded as `assisted = true`, `unassisted_pass = false`).

### 1.2 The Five Standardized Tasks

| Task ID | Verbal Prompt Given to Participant | Target Path (Unrevealed) | Recorded Metrics |
| :---: | :--- | :--- | :--- |
| **`UT-1` (Open)** | *"Open the built-in cottage example (or the provided `.mpd` file on the desktop) so you can view it in 3D."* | `DocumentBar` -> **Open model…** / **Examples ▾** (distinct from `Inspect` -> *Import Custom Parts List*) | Unassisted completion (`0/1`), time (`s`), wrong turns (e.g., clicking *Import Custom Parts List* instead of *Open model…*) |
| **`UT-2` (Build)** | *"Generate a new brick model of an airplane and inspect all sides of it, then re-center the view."* | `Build` tab -> prompt `"airplane"` -> **Build** -> orbit -> **Fit model** | Unassisted completion (`0/1`), time (`s`), whether **Fit model** was found without assistance |
| **`UT-3` (Save & Save As)** | *"Save a new copy of your model as `my-plane-v2.mpd` without changing the original file, then make a small brick move and save your update."* | `DocumentBar` -> **Save As…** -> move brick (`*` dirty indicator) -> **Save** | Unassisted completion (`0/1`), original file verified untouched, `*` dirty state understood |
| **`UT-4` (Change Size)** | *"Change the build size from Standard to Compact (or Large) and check how many pieces that size is estimated to use."* | `Build` -> **`Change`** link (or `Settings` tab) -> `Build Size Preset` / Pre-Flight estimate card | Unassisted completion (`0/1`), number of tab switches / wrong clicks |
| **`UT-5` (Find Parts List)** | *"Find the parts breakdown for the current model and export a BrickLink Wanted XML shopping list."* | `Inspect` tab -> `Inventory & 5-Bucket Ledger` -> **Export BrickLink Wanted XML** | Unassisted completion (`0/1`), time (`s`), wrong turns |

### 1.3 Acceptance Criteria Before Claiming Discoverability
- Unassisted completion `>= 85%` (`>= 7/8` participants) on each of `UT-1..UT-5`,
- Median wrong turns `<= 1` on `UT-1` (*Open model…* vs. *Import Custom Parts List*) and `UT-4` (*Settings*),
- Zero unrecovered errors when testing simulated network status disconnect or unsaved-work replacement prompts.

---

## Part 2 — Blinded Spontaneous Aircraft Recognition Study Protocol

### 2.1 Between-Subjects Experimental Design
1. Generate the blinded pack:
   ```bash
   python3 scripts/build_blinded_recognition_pack.py --output-dir /tmp/mixer_recognition_study --seed 20261122
   ```
2. Assign independent participants randomly (`1:1`) to **exactly one** viewing condition so no participant sees the same model twice:
   - **Group A (`STATIC_STARTING_VIEW`):** Sees only the unbadged starting-view PNG (`azimuth = 215°`, `elevation = 28°`) in randomized order (`S-01..S-06`).
   - **Group B (`ROTATABLE_WEBGL`):** Opens the unbadged interactive viewer HTML (`R-01..R-06`, with all `0 FILE` submodel names, filenames, and comments scrubbed) in a separate randomized order.
3. Both groups evaluate **separately keyed** stimuli (`answer_key.secret.json`):
   - `v060_baseline_biplane` (preserved `v0.6.0` 87-piece tabletop airplane),
   - `v070_upgraded_biplane` (`Phase X3` red fuselage + white wings + horizontal tailplane + nose/prop/wheels),
   - `v070_swept_wing_airliner` (`Phase X3` white fuselage + swept low wings + underwing pods + red tailfin),
   - Architectural & vehicle distractors (`gable_cottage`, `medieval_cog_ship`, `coastal_lighthouse`).

### 2.2 Two-Stage Response Locking & Statistical Scoring
1. **Stage 1 (Spontaneous Free Naming):** Participant enters a `1–4` word free-text label and clicks **Lock Answer & Continue** (`readOnly` locked before Stage 2 appears).
2. **Stage 2 (Post-Naming Expectation Match):** Only after Stage 1 is locked does the UI reveal `"Intended category: airplane"` and record `expectation_match_1_to_5`.
3. Score collected responses:
   ```bash
   python3 scripts/score_blinded_responses.py \
     --key /tmp/mixer_recognition_study/answer_key.secret.json \
     --responses collected_responses.jsonl
   ```
4. Report hit counts, denominators, exact two-sided `95%` Clopper-Pearson confidence intervals, verbatim confusion tables, and distractor false-alarm rates **separately** for `STATIC_STARTING_VIEW` vs. `ROTATABLE_WEBGL` and for `v060_baseline_biplane` vs. `v070_upgraded_biplane` vs. `v070_swept_wing_airliner` before deciding whether generic `"airplane"` should default to `biplane_aircraft` or `swept_wing_airliner`.

---

## Part 3 — Building From an Exported Instruction Booklet

**Status:** **`UNMEASURED`** (`0` models built from a booklet). Software cannot show that a booklet is easy to follow. Until this is done, the feature is labelled beta and every booklet prints "Digitally checked. Not physically built."

1. Print three booklets in the print style: a small piece of furniture, an aircraft with turn-overs, and a robot with two sub-assemblies. Suitable models are in `tests/fixtures/instruction_corpus/` (`38_`, `03_` and `19_`).
2. Ask at least three people who have not seen the models to build them with real bricks and no help.
3. For each step, record the time, every error, and every pause longer than 15 seconds. Note whether the cause was the picture, the parts box, the order, or parts that look alike.
4. Change step size, visibility limits or layout from the results, then repeat with the worst kinds of step.

**Passes when** every participant finishes at least one model unaided and no step defeats two people in the same way.
