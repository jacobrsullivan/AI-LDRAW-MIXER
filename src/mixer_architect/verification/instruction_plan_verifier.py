"""
Independent check of an `InstructionPlan` against the certified model it claims to describe.

This module rebuilds the model from its certificate and replays the order written in the plan. It must never
import the planner (`mixer_architect.instructions.*`, apart from the shared contracts) or `kernel_adapter`,
so a planner mistake cannot hide itself here. Visibility is the one thing taken from the plan: the Studio
measures it on the real part geometry, and the PDF route rejects a step that fails there.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Dict, List, Sequence, Set, Tuple

from mixer_architect.instructions.contracts import (
    INSTRUCTION_PLAN_SCHEMA_VERSION,
    MIN_VISIBLE_SHARE,
    InstructionAssembly,
    InstructionPlan,
    InstructionStep,
    PlanChecks,
    Side,
    StepKind,
    Support,
)
from mixer_architect.scene_reconstructor import (
    reconstruct_assembly_from_certificate_strict,
    reconstruct_assembly_from_mpd_strict,
    reconstruct_execution_trace_from_operations,
)

VERIFIER_VERSION = "1.0"


class _PlanFault(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")


@dataclass(frozen=True, slots=True)
class _Model:
    parts: Dict[str, Any]  # brick instance ID -> placed part from the certificate
    links: Dict[str, Set[str]]


def _load_model(plan: InstructionPlan, mpd_text: str, cert_json_text: str) -> _Model:
    if hashlib.sha256(mpd_text.encode("utf-8")).hexdigest() != plan.source.mpd_sha256:
        raise _PlanFault("SOURCE_MISMATCH", "the plan was made for a different model file")
    if hashlib.sha256(cert_json_text.encode("utf-8")).hexdigest() != plan.source.certificate_sha256:
        raise _PlanFault("SOURCE_MISMATCH", "the plan was made for a different certificate")

    cert = json.loads(cert_json_text)
    certified = reconstruct_assembly_from_certificate_strict(cert).placed_parts
    scene = reconstruct_assembly_from_mpd_strict(mpd_text)
    if scene.scene_revision != plan.source.scene_revision:
        raise _PlanFault("SOURCE_MISMATCH", "the scene revision differs")

    def key(part: Any, drop: int) -> Tuple[Any, ...]:
        x, y, z = part.pose.pos
        return part.part_id, part.color_id, part.pose.rot_id, x, y, z - drop

    names: Dict[Tuple[Any, ...], List[str]] = {}
    for scene_id, part in scene.assembly.placed_parts.items():
        names.setdefault(key(part, scene.z_datum_shift_ldu), []).append(scene.tb_iid_to_leaf[scene_id])
    by_cert_id: Dict[int, str] = {}
    for cert_id in sorted(certified):
        options = names.get(key(certified[cert_id], 0))
        if not options:
            raise _PlanFault("SOURCE_MISMATCH", "the model file and certificate describe different bricks")
        by_cert_id[cert_id] = options.pop()

    links: Dict[str, Set[str]] = {name: set() for name in by_cert_id.values()}
    for side_a, side_b in cert.get("matched_port_pairs") or []:
        a, b = by_cert_id[int(side_a[0])], by_cert_id[int(side_b[0])]
        if a != b:
            links[a].add(b)
            links[b].add(a)
    return _Model(parts={by_cert_id[i]: p for i, p in certified.items()}, links=links)


def _check_coverage(plan: InstructionPlan, model: _Model) -> None:
    used: Counter[str] = Counter()
    total: Counter[Tuple[str, int]] = Counter()
    for assembly in plan.assemblies:
        first = assembly.copies[0]
        for copy in assembly.copies:
            if len(copy) != len(first) or len(set(copy)) != len(copy):
                raise _PlanFault("COPY_MISMATCH", f"{assembly.id}: copies differ in size")
            unknown = [i for i in copy if i not in model.parts]
            if unknown:
                raise _PlanFault("UNKNOWN_PART", f"{assembly.id}: {unknown[0]} is not in the model")
            for a, b in zip(first, copy):
                pa, pb = model.parts[a], model.parts[b]
                if (pa.part_id, pa.color_id) != (pb.part_id, pb.color_id):
                    raise _PlanFault("COPY_MISMATCH", f"{assembly.id}: copies use different parts")
        in_steps: List[str] = []
        for step in assembly.steps:
            in_steps.extend(step.instance_ids)
            if step.kind is not StepKind.ADD_PARTS:
                continue
            unknown = [i for i in step.instance_ids if i not in model.parts]
            if unknown:
                raise _PlanFault("UNKNOWN_PART", f"{assembly.id} step {step.number}: {unknown[0]}")
            counted = Counter((model.parts[i].part_id, model.parts[i].color_id) for i in step.instance_ids)
            listed = Counter({(lot.part_id, lot.color_id): lot.quantity for lot in step.lots})
            if counted != listed or len(step.lots) != len(listed):
                raise _PlanFault("WRONG_COUNT", f"{assembly.id} step {step.number}: the parts box is wrong")
            for lot, quantity in counted.items():
                total[lot] += quantity * len(assembly.copies)
            for copy in assembly.copies:
                where = {a: b for a, b in zip(first, copy)}
                used.update(where.get(i, i) for i in step.instance_ids)
        repeated = [i for i, n in Counter(in_steps).items() if n > 1]
        if repeated:
            raise _PlanFault("DUPLICATE_PART", f"{assembly.id}: {repeated[0]} appears in more than one step")
        if set(in_steps) != set(first):
            raise _PlanFault("MISSING_PART", f"{assembly.id}: its steps do not cover its own parts")

    doubled = [i for i, n in used.items() if n > 1]
    if doubled:
        raise _PlanFault("DUPLICATE_PART", f"{doubled[0]} is added more than once")
    missing = sorted(set(model.parts) - set(used))
    if missing:
        raise _PlanFault("MISSING_PART", f"{len(missing)} bricks are never added, such as {missing[0]}")
    listed_total = Counter({(row.part_id, row.color_id): row.quantity for row in plan.parts_list})
    if len(listed_total) != len(plan.parts_list) or listed_total != total:
        raise _PlanFault("WRONG_COUNT", "the steps do not add up to the parts list")
    if plan.total_parts != len(model.parts) or sum(total.values()) != len(model.parts):
        raise _PlanFault("WRONG_COUNT", "the total number of parts is wrong")


def _check_structure(plan: InstructionPlan) -> None:
    if plan.schema_version != INSTRUCTION_PLAN_SCHEMA_VERSION:
        raise _PlanFault("UNSUPPORTED_PLAN", f"schema version {plan.schema_version}")
    ids = [a.id for a in plan.assemblies]
    if len(set(ids)) != len(ids) or plan.assemblies[0].id != "main" or len(plan.main.copies) != 1:
        raise _PlanFault("BAD_STRUCTURE", "the assemblies are not listed correctly")

    attached: Counter[Tuple[str, int]] = Counter()
    density = plan.options.density
    for assembly in plan.assemblies:
        side = Side.ABOVE
        for number, step in enumerate(assembly.steps, start=1):
            where = f"{assembly.id} step {number}"
            if step.number != number:
                raise _PlanFault("BAD_STRUCTURE", f"{where} is numbered {step.number}")
            if step.turn_over != (step.pressed_from is not side):
                raise _PlanFault("WRONG_TURN_OVER", f"{where}: the turn-over icon does not match the change of side")
            side = step.pressed_from
            if step.kind is StepKind.ADD_PARTS:
                if len(step.instance_ids) > density.max_parts or len(step.lots) > density.max_lots:
                    raise _PlanFault("STEP_TOO_LARGE", f"{where} has too many parts for {density.value} density")
                if step.estimated_visible_share < MIN_VISIBLE_SHARE and len(step.instance_ids) > 1:
                    raise _PlanFault("HIDDEN_PART", f"{where}: a hidden part shares its step with others")
            else:
                if step.subassembly_id not in ids[1:]:
                    raise _PlanFault("BAD_STRUCTURE", f"{where} attaches an unknown sub-assembly")
                sub = plan.assembly(str(step.subassembly_id))
                if step.copy_index >= len(sub.copies) or sub.copies[step.copy_index] != step.instance_ids:
                    raise _PlanFault("BAD_STRUCTURE", f"{where} does not match sub-assembly {sub.id}")
                if step.lots:
                    raise _PlanFault("WRONG_COUNT", f"{where}: a finished sub-assembly needs no loose parts")
                if ids.index(sub.id) <= ids.index(assembly.id):
                    raise _PlanFault("BAD_STRUCTURE", f"{where}: sub-assemblies are nested in a loop")
                attached[(sub.id, step.copy_index)] += 1
            if step.estimated_visible_share < MIN_VISIBLE_SHARE and not (step.arrow and step.lift_ldu > 0):
                raise _PlanFault("HIDDEN_PART", f"{where}: a hidden part has no arrow")
    expected = {(a.id, k) for a in plan.assemblies[1:] for k in range(len(a.copies))}
    if set(attached) != expected or any(n != 1 for n in attached.values()):
        raise _PlanFault("BAD_STRUCTURE", "every sub-assembly must be attached exactly once")

    next_step = 1
    for stage in plan.stages:
        if stage.first_step != next_step or stage.last_step < stage.first_step:
            raise _PlanFault("BAD_STRUCTURE", "the stages do not cover the main steps in order")
        count = sum(len(s.instance_ids) for s in plan.main.steps[stage.first_step - 1 : stage.last_step])
        if count != stage.part_count:
            raise _PlanFault("WRONG_COUNT", f"{stage.title} has the wrong number of parts")
        next_step = stage.last_step + 1
    if next_step != len(plan.main.steps) + 1:
        raise _PlanFault("BAD_STRUCTURE", "the stages do not cover the main steps in order")


def _path_is_clear(model: _Model, moving: Sequence[str], placed: Set[str], side: Side) -> bool:
    for m in moving:
        for p in model.parts[m].world_boxes:
            for other in placed:
                for q in model.parts[other].world_boxes:
                    if p.xmin < q.xmax and p.xmax > q.xmin and p.ymin < q.ymax and p.ymax > q.ymin:
                        if (q.zmax > p.zmin) if side is Side.ABOVE else (q.zmin < p.zmax):
                            return False
    return True


def _check_order(model: _Model, assembly: InstructionAssembly, copy: Sequence[str]) -> None:
    """Every part must touch what is already built and have a clear way in from the stated side."""
    where = dict(zip(assembly.copies[0], copy))
    placed: Set[str] = set()
    for step in assembly.steps:
        moving = [where[i] for i in step.instance_ids]
        units = [[i] for i in moving] if step.kind is StepKind.ADD_PARTS else [moving]
        for unit in units:
            if placed and not any(model.links[i] & placed for i in unit):
                raise _PlanFault("FLOATING_PART", f"{assembly.id} step {step.number}: {unit[0]} touches nothing yet")
            if not _path_is_clear(model, unit, placed, step.pressed_from):
                raise _PlanFault(
                    "BLOCKED_PART",
                    f"{assembly.id} step {step.number}: {unit[0]} cannot go in from {step.pressed_from.value.lower()}",
                )
            placed |= set(unit)


def _check_with_kernel(
    model: _Model, assembly: InstructionAssembly, copy: Sequence[str], support: Support, kernel: Any
) -> None:
    """Replay the written order. The first part is held; on request the bottom course may rest on the table."""
    from topo_brick.api import AssemblyState

    where = dict(zip(assembly.copies[0], copy))
    order = [where[i] for step in assembly.steps for i in step.instance_ids]
    if len(order) < 2:
        return
    number = {name: k for k, name in enumerate(order)}
    held = {order[0]}
    if support is Support.HELD_ON_TABLE:
        held |= {i for i in order if model.parts[i].is_grounded}

    def placement(name: str, grounded: bool) -> Dict[str, Any]:
        part = model.parts[name]
        return {
            "op_type": "PLACE_PART",
            "instance_ids": [number[name]],
            "part_id": part.part_id,
            "rot_id": part.pose.rot_id,
            "pos": list(part.pose.pos),
            "is_grounded": grounded,
        }

    operations: List[Dict[str, Any]] = []
    for step in assembly.steps:
        names = [where[i] for i in step.instance_ids]
        if step.kind is StepKind.ADD_PARTS:
            operations.extend(placement(n, n in held) for n in names)
        else:
            operations.append(
                {
                    "op_type": "PLACE_SUBASSEMBLY",
                    "instance_ids": [number[n] for n in names],
                    "rot_id": 0,
                    "pos": [0, 0, 0],
                    "is_grounded": bool(held.intersection(names)),
                    "subtrace": [placement(n, n == names[0]) for n in names],
                }
            )

    state = AssemblyState()
    placed_parts = []
    for name in order:
        part = model.parts[name]
        state._next_instance_id = number[name]
        state.place_root_part(part.part_id, part.pose, is_grounded=name in held, color_id=part.color_id)
        placed_parts.append({**placement(name, name in held), "instance_id": number[name]})
    trace = reconstruct_execution_trace_from_operations(operations, placed_parts)
    result = kernel.certify(state, verify_prefix=True, verify_insertion=True, execution_trace=trace)
    if not result.overall_certified:
        bad = result.prefix_mechanics.first_unstable_step
        raise _PlanFault("KERNEL_REJECTED", f"{assembly.id}: the order does not hold together (operation {bad})")


def steps_needing_arrows(plan: InstructionPlan, measured: Dict[Tuple[str, int], float]) -> List[InstructionStep]:
    """Steps whose measured visibility is under the limit and that have no arrow."""
    return [
        step
        for assembly in plan.assemblies
        for step in assembly.steps
        if measured.get((assembly.id, step.number), 1.0) < MIN_VISIBLE_SHARE and not step.arrow
    ]


def verify_instruction_plan(plan: InstructionPlan, mpd_text: str, cert_json_text: str) -> PlanChecks:
    """Run every check. A plan that fails any of them must never become a booklet."""
    from topo_brick.api import TopoBrickKernel

    try:
        _check_structure(plan)
        model = _load_model(plan, mpd_text, cert_json_text)
        _check_coverage(plan, model)
        kernel = TopoBrickKernel()
        for assembly in plan.assemblies:
            support = plan.main_support if assembly.id == "main" else Support.HELD
            for copy in assembly.copies:
                _check_order(model, assembly, copy)
                _check_with_kernel(model, assembly, copy, support, kernel)
    except _PlanFault as fault:
        return PlanChecks(passed=False, verifier_version=VERIFIER_VERSION, messages=[str(fault)])
    except (ValueError, KeyError, TypeError) as exc:
        return PlanChecks(passed=False, verifier_version=VERIFIER_VERSION, messages=[f"UNREADABLE_SOURCE: {exc}"])
    return PlanChecks(
        passed=True,
        verifier_version=VERIFIER_VERSION,
        messages=[
            f"{len(model.parts)} parts, each added once",
            "Every part attaches to what is already built and has a clear way in",
            "The kernel accepted the order of every assembly and every join",
        ],
    )
