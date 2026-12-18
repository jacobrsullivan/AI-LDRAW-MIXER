"""
Brick building instructions: planning, the independent verifier and the shared parts list.

The fixtures are 12 certified models from the 15 December UAT run, chosen to cover aircraft, vehicles,
robots, buildings and furniture, including the models that were hardest to put in a buildable order.
"""

from __future__ import annotations

import ast
import csv
import io
import xml.etree.ElementTree as ET
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Callable, Tuple

import pytest

from mixer_architect.contracts import InventoryInputSnapshot
from mixer_architect.instructions.contracts import (
    MIN_VISIBLE_SHARE,
    Density,
    InstructionError,
    InstructionOptions,
    InstructionPlan,
    Side,
    StepKind,
)
from mixer_architect.instructions.parts_list import count_lots, part_name
from mixer_architect.instructions.service import clean_title, create_instruction_plan
from mixer_architect.inventory_ledger import parse_raw_inventory_counts
from mixer_architect.verification.instruction_plan_verifier import verify_instruction_plan
from mixer_studio_server.routes_inventory import BOMExportRequest, export_bom_endpoint

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = sorted((REPO_ROOT / "tests/fixtures/instruction_corpus").glob("*.mixer.zip"))
DESK = next(p for p in CORPUS if p.name.startswith("38_"))
JET = next(p for p in CORPUS if p.name.startswith("03_"))


@lru_cache(maxsize=None)
def sources(path: Path) -> Tuple[str, str]:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        mpd = next(n for n in names if n.endswith(".mpd"))
        cert = next(n for n in names if n.endswith(".cert.json"))
        return z.read(mpd).decode("utf-8"), z.read(cert).decode("utf-8")


@lru_cache(maxsize=None)
def plan_for(path: Path) -> InstructionPlan:
    return create_instruction_plan(*sources(path), title=path.name)


@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.name.split(".")[0])
def test_every_fixture_gets_a_checked_plan(path: Path) -> None:
    plan = plan_for(path)
    assert plan.checks.passed
    for assembly in plan.assemblies:
        assert assembly.steps[0].pressed_from is Side.ABOVE
        for step in assembly.steps:
            if step.estimated_visible_share < MIN_VISIBLE_SHARE:
                assert step.arrow and step.lift_ldu > 0
    # The reader starts with the biggest piece, not with a small core that a huge "sub-assembly" joins.
    loose = [
        sum(len(s.instance_ids) for s in a.steps if s.kind is StepKind.ADD_PARTS) for a in plan.assemblies
    ]
    assert loose[0] == max(loose)
    assert sum(s.part_count for s in plan.stages) == plan.total_parts


def test_the_robot_keeps_its_two_arms_as_sub_assemblies() -> None:
    """A speed check once tested half-attached sub-assemblies, which made it throw away good orders."""
    robot = plan_for(next(p for p in CORPUS if p.name.startswith("19_")))
    assert [len(a.copies[0]) for a in robot.assemblies[1:]] == [9, 9]


def test_few_new_parts_are_nearly_hidden() -> None:
    plans = [plan_for(p) for p in CORPUS]
    hidden = sum(s.estimated_visible_share < 0.25 for p in plans for a in p.assemblies for s in a.steps)
    assert hidden / sum(p.total_parts for p in plans) <= 0.035


def test_the_same_model_always_gives_the_same_plan() -> None:
    assert create_instruction_plan(*sources(DESK), title=DESK.name).canonical_json() == plan_for(DESK).canonical_json()


@pytest.mark.parametrize("density", list(Density))
def test_density_limits_hold(density: Density) -> None:
    plan = create_instruction_plan(*sources(DESK), options=InstructionOptions(density=density))
    sizes = [len(s.instance_ids) for a in plan.assemblies for s in a.steps if s.kind is StepKind.ADD_PARTS]
    assert max(sizes) <= density.max_parts


# --- A damaged plan must be rejected for the right reason -------------------------------------------------


def _drop_part(plan: InstructionPlan) -> None:
    step = next(s for s in plan.main.steps if len(s.instance_ids) > 1)
    step.instance_ids.pop()


def _repeat_part(plan: InstructionPlan) -> None:
    step = next(s for s in plan.main.steps if any(lot.quantity > 1 for lot in s.lots) and len(s.lots) == 1)
    step.instance_ids[1] = step.instance_ids[0]


