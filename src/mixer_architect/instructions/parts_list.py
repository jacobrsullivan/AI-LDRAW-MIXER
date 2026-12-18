"""
One parts list for the instruction booklet, the BrickLink XML and the Rebrickable CSV.

LDraw numbers are the master. A BrickLink number is `confirmed` when the LDraw library lists one, and
`assumed_same_number` otherwise: LDraw names a BrickLink number only when the two differ.
"""

from __future__ import annotations

import colorsys
import csv
import io
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.instructions.contracts import PartsListRow
from mixer_architect.inventory_ledger import (
    LDrawColorSpec,
    load_bricklink_part_numbers,
    load_color_crosswalk,
    load_ldraw_to_bricklink_colors,
)
from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir

Lots = Dict[Tuple[str, int], int]  # (LDraw part, LDraw colour) -> quantity

_LENGTH_BADGE_CATEGORIES = frozenset({"Brick", "Plate", "Tile", "Technic"})
_LENGTH_BADGE_FROM_STUDS = 6


def count_lots(mpd_text: str) -> Lots:
    leaves, _ = parse_mpd_world_instances(mpd_text, default_parent_color=15)
    lots: Lots = {}
    for leaf in leaves:
        key = (leaf.part_id.lower(), int(leaf.resolved_color_id))
        lots[key] = lots.get(key, 0) + 1
    return lots


def color_name(color_id: int) -> str:
    spec = load_color_crosswalk()[0].get(color_id)
    return spec.name.replace("_", " ") if spec is not None else f"LDraw color {color_id}"


@lru_cache(maxsize=4096)
def _title_from_library(parts_dir: str, part_id: str) -> Optional[str]:
    """First line of the part file, following `~Moved to` redirects."""
    seen = set()
    while part_id not in seen and len(seen) < 8:
        seen.add(part_id)
        path = Path(parts_dir) / f"{part_id}.dat"
        if not path.is_file():
            return None
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            title = re.sub(r"\s+", " ", fh.readline().lstrip("0").strip())
        title = title.removesuffix(" (Obsolete)")
        moved = re.match(r"^~Moved to (\S+)$", title)
        if not moved:
            return title.lstrip("~=_").strip() or None
        part_id = moved.group(1).lower().removesuffix(".dat")
    return None


def part_name(part_id: str) -> str:
    root = resolve_ldraw_library_dir()
    title = _title_from_library(str(root / "parts"), part_id) if root is not None else None
    if title:
        return title
    from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id

    if is_known_part_id(part_id):
        return re.sub(r"(\d)x(\d)", r"\1 x \2", str(get_brick_primitive(part_id).name))
    return f"Part {part_id}"


def bricklink_part(part_id: str) -> Tuple[str, str]:
    """(BrickLink number, status). Status is `confirmed`, `assumed_same_number` or `unresolved`."""
    from topo_brick.interface.brick_catalog import is_known_part_id

    listed = load_bricklink_part_numbers()[0].get(part_id)
    if listed is not None:
        return listed, "confirmed"
    return part_id, "assumed_same_number" if is_known_part_id(part_id) else "unresolved"


def _studs_long(part_id: str) -> int:
    from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id

    if not is_known_part_id(part_id):
        return 0
    boxes = get_brick_primitive(part_id).hull_boxes
    spans = [
        max(b.xmax for b in boxes) - min(b.xmin for b in boxes),
        max(b.ymax for b in boxes) - min(b.ymin for b in boxes),
    ]
    return int(round(max(spans) / 20))


def _color_rank(spec: Optional[LDrawColorSpec], color_id: int) -> Tuple[int, int, float, int]:
    """Greys from light to dark, then hues around the wheel."""
    if spec is None:
        return (2, 0, 0.0, color_id)
    hue, light, saturation = colorsys.rgb_to_hls(*(c / 255 for c in spec.srgb))
    if saturation < 0.12:
        return (0, 0, -round(light, 3), color_id)
    return (1, int(hue * 12), -round(light, 3), color_id)


def owned_from_bundle_json(bundle_json_text: Optional[str]) -> Optional[Dict[str, int]]:
    """Extract `'part:colour' -> quantity` from a verified bundle's finite coloured ledger, if present."""
    if not bundle_json_text:
        return None
    try:
        ledger = json.loads(bundle_json_text).get("inventory_ledger") or {}
    except Exception:
        return None
    if ledger.get("mode") != "FINITE_COLORED" or not isinstance(ledger.get("supplied"), dict):
        return None
    out: Dict[str, int] = {}
    for raw_key, qty in ledger["supplied"].items():
        text = str(raw_key).strip().lower()
        if ":" not in text:
            continue
        part, color = text.split(":", 1)
        key = f"{part.removesuffix('.dat')}:{color}"
        out[key] = out.get(key, 0) + int(qty)
    return out


