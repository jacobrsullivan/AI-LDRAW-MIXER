"""Make a checked `InstructionPlan` from a certified model. Fails closed: no checked plan, no booklet."""

from __future__ import annotations

import re
from typing import Mapping, Optional

from mixer_architect.instructions.build_model import load_build_model
from mixer_architect.instructions.contracts import (
    InstructionError,
    InstructionOptions,
    InstructionPlan,
    InstructionSource,
)
from mixer_architect.instructions.held_certifier import HeldAssemblyCertifier
from mixer_architect.instructions.parts_list import parts_list_rows
from mixer_architect.instructions.sequencer import find_build_order
from mixer_architect.instructions.step_grouping import build_assemblies, build_stages, rate_views
from mixer_architect.verification.instruction_plan_verifier import verify_instruction_plan

MAX_TITLE_CHARS = 60


def clean_title(raw: Optional[str]) -> str:
    """A cover title from a file name or a typed title."""
    text = re.sub(r"\.(mixer\.zip|mpd|ldr)$", "", (raw or "").strip(), flags=re.I)
    text = re.sub(r"[_\s]+", " ", "".join(c for c in text if c.isprintable())).strip()
    if not text:
        return "Brick model"
    text = text[:MAX_TITLE_CHARS].rstrip()
    return text[0].upper() + text[1:]


def create_instruction_plan(
    mpd_text: str,
    cert_json_text: str,
    *,
    options: Optional[InstructionOptions] = None,
    title: Optional[str] = None,
    owned: Optional[Mapping[str, int]] = None,
) -> InstructionPlan:
    eff_options = options or InstructionOptions()
    model = load_build_model(mpd_text, cert_json_text)
    order = find_build_order(
        model, HeldAssemblyCertifier(model), count_hidden=lambda ops: rate_views(model, ops)[0]
    )
    assemblies = build_assemblies(model, order.ops, eff_options.density)
    lots: dict[tuple[str, int], int] = {}
    for part in model.parts.values():
        lots[(part.part_id, part.color_id)] = lots.get((part.part_id, part.color_id), 0) + 1

    plan = InstructionPlan(
        title=clean_title(title),
        source=InstructionSource(
            mpd_sha256=model.mpd_sha256,
            certificate_sha256=model.certificate_sha256,
            scene_revision=model.scene_revision,
        ),
        options=eff_options,
        total_parts=len(model.parts),
        main_support=order.main_support,
        assemblies=assemblies,
        stages=build_stages(model, assemblies[0]),
        parts_list=parts_list_rows(lots, owned),
    )
    checks = verify_instruction_plan(plan, mpd_text, cert_json_text)
    if not checks.passed:
        raise InstructionError("PLAN_REJECTED", f"The instructions failed their own check. {' '.join(checks.messages)}")
    return plan.model_copy(update={"checks": checks})
