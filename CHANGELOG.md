# Changelog

All notable changes to `AI-LDRAW-MIXER` are documented in this file.

## [Unreleased]

### Added
- **Building instructions (beta).** **Export instructions** in the Studio makes a PDF booklet from a verified model of up to 300 parts: cover, numbered steps, sub-assemblies, turn-overs, finished model and parts list. Choose the step size, A4 or Letter, and a screen or print style. An independent verifier and the kernel check every plan first; a plan that fails produces no booklet.
- `ai-ldraw-mixer instructions MODEL.mixer.zip --plan-only` writes the checked plan as JSON, and `--stepped-mpd` writes an ordinary stepped LDraw file for other editors.
- New core dependency: `typst` (Apache-2.0). Packaged font: Source Sans 3 (SIL OFL 1.1).

### Changed
- BrickLink exports now use BrickLink's own part numbers where LDraw lists a different one (for example `3069b` is sent as `3069`). Importing a BrickLink list reads them back.

### Fixed
- BrickLink exports sent the wrong colour when a colour had no mapping. Unmapped colours are now left unset and named in the Studio.

## [0.8.1] — 2026-12-09 (Initial Public Beta Open-Source Release)

### Highlights
- **Unified Generative 3D Brick Studio & CLI (`mixer_architect` + `mixer_studio_server`):**
  - `Route A` typed `BrickSceneDSL` procedural & architectural synthesis (`23` parametric archetypes including `biplane`, `airliner`, `glider`, `delta_jet`, castles, bridges, vessels, vehicles, and mechs) with 3D `(X, Y, Z)` region coloring and envelope sizing.
  - `Route B` watertight 3D mesh conditioning and single-photo 2.5D sculptural relief synthesis (`MARC-4C` museum photograph benchmark).
  - 5-bucket colored brick inventory conservation (`OPEN_CATALOG`, `FINITE_COLORED`, `FINITE_SHAPE_ONLY` across retail presets like Set `10698-1`, Rebrickable CSV, BrickLink XML, and `.mpd` kits) with zero `(part_id, color_id)` overruns and 1-click BrickLink/Rebrickable BOM export.
- **Fail-Closed `v3.1` Verification & Verbatim `topo_brick` `v5.4.1` Kernel:**
  - Torch-free core dependency closure via `topo_brick.api` (`schema 1.1.1`), independent delivered-MPD `.dat` envelope & signed connector-orientation checks (`verify_delivered_mpd_dat_and_joints()` across `16,089` catalog IDs), deterministic `5x5x6 LDU` target CSG replay, constructive `ImportedEditEvidence` delta replay, and self-contained `.mixer.zip` bundles.
  - Everyday 3-tab WebGL Studio (`Build · Settings · Inspect`) with `< 25 ms` warm WebSocket port snapping, progressive 4-clock framing, single-flight `/sync` compare-and-swap conflict recovery, and same-store restart resilience.
- **Open-Source Packaging, Security & Cross-Platform Hardening:**
  - Decoupled `"torch>=2.4"` from core `pyproject.toml` `dependencies` into the optional `vision-permissive` extra for fast, lightweight CPU/HiGHS installs.
  - Added 1-command Studio launch parity with `LDRAW-CORE-VIEWER` (`uvx ai-ldraw-mixer` / `ai-ldraw-mixer` with no subcommand): automatically downloads & extracts official LDraw `complete.zip` (`CC-BY-4.0`) on first run into `MIXER_DATA_DIR/ldraw/official`, starts the Studio server, and opens the default browser (`--port`, `--no-open`, `--ldraw`, `--version`, plus standalone `ai-ldraw-mixer bootstrap-ldraw`).
  - Added automated GitHub Release + PyPI OIDC Trusted Publishing workflow (`.github/workflows/release.yml`) publishing `ai-ldraw-mixer` to [PyPI](https://pypi.org/project/ai-ldraw-mixer/) and [GitHub Releases](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/releases/tag/v0.8.1) (standard wheel, source tarball, PEP 427 `0attribution_only` `0 CC-BY-SA-4.0` wheel, and `SHA256SUMS.txt`).
  - Hardened `.mixer.zip` stream decompression byte/member/symlink limits, `POST /api/auth/session` per-IP failed-login throttling, `/ldraw/*` post-symlink containment, and Windows `import resource` compatibility.
  - Documented dual `MIT` software + `CC-BY-4.0` / `CC-BY-SA-4.0` catalog provenance ([`DATA_LICENSE.md`](DATA_LICENSE.md)) and attribution-only (`0 CC-BY-SA-4.0`) wheel builds (`scripts/build_attribution_only_wheel.py`).
