"""
`InstructionPlan`: the artifact that says how a person builds a certified model.

It is separate from the certified `.mpd` on purpose: adding `0 STEP` lines would change the sealed bytes.
The same inputs always give byte-identical JSON (`canonical_json`): no clock, no random values.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

INSTRUCTION_PLAN_SCHEMA_VERSION = "1.0"
INSTRUCTION_PLANNER_VERSION = "1.0"
MAX_INSTRUCTION_PARTS = 300

# A new part below this visible share must have its own step or an arrow showing it lifted away.
MIN_VISIBLE_SHARE = 0.35


class InstructionError(ValueError):
    """No booklet can be produced. `code` is stable; the message is written for the user."""

    def __init__(self, code: str, message: str, instance_ids: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.instance_ids = list(instance_ids or [])


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Density(str, Enum):
    BEGINNER = "beginner"
    STANDARD = "standard"
    EXPERT = "expert"

    @property
    def max_parts(self) -> int:
        return {"beginner": 2, "standard": 4, "expert": 8}[self.value]

    @property
    def max_lots(self) -> int:
        return {"beginner": 2, "standard": 3, "expert": 4}[self.value]


class PageSize(str, Enum):
    A4 = "a4"
    LETTER = "letter"


class Theme(str, Enum):
    SCREEN = "screen"
    PRINT = "print"


class StepKind(str, Enum):
    ADD_PARTS = "ADD_PARTS"
    ATTACH_SUBASSEMBLY = "ATTACH_SUBASSEMBLY"


class Side(str, Enum):
    ABOVE = "ABOVE"
    BELOW = "BELOW"


class Support(str, Enum):
    """What the kernel check assumed was holding the model while it was built."""

    HELD = "held"  # only the first part is held; everything else hangs from it
    HELD_ON_TABLE = "held_on_table"  # as above, and the bottom course may rest on the table


class InstructionOptions(_Strict):
    density: Density = Density.STANDARD
    page_size: PageSize = PageSize.A4
    theme: Theme = Theme.SCREEN


class InstructionSource(_Strict):
    mpd_sha256: str
    certificate_sha256: str
    scene_revision: str


class InstructionLot(_Strict):
    part_id: str
    color_id: int
    quantity: int = Field(ge=1)


class InstructionStep(_Strict):
    number: int = Field(ge=1)
    kind: StepKind
    instance_ids: List[str] = Field(min_length=1, description="Brick instance IDs from the .mpd, in building order")
    lots: List[InstructionLot] = Field(default_factory=list, description="Loose parts to collect for this step")
    pressed_from: Side
    turn_over: bool = False
    subassembly_id: Optional[str] = None
    copy_index: int = Field(default=0, ge=0)
    arrow: bool = Field(default=False, description="Draw the new parts lifted away, with an arrow to their place")
    lift_ldu: int = Field(default=0, ge=0)
    estimated_visible_share: float = Field(default=1.0, ge=0.0, le=1.0)
    notes: List[str] = Field(default_factory=list)


class InstructionAssembly(_Strict):
    id: str
    title: str
    copies: List[List[str]] = Field(
        min_length=1,
        description="One list of instance IDs per identical copy, all in the same order. The first copy is drawn.",
    )
    camera_quarter_turn: int = Field(ge=0, le=3)
    steps: List[InstructionStep] = Field(min_length=1)

    @property
    def repeat_count(self) -> int:
        return len(self.copies)


class InstructionStage(_Strict):
    title: str
    first_step: int = Field(ge=1)
    last_step: int = Field(ge=1)
    part_count: int = Field(ge=0)


class PartsListRow(_Strict):
    part_id: str
    color_id: int
    quantity: int = Field(ge=1)
    name: str
    category: str
    color_name: str
    color_hex: str
    length_studs: Optional[int] = None
    bricklink_part_id: str
    bricklink_part_status: str = Field(description="confirmed | assumed_same_number | unresolved")
    bricklink_color_id: Optional[int] = None
    owned_quantity: Optional[int] = None


class PlanChecks(_Strict):
    passed: bool = False
    verifier_version: str = ""
    messages: List[str] = Field(default_factory=list)


class InstructionPlan(_Strict):
    schema_version: str = INSTRUCTION_PLAN_SCHEMA_VERSION
    planner_version: str = INSTRUCTION_PLANNER_VERSION
    title: str = "Brick model"
    source: InstructionSource
    options: InstructionOptions
    total_parts: int = Field(ge=1)
    main_support: Support = Support.HELD
    assemblies: List[InstructionAssembly] = Field(min_length=1, description="The main assembly, then each sub-assembly")
    stages: List[InstructionStage] = Field(min_length=1)
    parts_list: List[PartsListRow] = Field(min_length=1)
    checks: PlanChecks = Field(default_factory=PlanChecks)

    @property
    def main(self) -> InstructionAssembly:
        return self.assemblies[0]

    def assembly(self, assembly_id: str) -> InstructionAssembly:
        for a in self.assemblies:
            if a.id == assembly_id:
                return a
        raise KeyError(assembly_id)

    def canonical_json(self) -> str:
        payload: Dict[str, Any] = self.model_dump(mode="json")
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
