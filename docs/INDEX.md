# Documentation Index (`docs/`)

Welcome to the **AI-LDRAW-MIXER** (`v0.8.1`, `topo_brick` `v5.4.1`) documentation suite. Start at the root [`README.md`](../README.md) for installation and quick-start commands or [`.kb/INDEX.md`](../.kb/INDEX.md) for living developer/agent invariants and runbooks, then use the guides below for product workflows, formal specifications, UAT plans, research spikes, and historical archives.

---

## Recommended Reading Paths

- **Current `v0.8.1-rc3` Release & UAT Qualification:**
  1. [`../UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md`](../UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md) & [`../UAT/backlog.md`](../UAT/backlog.md) — `80`-cell Chromium + Firefox (`1440×900` & `768×900`) qualification (`60 PASS`, `16 PENDING_REVIEW`, `4 NOT_RUN`, `0 FAIL`), `100 / 100` (`10×` per engine) critical race commissioning, and `UAT-001`–`UAT-013` retest records.
  2. [`plans/archive/enhancement-UAT-capabilities-27Nov.md`](plans/archive/enhancement-UAT-capabilities-27Nov.md), [`plans/archive/remediation-plan-uat-26nov-rc2.md`](plans/archive/remediation-plan-uat-26nov-rc2.md), & [`plans/archive/remediation-plan-uat-26nov.md`](plans/archive/remediation-plan-uat-26nov.md) — Executed `v0.8.1` UAT v2 harness (`Stages 1–4`) and `Phases Z0–Z5` / `R0–R5` remediation specifications.
- **New Users & Product Overview:**
  1. [`overview/project-vision.md`](overview/project-vision.md) — Core mission and design tenets.
  2. [`overview/five-use-cases.md`](overview/five-use-cases.md) — Interactive 3D studio & geometry-conditioned workflows (`UC1`–`UC5`).
  3. [`overview/extended-use-cases.md`](overview/extended-use-cases.md) — Finite-kit text-to-brick, open-catalog modular `.mpd`, and photo-to-brick relief workflows (`Extended-1`–`Extended-3`).
- **Contributors & Architects:**
  1. [`.kb/architecture/system-design.md`](../.kb/architecture/system-design.md) & [`.kb/architecture/data-model.md`](../.kb/architecture/data-model.md) — Living `v0.8.1` system design, `v3.1` bundle contracts, and `topo_brick` `v5.4.1` `topo_brick.api` boundaries.
  2. [`architecture/mixer_architect-technical-requirements.md`](architecture/mixer_architect-technical-requirements.md) & [`architecture/mixer_architect-system-design.md`](architecture/mixer_architect-system-design.md) — Formal functional, conservation, certification, and pipeline specifications (`Rev 2`).
- **Auditors & Study Moderators:**
  1. [`assessments/usability-study-protocol.md`](assessments/usability-study-protocol.md) — Active 5-task usability & blinded 3D WebGL recognition protocol (`human_recognition_status: "UNMEASURED"`).
  2. [`research/deferred-capabilities-qualification.md`](research/deferred-capabilities-qualification.md) — Qualification gates for deferred `FUNCTIONAL_MOTION`, `HYBRID_COMPOSITE`, and 360° image-to-3D capabilities.
  3. [`plans/archive/INDEX.md`](plans/archive/INDEX.md) & [`assessments/archive/INDEX.md`](assessments/archive/INDEX.md) — Historical `v0.1.0`–`v0.8.1` roadmaps and closed code audits.

---

## Directory Structure

```text
docs/
├── INDEX.md                           # This navigation guide
├── overview/                          # Vision & user workflows (INDEX.md)
├── architecture/                      # Active Rev 2 specs + archive/ of early explorations (INDEX.md)
├── plans/                             # Executed v0.1.0-v0.8.1 roadmaps & UAT plans in archive/ (INDEX.md)
├── research/                          # Literature survey, M4 Pro profiling & deferred gates (INDEX.md)
└── assessments/                       # Active usability protocol, 22 Nov UX baselines & archive/ of closed audits (INDEX.md)
```

---

