---
title: First principles
type: product
status: current
created: 2026-11-21
last-verified: 2026-12-11
verified-against: v0.8.1 (a4c1442)
---

# First principles

The five design commitments `AI-LDRAW-MIXER` answers to when making product or architectural trade-offs.

## Physical truth is fail-closed, never advisory

Every generated or edited brick model must be a physically connected, collision-free, statically stable LDraw assembly proven by an independent post-export gate—or explicitly rejected. This rules in AST-isolated certificate replay (`verify_certificate_independently()`, schema `1.1.1`), `execution_operations` trace reconstruction (`reconstruct_execution_trace_from_operations()`), `.mpd == kernel == certificate` multiset checks (`src/mixer_architect/verification/final_artifact_gate.py`), and direct delivered-MPD `.dat` envelope + signed joint-seating checks (`verify_delivered_mpd_dat_and_joints()` in `ldraw_datum_guard.py`); it rules out shipping floating bricks or trusting pre-serialization solver state.

## Finite brick kits are hard conservation laws

When a builder supplies a personal inventory, every `(part_id, color_code)` count is a strict physical budget, not a soft preference. This rules in conserved 5-bucket accounting (`supplied / usable_under_policy / reserved / used / remaining` with `remaining >= 0` in `src/mixer_architect/inventory_ledger.py`), orthogonal stock vs. reference-media controls in Studio, envelope down-scaling to fit small kits, and hiding clashing off-color filler strictly inside enclosed `CORE` volumes; it rules out silent color swaps or `+1` part overruns.

## Capability and evidence honesty over demo theatrics

The studio, CLI, and UAT harness state exactly what was verified, under which assumptions, and by which active models—never fabricating unmeasured scores or human sign-offs. This rules in disclosing single-photo `Route B` as **2.5D bilateral sculptural relief**, separating digital `.dat` alignment (`dat_alignment_status`) from physical brick testing (`physical_validation_status: "UNKNOWN"`), reporting `vlm_evaluated: false` (`vqa_advisory_score: null`) when no VLM critic runs, keeping `human_recognition_status: "UNMEASURED"` until moderated human study responses are collected, keeping UAT `PENDING_REVIEW` and `NOT_RUN` cells distinct from `PASS` (`UAT/scripts/verify_evidence.py`), binding UI `Verified` pills strictly to `isSceneCurrentlyVerified(state)`, and returning `UNSUPPORTED_CAPABILITY` with explicit static-scope guidance for moving `Technic` mechanisms (`FUNCTIONAL_MOTION`).

## AI proposes; deterministic geometry and physics dispose

Neural models (`Qwen3-VL`, `BiRefNet`, `Depth-Anything-V2`) translate messy human prompts and pixels into structured hypotheses (`BrickSceneDSL` parameters, foreground mattes, depth reliefs), while deterministic 3D `(X, Y, Z)` CSG (`manifold3d`), integer `LDU` snapping, and `topo_brick` (`v5.4.1`, `topo_brick.api`) static equilibrium solvers own all geometric and structural decisions. This guarantees `100%` offline reproducibility when needed and prevents LLM coordinate hallucinations from ever reaching an `.mpd` file.

## Permissive, local-first, and license-transparent by default

Out-of-the-box builds run locally (`OFFLINE` or `LOCAL_ONLY`) using strictly `MIT` / `Apache-2.0` SHA-pinned weights (`STRICT_PERMISSIVE_DEFAULT`) and clearly separate `CC-BY-4.0` LDraw geometry from `CC-BY-SA-4.0` LDCad Shadow connector metadata (`ATTRIBUTION_ONLY_CATALOG`). Non-permissive checkpoints (`TRELLIS.2` / `DINOv3`) require explicit `OPT_IN_EXTENDED_WEIGHTS` consent.