def _swap_order(plan: InstructionPlan) -> None:
    steps = plan.main.steps
    steps[1], steps[-1] = steps[-1], steps[1]
    side = Side.ABOVE
    for number, step in enumerate(steps, start=1):
        step.number = number
        step.turn_over = step.pressed_from is not side
        side = step.pressed_from
    for stage in plan.stages:
        stage.part_count = sum(len(s.instance_ids) for s in steps[stage.first_step - 1 : stage.last_step])


def _wrong_digest(plan: InstructionPlan) -> None:
    plan.source.mpd_sha256 = "0" * 64


def _wrong_count(plan: InstructionPlan) -> None:
    plan.main.steps[0].lots[0].quantity += 1


def _wrong_parts_list(plan: InstructionPlan) -> None:
    plan.parts_list[0].quantity += 1


def _lose_turn_over(plan: InstructionPlan) -> None:
    next(s for s in plan.main.steps if s.turn_over).turn_over = False


def _oversize_step(plan: InstructionPlan) -> None:
    a, b = plan.main.steps[0], plan.main.steps[1]
    a.instance_ids = [*a.instance_ids, *b.instance_ids, *plan.main.steps[2].instance_ids]


def _hide_without_arrow(plan: InstructionPlan) -> None:
    step = plan.main.steps[0]
    step.estimated_visible_share = 0.1
    del step.instance_ids[1:]


def _wrong_side(plan: InstructionPlan) -> None:
    # Claim that the last part went in from the other side, with matching turn-over icons.
    step = plan.main.steps[-1]
    step.pressed_from = Side.BELOW if step.pressed_from is Side.ABOVE else Side.ABOVE
    step.turn_over = not step.turn_over


@pytest.mark.parametrize(
    ("damage", "codes"),
    [
        (_drop_part, {"WRONG_COUNT", "MISSING_PART"}),
        (_repeat_part, {"DUPLICATE_PART"}),
        (_swap_order, {"FLOATING_PART", "BLOCKED_PART"}),
        (_wrong_digest, {"SOURCE_MISMATCH"}),
        (_wrong_count, {"WRONG_COUNT"}),
        (_wrong_parts_list, {"WRONG_COUNT"}),
        (_lose_turn_over, {"WRONG_TURN_OVER"}),
        (_oversize_step, {"STEP_TOO_LARGE"}),
        (_hide_without_arrow, {"HIDDEN_PART"}),
        (_wrong_side, {"BLOCKED_PART"}),
    ],
    ids=lambda v: getattr(v, "__name__", "").strip("_") or None,
)
def test_damaged_plans_are_rejected(damage: Callable[[InstructionPlan], None], codes: set[str]) -> None:
    plan = plan_for(DESK).model_copy(deep=True)
    if damage is _drop_part:
        # Remove the part from its assembly too, so only the model itself reveals that it is gone.
        step = next(s for s in plan.main.steps if len(s.instance_ids) > 1)
        plan.main.copies[0].remove(step.instance_ids[-1])
        plan.stages[0].part_count -= 1
    damage(plan)
    checks = verify_instruction_plan(plan, *sources(DESK))
    assert not checks.passed
    assert checks.messages[0].split(":")[0] in codes, checks.messages


