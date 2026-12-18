"""
Export a plan as an ordinary stepped LDraw file for LPub3D or BrickLink Studio.

This is a copy for editing, not the certified `.mpd`. Only `0 STEP` and `0 ROTSTEP x y z ABS` are used:
tools disagree about the other rotation modes. Sub-assemblies become submodels in world coordinates.
"""

from __future__ import annotations

from typing import List

from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.instructions.contracts import InstructionAssembly, InstructionPlan, Side, StepKind
from mixer_architect.instructions.visibility import CAMERA_ELEVATION_DEG

_IDENTITY = "0 0 0 1 0 0 0 1 0 0 0 1"


def _number(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def to_stepped_mpd(plan: InstructionPlan, mpd_text: str) -> str:
    leaves, _ = parse_mpd_world_instances(mpd_text, default_parent_color=15)
    lines = {}
    for leaf in leaves:
        at = leaf.world_t_exact or leaf.world_t_rounded
        rotation = [v for row in (leaf.world_R_exact or leaf.world_R_rounded) for v in row]
        numbers = " ".join(_number(float(v)) for v in (*at, *rotation))
        lines[leaf.brick_instance_id] = f"1 {leaf.resolved_color_id} {numbers} {leaf.part_id}.dat"

    def submodel(assembly_id: str, copy_index: int) -> str:
        # Copies sit at different places, so each one is its own submodel in world coordinates.
        return f"{assembly_id}.ldr" if copy_index == 0 else f"{assembly_id}-copy-{copy_index + 1}.ldr"

    def block(assembly: InstructionAssembly, copy_index: int, name: str) -> List[str]:
        where = dict(zip(assembly.copies[0], assembly.copies[copy_index]))
        out = [f"0 FILE {name}", f"0 {plan.title if assembly.id == 'main' else assembly.title}", f"0 Name: {name}"]
        if assembly.id == "main":
            out.append("0 // Instruction copy. Not the certified model file.")
        side = None
        for step in assembly.steps:
            if step.kind is StepKind.ATTACH_SUBASSEMBLY:
                out.append(f"1 16 {_IDENTITY} {submodel(str(step.subassembly_id), step.copy_index)}")
            else:
                out.extend(lines[where[i]] for i in step.instance_ids)
            if step.pressed_from is not side or step.number == 1:
                side = step.pressed_from
                tilt = CAMERA_ELEVATION_DEG if side is Side.ABOVE else CAMERA_ELEVATION_DEG - 180
                turn = 35 + 90 * assembly.camera_quarter_turn
                out.append(f"0 ROTSTEP {_number(tilt)} {_number(turn % 360)} 0 ABS")
            else:
                out.append("0 STEP")
        out.append("0 NOFILE")
        return out

    text: List[str] = block(plan.main, 0, "main.ldr")
    for assembly in plan.assemblies[1:]:
        for copy_index in range(assembly.repeat_count):
            text.extend(["", *block(assembly, copy_index, submodel(assembly.id, copy_index))])
    return "\n".join(text) + "\n"