def parts_list_rows(lots: Mapping[Tuple[str, int], int], owned: Optional[Mapping[str, int]] = None) -> List[PartsListRow]:
    """Rows sorted by colour, category, size, then part number. `owned` maps `part:colour` to a quantity."""
    normalized_owned: Optional[Dict[str, int]] = None
    if owned is not None:
        normalized_owned = {}
        for raw_key, qty in owned.items():
            text = str(raw_key).strip().lower()
            if ":" in text:
                part, color = text.split(":", 1)
                key = f"{part.removesuffix('.dat')}:{color}"
                normalized_owned[key] = normalized_owned.get(key, 0) + int(qty)
    colors = load_color_crosswalk()[0]
    to_bricklink = load_ldraw_to_bricklink_colors()
    keyed: List[Tuple[Any, PartsListRow]] = []
    for (part_id, color_id), quantity in lots.items():
        name = part_name(part_id)
        category = name.split(" ", 1)[0]
        studs = _studs_long(part_id)
        bl_part, bl_status = bricklink_part(part_id)
        spec = colors.get(color_id)
        row = PartsListRow(
            part_id=part_id,
            color_id=color_id,
            quantity=quantity,
            name=name,
            category=category,
            color_name=color_name(color_id),
            color_hex=f"#{spec.value_hex}" if spec is not None else "#A0A5A9",
            length_studs=(
                studs if category in _LENGTH_BADGE_CATEGORIES and studs >= _LENGTH_BADGE_FROM_STUDS else None
            ),
            bricklink_part_id=bl_part,
            bricklink_part_status=bl_status,
            bricklink_color_id=to_bricklink.get(color_id),
            owned_quantity=None if normalized_owned is None else int(normalized_owned.get(f"{part_id}:{color_id}", 0)),
        )
        keyed.append(((_color_rank(spec, color_id), category, studs, part_id), row))
    keyed.sort(key=lambda item: item[0])
    return [row for _, row in keyed]


def to_bricklink_xml(lots: Mapping[Tuple[str, int], int]) -> Tuple[str, Dict[int, int]]:
    """(Wanted List XML, quantities of colours that BrickLink has no match for)."""
    to_bricklink = load_ldraw_to_bricklink_colors()
    unmapped: Dict[int, int] = {}
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<INVENTORY>"]
    for (part_id, color_id), quantity in sorted(lots.items()):
        bl_color = to_bricklink.get(color_id)
        lines.append("  <ITEM>")
        lines.append("    <ITEMTYPE>P</ITEMTYPE>")
        lines.append(f"    <ITEMID>{xml_escape(bricklink_part(part_id)[0])}</ITEMID>")
        if bl_color is not None:
            lines.append(f"    <COLOR>{bl_color}</COLOR>")
        lines.append(f"    <MINQTY>{quantity}</MINQTY>")
        if bl_color is None:
            # Keep the part on the list, but let the buyer pick the colour instead of guessing one.
            unmapped[color_id] = unmapped.get(color_id, 0) + quantity
            note = f"No BrickLink match for {color_name(color_id)} - choose a color"
            lines.append(f"    <REMARKS>{xml_escape(note)}</REMARKS>")
        lines.append("    <ALTERNATE>N</ALTERNATE>")
        lines.append("    <EXTRA>N</EXTRA>")
        lines.append("  </ITEM>")
    lines.append("</INVENTORY>\n")
    return "\n".join(lines), unmapped


def to_rebrickable_csv(lots: Mapping[Tuple[str, int], int]) -> str:
    colors, from_rebrickable, _, _ = load_color_crosswalk()
    to_rebrickable: Dict[int, int] = {}
    for rb_color, ld_color in sorted(from_rebrickable.items()):
        to_rebrickable.setdefault(ld_color, rb_color)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["Part", "Color", "Quantity", "Is Spare"])
    for (part_id, color_id), quantity in sorted(lots.items()):
        rb_color = to_rebrickable.get(color_id, color_id if color_id in colors else 71)
        writer.writerow([part_id, rb_color, quantity, "False"])
    return buffer.getvalue()
