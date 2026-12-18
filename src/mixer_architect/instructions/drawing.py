"""
Drawing jobs: exactly what the Studio must draw for a booklet, with every camera, frame and scale decided here.

All vectors are in LDraw coordinates (-Y up). The Studio places the bricks in the same raw coordinates and
uses the camera as given, so a picture can never come out as a mirror image of the model.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Literal, Optional, Sequence, Tuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.instructions.build_model import Box
from mixer_architect.instructions.contracts import (
    MIN_VISIBLE_SHARE,
    InstructionAssembly,
    InstructionPlan,
    PageSize,
    Side,
    StepKind,
)
from mixer_architect.instructions.visibility import View
from mixer_architect.inventory_ledger import load_color_crosswalk

PIXELS_PER_INCH = 300
PAGE_MM: Dict[PageSize, Tuple[float, float]] = {PageSize.A4: (297.0, 210.0), PageSize.LETTER: (279.4, 215.9)}
MARGIN_MM = 10.0
COLUMN_GAP_MM = 9.0

PART_MM_PER_LDU = 0.18  # 45% of real size, measured on official booklets
MODEL_MAX_MM_PER_LDU = 0.36
PART_MAX_WIDTH_MM = 34.0
_FRAME_FILL = 0.94
_SMALLEST_TWO_UP_MM_PER_LDU = 0.15
_ONE_UP_MUST_GAIN = 1.2

HIGHLIGHTS = {"red": "#E3000F", "yellow": "#FFC400", "green": "#00A650"}

Vec3 = Tuple[float, float, float]


class _Job(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CameraSpec(_Job):
    right: Vec3
    up: Vec3
    toward: Vec3
    center: Vec3


class ArrowSpec(_Job):
    start: Vec3
    end: Vec3


class ImageJob(_Job):
    id: str
    kind: Literal["step", "assembly", "part"]
    camera: CameraSpec
    mm_per_ldu: float
    width_mm: float
    height_mm: float
    assembly_id: Optional[str] = None
    before: int = Field(default=0, description="Bricks already in place, counted along the assembly's order")
    new: int = Field(default=0, description="Bricks added in this step")
    is_subassembly: bool = False
    lift: Vec3 = (0.0, 0.0, 0.0)
    arrow: Optional[ArrowSpec] = None
    part_id: Optional[str] = None
    color_id: Optional[int] = None


class BrickPlacement(_Job):
    part_id: str
    color_id: int
    position: Vec3
    rotation: List[float] = Field(min_length=9, max_length=9)


class DrawingSpec(_Job):
    pixels_per_inch: int = PIXELS_PER_INCH
    min_visible_share: float = MIN_VISIBLE_SHARE
    highlight: str
    bricks: Dict[str, BrickPlacement]
    orders: Dict[str, List[str]]
    images: List[ImageJob]
    frames: Dict[str, str] = Field(description="Assembly ID to page layout: two_up, one_up or sub")

    def job(self, image_id: str) -> Optional[ImageJob]:
        return next((j for j in self.images if j.id == image_id), None)


def step_image_id(assembly_id: str, number: int) -> str:
    return f"step-{assembly_id}-{number}"


def assembly_image_id(assembly_id: str) -> str:
    return f"assembly-{assembly_id}"


def part_image_id(part_id: str, color_id: int) -> str:
    return f"part-{part_id}-{color_id}"


def frame_sizes(page: PageSize) -> Dict[str, Tuple[float, float]]:
    inner = PAGE_MM[page][0] - 2 * MARGIN_MM
    column = (inner - COLUMN_GAP_MM) / 2
    return {"two_up": (column, 128.0), "one_up": (inner, 128.0), "sub": (column - 5.0, 98.0), "cover": (inner, 140.0)}


def _to_ldraw(v: Sequence[float]) -> Vec3:
    return (round(float(v[0]), 6), round(-float(v[2]), 6), round(float(v[1]), 6))


def _extent(boxes: Iterable[Box], view: View) -> Tuple[float, float, float, float]:
    corners = np.array([[b[i], b[j], b[k]] for b in boxes for i in (0, 3) for j in (1, 4) for k in (2, 5)], float)
    x, y = corners @ view.right, corners @ view.up
    return float(x.min()), float(x.max()), float(y.min()), float(y.max())


def _shifted(boxes: Iterable[Box], dz: int) -> List[Box]:
    return [(b[0], b[1], b[2] + dz, b[3], b[4], b[5] + dz) for b in boxes]


def _lift_dz(side: Side, lift: int) -> int:
    return lift if side is Side.ABOVE else -lift


class _Framing:
    """One scale for a whole assembly, and one fixed centre for each side it is drawn from."""

    def __init__(self, assembly: InstructionAssembly, boxes: Dict[str, List[Box]]) -> None:
        order = [i for s in assembly.steps for i in s.instance_ids]
        everything = [b for i in order for b in boxes[i]]
        self.views: Dict[Side, View] = {}
        self.extents: Dict[Side, Tuple[float, float, float, float]] = {}
        for side in (Side.ABOVE, Side.BELOW):
            if side is Side.BELOW and not any(s.pressed_from is side for s in assembly.steps):
                continue
            view = View(everything, assembly.camera_quarter_turn, side)
            drawn = list(everything)
            for s in assembly.steps:
                if s.arrow and s.pressed_from is side:
                    moving = [b for i in s.instance_ids for b in boxes[i]]
                    drawn += _shifted(moving, _lift_dz(side, s.lift_ldu))
            self.views[side] = view
            self.extents[side] = _extent(drawn, view)

    def scale_for(self, frame: Tuple[float, float]) -> float:
        fits = [
            min(frame[0] * _FRAME_FILL / max(1.0, x1 - x0), frame[1] * _FRAME_FILL / max(1.0, y1 - y0))
            for x0, x1, y0, y1 in self.extents.values()
        ]
        return round(min(MODEL_MAX_MM_PER_LDU, *fits), 5)

    def camera(self, side: Side) -> CameraSpec:
        view, (x0, x1, y0, y1) = self.views[side], self.extents[side]
        center = view.right * ((x0 + x1) / 2) + view.up * ((y0 + y1) / 2)
        return CameraSpec(
            right=_to_ldraw(view.right), up=_to_ldraw(view.up), toward=_to_ldraw(view.toward), center=_to_ldraw(center)
        )


def choose_highlight(color_counts: Dict[int, int]) -> str:
    """The outline colour that stands out best from the model's own colours."""
    colors = load_color_crosswalk()[0]

    def distance(hex_a: str, rgb_b: Tuple[int, int, int]) -> float:
        a = np.array([int(hex_a[k : k + 2], 16) for k in (1, 3, 5)], float)
        return float(np.linalg.norm((a - np.array(rgb_b, float)) * np.array([0.55, 0.77, 0.33])))

    total = sum(color_counts.values())

    def score(name: str) -> Tuple[float, str]:
        close = sum(n for c, n in color_counts.items() if c in colors and distance(HIGHLIGHTS[name], colors[c].srgb) < 75)
        return (close / max(1, total), {"red": "0", "green": "1", "yellow": "2"}[name])

    return HIGHLIGHTS[min(HIGHLIGHTS, key=score)]


