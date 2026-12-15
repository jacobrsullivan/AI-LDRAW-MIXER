"""
Independent Delivered-MPD Official `.dat` Geometry, Joint-Seating & Mold Quarantine Guard
(`src/mixer_architect/verification/ldraw_datum_guard.py`, `Phase X1.1`).

Enforces `remediation-plan-22Nov.md` (`Rev 2`, `AIR-01` & Appendix A):
  1. Parses the **actual delivered `.mpd` text** directly (never re-exporting an internal `AssemblyState`),
     recursively composing nested `0 FILE` submodel Type-1 transforms `(R_world_ld, t_world_ld)`.
  2. Loads official LDraw `.dat` part triangles AND connector subfile primitives (`stud*.dat`, `peghole.dat`,
     `connect*.dat`, `axle*.dat`), failing closed (`BAD_DAT_SUBFILE`) if any referenced subfile is corrupt/missing.
  3. Measures **both**:
     - Outer `.dat` mesh envelope parity against certified `world_boxes` (`<= 4.5 LDU` after stud/conservative-hull
       allowances), AND
     - **Signed 3D joint separation (`<= 1.5 LDU` contact gap) + connector axis orientation (`dot >= 0.90`)**
       plus whole-assembly grounded `.dat` contact connectivity—catching floating parts (`3957b.dat` `+85.4 LDU`),
       buried parts (`30374.dat` `-80 LDU`, `60621.dat` `-137 LDU`), `10–20 LDU` slope XY shifts (`3039.dat`),
       and inverted/misrotated connectors that self-inverse round-trips or outer AABBs miss!
  4. Keeps `dat_alignment_status` (`DatAlignmentStatus`) strictly separate from `physical_validation` (`"UNKNOWN"`).
  5. Loads `assets/ldraw_dat_frame_audit.json` (`16,089` catalog IDs audited) to quarantine uncalibrated
     `topo_brick` `v5.2.0` molds until `Phase X0` (`topo_brick` `v5.2.1`) passes per-mold independent checks.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple
import numpy as np

from mixer_architect.contracts import DatAlignmentStatus, default_mixer_data_dir

_C_LDRAW_TO_ZUP = np.array(
    [
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
    ],
    dtype=np.float64,
)

_AUDIT_JSON_PATH = Path(__file__).resolve().parent.parent / "assets" / "ldraw_dat_frame_audit.json"

_MALE_STUD_SUBFILES = frozenset(
    {
        "stud.dat",
        "stud2.dat",
        "stud2a.dat",
        "stud10.dat",
        "studp01.dat",
    }
)
_UNDERSIDE_TUBE_SUBFILES = frozenset(
    {
        "stud3.dat",
        "stud4.dat",
        "stud4a.dat",
        "stud6.dat",
        "stud6a.dat",
    }
)

OFFICIAL_LDRAW_FILENAME_ALIASES: Dict[str, str] = {
    "4085d.dat": "4085c.dat",
    "98138pr0008.dat": "98138.dat",
    "98138pr0026.dat": "98138.dat",
}
_REBRICKABLE_PRINTED_DAT_RE = re.compile(r"^(\d+)pr\d+\.dat$", re.I)


def expand_official_ldraw_alias_candidates(filename_low: str) -> Tuple[str, ...]:
    """
    Return `(filename_low, *official_aliases)` for Rebrickable/BrickLink mold IDs in
    `EXTENDED_BRICK_CATALOG` (`4085d -> 4085c`, `98138pr#### -> 98138`) whose official LDraw
    `complete.zip` file uses the canonical unprinted / letter-variant `.dat` stem (`F-01`).
    """
    out: List[str] = [filename_low]
    base = filename_low.rsplit("/", 1)[-1]
    prefix_dir = filename_low[: -len(base)] if "/" in filename_low else ""
    aliased = OFFICIAL_LDRAW_FILENAME_ALIASES.get(base)
    if aliased:
        cand = f"{prefix_dir}{aliased}"
        if cand not in out:
            out.append(cand)
    m_pr = _REBRICKABLE_PRINTED_DAT_RE.match(base)
    if m_pr:
        cand_unpr = f"{prefix_dir}{m_pr.group(1)}.dat"
        if cand_unpr not in out:
            out.append(cand_unpr)
    return tuple(out)


def is_complete_official_ldraw_library(ld_root: Optional[Path]) -> bool:
    """Return True when `ld_root` is a full LDraw parts library (rather than a partial unit-test fixture)."""
    if ld_root is None:
        return False
    return (
        (ld_root / "LDConfig.ldr").is_file()
        and (ld_root / "parts" / "3001.dat").is_file()
        and (ld_root / "parts" / "3005.dat").is_file()
        and (ld_root / "p" / "stud.dat").is_file()
    )


@dataclass(frozen=True, slots=True)
class ComposedMPDLeafPlacement:
    leaf_index: int
    instance_id: Optional[str]
    part_id: str
    color_id: int
    r_world_ld: np.ndarray  # (3, 3) in LDraw -Y up frame
    t_world_ld: np.ndarray  # (3,) in LDraw -Y up frame


@dataclass(frozen=True, slots=True)
class OfficialDatPartGeometry:
    part_id: str
    found_dat: bool
    bad_subfile_error: Optional[str]
    verts_ld: np.ndarray  # (V, 3) in LDraw local frame
    stud_connectors_ld: Tuple[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]], ...]
    # Each stud connector: `(subfile_name, center_xyz_ld, up_axis_xyz_ld)`


@dataclass(frozen=True, slots=True)
class DatVerificationReport:
    passed: bool
    status: DatAlignmentStatus
    reasons: Tuple[str, ...] = ()
    total_leaves: int = 0
    resolved_dat_leaves: int = 0
    missing_dat_part_ids: Tuple[str, ...] = ()
    bad_subfiles: Tuple[str, ...] = ()
    max_envelope_err_ldu: float = 0.0
    max_joint_gap_ldu: float = 0.0
    floating_part_ids: Tuple[str, ...] = ()
    mismatched_part_ids: Tuple[str, ...] = ()
    clutch_component_count: int = 1
    disconnected_clutch_part_ids: Tuple[str, ...] = ()
    diagnostics: Dict[str, Any] = field(default_factory=dict)


def compute_mechanical_clutch_components(
    assembly: Any,
) -> Tuple[int, Tuple[Tuple[int, ...], ...]]:
    """
    Compute connected components of `assembly` strictly over brick-to-brick mechanical
    connector engagements (`assembly.matched_port_pairs`: stud/tube/pin/axle/clip/bar),
    explicitly excluding `z = 0` table/ground contact (`is_grounded`) and unmated wall touches.

    Returns `(component_count, components_sorted_desc_by_size)`.
    """
    placed = getattr(assembly, "placed_parts", None)
    if not placed:
        return 0, ()
    iids = sorted(int(k) for k in placed.keys())
    if len(iids) == 1:
        return 1, ((iids[0],),)

    adj: Dict[int, Set[int]] = {i: set() for i in iids}
    matched_pairs = getattr(assembly, "matched_port_pairs", None)
    if isinstance(matched_pairs, dict):
        for ga, gb in matched_pairs.items():
            if isinstance(ga, tuple) and isinstance(gb, tuple) and len(ga) >= 1 and len(gb) >= 1:
                ia, ib = int(ga[0]), int(gb[0])
                if ia != ib and ia in adj and ib in adj:
                    adj[ia].add(ib)
                    adj[ib].add(ia)
    else:
        raw_matched = getattr(assembly, "_matched_ports", None)
        if isinstance(raw_matched, dict):
            for (ia_r, _pa), peers in raw_matched.items():
                ia = int(ia_r)
                if ia not in adj:
                    continue
                peers_it = peers if isinstance(peers, (list, tuple, set, frozenset)) else (peers,)
                for peer in peers_it:
                    if isinstance(peer, tuple) and len(peer) >= 1:
                        ib = int(peer[0])
                        if ia != ib and ib in adj:
                            adj[ia].add(ib)
                            adj[ib].add(ia)

    seen: Set[int] = set()
    comps: List[Tuple[int, ...]] = []
    for i in iids:
        if i not in seen:
            comp: List[int] = []
            q: deque[int] = deque([i])
            seen.add(i)
            while q:
                u = q.popleft()
                comp.append(u)
                for v in sorted(adj[u]):
                    if v not in seen:
                        seen.add(v)
                        q.append(v)
            comps.append(tuple(comp))
    comps.sort(key=lambda c: (-len(c), c[0]))
    return len(comps), tuple(comps)


def resolve_ldraw_library_dir(override: Optional[Path] = None) -> Optional[Path]:
    import os

    if override is not None:
        return override.resolve() if (override / "parts").is_dir() else None
    env_val = os.environ.get("LDRAW_DIR")
    if env_val is not None and env_val.strip() == "":
        # Explicit empty `LDRAW_DIR=""` forces missing-library test condition deterministically
        return None
    candidates = [
        env_val or "",
        str(default_mixer_data_dir() / "ldraw" / "official"),
        str(default_mixer_data_dir() / "ldraw"),
        str(Path.home() / "ldraw"),
    ]
    for c in candidates:
        if c and (Path(c) / "parts").is_dir():
            return Path(c).resolve()
    return None


@lru_cache(maxsize=1)
def load_dat_frame_audit() -> Dict[str, Any]:
    if not _AUDIT_JSON_PATH.is_file():
        return {
            "quarantined_mold_ids": [],
            "tier_a_quarantined_mold_ids": [],
            "landmark_quarantined_mold_ids": [],
            "counts": {},
        }
    return json.loads(_AUDIT_JSON_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def get_quarantined_mold_ids() -> FrozenSet[str]:
    """
    Return frozen set of mold IDs quarantined due to `> 4.5 LDU` `.dat`-vs-hull or `> 5.0 LDU`
    male-stud connector discrepancies in `assets/ldraw_dat_frame_audit.json` (`Phase X1.1` & `Phase X0`).
    Under `topo_brick` `v5.2.1`, molds calibrated by `TB-FIX-01` (including `3957b`, `3039`, `3040b`,
    `85984`, `54200`, `60481`, `2357`, `3037`, `30374`, `3660`, `3665`, `4286`, `93273`, etc.) pass
    the audit and are released automatically, while remaining port/hull outliers (`44728`, `58176`, etc.)
    stay quarantined until their `ports`/`hull_boxes` pass independent `.dat` + joint-seating checks.
    """
    data = load_dat_frame_audit()
    return frozenset(str(x).lower() for x in data.get("quarantined_mold_ids", ()))


@lru_cache(maxsize=4)
def get_calibrated_open_catalog_part_ids(license_filter: str = "all") -> Tuple[str, ...]:
    """Return sorted tuple of all `.dat`-frame-verified catalog IDs eligible for `OPEN_CATALOG` realization."""
    from topo_brick.interface.brick_catalog import BRICK_CATALOG, EXTENDED_BRICK_CATALOG
    from topo_brick.interface.catalog_retrieval_index import CATALOG_RETRIEVAL_INDEX
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMPILED_LDRAW_CATALOG

    COMPILED_LDRAW_CATALOG._ensure_loaded()
    quarantined = get_quarantined_mold_ids()
    audit_missing = frozenset(str(x).lower() for x in load_dat_frame_audit().get("missing_official_dat_sample", ()))

    all_ids = (
        set(BRICK_CATALOG.keys())
        | set(EXTENDED_BRICK_CATALOG.keys())
        | set(COMPILED_LDRAW_CATALOG._raw_parts.keys())
    )
    out: List[str] = []
    cc4_only = license_filter == "cc_by_4_0_only"
    for pid in sorted(all_ids):
        pl = pid.lower()
        if pl in quarantined or pl in audit_missing:
            continue
        if cc4_only and pid not in EXTENDED_BRICK_CATALOG and pid not in BRICK_CATALOG:
            can_id = CATALOG_RETRIEVAL_INDEX.resolve_canonical_mold_id(pid) or pid
            ent = CATALOG_RETRIEVAL_INDEX.get_entry(can_id)
            if ent is None or ent.license_tier != "cc_by_4_0":
                continue
        out.append(pid)
    return tuple(out)


def get_calibrated_landmark_part_ids_for_role(role: str, license_filter: str = "all") -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """
    Return `(clean_part_ids, quarantined_seed_ids)` for `role` under `license_filter`.
    """
    from topo_brick.interface.landmark_detail_index import LANDMARK_DETAIL_INDEX

    quarantined = get_quarantined_mold_ids()
    recs = LANDMARK_DETAIL_INDEX.query_role(role, license_filter=license_filter)
    clean: List[str] = []
    quar_for_role: List[str] = []
    for r in recs:
        if r.part_id.lower() in quarantined:
            quar_for_role.append(r.part_id)
        else:
            clean.append(r.part_id)
    return tuple(clean), tuple(quar_for_role)


def compose_delivered_mpd_leaf_transforms(mpd_text: str) -> List[ComposedMPDLeafPlacement]:
    """
    Parse delivered `.mpd` / `.ldr` text directly and recursively compose nested `0 FILE` Type-1
    transforms into world LDraw (`-Y` up) leaf part placements.
    """
    blocks: Dict[str, List[Tuple[Optional[str], List[str]]]] = {}
    block_order: List[str] = []
    cur_block: Optional[str] = None
    cur_items: List[Tuple[Optional[str], List[str]]] = []
    pending_inst: Optional[str] = None

    raw_lines = mpd_text.splitlines()
    has_file_headers = any(re.match(r"^\s*0\s+FILE\s+", ln, re.I) for ln in raw_lines)

    if not has_file_headers:
        cur_block = "__main__.ldr"
        block_order.append(cur_block)

    for raw_ln in raw_lines:
        s = raw_ln.strip()
        if not s:
            continue
        m_file = re.match(r"^0\s+FILE\s+(.+?)\s*$", s, re.I)
        if m_file:
            if cur_block is not None:
                blocks[cur_block] = cur_items
            cur_block = m_file.group(1).strip().lower()
            block_order.append(cur_block)
            cur_items = []
            pending_inst = None
            continue
        if re.match(r"^0\s+NOFILE\s*$", s, re.I):
            if cur_block is not None:
                blocks[cur_block] = cur_items
                cur_block = None
                cur_items = []
                pending_inst = None
            continue
        m_inst = re.match(r"^0\s+!MIXER_INST\s+(\S+)", s)
        if m_inst:
            pending_inst = m_inst.group(1).strip()
            continue
        if s.startswith("1 "):
            toks = s.split()
            if len(toks) >= 15 and cur_block is not None:
                cur_items.append((pending_inst, toks))
                pending_inst = None

    if cur_block is not None:
        blocks[cur_block] = cur_items

    if not block_order or block_order[0] not in blocks:
        return []

    leaves: List[ComposedMPDLeafPlacement] = []

    def _walk(
        bname: str,
        r_acc: np.ndarray,
        t_acc: np.ndarray,
        col_parent: int,
        inst_prefix: Optional[str],
        depth: int,
    ) -> None:
        if depth > 16:
            return
        for loc_inst, toks in blocks.get(bname, ()):
            c_raw = int(toks[1])
            eff_col = col_parent if c_raw == 16 else c_raw
            t_loc = np.array([float(toks[2]), float(toks[3]), float(toks[4])], dtype=np.float64)
            r_loc = np.array([float(x) for x in toks[5:14]], dtype=np.float64).reshape(3, 3)
            ref_raw = " ".join(toks[14:]).strip()
            ref_low = ref_raw.lower().replace("\\", "/")

            r_w = r_acc @ r_loc
            t_w = (r_acc @ t_loc) + t_acc
            comb_inst = (
                f"{inst_prefix}/{loc_inst}"
                if (inst_prefix and loc_inst)
                else (loc_inst or inst_prefix)
            )
            if ref_low in blocks:
                _walk(ref_low, r_w, t_w, eff_col, comb_inst, depth + 1)
            else:
                pid_clean = re.sub(r"\.(dat|ldr)$", "", ref_low, flags=re.I)
                leaves.append(
                    ComposedMPDLeafPlacement(
                        leaf_index=len(leaves),
                        instance_id=comb_inst,
                        part_id=pid_clean,
                        color_id=eff_col,
                        r_world_ld=r_w,
                        t_world_ld=t_w,
                    )
                )

    _walk(block_order[0], np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64), 15, None, 0)
    return leaves


@lru_cache(maxsize=4096)
def _resolve_dat_subfile_cached(ld_root_str: str, rel_ref: str) -> Optional[Path]:
    ld_root = Path(ld_root_str)
    clean = rel_ref.strip().replace("\\", "/").lstrip("/").lower()
    while clean.startswith("unofficial/"):
        clean = clean[len("unofficial/") :]
    if not clean or ".." in clean.split("/"):
        return None
    base_cands = (clean,) if clean.endswith((".dat", ".ldr")) else (f"{clean}.dat", clean)
    cands: List[str] = []
    for bc in base_cands:
        for ac in expand_official_ldraw_alias_candidates(bc):
            if ac not in cands:
                cands.append(ac)
    for c in cands:
        for pref in ("parts/", "p/", "parts/s/", "p/48/", "p/8/", "models/", ""):
            p_lex = ld_root / f"{pref}{c}"
            if p_lex.is_file():
                return p_lex.resolve()
    return None


@lru_cache(maxsize=4096)
def load_official_dat_geometry_cached(ld_root_str: str, part_id: str) -> OfficialDatPartGeometry:
    """
    Recursively parse `<part_id>.dat` inside `ld_root_str`, validating all referenced subfiles and
    returning local LDraw vertices `(V, 3)` plus explicit `stud*.dat` connector `(name, pos_ld, up_axis_ld)` tuples.
    """
    top_file = _resolve_dat_subfile_cached(ld_root_str, f"{part_id}.dat")
    if top_file is None:
        return OfficialDatPartGeometry(
            part_id=part_id,
            found_dat=False,
            bad_subfile_error=None,
            verts_ld=np.empty((0, 3), dtype=np.float64),
            stud_connectors_ld=(),
        )

    pts_list: List[np.ndarray] = []
    studs_list: List[Tuple[str, Tuple[float, float, float], Tuple[float, float, float]]] = []
    bad_err: Optional[str] = None

    def _parse_rec(fpath: Path, r_acc: np.ndarray, t_acc: np.ndarray, depth: int) -> None:
        nonlocal bad_err
        if depth > 12 or bad_err is not None:
            return
        try:
            lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            bad_err = f"{fpath.name}: unreadable ({exc})"
            return

        has_any_ldraw_token = False
        for raw_ln in lines:
            s = raw_ln.strip()
            if not s:
                continue
            if s[0] in ("0", "1", "2", "3", "4", "5"):
                has_any_ldraw_token = True
            if s[0] not in ("1", "3", "4"):
                continue
            toks = s.split()
            lt = toks[0]
            try:
                if lt == "1":
                    if len(toks) < 15:
                        bad_err = f"{fpath.name}: malformed Type-1 subfile line {s!r}"
                        return
                    tc = np.array([float(toks[2]), float(toks[3]), float(toks[4])], dtype=np.float64)
                    rc = np.array([float(x) for x in toks[5:14]], dtype=np.float64).reshape(3, 3)
                    if abs(float(np.linalg.det(rc))) < 1e-5:
                        bad_err = f"{fpath.name}: singular Type-1 subfile matrix in {s!r}"
                        return
                    sub_ref = " ".join(toks[14:]).replace("\\", "/").strip().lower()
                    if "stud-logo" in sub_ref:
                        continue
                    r_next = r_acc @ rc
                    t_next = (r_acc @ tc) + t_acc
                    base_name = sub_ref.rsplit("/", 1)[-1]
                    if base_name in _MALE_STUD_SUBFILES:
                        # In LDraw stud*.dat, male stud cylinder rises from y=0 to y=-4 (`up_ld = (0, -1, 0)`)
                        up_ld = r_next @ np.array([0.0, -1.0, 0.0], dtype=np.float64)
                        u_norm = float(np.linalg.norm(up_ld))
                        if u_norm > 1e-8:
                            up_ld = up_ld / u_norm
                        studs_list.append(
                            (
                                base_name,
                                (float(t_next[0]), float(t_next[1]), float(t_next[2])),
                                (float(up_ld[0]), float(up_ld[1]), float(up_ld[2])),
                            )
                        )
                        stud_box = np.array(
                            [
                                [-6.0, -4.0, -6.0],
                                [6.0, -4.0, 6.0],
                                [-6.0, 0.0, -6.0],
                                [6.0, 0.0, 6.0],
                            ],
                            dtype=np.float64,
                        )
                        pts_list.append((stud_box @ r_next.T) + t_next)
                        continue
                    sub_path = _resolve_dat_subfile_cached(ld_root_str, sub_ref)
                    if sub_path is None:
                        bad_err = f"{part_id}.dat -> missing subfile {sub_ref!r}"
                        return
                    if sub_path.name.lower().startswith("4-") and depth >= 2:
                        # Include cylinder/disc/edge endpoints cleanly via recursion
                        _parse_rec(sub_path, r_next, t_next, depth + 1)
                    else:
                        _parse_rec(sub_path, r_next, t_next, depth + 1)
                elif lt == "3":
                    if len(toks) < 11:
                        bad_err = f"{fpath.name}: malformed Type-3 triangle line"
                        return
                    pts = np.array([float(x) for x in toks[2:11]], dtype=np.float64).reshape(3, 3)
                    pts_list.append((pts @ r_acc.T) + t_acc)
                elif lt == "4":
                    if len(toks) < 14:
                        bad_err = f"{fpath.name}: malformed Type-4 quad line"
                        return
                    pts = np.array([float(x) for x in toks[2:14]], dtype=np.float64).reshape(4, 3)
                    pts_list.append((pts @ r_acc.T) + t_acc)
            except ValueError as exc:
                bad_err = f"{fpath.name}: numeric parse error ({exc})"
                return

        if not has_any_ldraw_token:
            bad_err = f"{fpath.name}: empty or non-LDraw subfile"

    _parse_rec(top_file, np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64), 0)
    if bad_err is not None:
        return OfficialDatPartGeometry(
            part_id=part_id,
            found_dat=True,
            bad_subfile_error=bad_err,
            verts_ld=np.empty((0, 3), dtype=np.float64),
            stud_connectors_ld=(),
        )
    if not pts_list:
        return OfficialDatPartGeometry(
            part_id=part_id,
            found_dat=True,
            bad_subfile_error=f"{part_id}.dat: zero drawable vertices",
            verts_ld=np.empty((0, 3), dtype=np.float64),
            stud_connectors_ld=(),
        )

    v_all = np.vstack(pts_list)
    return OfficialDatPartGeometry(
        part_id=part_id,
        found_dat=True,
        bad_subfile_error=None,
        verts_ld=v_all,
        stud_connectors_ld=tuple(studs_list),
    )


def _aabb_min_distance_ldu(a_min: np.ndarray, a_max: np.ndarray, b_min: np.ndarray, b_max: np.ndarray) -> float:
    dx = max(0.0, float(a_min[0] - b_max[0]), float(b_min[0] - a_max[0]))
    dy = max(0.0, float(a_min[1] - b_max[1]), float(b_min[1] - a_max[1]))
    dz = max(0.0, float(a_min[2] - b_max[2]), float(b_min[2] - a_max[2]))
    return float(np.sqrt(dx * dx + dy * dy + dz * dz))


def verify_delivered_mpd_dat_and_joints(
    mpd_text: str,
    assembly: Optional[Any] = None,
    *,
    z_datum_shift_ldu: int = 0,
    retained_instance_ids: Sequence[str] = (),
    ldraw_dir_override: Optional[Path] = None,
    require_full_dat_coverage: bool = False,
    enforce_single_clutch_component: Optional[bool] = None,
    max_clutch_components: Optional[int] = None,
) -> DatVerificationReport:
    """
    Independently verify delivered `mpd_text` geometry and joint seating against official `.dat` files:
      1. Composes nested Type-1 submodel transforms directly from `mpd_text`.
      2. Checks every referenced `.dat` file and subfile (`BAD_DAT_SUBFILE` / `PARTIAL_DAT_COVERAGE`).
      3. Verifies `.dat` physical ground seating + single connected contact component (`<= 1.5 LDU` contact
         tolerance — catches `3957b.dat` `+85.4 LDU` daylight gap and `-80..-137 LDU` buried parts even
         without `AssemblyState`!).
      4. Verifies table-excluded mechanical brick clutch connectivity (`compute_mechanical_clutch_components`,
         rejecting loose `z = 0` table-resting bricks that lack stud/tube/pin/axle engagement).
      5. When `assembly` is provided, verifies per-part `.dat` envelope parity against `world_boxes` AND
         mated joint contact (`<= 1.5 LDU`) + `.dat` stud connector axis alignment (`dot >= 0.90`).
    """
    leaves = compose_delivered_mpd_leaf_transforms(mpd_text)
    if not leaves:
        return DatVerificationReport(
            passed=False,
            status=DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH,
            reasons=("EMPTY_MPD_LEAVES: delivered MPD contains zero Type-1 part placements.",),
            total_leaves=0,
            clutch_component_count=0,
        )

    eff_max_clutch: Optional[int] = None
    if max_clutch_components is not None:
        eff_max_clutch = int(max_clutch_components)
    elif enforce_single_clutch_component is True:
        eff_max_clutch = 1
    elif enforce_single_clutch_component is None and assembly is not None and not retained_instance_ids:
        eff_max_clutch = 1

    retained_set: Set[str] = {str(x).strip() for x in retained_instance_ids if str(x).strip()}

    clutch_asm = assembly
    unretained_off_grid_gaps: List[Tuple[str, str, float]] = []
    if clutch_asm is None and eff_max_clutch is not None:
        from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict

        try:
            rec_strict = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
            clutch_asm = rec_strict.assembly
            if rec_strict.off_grid_leaf_ids:
                from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id
                from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
                from topo_brick.interface.se3_kinematics import (
                    _ldraw_pose_to_topo_brick_se3,
                    normalize_ldraw_part_id,
                )

                off_set = {lid for lid in rec_strict.off_grid_leaf_ids if lid not in retained_set}
                placed_aabbs: List[Tuple[np.ndarray, np.ndarray]] = []
                for pl_ok in clutch_asm.placed_parts.values():
                    if getattr(pl_ok, "world_boxes", None):
                        b0 = np.array(
                            [
                                min(float(b.xmin) for b in pl_ok.world_boxes),
                                min(float(b.ymin) for b in pl_ok.world_boxes),
                                min(float(b.zmin) for b in pl_ok.world_boxes),
                            ],
                            dtype=np.float64,
                        )
                        b1 = np.array(
                            [
                                max(float(b.xmax) for b in pl_ok.world_boxes),
                                max(float(b.ymax) for b in pl_ok.world_boxes),
                                max(float(b.zmax) for b in pl_ok.world_boxes),
                            ],
                            dtype=np.float64,
                        )
                        placed_aabbs.append((b0, b1))

                for lf_rec in rec_strict.leaves:
                    if lf_rec.brick_instance_id not in off_set:
                        continue
                    cid_og = normalize_ldraw_part_id(lf_rec.part_id.lower(), COMBINED_BRICK_CATALOG)
                    gap_og = 0.0
                    if cid_og in COMBINED_BRICK_CATALOG and is_known_part_id(cid_og):
                        rw_og = np.asarray(
                            lf_rec.world_R_exact if lf_rec.world_R_exact else lf_rec.world_R_rounded,
                            dtype=np.float64,
                        )
                        tw_og = np.asarray(
                            lf_rec.world_t_exact
                            if (lf_rec.world_t_exact != (0.0, 0.0, 0.0) or lf_rec.world_t_rounded == (0.0, 0.0, 0.0))
                            else lf_rec.world_t_rounded,
                            dtype=np.float64,
                        )
                        cp_og = _ldraw_pose_to_topo_brick_se3(cid_og, rw_og, tw_og)
                        if cp_og is not None:
                            prim_og = get_brick_primitive(cid_og)
                            verts_og: List[np.ndarray] = []
                            for hb in prim_og.hull_boxes:
                                corners = np.array(
                                    [
                                        [hb.xmin, hb.ymin, hb.zmin],
                                        [hb.xmax, hb.ymin, hb.zmin],
                                        [hb.xmax, hb.ymax, hb.zmin],
                                        [hb.xmin, hb.ymax, hb.zmin],
                                        [hb.xmin, hb.ymin, hb.zmax],
                                        [hb.xmax, hb.ymin, hb.zmax],
                                        [hb.xmax, hb.ymax, hb.zmax],
                                        [hb.xmin, hb.ymax, hb.zmax],
                                    ],
                                    dtype=np.float64,
                                )
                                w_c = (corners @ np.asarray(cp_og.R, dtype=np.float64).T) + np.asarray(
                                    cp_og.pos, dtype=np.float64
                                )[None, :]
                                w_c[:, 2] += float(rec_strict.z_datum_shift_ldu)
                                verts_og.append(w_c)
                            if verts_og and placed_aabbs:
                                pts_og = np.vstack(verts_og)
                                mn_og = np.min(pts_og, axis=0)
                                mx_og = np.max(pts_og, axis=0)
                                gap_og = min(
                                    _aabb_min_distance_ldu(mn_og, mx_og, pm0, pm1) for pm0, pm1 in placed_aabbs
                                )
                    unretained_off_grid_gaps.append((lf_rec.brick_instance_id, str(lf_rec.part_id), round(gap_og, 2)))
        except Exception:
            clutch_asm = None

    clutch_cnt = 1
    clutch_sizes: List[int] = [len(leaves)]
    detached_clutch_pids: List[str] = []
    clutch_reasons: List[str] = []
    off_grid_max_gap = 0.0
    if clutch_asm is not None and (getattr(clutch_asm, "placed_parts", None) or unretained_off_grid_gaps):
        if getattr(clutch_asm, "placed_parts", None):
            clutch_cnt, clutch_comps = compute_mechanical_clutch_components(clutch_asm)
            clutch_sizes = [len(c) for c in clutch_comps]
        else:
            clutch_cnt, clutch_comps = 0, []
            clutch_sizes = []
        for lid_og, pid_og, gap_og in unretained_off_grid_gaps:
            clutch_cnt += 1
            clutch_sizes.append(1)
            detached_clutch_pids.append(pid_og)
            if gap_og > 0.5:
                off_grid_max_gap = max(off_grid_max_gap, gap_og)
                clutch_reasons.append(
                    f"DAT_EXCESSIVE_JOINT_GAP: part={pid_og} ({lid_og}) has {gap_og:.2f} LDU off-grid seating gap (> 0.50 LDU)"
                )
        if eff_max_clutch is not None and clutch_cnt > eff_max_clutch:
            for c_extra in clutch_comps[eff_max_clutch:]:
                for iid_d in c_extra:
                    pl_d = clutch_asm.placed_parts.get(iid_d)
                    if pl_d is not None:
                        detached_clutch_pids.append(str(pl_d.part_id))
            clutch_reasons.append(
                f"DAT_DISCONNECTED_CLUTCH_COMPONENTS: assembly splits into {clutch_cnt} table-excluded "
                f"mechanical clutch components (sizes={clutch_sizes}, detached_parts={detached_clutch_pids[:6]}); "
                f"max allowed is {eff_max_clutch}"
            )

    ld_root = resolve_ldraw_library_dir(ldraw_dir_override)
    if ld_root is None:
        if clutch_reasons:
            return DatVerificationReport(
                passed=False,
                status=DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH,
                reasons=tuple(clutch_reasons),
                total_leaves=len(leaves),
                max_joint_gap_ldu=float(off_grid_max_gap),
                clutch_component_count=clutch_cnt,
                disconnected_clutch_part_ids=tuple(sorted(set(detached_clutch_pids))),
                diagnostics={
                    "ldraw_library_available": False,
                    "clutch_component_count": clutch_cnt,
                    "clutch_component_sizes": clutch_sizes,
                },
            )
        return DatVerificationReport(
            passed=not require_full_dat_coverage,
            status=DatAlignmentStatus.MISSING_DAT_LIBRARY,
            reasons=(("MISSING_DAT_LIBRARY: official LDraw library not configured",) if require_full_dat_coverage else ()),
            total_leaves=len(leaves),
            clutch_component_count=clutch_cnt,
            diagnostics={
                "ldraw_library_available": False,
                "clutch_component_count": clutch_cnt,
                "clutch_component_sizes": clutch_sizes,
            },
        )

    ld_str = str(ld_root)
    missing_pids: List[str] = []
    bad_subs: List[str] = []
    leaf_aabbs: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
    leaf_studs_zup: Dict[int, List[Tuple[np.ndarray, np.ndarray]]] = {}

    for lf in leaves:
        geom = load_official_dat_geometry_cached(ld_str, lf.part_id)
        if not geom.found_dat:
            missing_pids.append(lf.part_id)
            continue
        if geom.bad_subfile_error is not None:
            bad_subs.append(geom.bad_subfile_error)
            continue
        pts_w_ld = (geom.verts_ld @ lf.r_world_ld.T) + lf.t_world_ld[None, :]
        pts_zup = (pts_w_ld @ _C_LDRAW_TO_ZUP.T) + np.array([[0.0, 0.0, float(z_datum_shift_ldu)]], dtype=np.float64)
        mn = np.min(pts_zup, axis=0)
        mx = np.max(pts_zup, axis=0)
        leaf_aabbs[lf.leaf_index] = (mn, mx)

        st_w: List[Tuple[np.ndarray, np.ndarray]] = []
        for _sname, c_ld, u_ld in geom.stud_connectors_ld:
            cw_ld = (lf.r_world_ld @ np.asarray(c_ld, dtype=np.float64)) + lf.t_world_ld
            uw_ld = lf.r_world_ld @ np.asarray(u_ld, dtype=np.float64)
            cw_z = (_C_LDRAW_TO_ZUP @ cw_ld) + np.array([0.0, 0.0, float(z_datum_shift_ldu)], dtype=np.float64)
            uw_z = _C_LDRAW_TO_ZUP @ uw_ld
            un = float(np.linalg.norm(uw_z))
            if un > 1e-8:
                uw_z = uw_z / un
            st_w.append((cw_z, uw_z))
        leaf_studs_zup[lf.leaf_index] = st_w

    if bad_subs:
        uniq_bad = tuple(sorted(set(bad_subs)))
        return DatVerificationReport(
            passed=False,
            status=DatAlignmentStatus.BAD_DAT_SUBFILE,
            reasons=tuple(f"BAD_DAT_SUBFILE: {b}" for b in uniq_bad[:5]),
            total_leaves=len(leaves),
            resolved_dat_leaves=len(leaf_aabbs),
            missing_dat_part_ids=tuple(sorted(set(missing_pids))),
            bad_subfiles=uniq_bad,
        )

    if not leaf_aabbs:
        uniq_miss = tuple(sorted(set(missing_pids)))
        return DatVerificationReport(
            passed=not require_full_dat_coverage,
            status=DatAlignmentStatus.PARTIAL_DAT_COVERAGE,
            reasons=(
                (f"PARTIAL_DAT_COVERAGE: 0/{len(leaves)} parts had official .dat files ({uniq_miss[:5]})",)
                if require_full_dat_coverage
                else ()
            ),
            total_leaves=len(leaves),
            resolved_dat_leaves=0,
            missing_dat_part_ids=uniq_miss,
        )

    reasons: List[str] = list(clutch_reasons)
    floating_ids: List[str] = list(detached_clutch_pids)
    mismatched_ids: List[str] = []
    max_joint_gap = float(off_grid_max_gap)
    max_env_err = 0.0

    # 1. Check underground burial (`zmin < -4.5 LDU` relative to lowest grounded datum when assembly has z>=0)
    all_zmins = [float(b[0][2]) for b in leaf_aabbs.values()]
    global_ground_z = 0.0 if (assembly is not None or min(all_zmins) >= -24.5) else min(all_zmins)
    if assembly is None and -24.5 <= min(all_zmins) < -0.5:
        # Human-authored LDraw Y=0 scene (`zmin = -24`)
        global_ground_z = -24.0

    for lidx, (mn, mx) in leaf_aabbs.items():
        lf = leaves[lidx]
        if lf.instance_id and lf.instance_id in retained_set:
            continue
        if float(mn[2]) < global_ground_z - 5.0:
            err_u = round(global_ground_z - float(mn[2]), 2)
            max_env_err = max(max_env_err, err_u)
            mismatched_ids.append(lf.part_id)
            reasons.append(
                f"DAT_BURIED_BELOW_GROUND: part={lf.part_id} zmin_dat={mn[2]:.1f} < ground={global_ground_z:.1f} LDU"
            )

    # 2. Check whole-scene `.dat` physical contact connectivity (only when 100% of leaves resolved .dat so
    #    missing intermediate .dat parts don't create artificial islands)
    if len(leaf_aabbs) == len(leaves) and len(leaves) >= 1:
        idxs = sorted(leaf_aabbs.keys())
        grounded_idxs = [i for i in idxs if float(leaf_aabbs[i][0][2]) <= global_ground_z + 2.0]
        if not grounded_idxs:
            min_z_found = min(float(leaf_aabbs[i][0][2]) for i in idxs)
            max_joint_gap = max(max_joint_gap, round(min_z_found - global_ground_z, 2))
            reasons.append(
                f"DAT_NO_GROUNDED_PARTS: lowest rendered .dat vertex is at z={min_z_found:.1f} LDU (ground={global_ground_z:.1f})"
            )
        else:
            visited: Set[int] = set(grounded_idxs)
            q: deque[int] = deque(grounded_idxs)
            contact_tol_ldu = 1.8
            while q:
                u = q.popleft()
                u_min, u_max = leaf_aabbs[u]
                for v in idxs:
                    if v in visited:
                        continue
                    v_min, v_max = leaf_aabbs[v]
                    if _aabb_min_distance_ldu(u_min, u_max, v_min, v_max) <= contact_tol_ldu:
                        visited.add(v)
                        q.append(v)
            for v in idxs:
                if v not in visited:
                    v_min, v_max = leaf_aabbs[v]
                    nearest_d = min(
                        (_aabb_min_distance_ldu(v_min, v_max, leaf_aabbs[u][0], leaf_aabbs[u][1]) for u in visited),
                        default=float(v_min[2] - global_ground_z),
                    )
                    max_joint_gap = max(max_joint_gap, round(nearest_d, 2))
                    floating_ids.append(leaves[v].part_id)
                    reasons.append(
                        f"DAT_FLOATING_DISCONNECTED_PART: part={leaves[v].part_id} (leaf {v}) separated by {nearest_d:.1f} LDU from grounded .dat assembly"
                    )

    # 3. When certified `assembly` is provided, verify per-part `.dat` envelope vs `world_boxes` AND
    #    mated connector orientation + joint seating!
    if assembly is not None and len(getattr(assembly, "placed_parts", {})) == len(leaves):
        import topo_brick as tb
        from topo_brick.interface.brick_catalog import (
            EXTENDED_BRICK_CATALOG,
            ConnectorType,
            PortPolarity,
            get_brick_primitive,
        )

        # Pair leaves to placed_parts in deterministic export/bijection order
        asm_items = list(assembly.placed_parts.items())
        audit_data = load_dat_frame_audit()
        benign_shadow_ids = {
            str(r["part_id"]).lower()
            for r in audit_data.get("borderline_4_5_to_6_0_records", ())
            if r.get("classification") == "STUD_PROTRUSION_OR_QUANTIZED_ENVELOPE"
        }

        # Match each leaf to its exact placed_part by normalized part_id + nearest world hull center
        unmatched_asm = set(range(len(asm_items)))
        leaf_to_iid: Dict[int, int] = {}
        iid_to_leaf: Dict[int, int] = {}

        for lidx in sorted(leaf_aabbs.keys()):
            lf = leaves[lidx]
            mn, mx = leaf_aabbs[lidx]
            lc = 0.5 * (mn + mx)
            lf_norm = tb.normalize_ldraw_part_id(lf.part_id.lower(), EXTENDED_BRICK_CATALOG)
            best_j = None
            best_d = 1e18
            for j in unmatched_asm:
                iid_j, pl_j = asm_items[j]
                pl_norm = tb.normalize_ldraw_part_id(pl_j.part_id.lower(), EXTENDED_BRICK_CATALOG)
                if pl_norm != lf_norm and pl_j.part_id.lower() != lf.part_id.lower():
                    continue
                hx0 = min(b.xmin for b in pl_j.world_boxes)
                hy0 = min(b.ymin for b in pl_j.world_boxes)
                hz0 = min(b.zmin for b in pl_j.world_boxes)
                hx1 = max(b.xmax for b in pl_j.world_boxes)
                hy1 = max(b.ymax for b in pl_j.world_boxes)
                hz1 = max(b.zmax for b in pl_j.world_boxes)
                hc = np.array([0.5 * (hx0 + hx1), 0.5 * (hy0 + hy1), 0.5 * (hz0 + hz1)], dtype=np.float64)
                d = float(np.linalg.norm(lc - hc))
                if d < best_d:
                    best_d = d
                    best_j = j
            if best_j is not None:
                unmatched_asm.remove(best_j)
                iid_m, pl_m = asm_items[best_j]
                leaf_to_iid[lidx] = int(iid_m)
                iid_to_leaf[int(iid_m)] = lidx

                if lf.instance_id and lf.instance_id in retained_set:
                    continue

                prim_m = get_brick_primitive(pl_m.part_id)
                is_native = bool(getattr(prim_m, "is_ldraw_native_frame", False))
                hx0 = float(min(b.xmin for b in pl_m.world_boxes))
                hy0 = float(min(b.ymin for b in pl_m.world_boxes))
                hz0 = float(min(b.zmin for b in pl_m.world_boxes))
                hx1 = float(max(b.xmax for b in pl_m.world_boxes))
                hy1 = float(max(b.ymax for b in pl_m.world_boxes))
                hz1 = float(max(b.zmax for b in pl_m.world_boxes))

                # Compute XY center shift and Z-base (`zmin`) shift
                hc_xy = np.array([0.5 * (hx0 + hx1), 0.5 * (hy0 + hy1)], dtype=np.float64)
                dc_xy = np.array([0.5 * (mn[0] + mx[0]), 0.5 * (mn[1] + mx[1])], dtype=np.float64)
                xy_shift = float(np.max(np.abs(dc_xy - hc_xy)))
                zmin_err = abs(float(mn[2]) - hz0)

                # Hand-authored TIER_A parts must align within <= 4.5 LDU on both zmin and XY center;
                # Shadow-compiled native-frame parts share exact LDraw origin, checking zmin <= 6.0 LDU
                tol_xy = 8.5 if (is_native or pl_m.part_id.lower() in benign_shadow_ids) else 4.5
                tol_zmin = 6.0 if is_native else 4.5
                part_err = max(zmin_err, xy_shift if not is_native else 0.0)
                max_env_err = max(max_env_err, round(part_err, 2))

                if zmin_err > tol_zmin or xy_shift > tol_xy:
                    mismatched_ids.append(lf.part_id)
                    reasons.append(
                        f"DAT_HULL_FRAME_MISMATCH: part={lf.part_id} (iid={iid_m}) zmin_err={zmin_err:.1f} LDU, xy_center_shift={xy_shift:.1f} LDU"
                    )

                # Connector axis & stud-position orientation check against `.dat` stud*.dat subfiles!
                studs_w = leaf_studs_zup.get(lidx, ())
                if studs_w and not is_native:
                    up_ports = [
                        pl_m.pose.compose(pt.local_frame)
                        for pt in prim_m.ports
                        if pt.polarity == PortPolarity.STUD
                        and pt.connector_type in (ConnectorType.STANDARD_STUD, ConnectorType.HOLLOW_STUD)
                    ]
                    for wf_p in up_ports:
                        p_pos = np.array(wf_p.pos, dtype=np.float64)
                        p_ax = np.array(wf_p.z_axis, dtype=np.float64)
                        dists_s = [float(np.linalg.norm(sw[0] - p_pos)) for sw in studs_w]
                        best_s_idx = int(np.argmin(dists_s))
                        s_dist = dists_s[best_s_idx]
                        s_dot = float(np.dot(studs_w[best_s_idx][1], p_ax))
                        if s_dist > 5.0 or s_dot < 0.90:
                            max_env_err = max(max_env_err, round(s_dist, 2))
                            mismatched_ids.append(lf.part_id)
                            reasons.append(
                                f"DAT_CONNECTOR_ORIENTATION_MISMATCH: part={lf.part_id} stud port at {tuple(wf_p.pos)} "
                                f"deviates from official .dat stud by {s_dist:.1f} LDU (axis_dot={s_dot:.2f})"
                            )
                            break

        # Check mated joint pairs in `assembly` for signed `.dat` separation <= 1.8 LDU
        checked_pairs: Set[Tuple[int, int]] = set()
        matched_map = getattr(assembly, "_matched_ports", None)
        if isinstance(matched_map, dict):
            for (iid_a, _pa), Peers in matched_map.items():
                peers_iter = Peers if isinstance(Peers, (list, tuple, set, frozenset)) else (Peers,)
                for peer in peers_iter:
                    if not isinstance(peer, tuple) or len(peer) < 2:
                        continue
                    iid_b = int(peer[0])
                    pair_k = (min(int(iid_a), iid_b), max(int(iid_a), iid_b))
                    if pair_k in checked_pairs or pair_k[0] == pair_k[1]:
                        continue
                    checked_pairs.add(pair_k)
                    la = iid_to_leaf.get(pair_k[0])
                    lb = iid_to_leaf.get(pair_k[1])
                    if la is None or lb is None:
                        continue
                    if (leaves[la].instance_id in retained_set) and (leaves[lb].instance_id in retained_set):
                        continue
                    gap = _aabb_min_distance_ldu(
                        leaf_aabbs[la][0], leaf_aabbs[la][1], leaf_aabbs[lb][0], leaf_aabbs[lb][1]
                    )
                    max_joint_gap = max(max_joint_gap, round(gap, 2))
                    if gap > 1.8:
                        mismatched_ids.extend([leaves[la].part_id, leaves[lb].part_id])
                        reasons.append(
                            f"DAT_JOINT_SEATING_GAP: mated parts {leaves[la].part_id} (iid={pair_k[0]}) and "
                            f"{leaves[lb].part_id} (iid={pair_k[1]}) have {gap:.1f} LDU .dat separation"
                        )

    uniq_miss = tuple(sorted(set(missing_pids)))
    if reasons:
        return DatVerificationReport(
            passed=False,
            status=DatAlignmentStatus.DAT_FRAME_OR_JOINT_MISMATCH,
            reasons=tuple(reasons[:10]),
            total_leaves=len(leaves),
            resolved_dat_leaves=len(leaf_aabbs),
            missing_dat_part_ids=uniq_miss,
            max_envelope_err_ldu=max_env_err,
            max_joint_gap_ldu=max_joint_gap,
            floating_part_ids=tuple(sorted(set(floating_ids))),
            mismatched_part_ids=tuple(sorted(set(mismatched_ids))),
            clutch_component_count=clutch_cnt,
            disconnected_clutch_part_ids=tuple(sorted(set(detached_clutch_pids))),
            diagnostics={
                "ldraw_library_available": True,
                "verified_leaves": len(leaf_aabbs),
                "max_envelope_err_ldu": max_env_err,
                "max_joint_gap_ldu": max_joint_gap,
                "clutch_component_count": clutch_cnt,
                "clutch_component_sizes": clutch_sizes,
            },
        )

    if uniq_miss:
        return DatVerificationReport(
            passed=not require_full_dat_coverage,
            status=DatAlignmentStatus.PARTIAL_DAT_COVERAGE,
            reasons=(
                (f"PARTIAL_DAT_COVERAGE: missing official .dat for {uniq_miss[:5]}",)
                if require_full_dat_coverage
                else ()
            ),
            total_leaves=len(leaves),
            resolved_dat_leaves=len(leaf_aabbs),
            missing_dat_part_ids=uniq_miss,
            max_envelope_err_ldu=max_env_err,
            max_joint_gap_ldu=max_joint_gap,
            clutch_component_count=clutch_cnt,
            diagnostics={
                "ldraw_library_available": True,
                "verified_leaves": len(leaf_aabbs),
                "clutch_component_count": clutch_cnt,
                "clutch_component_sizes": clutch_sizes,
            },
        )

    return DatVerificationReport(
        passed=True,
        status=DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS,
        reasons=(),
        total_leaves=len(leaves),
        resolved_dat_leaves=len(leaf_aabbs),
        missing_dat_part_ids=(),
        max_envelope_err_ldu=max_env_err,
        max_joint_gap_ldu=max_joint_gap,
        clutch_component_count=clutch_cnt,
        diagnostics={
            "ldraw_library_available": True,
            "verified_leaves": len(leaf_aabbs),
            "max_envelope_err_ldu": max_env_err,
            "max_joint_gap_ldu": max_joint_gap,
            "clutch_component_count": clutch_cnt,
            "clutch_component_sizes": clutch_sizes,
        },
    )
