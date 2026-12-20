"""
`ArchitectJobCoordinator` & FastAPI Streaming Job API (`v0.6.0` — `N04`, `N10`, `A03`, `A05`, `A08`).

Provides:
  - Idempotent job submission keyed by `request.request_id` (restored durably across restarts).
  - Atomic `.tmp + fsync + os.replace` persistence for `status.json`, `result.json`, `request_meta.json`,
    and append-only `events.jsonl` with finalization-time `max_retained_jobs` eviction and `_tasks` reaping (`N10`).
  - Separate queue-wait (`max_queue_wait_s`) and active execution (`max_wall_clock_s`) deadlines with
    active `asyncio.wait_for` cancellation and optional `spawn` process supervision (`N10`).
  - Exact `EXPECT_SCENE_ABSENT` vs. revision-matched CAS in `SceneRevisionStore` (`N04`).
  - Standard SSE progress streaming (`Last-Event-ID` + `?after_seq=N` + default `message` frames).
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Union
import uuid

from fastapi import FastAPI, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette.sse import EventSourceResponse

from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    BudgetExhaustionKind,
    TerminalStatus,
    default_mixer_data_dir,
)
from mixer_architect.identity_and_locks import (
    EXPECT_SCENE_ABSENT,
    SceneRevisionStore,
    stamp_persistent_instance_tags,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import run_in_cancellable_worker


def default_jobs_dir() -> Path:
    p = default_mixer_data_dir() / "jobs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _derive_bundle_stem(req: ArchitectRequest, res: ArchitectResult) -> str:
    """Derive a clean subject-based filename stem (`airplane`, `gable_cottage`) for fresh builds (`UAT-001`)."""
    import re

    interp = res.intent_interpretation
    raw_cand = (
        (interp.recognized_subject_span if interp and interp.recognized_subject_span else None)
        or (req.text_prompt.strip() if req.text_prompt and req.text_prompt.strip() else None)
        or (Path(req.image_path).stem if req.image_path else None)
        or (Path(req.mesh_path).stem if req.mesh_path else None)
        or (interp.accepted_archetype_id if interp and interp.accepted_archetype_id else None)
        or req.request_id
        or "generated_model"
    )
    stop_words = {"a", "an", "the", "build", "make", "create", "generate", "model", "of", "with"}
    toks = [t for t in re.sub(r"[^a-z0-9]+", " ", raw_cand.lower()).split() if t]
    filtered = [t for t in toks if t not in stop_words]
    slug = "_".join((filtered or toks)[:5])[:48].strip("_")
    return slug or "generated_model"


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    raw = data if isinstance(data, str) else json.dumps(data, indent=2, sort_keys=True)
    with tmp_path.open("w", encoding="utf-8") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


class JobCancelledException(RuntimeError):
    """Raised when a job is cancelled by caller."""


class JobBudgetExceededException(RuntimeError):
    """Raised when a job exceeds its wall-clock, queue-wait, LLM, or kernel realization budget."""


BudgetExhaustedError = JobBudgetExceededException


class JobQueueFullError(RuntimeError):
    """Raised when coordinator queue capacity is full (`HTTP 429`)."""


class JobProgressEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seq: int
    job_id: str
    stage: str
    message: str
    elapsed_ms: float
    payload: Dict[str, Any] = Field(default_factory=dict)


class JobExecutionContext:
    """Passed to pipeline stages for progress emission, budget tracking, and cooperative cancellation."""

    def __init__(
        self,
        job_id: str | ArchitectRequest,
        request: ArchitectRequest | str,
        cancel_event: Optional[threading.Event] = None,
        emit_cb: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None,
    ) -> None:
        if isinstance(job_id, ArchitectRequest):
            self.request = job_id
            self.job_id = str(request)
        else:
            self.job_id = str(job_id)
            assert isinstance(request, ArchitectRequest)
            self.request = request
        self.cancel_event = cancel_event if cancel_event is not None else threading.Event()
        self._emit_cb = emit_cb if emit_cb is not None else (lambda _s, _m, _p=None: None)
        self.t_start = time.perf_counter()
        self.llm_vlm_calls_used: int = 0
        self.kernel_realizations_used: int = 0
        self.route_b_reseeds_used: int = 0

    @property
    def elapsed_s(self) -> float:
        return time.perf_counter() - self.t_start

    def check_cancelled_or_expired(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelledException("Job cancelled by caller.")
        if self.elapsed_s > self.request.budget.max_wall_clock_s:
            raise JobBudgetExceededException(
                f"Exceeded max_wall_clock_s ({self.request.budget.max_wall_clock_s:.3f}s)."
            )

    check_cancelled_and_wall_clock = check_cancelled_or_expired

    def consume_llm_call(self) -> None:
        self.check_cancelled_or_expired()
        if self.llm_vlm_calls_used >= self.request.budget.max_total_llm_vlm_calls:
            raise JobBudgetExceededException("Exceeded max_total_llm_vlm_calls.")
        self.llm_vlm_calls_used += 1

    consume_llm_vlm_call = consume_llm_call

    def consume_kernel_realization(self) -> None:
        self.check_cancelled_or_expired()
        if self.kernel_realizations_used >= self.request.budget.max_kernel_realizations:
            raise JobBudgetExceededException("Exceeded max_kernel_realizations.")
        self.kernel_realizations_used += 1

    def consume_route_b_reseed(self) -> None:
        self.check_cancelled_or_expired()
        if self.route_b_reseeds_used >= self.request.budget.max_route_b_reseeds:
            raise JobBudgetExceededException("Exceeded max_route_b_reseeds.")
        self.route_b_reseeds_used += 1

    def emit(self, stage: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        self._emit_cb(stage, message, payload)


PipelineCallable = Callable[
    [JobExecutionContext], Union[ArchitectResult, Awaitable[ArchitectResult]]
]


def _subprocess_pipeline_entry(
    fn: Callable[[JobExecutionContext], ArchitectResult],
    job_id: str,
    request: ArchitectRequest,
    *,
    emit_cb: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None,
) -> ArchitectResult:
    ctx = JobExecutionContext(job_id=job_id, request=request, emit_cb=emit_cb)
    return fn(ctx)


class ArchitectJobRecord:
    def __init__(
        self,
        job_id: str,
        request: ArchitectRequest,
        job_dir: Path,
        expected_base_revision: Optional[str] = None,
    ) -> None:
        self.job_id = job_id
        self.request = request
        self.job_dir = job_dir
        self.job_dir.mkdir(parents=True, exist_ok=True)
        self.expected_base_revision = expected_base_revision
        self.state: str = "QUEUED"
        self.created_epoch_s: float = time.time()
        self.admitted_epoch_s: Optional[float] = None
        self.finished_epoch_s: Optional[float] = None
        self.t_created_perf: float = time.perf_counter()
        self.cancel_event = threading.Event()
        self.events: List[JobProgressEvent] = []
        self.result: Optional[ArchitectResult] = None
        self.verified_bundle_components: Optional[Dict[str, str]] = None
        self.worker_pid: Optional[int] = None
        self._event_lock = threading.Lock()

    def append_event(
        self,
        stage: str,
        message: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        mark_terminal: bool = False,
    ) -> Optional[JobProgressEvent]:
        with self._event_lock:
            if self.state == "TERMINAL":
                return None
            if mark_terminal:
                self.state = "TERMINAL"
            seq = len(self.events) + 1
            ev = JobProgressEvent(
                seq=seq,
                job_id=self.job_id,
                stage=stage,
                message=message,
                elapsed_ms=round((time.perf_counter() - self.t_created_perf) * 1000.0, 2),
                payload=dict(payload or {}),
            )
            self.events.append(ev)
            ev_path = self.job_dir / "events.jsonl"
            with ev_path.open("a", encoding="utf-8") as f:
                f.write(ev.model_dump_json() + "\n")
                f.flush()
            return ev


class ArchitectJobCoordinator:
    def __init__(
        self,
        jobs_dir: Optional[Path] = None,
        kernel_adapter: Optional[KernelCapabilityAdapter] = None,
        provider_registry: Optional[ProviderRegistry] = None,
        revision_store: Optional[SceneRevisionStore] = None,
        pipeline_fn: Optional[PipelineCallable] = None,
        max_queued_jobs: int = 32,
        max_concurrent_jobs: int = 2,
        max_retained_jobs: int = 200,
        max_queue_wait_s: float = 300.0,
        supervise_in_subprocess: Optional[bool] = None,
        allow_cold_instance_cas_create: bool = False,
    ) -> None:
        self.jobs_dir = jobs_dir or default_jobs_dir()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.kernel_adapter = kernel_adapter or KernelCapabilityAdapter()
        self.provider_registry = provider_registry or ProviderRegistry()
        self.revision_store = revision_store or SceneRevisionStore()
        self.pipeline_fn = pipeline_fn
        self.max_queued_jobs = max(1, int(max_queued_jobs))
        self.max_concurrent_jobs = max(1, int(max_concurrent_jobs))
        self.max_retained_jobs = max(8, int(max_retained_jobs))
        self.max_queue_wait_s = max(0.05, float(max_queue_wait_s))
        self.allow_cold_instance_cas_create = bool(allow_cold_instance_cas_create)

        if supervise_in_subprocess is None:
            if pipeline_fn is not None and inspect.iscoroutinefunction(pipeline_fn):
                self.supervise_in_subprocess = False
            else:
                self.supervise_in_subprocess = True
        else:
            self.supervise_in_subprocess = bool(supervise_in_subprocess)

        if (
            self.supervise_in_subprocess
            and pipeline_fn is not None
            and not inspect.iscoroutinefunction(pipeline_fn)
        ):
            qual = getattr(pipeline_fn, "__qualname__", "")
            if "<locals>" in qual or "<lambda>" in qual:
                raise TypeError(
                    f"supervise_in_subprocess=True requires a top-level picklable synchronous callable "
                    f"(got {qual!r}); pass supervise_in_subprocess=False for in-process closure test stubs."
                )

        self._lock = threading.Lock()
        self._jobs: Dict[str, ArchitectJobRecord] = {}
        self._idempotency_map: Dict[str, str] = {}
        self._tasks: Dict[str, asyncio.Task[Any]] = {}
        self._concurrency_sem: Optional[asyncio.Semaphore] = None
        self._sem_loop: Optional[asyncio.AbstractEventLoop] = None
        self._load_and_recover_persisted_jobs()

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._concurrency_sem is None or self._sem_loop is not loop:
            self._concurrency_sem = asyncio.Semaphore(self.max_concurrent_jobs)
            self._sem_loop = loop
        return self._concurrency_sem

    def _reap_finished_task(self, job_id: str) -> None:
        with self._lock:
            self._tasks.pop(job_id, None)

    def _load_and_recover_persisted_jobs(self) -> None:
        subdirs = sorted(
            [d for d in self.jobs_dir.iterdir() if d.is_dir() and d.name.startswith("job-")],
            key=lambda p: p.stat().st_mtime,
        )
        for sub in subdirs:
            status_file = sub / "status.json"
            if not status_file.is_file():
                continue
            try:
                s_data = json.loads(status_file.read_text(encoding="utf-8"))
            except Exception:
                continue

            jid = str(s_data.get("job_id") or sub.name)
            req_id = str(s_data.get("request_id") or f"restored-{jid}")
            req_file = sub / "request_meta.json"
            req_obj: Optional[ArchitectRequest] = None
            if req_file.is_file():
                try:
                    req_obj = ArchitectRequest.model_validate_json(req_file.read_text(encoding="utf-8"))
                except Exception:
                    req_obj = None
            if req_obj is None:
                req_obj = ArchitectRequest(request_id=req_id[:128], text_prompt="restored_job")

            rec = ArchitectJobRecord(job_id=jid, request=req_obj, job_dir=sub)
            rec.created_epoch_s = sub.stat().st_mtime
            events_file = sub / "events.jsonl"
            if events_file.is_file():
                for line in events_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec.events.append(JobProgressEvent.model_validate_json(line))
                    except Exception:
                        continue

            if s_data.get("state") != "TERMINAL":
                s_data["state"] = "TERMINAL"
                s_data["terminal_status"] = TerminalStatus.FAILED.value
                s_data["stopping_reason"] = "interrupted_by_service_restart"
                _write_json_atomic(status_file, s_data)
                rec.state = "TERMINAL"
                rec.result = ArchitectResult(
                    request_id=req_id,
                    job_id=jid,
                    terminal_status=TerminalStatus.FAILED,
                    stopping_reason="interrupted_by_service_restart",
                    cert_profile=req_obj.required_cert_profile,
                )
                _write_json_atomic(sub / "result.json", rec.result.model_dump_json(indent=2))
            else:
                rec.state = "TERMINAL"
                res_file = sub / "result.json"
                if res_file.is_file():
                    try:
                        rec.result = ArchitectResult.model_validate_json(res_file.read_text(encoding="utf-8"))
                    except Exception:
                        rec.result = None

            self._jobs[jid] = rec
            if rec.result is not None and rec.result.terminal_status != TerminalStatus.FAILED:
                self._idempotency_map[req_id] = jid

        self._evict_excess_terminal_jobs_locked()

    def _evict_excess_terminal_jobs_locked(self) -> None:
        term_jids = [jid for jid, r in self._jobs.items() if r.state == "TERMINAL"]
        if len(term_jids) <= self.max_retained_jobs:
            return
        term_jids.sort(key=lambda j: self._jobs[j].created_epoch_s)
        for victim in term_jids[: len(term_jids) - self.max_retained_jobs]:
            rec_v = self._jobs.pop(victim, None)
            self._tasks.pop(victim, None)
            if rec_v is not None:
                if self._idempotency_map.get(rec_v.request.request_id) == victim:
                    self._idempotency_map.pop(rec_v.request.request_id, None)
                shutil.rmtree(rec_v.job_dir, ignore_errors=True)

    def submit_job(self, request: ArchitectRequest) -> ArchitectJobRecord:
        with self._lock:
            existing_jid = self._idempotency_map.get(request.request_id)
            if existing_jid is not None and existing_jid in self._jobs:
                return self._jobs[existing_jid]

            active_count = sum(1 for r in self._jobs.values() if r.state != "TERMINAL")
            max_active = self.max_concurrent_jobs + self.max_queued_jobs
            if active_count >= max_active:
                raise JobQueueFullError(
                    f"Coordinator queue capacity reached ({active_count}/{max_active} active/queued jobs)."
                )

            # N04: Snapshot exact expected base revision (`EXPECT_SCENE_ABSENT` when absent!)
            cur_scene = self.revision_store.get_scene(request.scene_id)
            if cur_scene is None and request.existing_mpd_text is not None:
                seeded_rev = self.revision_store.initialize_scene(
                    request.scene_id, request.existing_mpd_text, request.instance_sidecar_json
                )
                expected_rev: str = request.base_scene_revision or seeded_rev
            elif cur_scene is not None:
                expected_rev = (
                    request.base_scene_revision if request.base_scene_revision is not None else cur_scene[0]
                )
            else:
                expected_rev = (
                    request.base_scene_revision
                    if request.base_scene_revision is not None
                    else EXPECT_SCENE_ABSENT
                )

            job_id = f"job-{uuid.uuid4().hex[:12]}"
            rec = ArchitectJobRecord(
                job_id=job_id,
                request=request,
                job_dir=self.jobs_dir / job_id,
                expected_base_revision=expected_rev,
            )
            safe_req = request.model_copy(
                update={
                    "image_base64": None,
                    "existing_mpd_text": None,
                    "text_prompt": (request.text_prompt or "media_job")[:120],
                }
            )
            _write_json_atomic(rec.job_dir / "request_meta.json", safe_req.model_dump_json(indent=2))
            _write_json_atomic(
                rec.job_dir / "status.json",
                {
                    "job_id": job_id,
                    "request_id": request.request_id,
                    "scene_id": request.scene_id,
                    "state": "QUEUED",
                    "cert_profile": request.required_cert_profile.value,
                },
            )
            self._jobs[job_id] = rec
            self._idempotency_map[request.request_id] = job_id
            self._evict_excess_terminal_jobs_locked()

        task = asyncio.create_task(self._run_job(rec))
        with self._lock:
            self._tasks[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: self._reap_finished_task(jid))
        return rec

    def get_job(self, job_id: str) -> Optional[ArchitectJobRecord]:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel_job(self, job_id: str) -> bool:
        rec = self.get_job(job_id)
        if rec is None or rec.state == "TERMINAL":
            return False
        rec.cancel_event.set()
        rec.append_event("CANCELLING", "Cancellation requested; halting downstream work.")
        with self._lock:
            t = self._tasks.get(job_id)
        if t is not None and not t.done():
            try:
                running_loop = asyncio.get_running_loop()
            except RuntimeError:
                running_loop = None
            task_loop = t.get_loop()
            if running_loop is task_loop:
                t.cancel()
            else:
                try:
                    task_loop.call_soon_threadsafe(t.cancel)
                except RuntimeError:
                    pass
        return True

    async def wait_for_result(self, job_id: str, timeout_s: float = 120.0) -> ArchitectResult:
        with self._lock:
            task = self._tasks.get(job_id)
        if task is not None:
            if task.get_loop() is asyncio.get_running_loop():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=timeout_s)
                except asyncio.CancelledError:
                    pass
            else:
                deadline = time.monotonic() + timeout_s
                while not task.done():
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for job {job_id!r} after {timeout_s}s.")
                    await asyncio.sleep(0.02)
        rec = self.get_job(job_id)
        if rec is None or rec.result is None:
            raise RuntimeError(f"Job {job_id!r} completed without a result.")
        return rec.result

    async def _run_job(self, rec: ArchitectJobRecord) -> None:
        req = rec.request
        sem = self._get_semaphore()
        try:
            await asyncio.wait_for(sem.acquire(), timeout=self.max_queue_wait_s)
        except asyncio.TimeoutError:
            res_q = ArchitectResult(
                request_id=req.request_id,
                job_id=rec.job_id,
                terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
                stopping_reason=f"Exceeded max_queue_wait_s ({self.max_queue_wait_s:.3f}s) before admission.",
                cert_profile=req.required_cert_profile,
            )
            self._finalize_job(rec, res_q)
            return
        except asyncio.CancelledError:
            res_c = ArchitectResult(
                request_id=req.request_id,
                job_id=rec.job_id,
                terminal_status=TerminalStatus.CANCELLED,
                stopping_reason="Job cancelled while queued.",
                cert_profile=req.required_cert_profile,
            )
            self._finalize_job(rec, res_c)
            return

        try:
            rec.admitted_epoch_s = time.time()
            rec.state = "ADMITTED"
            rec.append_event("ADMITTED", "Job admitted to coordinator.")

            if rec.cancel_event.is_set():
                self._finalize_job(
                    rec,
                    ArchitectResult(
                        request_id=req.request_id,
                        job_id=rec.job_id,
                        terminal_status=TerminalStatus.CANCELLED,
                        stopping_reason="Job cancelled by caller.",
                        cert_profile=req.required_cert_profile,
                    ),
                )
                return

            # Fast fail if explicit `base_scene_revision` already conflicts with authoritative `SceneRevisionStore`!
            if req.base_scene_revision is not None:
                cur_rev_now = self.revision_store.get_current_revision(req.scene_id)
                expected_check = req.base_scene_revision
                if expected_check == EXPECT_SCENE_ABSENT and cur_rev_now is not None:
                    self._finalize_job(
                        rec,
                        ArchitectResult(
                            request_id=req.request_id,
                            job_id=rec.job_id,
                            terminal_status=TerminalStatus.STALE_REVISION_CONFLICT,
                            stopping_reason=f"Scene {req.scene_id!r} was created concurrently ({cur_rev_now!r}).",
                            cert_profile=req.required_cert_profile,
                        ),
                    )
                    return
                if (
                    expected_check != EXPECT_SCENE_ABSENT
                    and cur_rev_now is not None
                    and cur_rev_now != expected_check
                ):
                    self._finalize_job(
                        rec,
                        ArchitectResult(
                            request_id=req.request_id,
                            job_id=rec.job_id,
                            terminal_status=TerminalStatus.STALE_REVISION_CONFLICT,
                            stopping_reason=(
                                f"BASE_SCENE_REVISION_CONFLICT at admission for scene {req.scene_id!r}: "
                                f"expected {expected_check!r}, authoritative revision is {cur_rev_now!r}."
                            ),
                            cert_profile=req.required_cert_profile,
                        ),
                    )
                    return

            ok_cap, cap_err = self.kernel_adapter.check_request_compatibility(req)
            if not ok_cap:
                self._finalize_job(
                    rec,
                    ArchitectResult(
                        request_id=req.request_id,
                        job_id=rec.job_id,
                        terminal_status=TerminalStatus.UNSUPPORTED_CAPABILITY,
                        stopping_reason=cap_err or "Unsupported capability",
                        cert_profile=req.required_cert_profile,
                    ),
                )
                return

            ctx = JobExecutionContext(
                job_id=rec.job_id,
                request=req,
                cancel_event=rec.cancel_event,
                emit_cb=lambda stg, msg, pld=None: rec.append_event(stg, msg, pld),
            )

            try:
                ctx.check_cancelled_or_expired()
                if self.pipeline_fn is None:
                    from mixer_architect.default_pipeline import execute_architect_pipeline

                    fn: PipelineCallable = execute_architect_pipeline
                else:
                    fn = self.pipeline_fn

                rem_budget_s = max(0.001, float(req.budget.max_wall_clock_s) - ctx.elapsed_s)

                if inspect.iscoroutinefunction(fn):
                    res = await asyncio.wait_for(fn(ctx), timeout=rem_budget_s)
                elif self.supervise_in_subprocess:
                    res = await asyncio.to_thread(
                        run_in_cancellable_worker,
                        _subprocess_pipeline_entry,
                        (fn, rec.job_id, req),
                        timeout_s=rem_budget_s,
                        cancel_event=rec.cancel_event,
                        on_ready=lambda pid: setattr(rec, "worker_pid", pid),
                        on_event=lambda stg, msg, pld: rec.append_event(stg, msg, pld),
                        pass_emit_cb=True,
                    )
                else:
                    res = await asyncio.wait_for(asyncio.to_thread(fn, ctx), timeout=rem_budget_s)

                ctx.check_cancelled_or_expired()

                # N04 + X2.3: Persist standalone detached artifact inside `rec.job_dir / "detached_bundle"`
                # BEFORE atomic compare-and-swap commit so mid-job user edits never discard the generated MPD!
                if (
                    res.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
                    and res.mpd_text is not None
                ):
                    sidecar_out = res.instance_sidecar_json
                    if sidecar_out is None:
                        _, sidecar_out = stamp_persistent_instance_tags(res.mpd_text)

                    det_dir = rec.job_dir / "detached_bundle"
                    det_dir.mkdir(parents=True, exist_ok=True)
                    (det_dir / "detached.mpd").write_text(res.mpd_text, encoding="utf-8")
                    _write_json_atomic(det_dir / "detached_result.json", res.model_dump_json(indent=2))

                    def _extract_components_from_zip(zb: bytes) -> Optional[Dict[str, str]]:
                        import io
                        import zipfile

                        with zipfile.ZipFile(io.BytesIO(zb), "r") as zf:
                            names = zf.namelist()
                            mpd_n = next((n for n in names if n.endswith((".mpd", ".ldr"))), None)
                            cert_n = next((n for n in names if n.endswith(".cert.json")), None)
                            side_n = next((n for n in names if n.endswith(".sidecar.json")), None)
                            bun_n = next((n for n in names if n.endswith(".bundle.json")), None)
                            if not (mpd_n and cert_n and side_n and bun_n):
                                return None
                            bun_txt = zf.read(bun_n).decode("utf-8")
                            b_ver = str(json.loads(bun_txt).get("bundle_version") or "3.1")
                            return {
                                "bundle_version": b_ver,
                                "mpd_text": zf.read(mpd_n).decode("utf-8"),
                                "cert_json_text": zf.read(cert_n).decode("utf-8"),
                                "sidecar_json_text": zf.read(side_n).decode("utf-8"),
                                "bundle_json_text": bun_txt,
                            }

                    try:
                        if (
                            res.certificate_json is not None
                            and res.inventory_ledger is not None
                            and res.provenance_manifest is not None
                            and res.constraint_context is not None
                            and res.new_scene_revision
                        ):
                            from mixer_architect.verification.artifact_delivery import (
                                pack_result_to_mixer_zip_bytes,
                            )

                            bundle_stem = _derive_bundle_stem(req, res)
                            zip_b = pack_result_to_mixer_zip_bytes(bundle_stem, req, res)
                            (det_dir / "detached_bundle.mixer.zip").write_bytes(zip_b)
                            rec.verified_bundle_components = _extract_components_from_zip(zip_b)
                    except Exception:
                        pass

                    eff_expected_rev = rec.expected_base_revision
                    eff_allow_initial = rec.expected_base_revision == EXPECT_SCENE_ABSENT
                    if (
                        self.allow_cold_instance_cas_create
                        and self.revision_store.get_scene(req.scene_id) is None
                    ):
                        eff_expected_rev = EXPECT_SCENE_ABSENT
                        eff_allow_initial = True
                    ok_cas, committed_or_cur = self.revision_store.commit_if_revision_matches(
                        scene_id=req.scene_id,
                        expected_base_revision=eff_expected_rev,
                        new_mpd_text=res.mpd_text,
                        new_sidecar_json=sidecar_out,
                        allow_initial_if_absent=eff_allow_initial,
                    )
                    if not ok_cas:
                        rec.verified_bundle_components = None
                        res = ArchitectResult(
                            request_id=req.request_id,
                            job_id=rec.job_id,
                            terminal_status=TerminalStatus.STALE_REVISION_CONFLICT,
                            stopping_reason=(
                                f"Concurrent edit detected on scene {req.scene_id!r} while job ran "
                                f"(expected {rec.expected_base_revision!r}, current {committed_or_cur!r}); "
                                "kept your scene edits and retained a detached copy of the generated build."
                            ),
                            detached_artifact_available=True,
                            requested_dims_studs_plates=res.requested_dims_studs_plates,
                            achieved_dims_studs_plates=res.achieved_dims_studs_plates,
                            cert_profile=req.required_cert_profile,
                            stage_timings_ms=res.stage_timings_ms,
                        )
                    elif res.new_scene_revision is None:
                        res = res.model_copy(update={"new_scene_revision": committed_or_cur})

            except asyncio.CancelledError:
                rec.cancel_event.set()
                res = ArchitectResult(
                    request_id=req.request_id,
                    job_id=rec.job_id,
                    terminal_status=TerminalStatus.CANCELLED,
                    stopping_reason="Job cancelled by caller.",
                    cert_profile=req.required_cert_profile,
                )
            except (asyncio.TimeoutError, TimeoutError) as exc:
                rec.cancel_event.set()
                msg_t = str(exc)
                if "CANCELLED_IN_WORKER" in msg_t:
                    res = ArchitectResult(
                        request_id=req.request_id,
                        job_id=rec.job_id,
                        terminal_status=TerminalStatus.CANCELLED,
                        stopping_reason=msg_t,
                        cert_profile=req.required_cert_profile,
                    )
                else:
                    res = ArchitectResult(
                        request_id=req.request_id,
                        job_id=rec.job_id,
                        terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
                        stopping_reason=f"Exceeded max_wall_clock_s ({req.budget.max_wall_clock_s:.3f}s).",
                        budget_exhaustion_kind=BudgetExhaustionKind.WALL_CLOCK_TIMEOUT,
                        cert_profile=req.required_cert_profile,
                    )
            except JobCancelledException as exc:
                res = ArchitectResult(
                    request_id=req.request_id,
                    job_id=rec.job_id,
                    terminal_status=TerminalStatus.CANCELLED,
                    stopping_reason=str(exc),
                    cert_profile=req.required_cert_profile,
                )
            except JobBudgetExceededException as exc:
                msg_b = str(exc)
                res = ArchitectResult(
                    request_id=req.request_id,
                    job_id=rec.job_id,
                    terminal_status=TerminalStatus.NO_CERTIFIED_RESULT_WITHIN_BUDGET,
                    stopping_reason=msg_b,
                    budget_exhaustion_kind=(
                        BudgetExhaustionKind.WALL_CLOCK_TIMEOUT
                        if "wall_clock" in msg_b
                        else BudgetExhaustionKind.CANDIDATE_BUDGET_EXHAUSTED
                    ),
                    cert_profile=req.required_cert_profile,
                )
            except Exception as exc:
                res = ArchitectResult(
                    request_id=req.request_id,
                    job_id=rec.job_id,
                    terminal_status=TerminalStatus.FAILED,
                    stopping_reason=f"{type(exc).__name__}: {exc}",
                    cert_profile=req.required_cert_profile,
                )

            self._finalize_job(rec, res)
        finally:
            sem.release()

    def _finalize_job(self, rec: ArchitectJobRecord, result: ArchitectResult) -> None:
        rec.finished_epoch_s = time.time()
        rec.result = result
        rec.append_event(
            "TERMINAL",
            f"Job finished with status {result.terminal_status.value}",
            {"terminal_status": result.terminal_status.value, "stopping_reason": result.stopping_reason},
            mark_terminal=True,
        )
        _write_json_atomic(rec.job_dir / "result.json", result.model_dump_json(indent=2))
        _write_json_atomic(
            rec.job_dir / "status.json",
            {
                "job_id": rec.job_id,
                "request_id": rec.request.request_id,
                "scene_id": rec.request.scene_id,
                "state": "TERMINAL",
                "terminal_status": result.terminal_status.value,
                "stopping_reason": result.stopping_reason,
            },
        )
        with self._lock:
            self._evict_excess_terminal_jobs_locked()


def create_architect_api_app(coordinator: Optional[ArchitectJobCoordinator] = None) -> FastAPI:
    coord = coordinator or ArchitectJobCoordinator()
    api = FastAPI(title="AI-LDRAW-MIXER Architect API", version="0.8.1")
    api.state.coordinator = coord

    @api.post("/api/architect/jobs")
    async def submit_architect_job(req: ArchitectRequest) -> Dict[str, Any]:
        if req.image_path is not None or req.mesh_path is not None:
            raise HTTPException(
                status_code=422,
                detail="Direct filesystem paths (image_path/mesh_path) are forbidden over HTTP; use upload_id or image_base64.",
            )
        eff_req = req
        if req.upload_id is not None:
            resolver = getattr(api.state, "upload_resolver", None)
            if resolver is None:
                raise HTTPException(status_code=404, detail=f"Unknown upload_id {req.upload_id!r}")
            kind, resolved_path = resolver(req.upload_id)
            if kind == "mesh":
                eff_req = req.model_copy(update={"mesh_path": str(resolved_path), "upload_id": None})
            else:
                eff_req = req.model_copy(update={"image_path": str(resolved_path), "upload_id": None})
        try:
            rec = coord.submit_job(eff_req)
        except JobQueueFullError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        return {
            "job_id": rec.job_id,
            "request_id": req.request_id,
            "scene_id": req.scene_id,
            "expected_base_revision": rec.expected_base_revision,
            "state": rec.state,
        }

    @api.post("/api/architect/jobs/stream")
    async def submit_and_stream_architect_job(req: ArchitectRequest) -> EventSourceResponse:
        if req.image_path is not None or req.mesh_path is not None:
            raise HTTPException(
                status_code=422,
                detail="Direct filesystem paths (image_path/mesh_path) are forbidden over HTTP; use upload_id or image_base64.",
            )
        eff_req = req
        if req.upload_id is not None:
            resolver = getattr(api.state, "upload_resolver", None)
            if resolver is None:
                raise HTTPException(status_code=404, detail=f"Unknown upload_id {req.upload_id!r}")
            kind, resolved_path = resolver(req.upload_id)
            if kind == "mesh":
                eff_req = req.model_copy(update={"mesh_path": str(resolved_path), "upload_id": None})
            else:
                eff_req = req.model_copy(update={"image_path": str(resolved_path), "upload_id": None})
        try:
            rec = coord.submit_job(eff_req)
        except JobQueueFullError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc

        async def _stream_gen():
            yield {
                "event": "job_accepted",
                "data": json.dumps(
                    {
                        "job_id": rec.job_id,
                        "request_id": req.request_id,
                        "scene_id": req.scene_id,
                        "expected_base_revision": rec.expected_base_revision,
                        "state": rec.state,
                    }
                ),
            }
            cursor = 0
            last_ping = time.monotonic()
            while True:
                while cursor < len(rec.events):
                    ev = rec.events[cursor]
                    cursor += 1
                    payload_json = ev.model_dump_json()
                    yield {"id": str(ev.seq), "event": "stage_event", "data": payload_json}
                    last_ping = time.monotonic()
                if rec.state == "TERMINAL":
                    term_payload = {
                        "job_id": rec.job_id,
                        "state": "TERMINAL",
                        "event_count": len(rec.events),
                        "result": rec.result.model_dump(mode="json") if rec.result is not None else None,
                        "verified_bundle_components": rec.verified_bundle_components,
                    }
                    yield {"event": "terminal_result", "data": json.dumps(term_payload)}
                    break
                if time.monotonic() - last_ping >= 5.0:
                    yield {"event": "heartbeat", "data": json.dumps({"job_id": rec.job_id, "state": rec.state})}
                    last_ping = time.monotonic()
                await asyncio.sleep(0.05)

        return EventSourceResponse(_stream_gen())

    @api.get("/api/architect/jobs/{job_id}")
    async def get_architect_job(job_id: str) -> Dict[str, Any]:
        rec = coord.get_job(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return {
            "job_id": rec.job_id,
            "state": rec.state,
            "event_count": len(rec.events),
            "result": rec.result.model_dump() if rec.result is not None else None,
            "verified_bundle_components": rec.verified_bundle_components,
        }

    @api.get("/api/architect/jobs/{job_id}/detached-bundle")
    async def get_detached_job_bundle(job_id: str) -> Dict[str, Any]:
        rec = coord.get_job(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Job not found")
        det_dir = rec.job_dir / "detached_bundle"
        mpd_p = det_dir / "detached.mpd"
        res_p = det_dir / "detached_result.json"
        if not mpd_p.is_file() or not res_p.is_file():
            raise HTTPException(status_code=404, detail="No detached generated artifact was retained for this job.")
        det_res = json.loads(res_p.read_text(encoding="utf-8"))
        return {
            "job_id": rec.job_id,
            "detached_artifact_available": True,
            "mpd_text": mpd_p.read_text(encoding="utf-8"),
            "result": det_res,
            "has_mixer_zip": (det_dir / "detached_bundle.mixer.zip").is_file(),
        }

    @api.get("/api/architect/jobs/{job_id}/bundle.mixer.zip")
    async def download_job_mixer_zip(
        job_id: str,
        filename_stem: Optional[str] = Query(default=None, max_length=128),
    ) -> Response:
        rec = coord.get_job(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Job not found")
        det_zip = rec.job_dir / "detached_bundle" / "detached_bundle.mixer.zip"
        default_stem = (
            _derive_bundle_stem(rec.request, rec.result)
            if rec.result is not None
            else (rec.request.request_id or rec.job_id)
        )
        req_stem = Path(filename_stem).stem if filename_stem else ""
        stem = req_stem or default_stem
        if req_stem and rec.result is not None and rec.result.mpd_text is not None:
            from mixer_architect.verification.artifact_delivery import pack_result_to_mixer_zip_bytes

            try:
                zb = pack_result_to_mixer_zip_bytes(stem, rec.request, rec.result)
                return Response(
                    content=zb,
                    media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.mixer.zip"'},
                )
            except ValueError:
                pass
        if det_zip.is_file():
            return Response(
                content=det_zip.read_bytes(),
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{stem}.mixer.zip"'},
            )
        if rec.result is not None and rec.result.mpd_text is not None:
            from mixer_architect.verification.artifact_delivery import pack_result_to_mixer_zip_bytes

            try:
                zb = pack_result_to_mixer_zip_bytes(stem, rec.request, rec.result)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            return Response(
                content=zb,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{stem}.mixer.zip"'},
            )
        raise HTTPException(status_code=404, detail="Verified .mixer.zip bundle is not available for this job.")

    @api.post("/api/architect/jobs/{job_id}/cancel")
    async def cancel_architect_job(job_id: str) -> Dict[str, Any]:
        ok = coord.cancel_job(job_id)
        return {"job_id": job_id, "cancelled": ok}

    @api.get("/api/architect/jobs/{job_id}/events")
    async def stream_architect_events(
        job_id: str,
        after_seq: int = Query(default=0, ge=0),
        last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    ) -> EventSourceResponse:
        rec = coord.get_job(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Job not found")

        start_cursor = after_seq
        if last_event_id is not None and last_event_id.strip().isdigit():
            start_cursor = max(start_cursor, int(last_event_id.strip()))

        async def _gen():
            cursor = start_cursor
            while True:
                while cursor < len(rec.events):
                    ev = rec.events[cursor]
                    cursor += 1
                    payload_json = ev.model_dump_json()
                    yield {"id": str(ev.seq), "data": payload_json}
                    yield {"id": str(ev.seq), "event": "stage_event", "data": payload_json}
                if rec.state == "TERMINAL":
                    break
                await asyncio.sleep(0.05)

        return EventSourceResponse(_gen())

    return api
