# Data, Catalog, Benchmark & Model Asset Licensing (`AI-LDRAW-MIXER`)

`AI-LDRAW-MIXER` strictly separates **software source code licensing (`MIT`, see [`LICENSE`](LICENSE))** from **compiled brick catalog provenance**, **benchmark fixtures**, and **optional neural model checkpoints**. Generated `.mpd` outputs, bundled catalog data, and third-party model weights do **not** automatically inherit the `MIT` software license.

## 1. Brick Catalog Provenance & Distribution Policies

| Policy Mode | Included Catalog Tiers | Upstream Data Provenance | Redistribution & ShareAlike Status |
| :--- | :--- | :--- | :--- |
| **`ATTRIBUTION_ONLY_CATALOG`** *(Exclude ShareAlike-Derived Data)* | `TIER_A` (curated parametric primitives) + `TIER_C` (official LDraw `.dat` geometry with deterministic port rules; `0` LDCad shadow connector adaptations) | LDraw Parts Library & `LDConfig.ldr` ([`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/), LDraw.org `CAreadme.txt` / `CAlicense.txt`) + `topo_brick` parametric specs (`MIT`) | Requires LDraw [`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/) attribution. Contains **zero** `CC-BY-SA-4.0` derived records. |
| **`FULL_COMPILED_CATALOG`** *(Default; Includes ShareAlike Connector Adaptations)* | Full `16,089`-part `COMBINED_BRICK_CATALOG` (`TIER_A` + `TIER_B` LDCad Shadow + `TIER_C`) | LDraw Parts Library ([`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/)) + LDCad Shadow Library ([`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/), Copyright (c) Roland Melkert, <http://www.melkert.net/LDCad>) | Compiled connector metadata in `TIER_B` (`vendor/topo_brick/interface/compiled_ldraw_catalog.json.gz`) is an adaptation of [`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/) material; redistributing `FULL_COMPILED_CATALOG` data artifacts carries [`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/) obligations on those data files. |

> **Important Distinction:** Runtime filtering (`catalog_license_policy="ATTRIBUTION_ONLY_CATALOG"`) ensures zero `CC-BY-SA-4.0` parts participate in input scenes, locked bricks, macros, landmarks, repairs, or exported `.mpd` builds. Packaging for attribution-only distribution uses `scripts/build_attribution_only_wheel.py` (or `ai-ldraw-mixer catalog export-attribution-only`) so `CC-BY-SA-4.0` shadow-derived records are stripped from `compiled_ldraw_catalog.json.gz` altogether; prebuilt attribution-only wheels (`ai_ldraw_mixer-<version>-0attribution_only-py3-none-any.whl`) are also attached directly to every [GitHub Release](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/releases) via `.github/workflows/release.yml`.

### Canonical Creative Commons License Links (Section 3(a)(1)(C) Notice)

- **Creative Commons Attribution 4.0 International (`CC-BY-4.0`):** <https://creativecommons.org/licenses/by/4.0/> (<https://creativecommons.org/licenses/by/4.0/legalcode>)
- **Creative Commons Attribution-ShareAlike 4.0 International (`CC-BY-SA-4.0`):** <https://creativecommons.org/licenses/by-sa/4.0/> (<https://creativecommons.org/licenses/by-sa/4.0/legalcode>)
- **Creative Commons CC0 1.0 Universal (`CC0-1.0`):** <https://creativecommons.org/publicdomain/zero/1.0/>

## 2. Benchmark Fixtures (`benchmarks/fixtures/`)

- **`MARC-1..4B` Synthetic & Procedural Fixtures:** First-party procedural JSON specifications (`MIT`).
- **`MARC-4C` Real Camera Photograph Holdout (`benchmarks/fixtures/marc4c_real_photos/`):** Six optical studio camera photographs from The Metropolitan Museum of Art Open Access / Wikimedia Commons dedicated to the public domain under **Creative Commons Zero ([`CC0-1.0`](https://creativecommons.org/publicdomain/zero/1.0/))**, with per-file SHA-256 digests, EXIF camera models, and source URLs recorded in `benchmarks/fixtures/marc4c_real_photos/manifest.json`.

## 3. Transitive Model & Checkpoint Policy (`model-provenance-lock.json`)

Every model provider is audited across its **complete transitive checkpoint graph** (including vision encoders, background segmenters, and `trust_remote_code` modules):

- **`STRICT_PERMISSIVE_DEFAULT`:** Permits only `MIT`, `Apache-2.0`, or `BSD` code and weights (`mlx-community/Qwen3-VL-8B-Instruct-4bit` `Apache-2.0`, `ZhengPeng7/BiRefNet_lite` `MIT`, `depth-anything/Depth-Anything-V2-Small-hf` `Apache-2.0`, `facebook/dinov2-base` `Apache-2.0`). No weights are bundled in Git; local execution verifies the pinned snapshot revision directory and `config.json` SHA-256 hash inside `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR`.
- **`OPT_IN_EXTENDED_WEIGHTS`:** Required explicitly before loading any stack with custom/non-permissive transitive checkpoints—specifically `microsoft/TRELLIS.2-4B` / `trellis-silicon` (whose `pipeline.json` transitively depends on `facebook/dinov3-vitl16-pretrain-lvd1689m` under the custom Meta DINOv3 license) and `prs-eth/marigold-iid-appearance-v1-1` (`CreativeML Open RAIL++-M`).
