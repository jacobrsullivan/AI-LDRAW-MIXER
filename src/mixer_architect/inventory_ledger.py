"""
Conserved 5-Bucket Inventory Canonicalization, Multi-Format Safe Parsers, `LDConfig.ldr`
Material/Translucency Table, and Catalog License Policy Enforcement (`FR-1` & `FR-5`).

Supports:
  - LDraw `.ldr`/`.mpd` bins (recursive submodel expansion, `color 16` inheritance, cycle rejection)
  - Rebrickable CSV (`Part,Color,Quantity[,Is Spare]` mapped via pinned `color_id_crosswalk.json`)
  - BrickLink XML (`<INVENTORY>` parsed safely via `defusedxml.ElementTree`)
  - Version-pinned presets (`10698-1` 790 pcs, `10698-nested-400`, `10698-nested-150`, adversarial kits)
  - Conserved 5-bucket ledger (`supplied`, `usable_under_policy`, `reserved`, `used`, `remaining`)
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Dict, Optional, Sequence, Tuple
import defusedxml.ElementTree as SafeET

from mixer_architect.contracts import (
    CatalogLicensePolicy,
    InventoryInputSnapshot,
    InventoryLedgerReport,
)
from mixer_architect.identity_and_locks import parse_mpd_world_instances


class InvalidInventoryError(ValueError):
    """Raised when an input inventory file is malformed, cyclic, or violates safety bounds."""


@dataclass(frozen=True, slots=True)
class LDrawColorSpec:
    code: int
    name: str
    value_hex: str
    edge_hex: str
    srgb: Tuple[int, int, int]
    alpha: int
    is_translucent: bool


def _assets_dir() -> Path:
    return Path(__file__).resolve().parent / "assets"


@lru_cache(maxsize=1)
def load_color_crosswalk() -> Tuple[Dict[int, LDrawColorSpec], Dict[int, int], Dict[int, int], str]:
    cw_path = _assets_dir() / "inventories" / "color_id_crosswalk.json"
    raw = cw_path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    ld_map: Dict[int, LDrawColorSpec] = {}
    for k, v in data["ldraw_colors"].items():
        vh = str(v["value_hex"])
        srgb = (int(vh[0:2], 16), int(vh[2:4], 16), int(vh[4:6], 16))
        ld_map[int(k)] = LDrawColorSpec(
            code=int(v["code"]),
            name=str(v["name"]),
            value_hex=vh,
            edge_hex=str(v["edge_hex"]),
            srgb=srgb,
            alpha=int(v["alpha"]),
            is_translucent=bool(v["is_translucent"]),
        )
    rb_map = {int(k): int(v) for k, v in data["rebrickable_to_ldraw"].items()}
    bl_map = {int(k): int(v) for k, v in data["bricklink_to_ldraw"].items()}
    return ld_map, rb_map, bl_map, str(data["ldconfig_sha256"])


def load_ldraw_to_bricklink_colors() -> Dict[int, int]:
    """
    LDraw colour code -> BrickLink colour ID (lowest ID when several share an LDraw colour).
    The two systems number colours independently, so callers must treat a missing key as "no BrickLink
    colour" and report it, never fall back to the LDraw code (LDraw `6` = Brown, BrickLink `6` = Green).
    """
    _, _, bl_to_ld, _ = load_color_crosswalk()
    out: Dict[int, int] = {}
    for bl_c, ld_c in sorted(bl_to_ld.items()):
        out.setdefault(ld_c, bl_c)
    return out


@lru_cache(maxsize=1)
def load_bricklink_part_numbers() -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    (LDraw part -> BrickLink number, BrickLink number -> LDraw part), only where the two numbers differ.
    Built from the LDraw library by `scripts/build_bricklink_part_numbers.py`.
    """
    path = _assets_dir() / "inventories" / "bricklink_part_numbers.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return dict(data["ldraw_to_bricklink"]), dict(data["bricklink_to_ldraw"])


def is_ldraw_color_translucent(color_id: int) -> bool:
    """Resolve translucency strictly from official `LDConfig.ldr` `ALPHA` definitions."""
    ld_map, _, _, _ = load_color_crosswalk()
    spec = ld_map.get(int(color_id))
    return bool(spec.is_translucent) if spec is not None else False


