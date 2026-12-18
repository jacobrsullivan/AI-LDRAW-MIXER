# Third-Party Notices (`AI-LDRAW-MIXER`)

1. **LDraw Parts Library & `LDConfig.ldr`**
   - Copyright (c) LDraw.org and contributors (<https://www.ldraw.org/>). `bricklink_part_numbers.json` is extracted from the library's `!KEYWORDS` lines. Licensed under Creative Commons Attribution 4.0 International ([`CC-BY-4.0`](https://creativecommons.org/licenses/by/4.0/), see <https://www.ldraw.org/article/218.html>). LDraw™ is a trademark owned and licensed by the Estate of James Jessiman.
2. **LDCad Shadow Library (Optional `TIER_B` Connector Metadata in `FULL_COMPILED_CATALOG`)**
   - Copyright (c) Roland Melkert (<http://www.melkert.net/LDCad>). Licensed under Creative Commons Attribution-ShareAlike 4.0 International ([`CC-BY-SA-4.0`](https://creativecommons.org/licenses/by-sa/4.0/)). Adapted into `TIER_B` connector records inside `vendor/topo_brick/interface/compiled_ldraw_catalog.json.gz` (`RolandMelkert/LDCadShadowLibrary@9b1131fb1991f8c0bfc072325e4e12f6271aba35`) — see [`DATA_LICENSE.md`](DATA_LICENSE.md) for attribution-only (`0 CC-BY-SA-4.0`) wheel and catalog export tools.
3. **`topographical-tensors` (`topo_brick`) & `LDRAW-CORE-VIEWER`**
   - Copyright (c) 2024–2026 Jacob R. Sullivan. Software licensed under `MIT` ([`LICENSE`](LICENSE)).
4. **Rebrickable Public Catalog Tables (`colors.csv`, `inventories.csv`, `inventory_parts.csv`)**
   - Courtesy of Rebrickable (<https://rebrickable.com/>) for part/color/set crosswalk verification.
5. **Metropolitan Museum of Art Open Access / Wikimedia Commons (`MARC-4C` Real Photographs)**
   - Six real-camera studio photographs in `benchmarks/fixtures/marc4c_real_photos/` released under [`CC0-1.0`](https://creativecommons.org/publicdomain/zero/1.0/) Public Domain Dedication (provenance URLs, SHA-256 hashes, and EXIF camera models listed in `benchmarks/fixtures/marc4c_real_photos/manifest.json`).
6. **Optional Open-Weight Models (Downloaded Externally to `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR`, Never Bundled in Git)**
   - `mlx-community/Qwen3-VL-8B-Instruct-4bit` (`Apache-2.0`).
   - `ZhengPeng7/BiRefNet_lite` (`MIT`).
   - `depth-anything/Depth-Anything-V2-Small-hf` (`Apache-2.0`).
   - `facebook/dinov2-base` (`Apache-2.0`).
   - *Opt-In Extended Weights Only (`OPT_IN_EXTENDED_WEIGHTS`):*
     - `microsoft/TRELLIS.2-4B` / `sanchez-kim/trellis-silicon` (`MIT` code; transitive image encoder `facebook/dinov3-vitl16-pretrain-lvd1689m` governed by the Meta DINOv3 License).
     - `prs-eth/marigold-iid-appearance-v1-1` (`CreativeML Open RAIL++-M`).
7. **Typst (`typst` Python package)**
   - Lays out the instruction booklet. Licensed under [`Apache-2.0`](https://www.apache.org/licenses/LICENSE-2.0). Installed as a dependency, not copied into this repository.
8. **Source Sans 3 (`src/mixer_architect/assets/instructions/fonts/`)**
   - Copyright 2010-2024 Adobe, with Reserved Font Name "Source". Licensed under the [SIL Open Font License 1.1](src/mixer_architect/assets/instructions/fonts/SourceSans3-OFL.txt). Embedded in exported booklets.
9. **LEGO® & LDraw™ Trademark Disclaimers**
   - LEGO® is a trademark of the LEGO Group of companies which does not sponsor, authorize, or endorse this software.
   - LDraw™ is a trademark owned and licensed by the Estate of James Jessiman.
