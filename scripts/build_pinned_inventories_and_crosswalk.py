"""
Build deterministic, version-pinned colour crosswalk & Set `10698-1` nested/adversarial inventories
from official `LDConfig.ldr` (`2026-05-29`) and Rebrickable (`colors.csv.gz`, `inventory_parts.csv.gz`).
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from pathlib import Path
import os
import re
from typing import Any, Dict, List, Tuple

RAW_DIR = Path(os.environ.get("REBRICKABLE_RAW_DIR", "./data/rebrickable_raw"))
REPO_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = REPO_ROOT / "src" / "mixer_architect" / "assets"
INV_DIR = ASSETS_DIR / "inventories"


def _norm_name(name: str) -> str:
    s = name.lower().replace("-", "_").replace(" ", "_")
    s = s.replace("gray", "grey")
    return re.sub(r"_+", "_", s).strip("_")


def parse_ldconfig(ldconfig_path: Path) -> Dict[int, Dict[str, Any]]:
    text = ldconfig_path.read_text(encoding="utf-8", errors="replace")
    entries: Dict[int, Dict[str, Any]] = {}
    pending_legoids: List[int] = []
    for line in text.splitlines():
        m_legoid = re.search(r"//\s*LEGOID\s+([0-9/\s]+)", line)
        if m_legoid:
            pending_legoids = [int(x) for x in re.findall(r"\d+", m_legoid.group(1))]
            continue
        m_col = re.match(
            r"^\s*0\s+!COLOUR\s+(\S+)\s+CODE\s+(\d+)\s+VALUE\s+#([0-9A-Fa-f]{6})\s+EDGE\s+#([0-9A-Fa-f]{6})(.*)$",
            line,
        )
        if m_col:
            name = m_col.group(1)
            code = int(m_col.group(2))
            val_hex = m_col.group(3).upper()
            edge_hex = m_col.group(4).upper()
            rest = m_col.group(5)
            m_alpha = re.search(r"\bALPHA\s+(\d+)", rest)
            alpha = int(m_alpha.group(1)) if m_alpha else 255
            entries[code] = {
                "code": code,
                "name": name,
                "norm_name": _norm_name(name),
                "value_hex": val_hex,
                "edge_hex": edge_hex,
                "alpha": alpha,
                "is_translucent": bool(alpha < 255),
                "legoids": list(pending_legoids),
            }
            pending_legoids = []
    return entries


# BrickLink color_id -> LDraw CODE. BrickLink and LDraw number colours independently, so an ID missing here
# must be reported as unmapped, never reused as the other system's code. Each entry matches on colour name or
# on the official LEGO colour ID in LDConfig.ldr (cross-checked 2026-12-16, https://tabotter.com/lego-color-names/).
BRICKLINK_TO_LDRAW: Dict[int, int] = {
    1: 15,    # White
    2: 19,    # Tan
    3: 14,    # Yellow
    4: 25,    # Orange
    5: 4,     # Red
    6: 2,     # Green
    7: 1,     # Blue
    8: 6,     # Brown
    9: 7,     # Light Gray
    10: 8,    # Dark Gray
    11: 0,    # Black
    12: 47,   # Trans-Clear
    13: 40,   # Trans-Black / Brown
    14: 33,   # Trans-Dark Blue
    15: 43,   # Trans-Light Blue
    16: 42,   # Trans-Neon Green
    17: 36,   # Trans-Red
    18: 38,   # Trans-Neon Orange
    19: 46,   # Trans-Yellow
    20: 34,   # Trans-Green
    21: 334,  # Chrome Gold
    22: 383,  # Chrome Silver
    23: 13,   # Pink
    24: 22,   # Purple
    25: 12,   # Salmon
    26: 100,  # Light Salmon
    27: 216,  # Rust
    28: 92,   # Nougat
    29: 366,  # Earth Orange
    31: 462,  # Medium Orange
    32: 121,  # Light Orange
    33: 18,   # Light Yellow
    34: 27,   # Lime
    35: 120,  # Light Lime
    36: 10,   # Bright Green
    37: 74,   # Medium Green
    38: 17,   # Light Green
    39: 3,    # Dark Turquoise
    40: 11,   # Light Turquoise
    41: 118,  # Aqua
    42: 73,   # Medium Blue
    43: 110,  # Violet
    44: 20,   # Light Violet
    46: 21,   # Glow In Dark Opaque
    47: 5,    # Dark Pink
    48: 378,  # Sand Green
    49: 503,  # Very Light Gray
    50: 37,   # Trans-Dark Pink
    51: 52,   # Trans-Purple
    54: 373,  # Sand Purple
    55: 379,  # Sand Blue
    56: 77,   # Rose Pink
    58: 335,  # Sand Red
    59: 320,  # Dark Red
    60: 79,   # Milky White
    61: 142,  # Pearl Light Gold
    62: 9,    # Light Blue
    63: 272,  # Dark Blue
    65: 82,   # Metallic Gold
    66: 296,  # Pearl Light Gray
    67: 80,   # Metallic Silver
    68: 484,  # Dark Orange
    69: 28,   # Dark Tan
    71: 26,   # Magenta
    72: 313,  # Maersk Blue
    73: 112,  # Medium Violet
    74: 41,   # Trans-Medium Blue
    76: 115,  # Medium Lime
    77: 316,  # Pearl Dark Gray
    78: 137,  # Pearl Sand Blue
    80: 288,  # Dark Green
    81: 147,  # Flat Dark Gold
    83: 183,  # Pearl White
    84: 134,  # Copper
    85: 72,   # Dark Bluish Gray
    86: 71,   # Light Bluish Gray
    87: 232,  # Sky Blue
    88: 70,   # Reddish Brown
    89: 85,   # Dark Purple / Medium Lilac
    90: 78,   # Light Nougat
    91: 86,   # Light Brown
    93: 69,   # Light Purple
    94: 10022, # Medium Dark Pink
    95: 315,  # Flat Silver
    96: 68,   # Very Light Orange
    97: 89,   # Royal Blue
    98: 57,   # Trans-Orange
    99: 151,  # Very Light Bluish Gray
    100: 114, # Glitter Trans-Dark Pink
    101: 117, # Glitter Trans-Clear
    102: 129, # Glitter Trans-Purple
    103: 226, # Bright Light Yellow
    104: 29,  # Bright Pink
    105: 212, # Bright Light Blue
    106: 450, # Fabuland Brown
    107: 45,  # Trans-Pink
    108: 35,  # Trans-Bright Green
    109: 23,  # Dark Royal Blue
    110: 191, # Bright Light Orange
    113: 39,  # Trans-Aqua
    114: 284, # Trans-Light Purple
    115: 297, # Pearl Gold
    116: 75,  # Speckle Copper
    118: 294, # Glow In Dark Trans
    119: 150, # Pearl Very Light Gray
    120: 308, # Dark Brown
    121: 54,  # Trans-Neon Yellow
    150: 84,  # Medium Nougat
    151: 133, # Speckle Gold
    152: 323, # Light Aqua
    153: 321, # Dark Azure
    154: 31,  # Lavender
    155: 330, # Olive Green
    156: 322, # Medium Azure
    157: 30,  # Medium Lavender
    158: 326, # Yellowish Green
    159: 329, # Glow In Dark White
    160: 509, # Fabuland Orange
    161: 180, # Dark Yellow
    162: 302, # Glitter Trans-Light Blue
    163: 339, # Glitter Trans-Neon Green
    164: 231, # Trans-Light Orange
    167: 402, # Reddish Orange
    168: 423, # Umber
    169: 422, # Sienna
    170: 376, # Satin Trans-Yellow
    171: 10015, # Lemon
    172: 225, # Warm Yellowish Orange
    173: 424, # Ochre Yellow
    174: 431, # Blue Violet
    175: 430, # Warm Pink
    220: 353, # Coral
    221: 285, # Trans-Light Green
    222: 341, # Glitter Trans-Orange
    223: 362, # Satin Trans-Light Blue
    224: 364, # Satin Trans-Dark Pink
    225: 128, # Dark Nougat
    226: 227, # Trans-Light Bright Green
    227: 218, # Clikits Lavender
    228: 360, # Satin Trans-Clear
    229: 363, # Satin Trans-Brown
    230: 365, # Satin Trans-Purple
    231: 123, # Dark Salmon
    232: 10366, # Satin Trans-Dark Blue
    233: 367, # Satin Trans-Bright Green
    234: 44,  # Trans-Medium Purple
    235: 189, # Reddish Gold
    236: 368, # Neon Yellow
    237: 176, # Bionicle Copper
    238: 178, # Bionicle Gold
    239: 179, # Bionicle Silver
    240: 370, # Medium Brown
    241: 371, # Medium Tan
    244: 83,  # Pearl Black
    245: 219, # Lilac
    246: 220, # Light Lilac
    248: 510, # Fabuland Lime
    249: 346, # Reddish Copper
    250: 300, # Metallic Copper
    251: 10375, # Trans-Black
    252: 184, # Pearl Red
    253: 186, # Pearl Green
    254: 185, # Pearl Blue
    255: 187, # Pearl Brown
}


def build_crosswalk(ld_entries: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    by_norm_name: Dict[Tuple[str, bool], int] = {}
    for code, e in sorted(ld_entries.items()):
        if code >= 10000 and "rubber" in e["norm_name"]:
            continue
        key = (e["norm_name"], e["is_translucent"])
        by_norm_name.setdefault(key, code)

    # Explicit verified overrides where Rebrickable & LDraw names differ slightly
    explicit_rb_overrides: Dict[int, int] = {
        85: 85,    # Dark Purple -> Medium_Lilac (85)
        158: 326,  # Yellowish Green -> Yellowish_Green (326)
        182: 57,   # Trans-Orange -> Trans_Orange (57)
        41: 43,    # Rebrickable Trans-Light Blue -> LDraw Trans_Light_Blue (43)
        42: 42,    # Trans-Neon Green
    }

    rb_to_ldraw: Dict[str, int] = {}
    with gzip.open(RAW_DIR / "colors.csv.gz", "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rb_id = int(r["id"])
            if rb_id < 0:
                continue
            is_trans = r["is_trans"].lower() in ("t", "true", "1")
            norm_n = _norm_name(r["name"])
            if rb_id in explicit_rb_overrides and explicit_rb_overrides[rb_id] in ld_entries:
                rb_to_ldraw[str(rb_id)] = explicit_rb_overrides[rb_id]
            elif (norm_n, is_trans) in by_norm_name:
                rb_to_ldraw[str(rb_id)] = by_norm_name[(norm_n, is_trans)]
            elif rb_id in ld_entries and ld_entries[rb_id]["is_translucent"] == is_trans:
                rb_to_ldraw[str(rb_id)] = rb_id
            else:
                # Nearest RGB fallback in matching translucency class
                rgb_hex = r["rgb"].strip()
                tr, tg, tb = int(rgb_hex[0:2], 16), int(rgb_hex[2:4], 16), int(rgb_hex[4:6], 16)
                best_code = 15
                best_d2 = 1e18
                for code, le in ld_entries.items():
                    if le["is_translucent"] != is_trans or code >= 10000:
                        continue
                    vh = le["value_hex"]
                    lr, lg, lb = int(vh[0:2], 16), int(vh[2:4], 16), int(vh[4:6], 16)
                    d2 = (tr - lr) ** 2 + (tg - lg) ** 2 + (tb - lb) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best_code = code
                rb_to_ldraw[str(rb_id)] = best_code

    return {
        "schema_version": "2.0",
        "ldconfig_sha256": hashlib.sha256((ASSETS_DIR / "LDConfig.ldr").read_bytes()).hexdigest(),
        "rebrickable_to_ldraw": rb_to_ldraw,
        "bricklink_to_ldraw": {str(k): v for k, v in sorted(BRICKLINK_TO_LDRAW.items())},
        "ldraw_colors": {str(k): v for k, v in sorted(ld_entries.items())},
    }


def build_set_10698_manifests(rb_to_ldraw: Dict[str, int]) -> None:
    counts_790: Dict[str, int] = {}
    excluded_spares: Dict[str, int] = {}

    with gzip.open(RAW_DIR / "inventory_parts.csv.gz", "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["inventory_id"] != "102864":
                continue
            part_num = r["part_num"].strip().lower()
            rb_cid = int(r["color_id"])
            ld_cid = rb_to_ldraw[str(rb_cid)]
            qty = int(r["quantity"])
            key = f"{part_num}:{ld_cid}"
            if r["is_spare"].lower() in ("t", "true", "1"):
                excluded_spares[key] = excluded_spares.get(key, 0) + qty
            else:
                counts_790[key] = counts_790.get(key, 0) + qty

    tot_790 = sum(counts_790.values())
    assert tot_790 == 790, f"Expected 790 non-spare pieces in Set 10698-1, got {tot_790}"

    # Deterministic proportional nested rounding guaranteeing N_150[k] <= N_400[k] <= N_790[k]
    def _nested_subset(superset: Dict[str, int], target_total: int) -> Dict[str, int]:
        sup_tot = sum(superset.values())
        assert target_total <= sup_tot
        # Prioritize core structural molds slightly via remainder tie-break so subsets stay buildable
        structural_molds = {"3001", "3002", "3003", "3004", "3005", "3010", "2456", "3009", "3622", "3020", "3023", "3710", "3039", "3040b", "3659", "3660"}
        quotas: List[Tuple[float, int, str, int]] = []
        sub: Dict[str, int] = {}
        for k, v in sorted(superset.items()):
            exact = (float(v) * float(target_total)) / float(sup_tot)
            fl = int(exact)
            rem = exact - fl
            pid = k.split(":")[0]
            is_struct = 1 if pid in structural_molds else 0
            sub[k] = fl
            if fl < v:
                quotas.append((rem, is_struct, k, v - fl))
        deficit = target_total - sum(sub.values())
        quotas.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        idx = 0
        while deficit > 0 and quotas:
            rem, is_st, k, room = quotas[idx % len(quotas)]
            if sub[k] < superset[k]:
                sub[k] += 1
                deficit -= 1
            idx += 1
        return {k: v for k, v in sorted(sub.items()) if v > 0}

    counts_400 = _nested_subset(counts_790, 400)
    counts_150 = _nested_subset(counts_400, 150)

    assert sum(counts_400.values()) == 400
    assert sum(counts_150.values()) == 150
    for k, v150 in counts_150.items():
        assert v150 <= counts_400.get(k, 0) <= counts_790.get(k, 0)
    for k, v400 in counts_400.items():
        assert v400 <= counts_790.get(k, 0)

    INV_DIR.mkdir(parents=True, exist_ok=True)
    (INV_DIR / "set_10698_1_790.json").write_text(
        json.dumps(
            {
                "preset_id": "10698-1",
                "source": "Rebrickable inventory_id=102864 (v2) mapped to LDConfig 2026-05-29",
                "exclude_spares_policy": True,
                "total_pieces": 790,
                "excluded_spare_pieces": sum(excluded_spares.values()),
                "excluded_spares": excluded_spares,
                "colored_counts": dict(sorted(counts_790.items())),
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (INV_DIR / "set_10698_nested_400.json").write_text(
        json.dumps(
            {
                "preset_id": "10698-nested-400",
                "subset_of": "10698-1",
                "subset_rule": "Hamilton largest-remainder proportional draw from 10698-1 (790)",
                "total_pieces": 400,
                "colored_counts": counts_400,
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (INV_DIR / "set_10698_nested_150.json").write_text(
        json.dumps(
            {
                "preset_id": "10698-nested-150",
                "subset_of": "10698-nested-400",
                "subset_rule": "Hamilton largest-remainder proportional draw from 10698-nested-400 (strictly 150 ⊂ 400 ⊂ 790)",
                "total_pieces": 150,
                "colored_counts": counts_150,
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    # Three independent adversarial kits for MARC-3 & Gate 9A
    (INV_DIR / "adversarial_sparse_odd.json").write_text(
        json.dumps(
            {
                "preset_id": "adversarial-sparse-odd",
                "description": "Zero 1x1 bricks/plates (0x 3005, 0x 3024, 0x 3062b, 0x 6141); even-footprint bricks only.",
                "total_pieces": 180,
                "colored_counts": {
                    "3001:71": 50,
                    "3001:14": 20,
                    "3003:71": 45,
                    "3003:29": 15,
                    "3004:72": 35,
                    "3010:4": 15,
                },
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (INV_DIR / "adversarial_monochrome.json").write_text(
        json.dumps(
            {
                "preset_id": "adversarial-monochrome",
                "description": "Single-colour (Light Bluish Grey 71) ceiling kit where multi-colour ΔE improvement is impossible.",
                "total_pieces": 260,
                "colored_counts": {
                    "3001:71": 60,
                    "3003:71": 50,
                    "3004:71": 60,
                    "3005:71": 40,
                    "3010:71": 25,
                    "3039:71": 15,
                    "3040b:71": 10,
                },
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (INV_DIR / "adversarial_no_beams.json").write_text(
        json.dumps(
            {
                "preset_id": "adversarial-no-beams",
                "description": "1x1 bricks only (zero >=2-stud bridging parts; wide unsupported arches impossible).",
                "total_pieces": 120,
                "colored_counts": {
                    "3005:71": 80,
                    "3005:72": 40,
                },
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def main() -> None:
    ld_entries = parse_ldconfig(ASSETS_DIR / "LDConfig.ldr")
    cw = build_crosswalk(ld_entries)
    INV_DIR.mkdir(parents=True, exist_ok=True)
    (INV_DIR / "color_id_crosswalk.json").write_text(json.dumps(cw, indent=2, sort_keys=True), encoding="utf-8")
    build_set_10698_manifests(cw["rebrickable_to_ldraw"])
    print("Successfully built color_id_crosswalk.json and 6 pinned inventory manifests!")


if __name__ == "__main__":
    main()