## 1. Product Overview & Use Cases ([`overview/INDEX.md`](overview/INDEX.md))

| Document | Status | Summary |
| :--- | :---: | :--- |
| [`overview/project-vision.md`](overview/project-vision.md) | Active | Statement of intent, core objectives, and guiding tenets uniting `LDRAW-CORE-VIEWER` with `topo_brick` (`16,089` parts). |
| [`overview/five-use-cases.md`](overview/five-use-cases.md) | Active | Five foundational workflows (`UC1`–`UC5`): mesh realization, port snapping, structural X-ray, hero-locked repair, and transactional `.mpd` edits. |
| [`overview/extended-use-cases.md`](overview/extended-use-cases.md) | Active | Three generative workflows: `Extended-1` (finite kit + text), `Extended-2` (open catalog + text with submodel editing), and `Extended-3` (photo relief). |

---

## 2. Architecture & Technical Specifications ([`architecture/INDEX.md`](architecture/INDEX.md))

| Document | Status | Summary |
| :--- | :---: | :--- |
| [`architecture/mixer_architect-technical-requirements.md`](architecture/mixer_architect-technical-requirements.md) | Active Spec (`Rev 2`) | Capability tiers, 5-bucket colored inventory conservation, certification profiles, licensing policies, and `MARC-1`–`5` acceptance criteria. |
| [`architecture/mixer_architect-system-design.md`](architecture/mixer_architect-system-design.md) | Active Spec (`Rev 2`) | 6-contract lifecycle, Pydantic `BrickSceneDSL`, separated `.mpd` vs. physical interface graphs, $O(s^2)+O(s^3)$ `EnvelopeSizer`, dual-mode `.dat` rendering, and post-export gate. |
| [`architecture/archive/INDEX.md`](architecture/archive/INDEX.md) | Archived (`3` docs) | Early pre-`v0.5.0` Option A vs. Option B integration studies and initial `v5.1.0 -> v5.2.0` Phase 11 extension design. |

---

## 3. Implementation & UAT Remediation Plans ([`plans/INDEX.md`](plans/INDEX.md))

| Document | Status | Summary |
| :--- | :---: | :--- |
| [`plans/archive/enhancement-UAT-capabilities-27Nov.md`](plans/archive/enhancement-UAT-capabilities-27Nov.md) | Archived (`Stages 1–4`, `v0.8.1-rc3` Evidence Pack) | Versioned scenario catalogue (`UAT/catalogue/scenarios.v1.json`), `0`-`assert` `AssertionRecorder`, byte-exact `artifact_manifest.json` + PNG `UATAttemptId` offline verifier (`UAT/scripts/verify_evidence.py`), read-only legacy archive importer, `100/100` `10×` Chromium+Firefox critical race commissioning, `pack_sha256` study hygiene, and unified `80`-cell candidate matrix reporting ([`../UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md`](../UAT/reports/2026-11-27-v0.8.1-rc3-candidate-matrix.md)). |
| [`plans/archive/remediation-plan-uat-26nov-rc2.md`](plans/archive/remediation-plan-uat-26nov-rc2.md) | Archived (`Phases R0–R5`, `v0.8.1`) | Delta UAT sign-off closure plan: `documentEpoch`-bound `SaveOperationToken` & Chromium OPFS handle-race matrix (`UAT-013`), Three.js `(X_tb, Z_tb, Y_tb)` handedness parity (`UAT-007`), acyclic budget-retry termination (`UAT-002`), 12-tooth spur-gear `.stl` static control (`UAT-009`), domed teapot belly taper & co-located handle through-hole gate (`UAT-005`), and `<= 750` / `<= 535` frontend LOC sub-targets. |
| [`plans/archive/remediation-plan-uat-26nov.md`](plans/archive/remediation-plan-uat-26nov.md) | Archived (`Rev 2`, `Phases Z0–Z5`, `v0.8.1`) | Initial `v0.8.1` UAT remediation plan (`UAT-001`–`UAT-012` + Appendices A & B): atomic Open, writer-verified `409` sync, SHA-gated F5 refresh, zero-pre-auth epoch-isolated `.dat` loader, orthogonal stock/media controls, `"castle"` `execution_operations` reconstruction, and 3D `.dat` WebGL blinded study pack. |
| [`plans/archive/INDEX.md`](plans/archive/INDEX.md) | Archived (`11` plans) | Completed `v0.1.0`–`v0.8.1` implementation and UAT remediation roadmaps (`Stages A–G`, `Phases E1–E5`, `Milestones M1–M4`, `V1–V4`, `W1–W5`, `Phases X0–X5`, `TB-FIX-01..05`, `Phases Y0–Y5`, `Phases Z0–Z5`, `Phases R0–R5`, and `UAT v2 Stages 1–4`). |