def build_drawing_spec(plan: InstructionPlan, mpd_text: str) -> DrawingSpec:
    from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict

    scene = reconstruct_assembly_from_mpd_strict(mpd_text)
    boxes: Dict[str, List[Box]] = {}
    for tb_id, part in scene.assembly.placed_parts.items():
        boxes[scene.tb_iid_to_leaf[tb_id]] = [
            (b.xmin, b.ymin, b.zmin - scene.z_datum_shift_ldu, b.xmax, b.ymax, b.zmax - scene.z_datum_shift_ldu)
            for b in part.world_boxes
        ]
    leaves, _ = parse_mpd_world_instances(scene.stamped_mpd_text, default_parent_color=15)
    bricks = {
        leaf.brick_instance_id: BrickPlacement(
            part_id=leaf.part_id.lower(),
            color_id=int(leaf.resolved_color_id),
            position=tuple(float(v) for v in (leaf.world_t_exact or leaf.world_t_rounded)),  # type: ignore[arg-type]
            rotation=[float(v) for row in (leaf.world_R_exact or leaf.world_R_rounded) for v in row],
        )
        for leaf in leaves
    }

    frames = frame_sizes(plan.options.page_size)
    layouts: Dict[str, str] = {}
    images: List[ImageJob] = []
    orders: Dict[str, List[str]] = {}
    for assembly in plan.assemblies:
        framing = _Framing(assembly, boxes)
        layout = "sub"
        if assembly.id == "main":
            two_up, one_up = framing.scale_for(frames["two_up"]), framing.scale_for(frames["one_up"])
            needs_room = two_up < _SMALLEST_TWO_UP_MM_PER_LDU and one_up >= two_up * _ONE_UP_MUST_GAIN
            layout = "one_up" if needs_room else "two_up"
        layouts[assembly.id] = layout
        frame = frames[layout]
        scale = framing.scale_for(frame)
        orders[assembly.id] = [i for s in assembly.steps for i in s.instance_ids]

        before = 0
        for step in assembly.steps:
            side = step.pressed_from
            arrow, lift = None, 0
            if step.arrow:
                lift = _lift_dz(side, step.lift_ldu)
                moving = [b for i in step.instance_ids for b in boxes[i]]
                x = (min(b[0] for b in moving) + max(b[3] for b in moving)) / 2
                y = (min(b[1] for b in moving) + max(b[4] for b in moving)) / 2
                z = min(b[2] for b in moving) if side is Side.ABOVE else max(b[5] for b in moving)
                arrow = ArrowSpec(start=_to_ldraw((x, y, z + lift)), end=_to_ldraw((x, y, z)))
            images.append(
                ImageJob(
                    id=step_image_id(assembly.id, step.number),
                    kind="step",
                    assembly_id=assembly.id,
                    before=before,
                    new=len(step.instance_ids),
                    is_subassembly=(step.kind is StepKind.ATTACH_SUBASSEMBLY),
                    camera=framing.camera(side),
                    mm_per_ldu=scale,
                    width_mm=round(frame[0], 2),
                    height_mm=frame[1],
                    lift=_to_ldraw((0, 0, lift)),
                    arrow=arrow,
                )
            )
            before += len(step.instance_ids)

        finished = frames["cover"] if assembly.id == "main" else (46.0, 30.0)
        images.append(
            ImageJob(
                id=assembly_image_id(assembly.id),
                kind="assembly",
                assembly_id=assembly.id,
                before=before,
                camera=framing.camera(Side.ABOVE),
                mm_per_ldu=framing.scale_for(finished),
                width_mm=round(finished[0], 2),
                height_mm=finished[1],
            )
        )

    part_view = View([(0, 0, 0, 1, 1, 1)], 0, Side.ABOVE)
    part_camera = CameraSpec(
        right=_to_ldraw(part_view.right), up=_to_ldraw(part_view.up), toward=_to_ldraw(part_view.toward), center=(0, 0, 0)
    )
    for row in plan.parts_list:
        images.append(
            ImageJob(
                id=part_image_id(row.part_id, row.color_id),
                kind="part",
                camera=part_camera,
                mm_per_ldu=PART_MM_PER_LDU,
                width_mm=PART_MAX_WIDTH_MM,
                height_mm=PART_MAX_WIDTH_MM,
                part_id=row.part_id,
                color_id=row.color_id,
            )
        )

    color_counts: Dict[int, int] = {}
    for row in plan.parts_list:
        color_counts[row.color_id] = color_counts.get(row.color_id, 0) + row.quantity
    return DrawingSpec(
        highlight=choose_highlight(color_counts), bricks=bricks, orders=orders, images=images, frames=layouts
    )


def expected_pixels(job: ImageJob) -> Tuple[int, int]:
    """Exact size of a step or assembly picture. Part pictures are cropped, so this is their largest size."""
    return (
        int(round(job.width_mm / 25.4 * PIXELS_PER_INCH)),
        int(round(job.height_mm / 25.4 * PIXELS_PER_INCH)),
    )


def attach_steps(plan: InstructionPlan) -> Dict[Tuple[str, int], str]:
    """(assembly, step number) -> sub-assembly joined in that step."""
    out: Dict[Tuple[str, int], str] = {}
    for assembly in plan.assemblies:
        for step in assembly.steps:
            if step.kind is StepKind.ATTACH_SUBASSEMBLY and step.subassembly_id is not None:
                out[(assembly.id, step.number)] = step.subassembly_id
    return out


def drawing_payload(spec: DrawingSpec) -> Dict[str, Any]:
    return spec.model_dump(mode="json")
