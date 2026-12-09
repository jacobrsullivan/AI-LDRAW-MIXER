"""
Unified-Memory Admission Scheduler, Session-Leader Supervised `spawn` Workers, Non-Blocking
Progress IPC, and M4 Pro Concurrency Benchmarker (`runtime/scheduler.py`, `W3.1`–`W3.3`).

Enforces `NFR-4`, `mixer_architect-implementation-plan.md` (Stage D & F), and `remediation-v060-plan.md` (`A05`, `A08`, `R05`, `R06`):
  - `multiprocessing.get_context("spawn")` (macOS Metal/Objective-C fork-safety),
  - Non-daemonic session-leader job workers (`daemon=False`, `os.setsid()`, `os.killpg` cleanup),
  - Sequential candidate realization inside supervised job workers (`MIXER_IN_SUPERVISED_WORKER=1`)
    so nested `ProcessPoolExecutor` pools never conflict or multiply across concurrent jobs (`R05`),
  - `("READY", pid)` startup handshake + 4 KB byte-bounded, 128-slot non-blocking child event queue
    so `ctx.emit()` never blocks worker execution or cancellation (`A08`, `R06`),
  - Strict `OMP/MKL/OPENBLAS/VECLIB/NUMEXPR=1` thread pinning & `<= 32 GB` footprint admission ceiling.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import ctypes
from dataclasses import dataclass
import gc
import json
import multiprocessing as mp
import os
from pathlib import Path
import pickle
import queue
try:
    import resource
except ImportError:  # pragma: no cover - Windows lacks POSIX `resource`
    resource = None  # type: ignore[assignment]
import signal
import struct
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

MAX_UNIFIED_MEMORY_MB: float = 32_768.0
MAX_EVENT_BYTES: int = 4096
MAX_BUFFERED_WORKER_EVENTS: int = 128
MAX_TOTAL_WORKER_EVENTS: int = 512

THREAD_PIN_ENV_VARS: Tuple[str, ...] = (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)

_WRITER_STOP = object()


def pin_single_threaded_blas() -> None:
    """Pin BLAS/OpenMP/Accelerate thread counts to 1 to prevent oversubscription & LP contention."""
    for var in THREAD_PIN_ENV_VARS:
        os.environ[var] = "1"


def _worker_initializer() -> None:
    pin_single_threaded_blas()
    from mixer_architect.runtime.provider_registry import install_disabled_mlx_import_guard

    install_disabled_mlx_import_guard()


def get_peak_rss_mb() -> float:
    """Return process high-water peak RSS (`ru_maxrss`) in MiB across macOS & Linux (0.0 on Windows)."""
    if resource is None:
        return 0.0
    if sys.platform.startswith("linux"):
        return round(float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024.0, 2)
    return round(float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / (1024.0 * 1024.0), 2)


def get_current_phys_footprint_mb() -> float:
    """
    Return **live current** physical memory footprint in MiB (§8):
      - On macOS (`darwin`): queries `proc_pid_rusage(pid, RUSAGE_INFO_V4)` via `libSystem.B.dylib`
        and reads `ri_phys_footprint` (offset 72 bytes, `uint64_t`).
      - On Linux: reads `/proc/self/status` `VmRSS`.
    """
    if sys.platform.startswith("linux"):
        try:
            status_txt = Path("/proc/self/status").read_text(encoding="utf-8")
            for line in status_txt.splitlines():
                if line.startswith("VmRSS:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
        except Exception:
            pass
        return get_peak_rss_mb()

    if sys.platform == "darwin":
        try:
            libsystem = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            buf = (ctypes.c_uint8 * 512)()
            rc = libsystem.proc_pid_rusage(os.getpid(), 4, ctypes.byref(buf))
            if rc == 0:
                phys_bytes = struct.unpack_from("<Q", bytes(buf), 72)[0]
                if phys_bytes > 0:
                    return round(float(phys_bytes) / (1024.0 * 1024.0), 2)
        except Exception:
            pass
    return get_peak_rss_mb()


def get_process_phys_footprint_mb() -> float:
    """Return live current physical footprint in MiB (`get_current_phys_footprint_mb`)."""
    return get_current_phys_footprint_mb()


def release_accelerator_caches() -> None:
    """Unload transient Python/MPS/MLX caches safely without probing uninitialized Metal runtimes."""
    gc.collect()
    try:
        torch_mod = sys.modules.get("torch")
        if torch_mod is not None and hasattr(torch_mod, "mps"):
            from mixer_architect.runtime.provider_registry import _TORCH_MPS_USABLE_CACHE

            if _TORCH_MPS_USABLE_CACHE is True and torch_mod.backends.mps.is_available():
                torch_mod.mps.empty_cache()
    except Exception:
        pass
    try:
        mx = sys.modules.get("mlx.core")
        if mx is not None and hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif mx is not None and hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception:
        pass


@dataclass(frozen=True, slots=True)
class WorkerConcurrencyMeasurement:
    num_workers: int
    num_tasks: int
    wall_clock_ms: float
    throughput_tasks_per_s: float
    parent_phys_footprint_mb: float
    max_worker_phys_footprint_mb: float


def _benchmark_realize_task(box_dims_ldu: Tuple[int, int, int]) -> Tuple[int, float]:
    pin_single_threaded_blas()
    import topo_brick as tb
    from topo_brick.interface.ldu_frames import LDUBox
    from topo_brick.representation.interface_fields import TargetShapeBoxes

    dx, dy, dz = box_dims_ldu
    kernel = tb.TopoBrickKernel()
    tf = TargetShapeBoxes(boxes=(LDUBox(0, 0, 0, dx, dy, dz),))
    res = kernel.realize(tf, foundation_policy="table_friction_only")
    return int(res.assembly.num_parts), get_process_phys_footprint_mb()


class UnifiedMemoryScheduler:
    """
    Coordinates heavy `Route B` neural reconstructions (`max_concurrent_reconstructions = 1`)
    and `spawn`-isolated CPU `TopoBrickKernel` portfolio workers within `<= 32 GB` RAM.
    """

    def __init__(
        self,
        max_cpu_workers: int = 2,
        memory_ceiling_mb: float = MAX_UNIFIED_MEMORY_MB,
    ) -> None:
        pin_single_threaded_blas()
        self.max_cpu_workers = max(1, min(3, int(max_cpu_workers)))
        self.memory_ceiling_mb = float(memory_ceiling_mb)
        self.reconstruction_semaphore = threading.BoundedSemaphore(value=1)

    def check_memory_budget(self) -> Tuple[bool, float]:
        cur_mb = get_process_phys_footprint_mb()
        if cur_mb > self.memory_ceiling_mb:
            release_accelerator_caches()
            cur_mb = get_process_phys_footprint_mb()
        return (cur_mb <= self.memory_ceiling_mb), cur_mb

    def map_candidates_parallel(
        self,
        fn: Callable[[Any], Any],
        payloads: Sequence[Any],
        *,
        allow_nested_pool: bool = False,
    ) -> List[Any]:
        """
        Execute `fn` over deduplicated candidate `payloads`.
        When running inside an already-supervised job worker (`MIXER_IN_SUPERVISED_WORKER == "1"`),
        executes inline sequentially (`R05`) unless `allow_nested_pool=True` is explicitly set.
        """
        pin_single_threaded_blas()
        items = list(payloads)
        if not items:
            return []
        if os.environ.get("MIXER_IN_SUPERVISED_WORKER") == "1" and not allow_nested_pool:
            return [fn(item) for item in items]
        eff_workers = min(self.max_cpu_workers, len(items))
        if eff_workers <= 1:
            return [fn(item) for item in items]

        ctx = mp.get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=eff_workers,
            mp_context=ctx,
            initializer=_worker_initializer,
        ) as pool:
            return list(pool.map(fn, items))


def benchmark_worker_pool_concurrency(
    worker_counts: Sequence[int] = (1, 2, 3),
) -> List[WorkerConcurrencyMeasurement]:
    """
    Benchmark `1`, `2`, and `3` `spawn` workers executing real `TopoBrickKernel.realize()` tasks
    with `OMP/MKL/OPENBLAS/VECLIB=1` thread pinning.
    """
    pin_single_threaded_blas()
    tasks = [(120, 80, 48), (100, 100, 48), (120, 120, 48)]
    measurements: List[WorkerConcurrencyMeasurement] = []
    for nw in worker_counts:
        sched = UnifiedMemoryScheduler(max_cpu_workers=int(nw))
        t0 = time.perf_counter()
        if int(nw) == 1:
            ctx = mp.get_context("spawn")
            with ProcessPoolExecutor(max_workers=1, mp_context=ctx, initializer=_worker_initializer) as p1:
                outs = list(p1.map(_benchmark_realize_task, tasks))
        else:
            outs = sched.map_candidates_parallel(_benchmark_realize_task, tasks, allow_nested_pool=True)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        max_w_mb = max((m for _, m in outs), default=0.0)
        measurements.append(
            WorkerConcurrencyMeasurement(
                num_workers=int(nw),
                num_tasks=len(tasks),
                wall_clock_ms=round(dt_ms, 2),
                throughput_tasks_per_s=round(1000.0 * len(tasks) / max(1.0, dt_ms), 3),
                parent_phys_footprint_mb=get_process_phys_footprint_mb(),
                max_worker_phys_footprint_mb=round(max_w_mb, 2),
            )
        )
    return measurements


def _bound_event_payload_bytes(
    payload: Optional[Dict[str, Any]], max_bytes: int = MAX_EVENT_BYTES
) -> Dict[str, Any]:
    if not payload:
        return {}
    try:
        raw_bytes = json.dumps(payload, default=str, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    except Exception:
        raw_bytes = str(payload).encode("utf-8", errors="replace")
        return {"_truncated": True, "original_bytes": len(raw_bytes)}

    if len(raw_bytes) <= max_bytes:
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except Exception:
            return {"_truncated": True, "original_bytes": len(raw_bytes)}

    preview_budget = max(64, max_bytes - 160)
    preview = raw_bytes[:preview_budget].decode("utf-8", errors="ignore")
    return {
        "_truncated": True,
        "original_bytes": len(raw_bytes),
        "preview": preview,
    }


def _kill_worker_process_group(proc: mp.Process, grace_s: float = 0.25) -> None:
    """Terminate `proc` and its entire POSIX session/process group cleanly (`R05`)."""
    pid = proc.pid
    if pid is not None and hasattr(os, "killpg"):
        try:
            os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        if proc.is_alive():
            proc.terminate()
    except Exception:
        pass
    proc.join(timeout=grace_s)
    if proc.is_alive():
        if pid is not None and hasattr(os, "killpg"):
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        try:
            proc.kill()
        except Exception:
            pass
        proc.join(timeout=0.5)


def _cancellable_worker_entry(
    fn: Callable[..., Any],
    args: Tuple[Any, ...],
    conn: Any,
    pass_emit_cb: bool = False,
) -> None:
    expected_ppid = os.getppid()
    if hasattr(os, "setsid"):
        try:
            os.setsid()
        except OSError:
            pass
    os.environ["MIXER_IN_SUPERVISED_WORKER"] = "1"
    pin_single_threaded_blas()
    from mixer_architect.runtime.provider_registry import install_disabled_mlx_import_guard

    install_disabled_mlx_import_guard()

    stop_watchdog = threading.Event()

    def _parent_watchdog() -> None:
        while not stop_watchdog.wait(0.1):
            if os.getppid() != expected_ppid:
                try:
                    if hasattr(os, "killpg"):
                        os.killpg(os.getpid(), signal.SIGKILL)
                except Exception:
                    pass
                os._exit(1)

    threading.Thread(target=_parent_watchdog, name="mixer-ppid-watchdog", daemon=True).start()

    send_lock = threading.Lock()
    try:
        with send_lock:
            conn.send(("READY", os.getpid()))
    except Exception:
        stop_watchdog.set()
        return

    event_q: queue.Queue[Any] = queue.Queue(maxsize=MAX_BUFFERED_WORKER_EVENTS)
    cnt_lock = threading.Lock()
    emitted_total = 0
    dropped_total = 0

    def _writer_loop() -> None:
        while True:
            item = event_q.get()
            if item is _WRITER_STOP:
                break
            try:
                with send_lock:
                    conn.send(item)
            except Exception:
                break

    writer_thread = threading.Thread(target=_writer_loop, name="mixer-worker-ipc", daemon=True)
    writer_thread.start()

    def _nonblocking_emit(stage: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        nonlocal emitted_total, dropped_total
        with cnt_lock:
            if emitted_total >= MAX_TOTAL_WORKER_EVENTS:
                dropped_total += 1
                return
            emitted_total += 1
        stg_s = str(stage)[:128]
        msg_s = str(message)[:1024]
        pld_b = _bound_event_payload_bytes(payload, MAX_EVENT_BYTES)
        try:
            event_q.put_nowait(("EVENT", stg_s, msg_s, pld_b))
        except queue.Full:
            with cnt_lock:
                dropped_total += 1

    terminal_frame: Tuple[Any, ...]
    try:
        if pass_emit_cb:
            res = fn(*args, emit_cb=_nonblocking_emit)
        else:
            res = fn(*args)
        terminal_frame = ("OK", res)
    except BaseException as exc:
        terminal_frame = ("ERR", f"{type(exc).__name__}: {exc}")

    try:
        event_q.put_nowait(_WRITER_STOP)
    except queue.Full:
        pass
    stop_watchdog.set()
    writer_thread.join(timeout=0.15)

    def _send_terminal() -> None:
        try:
            with send_lock:
                conn.send((*terminal_frame, dropped_total))
        except Exception:
            pass

    term_sender = threading.Thread(target=_send_terminal, daemon=True)
    term_sender.start()
    term_sender.join(timeout=2.0)
    try:
        conn.close()
    except Exception:
        pass


def run_in_cancellable_worker(
    fn: Callable[..., Any],
    args: Tuple[Any, ...] = (),
    *,
    timeout_s: float = 30.0,
    startup_grace_s: float = 10.0,
    cancel_event: threading.Event | None = None,
    on_ready: Optional[Callable[[int], None]] = None,
    on_event: Optional[Callable[[str, str, Dict[str, Any]], None]] = None,
    pass_emit_cb: bool = False,
) -> Any:
    """
    Execute a synchronous callable `fn(*args)` inside a non-daemonic session-leader `spawn` worker
    (`W3.1`–`W3.2`, `A05`, `A08`, `R05`, `R06`):
      - Waits up to `startup_grace_s` for the child's `("READY", pid)` frame so `timeout_s` measures
        actual workload execution rather than Python `spawn` cold-start.
      - Streams bounded `("EVENT", stage, message, payload)` frames in real time via `on_event`.
      - Kills the entire worker process group (`SIGTERM` -> `SIGKILL` + `join`) immediately on
        timeout or `cancel_event`, guaranteeing `not proc.is_alive()` before returning/raising.
    """
    ctx = mp.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_cancellable_worker_entry,
        args=(fn, args, child_conn, pass_emit_cb),
        daemon=False,
    )
    t_spawn = time.perf_counter()
    t_exec: Optional[float] = None
    ready_timeout_s = max(float(startup_grace_s), float(timeout_s))
    terminal_outcome: Optional[Tuple[str, Any]] = None

    proc.start()
    child_conn.close()

    def _drain_available_messages() -> None:
        nonlocal t_exec, terminal_outcome
        while True:
            try:
                has_msg = parent_conn.poll(0.0)
            except (EOFError, OSError, ValueError):
                break
            if not has_msg:
                break
            try:
                frame = parent_conn.recv()
            except (EOFError, OSError, ValueError, pickle.UnpicklingError):
                break
            if not isinstance(frame, tuple) or len(frame) < 2:
                continue
            tag = frame[0]
            if tag == "READY":
                if t_exec is None:
                    t_exec = time.perf_counter()
                if on_ready is not None:
                    try:
                        on_ready(int(frame[1]))
                    except Exception:
                        pass
            elif tag == "EVENT" and len(frame) >= 4:
                if on_event is not None:
                    try:
                        on_event(str(frame[1]), str(frame[2]), dict(frame[3] or {}))
                    except Exception:
                        pass
            elif tag in ("OK", "ERR"):
                terminal_outcome = (tag, frame[1])
                break

    try:
        while proc.is_alive() and terminal_outcome is None:
            if cancel_event is not None and cancel_event.is_set():
                _kill_worker_process_group(proc)
                raise TimeoutError("CANCELLED_IN_WORKER: Job cancelled by caller.")

            now = time.perf_counter()
            if t_exec is None:
                if (now - t_spawn) > ready_timeout_s:
                    _kill_worker_process_group(proc)
                    raise TimeoutError(
                        f"DEADLINE_EXCEEDED_IN_WORKER: Worker failed to reach READY within {ready_timeout_s:.3f}s."
                    )
            else:
                if (now - t_exec) > timeout_s:
                    _kill_worker_process_group(proc)
                    raise TimeoutError(f"DEADLINE_EXCEEDED_IN_WORKER: Exceeded timeout ({timeout_s:.3f}s).")

            try:
                if parent_conn.poll(0.012):
                    _drain_available_messages()
            except (EOFError, OSError, ValueError):
                break

        _drain_available_messages()
        proc.join(timeout=0.3)
        if proc.is_alive():
            _kill_worker_process_group(proc)
        _drain_available_messages()

        if terminal_outcome is not None:
            tag, payload = terminal_outcome
            if tag == "OK":
                return payload
            raise RuntimeError(str(payload))

        if cancel_event is not None and cancel_event.is_set():
            raise TimeoutError("CANCELLED_IN_WORKER: Job cancelled by caller.")
        if t_exec is not None and (time.perf_counter() - t_exec) > timeout_s:
            raise TimeoutError(f"DEADLINE_EXCEEDED_IN_WORKER: Exceeded timeout ({timeout_s:.3f}s).")
        raise RuntimeError(f"Worker exited unexpectedly with code {proc.exitcode}.")
    finally:
        try:
            parent_conn.close()
        except Exception:
            pass
        if proc.is_alive():
            _kill_worker_process_group(proc)
