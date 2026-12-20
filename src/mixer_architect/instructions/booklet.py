"""
Lay out a checked plan and its drawn pictures as a PDF (Typst).

Text, numbers and boxes are real PDF content; only model and part pictures are images. The same plan and
pictures always give the same bytes: no date, a fixed timestamp and only the packaged font.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from PIL import Image

from mixer_architect.instructions.contracts import (
    InstructionAssembly,
    InstructionError,
    InstructionPlan,
    InstructionStep,
    StepKind,
    Support,
)
from mixer_architect.instructions.drawing import (
    COLUMN_GAP_MM,
    MARGIN_MM,
    PAGE_MM,
    PIXELS_PER_INCH,
    DrawingSpec,
    assembly_image_id,
    part_image_id,
    step_image_id,
)

_ASSETS = Path(__file__).resolve().parent.parent / "assets" / "instructions"
_TURN_OVER_ICON_MM = 18.0
_QUANTITY_MM = 12.0
_FIXED_TIME = datetime(2000, 1, 1, tzinfo=timezone.utc)
_ALLOWED_IMAGE_SUFFIXES = {".png", ".webp", ".jpg", ".jpeg"}


def _normalized_image_ext(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".jpeg":
        return ".jpg"
    return suf if suf in _ALLOWED_IMAGE_SUFFIXES else ".png"



def _plural(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


class _Booklet:
    def __init__(self, plan: InstructionPlan, spec: DrawingSpec, images: Mapping[str, Path]) -> None:
        self.plan = plan
        self.spec = spec
        self.images = images
        self.rows = {(r.part_id, r.color_id): r for r in plan.parts_list}
        self.titles = self._display_titles()
        self.built = 0

    def _display_titles(self) -> Dict[str, str]:
        """Number sub-assemblies in the order the reader actually builds them (inner before outer)."""
        titles: Dict[str, str] = {"main": self.plan.main.title}
        order: List[str] = []

        def visit(assembly: InstructionAssembly) -> None:
            if assembly.id != "main":
                for s in assembly.steps:
                    if s.kind is StepKind.ATTACH_SUBASSEMBLY and s.copy_index == 0:
                        visit(self.plan.assembly(str(s.subassembly_id)))
                if assembly.id not in titles:
                    order.append(assembly.id)
                    titles[assembly.id] = f"Sub-assembly {len(order)}"
                return
            for s in assembly.steps:
                if s.kind is StepKind.ATTACH_SUBASSEMBLY and s.copy_index == 0:
                    visit(self.plan.assembly(str(s.subassembly_id)))

        visit(self.plan.main)
        for a in self.plan.assemblies:
            titles.setdefault(a.id, a.title)
        return titles

    def _file(self, image_id: str) -> str:
        if image_id not in self.images:
            raise InstructionError("MISSING_PICTURE", f"The picture {image_id} has not been drawn.")
        ext = _normalized_image_ext(self.images[image_id])
        return f"images/{image_id}{ext}"

    def _width_mm(self, image_id: str) -> float:
        with Image.open(self.images[image_id]) as im:
            return round(im.width / PIXELS_PER_INCH * 25.4, 2)

    def _part(self, part_id: str, color_id: int, quantity: int) -> Dict[str, Any]:
        row = self.rows[(part_id, color_id)]
        image_id = part_image_id(part_id, color_id)
        return {
            "image": self._file(image_id),
            "width_mm": self._width_mm(image_id),
            "quantity": quantity,
            "length_studs": row.length_studs,
            "alt": f"{quantity} x {row.color_name} {row.name}",
        }

    def _step(self, assembly: InstructionAssembly, step: InstructionStep) -> Dict[str, Any]:
        image_id = step_image_id(assembly.id, step.number)
        job = self.spec.job(image_id)
        assert job is not None
        attach = None
        if step.kind is StepKind.ATTACH_SUBASSEMBLY:
            sub = str(step.subassembly_id)
            attach = {"image": self._file(assembly_image_id(sub)), "alt": self.titles[sub]}
            what = f"Attach {self.titles[sub].lower()}"
        else:
            lots = [f"{lot.quantity} {self._lot_name(lot.part_id, lot.color_id)}" for lot in step.lots]
            what = "Add " + ", ".join(lots)
        where = "from above" if step.pressed_from.value == "ABOVE" else "with the model turned over"
        label = f"Step {step.number}" if assembly.id == "main" else f"{self.titles[assembly.id]}, step {step.number}"
        turn = "Turn the model over. " if step.turn_over else ""
        return {
            "label": label,
            "number": str(step.number),
            "image": self._file(image_id),
            "width_mm": job.width_mm,
            "height_mm": job.height_mm,
            "layout": self.spec.frames[assembly.id],
            "lots": self._parts_box(step, job.width_mm),
            "attach": attach,
            "turn_over": step.turn_over,
            "alt": f"{label} of {len(assembly.steps)}. {turn}{what}, {where}.",
        }

    def _parts_box(self, step: InstructionStep, column_mm: float) -> List[Dict[str, Any]]:
        """Part pictures at their usual scale, made smaller together only if they would not fit in one row."""
        lots = [self._part(lot.part_id, lot.color_id, lot.quantity) for lot in step.lots]
        room = column_mm - _TURN_OVER_ICON_MM - 5.0 - 4.0 * len(lots)
        needed = sum(max(lot["width_mm"], _QUANTITY_MM) for lot in lots)
        if needed > room:
            for lot in lots:
                lot["width_mm"] = round(lot["width_mm"] * room / needed, 2)
        return lots

    def _lot_name(self, part_id: str, color_id: int) -> str:
        row = self.rows[(part_id, color_id)]
        return f"{row.color_name} {row.name}"

    def _pages(self, assembly: InstructionAssembly) -> List[Dict[str, Any]]:
        """Pages for one assembly, with each sub-assembly built just before the step that first needs it."""
        pages: List[Dict[str, Any]] = []
        waiting: List[Dict[str, Any]] = []
        per_page = 1 if self.spec.frames[assembly.id] == "one_up" else 2
        starts = {s.first_step: s.title for s in self.plan.stages} if assembly.id == "main" else {}
        stage: Optional[str] = None
        new_stage = False
        first = True

        def close() -> None:
            nonlocal waiting, new_stage, first
            if not waiting:
                return
            sub = None
            if assembly.id != "main":
                title = self.titles[assembly.id]
                sub = {
                    "title": title,
                    "image": self._file(assembly_image_id(assembly.id)),
                    "alt": f"{title}, finished",
                    "repeat": assembly.repeat_count,
                    "first": first,
                }
            pages.append(
                {
                    "items": waiting,
                    "stage": stage,
                    "new_stage": new_stage,
                    "sub": sub,
                    "progress": round(self.built / self.plan.total_parts, 4),
                }
            )
            waiting, new_stage, first = [], False, False

        if assembly.id != "main":
            for step in assembly.steps:
                if step.kind is StepKind.ATTACH_SUBASSEMBLY and step.copy_index == 0:
                    pages.extend(self._pages(self.plan.assembly(str(step.subassembly_id))))

        for step in assembly.steps:
            if step.number in starts:
                close()
                stage = starts[step.number] if len(starts) > 1 else None
                new_stage = stage is not None
            if assembly.id == "main" and step.kind is StepKind.ATTACH_SUBASSEMBLY and step.copy_index == 0:
                close()
                pages.extend(self._pages(self.plan.assembly(str(step.subassembly_id))))
            if step.kind is StepKind.ADD_PARTS:
                self.built += len(step.instance_ids) * assembly.repeat_count
            waiting.append(self._step(assembly, step))
            if len(waiting) == per_page:
                close()
        close()
        return pages

    def data(self) -> Dict[str, Any]:
        plan = self.plan
        cover_job = self.spec.job(assembly_image_id("main"))
        assert cover_job is not None
        by_color: Dict[Tuple[str, str], int] = {}
        for row in plan.parts_list:
            key = (row.color_name, row.color_hex)
            by_color[key] = by_color.get(key, 0) + row.quantity
        how_to = [
            "Collect the parts shown in the box, then add them where the coloured outline is.",
            "Hold the model in your hands while you build. It stands on its own once it is finished.",
            "An arrow shows where a part goes when it would be hard to see.",
        ]
        if plan.main_support is Support.HELD_ON_TABLE:
            how_to[1] = "Keep the model resting on a table as you build, and hold it steady while you press."
        if len(plan.assemblies) > 1:
            how_to.append("Pages with a coloured frame show a smaller piece. Build it first, then attach it.")
        unresolved = [r for r in plan.parts_list if r.bricklink_color_id is None or r.bricklink_part_status == "unresolved"]
        about = [
            "Digitally checked. Not physically built. A computer checked that every part attaches to what is already "
            "built, has a clear way in, and holds together at each step. Nobody has built it from these pages yet.",
            "Contains small parts. Not for children under 3 years.",
            "Part pictures are drawn from the LDraw Parts Library (ldraw.org), CC BY 4.0. "
            "LDraw is a trademark owned and licensed by the Estate of James Jessiman.",
            "LEGO is a trademark of the LEGO Group of companies, which does not sponsor, authorize or endorse this booklet.",
            "Made with AI-LDRAW-MIXER. Typeface: Source Sans 3, SIL Open Font License 1.1.",
        ]
        if unresolved:
            names = ", ".join(f"{r.color_name} {r.name}" for r in unresolved[:6])
            about.insert(1, f"No exact shop number was found for: {names}. Choose these by eye when ordering.")
        return {
            "title": plan.title,
            "theme": plan.options.theme.value,
            "accent": "#1F6FB2",
            "page_mm": PAGE_MM[plan.options.page_size],
            "margin_mm": MARGIN_MM,
            "gap_mm": COLUMN_GAP_MM,
            "total_parts": plan.total_parts,
            "lot_count": len(plan.parts_list),
            "step_count": sum(len(a.steps) for a in plan.assemblies),
            "cover": {
                "image": self._file(cover_job.id),
                "width_mm": cover_job.width_mm,
                "height_mm": cover_job.height_mm,
                "alt": f"The finished model: {plan.title}",
            },
            "how_to": how_to,
            "colors": [{"name": n, "hex": h, "quantity": q} for (n, h), q in by_color.items()],
            "color_note": "Some parts may never have been made in the colour shown. A close colour works just as well.",
            "pages": self._pages(plan.main),
            "parts": [
                {
                    **self._part(r.part_id, r.color_id, r.quantity),
                    "name": r.name,
                    "color_name": r.color_name,
                    "color_hex": r.color_hex,
                    "numbers": f"LDraw {r.part_id}"
                    + (f"  BrickLink {r.bricklink_part_id}" if r.bricklink_part_id != r.part_id else ""),
                    "owned_note": None
                    if r.owned_quantity is None or r.owned_quantity >= r.quantity
                    else f"You have {r.owned_quantity}. {_plural(r.quantity - r.owned_quantity, 'more part')} needed.",
                }
                for r in plan.parts_list
            ],
            "about": about,
        }


def build_booklet_pdf(plan: InstructionPlan, spec: DrawingSpec, images: Mapping[str, Path]) -> bytes:
    """`images` maps every image ID in `spec` to a PNG file. Raises `InstructionError` if the plan is unchecked."""
    if not plan.checks.passed:
        raise InstructionError("PLAN_NOT_CHECKED", "Only a plan that passed its checks can become a booklet.")
    missing = [job.id for job in spec.images if job.id not in images]
    if missing:
        raise InstructionError("MISSING_PICTURE", f"{_plural(len(missing), 'picture')} not drawn yet, such as {missing[0]}.")

    import typst

    with tempfile.TemporaryDirectory(prefix="mixer_booklet_") as td:
        root = Path(td)
        (root / "images").mkdir()
        for job in spec.images:
            ext = _normalized_image_ext(images[job.id])
            shutil.copyfile(images[job.id], root / "images" / f"{job.id}{ext}")
        data = _Booklet(plan, spec, images).data()
        (root / "data.json").write_text(json.dumps(data, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        shutil.copyfile(_ASSETS / "booklet.typ", root / "booklet.typ")
        try:
            pdf = typst.compile(
                str(root / "booklet.typ"),
                root=str(root),
                font_paths=[str(_ASSETS / "fonts")],
                ignore_system_fonts=True,
                timestamp=_FIXED_TIME,
            )
        except Exception as exc:
            raise InstructionError("LAYOUT_FAILED", f"The booklet could not be laid out: {exc}") from exc
    return bytes(pdf)