def resolve_part_and_policy_eligibility(
    raw_part_id: str,
    allow_mold_alias_substitution: bool,
    catalog_policy: CatalogLicensePolicy,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Resolve `raw_part_id` against `topo_brick` catalog and `CatalogLicensePolicy`.
    Returns `(resolved_part_id, None)` if usable, `(None, exclusion_reason)` if policy-excluded,
    or `(None, "UNKNOWN_OR_STICKER")` if unrecognized.
    """
    import topo_brick as tb
    from topo_brick.interface.brick_catalog import (
        EXTENDED_BRICK_CATALOG,
        get_declarative_part_spec,
        is_known_part_id,
    )
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG

    pid_clean = re.sub(r"\.(dat|ldr)$", "", raw_part_id.strip().lower(), flags=re.I)
    if not pid_clean or "stk" in pid_clean:
        return None, "UNKNOWN_OR_STICKER"

    exact_known = is_known_part_id(pid_clean)
    if exact_known:
        resolved = pid_clean if pid_clean in EXTENDED_BRICK_CATALOG else pid_clean.lower()
    elif allow_mold_alias_substitution:
        combined = dict(EXTENDED_BRICK_CATALOG)
        alias_id = tb.normalize_ldraw_part_id(pid_clean, combined)
        if is_known_part_id(alias_id):
            resolved = alias_id
        else:
            # Strip trailing print suffixes like pr0008 / p01 only when alias substitution is explicitly enabled
            base_m = re.match(r"^(\d+[a-z]?)(?:p[a-z0-9]+|pr\d+)$", pid_clean)
            if base_m and is_known_part_id(base_m.group(1)):
                resolved = base_m.group(1)
            else:
                return None, "UNKNOWN_OR_STICKER"
    else:
        return None, "UNKNOWN_OR_STICKER"

    if catalog_policy == CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG:
        # Exclude Tier B parts whose connector provenance relies on CC-BY-SA-4.0 LDCad Shadow data
        if resolved not in EXTENDED_BRICK_CATALOG and COMPILED_LDRAW_CATALOG.is_available:
            spec = get_declarative_part_spec(resolved)
            conn_lic = spec.provenance.connector_license
            if "CC-BY-SA" in conn_lic:
                return None, f"EXCLUDED_BY_ATTRIBUTION_ONLY_CATALOG ({conn_lic})"

    return resolved, None


PRESET_FILE_MAP: Dict[str, str] = {
    "10698-1": "set_10698_1_790.json",
    "10698-nested-400": "set_10698_nested_400.json",
    "10698-nested-150": "set_10698_nested_150.json",
    "adversarial-sparse-odd": "adversarial_sparse_odd.json",
    "adversarial-monochrome": "adversarial_monochrome.json",
    "adversarial-no-beams": "adversarial_no_beams.json",
}


def parse_raw_inventory_counts(snapshot: InventoryInputSnapshot) -> Dict[str, int]:
    """Parse `snapshot` into raw `part_id:ldraw_color_id -> qty` counts before catalog filtering."""
    ld_map, rb_map, bl_map, _ = load_color_crosswalk()
    if snapshot.mode == "OPEN_CATALOG":
        return {}

    if snapshot.format_kind == "PRESET_SET":
        pid = snapshot.preset_id or "10698-1"
        fname = PRESET_FILE_MAP.get(pid)
        if fname is None:
            raise InvalidInventoryError(f"Unknown inventory preset_id {pid!r}.")
        pdata = json.loads((_assets_dir() / "inventories" / fname).read_text(encoding="utf-8"))
        return {str(k): int(v) for k, v in pdata["colored_counts"].items() if int(v) > 0}

    if snapshot.format_kind == "DICT":
        if snapshot.mode == "FINITE_SHAPE_ONLY":
            return {f"{k.strip().lower()}:15": int(v) for k, v in snapshot.shape_counts.items() if int(v) > 0}
        out: Dict[str, int] = {}
        for k, v in snapshot.colored_counts.items():
            if int(v) < 0:
                raise InvalidInventoryError(f"Negative inventory count for {k!r}: {v}")
            if int(v) > 0:
                if ":" not in k:
                    raise InvalidInventoryError(f"Colored inventory key must be 'part_id:color_id', got {k!r}")
                p_tok, c_tok = k.rsplit(":", 1)
                cid = int(c_tok)
                if cid not in ld_map and cid != 16:
                    raise InvalidInventoryError(f"Unrecognized LDraw color_id {cid} in {k!r}")
                out[f"{p_tok.strip().lower()}:{cid}"] = out.get(f"{p_tok.strip().lower()}:{cid}", 0) + int(v)
        return out

    raw_text = snapshot.raw_payload or ""
    if not raw_text.strip():
        raise InvalidInventoryError(f"Empty raw_payload for format_kind={snapshot.format_kind!r}")

    if snapshot.format_kind == "LDR_MPD":
        try:
            leaves, _ = parse_mpd_world_instances(raw_text, default_parent_color=15)
        except ValueError as exc:
            raise InvalidInventoryError(str(exc)) from exc
        counts_mpd: Dict[str, int] = {}
        for lf in leaves:
            key = f"{lf.part_id}:{lf.resolved_color_id}"
            counts_mpd[key] = counts_mpd.get(key, 0) + 1
        return counts_mpd

    if snapshot.format_kind == "REBRICKABLE_CSV":
        reader = csv.DictReader(io.StringIO(raw_text))
        counts_rb: Dict[str, int] = {}
        for row in reader:
            norm_row = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k is not None and v is not None}
            is_spare = norm_row.get("is spare", norm_row.get("is_spare", "false")).lower() in ("t", "true", "1")
            if snapshot.exclude_spares and is_spare:
                continue
            part_num = norm_row.get("part", norm_row.get("part_num", "")).lower()
            rb_col_str = norm_row.get("color", norm_row.get("color_id", ""))
            qty_str = norm_row.get("quantity", norm_row.get("qty", "0"))
            if not part_num or not rb_col_str:
                raise InvalidInventoryError(f"Malformed Rebrickable CSV row: {row!r}")
            rb_cid = int(rb_col_str)
            ld_cid = rb_map.get(rb_cid, rb_cid if rb_cid in ld_map else None)
            if ld_cid is None:
                raise InvalidInventoryError(f"Unmapped Rebrickable color_id {rb_cid}")
            qty = int(qty_str)
            if qty > 0:
                key = f"{part_num}:{ld_cid}"
                counts_rb[key] = counts_rb.get(key, 0) + qty
        return counts_rb

    if snapshot.format_kind == "BRICKLINK_XML":
        try:
            root = SafeET.fromstring(raw_text)
        except Exception as exc:
            raise InvalidInventoryError(f"Safe XML parse failed on BrickLink XML: {exc}") from exc
        counts_bl: Dict[str, int] = {}
        for item in root.findall(".//ITEM"):
            itype = (item.findtext("ITEMTYPE") or "P").strip().upper()
            if itype != "P":
                continue
            alt = (item.findtext("ALTERNATE") or "N").strip().upper()
            extra = (item.findtext("EXTRA") or "N").strip().upper()
            if alt != "N" or (snapshot.exclude_spares and extra == "Y"):
                continue
            itemid = (item.findtext("ITEMID") or "").strip().lower()
            if item.find("COLOR") is None:
                raise InvalidInventoryError(
                    f"BrickLink item {itemid!r} has no COLOR. Choose a colour for it and import the list again."
                )
            bl_col = int((item.findtext("COLOR") or "0").strip())
            qty_txt = item.findtext("MINQTY") or item.findtext("QTY") or "0"
            qty = int(qty_txt.strip())
            ld_cid = bl_map.get(bl_col, bl_col if bl_col in ld_map else None)
            if ld_cid is None:
                raise InvalidInventoryError(f"Unmapped BrickLink COLOR {bl_col}")
            itemid = load_bricklink_part_numbers()[1].get(itemid, itemid)
            if itemid and qty > 0:
                key = f"{itemid}:{ld_cid}"
                counts_bl[key] = counts_bl.get(key, 0) + qty
        return counts_bl

    raise InvalidInventoryError(f"Unsupported format_kind {snapshot.format_kind!r}")


class SceneInventoryLedger:
    """
    Mutable scene-wide inventory conservation ledger enforcing:
      usable_under_policy[k] == used[k] + remaining[k] (with reserved[k] <= remaining[k] + used_from_reserved).
    """

    def __init__(
        self,
        snapshot: InventoryInputSnapshot,
        catalog_policy: CatalogLicensePolicy,
        retained_scene_mpd: Optional[str] = None,
    ) -> None:
        self.snapshot = snapshot
        self.catalog_policy = catalog_policy
        self.mode = snapshot.mode
        self.supplied: Dict[str, int] = parse_raw_inventory_counts(snapshot)
        self.usable_under_policy: Dict[str, int] = {}
        self.policy_excluded_items: Dict[str, str] = {}
        self.unknown_or_sticker_items: Dict[str, int] = {}

        if self.mode != "OPEN_CATALOG":
            for key, qty in sorted(self.supplied.items()):
                pid_raw, cid_str = key.rsplit(":", 1)
                res_pid, err_tag = resolve_part_and_policy_eligibility(
                    pid_raw,
                    allow_mold_alias_substitution=snapshot.allow_mold_alias_substitution,
                    catalog_policy=catalog_policy,
                )
                if res_pid is None:
                    if err_tag == "UNKNOWN_OR_STICKER":
                        self.unknown_or_sticker_items[key] = self.unknown_or_sticker_items.get(key, 0) + qty
                    else:
                        self.policy_excluded_items[key] = str(err_tag)
                else:
                    norm_key = (
                        res_pid if self.mode == "FINITE_SHAPE_ONLY" else f"{res_pid}:{int(cid_str)}"
                    )
                    self.usable_under_policy[norm_key] = self.usable_under_policy.get(norm_key, 0) + qty

        self.reserved: Dict[str, int] = {}
        self.used: Dict[str, int] = {}

        # Handle retained existing scene bricks (subtract ONLY when `is_total_stock == True`)
        if retained_scene_mpd and self.mode != "OPEN_CATALOG" and snapshot.is_total_stock:
            leaves, _ = parse_mpd_world_instances(retained_scene_mpd)
            for lf in leaves:
                res_pid, _ = resolve_part_and_policy_eligibility(
                    lf.part_id,
                    allow_mold_alias_substitution=snapshot.allow_mold_alias_substitution,
                    catalog_policy=catalog_policy,
                )
                eff_pid = res_pid or lf.part_id
                key = eff_pid if self.mode == "FINITE_SHAPE_ONLY" else f"{eff_pid}:{lf.resolved_color_id}"
                self.reserve_and_consume(key, 1)

    def snapshot_sha256(self) -> str:
        payload = {
            "mode": self.mode,
            "is_total_stock": self.snapshot.is_total_stock,
            "allow_alias": self.snapshot.allow_mold_alias_substitution,
            "usable": self.usable_under_policy,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    def available_unreserved(self, key: str) -> int:
        if self.mode == "OPEN_CATALOG":
            return 999_999
        usable = self.usable_under_policy.get(key, 0)
        used = self.used.get(key, 0)
        unconsumed_res = max(0, self.reserved.get(key, 0) - used)
        return usable - used - unconsumed_res

    def reserve(self, key: str, qty: int) -> bool:
        if qty <= 0 or self.mode == "OPEN_CATALOG":
            return True
        if self.available_unreserved(key) < qty:
            return False
        self.reserved[key] = self.reserved.get(key, 0) + qty
        return True

    def reserve_and_consume(self, key: str, qty: int) -> None:
        if qty <= 0 or self.mode == "OPEN_CATALOG":
            return
        self.reserved[key] = self.reserved.get(key, 0) + qty
        self.used[key] = self.used.get(key, 0) + qty

    def record_used_parts(self, placed_parts: Sequence[Tuple[str, int]]) -> None:
        """Record newly realized `(part_id, color_id)` bricks into `self.used`."""
        for pid, cid in placed_parts:
            res_pid, _ = resolve_part_and_policy_eligibility(
                pid.lower(),
                allow_mold_alias_substitution=self.snapshot.allow_mold_alias_substitution,
                catalog_policy=self.catalog_policy,
            )
            eff_pid = (res_pid or pid).lower()
            key = eff_pid if self.mode == "FINITE_SHAPE_ONLY" else f"{eff_pid}:{int(cid)}"
            self.used[key] = self.used.get(key, 0) + 1

    def remaining_pool_for_solver(self) -> Dict[str, int]:
        """Return net available counts (`usable - used`) for `topo_brick` realization."""
        if self.mode == "OPEN_CATALOG":
            return {}
        out: Dict[str, int] = {}
        for k, u_avail in self.usable_under_policy.items():
            rem = u_avail - self.used.get(k, 0)
            if rem > 0:
                out[k] = rem
        return out

    def marginal_mold_counts_for_v51(self) -> Dict[str, int]:
        """Aggregate remaining counts by `part_id` for `v5.1.0` shape-only `inventory_counts`."""
        pool = self.remaining_pool_for_solver()
        out: Dict[str, int] = {}
        for k, qty in pool.items():
            pid = k.split(":")[0] if ":" in k else k
            out[pid] = out.get(pid, 0) + qty
        return out

    def to_report(self) -> InventoryLedgerReport:
        if self.mode == "OPEN_CATALOG":
            return InventoryLedgerReport(
                mode=self.mode,
                is_total_stock=self.snapshot.is_total_stock,
                supplied={},
                usable_under_policy={},
                reserved=dict(self.reserved),
                used=dict(self.used),
                remaining={},
                open_catalog_retail_caveat=(
                    "OPEN_CATALOG selects from COMBINED_BRICK_CATALOG and LDConfig.ldr colours; "
                    "individual mold-colour pairs are not guaranteed to exist as official retail LEGO elements."
                ),
            )
        all_keys = sorted(set(self.usable_under_policy) | set(self.used))
        rem = {k: self.usable_under_policy.get(k, 0) - self.used.get(k, 0) for k in all_keys}
        return InventoryLedgerReport(
            mode=self.mode,
            is_total_stock=self.snapshot.is_total_stock,
            supplied=dict(self.supplied),
            usable_under_policy=dict(self.usable_under_policy),
            reserved=dict(self.reserved),
            used=dict(self.used),
            remaining=rem,
            policy_excluded_items=dict(self.policy_excluded_items),
            unknown_or_sticker_items=dict(self.unknown_or_sticker_items),
        )
