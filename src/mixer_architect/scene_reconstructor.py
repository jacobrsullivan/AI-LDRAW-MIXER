"""
Authoritative Fail-Closed Scene Reconstruction Service (`scene_reconstructor.py`, §3.3, `F01`, `N01`).

Provides one canonical, fail-closed conversion layer between LDraw `.mpd` / `VersionedCertificateArtifact`
records and `topo_brick`'s `AssemblyState`:
  - Uses the single `parse_mpd_world_instances` grammar authority (no duplicate `.mpd` walkers).
  - Rejects or flags unknown/unsupported parts, non-orthogonal/non-cubic rotations (`> rot_tol`),
    fractional off-grid positions (`> pos_tol_ldu`, default `0.05 LDU`), and colliding placements (`0` silent drops).
  - Enforces `MAX_MPD_BYTES` and `MAX_EXPANDED_MPD_LEAVES` (`10,000`) before allocating solver objects.
  - Maintains an exact 1-to-1 bijection (`leaf_to_tb_iid` & `tb_iid_to_leaf`) between persistent
    `0 !MIXER_INST` leaf IDs and `AssemblyState` instance IDs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from mixer_architect.contracts import MAX_EXPANDED_MPD_LEAVES, MAX_MPD_BYTES
from mixer_architect.identity_and_locks import (
    WorldLeafInstance,
    compute_scene_revision,
    parse_mpd_world_instances,
    stamp_persistent_instance_tags,
)


@dataclass(frozen=True, slots=True)
class StrictSceneReconstruction:
    assembly: Any
    stamped_mpd_text: str
    sidecar_json: Dict[str, Any]
    scene_revision: str
    leaves: Tuple[WorldLeafInstance, ...]
    leaf_ids_in_order: Tuple[str, ...]
    tb_iids_in_order: Tuple[int, ...]
    leaf_to_tb_iid: Dict[str, int]
    tb_iid_to_leaf: Dict[int, str]
    unknown_leaf_ids: Tuple[str, ...]
    off_grid_leaf_ids: Tuple[str, ...]
    colliding_leaf_ids: Tuple[str, ...]
    allow_empty_scene: bool = False
    z_datum_shift_ldu: int = 0

    @property
    def has_errors(self) -> bool:
        return bool(self.unknown_leaf_ids or self.off_grid_leaf_ids or self.colliding_leaf_ids)

    @property
    def is_complete_and_valid(self) -> bool:
        non_empty_ok = self.allow_empty_scene or len(self.leaves) > 0
        return (
            non_empty_ok
            and not self.has_errors
            and len(self.leaf_ids_in_order) == len(self.leaves)
            and int(self.assembly.num_parts) == len(self.leaves)
        )


def match_discrete_rot_id(r_mat: np.ndarray) -> Tuple[int, float]:
    """Return `(nearest_rot_id_0_23, max_abs_entry_error)` against the 24 cubic rotations."""
    from topo_brick.interface.ldu_frames import rot_id_to_matrix

    best_rid = 0
    best_err = 1e9
    r_arr = np.asarray(r_mat, dtype=np.float64)
    for rid in range(24):
        rm = np.asarray(rot_id_to_matrix(rid), dtype=np.float64)
        err = float(np.max(np.abs(rm - r_arr)))
        if err < best_err:
            best_err = err
            best_rid = rid
    return best_rid, best_err


def reconstruct_assembly_from_mpd_strict(
    mpd_text: str,
    *,
    max_expanded_leaves: int = MAX_EXPANDED_MPD_LEAVES,
    pos_tol_ldu: float = 0.05,
    rot_tol: float = 1e-3,
    allow_empty_scene: bool = False,
) -> StrictSceneReconstruction:
    """
    Reconstruct `AssemblyState` from `mpd_text` without silently dropping invalid or colliding geometry.
    """
    from topo_brick.interface.brick_catalog import get_brick_primitive, is_known_part_id
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState
    from topo_brick.interface.se3_kinematics import (
        _ldraw_pose_to_topo_brick_se3,
        normalize_ldraw_part_id,
    )

    if len(mpd_text.encode("utf-8")) > MAX_MPD_BYTES:
        raise ValueError(f"MPD payload exceeds maximum allowed size ({MAX_MPD_BYTES} bytes).")

    # Stamp untagged Type-1 lines and validate strict MPD grammar in one pass
    stamped, _ = stamp_persistent_instance_tags(mpd_text)
    leaves, sidecar = parse_mpd_world_instances(stamped, max_expanded_leaves=max_expanded_leaves)
    rev = compute_scene_revision(stamped, sidecar)

    state = AssemblyState()
    kept_leaf_ids: List[str] = []
    kept_tb_iids: List[int] = []
    leaf_to_tb: Dict[str, int] = {}
    tb_to_leaf: Dict[int, str] = {}
    unknown_ids: List[str] = []
    off_grid_ids: List[str] = []
    colliding_ids: List[str] = []

    active_cat = COMBINED_BRICK_CATALOG
    validated_leaves: List[Tuple[WorldLeafInstance, str, int, Tuple[int, int, int], int]] = []

    for lf in leaves:
        cid = normalize_ldraw_part_id(lf.part_id.lower(), active_cat)
        if cid not in active_cat or not is_known_part_id(cid):
            unknown_ids.append(lf.brick_instance_id)
            continue

        r_w = np.asarray(lf.world_R_exact if lf.world_R_exact else lf.world_R_rounded, dtype=np.float64)
        t_w = np.asarray(
            lf.world_t_exact
            if (lf.world_t_exact != (0.0, 0.0, 0.0) or lf.world_t_rounded == (0.0, 0.0, 0.0))
            else lf.world_t_rounded,
            dtype=np.float64,
        )
        c_pose = _ldraw_pose_to_topo_brick_se3(cid, r_w, t_w)
        if c_pose is None:
            unknown_ids.append(lf.brick_instance_id)
            continue

        rid, rot_err = match_discrete_rot_id(c_pose.R)
        pos_raw = c_pose.pos
        pos_i = (int(round(pos_raw[0])), int(round(pos_raw[1])), int(round(pos_raw[2])))
        pos_err = max(abs(float(pos_raw[k]) - float(pos_i[k])) for k in range(3))
        if rot_err > rot_tol or pos_err > pos_tol_ldu:
            off_grid_ids.append(lf.brick_instance_id)
            continue

        pose_raw = LDUFrame(rid, pos_i)
        prim = get_brick_primitive(cid)
        z0_w = min(b.transform(pose_raw).zmin for b in prim.hull_boxes)
        validated_leaves.append((lf, cid, rid, pos_i, int(z0_w)))

    min_scene_z = min((item[4] for item in validated_leaves), default=0)
    z_datum_shift = -int(min_scene_z) if min_scene_z < 0 else 0

    for lf, cid, rid, pos_i, z0_w in validated_leaves:
        pose = LDUFrame(rid, (pos_i[0], pos_i[1], pos_i[2] + z_datum_shift))
        z0_shifted = z0_w + z_datum_shift
        try:
            tiid = state.place_root_part(
                cid, pose, is_grounded=(z0_shifted <= 0), color_id=int(lf.resolved_color_id)
            )
            kept_leaf_ids.append(lf.brick_instance_id)
            kept_tb_iids.append(tiid)
            leaf_to_tb[lf.brick_instance_id] = tiid
            tb_to_leaf[tiid] = lf.brick_instance_id
        except ValueError:
            colliding_ids.append(lf.brick_instance_id)

    return StrictSceneReconstruction(
        assembly=state,
        stamped_mpd_text=stamped,
        sidecar_json=sidecar,
        scene_revision=rev,
        leaves=tuple(leaves),
        leaf_ids_in_order=tuple(kept_leaf_ids),
        tb_iids_in_order=tuple(kept_tb_iids),
        leaf_to_tb_iid=leaf_to_tb,
        tb_iid_to_leaf=tb_to_leaf,
        unknown_leaf_ids=tuple(unknown_ids),
        off_grid_leaf_ids=tuple(off_grid_ids),
        colliding_leaf_ids=tuple(colliding_ids),
        allow_empty_scene=allow_empty_scene,
        z_datum_shift_ldu=z_datum_shift,
    )


def reconstruct_assembly_from_certificate_strict(cert_json: Dict[str, Any]) -> Any:
    """
    Deterministically reconstruct a cubic `AssemblyState` from `VersionedCertificateArtifact` JSON,
    preserving exact `instance_id`, `part_id`, `rot_id`, integer `pos`, `is_grounded`, and `color_id`.
    Raises `ValueError` immediately if any part is unknown, off-grid, or collides (`0` silent drops).
    """
    from topo_brick.interface.brick_catalog import is_known_part_id
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    placed_raw = cert_json.get("placed_parts")
    if not isinstance(placed_raw, list) or len(placed_raw) == 0:
        raise ValueError("Certificate placed_parts is empty or malformed.")

    asm = AssemblyState()
    seen_iids: set[int] = set()
    for p_d in placed_raw:
        iid = int(p_d["instance_id"])
        if iid in seen_iids:
            raise ValueError(f"Duplicate certificate instance_id {iid}.")
        seen_iids.add(iid)

        pid = str(p_d["part_id"]).lower()
        if not is_known_part_id(pid):
            raise ValueError(f"Unknown part_id {pid!r} in certificate.")

        rot_id = int(p_d["rot_id"])
        if not (0 <= rot_id < 24):
            raise ValueError(f"Invalid cubic rot_id {rot_id} in certificate.")

        pos_raw = p_d["pos"]
        if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) != 3:
            raise ValueError(f"Malformed pos {pos_raw!r} in certificate.")
        pos_i = (int(round(float(pos_raw[0]))), int(round(float(pos_raw[1]))), int(round(float(pos_raw[2]))))
        if max(abs(float(pos_raw[k]) - float(pos_i[k])) for k in range(3)) > 0.05:
            raise ValueError(f"Non-integer position {pos_raw!r} in cubic certificate.")

        asm._next_instance_id = iid
        asm.place_root_part(
            pid,
            LDUFrame(rot_id, pos_i),
            is_grounded=bool(p_d.get("is_grounded", False)),
            color_id=int(p_d.get("color_id", 15)),
        )
    asm._next_instance_id = (max(seen_iids) + 1) if seen_iids else 0
    return asm


def reconstruct_execution_trace_from_operations(
    execution_operations: Sequence[Any],
    placed_parts: Sequence[Any],
) -> Any:
    """
    Validate and reconstruct a typed `ExecutionTrace` from `VersionedCertificateArtifact.execution_operations`
    against `VersionedCertificateArtifact.placed_parts` (`Phase Z4.1` / `App. A Z4`).
    Handles both top-level world `PLACE_PART` steps and workbench-local `PLACE_SUBASSEMBLY` subtraces
    (`parent_pose.compose(local_pose) == world_pose`), failing closed with `ValueError('TRACE_OPERATIONS_MISMATCH: ...')`
    on empty, missing, extra, duplicate, or part/pose/grounding-mismatched operations.
    """
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.kernel.construction_kernel import AtomicBuildStep, AtomicOpType, ExecutionTrace

    if not placed_parts:
        raise ValueError("TRACE_OPERATIONS_MISMATCH: certificate placed_parts is empty.")
    if not execution_operations:
        raise ValueError("TRACE_OPERATIONS_MISMATCH: certificate execution_operations is empty.")

    placed_map: Dict[int, Dict[str, Any]] = {}
    for p in placed_parts:
        if not isinstance(p, dict) or "instance_id" not in p or isinstance(p["instance_id"], bool):
            raise ValueError("TRACE_OPERATIONS_MISMATCH: malformed placed_parts entry.")
        iid = int(p["instance_id"])
        if iid in placed_map:
            raise ValueError(f"TRACE_OPERATIONS_MISMATCH: duplicate placed instance_id={iid}.")
        placed_map[iid] = p

    covered_iids: set[int] = set()
    allow_sub = False
    allow_temp = False
    allow_reorient = False

    def _parse_op(op: Any, parent_pose: Optional[Any] = None) -> Any:
        nonlocal allow_sub, allow_temp, allow_reorient
        if not isinstance(op, dict) or "op_type" not in op:
            raise ValueError("TRACE_OPERATIONS_MISMATCH: operation entry is not a valid dict.")
        op_type_str = str(op["op_type"])
        try:
            op_enum = AtomicOpType(op_type_str)
        except Exception as exc:
            raise ValueError(f"TRACE_OPERATIONS_MISMATCH: unknown op_type={op_type_str!r}.") from exc

        raw_iids = op.get("instance_ids", ())
        if not isinstance(raw_iids, (list, tuple)) or any(isinstance(x, bool) for x in raw_iids):
            raise ValueError("TRACE_OPERATIONS_MISMATCH: malformed instance_ids.")
        iids = tuple(int(x) for x in raw_iids)
        grav_raw = op.get("gravity_unit", (0.0, 0.0, -1.0))
        grav = (
            (float(grav_raw[0]), float(grav_raw[1]), float(grav_raw[2]))
            if isinstance(grav_raw, (list, tuple)) and len(grav_raw) == 3
            else (0.0, 0.0, -1.0)
        )
        sub_raw = op.get("subtrace") or ()

        if op_enum == AtomicOpType.PLACE_PART:
            if len(iids) != 1:
                raise ValueError(f"TRACE_OPERATIONS_MISMATCH: PLACE_PART requires 1 instance_id, got {iids}.")
            iid0 = iids[0]
            if iid0 not in placed_map:
                raise ValueError(f"TRACE_OPERATIONS_MISMATCH: traced instance_id={iid0} missing from placed_parts.")
            if iid0 in covered_iids:
                raise ValueError(f"TRACE_OPERATIONS_MISMATCH: duplicate PLACE_PART for instance_id={iid0}.")
            ref = placed_map[iid0]
            part_id_op = str(op.get("part_id", ""))
            if part_id_op != str(ref.get("part_id", "")):
                raise ValueError(
                    f"TRACE_OPERATIONS_MISMATCH: instance {iid0} part_id={part_id_op!r} != placed {ref.get('part_id')!r}."
                )
            rot_op = int(op.get("rot_id", 0))
            pos_raw = op.get("pos", ())
            if not isinstance(pos_raw, (list, tuple)) or len(pos_raw) != 3:
                raise ValueError(f"TRACE_OPERATIONS_MISMATCH: instance {iid0} invalid pos={pos_raw!r}.")
            pos_tup = (int(round(float(pos_raw[0]))), int(round(float(pos_raw[1]))), int(round(float(pos_raw[2]))))
            local_pose = LDUFrame(rot_op, pos_tup)
            world_pose = parent_pose.compose(local_pose) if parent_pose is not None else local_pose
            if "rot_id" in ref and int(world_pose.rot_id) != int(ref["rot_id"]):
                raise ValueError(
                    f"TRACE_OPERATIONS_MISMATCH: instance {iid0} world rot_id={world_pose.rot_id} != placed {ref['rot_id']}."
                )
            ref_pos = tuple(int(round(float(c))) for c in ref.get("pos", (0, 0, 0)))
            if tuple(world_pose.pos) != ref_pos:
                raise ValueError(
                    f"TRACE_OPERATIONS_MISMATCH: instance {iid0} world pos={world_pose.pos} != placed {ref_pos}."
                )
            is_g = bool(op.get("is_grounded", False))
            if parent_pose is None and is_g != bool(ref.get("is_grounded", False)):
                raise ValueError(
                    f"TRACE_OPERATIONS_MISMATCH: instance {iid0} is_grounded={is_g} != placed {ref.get('is_grounded')}."
                )
            covered_iids.add(iid0)
            return AtomicBuildStep(
                op_type=op_enum,
                instance_ids=iids,
                part_id=part_id_op,
                pose=local_pose,
                is_grounded=is_g,
                temp_support_tag=str(op.get("temp_support_tag", "")),
                subtrace=(),
                gravity_unit=grav,
            )

        if op_enum == AtomicOpType.PLACE_SUBASSEMBLY:
            allow_sub = True
            if not iids:
                raise ValueError("TRACE_OPERATIONS_MISMATCH: PLACE_SUBASSEMBLY has empty instance_ids.")
            pos_s = op.get("pos", (0, 0, 0))
            pose_s = (
                LDUFrame(
                    int(op.get("rot_id", 0)),
                    (int(round(float(pos_s[0]))), int(round(float(pos_s[1]))), int(round(float(pos_s[2])))),
                )
                if isinstance(pos_s, (list, tuple)) and len(pos_s) == 3
                else LDUFrame(0, (0, 0, 0))
            )
            eff_parent = parent_pose.compose(pose_s) if parent_pose is not None else pose_s
            before_sub = set(covered_iids)
            sub_steps = tuple(_parse_op(s, eff_parent) for s in sub_raw) if sub_raw else ()
            if sub_steps:
                added_by_sub = covered_iids - before_sub
                if added_by_sub != set(iids):
                    raise ValueError(
                        f"TRACE_OPERATIONS_MISMATCH: subtrace instances {sorted(added_by_sub)} != {sorted(iids)}."
                    )
            else:
                for siid in iids:
                    if siid not in placed_map or siid in covered_iids:
                        raise ValueError(
                            f"TRACE_OPERATIONS_MISMATCH: invalid subassembly instance_id={siid}."
                        )
                    covered_iids.add(siid)
            return AtomicBuildStep(
                op_type=op_enum,
                instance_ids=iids,
                part_id=str(op.get("part_id", "")),
                pose=pose_s,
                is_grounded=bool(op.get("is_grounded", False)),
                temp_support_tag=str(op.get("temp_support_tag", "")),
                subtrace=sub_steps,
                gravity_unit=grav,
            )

        if op_enum in (AtomicOpType.ADD_TEMP_SUPPORT, AtomicOpType.REMOVE_TEMP_SUPPORT):
            allow_temp = True
        elif op_enum == AtomicOpType.REORIENT_ASSEMBLY:
            allow_reorient = True
        pos_o = op.get("pos")
        pose_o = (
            LDUFrame(
                int(op.get("rot_id", 0)),
                (int(round(float(pos_o[0]))), int(round(float(pos_o[1]))), int(round(float(pos_o[2])))),
            )
            if isinstance(pos_o, (list, tuple)) and len(pos_o) == 3 and op.get("part_id")
            else None
        )
        return AtomicBuildStep(
            op_type=op_enum,
            instance_ids=iids,
            part_id=str(op.get("part_id", "")),
            pose=pose_o,
            is_grounded=bool(op.get("is_grounded", False)),
            temp_support_tag=str(op.get("temp_support_tag", "")),
            subtrace=tuple(_parse_op(s, parent_pose) for s in sub_raw) if sub_raw else (),
            gravity_unit=grav,
        )

    parsed_steps = tuple(_parse_op(op_item, None) for op_item in execution_operations)
    expected_iids = set(placed_map.keys())
    if covered_iids != expected_iids:
        missing = sorted(expected_iids - covered_iids)
        extra = sorted(covered_iids - expected_iids)
        raise ValueError(
            f"TRACE_OPERATIONS_MISMATCH: coverage mismatch missing={missing[:5]} extra={extra[:5]}."
        )
    return ExecutionTrace(
        steps=parsed_steps,
        allow_subassemblies=allow_sub,
        allow_temp_supports=allow_temp,
        allow_reorientation=allow_reorient,
        trace_source="reconstructed_certificate_operations",
    )
