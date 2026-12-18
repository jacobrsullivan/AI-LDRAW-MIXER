"""
`BuildModel`: a certified model reduced to what instruction planning needs.

Each certificate part is matched one-to-one with its `.mpd` brick instance ID, so every later artifact
(plan, images, PDF) can name bricks the same way the Studio does.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Tuple

from mixer_architect.instructions.contracts import MAX_INSTRUCTION_PARTS, InstructionError
from mixer_architect.scene_reconstructor import (
    reconstruct_assembly_from_certificate_strict,
    reconstruct_assembly_from_mpd_strict,
)

Box = Tuple[int, int, int, int, int, int]  # xmin, ymin, zmin, xmax, ymax, zmax in LDU, Z up


@dataclass(frozen=True, slots=True)
class ModelPart:
    cert_id: int
    instance_id: str
    part_id: str
    color_id: int
    pose: Any  # topo_brick LDUFrame
    on_table: bool
    boxes: Tuple[Box, ...]

    @property
    def zmin(self) -> int:
        return min(b[2] for b in self.boxes)

    @property
    def zmax(self) -> int:
        return max(b[5] for b in self.boxes)

    @property
    def footprint(self) -> int:
        return sum((b[3] - b[0]) * (b[4] - b[1]) for b in self.boxes)

    @property
    def center(self) -> Tuple[float, float, float]:
        lo = [min(b[k] for b in self.boxes) for k in range(3)]
        hi = [max(b[k + 3] for b in self.boxes) for k in range(3)]
        return ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)


@dataclass(frozen=True, slots=True)
class BuildModel:
    parts: Dict[int, ModelPart]
    neighbors: Dict[int, FrozenSet[int]]
    mpd_sha256: str
    certificate_sha256: str
    scene_revision: str

    def instance_ids(self, cert_ids: Any) -> List[str]:
        return [self.parts[i].instance_id for i in cert_ids]


def _pose_key(part: Any, z_shift: int = 0) -> Tuple[str, int, int, int, int, int]:
    x, y, z = part.pose.pos
    return (str(part.part_id), int(part.pose.rot_id), int(x), int(y), int(z) - z_shift, int(part.color_id))


def load_build_model(mpd_text: str, cert_json_text: str) -> BuildModel:
    """Build the planning model, or raise `InstructionError` when the two files do not describe one model."""
    try:
        cert = json.loads(cert_json_text)
        assembly = reconstruct_assembly_from_certificate_strict(cert)
    except (ValueError, KeyError, TypeError) as exc:
        raise InstructionError("INVALID_CERTIFICATE", f"The model's certificate could not be read: {exc}") from exc

    placed = dict(assembly.placed_parts)
    if len(placed) > MAX_INSTRUCTION_PARTS:
        raise InstructionError(
            "TOO_MANY_PARTS",
            f"Instructions support models of up to {MAX_INSTRUCTION_PARTS} parts. This one has {len(placed)}.",
        )

    try:
        scene = reconstruct_assembly_from_mpd_strict(mpd_text)
    except ValueError as exc:
        raise InstructionError("INVALID_MODEL", f"The model file could not be read: {exc}") from exc
    if not scene.is_complete_and_valid:
        raise InstructionError("INVALID_MODEL", "The model file has unknown, off-grid or overlapping parts.")

    waiting: Dict[Tuple[str, int, int, int, int, int], List[str]] = {}
    for tb_id, part in scene.assembly.placed_parts.items():
        key = _pose_key(part, scene.z_datum_shift_ldu)
        waiting.setdefault(key, []).append(scene.tb_iid_to_leaf[tb_id])

    parts: Dict[int, ModelPart] = {}
    for cert_id in sorted(placed):
        p = placed[cert_id]
        match = waiting.get(_pose_key(p))
        if not match:
            raise InstructionError(
                "MODEL_CERTIFICATE_MISMATCH", "The model file and its certificate do not describe the same bricks."
            )
        parts[cert_id] = ModelPart(
            cert_id=cert_id,
            instance_id=match.pop(),
            part_id=str(p.part_id),
            color_id=int(p.color_id),
            pose=p.pose,
            on_table=bool(p.is_grounded),
            boxes=tuple((b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax) for b in p.world_boxes),
        )
    if any(waiting.values()):
        raise InstructionError(
            "MODEL_CERTIFICATE_MISMATCH", "The model file has bricks that its certificate does not cover."
        )

    links: Dict[int, set[int]] = {i: set() for i in parts}
    for side_a, side_b in cert.get("matched_port_pairs") or []:
        a, b = int(side_a[0]), int(side_b[0])
        if a != b:
            links[a].add(b)
            links[b].add(a)

    return BuildModel(
        parts=parts,
        neighbors={i: frozenset(n) for i, n in links.items()},
        mpd_sha256=hashlib.sha256(mpd_text.encode("utf-8")).hexdigest(),
        certificate_sha256=hashlib.sha256(cert_json_text.encode("utf-8")).hexdigest(),
        scene_revision=scene.scene_revision,
    )
