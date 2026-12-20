# AI-LDRAW-MIXER

[![PyPI version](https://img.shields.io/pypi/v/ai-ldraw-mixer.svg)](https://pypi.org/project/ai-ldraw-mixer/)
[![GitHub Release](https://img.shields.io/github/v/release/jacobrsullivan/AI-LDRAW-MIXER?include_prereleases)](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Try AI-LDRAW-MIXER Live in Browser (Vercel 3D Generative Studio):** **[https://ai-ldraw-mixer.vercel.app](https://ai-ldraw-mixer.vercel.app)**  
> **Project Showcase & Architecture Guide (GitHub Pages):** **[https://jacobrsullivan.github.io/AI-LDRAW-MIXER/](https://jacobrsullivan.github.io/AI-LDRAW-MIXER/)**  
> **Companion Live 3D LDraw Viewport & Editor:** **[https://ldraw-core-viewer.vercel.app](https://ldraw-core-viewer.vercel.app)** ([`LDRAW-CORE-VIEWER` Showcase](https://jacobrsullivan.github.io/LDRAW-CORE-VIEWER/))

**AI-LDRAW-MIXER** (`v0.8.1`) is an interactive, AI-assisted 3D virtual brick studio and CLI that turns text prompts, 3D meshes, or reference photos into **physically certified, buildable LDraw (`.mpd`) models**—either across the `16,089`-part LDraw catalog or strictly within the exact colored bricks you already own.

It unites the **[`LDRAW-CORE-VIEWER`](https://github.com/jacobrsullivan/LDRAW-CORE-VIEWER)** browser 3D viewport with the **[`topographical-tensors`](https://github.com/jacobrsullivan/topographical-tensors)** (`topo_brick` `v5.4.1`) construction and static-equilibrium kernel behind a single FastAPI + WebSocket + Three.js studio.

---

## Key Capabilities

- **Build With Your Exact Bricks (5-Bucket Colored Conservation):** Import a LEGO set (`10698-1`), Rebrickable CSV, BrickLink XML, or `.mpd` kit and generate models with **zero `(part_id, color)` overruns**, interior off-color filler hiding, automatic finite/spare stock inheritance across CLI `edit` rounds, and 1-click BrickLink/Rebrickable BOM export.
- **Two Specialized Synthesis Routes:**
  - **`Route A` (Architectural & Structured Builds):** Compiles prompts into a typed `BrickSceneDSL` (`23` parametric architectural, aircraft (`biplane`, `airliner`, `glider`, `delta_jet`), vehicle, vessel, bridge, and mech templates + optional local `Qwen3-VL-8B-4bit` MLX selection), assigns exact 3D `(X, Y, Z)` region colors, sizes envelopes to your kit, and realizes multi-submodel `.mpd` scenes.
  - **`Route B` (3D Mesh & Single-Photo 2.5D Relief):** Conditions watertight 3D meshes or de-lit reference photos (`BiRefNet_lite` foreground matte + `Depth-Anything-V2` 2.5D bilateral relief) into colored sculptural brick assemblies.
- **Everyday 3-Tab 3D Studio (`Build · Settings · Inspect`), `v3.1` `.mixer.zip` Bundles & Progressive 4-Clock Framing:** Open `.ldr`, `.mpd`, loose companion triads, or self-contained `.mixer.zip` verified bundles (restoring custom CSV/XML/JSON kits and `locked_instance_ids`, and repacking even when the original `job_id` is absent); frame models progressively with `SceneManager.onAfterRender` confirmation and user orbit ownership while `.dat` parts stream in; save safely via `Save MPD` / `Save MPD As…` (`mutationSeq` edit-during-save tracking); and recover seamlessly across server restarts (`EXPECT_SCENE_ABSENT` CAS reseed), status disconnects, and budget limits.
- **Building Instructions as a PDF (Beta):** Open or generate a verified model and choose **Export instructions** for a booklet with numbered steps, outlined new parts, sub-assemblies, turn-over signs and a full parts list. Every step is checked by the kernel before anything is drawn. Nobody has yet built a model from one of these booklets, and each booklet says so.
- **Unified Fail-Closed Verification (`v3.1` Target Replay, Unified `IntentInterpretation`, Independent Delivered-MPD `.dat` & Joint Verifier):** Preflight, CLI, and Studio share a single `IntentInterpretation` contract (rejecting unsupported subjects with alternatives rather than silent courtyard fallbacks). Every build, edit, and repair runs inside a terminable session-leader `spawn` worker and passes strict `.mpd` grammar/pose validation (`<= 0.05 LDU`), **independent delivered-MPD official `.dat` envelope & signed joint-seating/orientation checks** (`verify_delivered_mpd_dat_and_joints()`, `<= 4.5 LDU` envelope / `<= 0.5 LDU` contact gap across all `16,089` catalog IDs), planner-free `topo_brick` `v5.4.1` static equilibrium verification (`schema 1.1.1` via torch-free `topo_brick.api`), deterministic `5x5x6 LDU` `Route A` target CSG replay, constructive `ImportedEditEvidence` delta replay, and `VerifiedConstraintContext` `.bundle.json` / `.mixer.zip` sealing.

> **Scope & Honesty (`v0.8.1` Public Beta):** Static equilibrium certificates apply under stated rigid-brick / calibrated stud capacities (`CERT_CORE_STATIC_BUILD`, `CERT_IMPORTED_EDIT_STATIC`, `CERT_EMPIRICAL_STUD_CALIBRATED`), kept strictly separate from `dat_alignment_status` and `physical_validation_status` (`"UNKNOWN"`). Geometric silhouette IoU and structural predicates (`BILATERAL_WINGSPAN_ASPECT`, `AFT_TAIL_EMPENNAGE`) do not establish spontaneous human object naming: **`human_recognition_status` is explicitly reported as `"UNMEASURED"`** until human participants complete [`docs/assessments/usability-study-protocol.md`](docs/assessments/usability-study-protocol.md) (the `4` out-of-band operator / moderated recognition study cells in [`UAT/backlog.md`](UAT/backlog.md) remain open public-beta evaluation benchmarks alongside `76 / 76` passing automated Chromium/Firefox UAT matrix cells and `100 / 100` `10×` race commissioning passes). Single-photo `Route B` builds certified **2.5D sculptural reliefs** by default (`MARC-4C`). Moving `Technic` mechanisms (`FUNCTIONAL_MOTION`) and multi-object `HYBRID_COMPOSITE` scenes are explicitly gated out (`UNSUPPORTED_CAPABILITY`; see [`docs/research/deferred-capabilities-qualification.md`](docs/research/deferred-capabilities-qualification.md)).

---

## Repository Navigation

Every major folder includes an `INDEX.md` explaining its contents, architecture, and commands:

| Directory | Index | Contents |
| :--- | :--- | :--- |
| **`.kb/`** | [`.kb/INDEX.md`](.kb/INDEX.md) | Curated developer & agent knowledge base: system invariants, data model, runbooks, principles, and dated investigations |
| **`docs/`** | [`docs/INDEX.md`](docs/INDEX.md) | Vision, use cases, technical requirements, system design, implementation plans, research, and audits |
| **`src/`** | [`src/INDEX.md`](src/INDEX.md) | `mixer_architect` (compiler, planner, workflows, verifier, CLI) & `mixer_studio_server` (FastAPI/SSE/WS/auth) |
| **`frontend/`** | [`frontend/INDEX.md`](frontend/INDEX.md) | React 18 + Three.js 0.187 + TypeScript 5.9 3D Studio UI, strict `.mpd` parser/serializer, and Zustand store |
| **`UAT/`** | [`UAT/README.md`](UAT/README.md) | Studio user acceptance testing: versioned scenario catalogue (`scenarios.v1.json`), `0`-`assert` `uat_harness` oracles & runner, `100/100` `10×` race commissioning, offline byte/PNG-provenance verifier (`verify_evidence.py`), operator worksheets, and retained `25–27 Nov` (`v0.8.1-rc3`) candidate verification reports |
| **`tests/`** | [`tests/INDEX.md`](tests/INDEX.md) | Automated pytest backend, server, `Phase E0` parity, security/packaging (`Gates M1–M4`, `V1–V4`, `W1–W5`, `X0–X5`, `Y0–Y5`, `Z0–Z5`, `R0–R5`, `27 Nov Stages 1–4`, OSS release hardening & Issue `#15`), and Playwright WebGL E2E tests (`176` pytest + `50` Vitest tests) |
| **`benchmarks/`** | [`benchmarks/INDEX.md`](benchmarks/INDEX.md) | Frozen `MARC-1..5` (Rev 5, incl. dual-arm `MARC-4C` single-subject museum photo regression) & 7 matched-budget ablations |
| **`scripts/`** | [`scripts/INDEX.md`](scripts/INDEX.md) | Upstream `topo_brick` `v5.4.1` verbatim sync/parity checker, golden fixture capturer, `16,089`-mold `.dat` frame/connector auditor, blinded recognition study kit, attribution-only wheel builder & isolated wheelhouse closure gate |
| **`vendor/`** | [`vendor/INDEX.md`](vendor/INDEX.md) | Verbatim published `topo_brick` (`v5.4.1`, `UPSTREAM_LOCK.json`, `0` local shims) 3D brick construction & static equilibrium kernel |

---

## Quick Start

### Prerequisites

- **Python 3.11+** (or **[`uv`](https://docs.astral.sh/uv/)**, which manages Python automatically)
- **Modern web browser** (Chrome, Firefox, Safari, Edge with WebGL 2.0)
- *(No Node.js or Git required to run — the compiled 3D Studio UI is bundled directly inside the package, and the ~478 MB official LDraw parts library is downloaded automatically on first launch.)*

### Option 1: One-Command Launch (Recommended)

The easiest way to run the 3D Studio — analogous to `npx ldraw-core-viewer`:

```bash
# Run directly with uvx (downloads Studio, installs LDraw parts on first run, and opens your browser)
uvx ai-ldraw-mixer

# Or install globally / into a Python environment
pip install ai-ldraw-mixer
ai-ldraw-mixer
```

*(Published on [PyPI](https://pypi.org/project/ai-ldraw-mixer/) and [GitHub Releases](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/releases). Each GitHub Release also provides an attribution-only `MIT` + `CC-BY-4.0` wheel stripped of `CC-BY-SA-4.0` LDCad Shadow records: `uvx --from https://github.com/jacobrsullivan/AI-LDRAW-MIXER/releases/download/v0.8.1/ai_ldraw_mixer-0.8.1-0attribution_only-py3-none-any.whl ai-ldraw-mixer`.)*

#### Studio Launcher Options

```bash
ai-ldraw-mixer --help                      # Show Studio options & CLI subcommands
ai-ldraw-mixer --version                   # Print package version
ai-ldraw-mixer --port 8080                 # Run Studio on a custom port
ai-ldraw-mixer --no-open                   # Don't auto-open browser
ai-ldraw-mixer --ldraw /path/to/ldraw      # Use an existing local LDraw parts folder
```

*(Air-gapped & LAN notes: pass `--no-bootstrap-ldraw` in offline environments without a pre-installed LDraw library; core `build`, `edit`, `verify`, and the `"Raw .mpd"` drawer's built-in `.mpd` text editor operate completely offline, while the secondary Monaco syntax pane loads Monaco assets from jsDelivr when online. To expose Studio on a trusted local network, pass `--allow-lan --auth-token <secret>` or set `MIXER_STUDIO_TOKEN`.)*

### Option 2: Command-Line Synthesis & Verification (`build` -> `edit` -> `verify`)

```bash
# Build a certified model strictly within the 790-piece LEGO Classic 10698-1 inventory
# (or pass --inventory-file my_parts.csv for a custom Rebrickable CSV, BrickLink XML, JSON, or .mpd kit)
ai-ldraw-mixer build \
  --prompt "stone castle with a single watchtower and arched gate" \
  --inventory-preset 10698-1 \
  --foundation TABLE_FRICTION_ONLY \
  --offline \
  --output /tmp/castle.mpd

# Apply a transactional edit (inherits finite stock from castle.bundle.json & emits CERT_IMPORTED_EDIT_STATIC)
ai-ldraw-mixer edit \
  --mpd /tmp/castle.mpd \
  --prompt "add turret brick on top" \
  --offline \
  --output /tmp/castle_edited.mpd

# Independently re-verify all SHA-256 digests, static equilibrium, delta trace, and 5-bucket conservation
ai-ldraw-mixer verify /tmp/castle_edited.mpd

# Plan a step-by-step building order for a verified bundle (the PDF booklet itself is exported in the Studio)
ai-ldraw-mixer instructions my_model.mixer.zip --plan-only -o my_model.plan.json
```

### Option 3: Optional Local AI Model Cache & Contributor Setup

```bash
# Inspect pinned snapshot revision & config.json SHA-256 status
ai-ldraw-mixer models status

# Preview eligible permissive downloads (--dry-run default), or pass --download to fetch into <data_dir>/models/hub
ai-ldraw-mixer models setup --policy STRICT_PERMISSIVE_DEFAULT --download

# Local source checkout for development & full test suite (Node.js 22+ only needed when modifying frontend/)
git clone https://github.com/jacobrsullivan/AI-LDRAW-MIXER.git
cd AI-LDRAW-MIXER
uv sync --extra dev --extra e2e
```

---

## How It Works

```text
Prompt / Photo / Mesh  +  Optional Brick Inventory (CSV / XML / MPD / Set JSON)
         │
         ▼
  [ Intent Router ] ──► Route A: BrickSceneDSL ─► Sanity Filter ─► Envelope Sizer & Portfolio Search
         │              Route B: Mesh Repair / Photo De-Lighting + Matte + 2.5D Relief ─► L*a*b* Field
         ▼
  [ topo_brick v5.4.1 Kernel ]  (topo_brick.api, 16,089-ID catalog, calibrated .dat frames, hollowing, 6-DoF static solver)
         │
         ▼
  [ Dual .dat Renderer + Semantic / VQA Critic ] ──► Bounded Iterative Refinement (if needed)
         │
         ▼
  [ Fail-Closed Final Artifact Gate ]  (Strict .mpd == kernel == cert + planner-free static/delta verification)
         │
         ▼
  SHA-256 Sealed .mpd + .cert.json + .bundle.json  ◄──►  3D Studio UI (SSE + /validate-trial + <25 ms WS)
```

For deep dives into contracts, coordinate conventions (`1 stud = 20 LDU`, `1 plate = 8 LDU`, `1 brick = 24 LDU`, LDraw `-Y` up), and verification rules, start at [`docs/INDEX.md`](docs/INDEX.md) and [`.kb/INDEX.md`](.kb/INDEX.md).

---

## Testing & Benchmarks

```bash
# Lint Python source, tests, benchmarks, scripts, and UAT harness
.venv/bin/ruff check src tests benchmarks scripts UAT

# Run frontend Vitest unit, strict MPD, framing, persistence & 3-tab recovery tests (50 tests across 16 files, 0 warnings)
cd frontend && npm test && cd ..

# Run full Python + FastAPI/WS + Remediation + Playwright Chromium E2E test suite (176 tests)
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q
```

All **release benchmark gates (`MARC-1..5`, Rev 5)** and **7 matched-budget ablations** pass in `v0.8.1` against verbatim published `topo_brick` `v5.4.1` (`human_recognition_status: "UNMEASURED"`):
- **`MARC-1` Tamper Gate:** `6 / 6` (`100%`) adversarial post-export `.mpd` / certificate / ledger mutations rejected.
- **`MARC-2` Held-Out Architectural (`n = 50`):** `100.0%` full predicate pass rate (`50/50`, `+30.0 pp` matched-budget lift over zero-macro baseline); `3 / 3` motion prompts cleanly blocked.
- **`MARC-3` Colored Kit Conservation:** `6 / 6` certified with `0` `(part_id, color)` overruns across `150 ⊂ 400 ⊂ 790` nested and adversarial kits.
- **`MARC-4A` / `MARC-4B` / `MARC-4C` Fidelity:** `30 / 30` synthetic 3D subjects (`0.896` mean 2D IoU), `6 / 6` synthetic rendered image regressions (`0.698` open / `0.704` `10698-1` mean IoU, `15.61 ΔE_00`), and **`6 / 6` single-subject `CC0-1.0` museum photographs (`MARC-4C`: `0.694` open-catalog / `0.654` `10698-1` camera-registered 2D IoU and `0.690` / `0.627` bbox-aligned 2D IoU on `LOCAL_ONLY`, `7.89 ΔE_00` `OFFLINE` finite-kit excess above Kantorovich stock oracle, `0` overruns, `100%` `.dat` mesh coverage; `OFFLINE` deterministic arm also gated at `0.676` open / `0.639` `10698-1` bbox-aligned 2D IoU)**.
- **`MARC-5` Hygiene & Memory:** `0` license policy leaks, `topo_brick` `5.4.1` (`schema 1.1.1`) color-complete certificates, `~114 MB` spawn worker footprint (`-55%` via torch-free `topo_brick.api`), and `+47.32 MB` live physical memory drift across `10` sequential builds (`1.31 GB` peak live footprint).

See [`tests/INDEX.md`](tests/INDEX.md) and [`benchmarks/INDEX.md`](benchmarks/INDEX.md) for per-suite breakdowns (including Ablation 6's `DirectFieldAdapter` vs. simulated `8x8` coarse UV atlas seam-blur comparison).

---

## Licensing, Data Governance & Trademarks

- **Software Source Code:** MIT License ([`LICENSE`](LICENSE)). Core runtime dependencies (`numpy`, `scipy`, `highspy`, `fastapi`, `trimesh`, `manifold3d`, `pillow`, etc.) are permissive and `torch`-free (`torch>=2.4` is isolated in the optional `vision-permissive` extra).
- **Catalog & Part Data (`MIT` + [`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/) / [`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/)):** Governed by [`DATA_LICENSE.md`](DATA_LICENSE.md) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). The default compiled catalog (`FULL_COMPILED_CATALOG`) combines [`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/) LDraw geometry with [`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/) LDCad Shadow connector metadata (Copyright (c) Roland Melkert). Pass `--catalog-policy ATTRIBUTION_ONLY_CATALOG` (or build a `0 CC-BY-SA-4.0` wheel via [`scripts/build_attribution_only_wheel.py`](scripts/INDEX.md)) when distributing attribution-only `CC-BY-4.0` + `MIT` artifacts.
- **Model Weights:** `STRICT_PERMISSIVE_DEFAULT` enforces `MIT` / `Apache-2.0` weights recorded in [`model-provenance-lock.json`](model-provenance-lock.json), verifying each pinned snapshot revision directory and `config.json` SHA-256 at load time. Non-permissive external backbones require explicit `OPT_IN_EXTENDED_WEIGHTS`.
- **Community & Security:** See [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md), and [`CHANGELOG.md`](CHANGELOG.md).
- **Trademark Disclaimers:**
  - **LEGO®** is a trademark of the LEGO Group of companies which does not sponsor, authorize, or endorse this software.
  - **LDraw™** is a trademark owned and licensed by the Estate of James Jessiman. LDraw Parts Library & `LDConfig.ldr` Copyright (c) LDraw.org and contributors ([`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/)).
