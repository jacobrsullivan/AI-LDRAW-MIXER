# Deferred Capability Qualification Specifications (`Post-V1`)

Per [`mixer_architect-implementation-plan.md`](../plans/archive/mixer_architect-implementation-plan.md) (§3 Stage G) and [`technical-assessment-mixer_architect-20Nov.md`](../assessments/archive/technical-assessment-mixer_architect-20Nov.md), three capabilities are explicitly gated out of Tier V1 (`UNSUPPORTED_CAPABILITY` / opt-in disabled) until their dedicated engineering and verification gates below are passed.

---

## 1. `HYBRID_COMPOSITE` Multi-Regime Scenes (`Route A` + `Route B` Composition)

- **Scope:** Combining a procedural architectural `BrickSceneDSL` base (e.g., castle gatehouse or stone pedestal) with a neural `ConditionedMaterialField` organic sculpture (e.g., dragon perched on the tower roof) under a single shared finite `(part_id, color_id)` ledger.
- **Current V1 Status:** Rejected explicitly by `KernelCapabilityAdapter` (`TerminalStatus.UNSUPPORTED_CAPABILITY`).
- **Required Qualification Gate (`MARC-HYB`):**
  1. Deterministic stud-interface socket carving between `Route A` parent surfaces and `Route B` child base footprints (`min_mated_studs >= 4`).
  2. Two-phase shared-ledger allocation with rollback if the perched `Route B` mass causes joint whole-scene `StaticMechanicsCert` overturning (`eta > 1.0`).
  3. `>= 85%` joint whole-scene `verify_and_seal_final_artifact` pass rate across `n = 25` two-regime scenes.

---

## 2. Single-Photo Optical Material Translucency Inference

- **Scope:** Inferring genuine translucent LEGO elements (`LDConfig.ldr` `ALPHA < 255`, e.g., `47 Trans_Clear` windows, `57 Trans_Orange` beacons) automatically from RGB photographs without confusing background matting (`coverage_matte`), specular highlights, or white walls with glass.
- **Current V1 Status:** `SegmentationResult.coverage_matte` is strictly isolated from `material_opacity` (`1.0` everywhere unless explicit material tags or `enable_material_translucency=True` are set).
- **Required Qualification Gate (`MARC-TRANS`):**
  1. Dedicated glass/translucency material classifier evaluated on `n = 40` paired opaque-white vs. clear-window photos.
  2. False-translucency rate `<= 2.0%` on opaque anti-aliased silhouettes and specular plastic surfaces.

---

## 3. Functional Multi-Pose Moving Mechanisms (`RequiredMotionMode.FUNCTIONAL_MOTION`)

- **Scope:** Working drawbridges, rotating windmill rotors, geared winches, and hinged doors certified across a continuous motion range `q in [q_min, q_max]`.
- **Current V1 Status:** `router.py` classifies functional-motion prompts as `RequiredMotionMode.FUNCTIONAL_MOTION`, and `KernelCapabilityAdapter` returns `UNSUPPORTED_CAPABILITY` so static equilibrium certificates are never misrepresented as kinematic clearance proofs.
- **Required Qualification Gate (`MARC-KIN`):**
  1. Upstream `topo_brick` swept-volume `2 LDU` CSG collision checker across discretized joint trajectories `q_0 ... q_K`.
  2. Multi-pose 6-DoF static/quasi-static wrench feasibility across all trajectory samples plus joint-pin torque limits.
