# AI-LDRAW-MIXER — Project Vision

## Statement of Intent

**`AI-LDRAW-MIXER`** is an interactive, AI-enabled 3D virtual brick studio that unites the visual editing experience of **`LDRAW-CORE-VIEWER`** with the certified geometric, sculptural, and physical construction engine of **`topographical-tensors` (`topo_brick`)**—leaving both upstream open-source projects untouched.

Today, digital brick creation is split across two disconnected worlds:

1. **Interactive Visual Viewers & Text Editors (`LDRAW-CORE-VIEWER`):** Intuitive in the browser for viewing `.ldr` scenes, editing LDraw lines, and dragging pieces in 3D, yet blind to brick physics—allowing parts to float in midair, intersect solid plastic, miss connector ports, or collapse under gravity.
2. **Certified Geometric & Physical Solvers (`topographical-tensors` / `topo_brick`):** Capable of sculpting continuous 3D meshes across a `16,089`-part open catalog, snapping across `6` connector families, masking AI/LLM token streams to `100%` legality, and proving 6-DoF static equilibrium in milliseconds, yet operating headlessly without a live 3D creative canvas.

**`AI-LDRAW-MIXER` bridges these two worlds into a single creative loop.** Users—and the AI models assisting them—can sculpt, snap, remix, inspect, and repair virtual brick creations in real time inside a browser-based 3D LDraw studio where every generated or assisted placement is grounded in real brick geometry and physical buildability.

---

## Core Objectives

1. **Extend Without Forking:** Consume `LDRAW-CORE-VIEWER` and `topographical-tensors` as clean, unmodified upstream dependencies. All UI extensions, coordinate adapters, state synchronization, and AI orchestration live strictly inside `AI-LDRAW-MIXER`.
2. **Turn Any 3D Idea Into a Certified Build:** Let users bring meshes, voxel sketches, existing `.ldr`/`.mpd` models, or natural-language/AI prompts and realize them into high-fidelity, color-matched, structurally stable LDraw assemblies across up to `16,089` parts (with one-click `CC-BY-4.0` commercial-safe filtering and studless tile finishing).
3. **Make Manual & Assisted Editing Effortlessly Legal:** Augment freeform 3D gizmos with live port-manifold snapping, ghost placement previews, finite-inventory tracking, structural stress heatmaps, and hero-locked auto-repair so creative experimentation never breaks buildability.
4. **Pair AI Imagination With Exact Physical Guardrails:** Use `topo_brick` (`realize`, `constrain`, `repair`, `certify`, and independent certificate replay) as the deterministic physical compiler beneath generative 3D and LLM co-builders—so AI handles creative intent while exact math guarantees every brick fits, slides into place, and stands up under gravity.

---

## Guiding Design Tenets

- **LDraw Is the Shared Currency:** Standard `-Y`-up LDraw (`.ldr` / `.mpd`) remains the canonical interchange format between human editors, Three.js rendering, external LEGO CAD ecosystems, and the `topo_brick` kernel, enriched only by non-destructive sidecar metadata.
- **Instant Feedback, Honest Physics:** Common interactive actions (port snapping, collision checks, stability X-rays) target sub-50 ms response times on local Apple Silicon workstations, and when a user-locked design is physically impossible to stabilize, the studio explains *why* rather than silently corrupting the user's intent.
- **Modular Evolution:** Both upstream engines continue evolving independently in public; `AI-LDRAW-MIXER` composes their capabilities through explicit, version-pinned adapter contracts.
