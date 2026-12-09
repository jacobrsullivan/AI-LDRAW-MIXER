# Technical Assessment: `mixer_architect`

**Assessment date:** 20 November 2026

**Project:** `AI-LDRAW-MIXER`

**Primary documents:** [Technical requirements](../../architecture/mixer_architect-technical-requirements.md) and [System design](../../architecture/mixer_architect-system-design.md)

**Assessment basis:** Document review, targeted inspection of the local `topo_brick` implementation, and checks against upstream model documentation and research publications. No model inference, performance benchmark, physical build test, or complete kernel correctness audit was conducted for this assessment.

## 1. Overall assessment and development recommendation

`mixer_architect` has a credible architectural foundation: use AI to interpret intent and propose explicit geometry, and use a deterministic kernel to select, assemble, and validate actual bricks. The separation between procedural architecture and organic reconstruction is useful, as are the reusable macro library, finite-inventory planning, bounded refinement, and independent verification gate. Together, these could produce a practical generative brick-design system with substantially better control than unconstrained generation of LDraw coordinates.

**Proceed with a staged engineering programme, but do not treat the present specifications as an implementation-ready commitment to all features, latency targets, or guarantees.** They combine mature engineering patterns, substantial unfinished kernel work, and experimental perception capabilities without consistently distinguishing their readiness. A useful architectural MVP is defensible. The complete combination of arbitrary photographs, accurate recovered materials, functional mechanisms, strict inventories, native Mac inference, and universally certified results remains a research and integration programme.

The most consequential findings are:

1. **The required kernel contract is not implemented in the inspected checkout.** Colour-coupled inventory, hollow-shell policy, compositional realization, view priority, and certificate schema `1.1.0` are proposed extensions. The current source exposes shape-only inventory and certificate schema `1.0.0`. These are release dependencies, not small adapter tasks.
2. **The proposed default reconstruction stack conflicts with the model-licensing requirement.** TRELLIS.2's configured image encoder is DINOv3, whose weights use a custom Meta licence. An MIT top-level repository does not make the full inference dependency graph MIT/Apache-only.
3. **Skipping UV baking is a sensible optimization, but does not substantiate the Mac latency or memory budget.** Current port measurements show substantial work before export. The direct material-field adapter still needs implementation and qualification.
4. **The hollow-shell formula is not a sound general capacity model.** Fixed-spacing internal ribs introduce a cubic term as scale increases. Inventory volume also cannot establish tileability, connection availability, or colour feasibility.
5. **Certification must be precisely scoped.** Analytical equilibrium, insertion checks, inventory bounds, prompt fidelity, material reconstruction, and physical hardware validation are different claims. Passing one does not imply the others.
6. **Several promised behaviours lack complete system contracts.** These include hybrid composition, functional hinges, stable identities during edits, scene-wide inventory allocation, camera calibration, no-solution results, and final artifact verification after export.

The recommended first product is **bounded procedural text-to-brick generation using a small supported macro set, explicit foundation assumptions, finite coloured inventory, deterministic semantic checks, and a certified final export**. Uploaded meshes can exercise the organic conditioning boundary without introducing neural reconstruction immediately. Local photo reconstruction should graduate from an experimental provider only after measured quality, resource, and dependency gates pass.

## 2. Evidence, scope, and current implementation state

### 2.1 What was reviewed

The two primary specifications were read alongside the [research review](../../research/mixer_architect-research.md), [implementation plan](../../plans/archive/mixer_architect-implementation-plan.md), [kernel extension design](../../architecture/archive/topo_brick-extension-tech-design.md), project vision, use cases, existing component assessments, and both integration architecture options.

The local `AI-LDRAW-MIXER` repository at commit `cf89ba39ccd78434c9e0cc4bca0599378f6f0359` contains design documentation and no implementation package or runnable architect test suite. Consequently, its timings and MARC outcomes are targets or inherited claims, not measured results for this system.

Targeted kernel inspection used `~/Developer/topographical-tensors` at commit `4d8eaa83aba8b0118db750c6a9892ae19c223191`. The local `docs/five-extensions.md` was present as an untracked specification. This assessment does not infer the state of other branches or remote releases from that checkout.