---

## 4. Research, Profiling & Deferred Gates ([`research/INDEX.md`](research/INDEX.md))

| Document | Status | Summary |
| :--- | :---: | :--- |
| [`research/deferred-capabilities-qualification.md`](research/deferred-capabilities-qualification.md) | Active Gate Policy | Engineering qualification gates required before enabling deferred capabilities (`FUNCTIONAL_MOTION`, `HYBRID_COMPOSITE`, and permissive 360° image-to-3D). |
| [`research/spike-s1-provider-qualification.md`](research/spike-s1-provider-qualification.md) | Reference (`Spike S1`) | Empirical Apple Silicon (`64 GB` unified RAM) latency, memory, and transitive license measurements for local MLX and vision backbones. |
| [`research/mixer_architect-research.md`](research/mixer_architect-research.md) | Reference | Literature and systems survey covering constructive solid geometry, VLM visual critique, intrinsic de-lighting, and 3D conditioning. |

---

## 5. Study Protocols & Empirical Assessments ([`assessments/INDEX.md`](assessments/INDEX.md))

| Document | Status | Summary |
| :--- | :---: | :--- |
| [`assessments/usability-study-protocol.md`](assessments/usability-study-protocol.md) | Active Study Protocol | Standardized 5-task unassisted first-time Studio usability protocol (`UT-1..UT-5`) and between-subjects static vs. rotatable 3D WebGL blinded aircraft recognition protocol (`human_recognition_status: "UNMEASURED"`). |
| [`assessments/airplane-assessment-22Nov.md`](assessments/airplane-assessment-22Nov.md) & [`assessments/studio-ux-assessment-22Nov.md`](assessments/studio-ux-assessment-22Nov.md) | Reference Baselines (`2026-11-22`) | Empirical `"airplane"` visual/geometric/viewport baseline evaluation and everyday `Build · Settings · Inspect` Studio UX workflow benchmark. |
| [`assessments/archive/INDEX.md`](assessments/archive/INDEX.md) | Archived (`7` audits) | Closed pre-build, upstream-component, and `v0.3.0`–`v0.7.0` architecture/code audits (`F01`–`F19`, `N01`–`N12`, `A01`–`A09`/`R01`–`R09`, and `22 Nov v0.7.0` architecture assessment). |

---

## Related Repository Indexes

- [`../.kb/INDEX.md`](../.kb/INDEX.md) — Developer & agent knowledge base (current architecture, data model, operations, principles, and dated investigations)
- [`../UAT/README.md`](../UAT/README.md) — Studio user acceptance testing harness, scenario catalogue, and retained `v0.8.1-rc3` candidate reports
- [`../src/INDEX.md`](../src/INDEX.md) — Python backend packages (`mixer_architect` & `mixer_studio_server`)
- [`../frontend/INDEX.md`](../frontend/INDEX.md) — Browser 3D Studio application
- [`../tests/INDEX.md`](../tests/INDEX.md) — Automated unit, server, remediation, and Playwright E2E suites (`176` pytest + `50` Vitest tests)
- [`../benchmarks/INDEX.md`](../benchmarks/INDEX.md) — `MARC-1..5` (`v0.8.1`) benchmarks and 7 controlled ablations
- [`../scripts/INDEX.md`](../scripts/INDEX.md) — Packaging, dataset pinning, UAT matrix, and wheelhouse closure utilities
- [`../vendor/INDEX.md`](../vendor/INDEX.md) — Vendored `topo_brick` (`v5.4.1`, `80` files) kernel boundary
