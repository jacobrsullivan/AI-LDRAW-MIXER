# Implementation Plan (`Rev 2`) — Issue #19: UAT Image Capture — 3D Silhouette / Catalog-Expressiveness Telemetry (`#19a`) & Calibrated Two-Pass VLM Visual Critique (`#19b`)

- **Document ID:** `issue-19-uat-expressiveness-telemetry-and-vlm-critique` (`Rev 2` — splits pure-Python 3D `#19a` telemetry [scheduled before `#16`] from calibrated `#19b` VLM critique, adds `BRICK_CATALOG` fallback for base molds like `3023`, reuses `check_bilateral_wingspan_aspect()` & `is_aircraft_hit()`, adds surface-weighted studded-area share, adds a blocking `Phase V2-cal` validity/repeatability gate, and blinds human `PENDING_REVIEW` reviewers from VLM scores until post-verdict per [Appendix A](#appendix-a--independent-assessment-2026-12-13); see [Appendix B](#appendix-b--rev-2-disposition-of-appendix-a-findings))
- **GitHub Issue:** [#19 — UAT Image Capture: Silhouette/catalog-expressiveness telemetry & two-pass VLM visual critique](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/issues/19)
- **Labels:** `enhancement`, `backlog`
- **Date:** 2026-12-13
- **Status:** **EXECUTED & VERIFIED (2026-12-13 — `Rev 2` — Split Into Track `#19a` [Pure-Python 3D Telemetry, Prerequisite for `#16`] & Track `#19b` [Calibration-Gated VLM Critique, After `#17`])**
- **Baseline Audited:** `ai-ldraw-mixer` `v0.8.1` (`main @ 38dc3e6`) + [`vqa_critic.py`](../../../src/mixer_architect/verification/vqa_critic.py) (`qwen3_vl_8b_mlx` pinned in [`model-provenance-lock.json`](../../../model-provenance-lock.json)) + [`semantic_checks.py`](../../../src/mixer_architect/verification/semantic_checks.py) + [`visual_measurement.py`](../../../src/mixer_architect/verification/visual_measurement.py) + [`score_blinded_responses.py`](../../../scripts/score_blinded_responses.py)
- **Companion Plans:** [`issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md`](issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md) · [`issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md`](issue-17-uat-6view-contact-sheet-and-pixel-island-detector.md) · [`issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md`](issue-18-uat-clutch-isolation-overlay-and-step-filmstrip.md)

---

## 1. Problem Diagnosis & Split-Track Architecture (`Rev 2`)

Passing `.mpd` grammar, static equilibrium, 5-bucket stock conservation, single-component clutch (`#15`), and 2D silhouette-mask island (`#17`) gates proves mechanical and topological validity, not expressive `OPEN_CATALOG` part usage or visual recognizability. Independent review ([Appendix A](#appendix-a--independent-assessment-2026-12-13)) surfaced key data, dependency, and experimental-validity requirements that split Issue `#19` into two cleanly sequenced tracks:

1. **Track `#19a` (Pure-Python 3D Geometry & Catalog Telemetry — Browser-Free Prerequisite for Issue `#16`):**
   - **Exact baseline mold shares (`App. A A.3.1`):** Under the 4-family mold taxonomy, the 11 December `94`-part UAT airplane (`2× 85984` slopes, `2× 3070b` tiles, `1× 3957b` antenna, `89` plain bricks/plates) has `rectangular_box_fraction = 89 / 94 = 0.9468`, and the `main @ 38dc3e6` `101`-part golden biplane ([`route_a_biplane_open.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_open.json)) has **`96 / 101 = 0.9505`**.
   - **Base-catalog fallback for `3023` & `11` other core molds (`App. A A.3.2`):** `COMPILED_LDRAW_CATALOG._raw_parts` omits `12` base-catalog molds (`3023` `Plate 1×2` [which accounts for `26 / 101` parts of the golden biplane!], `3308`, `3660`, `3665`, `4085d`, `58090`, `6014b`, `60481`, `6223`, `87697`, `98138pr0008`, `98138pr0026`), all `12` of which exist in `BRICK_CATALOG` / `EXTENDED_BRICK_CATALOG` (`0` missing across the union!). The taxonomy classifier must resolve `CATALOG_RETRIEVAL_INDEX` (`topo_brick.MOLD_TAXONOMY_CLASSES`) -> `BRICK_CATALOG` / `EXTENDED_BRICK_CATALOG` (`BrickPrimitive.name`) -> `COMPILED_LDRAW_CATALOG._raw_parts`, backed by a unit test proving **all `15,684` calibrated IDs** land in exactly one family (`0` `UNCLASSIFIED`).
   - **Browser-free 3D LDU geometric metrics & existing span function (`App. A A.3.3–A.3.6`):** Computing geometric ratios from browser pixels would create two disagreeing numbers between `ai-ldraw-mixer critique <model.mpd>` (CLI) and browser UAT. Instead, `#19a` computes **all** geometric metrics deterministically in 3D LDU from `.dat` triangles / `AssemblyState` (`check_bilateral_wingspan_aspect()` from [`semantic_checks.py`](../../../src/mixer_architect/verification/semantic_checks.py) `line 342` for `wingspan_to_fuselage_width`, plus surface-area-weighted `exposed_upward_studded_area_fraction` via `topo_brick.count_exposed_upward_studs(assembly)` so `1×1` tile padding cannot game piece-count fractions!).
   - **Record-only UAT rollout on existing green scenarios (`App. A A.3.7`):** Existing `airplane.generate-bundle-reopen` and `reference.teapot-paired-and-second-silhouette` scenarios record `expressiveness_telemetry` **informatively** (keeping existing candidate cells green while gathering empirical distributions across subjects), whereas hard expressiveness thresholds are enforced in `#16`'s dedicated aircraft expressiveness regression gate (`test_issue16_aircraft_expressiveness_and_fixture.py`).

2. **Track `#19b` (Calibration-Gated Two-Pass VLM Visual Critique With Unbiased Post-Verdict Reviewer Reveal):**
   - **Blocking validity & repeatability gate (`Phase V2-cal`, `App. A A.4.1`, `A.4.8`):** Before any `Qwen3-VL-8B-Instruct-4bit` (`qwen3_vl_8b_mlx`) score is written to a candidate report, `V2-cal` must empirically qualify the model on a frozen calibration set (known-good sculpted builds, known-bad boxy / `85.4 LDU` floating-mast builds, and non-aircraft distractors), requiring Pass 1 unprimed top-3 recognition on known-good controls, Pass 2 strict monotonic ordering (`score(good) > score(bad)`), view-citation accuracy on floating-mast tiles, and run-to-run repeatability within `<= 1` rubric point (recording `mlx` / `mlx_vlm` runtime versions rather than assuming bit-identity).
   - **Zero reviewer priming & zero Pass-2 telemetry leakage (`App. A A.4.2–A.4.3`):**
     1. Pass 2 does **not** receive `rectangular_box_fraction` or `expressiveness_telemetry` in its prompt, ensuring `specialty_part_selection_1_to_5` is an independent visual judgment rather than echoing a number in the prompt!
     2. Human `PENDING_REVIEW` worksheets and `candidate_release_report.md` **hide automated VLM guesses and scores on `PENDING_REVIEW` cells until an identified human verdict is recorded** in `observation.json` (storing raw VLM outputs in `vlm_critique.advisory.json` / a post-review appendix so human sign-off remains genuinely independent!).
   - **Separate advisory `CellKey`s & UAT-only scope (`App. A A.4.7`, `A.4.9`):** `LOCAL_MLX_VLM_CRITIQUE` runs as separate opt-in advisory cells (`0` change to the `76 / 76` `OFFLINE_DETERMINISTIC` candidate matrix denominator) and is strictly an offline UAT / `cli critique` diagnostic — it does **not** alter or feed [`vqa_critic.py`](../../../src/mixer_architect/verification/vqa_critic.py)'s in-loop `< 0.65` synthesis refinement.

---

## 2. Target Architecture & Capability-Honesty Guardrails (`Rev 2`)

```mermaid
flowchart TD
    subgraph Track_19a ["Track #19a (Ship Before #16 — Pure-Python 3D LDU & Catalog Telemetry)"]
      V0A["Phase V0a: Freeze 94-pc (0.9468) Fixture + 15,684-ID Total Classification Test"]
      V1["Phase V1: expressiveness_telemetry.py (3D LDU Ratios + Studded-Area Share + check_bilateral_wingspan_aspect)"]
      V3A["Phase V3a: Record-Only UAT Telemetry + Offline CLI 'ai-ldraw-mixer critique'"]
      V0A --> V1 --> V3A
    end

    subgraph Track_19b ["Track #19b (After #17 — Calibration-Gated Two-Pass VLM Critique)"]
      VCAL["Phase V2-cal (Blocking Gate): Empirical Ordering, Tile-Citation & Repeatability Benchmark on Qwen3-VL-8B"]
      V2["Phase V2: Per-Tile Multi-Image Pass 1 (Blinded) & Telemetry-Free Pass 2 (max_tokens=512)"]
      V3B["Phase V3b: Separate Advisory CellKeys + Post-Human-Verdict Unblinded Report Section"]
      VCAL --> V2 --> V3B
    end
```

### Non-Negotiable Honesty & Canonical Naming Guardrails (`App. A A.3.8`, `A.6`)

1. **Automated VLM Probes Never Enter Human Recognition Denominators:** Pass 1 outputs carry `critic_origin: "AUTOMATED_VLM_PROBE"`; [`scripts/score_blinded_responses.py`](../../../scripts/score_blinded_responses.py) (`lines 228–229`) rejects all non-`"HUMAN_PARTICIPANT"` rows, and `human_recognition_status` remains **`"UNMEASURED"`**.
2. **VLM Critique Never Overrides Deterministic Failures or Primes Pending Human Reviews:** High VLM scores never override failed deterministic gates, and `PENDING_REVIEW` cells mask VLM outputs until `review_verdict in {"PASS", "FAIL", "BLOCKED"}` is recorded.
3. **Unified Canonical Schema Names Across All Plans (`App. A A.3.8`):**
   - `rectangular_box_fraction` (piece-count fraction) & `exposed_upward_studded_area_fraction` (primary surface-area-weighted blockiness metric)
   - `sculpted_slope_wedge_tile_fraction` & `sculpted_nontile_slope_wedge_count` (shared verbatim with [`issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md`](issue-16-open-catalog-aircraft-synthesis-and-fixture-upgrade.md))
   - `open_catalog_blockiness_flagged: bool` (single canonical boolean name)
   - `VlmCritiqueStatus.NOT_RUN` (reusing the existing enum in [`contracts.py`](../../../src/mixer_architect/contracts.py) when offline — zero `"NOT_RUN_OFFLINE"` string drift).

---

## 3. Track `#19a` Specifications — Pure-Python 3D Geometry & Catalog Telemetry (`Ship Before #16`)

### Phase V0a & Phase V1 — Complete Catalog Classifier & Browser-Free 3D LDU Metrics

- **New Modules:**
  - `src/mixer_architect/verification/expressiveness_telemetry.py` *(registered in `Gate Y5` `verifier_files` alongside `#18a`'s `clutch_overlay_renderer.py` so AST import-direction rules are enforced automatically!)*
  - `tests/remediation/test_issue19_expressiveness_and_two_pass_vlm.py`
- **1. Complete `15,684`-Mold Taxonomy Classifier (`classify_calibrated_mold_family`):**
  - Lookup chain (`0` unclassified parts across `get_calibrated_open_catalog_part_ids("all")`):
    1. `CATALOG_RETRIEVAL_INDEX` (`topo_brick.MOLD_TAXONOMY_CLASSES`: `CORE_BRICK` / `CORE_PLATE` -> `RECTANGULAR_BOX`; `CURVED_SLOPE` / `PLANAR_SLOPE` / `STEEP_SLOPE` / `INVERTED_SLOPE` / `XY_WEDGE_ROUND` / `ARCH` -> `SCULPTED_SLOPE_CURVE_WEDGE`; `SMOOTH_TILE` -> `SMOOTH_FINISH_TILE`; `THIN_PANEL` / `JUMPER_HALF_STUD` / `SNOT_ANCHOR` -> `SPECIALTY_FUNCTIONAL_LANDMARK`),
    2. Fallback to `BRICK_CATALOG.get(pid)` / `EXTENDED_BRICK_CATALOG.get(pid)` (`BrickPrimitive.name`, covering `3023`, `3660`, `3665`, `60481`, and all `12` base molds omitted from `_raw_parts`),
    3. Fallback to `COMPILED_LDRAW_CATALOG._raw_parts[pid]["n"]` title keyword rules.
  - **Mandatory Totality Test (`test_v1_all_15684_calibrated_molds_classified`):** Iterates every `pid` in `get_calibrated_open_catalog_part_ids("all")` and asserts `classify_calibrated_mold_family(pid)` belongs to one of the `4` canonical families (`0` `UNKNOWN` / `KeyError`).
  - **Frozen Baseline Oracle (`test_v0_frozen_94pc_and_38dc3e6_101pc_biplane_telemetry`):** Computes exact values from frozen `airplane_touching_unclutched_94.mpd` (`89 / 94 = 0.9468` `rectangular_box_fraction`) and [`route_a_biplane_open.json`](../../../tests/fixtures/kernel_contract_v541/route_a_biplane_open.json) (`96 / 101 = 0.9505` `rectangular_box_fraction`, `open_catalog_blockiness_flagged == True`).
- **2. Surface-Area-Weighted & 3D LDU Geometric Metrics (100% Browser-Free):**
  - **Surface-Weighted Studded Area Companion (`App. A A.3.5`):** Compute `exposed_upward_studs = topo_brick.count_exposed_upward_studs(assembly)` (`400 LDU^2` per stud cell) divided by total upward-facing horizontal projection area (`planform_occupied_stud_cells * 400 LDU^2`), yielding **`exposed_upward_studded_area_fraction ∈ [0.0, 1.0]`** (primary surface finish/sculpting indicator, paired with `sculpted_nontile_slope_wedge_count` and secondary `rectangular_box_fraction`).
  - **3D LDU Planform & Volume Metrics (from `AssemblyState` & `.dat` world triangles via [`dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py)):**
    - `bounding_box_ldu: [dx, dy, dz]`, `bounding_box_fill_ratio: float`, `planform_aspect_ratio_xy: float`, `bilateral_symmetry_iou_3d_xy: float`.
    - **Domain-Aware Aircraft Ratios (`App. A A.3.3`):** Determine `subject_domain` deterministically from bundle `intent.subject_category` / `SubmodelAST.semantic_role` (or explicit `--domain VEHICLE_AIRCRAFT` CLI flag — never a pixel-strip guess!), and call [`check_bilateral_wingspan_aspect(assembly)`](../../../src/mixer_architect/verification/semantic_checks.py) directly for `wingspan_to_fuselage_width` plus 3D LDU `wing_thickness_to_chord`.
    - **Experimental LDU Height-Profile Step Metric (`App. A A.3.6`):** Define `experimental_height_step_rms_ldu` strictly in LDU on `z_max(x)` / `z_max(y)` `4 LDU`-sampled height profiles (`RMS` residual against a 1D Ramer–Douglas–Peucker polyline with `epsilon = 12.0 LDU` over non-horizontal segments `|dz/ds| in [0.25, 2.5]`), marked `experimental: true` and excluded from all pass/fail gates.

### Phase V3a — Record-Only UAT Telemetry & Standalone `ai-ldraw-mixer critique --offline`

- Log `expressiveness_telemetry` inside `AttemptExecutionContext.finalize()` ([`UAT/uat_harness/runner.py`](../../../UAT/uat_harness/runner.py)) across UAT build/reference journeys **without** failing existing bundle/silhouette cells (`record-only` rollout in UAT; blocking thresholds live in `#16`'s aircraft suite), and ship `ai-ldraw-mixer critique <model.mpd|.mixer.zip> [--offline]` in [`src/mixer_architect/cli.py`](../../../src/mixer_architect/cli.py) producing identical 3D LDU numbers with zero browser required.

---

## 4. Track `#19b` Specifications — Calibrated Two-Pass VLM Visual Critique (`After #17`)

### Phase V2-cal — Blocking Empirical VLM Calibration Gate (`App. A A.4.1`, `A.5.3`)

- **Calibration Script & Corpus:** `scripts/calibrate_two_pass_vlm_critic.py` (exercised against pinned `qwen3_vl_8b_mlx` on Apple Silicon over a `12`-sheet calibration corpus: `4` known-good sculpted builds [post-`#16` biplane, airliner, castle, open-catalog teapot], `4` known-bad builds [`airplane_tabletop_87.mpd` with `85.4 LDU` floating mast, `96/101` boxy flagpole biplane, laterally detached ground-island build, slab-filled teapot], and `4` non-aircraft distractors [cog ship, rover, cottage, locomotive]):
  - **Required Acceptance Criteria Before Enabling V3b Report Output:**
    1. *Pass 1 Unprimed Recognition:* `>= 3 / 4` known-good controls achieve `top3_semantic_match == True` and `0 / 4` non-aircraft distractors false-alarm as aircraft (scored deterministically reusing `is_aircraft_hit()` from [`scripts/score_blinded_responses.py`](../../../scripts/score_blinded_responses.py) and category synonyms from [`intent_interpretation.py`](../../../src/mixer_architect/intent_interpretation.py), `App. A A.4.6`).
    2. *Pass 2 Monotonic Defect Ordering:* Every `(good, bad)` subject pair satisfies `mean_rubric_score(good) >= mean_rubric_score(bad) + 0.75`, and `airplane_tabletop_87.mpd` scores `<= 2` on `connectivity_and_precarious_parts_1_to_5` while citing `FRONT` or `RIGHT_SIDE`!
    3. *Repeatability:* Across `3` repeated runs at `temp = 0.0` (recording `mlx.__version__` and `mlx_vlm.__version__`), per-axis scores vary by `<= 1` integer point (`max_abs_diff <= 1`, `App. A A.4.8`).
  - If `Qwen3-VL-8B-Instruct-4bit` fails `Gate V2-cal` on composite `1920 × 1280` sheets due to vision-encoder downscaling (`App. A A.4.5`), switch `two_pass_vlm_critic.py` to pass the `6` full-resolution `640 × 640` crop tiles as a multi-image sequence (`num_images = 6`, recording `effective_vision_tokens_used`) and re-verify `Gate V2-cal` before enabling `V3b`!

### Phase V2 — Stateless Blinded Pass 1 & Telemetry-Free Pass 2 (`max_tokens = 512`)

- **New Module:** `src/mixer_architect/verification/two_pass_vlm_critic.py` (UAT & CLI `critique` only — **does not modify or feed [`vqa_critic.py`](../../../src/mixer_architect/verification/vqa_critic.py)'s in-loop refinement**, `App. A A.4.9`):
  1. **Manifest-Role Blindness Enforcement (`App. A A.4.4`):** `run_pass1_blinded_recognition_probe(contact_sheet_artifact: ArtifactManifestEntry | Path, vlm_backend)` requires `artifact.role == "contact_sheet_6view"` when invoked from UAT, uses a fixed constant prompt string (`0` dynamic string interpolation!), sets `max_tokens = 256, temp = 0.0`, and scores `top1_semantic_match` / `top3_semantic_match` post-hoc via [`score_blinded_responses.py`](../../../scripts/score_blinded_responses.py) / [`intent_interpretation.py`](../../../src/mixer_architect/intent_interpretation.py) synonym tables.
  2. **Telemetry-Free Pass 2 (`App. A A.4.3`, `max_tokens = 512`):** Fresh stateless VLM call receiving **only** `(contact_sheet_images, prompt, inventory_mode)` — **withholding `rectangular_box_fraction` and all `#19a` telemetry** so `specialty_part_selection_1_to_5` and the other three `1–5` axes (`connectivity_and_precarious_parts_1_to_5`, `proportions_and_silhouette_1_to_5`, `landmark_placement_coherence_1_to_5`) + tile-localized defects are `100%` visually derived. Malformed JSON fails closed to `VlmCritiqueStatus.MALFORMED_RESPONSE` (`scores = None`); offline runs record `VlmCritiqueStatus.NOT_RUN`.

### Phase V3b & V4 — Separate Advisory `CellKey`s & Post-Verdict Reviewer Unblinding (`App. A A.4.2`, `A.4.7`)

- **Preserve `76 / 76` Matrix Denominators:** `provider_profile="LOCAL_MLX_VLM_CRITIQUE"` cells are emitted only when `--include-advisory-vlm-cells` is passed and are tabulated in a separate advisory ledger outside the `76` `OFFLINE_DETERMINISTIC` release cells.
- **Unbiased Human `PENDING_REVIEW` Workflow (`UAT/uat_harness/reporting.py` & `UAT/scripts/record.py`):**
  - While a visual cell's `review_verdict == "PENDING_REVIEW"`, `candidate_release_report.md` and `record.py` **redact/omit VLM Pass 1 guesses and Pass 2 rubric scores** from the reviewer-facing table (`"[HELD UNTIL HUMAN REVIEW RECORDED]"`), revealing them in the report's post-review agreement section **only after** `observation.json` locks the human reviewer's independent `PASS`/`FAIL` verdict!

---

## Appendix A — Independent Assessment (2026-12-13)

- **Reviewer:** Claude (Fable 5.2), requested by Jacob. **Tree read:** `main @ 38dc3e6` local Apple Silicon working copy.
- **Method:** Read the cited critic, renderer, contracts, scoring script and UAT harness source; ran a read-only probe in the project `.venv` over the catalog title records and the mold histograms of the generated and golden airplanes. No project file other than this appendix was changed.

### A.1 Verdict

**The honesty guardrails are right and the telemetry half is worth building soon. The vision-model half has no evidence yet that it measures anything.** Phase V1 fills a real gap and is deterministic. Phase V2 defines a careful protocol, but its exit criteria check only that the output parses, never that the scores are valid, and its results are placed in front of the human reviewer. Recommended: split the plan, build V1 early from 3D geometry, and put a calibration gate in front of V2.

### A.2 Claims that checked out

| Claim | Evidence |
| :--- | :--- |
| The current critic renders `192 px` panels with text badges and puts the subject in the prompt | [`vqa_critic.py`](../../../src/mixer_architect/verification/vqa_critic.py) lines `133–148`; labels drawn in [`dual_renderer.py`](../../../src/mixer_architect/verification/dual_renderer.py) lines `746–747`. |
| The scoring script rejects non-human rows | [`score_blinded_responses.py`](../../../scripts/score_blinded_responses.py) lines `228–229`. |
| `Qwen3-VL-8B-Instruct-4bit` is pinned | [`model-provenance-lock.json`](../../../model-provenance-lock.json), entry `qwen3_vl_8b_mlx`. |
| `CellKey.provider_profile` exists, default `OFFLINE_DETERMINISTIC` | [`schema.py`](../../../UAT/uat_harness/schema.py) line `61`. |
| No build-quality warning reached `result.json` for the boxy airplane | Confirmed in the 11 December attempt directory. |

### A.3 Findings on telemetry (V0, V1)

1. **The oracle constant does not match the plan's own taxonomy.** The 11 December airplane has `94` parts: `2 × 85984` slopes, `2 × 3070b` tiles and `1 × 3957b` antenna, with the rest plain bricks and plates. Under the V1 families, tiles and the antenna are not `RECTANGULAR_BOX`, which gives `89 / 94 = 0.9468`, not the `0.9574` that V0 asserts with `==`. That model is also not the baseline: at `38dc3e6` the golden biplane has `101` parts and scores `96 / 101 = 0.9505`. The test should compute the value from a frozen fixture, and the boxy model has to be frozen first, because it lives only in git-ignored `UAT/runs/`.
2. **The title source is missing the most common part.** `COMPILED_LDRAW_CATALOG` has no record for `13` base-catalog molds, including `3023` (plate `1 × 2`), which is `26` of the biplane's `101` parts, plus `3660`, `3665` and `60481`. A classifier keyed on that catalog's titles would leave a quarter of the model unclassified. It needs a fallback to the base catalog's `BrickPrimitive.name`, and a test that every calibrated ID lands in exactly one family.
3. **`wingspan_to_fuselage_width` already exists in 3D.** `check_bilateral_wingspan_aspect()` ([`semantic_checks.py`](../../../src/mixer_architect/verification/semantic_checks.py) line `342`) isolates the fuselage core and returns span over fuselage width from part boxes, with a pass threshold of `2.2`. Re-deriving the ratio from pixel masks, behind a heuristic that guesses the subject domain from a centreline strip, adds a second definition that will disagree with the first. Reuse the function, and take the domain from the bundle's intent or `semantic_role`.
4. **Pixel-derived metrics tie telemetry to the browser.** The plan computes silhouette metrics from the WebGL contact sheet, yet the new `critique` command accepts a bare `.mpd`. That creates two mask sources with different numbers. The repository already has a Python orthographic rasteriser and an unbadged renderer. Compute every geometric metric from `.dat` triangles in LDU, so V1 runs in CI with no browser, and keep the contact sheet for people and the vision model.
5. **Piece-count fractions are easy to move without improving the model.** A handful of `1 × 1` tiles shifts `rectangular_box_fraction` as much as reshaping a wing. Report a surface-weighted companion, such as the share of upward-facing area that is studded, and treat the count fraction as secondary.
6. **`surface_step_roughness_px` is not specified enough to implement.** It names two different fitting methods, is measured in pixels so it changes with tile size and model scale, and gives no definition of a "sloped region". Either define it in LDU on a height profile or ship it as experimental and outside any gate.
7. **The hard assertion would turn green cells red by design.** `open_catalog_not_overly_boxy` is added to `airplane.generate-bundle-reopen` and the teapot scenario, whose required assertions are about bundles and silhouettes. No baseline has been measured for the teapot relief. Record telemetry for one release, look at the distribution, then ratchet a threshold in a scenario whose purpose is expressiveness.
8. **Names drift inside the plan and across plans.** `open_catalog_blockiness_warning` (V0) against `open_catalog_blockiness_flagged` (V1); `sculpted_slope_wedge_tile_fraction` here against `sculpted_aerospace_fraction` in the Issue `#16` plan; `"NOT_RUN_OFFLINE"` against the existing enum value `VlmCritiqueStatus.NOT_RUN`. Pick one of each before any schema is written.
9. **This module is a dependency of the Issue `#16` plan, not a follow-up.** That plan's first phase asserts on these exact metrics. V1 has to land before it.

### A.4 Findings on the vision passes (V2, V3)

1. **There is no validity gate.** Exit criterion 3 passes when the rubric "validates" on mock fixtures and on the live model. Nothing requires that an 8B 4-bit model can name a good brick airplane unprompted, rank a good build above a bad one, repeat its own scores, or cite the correct tile. Without that, the release report publishes numbers of unknown meaning. Add a calibration set of known-good, known-bad and nonsense controls, with a required ordering and a repeatability tolerance, before any score reaches a report.
2. **Showing model output beside pending cells biases the human review.** V3 places Pass 1 guesses and Pass 2 scores "alongside each `PENDING_REVIEW` cell". A reviewer who reads "top guess: airplane, 4 / 5" first is no longer an independent check. Reveal the automated critique only after the human verdict is recorded, or keep it in a separate section the reviewer opens afterwards.
3. **Pass 2 is told the answer to one of its own axes.** It receives `rectangular_box_fraction` in its header and is then asked to rate specialty-part selection. The rating will track the number. Withhold telemetry from Pass 2, or label that axis as telemetry-conditioned and exclude it from any agreement statistics.
4. **The blindness mechanism is described two ways.** V2 says blindness is enforced by a signature that accepts only an image path, and V0 says a sanitiser raises when metadata strings are passed. With that signature there is nothing to pass. Detecting badge text in the image would need text recognition. A simpler rule: Pass 1 accepts only an artifact whose manifest role is the unbadged contact sheet, and the sanitiser's job is limited to the fixed prompt string.
5. **Effective resolution may be no better than today's.** A `1920 × 1280` sheet with six tiles can be downscaled by the model's image-token budget to a few hundred pixels per tile, close to the `192 px` the plan criticises. Record the pixel budget actually used, or send the tiles as separate images. The current call also caps output at `48` tokens, which the structured reports will exceed.
6. **Semantic matching needs a synonym source, and one exists.** "Deterministic scorer" is not defined. `is_aircraft_hit()` in the scoring script and the synonym map in `intent_interpretation.py` already encode accepted terms. Reuse them instead of adding a third list.
7. **A new provider profile changes the matrix denominators.** `provider_profile` is part of `CellKey`. Adding `LOCAL_MLX_VLM_CRITIQUE` creates new planned cells. State that these are separate advisory cells so the published `76 / 76` counts are unaffected.
8. **Determinism is asserted, not shown.** Temperature zero with a pinned snapshot is necessary but does not guarantee identical output across MLX versions or machines. Record the runtime version and test for stability within a tolerance; do not assert bit-identity.
9. **Relationship to the in-loop critic is undefined.** The existing critic triggers a refinement when its score falls below `0.65`. The plan should state that the two-pass critic is UAT-only at first and does not replace or feed that loop.

### A.5 Recommended changes

1. Split into **`#19a` telemetry** (V0 case 1, V1, the telemetry half of V3 and the `critique` command in offline mode) and **`#19b` vision critique** (the rest).
2. Schedule `#19a` before the Issue `#16` plan. Compute it from 3D geometry, fix the classifier fallback, freeze the boxy fixture, and record-only for one release.
3. Add **Phase V2-cal** to `#19b`: a calibration set with pass criteria for ordering and repeatability. Make it a blocking gate for V3's report section.
4. Change the report design so automated critique is hidden until the human verdict exists.
5. Resolve the naming conflicts in finding A.3.8 across this plan and the Issue `#16` plan in one edit.

### A.6 What to keep unchanged

Guardrails 1 to 3 in §2 are correct and should survive any rewrite: automated guesses never enter human denominators, a high model score never overrides a failed deterministic gate, and offline runs record the critique as not run instead of inventing a score.

---

## Appendix B — `Rev 2` Disposition of Appendix A Findings

| Appendix A Finding | `Rev 2` Plan Disposition | Amended Sections & Gates |
| :--- | :--- | :--- |
| **`A.3.1` & `A.3.9` — Split `#19a` telemetry (ship before `#16`), freeze 11 Dec `94`-part fixture (`89/94 = 0.9468`), and rebase on `38dc3e6` (`96/101 = 0.9505`)** | Split plan into **Track `#19a`** (pure-Python 3D telemetry + offline `cli critique`, scheduled before `#16`) and **Track `#19b`** (VLM critique). Computed exact values (`0.9468` on frozen `airplane_touching_unclutched_94.mpd` and `0.9505` on `route_a_biplane_open.json`). | Header, §1.1, §2 Diagram, §3 `Phase V0a & V1`, [`INDEX.md`](INDEX.md) |
| **`A.3.2` — `COMPILED_LDRAW_CATALOG._raw_parts` omits `12` base molds including `3023` (`26 / 101` biplane parts)** | Added 3-tier lookup (`CATALOG_RETRIEVAL_INDEX` / `MOLD_TAXONOMY_CLASSES` -> `BRICK_CATALOG` / `EXTENDED_BRICK_CATALOG` `BrickPrimitive.name` -> `_raw_parts["n"]`) plus `test_v1_all_15684_calibrated_molds_classified` proving `100%` coverage across all `15,684` calibrated IDs. | §1.1, §3 `Phase V1` (#1) |
| **`A.3.3` & `A.3.4` — Reuse 3D `check_bilateral_wingspan_aspect()` and compute all geometric metrics in 3D LDU (browser-free)** | Removed browser-pixel dependency from `#19a`: reused `check_bilateral_wingspan_aspect(assembly)` directly, took `subject_domain` from bundle intent / `semantic_role`, and computed all shape metrics from 3D `.dat` / `AssemblyState` geometry so CLI `critique` and UAT agree `100%`. | §1.1, §3 `Phase V1` (#2), `Phase V3a` |
| **`A.3.5` & `A.3.6` — Add surface-weighted studded-area metric; define step roughness in LDU as experimental** | Added `exposed_upward_studded_area_fraction` via `topo_brick.count_exposed_upward_studs(assembly)` alongside `sculpted_nontile_slope_wedge_count`, and specified `experimental_height_step_rms_ldu` (`4 LDU` height profile vs. `epsilon = 12 LDU` RDP polyline) outside all gates. | §1.1, §2 Guardrails, §3 `Phase V1` (#2) |
| **`A.3.7` & `A.3.8` — Record-only UAT rollout on existing cells; unify canonical names across `#16` and `#19`** | Made `#19a` record-only on existing UAT candidate cells (keeping `airplane` & `teapot` green while `#16` enforces dedicated aircraft thresholds), and unified `sculpted_slope_wedge_tile_fraction`, `open_catalog_blockiness_flagged`, and `VlmCritiqueStatus.NOT_RUN`. | §1.1, §2 Guardrails (#3), §3 `Phase V3a` |
| **`A.4.1`, `A.4.5` & `A.4.8` — Add blocking `Phase V2-cal` calibration gate, multi-image `640×640` tile option + `max_tokens = 512`, and tolerance-based repeatability** | Added **`Phase V2-cal`** (`12`-sheet corpus requiring Pass 1 unprimed recognition, Pass 2 `good >= bad + 0.75` ordering & tile citation, and `<= 1`-point repeatability with recorded `mlx`/`mlx_vlm` versions), multi-image `6 × 640×640` tile support, and `max_tokens = 256 / 512`. | §1.2, §2 Diagram, §4 `Phase V2-cal`, `Phase V2` |
| **`A.4.2` & `A.4.3` — Prevent human-reviewer priming on `PENDING_REVIEW` cells and withhold `#19a` telemetry from Pass 2** | Removed `#19a` telemetry from Pass 2's prompt so `specialty_part_selection_1_to_5` is visually independent, and redacted VLM guesses/scores on `PENDING_REVIEW` report rows until after `observation.json` records the human verdict. | §1.2, §2 Guardrails (#2), §4 `Phase V2`, `Phase V3b` |
| **`A.4.4`, `A.4.6`, `A.4.7` & `A.4.9` — Manifest-role blindness check, reuse `is_aircraft_hit()` synonyms, keep `LOCAL_MLX_VLM_CRITIQUE` in separate advisory `CellKey`s, and keep two-pass critic UAT/CLI-only** | Enforced `artifact.role == "contact_sheet_6view"` + fixed zero-interpolation Pass 1 prompt, reused `is_aircraft_hit()` and `intent_interpretation.py` synonyms, isolated `LOCAL_MLX_VLM_CRITIQUE` behind `--include-advisory-vlm-cells` (`76 / 76` `OFFLINE_DETERMINISTIC` cells unchanged), and left `vqa_critic.py`'s in-loop refinement untouched. | §1.2, §4 `Phase V2-cal`, `Phase V2`, `Phase V3b` |