| Evidence | Direct observation | Implication |
| :--- | :--- | :--- |
| [`construction_kernel.py`](https://github.com/jacobrsullivan/topographical-tensors/blob/main/src/topo_brick/kernel/construction_kernel.py), `TopoBrickKernel.realize`, around line 4236 | Accepts `inventory_counts: Dict[str, int]`; the proposed coloured inventory, shell, scene-graph, landmark, and view-priority arguments are absent. | Build against a versioned adapter and capability checks; the planned API cannot be assumed available. |
| [`independent_verifier.py`](https://github.com/jacobrsullivan/topographical-tensors/blob/main/src/topo_brick/evaluation/independent_verifier.py), constant near line 49 and verification near line 1192 | `CERTIFICATE_SCHEMA_VERSION = "1.0.0"`; inventory replay counts `part_id`, not `(part_id, color_id)`. | Existing replay cannot establish NFR-5's exact colour-inventory guarantee. |
| Same kernel, `certify`, around line 2486 | Prefix/insertion verification depends on execution traces; imported untraced assemblies can report `UNKNOWN`. | A bare imported MPD cannot automatically inherit a full build-sequence certificate. |
| [`five-extensions.md`](https://github.com/jacobrsullivan/topographical-tensors/blob/main/docs/five-extensions.md) | Explicitly proposes new APIs, certificate changes, recursive subtrace replay, and qualification gates. | The kernel work is a substantive separate workstream. |
| [Existing viewer assessment](assessment-core-viewer.md) | Reports flat parsing, identity churn, missing step support, and colour-handling limitations. | Treat these as integration dependencies to recheck against the chosen viewer revision; viewer source was not re-audited here. |

The distinction throughout this assessment is between **observed source behaviour**, **upstream-reported evidence**, and **engineering recommendations**. Proposed tests and release gates below have not already passed.

External sources were checked on 20 November 2026. Links to moving branches describe the versions inspected on that date; the retrieved `trellis-silicon` README had Git blob SHA `1fd71c4afcabb4c3ef94618de1dc686856bfef19`. Upstream benchmark figures are cited with their hardware and are not substituted for local measurements.

### 2.2 Research supports the patterns, not the proposed guarantees

SceneCraft supports scene graphs, reusable functions, and rendered feedback as useful scene-generation techniques. CADCodeVerify supports iterative visual questioning and correction of CAD programs. Neither establishes this project's particular Mac timing, tower-count accuracy, inventory feasibility, or physical qualification. [SceneCraft paper](https://proceedings.mlr.press/v235/hu24g.html), [CADCodeVerify paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/81a934cd364e18ea6fdeaf57a93c17d4-Paper-Conference.pdf).

LEGO-Maker's relevant contribution is image anchoring followed by functional semantic decomposition and structured 3D fusion. It concerns modular generated 3D assets; its name should not be read as evidence of finite-inventory LDraw assembly. The proposed Route B adopts image anchoring but does not implement the paper's full decomposition/fusion mechanism, so its reported benefits do not transfer automatically. [LEGO-Maker, ICCV 2025](https://openaccess.thecvf.com/content/ICCV2025/html/Zhang_LEGO-Maker_A_Semantic-Driven_Algorithm_for_Text-to-3D_Generation_ICCV_2025_paper.html).

The research document also rejects some autoregressive alternatives because a spanning-tree representation allegedly destroys mechanically useful cycles. That is too categorical: a serialization tree can coexist with geometric contacts or explicitly encoded non-tree edges. The relevant comparison is measured quality, feasibility, compute, and inventory performance under equal conditions. Keeping the deterministic kernel is a reasonable decision without relying on that stronger claim.

## 3. Requirements assessment and traceability

### 3.1 Functional requirements

| Requirement | Assessment | Required clarification or change |
| :--- | :--- | :--- |
| **FR-1: Inputs and inventory** | Feasible, but canonicalization is more involved than file parsing. | Specify colour namespaces, recursive MPD counting, inherited colours, variant substitution, unsupported items, set revisions, and the effective inventory after licence filtering. |
| **FR-2: Routing** | Useful decomposition, overly rigid dispatch. | Route by geometric structure as well as modality. A building photograph may benefit from procedural reconstruction; an organic text prompt may contain hard architectural constraints. Support route override and capability-based rejection. |
| **FR-3: DSL and sanity gate** | Strongest near-term foundation. | Use a declarative bounded AST, explicit units, typed interfaces, and separate hierarchy/contact graphs. Limit timing claims to a defined scene size. Validate semantics after realization as well as before it. |
| **FR-4: Organic conditioning** | Plausible experimental pipeline; absolute guarantees are unsupported. | Replace “true” albedo and guaranteed manifold output with estimated materials, confidence, conditioning checks, and measurable repair tolerances. Qualify direct field extraction on an exact provider revision. |
| **FR-5: Inventory sizing** | Good need; proposed volume model is insufficient. | Correct shell/rib scaling, use an explicit capacity proxy, account for per-mold/colour scarcity and connection constraints, and search an adaptive discrete portfolio. |
| **FR-6: Visual verification** | Valuable secondary quality control. | Check exact predicates deterministically; use VQA for perception and aesthetics. Define calibrated reprojection, loop budgets, failure routing, and terminal outcomes. |
| **FR-7: Locked editing** | Substantial missing architecture. | Introduce persistent instance IDs, scene revisions, inventory semantics, lock invariants, context-aware repair, and atomic commit/revert. Address imported scenes without traces. |
| **FR-8: Infeasibility** | Current wording cannot hold for arbitrary input. | Allow no certified result. Distinguish proven infeasibility from search exhaustion. Label missing-part suggestions as heuristic unless an optimization certificate proves minimality. |

“Hinged drawbridge” in FR-1 also establishes functional requirements absent from the later acceptance criteria. A hinge-shaped detail or a static open-panel pose is not evidence of a working drawbridge. Either specify mechanism validation or identify functional motion as deferred scope.

### 3.2 Non-functional requirements

| Requirement | Assessment | Recommended disposition |
| :--- | :--- | :--- |
| **NFR-1: MIT code; MIT/Apache default weights** | Clear policy, inconsistent proposed provider graph. | Preserve the policy and audit every transitive checkpoint, code dependency, and fallback. TRELLIS.2/DINOv3 requires an explicit resolution. |
| **NFR-2: Runtime tiers** | Sensible product goal, undefined feature parity. | Publish a tier/capability matrix. Offline DSL mode is useful without claiming offline natural-language or image synthesis. Native Mac operation may require Metal build tools despite being CUDA-free. |
| **NFR-3: Latency** | Ambitious hypotheses rather than demonstrated SLAs. | Treat as provisional SLOs; specify input limits, hardware, concurrency, warm/cold state, retries, and the exact completion event. Add organic-text and hybrid budgets. |
| **NFR-4: 32 GB ceiling** | Potentially achievable with scheduling; not established by the component table. | Measure combined physical memory footprint under the intended workload, including model loading, GPU allocations, caches, worker duplication, and temporary artifacts. |
| **NFR-5: Certified outputs** | Appropriate invariant if the contract is made precise. | Gate the final composed artifact, inventory ledger, and export; required `UNKNOWN` checks must block certification. Track request success separately from certification of delivered builds. |

The system should promise that **every delivered artifact bearing a specified certification profile passed that profile**. It should not promise that every valid request will yield an artifact. This distinction preserves both integrity and useful failure reporting.

## 4. Architecture and contract changes

### 4.1 Preserve the planner/kernel boundary

The proposed seven modules provide a reasonable package decomposition, but a provider registry is infrastructure, not an orchestration policy. Add a job coordinator, target-normalization boundary, explicit composition stage, and final delivery gate. These can be small modules rather than separate network services.

A robust lifecycle is:

```text
Request + immutable scene/inventory snapshot
  -> input validation + provider/policy capability check
  -> intent contract: hard predicates, preferences, assumptions
  -> procedural target / conditioned organic target / hybrid composition
  -> normalized target bundle + discrete candidate plans
  -> realization + deterministic physical and semantic checks
  -> bounded visual critique and refinement
  -> final scene assembly + export round-trip + independent verification
  -> atomic result publication with evidence
```

The physical solver remains the authority over placements, contacts, insertion, and equilibrium. The architect owns meaning, target quality, orchestration, and user-visible claims. It should neither duplicate the mechanics solver nor silently elevate geometric approximations into physical proof.

### 4.2 Define the missing shared contracts first

The following are recommended contract concepts, not claims about existing APIs:

| Contract | Essential information |
| :--- | :--- |
| `ArchitectRequest` | Schema version; text/image/mesh references; scene revision; inventory snapshot and whether it is total stock or remaining stock; edit scope; locks; foundation choice; hard constraints; preferences; provider/network policy; deadline and inference budget. |
| `IntentSpec` | Stable predicate IDs; originating prompt spans; explicit versus inferred constraints; minimum dimensions; cardinality; optional features; required function; permissible simplifications. |
| `TargetBundle` | Units and coordinate frame; immutable geometry or field reference; material channels and colour space; semantic regions; local-to-world transforms; required empty regions; assembly interfaces; camera model; provenance and confidence. |
| `CandidatePlan` | Target hash; integer dimensions; shell policy; component allocation; effective inventory; search budget; seed; expected resource demand. |
| `CandidateResult` | Actual placed instances; execution trace; per-profile certificate statuses; exact ledger; deterministic predicate results; visual scores; diagnostic evidence; stage timings. |
| `ArchitectResult` | Terminal status; selected candidate; exported MPD and hashes; certification profile; verifier/schema/catalog versions; achieved and unmet requirements; suggested next actions; provenance manifest. |

Use explicit statuses such as `SUCCEEDED`, `CERTIFIED_PARTIAL`, `NO_CERTIFIED_RESULT_WITHIN_BUDGET`, `PROVEN_INFEASIBLE_IN_SCOPE`, `UNSUPPORTED_CAPABILITY`, `INVALID_INPUT`, `CANCELLED`, and `FAILED`. A partial result must expose unmet semantics and never be confused with full prompt satisfaction. A proof of infeasibility needs the exact bounded problem to which it applies.

### 4.3 Separate scene hierarchy from physical connectivity

An MPD hierarchy describes reusable definitions and their instances. A physical contact graph describes which bricks or rigid groups connect. Those graphs serve different purposes: a roof can bridge two walls; a bridge deck can rest on two piers; an arch depends on contacts around a cycle. A single `parent` field cannot express all of this.

Use an acyclic definition/instance hierarchy for serialization and ownership, plus explicit interface constraints between components. Give each interface a frame, connector family or bearing intent, permitted alignment, clearance region, and required support role. The kernel should choose actual legal parts and contacts at those interfaces.

For hybrids, introduce explicit placement and shared constraints before realization. A dragon perched on a tower requires matched scale, a contact interface, shared inventory allocation, combined loading, and whole-scene verification. Independently certified dragon and tower submodels do not establish that the assembled scene is stable or insertable.

### 4.4 Resolve integration ownership

The [project vision](../../overview/project-vision.md) calls for untouched upstream dependencies, while the [alternative design](../../architecture/archive/technical-design-overview-alternative.md) proposes integrated copies. The kernel extension roadmap requires changes inside `topo_brick`, regardless of packaging.

Recommended default: develop kernel extensions in their owning repository, release a pinned capability-bearing version, and consume it through an adapter. Record a separate architecture decision for viewer reuse versus maintained integration. Do not let an unresolved repository strategy produce two divergent implementations of certification. Even with upstream-first development, the mixer must own its job lifecycle, semantic contracts, identity layer, and result manifest.

## 5. Route A: procedural synthesis, geometry, and semantics

### 5.1 Use a declarative DSL with bounded execution

The DSL is the most promising part of the proposal. A compact macro invocation can express a courtyard, one tower, and a gate more reliably than hundreds of brick placements. It also supports reproducible regression tests and localized edits.

Remove the ambiguity in “JSON/Python DSL.” The LLM should emit schema-validated data. Trusted Python implements the interpreter and macros; generated Python should not execute in the server. Bound AST size, nesting, primitive counts, tessellation resolution, and dimensions. Reject non-finite numbers, cycles, unknown operators, and malformed references before any CSG or model-provider work.

Each macro needs a version, parameter domain, semantic outputs, interface definitions, and a known qualification envelope. Verification at three scales does not establish correctness for all parameter combinations. Exercise boundary dimensions, narrow piers, roof spans, half-stud offsets, and the interaction of cutouts with scaling.

### 5.2 Fix units and the worked example

The specifications mix studs, plates, courses, and LDU. Define whether a course is one plate or one brick. Use typed dimensions or compile to integer LDU with explicit lattice constraints. If half-stud architecture is supported, specify where `10 LDU` offsets are valid rather than asserting universal whole-stud alignment.

The castle example in system-design §3.2 exposes a concrete ambiguity. Its roof begins at plate 39 and has height 12 plates, so its top is `51 × 8 = 408 LDU`. The finial's `box_studs` begins at `51/3` on the vertical axis. If that axis is measured in studs like the name implies, its height is `17 × 20 = 340 LDU`, below the roof top. The entire example finial box then lies below the stated apex. If another vertical unit is intended, the schema does not say so.

Replace such arithmetic with typed anchors, for example a roof-apex reference plus an explicit LDU offset. This also prevents proportional rescaling from detaching landmarks. The example's `3.5`-stud radius and `1.5`-stud wall thickness require an explicit half-stud policy.

### 5.3 The sanity gate is an early rejection filter

Root grounding and approximate parent overlap are useful checks. They do not prove connector compatibility, load transfer, insertion order, or stability. “At least two studs of planar/lateral contact” does not specify an area, port count, or force-bearing relation. Two surfaces can touch while providing no viable clutch connection; a valid single-stud detail may fail an arbitrary overlap rule.

Split validation into inexpensive syntax/units/reference checks, bounded geometric checks, and kernel mechanics. Keep the `<15 ms` goal only for a declared workload envelope and a defined subset of checks. CSG compilation below `<10 ms` similarly needs limits on primitive count and tessellation; arbitrary Boolean scenes cannot carry an unconditional timing guarantee.

Use actual CSG output to check connected components, volume orientation, minimum feature thickness, and retained openings. Watertightness alone does not establish the intended shape: an accidentally filled doorway can be perfectly watertight.

### 5.4 Preserve semantic constraints through discretization

Typed target geometry can contain exactly one tower while the realized model lacks its roof, merges it into a wall, or loses a doorway during discretization. Keep semantic region identifiers and obligations through compilation and realization.

For each explicit predicate, define a post-realization test. Examples include a minimum tower height above the wall, a required roof coverage, and an entrance corridor of specified width and height. Check passability as connected empty space through the built model, not just the absence of support pillars in one box. Confirm whether `forbidden_support_boxes` applies to all placement and repair paths before relying on it to exclude every brick.

Axis-aligned boxes are also an approximation to curved arches. An arch's bounding box can reserve too much air and remove the intended curved boundary. Use a documented union of conservative interior boxes or a richer exclusion field, then audit the final clearance.

The example router derives an enclosed courtyard and entrance from “castle with a single tower.” Those are plausible defaults, not explicit user demands. Preserve that distinction: hard constraints originate from the request or an accepted preset; inferred design choices remain editable preferences. Do not truncate hard requirements to an arbitrary three-to-six-question VQA checklist.

## 6. Inventory ingestion, sizing, and optimization

### 6.1 Inventory is a conserved resource with provenance

For MPD bins, recursively count leaf part instances, respecting repeated submodel references and inherited colours. Do not count a model definition once if it is instantiated multiple times. Detect cyclic references and unresolved parts. Rebrickable and BrickLink IDs and colour codes need versioned mappings into the chosen LDraw catalog.

Mold equivalence is not necessarily inventory identity. Printed variants, decorated parts, and alternate molds can be mechanically equivalent yet unacceptable substitutions for the user. Retain source identity and record each permitted normalization. Unknown or licence-excluded inventory should be reported explicitly, with separate supplied, usable, reserved, used, and remaining counts.

Retail set IDs also require a data source, revision, spare-parts policy, and offline caching policy. “Open catalog” means unbounded quantities within supported catalog capabilities; it does not guarantee that every mold exists in every colour or that a generated BOM is purchasable.

### 6.2 Replace ambiguous “plastic volume” with an explicit capacity proxy

Actual polymer volume, outer brick envelope, target occupancy, and useful coverage are different quantities. Most System bricks are physically hollow. Comparing a target shell's occupied envelope to actual plastic material volume is inconsistent unless the conversion is calibrated.

Choose a documented proxy such as canonical occupied lattice volume and use it consistently for both inventory and estimated demand. Retain per-part metadata for footprint, height, span, ports, admissible orientations, and colour. A single scalar estimate can bracket scale, but it cannot prove feasibility. A box of tiles and a box of bricks may have similar nominal coverage and radically different ability to construct a tower.

Global colour proportions are likewise insufficient: plentiful grey plates do not supply a missing grey arch. Coarse pre-flight checks should identify bottlenecks in height, roof span, connector families, footprint residue classes, and colour-by-mold availability.

### 6.3 Correct the shell/rib scaling model

System-design §3.4 proposes:

$$
V_{\mathrm{shell}}(s) \approx t_{\mathrm{wall}} A_0s^2 + \frac{2}{P_{\mathrm{rib}}}V_0s^2.
$$

For dimensionless scale `s`, fixed physical wall thickness, and base surface area `A0`, the exterior-shell term is a useful thin-shell approximation. The rib term is underdefined: if `P_rib` is a physical pitch, it lacks a thickness factor and has inconsistent volume units. More fundamentally, fixed-spacing diaphragms become more numerous as the object grows.

For a simple box with dimensions `L0 s`, `W0 s`, `H0 s`, two families of internal diaphragms of thickness `t_r` and fixed pitch `P` have approximate total volume:

$$
V_{\mathrm{ribs}}(s)
\approx \frac{L_0s}{P}(W_0s)(H_0s)t_r
+ \frac{W_0s}{P}(L_0s)(H_0s)t_r
= \frac{2t_r}{P}V_0s^3.
$$

This approximation neglects overlap and boundary effects, but exposes the missing scaling behaviour. A better coarse model is:

$$
V_{\mathrm{req}}(s) \approx a s^2 + b s^3 + V_{\mathrm{interfaces}}(s) + V_{\mathrm{details}}(s).
$$

Pure quadratic behaviour requires a policy such as a fixed number of ribs, or pitch increasing with scale. That changes unsupported spans and must be validated mechanically. The final estimator should use the same discretized shell/support policy as the realizer. Also avoid hollowing already-hollow architectural wall targets a second time.

### 6.4 Make the candidate portfolio adaptive

The `0.72 V_inv` allowance is a tunable heuristic, not a feasibility bound. Even under the proposal's assumptions, the `1.12 s*` candidate consumes approximately `0.72 × 1.12² = 90.3%` of inventory capacity for a pure shell, or `0.72 × 1.12³ = 101.2%` for solid fill. This can be a useful deliberate probe, but should not be described as staying within a 65–80% reserve policy.

Quantize candidate dimensions before deduplication. At small scales, all three proportional candidates may round to the same grid. Prefer distinct hypotheses: smaller footprint, lower wall/tower height, alternate roof, or thinner admissible shell. Preserve exact counts and minimum opening widths while adjusting dimensions; blind uniform scaling can destroy them.

Use realization diagnostics to update the search. Missing roof stock suggests a different roof or height; a footprint residue problem suggests a dimension change; missing connection parts suggests another interface. Shrinking everything is not a universal repair.

Rank candidates lexicographically: required physical/inventory checks first, hard semantic constraints next, then visual fidelity, useful size, and resource efficiency. A large scale or attractive colour score must not compensate for a missing tower. Normalize soft metrics before combining them, and retain a stable best-so-far candidate with deterministic tie-breaking.

### 6.5 Allocate inventory across the entire scene

Alternative portfolio candidates may each simulate the same initial inventory because only one will be selected. Components that coexist in one candidate must share a single ledger. Reserve interface, landmark, and foundation stock before allowing bulk geometry to exhaust it, and account for stock already consumed by fixed parts during edits.

The proposed per-mold colour flow is well motivated for fixed geometry and separable assignment costs. Pairwise neighbour-colour penalties and shape substitutions require separate treatment; they do not remain the same simple flow problem. A practical implementation can solve assignment, attempt bounded swaps or retiling, and then recertify. Claims of global colour/shape optimality or minimal additional stock should be withheld unless proved.

Hollow structures also reduce the amount of truly hidden interior volume. Courtyard faces, window reveals, translucent surfaces, and areas exposed by opening a mechanism are visible. “Hidden off-colour filler” needs a declared visibility policy rather than simply labelling every non-front face as hidden.

## 7. Route B: image conditioning and reconstruction

### 7.1 Reconstruction estimates missing information

A single image does not uniquely determine depth, rear geometry, physical scale, lighting, or material opacity. A PBR output channel is a prediction of a material property; it is not proof of recovered ground truth. Replace claims that shadows are “never” mistaken for dark plastic with evaluated error targets and uncertainty reporting.

TRELLIS.2 supports PBR attributes and explicitly represents open surfaces and non-manifold geometry. Its model card also acknowledges holes and topological discontinuities in raw output. Therefore, “watertight manifold reconstruction” must be a conditioning step with validation, not an assumed model guarantee. [Official TRELLIS.2 project](https://microsoft.github.io/TRELLIS.2/), [model limitations](https://huggingface.co/microsoft/TRELLIS.2-4B).

Define a mesh/field preparation policy: component selection, finite bounds, normals, small-hole repair, minimum thickness, preserved cavities, and maximum permitted shape change. A generated leaf or animal ear may need thickness to become a realizable brick target. Closing every hole can also destroy handles or openings. Reject or expose materially altered reconstructions rather than silently repairing them beyond recognition.

### 7.2 Direct O-Voxel sampling is promising but needs its own adapter

Avoiding high-resolution UV export is appropriate when the consumer needs coarse occupancy and material samples. However, the design should distinguish geometry generation, material generation, field decoding, mesh extraction, surface repair, and UV baking. Skipping the last step does not remove the earlier ones.

A direct adapter must document sparse-coordinate transforms, voxel size, surface association, channel order, colour encoding, interpolation at boundaries, and missing-sample behaviour. Vertex interpolation can wash out narrow colour regions after decimation. Consider a canonical geometry-plus-material-field target so kernel samples can query source materials without a large intermediary textured mesh. Keep that representation provider-neutral.

Do not treat `skip_uv_bake=True` as an established provider API without pinning and testing it. A geometry-only export switch does not by itself supply validated albedo and opacity arrays to the mixer. Qualify the adapter against the same provider's textured export and controlled reference assets, including thin structures and colour boundaries.

### 7.3 Camera information must survive every transform

A unit viewing vector is adequate for rough view weighting but insufficient for faithful photographic reprojection. The latter also needs projection type, focal length or orthographic scale, principal point/crop, camera pose, image dimensions, and the transforms introduced by segmentation and model normalization.

Grounding the model must transform the camera consistently. Rotating an object to its largest flat face can orient a standing animal onto its side. Use category-aware pose evidence, explicit base hypotheses, and a confidence threshold. Expose an orientation correction when evidence is weak. The kernel, not a “flattest facet” heuristic, determines whether the realized assembly is stable under the chosen foundation.

Keep the original foreground mask and image registration. Do not continually refit a candidate-specific camera to hide shape errors. If camera fitting is part of evaluation, constrain and report it separately. Full objects, cropped subjects, occlusions, multiple subjects, and unknown focal lengths need declared handling.

### 7.4 Separate segmentation alpha from material transparency

Foreground alpha may represent coverage, anti-aliasing, hair, missing confidence, or background removal. It is not interchangeable with optical transparency. A universal `opacity < 0.55` threshold will misclassify some boundaries and thin structures.

Use separate coverage and material fields, plus explicit user material intent. Transparent-material colour matching should be a distinct task because apparent colour depends on background and lighting. LDraw defines transparency through colour metadata, including `ALPHA`; select permitted colours from a versioned `LDConfig.ldr` rather than assuming the numeric interval `32–47` is the complete material definition. [LDraw colour specification](https://ldraw.org/article/299.html).

For the first image-based release, opaque subjects with a clear foreground, a plausible base, and limited occlusion form a more testable scope. Transparent subjects and articulated organic compositions should have separate quality gates.

### 7.5 Evaluate organic text against the original prompt

A generated concept image can omit a requested feature before reconstruction begins. Comparing the eventual brick model only with that image can reward faithful reproduction of the omission. Retain the original intent predicates through the concept, reconstruction, and realization stages. Concept approval can settle aesthetic choices, but it should not silently erase hard counts or functional requirements.

Organic text also incurs concept-image generation and possibly approval time. It needs its own latency definition rather than inheriting the uploaded-photo target.

## 8. Verification, visual critique, and honest result delivery

### 8.1 Define certification profiles

The requirements currently use “100% certified” as shorthand for several different guarantees. Replace that shorthand with named profiles and mandatory check statuses.

| Claim | Evidence needed | What it does not establish |
| :--- | :--- | :--- |
| Geometrically legal assembly | Supported part geometry, legal transforms, collision/contact checks and declared tolerances. | Prompt fidelity, colour accuracy, or empirical durability. |
| Inventory bounded | Exact canonical `(part_id, color_id)` counts against the effective inventory, including all submodels and details. | Optimal use of stock or minimum missing parts. |
| Analytically stable | Full-scene equilibrium under explicit gravity, foundation, friction, connection capacities, and tolerances. | Validity under all real-world loads or calibrated strength for every connector family. |
| Build-sequence verified | Explicit trace with insertion and prefix-stability checks under a declared assembly protocol. | Arbitrary twist-and-weave insertion, hand accessibility, or an automatically understandable instruction booklet. |
| Semantically satisfactory | Hard predicate checks plus stated visual-quality criteria. | Physically calibrated performance. |
| Physically validated | Relevant hardware or sufficiently scoped empirical validation evidence. | Universal validity across untested molds, wear states, or loading conditions. |

The local kernel already distinguishes analytical checks from `PhysicalValidationCert`. Preserve that distinction in the mixer. The existing kernel assessment also limits empirical strength evidence by connector family. Hinges, clips, or axles should not inherit an unqualified claim of hardware validation from stud-tube results.

Make foundation policy mandatory in the request/result contract. `CLUTCHED_BASEPLATE` is a support assumption, not a free physical resource. Include the required baseplate in stock/BOM or explicitly declare it as external equipment. A photo-derived model intended to stand on a table should not silently use the kernel's default clutched foundation.

### 8.2 Verify the final artifact, not only intermediate candidates

The final sequence should be: complete geometry and details; finalize colours and submodel placement; obtain the required kernel certificates; export MPD and trace; independently replay; round-trip the exported MPD; compare flattened parts, colours, poses, hierarchy identity, and ledger; publish an atomic artifact bundle.

Bind the result manifest to hashes for the actual exported MPD, canonical assembly, inventory snapshot, target, execution trace, catalog, and relevant policy/schema versions. A correct certificate for a pre-landmark model does not certify a later embellished export. Replacing a part or recolouring it after verification must invalidate the affected checks.

The certificate and verifier are a trust boundary and deserve their own conformance tests: reject tampered colours, omitted placements, duplicate IDs, stale catalogs, unsupported schemas, incomplete subtraces, and mismatched final artifacts. The existing verifier's separate implementation is valuable, but shared catalog assumptions and discretized collision models remain part of the trusted basis.

For mechanisms, validate intended motion limits, swept clearance, contact behaviour, and stability at the supported configurations. State whether those checks cover sampled poses or a continuous range. The current static pipeline can support a declared static pose without claiming functional motion verification.

### 8.3 Use visual critique where it adds information

Exact counts, required clearances, stock conservation, and lock preservation should use deterministic checks wherever possible. VLMs can assess recognizability, proportions, style, and visible omissions. They should not decide whether a certificate failure is acceptable.

Render at least two modes: a consistent presentation view for human/VLM assessment and a controlled measurement view for masks and material colours. Edge lines and dramatic lighting help readability but can bias colour metrics. Use actual part geometry for final silhouette evaluation; bounding boxes can hide errors around slopes, curves, and arches.

Normalize the camera, background, colour conversion, alpha handling, and resolution. Define which pixels participate in `visible_pixel_mean_delta_e00`. Scoring only the foreground intersection can reward a model that omits difficult areas, so report silhouette coverage and missing regions alongside colour error. Cache geometry and reuse the studio's colour/transform semantics where practical to prevent a “critic renderer” and “user renderer” disagreement.

### 8.4 Bound refinement by actual work

Clarify whether `max_rounds = 3` means three total attempts or an initial attempt plus three refinements. Include DSL repair retries, each scale candidate, and reconstruction reseeds in one job budget. Specify maximum wall time, provider calls, candidate count, and remote cost if applicable.

Classify failures before refinement: syntax, target geometry, inventory, mechanics, camera/mask, semantics, or aesthetics. An incorrect mask cannot reliably be fixed by reducing scale. An impossible part interface should not trigger repeated image reconstruction. Cache unchanged upstream artifacts, hash repeated candidates to detect cycles, and stop when expected improvement is exhausted.

FR-6 describes DSL and sizing feedback, while system-design §3.6 also allows Route B reseeding. That extra operation is expensive and stochastic; give it a separate explicit budget. Preserve best-so-far valid candidates across retries and expose the reason a loop stopped.

### 8.5 Permit an honest no-build outcome

FR-8 cannot guarantee a certified micro-scale model for an empty inventory, incompatible locked geometry, unavailable connector families, or unsupported parts. A size threshold such as `<6×6×4 studs` is also not a universal recognizability threshold.

Return a certified approximation only when one exists, and name the requirements it misses. Otherwise return structured diagnostics without a model. Failure of three candidates is search exhaustion, not mathematical infeasibility. A shortfall report should say “suggested additions for this target and search strategy” unless a defined objective and optimization proof justify “minimum.” Minimum quantity, minimum cost, and minimum variety are different objectives.

## 9. Runtime feasibility, resource control, and model selection

### 9.1 What upstream performance evidence actually supports

The current `trellis-silicon` README reports, on an **M5/32 GB**, approximately **20 seconds loading, 1.6–2.0 minutes generation, and 22 seconds GLB export** for its default 512 pipeline. Its measured default peak footprint is **16.9–18.5 GB** on the sample object. The recommended sparse-convolution path uses Metal kernels; pure PyTorch is a slower fallback. It documents `--no-texture`, and reports remaining non-manifold edges in exported examples. These are upstream measurements, not results on this project's M4 Pro. [Port documentation and measurements](https://github.com/sanchez-kim/trellis-silicon/blob/main/README.md).

This evidence does not support the assumption that texture baking accounts for most of the current Mac pipeline runtime. Direct field extraction remains worth implementing, but its expected benefit must be measured by stage. The local `p50 <60 s` goal should remain experimental until a representative M4 Pro benchmark demonstrates it. The `p90 <150 s` goal also needs diverse inputs and sustained-load testing.

Microsoft reports roughly 3/17/60 seconds for 512/1024/1536 generation on an **H100**, and documents Linux/CUDA requirements with at least 24 GB GPU memory. This supports a hardware- and resolution-specific remote fast path, not a generic 4–8 second HTTP service guarantee. [Official TRELLIS.2 README](https://github.com/microsoft/TRELLIS.2/blob/main/README.md).

### 9.2 Define end-to-end latency budgets

For Route A, instrument:

$$
T_A = T_{queue}+T_{load}+T_{intent}+T_{DSL}+T_{compile}
+\sum_r(T_{portfolio,r}+T_{render,r}+T_{critique,r}+T_{patch,r})+T_{delivery}.
$$

Route B adds segmentation, camera/pose estimation, reconstruction, and conditioning; organic text adds concept generation. Remote execution also includes upload, queueing, worker startup, and download. Include final independent verification and export in delivery timing.

The proposed six-second Route A median is conceivable for a small warm workload with compact output, but must be demonstrated. Constrain LLM output to macro calls and parameter changes, minimize repeated context, and combine intent extraction/routing when useful. Do not equate a first token or a model-only timing with completed validated JSON.

Keep distinct metrics for first progress, first preview, first certified candidate, and final accepted-quality result. Report cold and warm service latencies separately, and do not add component p90s as if the result were an end-to-end p90. User approval time should be explicitly excluded from machine latency while remaining visible in total elapsed time.

### 9.3 Enforce a measured resource policy

The design's memory total is a sum of estimates. It does not establish simultaneous residency, loading peaks, or sustained execution within 32 GB. On unified-memory hardware, record physical footprint together with CPU and GPU allocator telemetry; avoid relying on CPU RSS alone or double-counting overlapping shared allocations.

Introduce admission control for memory-heavy jobs and a device scheduler shared by MLX, MPS, and rendering. Start with one local reconstruction at a time. Release inactive concept/segmentation models at stage boundaries and measure whether model reloading or persistent residency gives the better latency/memory tradeoff. Qualify the 8B and 30B-A3B language-model configurations separately.

Persistent CPU workers are sensible for catalog reuse, but three workers can duplicate caches and contend with inference and rendering. Use an explicit spawn context and initialize GPU libraries only in their owning workers. Keep interactive validation responsive; make portfolio concurrency configurable and compare one, two, and three workers. Pin solver and numerical-library thread counts per worker to avoid oversubscription.

### 9.4 Provider capability is more than a URL

Each provider should advertise supported modalities, exact model/revision, material channels, coordinate convention, device requirements, resource envelope, licence-policy eligibility, determinism limits, cancellation support, and data-processing location. A provider returning only geometry cannot transparently satisfy an albedo/opacity contract.

Use known compatible lockfiles and platform extras rather than broad minimum versions alone. Qualify model loading on clean arm64 macOS and Linux environments. A working model mock validates orchestration, not model availability, quality, or native execution. Offline mode must not perform an implicit download, and local-only mode must not fall back to cloud processing without an enabled policy.

## 10. Licensing and provenance corrections

### 10.1 Audit the full model dependency graph

The official TRELLIS.2 pipeline configuration names `facebook/dinov3-vitl16-pretrain-lvd1689m` as its image encoder and `briaai/RMBG-2.0` as its background remover. The DINOv3 checkpoint carries its own custom licence rather than MIT or Apache-2.0. This is a direct mismatch with NFR-1's default-weight allowlist. [Pipeline configuration](https://huggingface.co/microsoft/TRELLIS.2-4B/blob/main/pipeline.json), [DINOv3 licence](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m/blob/main/LICENSE.md).

The current Mac port replaces the default background remover with MIT BiRefNet, but retains the DINOv3 dependency. [Port dependency and licence notes](https://github.com/sanchez-kim/trellis-silicon/blob/main/README.md). Substituting a different image encoder is not merely a configuration fix: the generative model expects the conditioning distribution it was trained with. Any replacement needs compatibility and quality validation.

There are three legitimate product choices: find and qualify a wholly allowlisted reconstruction stack; make this stack an explicit optional provider; or deliberately revise NFR-1. The specifications currently assume the first without establishing it. Remote hosting does not itself resolve the chosen default-model policy.

The optional Marigold-IID checkpoint is Open RAIL++-M, also outside the stated allowlist. Keep it explicitly separate from permissive default and fallback paths. [Marigold-IID model card](https://huggingface.co/prs-eth/marigold-iid-appearance-v1-1).

For every release, generate a manifest of code packages, checkpoints, encoders, segmenters, quantizations, remote-code modules, catalog data, renderer assets, and notices. Pin revisions and hashes. A top-level MIT badge, or a method described in a paper, is not sufficient evidence that all implementation assets can be included under the same policy.

### 10.2 Distinguish commercial use from ShareAlike avoidance

“Commercial-Safe” is an imprecise label for excluding CC-BY-SA. CC-BY-SA permits commercial use subject to its conditions. Prefer a name such as **Attribution-only catalog** or **Exclude ShareAlike-derived data**, with a separate model-provider policy. [Creative Commons BY-SA 4.0 terms](https://creativecommons.org/licenses/by-sa/4.0/).

The local [`DATA_LICENSE.md`](https://github.com/jacobrsullivan/topographical-tensors/blob/main/DATA_LICENSE.md) states that the full compiled catalog and retrieval index have ShareAlike provenance. Runtime part filtering does not remove distribution obligations for data shipped in a package. Decide separately which catalog artifacts are distributed, which records can be used, and what provenance accompanies outputs. Do not imply that all generated files or bundled data inherit the mixer's MIT code licence automatically.

Apply policy checks to input scenes, locked parts, retrieved macros, repair candidates, landmarks, cached outputs, and renderer dependencies as well as initial mold retrieval. Report when a policy reduces the user's usable inventory. Catalog counts should be computed from the pinned effective catalog and supported realization modes; total registered parts, canonical molds, and actually synthesizable parts are different populations.

## 11. Studio editing, job lifecycle, and operational behaviour

### 11.1 Locked edits need persistent identity and transactions

FR-7 depends on identities surviving parse, export, reparse, and submodel reuse. A submodel definition name is not a unique instance identifier. Persist stable IDs in a sidecar or compatible metadata, and retain the mapping from semantic region to submodel instance to leaf brick IDs.

Lock invariants should cover part identity, colour, world pose, and the relevant hierarchy transform. Keeping a child's local pose unchanged while moving its parent still moves the locked brick. Canonicalize representation before comparing poses, without allowing a tolerance that silently authorizes visible movement.

For an edit, snapshot the scene revision and inventory. If the supplied inventory is total owned stock, subtract all retained parts; if it is already remaining stock, do not subtract twice. Make unlocked existing parts available only when the edit actually removes them. Realize against the whole surrounding scene so support changes cannot destabilize a locked neighbour.

Commit only if the source revision still matches. If the user edits during a long job, return a conflict or rebase and revalidate. Provide an atomic preview diff and accept/revert transaction; cancellation or stale completion must never partially mutate the live scene.

### 11.2 Imported MPDs require an explicit certification policy

An imported MPD may have no trustworthy build order. It may also contain unsupported transforms, unresolved parts, or already-invalid locked geometry. Decide whether the operation reconstructs a complete trace, verifies only the edit relative to a stated existing assembly, or rejects the stronger profile.

This is a material tension between FR-7 and MARC-1: unrestricted editing of arbitrary imported models cannot automatically promise a verified whole-build insertion sequence. Expose the chosen scope. A final-state check must not be labelled as complete build-sequence verification.

### 11.3 Bring asynchronous jobs forward

The implementation plan postpones the job API to MA-5, after the expensive local reconstruction work. Introduce the minimal job state machine, progress events, deadlines, and cancellation in MA-0. It need not have a polished UI initially.

Persist stage artifacts and monotonically numbered events so clients can reconnect. Use idempotency keys to avoid duplicate GPU jobs. Cancellation should stop scheduling further work, signal a worker, and prevent a late result from publishing; if a GPU operation cannot be interrupted immediately, report that behaviour honestly. Recover interrupted jobs into an explicit terminal or resumable state.

### 11.4 Bound inputs and remote execution

Image dimensions, decoded size, mesh complexity, MPD recursion, and primitive counts need limits to protect the local service from accidental resource exhaustion. Use safe XML parsing, catalog-scoped part resolution, and a non-executable DSL. Treat content found in images, metadata, or model responses as input data rather than authority to change policy or invoke arbitrary tools.

Remote workers require authentication, configured destinations, request/result schemas, timeouts, retry rules, and output validation. Record whether images leave the machine and enforce local-only/offline settings. Define cache retention and avoid retaining source photographs or prompts in diagnostic logs by default. No paid deployment is needed to validate these contracts locally with a test worker.

## 12. Evaluation strategy and revisions to MARC

### 12.1 Separate product correctness, quality, and performance

Use three evaluation layers: deterministic contract tests, end-to-end task benchmarks, and hardware/resource qualification. Keep fast CI independent of weights, but schedule real-provider qualification on the supported platforms. Freeze benchmark inputs, inventories, model revisions, macro versions, renderer configuration, seeds, and deadlines.

Report all attempted requests, not only returned models. At minimum, publish full-success rate, certified-partial rate, no-result rate, invalid-input rate, hard-predicate pass rate, certification acceptance rate, latency, peak memory, and provider cost. This prevents a perfect certificate pass rate from concealing very low useful delivery.

### 12.2 Assessment of the five MARC criteria

| Criterion | Problem in current form | Revised evaluation |
| :--- | :--- | :--- |
| **MARC-1: Physical/inventory soundness** | Zero failures among delivered models can coexist with very few deliveries; physical scope is ambiguous. | Require zero accepted violations within the declared certification profile, plus task-delivery rates. Add corrupt-certificate, stale-export, boundary-collision, foundation, and inventory mutation tests. |
| **MARC-2: Architectural fidelity** | “+25%” is ambiguous; a self-generated VQA checklist is not independent ground truth. | Specify relative improvement or percentage points. Use expert-authored hard predicates on held-out prompts, matched model/compute budgets, and confidence intervals. Report per-predicate and whole-prompt success. |
| **MARC-3: Inventory adaptation** | Requirements use 150/400/900 pieces; implementation plan uses 150/400/790. Larger counts do not ensure more useful stock. | Use versioned nested inventories, state the subset rule, and test non-decreasing supported scale at fixed semantic quality. Add independently composed adversarial kits. |
| **MARC-4: Colour/silhouette** | Estimated albedo can become its own ground truth; camera and inventory effects are confounded. | Use controlled albedo/mask references where available, fixed camera registration, raw-photo and conditioned baselines, and separate de-lighting/view-priority ablations. Report failures and inventory-limited ceilings. |
| **MARC-5: Licences and Mac portability** | A missing `CUDA_HOME` does not prove no CUDA dependency; mocks can pass while default models cannot load. | Test clean native installs, actual supported-provider execution, audited transitive assets, offline behaviour, and no silent cloud fallback. Split core compatibility from optional provider qualification. |

Set 10698 is listed as a 790-piece set by LEGO, so the 900-piece requirement needs a separately defined augmented inventory rather than being called a subset of that set. [LEGO set listing](https://www.lego.com.br/caixa-grande-de-pecas-criativas-lego/p).

For MARC-2, 88% of 50 prompts means 44 whole-prompt successes if that is the denominator. That is a useful pilot gate but not a narrow estimate of general capability. Similarly, a 30-photo suite should be stratified by shape, occlusion, lighting, material, and inventory difficulty, with repeated seeds where generation is stochastic. Do not select the final benchmark using the same macro examples used for tuning.

MARC-4 must distinguish material fidelity from reproduction of photographic appearance. An unlit brick albedo image is not expected to reproduce every shaded pixel of the source photo. Use controlled relighting for appearance evaluation or independent material references for albedo evaluation. A monochrome inventory may make a four-unit colour improvement impossible; include feasible controls and report the constrained cases separately without hiding failures.

### 12.3 Tests that materially reduce risk

Prioritize the following tests over large numbers of implementation-mirroring unit tests:

- **Inventory conservation:** nested/reused MPDs, inherited colours, aliases, unknown items, licence exclusions, landmark reservations, and edit stock accounting.
- **Geometry/units:** the worked castle example, narrow openings, boundary scales, half-stud interfaces, roof contacts, and curved cutouts after quantization.
- **Certificates/export:** adversarial colour and pose edits, deleted trace steps, duplicate instance IDs, submodel transform errors, wrong foundation policy, and mismatched artifacts.
- **Composition:** two individually valid submodels that fail when combined, shared-inventory exhaustion, and insertion blocked by previously placed components.
- **Editing:** locks through ancestor transforms, scene-revision races, import without trace, undo/revert, cancellation, and late worker completion.
- **Perception:** cropped inputs, empty masks, thin appendages, transparent edges, wrong up-axis, holes, and measured conditioning distortion.
- **Resources:** cold model load, repeated jobs, concurrent interactive edits, failed workers, thermal/sustained runs, and effective peak footprint.

Useful ablations are macro retrieval on/off, sanity gating on/off, deterministic semantic checking versus VQA-only, single candidate versus adaptive portfolio, shell policy variants, direct material sampling versus baked export, and view priority on/off. Keep compute budgets comparable or disclose the difference.

## 13. Delivery strategy, release gates, and major risks

### 13.1 Re-sequence the implementation plan

MA-0 through MA-6 are directionally sensible, but benchmark construction, job lifecycle, and provider feasibility should begin earlier. The lowest-risk critical path is:

| Stage | Deliverable | Exit evidence |
| :--- | :--- | :--- |
| **A. Contract and dependency proof** | Capability adapter; request/result/target schemas; typed units; inventory semantics; job skeleton; certificate profiles; initial fixtures. | Existing kernel limitations are detected explicitly; no mock is mistaken for an available feature; dependency manifests identify default-policy violations. |
| **B. Deterministic architectural slice** | A small courtyard/tower/gate macro family, CLI/API flow, fixed supported kit, final export/render verification. | End-to-end artifacts retain units, openings, identity, and the available certification scope. Missing kernel features remain explicit limitations. |
| **C. Finite-colour kernel integration** | Extensions 1–2 and colour-aware certificate replay; shared inventory ledger; scarce-kit diagnostics. | Zero accepted colour overruns, including details, retained scene parts, and adversarial tests. |
| **D. Scale, shell, and composition** | Calibrated sizer; adaptive portfolio; Extension 3; Extension 4 as required for modular output. | Representative targets preserve semantics across nested inventories; full-scene traces and inventories verify. |
| **E. Architectural product quality** | Prompt-to-macro synthesis, independent semantic checks, renderer, VQA refinement, stable edit transactions. | Held-out architectural quality gate and measured warm/cold performance pass. |
| **F. Qualified image route** | Uploaded-mesh conditioning first; then exact reconstruction provider adapter, camera/material handling, Extension 5, progress/cancellation. | Real-provider quality, licences, memory, and native execution meet a declared supported envelope. |
| **G. Expansion and release** | Hybrid scenes, richer landmarks, transparent subjects or mechanisms only as separately qualified capabilities; packaging and documentation. | Each capability has evidence, supported limits, and a clear failure contract. |

The Mac reconstruction feasibility spike can run alongside architectural development, but should not block the deterministic MVP. Its output must be a measured decision: adopt the provider, keep it experimental, choose another provider, or revise the target. Avoid making an unverified optimization the prerequisite for the entire product.

Introduce the architectural benchmark and certificate mutation fixtures before implementing the full critic. Move real provider smoke tests and transitive licence checks into initial setup work. Keep performance optimization after functional evidence, except for early feasibility measurements that determine whether the chosen provider is viable at all.

### 13.2 Release gates that should not be negotiated away

1. **Dependency gate:** exact kernel/provider versions and capabilities are known; policy-ineligible defaults are resolved.
2. **Artifact gate:** every certified output matches its verified final assembly, inventory, foundation, and trace; unsupported or unknown mandatory checks block the claim.
3. **Semantic gate:** explicit hard constraints are independently tested; partial results are labelled; impossible or exhausted jobs terminate honestly.
4. **Editing gate:** retained and locked instances survive parsing and transactions; scene-wide accounting and validation pass.
5. **Resource gate:** representative real jobs run within the chosen tier's measured envelope, including loading and sustained operation.
6. **Reproducibility gate:** a clean install can replay deterministic evidence without requiring optional model services, and real-provider qualification can be reproduced separately.

### 13.3 Risk register

Priority describes development sequencing: **P0** blocks the claimed release contract; **P1** threatens major functionality; **P2** affects quality or efficiency after correctness.

| Risk | Priority | Responsible area | Reduction strategy |
| :--- | :--- | :--- | :--- |
| Required Phase 11 APIs/certificate schema unavailable | P0 | Kernel and integration | Pin baseline, implement capability checks, complete extensions with independent replay gates. |
| Default reconstruction violates NFR-1 | P0 | Provider/packaging | Audit transitive weights; qualify an eligible route or explicitly change provider status/policy. |
| Certificate attached to a different or incompletely checked export | P0 | Delivery/verification | Bind artifacts, verify final composition, and use mutation/round-trip tests. |
| Shared inventory or lock state corrupted during composition/editing | P0 | Scene model/planner | Immutable snapshots, persistent IDs, one ledger, revision-checked atomic commits. |
| Mac route misses time/memory envelope | P1 | Perception/runtime | Profile exact adapter, schedule model residency, constrain resolution/workload, retain asynchronous operation. |
| Sizer repeatedly proposes unrealizable targets | P1 | Planner/kernel | Correct scaling law, calibrated proxy, bottleneck checks, diagnostic-driven discrete search. |
| Visual critic accepts semantic defects | P1 | Semantics/evaluation | Deterministic hard predicates and independent benchmark annotations; VQA remains advisory. |
| Image ambiguity or conditioning destroys recognizability | P1 | Perception | Confidence, bounded repair, camera provenance, scoped subject support, useful no-result states. |
| Functional features exceed static certification | P1 | Mechanisms/kernel | Separate static and motion profiles; defer unsupported functions explicitly. |
| Viewer diverges from exported/critic scene | P1 | Studio/rendering | Shared units, transforms, catalog colours, MPD fixtures, persistent identities. |
| Fixed worker count or repeated inference wastes resources | P2 | Runtime | Measured concurrency, caching, candidate deduplication, adaptive stopping. |

This is a multidisciplinary programme spanning geometry, constrained optimization, rendering, model integration, stateful application design, and reproducible evaluation. A reliable calendar estimate should follow the initial contract and provider spikes. The current documents do not justify a fixed completion date or effort estimate, especially while the kernel extensions and native reconstruction assumptions remain unresolved.

## 14. Decisions to capture in the next specification revision

The next revision should turn the design from an aspirational pipeline into a testable engineering agreement:

1. Name the initial supported product scope: procedural architecture first, with organic reconstruction explicitly qualified by provider and subject class.
2. Pin the kernel contract and distinguish implemented capabilities from roadmap items; settle extension ownership and viewer integration strategy.
3. Define semantic predicates, units, target/material/camera representations, shared inventory semantics, and stable scene identity.
4. Replace unconditional reconstruction, manifold, micro-scale, and minimum-shortfall promises with measured outcomes and precise failure states.
5. Correct the shell/rib estimator and worked DSL example; define discrete candidate search and scene-wide allocation.
6. Specify certification profiles and final artifact binding, including treatment of imported scenes, foundations, and mechanisms.
7. Resolve the DINOv3/default-model policy conflict and audit all transitive assets and fallback paths.
8. Rebaseline latency and memory from actual stage profiles; define warm/cold workloads and organic-text/hybrid timing.
9. Revise MARC denominators, baselines, ground truth, inventory fixtures, and quality/performance reporting; create the benchmark before tuning the system.

The strongest development case is a small, reliable architect that produces understandable targets and verifiable brick assemblies, then expands through measured capabilities. Preserving that discipline will make the proposed AI layer useful without weakening the deterministic kernel's value or promising certainty that the perception and search stages cannot provide.
