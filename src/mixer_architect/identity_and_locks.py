"""
Persistent Scene Identity, Strict Supported LDraw `.mpd` Grammar Validation, Ancestor-Invariant
World-Pose Lock Verification, and Optimistic Concurrency Revision Compare-And-Swap (`UC5` / `FR-7` / `V1.1` / `V2.1`).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
import threading
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple
import numpy as np

from mixer_architect.contracts import MAX_EXPANDED_MPD_LEAVES, MAX_MPD_BYTES, MAX_MPD_RECURSION_DEPTH

EXPECT_SCENE_ABSENT: str = "__SCENE_ABSENT__"
ABSENT_SCENE_TOKENS: FrozenSet[str] = frozenset({EXPECT_SCENE_ABSENT, "EXPECT_SCENE_ABSENT"})


class MPDGrammarError(ValueError):
    """Raised when an LDraw `.mpd`/`.ldr` payload violates the supported certified grammar."""


@dataclass(frozen=True, slots=True)
class WorldLeafInstance:
    """Canonical world-space representation of one placed leaf brick in an `.mpd` scene."""

    brick_instance_id: str
    submodel_instance_path: Tuple[str, ...]
    definition_block: str
    part_id: str
    resolved_color_id: int
    world_R_rounded: Tuple[Tuple[float, float, float], ...]
    world_t_rounded: Tuple[float, float, float]
    world_R_exact: Tuple[Tuple[float, float, float], ...] = ()
    world_t_exact: Tuple[float, float, float] = (0.0, 0.0, 0.0)


def compute_scene_revision(mpd_text: str, sidecar_json: Optional[Dict[str, Any]] = None) -> str:
    h = hashlib.sha256()
    h.update(mpd_text.strip().encode("utf-8"))
    if sidecar_json is not None:
        h.update(b"\x00")
        h.update(json.dumps(sidecar_json, sort_keys=True).encode("utf-8"))
    return f"rev-{h.hexdigest()[:24]}"


def _canon_matrix(r_mat: np.ndarray) -> Tuple[Tuple[float, float, float], ...]:
    def _clean(val: float) -> float:
        r = round(float(val), 4)
        return 0.0 if abs(r) < 1e-6 else r

    return tuple(tuple(_clean(r_mat[i, j]) for j in range(3)) for i in range(3))


def _canon_vec(t_vec: np.ndarray) -> Tuple[float, float, float]:
    def _clean(val: float) -> float:
        r = round(float(val), 3)
        return 0.0 if abs(r) < 1e-5 else r

    return (_clean(t_vec[0]), _clean(t_vec[1]), _clean(t_vec[2]))


def _is_official_catalog_part_stem(stem: str) -> bool:
    try:
        from topo_brick.interface.brick_catalog import is_known_part_id

        return bool(is_known_part_id(stem.lower()))
    except Exception:
        return False


def parse_mpd_world_instances(
    mpd_text: str,
    default_parent_color: int = 15,
    max_expanded_leaves: int = MAX_EXPANDED_MPD_LEAVES,
) -> Tuple[List[WorldLeafInstance], Dict[str, Any]]:
    """
    Parse an `.mpd` or `.ldr` file into flattened `WorldLeafInstance` records under the strict
    certified grammar (`N01`):
      - Rejects inline raw geometry primitives (`Type 2` line, `Type 3` triangle, `Type 4` quad,
        `Type 5` optional line), embedded `.dat` part blocks, and submodels shadowing catalog part IDs.
      - Rejects malformed Type-1 lines (< 15 tokens, non-integer color, non-finite numbers) and
        duplicate or dangling `0 !MIXER_INST <id>` tags across the entire document.
      - Resolves LDraw `color 16` (`Main_Colour`) inheritance through nested submodels.
      - Rejects cyclic submodel references, recursion > `MAX_MPD_RECURSION_DEPTH`, byte size >
        `MAX_MPD_BYTES`, or expanded leaf count > `max_expanded_leaves`.
    """
    if len(mpd_text.encode("utf-8")) > MAX_MPD_BYTES:
        raise MPDGrammarError(f"MPD payload exceeds maximum allowed size ({MAX_MPD_BYTES} bytes).")

    blocks: Dict[str, List[str]] = {}
    order: List[str] = []
    cur_name: Optional[str] = None
    cur_lines: List[str] = []

    for raw_line in mpd_text.splitlines():
        m_file = re.match(r"^\s*0\s+FILE\s+(.+?)\s*$", raw_line, re.I)
        if m_file:
            if cur_name is not None:
                blocks[cur_name] = cur_lines
            b_nm = m_file.group(1).strip().lower()
            if b_nm in blocks:
                raise MPDGrammarError(f"Duplicate 0 FILE block {b_nm!r} in MPD.")
            cur_name = b_nm
            order.append(cur_name)
            cur_lines = []
        elif re.match(r"^\s*0\s+NOFILE\s*$", raw_line, re.I):
            if cur_name is not None:
                blocks[cur_name] = cur_lines
                cur_name = None
                cur_lines = []
        else:
            if cur_name is not None or not order:
                cur_lines.append(raw_line)
            elif raw_line.strip():
                # Trailing non-empty lines outside `0 FILE ... 0 NOFILE` must still be valid Type-0 comments
                tok0 = raw_line.strip().split()[0]
                if tok0 != "0":
                    raise MPDGrammarError(
                        f"UNSUPPORTED_INLINE_LDRAW_GEOMETRY: unexpected line outside FILE block: {raw_line.strip()!r}"
                    )

    if cur_name is not None:
        blocks[cur_name] = cur_lines
    if not order:
        blocks["main.ldr"] = cur_lines
        order = ["main.ldr"]

    root_block = order[0]

    # Pre-validate grammar across ALL blocks in the document (no hidden inline primitives or part shadowing)
    for idx_b, bname in enumerate(order):
        seen_block_explicit_tags: Set[str] = set()
        blines = blocks[bname]
        hdr = "\n".join(blines[:15]).lower()
        is_part_hdr = bool(
            bname.endswith(".dat")
            or "!ldraw_org part" in hdr
            or "!ldraw_org primitive" in hdr
            or "!ldraw_org subpart" in hdr
        )
        if is_part_hdr:
            raise MPDGrammarError(
                f"UNSUPPORTED_EMBEDDED_PART_BLOCK: custom embedded part definition {bname!r} is forbidden in certified MPD."
            )
        stem = re.sub(r"\.(dat|ldr|mpd)$", "", bname, flags=re.I)
        if idx_b > 0 and _is_official_catalog_part_stem(stem):
            raise MPDGrammarError(
                f"SUBMODEL_SHADOWS_CATALOG_PART: submodel block {bname!r} shadows official catalog part {stem!r}."
            )

        pending_tag_in_block: Optional[str] = None
        for ln in blines:
            s = ln.strip()
            if not s:
                continue
            m_tag = re.match(r"^0\s+!MIXER_INST\s*(\S*)\s*$", s)
            if m_tag:
                tag_val = m_tag.group(1).strip()
                if not tag_val:
                    raise MPDGrammarError(f"Empty 0 !MIXER_INST tag in {bname!r}.")
                if pending_tag_in_block is not None:
                    raise MPDGrammarError(
                        f"Dangling 0 !MIXER_INST tag {pending_tag_in_block!r} not followed by Type-1 line in {bname!r}."
                    )
                if tag_val in seen_block_explicit_tags:
                    raise MPDGrammarError(
                        f"Duplicate persistent 0 !MIXER_INST tag {tag_val!r} in block {bname!r}."
                    )
                seen_block_explicit_tags.add(tag_val)
                pending_tag_in_block = tag_val
                continue

            lead = s.split()[0]
            if lead in ("2", "3", "4", "5"):
                raise MPDGrammarError(
                    f"UNSUPPORTED_INLINE_LDRAW_GEOMETRY: inline Type-{lead} primitive in {bname!r}: {s!r}"
                )
            if lead not in ("0", "1"):
                raise MPDGrammarError(f"Malformed LDraw line in {bname!r}: {s!r}")

            if lead == "1":
                toks = s.split()
                if len(toks) < 15:
                    raise MPDGrammarError(f"Malformed LDraw Type-1 line in {bname!r}: {s!r}")
                try:
                    int(toks[1])
                    nums = [float(x) for x in toks[2:14]]
                except ValueError as exc:
                    raise MPDGrammarError(f"Invalid numeric token in Type-1 line {s!r}") from exc
                if not all(math.isfinite(v) for v in nums):
                    raise MPDGrammarError(f"Non-finite numeric token in Type-1 line {s!r}")
                pending_tag_in_block = None

        if pending_tag_in_block is not None:
            raise MPDGrammarError(
                f"Dangling 0 !MIXER_INST tag {pending_tag_in_block!r} at end of block {bname!r}."
            )

    leaves: List[WorldLeafInstance] = []
    seen_leaf_ids: Set[str] = set()
    seen_submodel_ids: Set[str] = set()

    def _walk(
        bname: str,
        r_parent: np.ndarray,
        t_parent: np.ndarray,
        inherited_color: int,
        inst_path: Tuple[str, ...],
        active_stack: FrozenSet[str],
        depth: int,
    ) -> None:
        if depth > MAX_MPD_RECURSION_DEPTH:
            raise MPDGrammarError(
                f"MPD submodel recursion depth exceeded limit ({MAX_MPD_RECURSION_DEPTH}) at {bname!r}."
            )
        if bname in active_stack:
            raise MPDGrammarError(f"Cyclic MPD submodel reference detected involving {bname!r}.")
        if bname not in blocks:
            return

        pending_inst_tag: Optional[str] = None
        local_type1_idx = 0
        next_stack = active_stack | {bname}

        for ln in blocks[bname]:
            s = ln.strip()
            if not s:
                continue
            m_tag = re.match(r"^0\s+!MIXER_INST\s+(\S+)", s)
            if m_tag:
                pending_inst_tag = m_tag.group(1).strip()
                continue
            if not s.startswith("1 "):
                continue
            toks = s.split()
            raw_color = int(toks[1])
            t_local = np.array([float(toks[2]), float(toks[3]), float(toks[4])], dtype=np.float64)
            r_local = np.array([float(x) for x in toks[5:14]], dtype=np.float64).reshape(3, 3)

            eff_color = inherited_color if raw_color == 16 else raw_color
            r_world = r_parent @ r_local
            t_world = r_parent @ t_local + t_parent
            raw_ref = " ".join(toks[14:]).strip()
            ref_low = raw_ref.lower()

            explicit_id = pending_inst_tag
            pending_inst_tag = None
            step_uid = explicit_id or f"{bname}#{local_type1_idx}"
            local_type1_idx += 1

            if ref_low in blocks:
                sub_inst_id = explicit_id or f"sub:{'/'.join(inst_path + (step_uid,))}"
                sub_path_key = "/".join(inst_path + (sub_inst_id,))
                if sub_path_key in seen_submodel_ids:
                    raise MPDGrammarError(f"Duplicate persistent submodel_instance_id {sub_path_key!r} in MPD.")
                seen_submodel_ids.add(sub_path_key)
                _walk(
                    ref_low,
                    r_world,
                    t_world,
                    eff_color,
                    inst_path + (sub_inst_id,),
                    next_stack,
                    depth + 1,
                )
            else:
                part_clean = re.sub(r"\.(dat|ldr)$", "", ref_low, flags=re.I)
                if explicit_id and len(inst_path) <= 1:
                    leaf_id = explicit_id
                else:
                    leaf_id = f"{'/'.join(inst_path)}::{step_uid}" if inst_path else step_uid
                if len(leaves) >= max_expanded_leaves:
                    raise MPDGrammarError(
                        f"Expanded MPD leaf count exceeded safety cap ({max_expanded_leaves}); "
                        "rejecting exponential submodel DAG expansion."
                    )
                if leaf_id in seen_leaf_ids:
                    raise MPDGrammarError(f"Duplicate persistent brick_instance_id {leaf_id!r} in MPD.")
                seen_leaf_ids.add(leaf_id)
                leaves.append(
                    WorldLeafInstance(
                        brick_instance_id=leaf_id,
                        submodel_instance_path=inst_path,
                        definition_block=bname,
                        part_id=part_clean,
                        resolved_color_id=int(eff_color),
                        world_R_rounded=_canon_matrix(r_world),
                        world_t_rounded=_canon_vec(t_world),
                        world_R_exact=tuple(tuple(float(r_world[i, j]) for j in range(3)) for i in range(3)),
                        world_t_exact=(float(t_world[0]), float(t_world[1]), float(t_world[2])),
                    )
                )

    _walk(
        root_block,
        np.eye(3, dtype=np.float64),
        np.zeros(3, dtype=np.float64),
        default_parent_color,
        ("root",),
        frozenset(),
        0,
    )

    sidecar = {
        "root_block": root_block,
        "leaf_count": len(leaves),
        "instances": {
            lf.brick_instance_id: {
                "submodel_path": list(lf.submodel_instance_path),
                "part_id": lf.part_id,
                "color_id": lf.resolved_color_id,
                "world_t": list(lf.world_t_rounded),
                "world_R": [list(r) for r in lf.world_R_rounded],
            }
            for lf in leaves
        },
    }
    return leaves, sidecar


def stamp_persistent_instance_tags(mpd_text: str, prefix: str = "inst") -> Tuple[str, Dict[str, Any]]:
    """
    Inject collision-free `0 !MIXER_INST <id>` tags before untagged Type-1 lines in an `.mpd`/`.ldr`.
    Pre-scans all existing `0 !MIXER_INST` tags across the entire document so mixed tagged/untagged
    files never allocate a duplicate ID (`F07`).
    """
    raw_lines = mpd_text.splitlines()
    reserved_ids: Set[str] = set()
    for ln in raw_lines:
        m_ex = re.match(r"^\s*0\s+!MIXER_INST\s+(\S+)", ln)
        if m_ex:
            reserved_ids.add(m_ex.group(1).strip())

    out_lines: List[str] = []
    counter = 0
    prev_has_tag = False
    for ln in raw_lines:
        s = ln.strip()
        if re.match(r"^0\s+!MIXER_INST\s+\S*", s):
            prev_has_tag = True
            out_lines.append(ln)
            continue
        if s.startswith("1 ") and len(s.split()) >= 15 and not prev_has_tag:
            while f"{prefix}_{counter:05d}" in reserved_ids:
                counter += 1
            cand_id = f"{prefix}_{counter:05d}"
            reserved_ids.add(cand_id)
            out_lines.append(f"0 !MIXER_INST {cand_id}")
            counter += 1
        prev_has_tag = False
        out_lines.append(ln)
    stamped = "\n".join(out_lines) + ("\n" if mpd_text.endswith("\n") else "")
    _, sidecar = parse_mpd_world_instances(stamped)
    return stamped, sidecar


def verify_locked_instances_unchanged(
    before_mpd_text: str,
    after_mpd_text: str,
    locked_ids: Sequence[str],
    pos_tol_ldu: float = 0.05,
    rot_tol: float = 1e-3,
) -> Tuple[bool, List[str]]:
    """
    Verify that every locked leaf `brick_instance_id` (or submodel instance prefix) in `locked_ids`
    retains its exact world-space `part_id`, `color_id`, `R_world`, and `t_world` between
    `before_mpd_text` and `after_mpd_text`.
    """
    if not locked_ids:
        return True, []
    before_leaves, _ = parse_mpd_world_instances(before_mpd_text)
    after_leaves, _ = parse_mpd_world_instances(after_mpd_text)

    after_by_id = {lf.brick_instance_id: lf for lf in after_leaves}
    locked_set = set(locked_ids)
    violations: List[str] = []

    matched_any_for_token: Set[str] = set()
    for b_lf in before_leaves:
        applicable_tokens = [
            tok
            for tok in locked_set
            if tok == b_lf.brick_instance_id or tok in b_lf.submodel_instance_path
        ]
        if not applicable_tokens:
            continue
        matched_any_for_token.update(applicable_tokens)

        a_lf = after_by_id.get(b_lf.brick_instance_id)
        if a_lf is None:
            violations.append(f"Locked brick {b_lf.brick_instance_id!r} was deleted.")
            continue
        if a_lf.part_id != b_lf.part_id:
            violations.append(
                f"Locked brick {b_lf.brick_instance_id!r} changed part_id ({b_lf.part_id!r} -> {a_lf.part_id!r})."
            )
        if a_lf.resolved_color_id != b_lf.resolved_color_id:
            violations.append(
                f"Locked brick {b_lf.brick_instance_id!r} changed color ({b_lf.resolved_color_id} -> {a_lf.resolved_color_id})."
            )
        b_t = b_lf.world_t_exact if b_lf.world_t_exact != (0.0, 0.0, 0.0) or b_lf.world_t_rounded == (0.0, 0.0, 0.0) else b_lf.world_t_rounded
        a_t = a_lf.world_t_exact if a_lf.world_t_exact != (0.0, 0.0, 0.0) or a_lf.world_t_rounded == (0.0, 0.0, 0.0) else a_lf.world_t_rounded
        dt = float(np.linalg.norm(np.array(a_t) - np.array(b_t)))
        b_r = b_lf.world_R_exact if b_lf.world_R_exact else b_lf.world_R_rounded
        a_r = a_lf.world_R_exact if a_lf.world_R_exact else a_lf.world_R_rounded
        dr = float(np.max(np.abs(np.array(a_r) - np.array(b_r))))
        if dt > pos_tol_ldu or dr > rot_tol:
            violations.append(
                f"Locked brick {b_lf.brick_instance_id!r} moved in world space (dt={dt:.4f} LDU, dR={dr:.5f})."
            )

    for tok in sorted(locked_set - matched_any_for_token):
        violations.append(f"Requested lock ID {tok!r} does not exist in base scene.")

    return len(violations) == 0, violations


class SceneRevisionStore:
    """
    Thread-safe optimistic-concurrency Compare-And-Swap (CAS) store for Studio scenes (`N04`, `A03`):
    distinguishes `EXPECT_SCENE_ABSENT` creation from revision-matched updates and exposes a shared
    per-`scene_id` reentrant lock (`scene_lock`) + commit listeners so authoritative revisions and
    warm physics sessions publish atomically in lockstep.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._scene_locks: Dict[str, threading.RLock] = {}
        self._scenes: Dict[str, Tuple[str, str, Dict[str, Any]]] = {}
        self._commit_hooks: List[Any] = []

    def scene_lock(self, scene_id: str) -> threading.RLock:
        with self._lock:
            lk = self._scene_locks.get(scene_id)
            if lk is None:
                lk = threading.RLock()
                if len(self._scene_locks) > 512:
                    # Retain active scene entries while bounding unbounded transient IDs
                    keep = set(self._scenes.keys())
                    self._scene_locks = {k: v for k, v in self._scene_locks.items() if k in keep}
                self._scene_locks[scene_id] = lk
            return lk

    def register_commit_hook(self, hook: Any) -> None:
        with self._lock:
            if hook not in self._commit_hooks:
                self._commit_hooks.append(hook)

    def _notify_commit_hooks_under_scene_lock(
        self, scene_id: str, new_rev: str, mpd_text: str, sidecar_json: Dict[str, Any]
    ) -> None:
        with self._lock:
            hooks = list(self._commit_hooks)
        for hk in hooks:
            hk(scene_id, new_rev, mpd_text, sidecar_json)

    def initialize_scene(
        self, scene_id: str, mpd_text: str, sidecar_json: Optional[Dict[str, Any]] = None
    ) -> str:
        stamped, auto_sidecar = stamp_persistent_instance_tags(mpd_text)
        eff_sidecar = sidecar_json if sidecar_json is not None else auto_sidecar
        rev = compute_scene_revision(stamped, eff_sidecar)
        with self.scene_lock(scene_id):
            with self._lock:
                self._scenes[scene_id] = (rev, stamped, eff_sidecar)
            self._notify_commit_hooks_under_scene_lock(scene_id, rev, stamped, eff_sidecar)
        return rev

    def get_scene(self, scene_id: str) -> Optional[Tuple[str, str, Dict[str, Any]]]:
        with self._lock:
            return self._scenes.get(scene_id)

    def get_current_revision(self, scene_id: str) -> Optional[str]:
        with self._lock:
            cur = self._scenes.get(scene_id)
            return cur[0] if cur is not None else None

    def commit_if_revision_matches(
        self,
        scene_id: str,
        expected_base_revision: Optional[str],
        new_mpd_text: str,
        new_sidecar_json: Dict[str, Any],
        allow_initial_if_absent: bool = False,
    ) -> Tuple[bool, str]:
        """
        Atomically commit `(new_mpd_text, new_sidecar_json)` under `self.scene_lock(scene_id)`:
          - If `scene_id` is currently absent: commits iff `expected_base_revision == EXPECT_SCENE_ABSENT`
            or (`expected_base_revision is None and allow_initial_if_absent`).
          - If `scene_id` already exists (`cur_rev`): commits iff `expected_base_revision == cur_rev`
            (never overwrites an existing scene when `expected_base_revision` is `None` or `EXPECT_SCENE_ABSENT`!).
        """
        with self.scene_lock(scene_id):
            with self._lock:
                cur = self._scenes.get(scene_id)
                if cur is None:
                    can_create = (expected_base_revision in ABSENT_SCENE_TOKENS) or (
                        expected_base_revision is None and allow_initial_if_absent
                    )
                    if not can_create:
                        return False, "SCENE_NOT_FOUND"
                    new_rev = compute_scene_revision(new_mpd_text, new_sidecar_json)
                    self._scenes[scene_id] = (new_rev, new_mpd_text, new_sidecar_json)
                else:
                    cur_rev, _, _ = cur
                    if (
                        expected_base_revision is None
                        or expected_base_revision in ABSENT_SCENE_TOKENS
                        or cur_rev != expected_base_revision
                    ):
                        return False, cur_rev
                    new_rev = compute_scene_revision(new_mpd_text, new_sidecar_json)
                    self._scenes[scene_id] = (new_rev, new_mpd_text, new_sidecar_json)
            self._notify_commit_hooks_under_scene_lock(scene_id, new_rev, new_mpd_text, new_sidecar_json)
            return True, new_rev
