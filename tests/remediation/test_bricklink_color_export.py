"""
BrickLink Wanted List colour export: an LDraw colour must be sent as its real BrickLink colour ID or
reported as unmapped. It must never be passed through as if the two numbering systems were the same
(LDraw `6` is Brown, BrickLink `6` is Green).
"""

from __future__ import annotations

from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

UAT_DIR = Path(__file__).resolve().parents[2] / "UAT"
if str(UAT_DIR) not in sys.path:
    sys.path.insert(0, str(UAT_DIR))

from mixer_architect.contracts import InventoryInputSnapshot  # noqa: E402
from mixer_architect.inventory_ledger import (  # noqa: E402
    InvalidInventoryError,
    load_color_crosswalk,
    load_ldraw_to_bricklink_colors,
    parse_raw_inventory_counts,
)
from mixer_studio_server.routes_inventory import BOMExportRequest, export_bom_endpoint  # noqa: E402
from uat_harness.oracles import compute_expected_bricklink_lots_from_mpd  # noqa: E402

# LDraw code -> (LDraw name, BrickLink colour ID). Each used to be exported as a different colour.
PREVIOUSLY_WRONG = {
    6: ("Brown", 8),
    9: ("Light_Blue", 62),
    11: ("Light_Turquoise", 40),
    12: ("Salmon", 25),
    17: ("Light_Green", 38),
    20: ("Light_Violet", 44),
    68: ("Very_Light_Orange", 96),
    77: ("Light_Pink", 56),
    308: ("Dark_Brown", 120),
}
UNMAPPED_LDRAW_COLOR = 10002  # Rubber_Green: no BrickLink colour of its own


def _export(*items: tuple[str, int, int]) -> dict:
    return export_bom_endpoint(
        BOMExportRequest(
            export_kind="CUSTOM_ITEMS",
            items=[{"part_id": p, "color_id": c, "quantity": q} for p, c, q in items],
        )
    )


def _reimport(xml_text: str) -> dict:
    return parse_raw_inventory_counts(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="BRICKLINK_XML", raw_payload=xml_text)
    )


@pytest.mark.parametrize("ld_code", sorted(PREVIOUSLY_WRONG))
def test_colour_exports_as_its_real_bricklink_id_and_round_trips(ld_code: int) -> None:
    name, bl_code = PREVIOUSLY_WRONG[ld_code]
    assert load_color_crosswalk()[0][ld_code].name == name

    out = _export(("3001", ld_code, 3))
    assert ET.fromstring(out["content"]).findtext("ITEM/COLOR") == str(bl_code)
    assert out["unmapped_colors"] == []
    assert _reimport(out["content"]) == {f"3001:{ld_code}": 3}


def test_unmapped_colour_is_reported_and_never_guessed() -> None:
    assert UNMAPPED_LDRAW_COLOR not in load_ldraw_to_bricklink_colors()

    out = _export(("3001", UNMAPPED_LDRAW_COLOR, 2), ("3003", UNMAPPED_LDRAW_COLOR, 1), ("3004", 4, 5))
    items = {i.findtext("ITEMID"): i for i in ET.fromstring(out["content"]).findall("ITEM")}

    # The parts stay on the list, with no colour and a note naming the one that was wanted.
    assert items["3001"].find("COLOR") is None
    assert "Rubber Green" in items["3001"].findtext("REMARKS")
    assert items["3004"].findtext("COLOR") == "5"
    assert items["3004"].find("REMARKS") is None
    assert out["total_pieces"] == 8
    assert out["unmapped_colors"] == [
        {"color_id": UNMAPPED_LDRAW_COLOR, "color_name": "Rubber Green", "quantity": 3}
    ]


def test_reimporting_a_list_with_an_unset_colour_fails_instead_of_turning_black() -> None:
    out = _export(("3001", UNMAPPED_LDRAW_COLOR, 2))
    with pytest.raises(InvalidInventoryError, match="no COLOR"):
        _reimport(out["content"])


def test_every_bricklink_mapping_points_to_a_distinct_known_ldraw_colour() -> None:
    ld_map, _, bl_to_ld, _ = load_color_crosswalk()
    assert set(bl_to_ld.values()) <= set(ld_map)
    assert len(set(bl_to_ld.values())) == len(bl_to_ld)


def test_uat_oracle_expects_real_ids_and_flags_unmapped_colours() -> None:
    mpd = "\n".join(
        [
            "0 FILE main.ldr",
            "1 6 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            f"1 {UNMAPPED_LDRAW_COLOR} 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE",
        ]
    )
    assert compute_expected_bricklink_lots_from_mpd(mpd) == {("3001", 8): 1, ("3001", -1): 1}
