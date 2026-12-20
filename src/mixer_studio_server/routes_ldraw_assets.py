"""
Shared Official LDraw `.dat` & `LDConfig.ldr` Asset Server (`routes_ldraw_assets.py`, Phase E3).

Serves URLs expected by `LDRAW-CORE-VIEWER` (`PartsFileManager` & Three.js `LDrawLoader`):
  - `GET /api/parts/status`
  - `GET /api/parts/ldconfig`
  - `GET /api/parts/{part_path:path}`
  - `GET /ldraw/{asset_path:path}`

Resolves case-insensitively across `parts/`, `parts/s/`, `p/`, `p/48/`, `models/` inside the active
`LDRAW_DIR` (or falls back cleanly to bundled `src/mixer_architect/assets/LDConfig.ldr` when no
external `.dat` library is installed yet).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

from mixer_architect.contracts import default_mixer_data_dir
from mixer_architect.verification.ldraw_datum_guard import expand_official_ldraw_alias_candidates

router = APIRouter(tags=["ldraw_assets"])
_LDRAW_HIT_CACHE: Dict[tuple[str, str], Path] = {}


def resolve_active_ldraw_dir() -> Optional[Path]:
    env_val = os.environ.get("LDRAW_DIR")
    if env_val is not None and env_val.strip() == "":
        return None
    candidates = [
        env_val or "",
        str(default_mixer_data_dir() / "ldraw" / "official"),
        str(default_mixer_data_dir() / "ldraw"),
        str(Path.home() / "ldraw"),
    ]
    for c in candidates:
        if not c:
            continue
        p = Path(c)
        if (p / "parts").is_dir():
            return p.resolve()
    return None


def _bundled_ldconfig_path() -> Path:
    return Path(__file__).resolve().parent.parent / "mixer_architect" / "assets" / "LDConfig.ldr"


def _lookup_ldraw_file(rel_query: str) -> Optional[Path]:
    ld_root = resolve_active_ldraw_dir()
    clean = rel_query.strip().replace("\\", "/").lstrip("/")
    if not clean or ".." in clean.split("/"):
        return None
    while clean.lower().startswith("unofficial/"):
        clean = clean[len("unofficial/") :].lstrip("/")
    if not clean or ".." in clean.split("/"):
        return None
    if clean.lower() == "ldconfig.ldr":
        if ld_root is not None and (ld_root / "LDConfig.ldr").is_file():
            return (ld_root / "LDConfig.ldr").resolve()
        bp = _bundled_ldconfig_path()
        return bp if bp.is_file() else None

    if ld_root is None:
        return None

    low = clean.lower()
    hit_key = (str(ld_root), low)
    cached_hit = _LDRAW_HIT_CACHE.get(hit_key)
    if cached_hit is not None and cached_hit.is_file():
        return cached_hit
    rel_variants = [low]
    cur_v = low
    for _ in range(2):
        matched_lead = False
        for lead in ("parts/", "p/", "models/"):
            if cur_v.startswith(lead) and len(cur_v) > len(lead):
                cur_v = cur_v[len(lead) :]
                if cur_v not in rel_variants:
                    rel_variants.append(cur_v)
                matched_lead = True
                break
        if not matched_lead:
            break

    expanded_list = []
    for v in rel_variants:
        if v.startswith("s/"):
            cands = (f"parts/{v}", v)
        elif v.startswith(("48/", "8/")):
            cands = (f"p/{v}", v)
        else:
            cands = (v,)
        for c_item in cands:
            if c_item not in expanded_list:
                expanded_list.append(c_item)
    expanded_rels = tuple(expanded_list)

    low_candidates = []
    for er in expanded_rels:
        raw_list = [f"{er}.dat", er] if not er.endswith((".dat", ".ldr", ".mpd")) else [er]
        for rc in raw_list:
            for ac in expand_official_ldraw_alias_candidates(rc):
                if ac not in low_candidates:
                    low_candidates.append(ac)

    search_prefixes = ("", "parts/", "p/", "parts/s/", "p/48/", "p/8/", "models/")
    for cand_rel in low_candidates:
        for pref in search_prefixes:
            p_lex = ld_root / f"{pref}{cand_rel}"
            if p_lex.is_file():
                resolved = p_lex.resolve()
                if resolved.is_relative_to(ld_root):
                    if len(_LDRAW_HIT_CACHE) < 8192:
                        _LDRAW_HIT_CACHE[hit_key] = resolved
                    return resolved
    return None


@router.get("/api/parts/status")
def get_ldraw_parts_status() -> Dict[str, Any]:
    ld_root = resolve_active_ldraw_dir()
    bundled_cfg = _bundled_ldconfig_path().is_file()
    return {
        "ldraw_library_available": ld_root is not None,
        "ldraw_dir": str(ld_root) if ld_root is not None else None,
        "ldconfig_available": bool((ld_root and (ld_root / "LDConfig.ldr").is_file()) or bundled_cfg),
        "bootstrap_hint": (
            "Ready"
            if ld_root is not None
            else "Run 'ai-ldraw-mixer bootstrap-ldraw' or set LDRAW_DIR (or extract LDraw complete.zip into MIXER_DATA_DIR/ldraw/official)"
        ),
    }


IMMUTABLE_LDRAW_CACHE_HEADERS: Dict[str, str] = {
    "Cache-Control": "public, max-age=31536000, s-maxage=31536000, immutable",
}


@router.get("/api/parts/ldconfig", response_class=PlainTextResponse)
def get_ldconfig_ldr() -> PlainTextResponse:
    p = _lookup_ldraw_file("LDConfig.ldr")
    if p is None:
        raise HTTPException(status_code=404, detail="LDConfig.ldr not found")
    return PlainTextResponse(
        p.read_text(encoding="utf-8", errors="replace"),
        headers=IMMUTABLE_LDRAW_CACHE_HEADERS,
    )


@router.get("/api/parts/{part_path:path}", response_class=PlainTextResponse)
def get_part_dat_api(part_path: str) -> PlainTextResponse:
    p = _lookup_ldraw_file(part_path)
    if p is None:
        raise HTTPException(status_code=404, detail=f"LDraw part not found: {part_path}")
    return PlainTextResponse(
        p.read_text(encoding="utf-8", errors="replace"),
        headers=IMMUTABLE_LDRAW_CACHE_HEADERS,
    )


@router.get("/ldraw/{asset_path:path}", response_class=PlainTextResponse)
def get_ldraw_raw_asset(asset_path: str) -> PlainTextResponse:
    p = _lookup_ldraw_file(asset_path)
    if p is None:
        raise HTTPException(status_code=404, detail=f"LDraw asset not found: {asset_path}")
    return PlainTextResponse(
        p.read_text(encoding="utf-8", errors="replace"),
        headers=IMMUTABLE_LDRAW_CACHE_HEADERS,
    )
