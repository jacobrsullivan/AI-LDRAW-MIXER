"""
Inventory Parsing & Bill-of-Materials / Missing-Parts Exporter (`routes_inventory.py`, Phase E3).

Provides:
  - `POST /api/inventory/parse`: Normalizes `.ldr`/`.mpd`, Rebrickable `.csv`, `defusedxml` BrickLink `.xml`,
    or retail presets (`10698-1`) into canonical `(part_id, color_id, qty)` bins with `LDConfig.ldr` RGB/alpha
    swatches, plastic volume `V_inv`, and scarcity badges.
  - `POST /api/inventory/export-bom`: Exports full `Extended-2` BOM, 5-bucket ledger rows, or `10-20`
    Minimum Missing Parts suggestions as valid **BrickLink Wanted List XML** or **Rebrickable CSV**
    (round-trip compatible with `SceneInventoryLedger`).
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Literal, Optional
from xml.sax.saxutils import escape as xml_escape
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.contracts import (
    CatalogLicensePolicy,
    FoundationPolicySpec,
    InventoryInputSnapshot,
    SuggestedPartAddition,
)
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.inventory_ledger import (
    InvalidInventoryError,
    SceneInventoryLedger,
    load_color_crosswalk,
    load_ldraw_to_bricklink_colors,
)
from mixer_architect.planner.envelope_sizer import analyze_inventory_bottlenecks

router = APIRouter(prefix="/api/inventory", tags=["inventory"])

AVAILABLE_PRESETS = (
    {"id": "10698-1", "label": "LEGO Classic 10698 Large Creative Brick Box (790 pcs)"},
    {"id": "10698-nested-400", "label": "Classic 10698 Medium Subset (400 pcs)"},
    {"id": "10698-nested-150", "label": "Classic 10698 Starter Subset (150 pcs)"},
    {"id": "adversarial-sparse-odd", "label": "Adversarial Zero-1x1 Odd-Parity Bin"},
    {"id": "adversarial-monochrome", "label": "Adversarial Monochrome Bin"},
    {"id": "adversarial-no-beams", "label": "Adversarial Short-Bricks-Only (No Beams)"},
)


class InventoryParseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot: InventoryInputSnapshot
    catalog_license_policy: CatalogLicensePolicy = CatalogLicensePolicy.FULL_COMPILED_CATALOG


class BOMItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part_id: str
    color_id: int = 71
    quantity: int = Field(ge=1)


class BOMExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    export_kind: Literal["FULL_BOM", "MISSING_PARTS", "CUSTOM_ITEMS"] = "FULL_BOM"
    format: Literal["BRICKLINK_XML", "REBRICKABLE_CSV"] = "BRICKLINK_XML"
    mpd_text: Optional[str] = None
    suggested_additions: List[SuggestedPartAddition] = Field(default_factory=list)
    items: List[BOMItemInput] = Field(default_factory=list)


@router.get("/presets")
def list_inventory_presets() -> Dict[str, Any]:
    return {"presets": list(AVAILABLE_PRESETS)}


@router.post("/parse")
def parse_inventory_endpoint(req: InventoryParseRequest) -> Dict[str, Any]:
    try:
        ledger = SceneInventoryLedger(req.snapshot, req.catalog_license_policy)
    except InvalidInventoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ld_map, _, _, _ = load_color_crosswalk()
    if ledger.mode == "OPEN_CATALOG":
        return {
            "mode": "OPEN_CATALOG",
            "total_pieces": None,
            "distinct_molds": 16085 if req.catalog_license_policy == CatalogLicensePolicy.FULL_COMPILED_CATALOG else 918,
            "distinct_colors": len(ld_map),
            "canonical_envelope_ldu3": None,
            "scarcity_badges": [],
            "items": [],
            "ledger_report": ledger.to_report().model_dump(),
        }

    prof = analyze_inventory_bottlenecks(ledger)
    items: List[Dict[str, Any]] = []
    molds_seen: set[str] = set()
    colors_seen: set[int] = set()

    for key, qty in sorted(ledger.usable_under_policy.items()):
        if qty <= 0:
            continue
        if ":" in key:
            pid, cid_s = key.rsplit(":", 1)
            cid = int(cid_s)
        else:
            pid, cid = key, 71
        molds_seen.add(pid)
        colors_seen.add(cid)

        cspec = ld_map.get(cid)
        items.append(
            {
                "key": key,
                "part_id": pid,
                "color_id": cid,
                "color_name": cspec.name if cspec else f"Color {cid}",
                "hex_rgb": f"#{cspec.value_hex}" if cspec else "#A0A5A9",
                "alpha": cspec.alpha if cspec else 255,
                "is_translucent": cspec.is_translucent if cspec else False,
                "quantity": int(qty),
            }
        )

    badges: List[str] = []
    if prof.count_1x1_parity_units == 0:
        badges.append("zero_1x1_parity")
    elif prof.has_odd_parity_shortage:
        badges.append("scarce_1x1")
    if not prof.has_arch_or_lintel_bricks:
        badges.append("missing_arch_lintels")
    if prof.is_monochrome and items:
        badges.append("monochrome_kit")
    if not prof.has_baseplate_in_stock:
        badges.append("no_baseplate_in_bin")

    env_vol = prof.canonical_envelope_ldu3
    has_baseplate = prof.has_baseplate_in_stock
    return {
        "mode": ledger.mode,
        "total_pieces": int(sum(it["quantity"] for it in items)),
        "distinct_molds": len(molds_seen),
        "distinct_colors": len(colors_seen),
        "canonical_envelope_ldu3": int(env_vol),
        "scarcity_badges": badges,
        "items": items,
        "policy_excluded_count": len(ledger.policy_excluded_items),
        "unknown_or_sticker_count": sum(ledger.unknown_or_sticker_items.values()),
        "ledger_report": ledger.to_report().model_dump(),
        "foundation_recommendation": (
            FoundationPolicySpec.CLUTCHED_BASEPLATE.value
            if has_baseplate
            else FoundationPolicySpec.TABLE_FRICTION_ONLY.value
        ),
    }


@router.post("/export-bom")
def export_bom_endpoint(req: BOMExportRequest) -> Dict[str, Any]:
    ld_map, rb_to_ld, _, _ = load_color_crosswalk()
    # Build deterministic inverse color maps (preferring lowest canonical ID when multiple map to same LDraw color)
    ld_to_bl = load_ldraw_to_bricklink_colors()
    ld_to_rb: Dict[int, int] = {}
    for rb_c, ld_c in sorted(rb_to_ld.items()):
        ld_to_rb.setdefault(ld_c, rb_c)

    agg: Dict[tuple[str, int], int] = {}
    if req.export_kind == "FULL_BOM" and req.mpd_text:
        try:
            leaves, _ = parse_mpd_world_instances(req.mpd_text, default_parent_color=15)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid MPD text: {exc}") from exc
        for lf in leaves:
            k = (lf.part_id.lower(), int(lf.resolved_color_id))
            agg[k] = agg.get(k, 0) + 1
    elif req.export_kind == "MISSING_PARTS" and req.suggested_additions:
        for sa in req.suggested_additions:
            k = (sa.part_id.lower(), int(sa.color_id))
            agg[k] = agg.get(k, 0) + int(sa.suggested_quantity)
    elif req.items:
        for it in req.items:
            k = (it.part_id.lower(), int(it.color_id))
            agg[k] = agg.get(k, 0) + int(it.quantity)
    else:
        raise HTTPException(status_code=400, detail="Provide mpd_text, suggested_additions, or items to export.")

    sorted_rows = sorted(agg.items())
    total_qty = sum(q for _, q in sorted_rows)
    unmapped_qty: Dict[int, int] = {}

    def _color_name(ld_cid: int) -> str:
        return ld_map[ld_cid].name.replace("_", " ") if ld_cid in ld_map else f"LDraw color {ld_cid}"

    if req.format == "BRICKLINK_XML":
        xml_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<INVENTORY>"]
        for (pid, ld_cid), qty in sorted_rows:
            bl_cid = ld_to_bl.get(ld_cid)
            xml_lines.append("  <ITEM>")
            xml_lines.append("    <ITEMTYPE>P</ITEMTYPE>")
            xml_lines.append(f"    <ITEMID>{xml_escape(pid)}</ITEMID>")
            if bl_cid is not None:
                xml_lines.append(f"    <COLOR>{int(bl_cid)}</COLOR>")
            xml_lines.append(f"    <MINQTY>{int(qty)}</MINQTY>")
            if bl_cid is None:
                # Keep the part on the list, but let the buyer pick the colour instead of guessing one.
                unmapped_qty[ld_cid] = unmapped_qty.get(ld_cid, 0) + int(qty)
                note = f"No BrickLink match for {_color_name(ld_cid)} - choose a color"
                xml_lines.append(f"    <REMARKS>{xml_escape(note)}</REMARKS>")
            xml_lines.append("    <ALTERNATE>N</ALTERNATE>")
            xml_lines.append("    <EXTRA>N</EXTRA>")
            xml_lines.append("  </ITEM>")
        xml_lines.append("</INVENTORY>\n")
        payload_str = "\n".join(xml_lines)
        filename = "bricklink_wanted_list.xml"
        mime = "application/xml"
    else:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["Part", "Color", "Quantity", "Is Spare"])
        for (pid, ld_cid), qty in sorted_rows:
            rb_cid = ld_to_rb.get(ld_cid, ld_cid if ld_cid in ld_map else 71)
            writer.writerow([pid, int(rb_cid), int(qty), "False"])
        payload_str = buf.getvalue()
        filename = "rebrickable_parts_list.csv"
        mime = "text/csv"

    return {
        "format": req.format,
        "export_kind": req.export_kind,
        "distinct_lots": len(sorted_rows),
        "total_pieces": int(total_qty),
        "unmapped_colors": [
            {"color_id": cid, "color_name": _color_name(cid), "quantity": q}
            for cid, q in sorted(unmapped_qty.items())
        ],
        "filename": filename,
        "mime_type": mime,
        "content": payload_str,
    }
