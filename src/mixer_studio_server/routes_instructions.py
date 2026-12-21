"""
Building-instruction export (`routes_instructions.py`).

  - `POST /api/instructions/plan`: verify a model bundle, make and check a plan, and return it with drawing jobs.
  - `PUT /api/instructions/{plan_id}/images/{image_id}`: receive one picture drawn by the Studio.
  - `POST /api/instructions/{plan_id}/pdf`: check that every picture is there, then return the PDF.

Pictures arrive one at a time, so each request stays far below the body limit. Plans and pictures persist
under `InstructionStore.root` and rehydrate across server restarts before expiring.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.contracts import default_mixer_data_dir
from mixer_architect.instructions.booklet import build_booklet_pdf
from mixer_architect.instructions.contracts import MIN_VISIBLE_SHARE, InstructionError, InstructionOptions, InstructionPlan
from mixer_architect.instructions.drawing import DrawingSpec, build_drawing_spec, expected_pixels, step_image_id
from mixer_architect.instructions.parts_list import owned_from_bundle_json
from mixer_architect.instructions.service import clean_title, create_instruction_plan
from mixer_architect.instructions.stepped_mpd import to_stepped_mpd
from mixer_architect.verification.artifact_delivery import (
    repack_verified_bundle_components_to_mixer_zip,
    verify_and_unpack_mixer_zip_bytes,
)
from mixer_architect.verification.instruction_plan_verifier import (
    steps_needing_arrows,
    verify_instruction_plan,
)
from mixer_studio_server.routes_bundle_io import VerifiedBundleComponentsPayload

router = APIRouter(prefix="/api/instructions", tags=["instructions"])

MAX_IMAGE_BYTES = 12 * 1024 * 1024
PLAN_TTL_S = 3600.0
MAX_PLANS = 12
_PLAN_ID_RE = re.compile(r"^ins_[0-9a-f]{8,32}_[0-9a-f]+$")


def _write_text_atomic(path: Path, text: str) -> None:
    tmp_p = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp_p.write_text(text, encoding="utf-8")
    os.replace(tmp_p, path)


class InstructionPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zip_base64: Optional[str] = Field(default=None, min_length=1, max_length=36_000_000)
    verified_bundle_components: Optional[VerifiedBundleComponentsPayload] = Field(
        default=None, description="The same files unpacked. They are verified here again, whatever the client says."
    )
    title: Optional[str] = Field(default=None, max_length=256)
    options: InstructionOptions = Field(default_factory=InstructionOptions)
    owned: Optional[Dict[str, int]] = Field(default=None, description="'part:colour' to quantity, for kit builders")


@dataclass(slots=True)
class _StoredPlan:
    plan: InstructionPlan
    spec: DrawingSpec
    mpd_text: str
    folder: Path
    touched: float
    visible: Dict[str, float] = field(default_factory=dict)
    arrow_added: Dict[str, bool] = field(default_factory=dict)


class InstructionStore:
    """Plans and pictures persisted under `self.root`, rehydrating seamlessly across restarts and dropped after TTL."""

    def __init__(self, root: Optional[Path] = None, ttl_s: float = PLAN_TTL_S, max_plans: int = MAX_PLANS) -> None:
        self.root = (root or (default_mixer_data_dir() / "jobs" / "instructions")).resolve()
        self.ttl_s = ttl_s
        self.max_plans = max_plans
        self._lock = threading.Lock()
        self.planning = threading.Lock()  # planning is heavy on the CPU: one model at a time
        self._plans: Dict[str, _StoredPlan] = {}
        self.root.mkdir(parents=True, exist_ok=True)
        for leftover in self.root.iterdir():  # folders from an earlier server process
            if leftover.is_dir() and time.time() - leftover.stat().st_mtime > ttl_s:
                shutil.rmtree(leftover, ignore_errors=True)

    def _drop(self, plan_id: str) -> None:
        stored = self._plans.pop(plan_id, None)
        if stored is not None:
            shutil.rmtree(stored.folder, ignore_errors=True)

    def _evict(self) -> None:
        now = time.monotonic()
        for plan_id in [k for k, v in self._plans.items() if now - v.touched > self.ttl_s]:
            self._drop(plan_id)
        while len(self._plans) > self.max_plans:
            self._drop(min(self._plans, key=lambda k: self._plans[k].touched))

    @staticmethod
    def _persist_meta(stored: _StoredPlan) -> None:
        _write_text_atomic(
            stored.folder / "meta.json",
            json.dumps(
                {
                    "visible": stored.visible,
                    "arrow_added": stored.arrow_added,
                },
                sort_keys=True,
            ),
        )

    def _try_rehydrate_locked(self, plan_id: str) -> Optional[_StoredPlan]:
        if not _PLAN_ID_RE.match(plan_id):
            return None
        folder = (self.root / plan_id).resolve()
        if not folder.is_relative_to(self.root) or not folder.is_dir():
            return None
        if time.time() - folder.stat().st_mtime > self.ttl_s:
            shutil.rmtree(folder, ignore_errors=True)
            return None
        plan_p = folder / "plan.json"
        spec_p = folder / "spec.json"
        mpd_p = folder / "model.mpd"
        if not (plan_p.is_file() and spec_p.is_file() and mpd_p.is_file()):
            return None
        try:
            plan = InstructionPlan.model_validate_json(plan_p.read_text(encoding="utf-8"))
            spec = DrawingSpec.model_validate_json(spec_p.read_text(encoding="utf-8"))
            mpd_text = mpd_p.read_text(encoding="utf-8")
            meta_p = folder / "meta.json"
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
            visible = {
                str(k): float(v)
                for k, v in (meta.get("visible") or {}).items()
                if (folder / f"{k}.png").is_file()
            }
            arrow_added = {str(k): bool(v) for k, v in (meta.get("arrow_added") or {}).items()}
        except Exception:
            return None
        stored = _StoredPlan(
            plan=plan,
            spec=spec,
            mpd_text=mpd_text,
            folder=folder,
            touched=time.monotonic(),
            visible=visible,
            arrow_added=arrow_added,
        )
        self._plans[plan_id] = stored
        self._evict()
        return stored

    def add(self, plan: InstructionPlan, spec: DrawingSpec, mpd_text: str) -> str:
        digest = hashlib.sha256(plan.canonical_json().encode("utf-8")).hexdigest()[:16]
        plan_id = f"ins_{digest}_{time.monotonic_ns():x}"
        folder = self.root / plan_id
        folder.mkdir(parents=True)
        _write_text_atomic(folder / "plan.json", plan.model_dump_json())
        _write_text_atomic(folder / "spec.json", spec.model_dump_json())
        _write_text_atomic(folder / "model.mpd", mpd_text)
        stored = _StoredPlan(plan, spec, mpd_text, folder, time.monotonic())
        self._persist_meta(stored)
        with self._lock:
            self._plans[plan_id] = stored
            self._evict()
        return plan_id

    def record_image(self, stored: _StoredPlan, image_id: str, body: bytes, visible_share: float, arrow_added: bool) -> int:
        img_tmp = stored.folder / f".{image_id}.{uuid.uuid4().hex[:8]}.tmp"
        img_tmp.write_bytes(body)
        os.replace(img_tmp, stored.folder / f"{image_id}.png")
        with self._lock:
            stored.visible[image_id] = visible_share
            stored.arrow_added[image_id] = arrow_added
            stored.touched = time.monotonic()
            self._persist_meta(stored)
            return sum(1 for j in stored.spec.images if j.id in stored.visible)

    def get(self, plan_id: str) -> _StoredPlan:
        with self._lock:
            self._evict()
            stored = self._plans.get(plan_id)
            if stored is None:
                stored = self._try_rehydrate_locked(plan_id)
            if stored is None:
                raise HTTPException(status_code=404, detail="These instructions have expired. Export them again.")
            stored.touched = time.monotonic()
            return stored


def _store(request: Request) -> InstructionStore:
    return request.app.state.instruction_store


def _refuse(exc: InstructionError, status: int = 422) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"code": exc.code, "message": exc.message, "instance_ids": exc.instance_ids[:50]}
    )


def _verified_sources(req: InstructionPlanRequest) -> Tuple[str, str, Optional[str]]:
    """(model, certificate, bundle_json) after full verification on the server."""
    given = req.verified_bundle_components
    if given is not None:
        try:
            repack_verified_bundle_components_to_mixer_zip(
                stem="model",
                mpd_text=given.mpd_text,
                cert_json_text=given.cert_json_text,
                sidecar_json_text=given.sidecar_json_text,
                bundle_json_text=given.bundle_json_text,
            )
        except ValueError as exc:
            raise InstructionError("NOT_VERIFIED", f"Instructions need a verified model ({exc}).") from exc
        return given.mpd_text, given.cert_json_text, given.bundle_json_text
    try:
        data = base64.b64decode((req.zip_base64 or "").split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InstructionError("INVALID_BUNDLE", "The model bundle could not be read.") from exc
    passed, summary = verify_and_unpack_mixer_zip_bytes(data)
    parts = summary.get("verified_bundle_components") or {}
    if not passed or not parts.get("mpd_text") or not parts.get("cert_json_text"):
        reasons = "; ".join(str(r) for r in summary.get("reasons") or []) or "no certificate"
        raise InstructionError("NOT_VERIFIED", f"Instructions need a verified model ({reasons}).")
    return parts["mpd_text"], parts["cert_json_text"], parts.get("bundle_json_text")


@router.post("/plan")
def create_plan(req: InstructionPlanRequest, request: Request) -> Dict[str, Any]:
    store = _store(request)
    try:
        mpd_text, cert_json_text, bundle_json_text = _verified_sources(req)
        owned = req.owned if req.owned is not None else owned_from_bundle_json(bundle_json_text)
        with store.planning:
            plan = create_instruction_plan(
                mpd_text,
                cert_json_text,
                options=req.options,
                title=clean_title(req.title),
                owned=owned,
            )
        spec = build_drawing_spec(plan, mpd_text)
    except InstructionError as exc:
        raise _refuse(exc) from exc
    plan_id = store.add(plan, spec, mpd_text)
    return {
        "plan_id": plan_id,
        "plan": plan.model_dump(mode="json"),
        "drawing": spec.model_dump(mode="json"),
        "stepped_mpd_text": to_stepped_mpd(plan, mpd_text),
    }


@router.put("/{plan_id}/images/{image_id}")
async def put_image(
    plan_id: str,
    image_id: str,
    request: Request,
    visible_share: float = Query(default=1.0, ge=0.0, le=1.0),
    arrow_added: bool = Query(default=False),
) -> Dict[str, Any]:
    store = _store(request)
    stored = store.get(plan_id)
    job = stored.spec.job(image_id)  # only IDs from the plan are accepted, so this can never be a path
    if job is None:
        raise HTTPException(status_code=404, detail=f"This booklet has no picture called {image_id!r}.")
    body = await request.body()
    if len(body) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="The picture is too large.")
    try:
        with Image.open(io.BytesIO(body), formats=["PNG"]) as im:
            width, height = im.size
            max_w, max_h = expected_pixels(job)
            exact = job.kind != "part"
            if width > max_w + 1 or height > max_h + 1 or (exact and (width < max_w - 1 or height < max_h - 1)):
                raise ValueError(f"expected {max_w} x {max_h} pixels, got {width} x {height}")
            im.load()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Not a usable PNG picture: {exc}") from exc
    done = store.record_image(stored, image_id, body, visible_share, arrow_added)
    return {"received": done, "total": len(stored.spec.images)}


def _hidden_steps(stored: _StoredPlan) -> List[str]:
    """Steps the Studio measured as too hidden, with no arrow in the plan and none added while drawing."""
    measured = {}
    for assembly in stored.plan.assemblies:
        for step in assembly.steps:
            image_id = step_image_id(assembly.id, step.number)
            if not stored.arrow_added.get(image_id):
                measured[(assembly.id, step.number)] = stored.visible.get(image_id, 0.0)
    return [f"step {s.number}" for s in steps_needing_arrows(stored.plan, measured)]


def _file_stem(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() or "model"


def _stream_pdf_response(pdf: bytes, stem: str) -> StreamingResponse:
    def _chunks():
        chunk_sz = 65536
        for start in range(0, len(pdf), chunk_sz):
            yield pdf[start : start + chunk_sz]

    return StreamingResponse(
        _chunks(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{stem}-instructions.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{plan_id}/pdf")
def create_pdf(plan_id: str, request: Request) -> Response:
    stored = _store(request).get(plan_id)
    images = {j.id: stored.folder / f"{j.id}.png" for j in stored.spec.images if j.id in stored.visible}
    missing = [j.id for j in stored.spec.images if j.id not in images]
    if missing:
        error = InstructionError("MISSING_PICTURE", f"{len(missing)} pictures have not been drawn yet.")
        raise _refuse(error, status=409)
    hidden = _hidden_steps(stored)
    if hidden:
        message = f"A new part is less than {MIN_VISIBLE_SHARE:.0%} visible in {', '.join(hidden[:5])}."
        raise _refuse(InstructionError("HIDDEN_PART", message))
    try:
        pdf = build_booklet_pdf(stored.plan, stored.spec, images)
    except InstructionError as exc:
        raise _refuse(exc) from exc
    stem = _file_stem(stored.plan.title)
    return _stream_pdf_response(pdf, stem)


@router.get("/{plan_id}/stepped.mpd")
def get_stepped_mpd(plan_id: str, request: Request) -> Response:
    """An ordinary LDraw file with steps, for LPub3D or BrickLink Studio. It is not the certified file."""
    stored = _store(request).get(plan_id)
    return Response(
        content=to_stepped_mpd(stored.plan, stored.mpd_text),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{_file_stem(stored.plan.title)}.instructions.mpd"'
        },
    )


MAX_STATELESS_COMPILE_BYTES = 24 * 1024 * 1024


@router.post("/compile-pdf")
async def compile_pdf_stateless(request: Request) -> Response:
    """
    Stateless single-request PDF compiler (`application/octet-stream` binary envelope):
      `[uint32_be manifest_json_len][manifest_json_utf8][png_0_bytes][png_1_bytes]...`
    Verifies the certified bundle and instruction plan independently on the receiving container
    instance, checks every rendered PNG's dimensions and visibility share, and compiles the PDF
    without relying on cross-request `/tmp` state across autoscaled serverless instances.
    """
    import struct
    import tempfile

    body = await request.body()
    if len(body) < 8:
        raise HTTPException(status_code=400, detail="Malformed instruction compile payload.")
    if len(body) > MAX_STATELESS_COMPILE_BYTES:
        raise HTTPException(status_code=413, detail="Instruction compile payload exceeds 24 MB limit.")

    (manifest_len,) = struct.unpack(">I", body[:4])
    if manifest_len <= 0 or 4 + manifest_len > len(body):
        raise HTTPException(status_code=400, detail="Invalid instruction compile manifest header.")

    try:
        manifest = json.loads(body[4 : 4 + manifest_len].decode("utf-8"))
        plan_req = InstructionPlanRequest.model_validate(manifest.get("plan_request") or {})
        plan = InstructionPlan.model_validate(manifest.get("plan") or {})
        pictures_meta = list(manifest.get("pictures") or [])
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid instruction compile manifest: {exc}") from exc

    try:
        mpd_text, cert_json_text, _ = _verified_sources(plan_req)
        checks = verify_instruction_plan(plan, mpd_text, cert_json_text)
        if not checks.passed:
            raise InstructionError(
                "INVALID_PLAN",
                "; ".join(checks.messages) or "Instruction plan failed independent verification.",
            )
        spec = build_drawing_spec(plan, mpd_text)
    except InstructionError as exc:
        raise _refuse(exc) from exc

    with tempfile.TemporaryDirectory(prefix="mixer_ins_stateless_") as td:
        td_p = Path(td)
        offset = 4 + manifest_len
        visible: Dict[str, float] = {}
        arrow_added: Dict[str, bool] = {}
        saved_paths: Dict[str, Path] = {}
        fmt_to_ext = {"PNG": ".png", "WEBP": ".webp", "JPEG": ".jpg"}

        for item in pictures_meta:
            if not isinstance(item, dict):
                raise HTTPException(status_code=400, detail="Invalid picture metadata entry.")
            image_id = str(item.get("id") or "")
            byte_len = int(item.get("byte_length") or -1)
            vis_share = float(item.get("visible_share", 1.0))
            arr_flag = bool(item.get("arrow_added", False))
            if not (0.0 <= vis_share <= 1.0):
                raise HTTPException(status_code=400, detail=f"Invalid visible_share on {image_id!r}.")
            job = spec.job(image_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"This booklet has no picture called {image_id!r}.")
            if byte_len <= 0 or byte_len > MAX_IMAGE_BYTES or offset + byte_len > len(body):
                raise HTTPException(status_code=400, detail=f"Invalid byte slice for picture {image_id!r}.")
            pic_bytes = body[offset : offset + byte_len]
            offset += byte_len
            try:
                with Image.open(io.BytesIO(pic_bytes), formats=["PNG", "WEBP", "JPEG"]) as im:
                    width, height = im.size
                    max_w, max_h = expected_pixels(job)
                    exact = job.kind != "part"
                    if width > max_w + 1 or height > max_h + 1 or (
                        exact and (width < max_w - 1 or height < max_h - 1)
                    ):
                        raise ValueError(f"expected {max_w} x {max_h} pixels, got {width} x {height}")
                    ext = fmt_to_ext.get((im.format or "PNG").upper(), ".png")
                    im.load()
            except Exception as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Not a usable PNG/WebP/JPEG picture ({image_id}): {exc}",
                ) from exc

            out_pic = td_p / f"{image_id}{ext}"
            out_pic.write_bytes(pic_bytes)
            saved_paths[image_id] = out_pic
            visible[image_id] = vis_share
            arrow_added[image_id] = arr_flag

        if offset != len(body):
            raise HTTPException(status_code=400, detail="Trailing bytes in instruction compile payload.")

        temp_stored = _StoredPlan(
            plan=plan,
            spec=spec,
            mpd_text=mpd_text,
            folder=td_p,
            touched=time.monotonic(),
            visible=visible,
            arrow_added=arrow_added,
        )
        images_map = {j.id: saved_paths[j.id] for j in spec.images if j.id in saved_paths}
        missing = [j.id for j in spec.images if j.id not in images_map]
        if missing:
            raise _refuse(
                InstructionError("MISSING_PICTURE", f"{len(missing)} pictures have not been drawn yet."),
                status=409,
            )
        hidden = _hidden_steps(temp_stored)
        if hidden:
            message = f"A new part is less than {MIN_VISIBLE_SHARE:.0%} visible in {', '.join(hidden[:5])}."
            raise _refuse(InstructionError("HIDDEN_PART", message))
        try:
            pdf = build_booklet_pdf(plan, spec, images_map)
        except InstructionError as exc:
            raise _refuse(exc) from exc

    stem = _file_stem(plan.title)
    return _stream_pdf_response(pdf, stem)
