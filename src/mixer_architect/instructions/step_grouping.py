"""
Turn a certified build order into numbered steps, camera views, stages and repeated sub-assemblies.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from mixer_architect.instructions.build_model import Box, BuildModel, ModelPart
from mixer_architect.instructions.contracts import (
    MIN_VISIBLE_SHARE,
    Density,
    InstructionAssembly,
    InstructionLot,
    InstructionStage,
    InstructionStep,
    Side,
    StepKind,
)
from mixer_architect.instructions.sequencer import AttachGroup, BuildOp, PlacePart, flatten
from mixer_architect.instructions.visibility import Raster, View, paint, visible_share

NEARLY_HIDDEN_SHARE = 0.25
STAGE_MIN_PARTS = 50
STAGE_MAX_PARTS = 85
STAGE_SMALLEST_LAST = 25
LIFTS_LDU = (32, 56, 80, 120, 160, 200, 240)


def lots_for(model: BuildModel, cert_ids: Sequence[int]) -> List[InstructionLot]:
    counts = Counter((model.parts[i].part_id, model.parts[i].color_id) for i in cert_ids)
    return [InstructionLot(part_id=p, color_id=c, quantity=q) for (p, c), q in sorted(counts.items())]


@dataclass(slots=True)
class _Draft:
    parts: List[int]
    side: Side
    group: Optional[AttachGroup] = None
    share: float = 1.0
    arrow: bool = False
    lift: int = 0


@dataclass(slots=True)
class _Scene:
    """Depth buffers for one assembly and one quarter turn, upright and turned over."""

    views: Dict[Side, View]
    buffers: Dict[Side, np.ndarray] = field(default_factory=dict)

    @classmethod
    def create(cls, boxes: List[Box], quarter_turn: int, sides: Sequence[Side]) -> "_Scene":
        scene = cls(views={s: View(boxes, quarter_turn, s) for s in sides})
        scene.buffers = {s: v.empty_depth() for s, v in scene.views.items()}
        return scene

    def add(self, boxes: Sequence[Box]) -> None:
        for side, view in self.views.items():
            paint(self.buffers[side], view.raster(boxes))


def _boxes(model: BuildModel, cert_ids: Sequence[int]) -> List[Box]:
    return [b for i in cert_ids for b in model.parts[i].boxes]


def _op_parts(op: BuildOp) -> List[int]:
    return [op.part] if isinstance(op, PlacePart) else list(flatten(op.ops))


def rate_views(model: BuildModel, ops: Sequence[BuildOp]) -> Tuple[int, int, float, int]:
    """(nearly hidden parts, hard-to-see parts, minus the worst share, quarter turn) for the best camera."""
    everything = _boxes(model, list(flatten(ops)))
    sides = sorted({op.side for op in ops}, key=lambda s: s.value)
    ranked: List[Tuple[int, int, float, int]] = []
    for turn in range(4):
        scene = _Scene.create(everything, turn, sides)
        shares = []
        for op in ops:
            boxes = _boxes(model, _op_parts(op))
            scene.add(boxes)
            shares.append(visible_share(scene.buffers[op.side], scene.views[op.side].raster(boxes)))
        nearly_hidden = sum(s < NEARLY_HIDDEN_SHARE for s in shares)
        hard_to_see = sum(s < MIN_VISIBLE_SHARE for s in shares)
        ranked.append((nearly_hidden, hard_to_see, -round(min(shares), 3), turn))
    return min(ranked)


def _is_mirrored_pair(a: ModelPart, b: ModelPart, middle: Tuple[float, float]) -> bool:
    if (a.part_id, a.color_id, a.zmin, a.zmax) != (b.part_id, b.color_id, b.zmin, b.zmax):
        return False
    (ax, ay, _), (bx, by, _) = a.center, b.center
    across_x = abs(ax + bx - 2 * middle[0]) < 1 and abs(ay - by) < 1
    across_y = abs(ay + by - 2 * middle[1]) < 1 and abs(ax - bx) < 1
    return across_x or across_y


def _best_lift(scene: _Scene, side: Side, boxes: Sequence[Box], before: np.ndarray) -> int:
    """The smallest lift that shows at least half of the part, or the one that shows most."""
    view = scene.views[side]
    sign = 1.0 if side is Side.ABOVE else -1.0
    best = (-1.0, LIFTS_LDU[0])
    for lift in LIFTS_LDU:
        share = visible_share(before, view.raster(boxes, (0.0, 0.0, sign * lift)))
        if share >= 0.5:
            return lift
        if share > best[0] + 0.02:
            best = (share, lift)
    return best[1]


def _group(model: BuildModel, ops: Sequence[BuildOp], turn: int, density: Density) -> List[_Draft]:
    everything = list(flatten(ops))
    boxes_all = _boxes(model, everything)
    scene = _Scene.create(boxes_all, turn, sorted({op.side for op in ops}, key=lambda s: s.value))
    middle = (
        (min(b[0] for b in boxes_all) + max(b[3] for b in boxes_all)) / 2,
        (min(b[1] for b in boxes_all) + max(b[4] for b in boxes_all)) / 2,
    )
    drafts: List[_Draft] = []
    current: Optional[_Draft] = None
    rasters: List[Raster] = []

    def close() -> None:
        nonlocal current, rasters
        if current is not None:
            current.share = min(visible_share(scene.buffers[current.side], r) for r in rasters)
            drafts.append(current)
        current, rasters = None, []

    for pos, op in enumerate(ops):
        boxes = _boxes(model, _op_parts(op))
        raster = scene.views[op.side].raster(boxes)
        before = scene.buffers[op.side].copy()
        trial = before.copy()
        paint(trial, raster)
        alone = visible_share(trial, raster)

        if isinstance(op, AttachGroup) or alone < MIN_VISIBLE_SHARE:
            close()
            scene.add(boxes)
            draft = _Draft(parts=_op_parts(op), side=op.side, share=alone)
            if isinstance(op, AttachGroup):
                draft.group = op
            if alone < MIN_VISIBLE_SHARE:
                draft.arrow = True
                draft.lift = _best_lift(scene, op.side, boxes, before)
            drafts.append(draft)
            continue

        fits = False
        if current is not None and current.side is op.side and len(current.parts) < density.max_parts:
            lots = {(model.parts[i].part_id, model.parts[i].color_id) for i in [*current.parts, op.part]}
            fits = len(lots) <= density.max_lots and all(
                visible_share(trial, r) >= MIN_VISIBLE_SHARE for r in rasters
            )
            fills_step = len(current.parts) + 1 == density.max_parts
            follower = ops[pos + 1] if pos + 1 < len(ops) else None
            if fits and fills_step and isinstance(follower, PlacePart) and follower.side is op.side:
                pair = _is_mirrored_pair(model.parts[op.part], model.parts[follower.part], middle)
                partner_here = any(
                    _is_mirrored_pair(model.parts[op.part], model.parts[i], middle) for i in current.parts
                )
                fits = not pair or partner_here
        if not fits:
            close()
            current = _Draft(parts=[], side=op.side)
        assert current is not None
        current.parts.append(op.part)
        rasters.append(raster)
        scene.add(boxes)
    close()
    return drafts


def _stays_upright(move: object) -> bool:
    from topo_brick.interface.ldu_frames import rot_id_to_matrix

    return int(np.asarray(rot_id_to_matrix(move.rot_id))[2, 2]) == 1  # type: ignore[attr-defined]


def _rigid_copy(model: BuildModel, first: Sequence[int], other: Sequence[int]) -> Optional[List[int]]:
    """Match `other` to `first` part by part if it is the same piece, moved or turned about the vertical."""
    if len(first) != len(other):
        return None

    def key(i: int, pose: object) -> Tuple[str, int, int, Tuple[int, ...]]:
        p = model.parts[i]
        return (p.part_id, p.color_id, int(pose.rot_id), tuple(int(v) for v in pose.pos))  # type: ignore[attr-defined]

    by_key = {key(i, model.parts[i].pose): i for i in other}
    anchor = model.parts[first[0]]
    for candidate in sorted(other):
        part = model.parts[candidate]
        if (part.part_id, part.color_id) != (anchor.part_id, anchor.color_id):
            continue
        move = part.pose.compose(anchor.pose.inverse())
        if not _stays_upright(move):
            continue
        matched = [by_key.get(key(i, move.compose(model.parts[i].pose))) for i in first]
        if all(m is not None for m in matched) and len(set(matched)) == len(first):
            return [m for m in matched if m is not None]
    return None


def build_assemblies(model: BuildModel, ops: Sequence[BuildOp], density: Density) -> List[InstructionAssembly]:
    """The main assembly first, then each sub-assembly with every parent listed ahead of its children."""
    found: List[InstructionAssembly] = []
    simple_orders: Dict[str, List[int]] = {}  # sub-assemblies that may be repeated: no nested ones

    def add(assembly_ops: Sequence[BuildOp], title: str, assembly_id: str) -> InstructionAssembly:
        turn = rate_views(model, assembly_ops)[3]
        drafts = _group(model, assembly_ops, turn, density)
        slot = len(found)
        found.append(None)  # type: ignore[arg-type]  # keeps the parent ahead of its sub-assemblies
        steps: List[InstructionStep] = []
        for draft in drafts:
            sub_id, copy_index, instance_order = None, 0, draft.parts
            if draft.group is not None:
                sub_id, copy_index, instance_order = attach(draft.group)
            previous = steps[-1].pressed_from if steps else Side.ABOVE
            steps.append(
                InstructionStep(
                    number=len(steps) + 1,
                    kind=StepKind.ADD_PARTS if draft.group is None else StepKind.ATTACH_SUBASSEMBLY,
                    instance_ids=model.instance_ids(instance_order),
                    lots=[] if draft.group is not None else lots_for(model, draft.parts),
                    pressed_from=draft.side,
                    turn_over=draft.side is not previous,
                    subassembly_id=sub_id,
                    copy_index=copy_index,
                    arrow=draft.arrow,
                    lift_ldu=draft.lift,
                    estimated_visible_share=round(draft.share, 3),
                )
            )
        result = InstructionAssembly(
            id=assembly_id,
            title=title,
            copies=[model.instance_ids(flatten(assembly_ops))],
            camera_quarter_turn=turn,
            steps=steps,
        )
        found[slot] = result
        return result

    def attach(group: AttachGroup) -> Tuple[str, int, List[int]]:
        order = list(flatten(group.ops))
        nested = any(isinstance(op, AttachGroup) for op in group.ops)
        if not nested:
            for known_id, known_order in simple_orders.items():
                matched = _rigid_copy(model, known_order, order)
                if matched is not None:
                    known = next(a for a in found if a is not None and a.id == known_id)
                    known.copies.append(model.instance_ids(matched))
                    return known_id, len(known.copies) - 1, matched
        number = len(found)
        assembly_id = f"sub-{number}"
        add(group.ops, f"Sub-assembly {number}", assembly_id)
        if not nested:
            simple_orders[assembly_id] = order
        return assembly_id, 0, order

    add(ops, "Main model", "main")
    return found


def build_stages(model: BuildModel, main: InstructionAssembly) -> List[InstructionStage]:
    """Split the main assembly into stages that end at a new layer or a joined sub-assembly."""
    by_instance = {p.instance_id: p for p in model.parts.values()}
    ranges: List[List[int]] = []
    start, count = 1, 0
    for idx, step in enumerate(main.steps):
        count += len(step.instance_ids)
        following = main.steps[idx + 1] if idx + 1 < len(main.steps) else None
        if following is None:
            ranges.append([start, step.number, count])
            break
        new_layer = by_instance[following.instance_ids[0]].zmin != by_instance[step.instance_ids[-1]].zmin
        joined = step.kind is StepKind.ATTACH_SUBASSEMBLY
        too_many = count + len(following.instance_ids) > STAGE_MAX_PARTS
        if too_many or (count >= STAGE_MIN_PARTS and (new_layer or joined)):
            ranges.append([start, step.number, count])
            start, count = following.number, 0
    if len(ranges) > 1 and ranges[-1][2] < STAGE_SMALLEST_LAST:
        last = ranges.pop()
        ranges[-1][1] = last[1]
        ranges[-1][2] += last[2]
    return [
        InstructionStage(title=f"Stage {k}", first_step=a, last_step=b, part_count=n)
        for k, (a, b, n) in enumerate(ranges, start=1)
    ]