def test_a_loose_joint_is_rejected_by_the_kernel_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the planner and the geometry checks were both fooled, the kernel still has the last word."""
    from mixer_architect.verification import instruction_plan_verifier as verifier

    plan = plan_for(DESK).model_copy(deep=True)
    _swap_order(plan)
    monkeypatch.setattr(verifier, "_check_order", lambda *a, **k: None)
    checks = verify_instruction_plan(plan, *sources(DESK))
    assert checks.messages[0].startswith("KERNEL_REJECTED")


def test_verifier_does_not_import_the_planner() -> None:
    path = REPO_ROOT / "src/mixer_architect/verification/instruction_plan_verifier.py"
    modules = [
        node.module for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(node, ast.ImportFrom)
    ]
    ours = {m for m in modules if m and m.startswith("mixer_architect")}
    assert ours == {"mixer_architect.instructions.contracts", "mixer_architect.scene_reconstructor"}


# --- Sources that cannot have instructions ----------------------------------------------------------------


def test_a_certificate_from_another_model_is_refused() -> None:
    with pytest.raises(InstructionError) as err:
        create_instruction_plan(sources(DESK)[0], sources(JET)[1])
    assert err.value.code == "MODEL_CERTIFICATE_MISMATCH"


def test_an_unreadable_certificate_is_refused() -> None:
    with pytest.raises(InstructionError) as err:
        create_instruction_plan(sources(DESK)[0], "{}")
    assert err.value.code == "INVALID_CERTIFICATE"


def test_titles_are_made_from_file_names() -> None:
    assert clean_title("38_mahogany_study_desk.mixer.zip") == "38 mahogany study desk"
    assert clean_title("red  biplane.mpd") == "Red biplane"
    assert clean_title("  ") == "Brick model"


# --- Parts list ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.name.split(".")[0])
def test_booklet_xml_csv_and_model_agree(path: Path) -> None:
    mpd, _ = sources(path)
    model = count_lots(mpd)
    rows = plan_for(path).parts_list
    assert {(r.part_id, r.color_id): r.quantity for r in rows} == model

    xml_out = export_bom_endpoint(BOMExportRequest(format="BRICKLINK_XML", mpd_text=mpd))
    items = ET.fromstring(xml_out["content"]).findall("ITEM")
    listed = {
        (i.findtext("ITEMID"), int(i.findtext("COLOR") or -1)): int(i.findtext("MINQTY") or 0) for i in items
    }
    assert listed == {
        (r.bricklink_part_id, -1 if r.bricklink_color_id is None else r.bricklink_color_id): r.quantity for r in rows
    }

    csv_out = export_bom_endpoint(BOMExportRequest(format="REBRICKABLE_CSV", mpd_text=mpd))
    table = list(csv.DictReader(io.StringIO(csv_out["content"])))
    assert sum(int(t["Quantity"]) for t in table) == sum(model.values()) == xml_out["total_pieces"]
    assert len(table) == len(model)


@pytest.mark.parametrize(
    ("ldraw", "bricklink"), [("3070b", "3070"), ("3069b", "3069"), ("3040b", "3040"), ("59900", "4589b")]
)
def test_parts_export_under_their_bricklink_number_and_read_back(ldraw: str, bricklink: str) -> None:
    out = export_bom_endpoint(
        BOMExportRequest(export_kind="CUSTOM_ITEMS", items=[{"part_id": ldraw, "color_id": 4, "quantity": 2}])
    )
    assert ET.fromstring(out["content"]).findtext("ITEM/ITEMID") == bricklink
    snapshot = InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="BRICKLINK_XML", raw_payload=out["content"])
    assert parse_raw_inventory_counts(snapshot) == {f"{ldraw}:4": 2}


def test_names_follow_redirects(official_ldraw_dir: Path) -> None:
    assert part_name("3023") == "Plate 1 x 2"
    assert part_name("3001") == "Brick 2 x 4"


def test_names_work_without_the_library(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LDRAW_DIR", "")
    assert part_name("3001") == "Brick 2 x 4"


def test_owned_quantities_are_kept_for_kit_mode() -> None:
    from mixer_architect.instructions.parts_list import owned_from_bundle_json, parts_list_rows

    rows = parts_list_rows({("3001", 4): 3, ("3003", 4): 1}, owned={"3001.dat:4": 2})
    assert {r.part_id: r.owned_quantity for r in rows} == {"3001": 2, "3003": 0}
    bundle_json = '{"inventory_ledger": {"mode": "FINITE_COLORED", "supplied": {"3001.dat:4": 2, "3023:15": 5}}}'
    assert owned_from_bundle_json(bundle_json) == {"3001:4": 2, "3023:15": 5}
    assert owned_from_bundle_json('{"inventory_ledger": {"mode": "OPEN_CATALOG", "supplied": {}}}') is None


def test_promote_largest_breaks_loose_ties_toward_higher_total_count() -> None:
    from mixer_architect.instructions.sequencer import AttachGroup, PlacePart, promote_largest

    # Core has 2 loose parts; sub-assembly also has 2 loose parts plus an inner 2-part sub-assembly (4 > 2 total).
    inner = AttachGroup((PlacePart(5, Side.ABOVE), PlacePart(6, Side.ABOVE)), Side.ABOVE)
    bigger_sub = AttachGroup((PlacePart(3, Side.ABOVE), PlacePart(4, Side.ABOVE), inner), Side.ABOVE)
    ops = (PlacePart(1, Side.ABOVE), PlacePart(2, Side.ABOVE), bigger_sub)
    promoted = promote_largest(ops)
    assert [p.part for p in promoted if isinstance(p, PlacePart)] == [3, 4]
