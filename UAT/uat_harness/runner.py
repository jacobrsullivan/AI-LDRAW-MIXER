"""
Exclusive Preallocated UAT Runner, Origin/Service Isolation Preflight, Event Checkpointing,
and Failure Evidence Capture (`UAT/uat_harness/runner.py`).

Addresses `docs/plans/archive/enhancement-UAT-capabilities-27Nov.md` `P0` findings #1–#5 & Stage 2:
  - Allocates an exclusive run directory up front; if `--output-dir` already holds prior run outputs,
    creates a linked rerun directory (`<dir>__rerun_<UTC>_<id>`) preserving all prior files intact!
  - Writes `planned_ledger.json` BEFORE launching any browser or journey (`status: "NOT_RUN"`).
  - Sets BOTH `AI_LDRAW_MIXER_DATA_DIR` and `MIXER_DATA_DIR` on local Studio spawns (`contracts.py` precedence).
  - Reconciles `/api/health` (`version`, `kernel_version`, `candidate_digest`, `static_ui_index_sha256`,
    `ldraw_library_available`) on every target origin and rejects unintended mixed local+deployed origins.
  - Detects missing Playwright browser engines during preflight and records `BLOCKED` cells cleanly while
    executing remaining independent engines/cells.
  - Checkpoints `start.json` per attempt and writes atomic `artifact_manifest.json` + `result.json`
    (capturing untouched failure PNG first, then Inspect 4-clocks, redacted browser errors, and server log tail).
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit
import urllib.request
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.contracts import default_mixer_data_dir  # noqa: E402
from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir  # noqa: E402

from .assertions import AssertionRecorder  # noqa: E402
from .catalogue import ScenarioCatalogue, load_scenario_catalogue  # noqa: E402
from .schema import (  # noqa: E402
    SCHEMA_VERSION_V2,
    ArtifactManifestEntry,
    AttemptLineage,
    EnvironmentProof,
    PlannedCell,
    TransitionProof,
    canonical_mpd_sha256_from_bytes,
    compute_cell_disposition,
    derive_capability_and_coverage_summary,
    sha256_bytes,
)
from .verifier import stamp_png_provenance  # noqa: E402

INSPECT_CLOCK_TEST_IDS: Tuple[str, ...] = (
    "clock-state-worker-build",
    "clock-state-job-status-poll",
    "clock-state-session-sync",
    "clock-state-viewport-asset",
    "diag-clock-job-id",
    "diag-clock-scene-revision",
    "diag-clock-server-revision",
    "diag-clock-drawable-counts",
    "diag-clock-first-frame-ms",
    "diag-clock-fit-completed-ms",
    "diag-clock-failed-instances",
    "diag-clock-missing-part-ids",
    "diag-clock-stalled-part-ids",
)


class SimulatedMidWriteInterruption(BaseException):
    """Test-only exception inheriting from BaseException to simulate an abrupt process kill mid-attempt."""


def safe_display_path(path: Optional[Path]) -> str:
    """Format paths as repo-relative or `$TMPDIR/<name>` so zero workstation user paths leak into evidence JSONs."""
    if path is None:
        return "NONE"
    resolved = path.resolve()
    if resolved.is_relative_to(REPO_ROOT.resolve()):
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    return f"$TMPDIR/{resolved.name}"


def _sanitize_json_value(val: Any) -> Any:
    """Recursively scrub repo-root and workstation `$HOME` prefixes from serialized JSON metadata."""
    if isinstance(val, Path):
        return safe_display_path(val)
    if isinstance(val, str):
        repo_prefix = str(REPO_ROOT.resolve()) + "/"
        if repo_prefix in val:
            val = val.replace(repo_prefix, "")
        repo_exact = str(REPO_ROOT.resolve())
        if val == repo_exact:
            return "."
        home_prefix = str(Path.home().resolve())
        if home_prefix and home_prefix != "/" and home_prefix in val:
            val = val.replace(home_prefix, "$HOME")
        return val
    if isinstance(val, dict):
        return {str(k): _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_value(v) for v in val]
    return val


def atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{uuid4().hex[:6]}.tmp")
    sanitized = _sanitize_json_value(payload)
    tmp.write_text(json.dumps(sanitized, indent=2, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def redact_secrets(text: str, secrets: Sequence[Optional[str]]) -> str:
    out = str(text or "")
    for sec in secrets:
        if sec and len(sec) >= 4:
            out = out.replace(sec, "[REDACTED_TOKEN]")
    env_tok = os.environ.get("UAT_STUDIO_TOKEN")
    if env_tok and len(env_tok) >= 4:
        out = out.replace(env_tok, "[REDACTED_TOKEN]")
    return out


def find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def query_studio_health(base_url: str, timeout_s: float = 3.0) -> Optional[Dict[str, Any]]:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/health", timeout=timeout_s) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, dict) and data.get("status") == "ok":
                    return data
    except Exception:
        return None
    return None


def wait_studio_health(base_url: str, timeout_s: float = 20.0) -> Dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        h = query_studio_health(base_url, timeout_s=2.0)
        if h is not None:
            return h
        time.sleep(0.15)
    raise RuntimeError(f"Studio server at {base_url} did not pass /api/health within {timeout_s:.1f}s.")


def is_loopback_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def validate_no_unintended_mixed_origins(
    url: Optional[str],
    auth_url: Optional[str],
    *,
    allow_mixed_origins: bool = False,
) -> None:
    """Forbid accidentally mixing an external deployed `--url` with a locally spawned `--auth-url` (or vice versa)."""
    if allow_mixed_origins:
        return
    if url and not is_loopback_url(url) and not auth_url:
        raise ValueError(
            "MIXED_TARGET_ORIGINS_FORBIDDEN: external --url supplied without matching --auth-url "
            "(would mix deployed Studio with a locally spawned auth service). Supply both URLs or pass --allow-mixed-origins."
        )
    if auth_url and not is_loopback_url(auth_url) and not url:
        raise ValueError(
            "MIXED_TARGET_ORIGINS_FORBIDDEN: external --auth-url supplied without matching --url."
        )
    if url and auth_url and (is_loopback_url(url) != is_loopback_url(auth_url)):
        raise ValueError(
            f"MIXED_TARGET_ORIGINS_FORBIDDEN: url={url!r} and auth_url={auth_url!r} mix loopback and external origins."
        )


def resolve_host_ldraw_library_dir() -> Optional[Path]:
    """Locate official LDraw parts library independently of disposable `AI_LDRAW_MIXER_DATA_DIR` overrides."""
    direct = resolve_ldraw_library_dir()
    if direct is not None:
        return direct
    saved_ai = os.environ.pop("AI_LDRAW_MIXER_DATA_DIR", None)
    saved_mx = os.environ.pop("MIXER_DATA_DIR", None)
    try:
        return resolve_ldraw_library_dir()
    finally:
        if saved_ai is not None:
            os.environ["AI_LDRAW_MIXER_DATA_DIR"] = saved_ai
        if saved_mx is not None:
            os.environ["MIXER_DATA_DIR"] = saved_mx


class IsolatedStudioService:
    """Manages a packaged `ai-ldraw-mixer serve` subprocess with dual `AI_LDRAW_MIXER_DATA_DIR` + `MIXER_DATA_DIR` isolation."""

    def __init__(
        self,
        *,
        data_dir: Path,
        ldraw_dir: Optional[Path] = None,
        port: Optional[int] = None,
        auth_token: Optional[str] = None,
        disable_mlx: bool = True,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.ldraw_dir = ldraw_dir if ldraw_dir is not None else resolve_host_ldraw_library_dir()
        self.port = int(port) if port is not None else find_free_loopback_port()
        self.auth_token = auth_token
        self.disable_mlx = disable_mlx
        self.proc: Optional[subprocess.Popen[str]] = None
        self.log_path = self.data_dir / "serve_stdout.log"
        self.health: Dict[str, Any] = {}

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> Dict[str, Any]:
        if self.ldraw_dir is None:
            raise RuntimeError("Could not locate official LDraw library directory (`LDRAW_DIR`).")
        cli_bin = Path(sys.executable).parent / "ai-ldraw-mixer"
        cmd = (
            [str(cli_bin), "serve", "--host", "127.0.0.1", "--port", str(self.port)]
            if cli_bin.is_file()
            else [sys.executable, "-m", "mixer_architect.cli", "serve", "--host", "127.0.0.1", "--port", str(self.port)]
        )
        if self.auth_token:
            cmd.extend(["--auth-token", self.auth_token])

        env = dict(os.environ)
        # CRITICAL (`P0` finding #5): Set BOTH variables so inherited `AI_LDRAW_MIXER_DATA_DIR` NEVER overrides isolation!
        env["AI_LDRAW_MIXER_DATA_DIR"] = str(self.data_dir)
        env["MIXER_DATA_DIR"] = str(self.data_dir)
        env["LDRAW_DIR"] = str(self.ldraw_dir)
        if self.disable_mlx:
            env["MIXER_DISABLE_MLX"] = "1"
        env["OMP_NUM_THREADS"] = "1"

        # Confirm resolver precedence agrees in-process as well
        prev_ai = os.environ.get("AI_LDRAW_MIXER_DATA_DIR")
        prev_mx = os.environ.get("MIXER_DATA_DIR")
        try:
            os.environ["AI_LDRAW_MIXER_DATA_DIR"] = str(self.data_dir)
            os.environ["MIXER_DATA_DIR"] = str(self.data_dir)
            resolved = default_mixer_data_dir().resolve()
            if resolved != self.data_dir:
                raise RuntimeError(f"Data-root isolation mismatch: {resolved} != {self.data_dir}")
        finally:
            if prev_ai is None:
                os.environ.pop("AI_LDRAW_MIXER_DATA_DIR", None)
            else:
                os.environ["AI_LDRAW_MIXER_DATA_DIR"] = prev_ai
            if prev_mx is None:
                os.environ.pop("MIXER_DATA_DIR", None)
            else:
                os.environ["MIXER_DATA_DIR"] = prev_mx

        self.data_dir.mkdir(parents=True, exist_ok=True)
        mode = "a" if self.log_path.exists() else "w"
        with self.log_path.open(mode, encoding="utf-8") as log_fh:
            log_fh.write(f"\n=== START {datetime.now(timezone.utc).isoformat()} port={self.port} ===\n")
            log_fh.flush()
            self.proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                env=env,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                text=True,
            )

        try:
            self.health = wait_studio_health(self.base_url, timeout_s=20.0)
        except Exception as exc:
            self.stop()
            tail = self.read_log_tail()
            raise RuntimeError(f"Isolated Studio service failed to start on {self.base_url}: {exc}\n{tail}") from exc
        return self.health

    def restart_same_store(self) -> Dict[str, Any]:
        """Stop and respawn `ai-ldraw-mixer serve` on the exact same port and `data_dir` (`restart.same-store-service-restart`)."""
        self.stop()
        return self.start()

    def stop(self) -> None:
        if self.proc is None or self.proc.poll() is not None:
            self.proc = None
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=3.0)
        self.proc = None

    def read_log_tail(self, max_chars: int = 4000) -> str:
        if not self.log_path.is_file():
            return ""
        txt = self.log_path.read_text(encoding="utf-8", errors="replace")
        return redact_secrets(txt[-max_chars:], [self.auth_token])


def prepare_exclusive_run_directory(
    requested_dir: Path,
    *,
    explicit_prior_run_dir: Optional[Path] = None,
) -> Tuple[Path, Optional[Path], Dict[str, str]]:
    """
    Guarantee an exclusive output directory (`P0` finding #2):
      - If `requested_dir` does not exist or is completely empty, uses `requested_dir`.
      - If `requested_dir` already holds any run artifacts (`planned_ledger.json`, `uat_26nov_matrix_summary.json`,
        `attempts/`, or files), NEVER overwrites it: allocates `<requested_dir>__rerun_<UTC>_<id>` and extracts
        `cell_key -> prior_attempt_id` lineage from the prior run!
    """
    req = requested_dir.resolve()
    prior_dir = explicit_prior_run_dir.resolve() if explicit_prior_run_dir else None
    prior_attempts_by_cell: Dict[str, str] = {}

    if req.exists() and any(req.iterdir()):
        prior_dir = req
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        exclusive = req.parent / f"{req.name}__rerun_{stamp}_{uuid4().hex[:6]}"
    else:
        exclusive = req

    if prior_dir and (prior_dir / "planned_ledger.json").is_file():
        try:
            old_ledger = json.loads((prior_dir / "planned_ledger.json").read_text(encoding="utf-8"))
            for pc in old_ledger.get("planned_cells") or []:
                ck = pc.get("cell_key")
                aid = pc.get("attempt_id")
                if ck and aid:
                    prior_attempts_by_cell[str(ck)] = str(aid)
        except Exception:
            pass

    exclusive.mkdir(parents=True, exist_ok=False if exclusive != req else True)
    (exclusive / "attempts").mkdir(parents=True, exist_ok=True)
    return exclusive, prior_dir, prior_attempts_by_cell


def preflight_browser_engines(
    pw: Any,
    browsers: Sequence[str],
    *,
    headless: bool = True,
    simulated_broken_browsers: Sequence[str] = (),
) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Launch each requested Playwright engine up front; return `(launched_browsers, blocked_reasons_by_browser)`
    so a missing/broken engine records `BLOCKED` cells without aborting independent engines!
    """
    launched: Dict[str, Any] = {}
    blocked: Dict[str, str] = {}
    broken_set = {b.lower() for b in simulated_broken_browsers}

    for b_name in browsers:
        key = b_name.lower()
        if key in broken_set:
            blocked[key] = f"Simulated browser launch failure for engine {b_name!r}."
            continue
        launcher = getattr(pw, key, None)
        if launcher is None:
            blocked[key] = f"Playwright engine {b_name!r} is not installed or recognized."
            continue
        try:
            eff_headless = headless
            if (
                key == "firefox"
                and os.environ.get("MIXER_FIREFOX_USE_XVFB") == "1"
                and bool(os.environ.get("DISPLAY"))
            ):
                # On GPU-less Linux CI under `xvfb-run`, run Firefox against the Xvfb X11 display so Mesa `llvmpipe` GLX/EGL WebGL2 initializes
                eff_headless = False
            launch_kwargs: Dict[str, Any] = {"headless": eff_headless}
            if key == "firefox":
                # Disable rapid-chooser popup suppression and enable software WebGL for GPU-less Linux CI runners
                launch_kwargs["firefox_user_prefs"] = {
                    "dom.disable_open_during_load": False,
                    "webgl.force-enabled": True,
                    "webgl.disabled": False,
                    "gfx.webrender.all": True,
                    "gfx.webrender.software": True,
                    "gfx.x11-egl.force-enabled": True,
                    "widget.dmabuf.force-enabled": False,
                }
            launched[key] = launcher.launch(**launch_kwargs)
        except Exception as exc:
            blocked[key] = f"Failed to launch browser engine {b_name!r}: {exc}"
    return launched, blocked


class AttemptExecutionContext:
    """Per-attempt checkpointing, manifest indexing, screenshot provenance, and failure-first capture."""

    def __init__(
        self,
        *,
        run_dir: Path,
        planned_cell: PlannedCell,
        attempt_id: str,
        environment_proof: EnvironmentProof,
        prior_attempt_id: Optional[str] = None,
        fault_injection_mode: str = "NONE",
        secrets_to_redact: Sequence[Optional[str]] = (),
        on_persist_ledger: Optional[Callable[[], None]] = None,
    ) -> None:
        self.run_dir = run_dir
        self.planned_cell = planned_cell
        self.attempt_id = attempt_id
        self.att_dir = run_dir / "attempts" / attempt_id
        self.att_dir.mkdir(parents=True, exist_ok=True)
        self.environment_proof = environment_proof
        self.transition_proof = TransitionProof(
            action_utc=datetime.now(timezone.utc).isoformat(),
        )
        self.lineage = AttemptLineage(
            attempt_id=attempt_id,
            prior_attempt_id=prior_attempt_id,
            fault_injection_mode=fault_injection_mode,
        )
        self.recorder = AssertionRecorder(fail_fast=True)
        self.artifacts: List[ArtifactManifestEntry] = []
        self.events: List[Dict[str, Any]] = []
        self.page_errors: List[str] = []
        self.console_errors: List[str] = []
        self.started_monotonic = time.monotonic()
        self.started_utc = datetime.now(timezone.utc).isoformat()
        self.active_step = "initializing"
        self.secrets = list(secrets_to_redact)
        self._on_persist_ledger = on_persist_ledger
        self._active_page: Any = None
        self._last_context: Any = None
        self._failure_captured = False
        self._service_log_reader: Optional[Callable[[], str]] = None

    @contextmanager
    def browser_context(self, context: Any):
        # Keep the last page available for artifact or assertion failures after
        # browser interaction ends. Close it before the next context starts work.
        self._close_last_context()
        self._last_context = context
        try:
            yield context
        except Exception:
            self.capture_failure_evidence()
            self._close_last_context()
            raise

    def _close_last_context(self) -> None:
        if self._last_context is not None:
            context, self._last_context = self._last_context, None
            context.close()
            self._active_page = None

    def set_service_log_reader(self, reader: Optional[Callable[[], str]]) -> None:
        self._service_log_reader = reader

    def bind_active_page(self, page: Any, service_log_reader: Optional[Callable[[], str]] = None) -> None:
        self._active_page = page
        if service_log_reader is not None:
            self._service_log_reader = service_log_reader
        page.on("pageerror", lambda err: self.page_errors.append(redact_secrets(str(err), self.secrets)))
        page.on(
            "console",
            lambda msg: self.console_errors.append(redact_secrets(msg.text, self.secrets))
            if getattr(msg, "type", "") == "error"
            else None,
        )

    def write_start_record(self) -> None:
        self.planned_cell.status = "INCOMPLETE"
        self.planned_cell.attempt_id = self.attempt_id
        atomic_write_json(
            self.att_dir / "start.json",
            {
                "schema_version": SCHEMA_VERSION_V2,
                "attempt_id": self.attempt_id,
                "cell_key": self.planned_cell.cell_key.key_string(),
                "scenario_id": self.planned_cell.cell_key.scenario_id,
                "candidate_digest": self.environment_proof.candidate_digest,
                "started_utc": self.started_utc,
                "active_step": self.active_step,
                "automation_outcome": "INCOMPLETE",
            },
        )
        if self._on_persist_ledger:
            self._on_persist_ledger()

    def checkpoint(self, step: str, **details: Any) -> None:
        self.active_step = step
        elapsed_s = round(time.monotonic() - self.started_monotonic, 3)
        self.events.append({"elapsed_s": elapsed_s, "step": step, **details})
        self.transition_proof.event_order.append(step)
        atomic_write_json(
            self.att_dir / "start.json",
            {
                "schema_version": SCHEMA_VERSION_V2,
                "attempt_id": self.attempt_id,
                "cell_key": self.planned_cell.cell_key.key_string(),
                "scenario_id": self.planned_cell.cell_key.scenario_id,
                "candidate_digest": self.environment_proof.candidate_digest,
                "started_utc": self.started_utc,
                "active_step": self.active_step,
                "elapsed_s": elapsed_s,
                "event_count": len(self.events),
                "automation_outcome": "INCOMPLETE",
            },
        )

    def register_artifact(
        self,
        role: str,
        file_path: Path,
        *,
        producing_step: Optional[str] = None,
        media_type: Optional[str] = None,
    ) -> Path:
        abs_p = file_path.resolve()
        # Ensure file lives inside `self.att_dir` so attempt directories are 100% self-contained!
        if not abs_p.is_relative_to(self.att_dir.resolve()):
            dest = self.att_dir / abs_p.name
            if dest.exists():
                dest = self.att_dir / f"{role}_{abs_p.name}"
            shutil.copyfile(abs_p, dest)
            abs_p = dest.resolve()

        raw_b = abs_p.read_bytes()
        ext = abs_p.suffix.lower()
        inferred_mt = media_type or (
            "image/png"
            if ext == ".png"
            else "application/zip"
            if ext == ".zip"
            else "application/xml"
            if ext == ".xml"
            else "application/json"
            if ext == ".json"
            else "text/plain"
        )
        canon_sha = canonical_mpd_sha256_from_bytes(raw_b) if ext in (".mpd", ".ldr") else None
        rel_p = abs_p.relative_to(self.run_dir.resolve()).as_posix()

        # Replace existing entry if same rel_path was updated in-place during the step
        self.artifacts = [a for a in self.artifacts if a.rel_path != rel_p]
        self.artifacts.append(
            ArtifactManifestEntry(
                attempt_id=self.attempt_id,
                role=role,
                rel_path=rel_p,
                bytes=len(raw_b),
                raw_sha256=sha256_bytes(raw_b),
                producing_step=producing_step or self.active_step,
                canonical_mpd_sha256=canon_sha,
                media_type=inferred_mt,
            )
        )
        return abs_p

    def take_screenshot(self, target: Any, role: str, filename: str) -> Path:
        out_path = self.att_dir / filename
        target.screenshot(path=out_path, timeout=8000)
        stamp_png_provenance(
            out_path,
            attempt_id=self.attempt_id,
            candidate_digest=self.environment_proof.candidate_digest,
            step=role,
        )
        self.checkpoint(f"screenshot:{filename}", role=role)
        return self.register_artifact(role, out_path, producing_step=f"screenshot:{filename}", media_type="image/png")

    def capture_inspect_four_clocks(self, page: Any, *, return_to_build: bool = True) -> Dict[str, str]:
        page.get_by_test_id("workspace-tab-inspect").click(timeout=5000)
        clocks: Dict[str, str] = {}
        for k in INSPECT_CLOCK_TEST_IDS:
            loc = page.get_by_test_id(k)
            if loc.count() > 0:
                clocks[k] = loc.first.inner_text(timeout=3000).strip()
        self.transition_proof.four_clocks = clocks
        fm_raw = clocks.get("diag-clock-first-frame-ms", "")
        if fm_raw.endswith(" ms"):
            try:
                self.transition_proof.first_drawable_ms = float(fm_raw[:-3].strip())
            except ValueError:
                pass
        fit_raw = clocks.get("diag-clock-fit-completed-ms", "")
        if fit_raw.endswith(" ms"):
            try:
                self.transition_proof.complete_frame_ms = float(fit_raw[:-3].strip())
            except ValueError:
                pass
        if return_to_build:
            page.get_by_test_id("workspace-tab-build").click(timeout=5000)
        self.checkpoint("inspect_four_clocks", clocks=clocks)
        return clocks

    def capture_failure_evidence(self) -> None:
        if self._failure_captured:
            return
        self._failure_captured = True
        if self._active_page is not None:
            # Rule #4: Capture last unaltered screen FIRST, then Inspect 4-clocks, redacted errors, and service log!
            try:
                fail_png = self.att_dir / "99_failure_untouched.png"
                self._active_page.screenshot(path=fail_png, timeout=5000)
                stamp_png_provenance(
                    fail_png,
                    attempt_id=self.attempt_id,
                    candidate_digest=self.environment_proof.candidate_digest,
                    step="failure_untouched",
                )
                self.register_artifact(
                    "screenshot_failure_untouched",
                    fail_png,
                    producing_step="failure_capture",
                    media_type="image/png",
                )
            except Exception as cap_exc:
                self.events.append({"step": "failure_screenshot_unavailable", "reason": str(cap_exc)})
            try:
                self.capture_inspect_four_clocks(self._active_page, return_to_build=False)
            except Exception as clk_exc:
                self.events.append({"step": "failure_inspect_unavailable", "reason": str(clk_exc)})

        if self._service_log_reader is not None:
            try:
                tail_txt = self._service_log_reader()
                if tail_txt:
                    log_out = self.att_dir / "service_log_tail.txt"
                    log_out.write_text(redact_secrets(tail_txt, self.secrets), encoding="utf-8")
                    self.register_artifact("service_log_tail", log_out, producing_step="failure_capture")
            except Exception:
                pass

    def finalize(
        self,
        automation_outcome: str,
        *,
        expected_summary: str,
        observed_summary: str,
        error_message: Optional[str] = None,
        byte_check_sha256: Optional[Dict[str, str]] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if automation_outcome in ("FAIL", "BLOCKED"):
            self.capture_failure_evidence()
        self._close_last_context()
        elapsed_s = round(time.monotonic() - self.started_monotonic, 3)
        rev_verdict = "PENDING_REVIEW" if self.planned_cell.requires_human_review else "NOT_APPLICABLE"
        assertions_list = self.recorder.to_list()
        disp = compute_cell_disposition(
            automation_outcome=automation_outcome,
            review_verdict=rev_verdict,
            requires_human_review=self.planned_cell.requires_human_review,
            assertions=assertions_list,
            required_assertion_names=self.planned_cell.required_assertions,
            artifact_verification_passed=True,
        )

        manifest_dicts = [a.to_dict() for a in self.artifacts]
        atomic_write_json(
            self.att_dir / "artifact_manifest.json",
            {
                "schema_version": SCHEMA_VERSION_V2,
                "attempt_id": self.attempt_id,
                "candidate_digest": self.environment_proof.candidate_digest,
                "artifacts": manifest_dicts,
            },
        )

        result_payload: Dict[str, Any] = {
            "schema_version": SCHEMA_VERSION_V2,
            "attempt_id": self.attempt_id,
            "cell_key": self.planned_cell.cell_key.key_string(),
            "scenario_id": self.planned_cell.cell_key.scenario_id,
            "related_findings": list(self.planned_cell.related_findings),
            "candidate_digest": self.environment_proof.candidate_digest,
            "started_utc": self.started_utc,
            "completed_utc": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": elapsed_s,
            "automation_outcome": automation_outcome,
            "review_verdict": rev_verdict,
            "cell_disposition": disp,
            "expected": expected_summary,
            "observed": observed_summary,
            "error": redact_secrets(error_message, self.secrets) if error_message else None,
            "assertions": assertions_list,
            "artifact_manifest": manifest_dicts,
            "byte_check_sha256": byte_check_sha256 or {},
            "environment_proof": self.environment_proof.to_dict(),
            "transition_proof": self.transition_proof.to_dict(),
            "lineage": self.lineage.to_dict(),
            "events": self.events,
            "page_errors": self.page_errors,
            "console_errors": self.console_errors,
        }
        if extra_fields:
            result_payload.update(extra_fields)

        atomic_write_json(self.att_dir / "result.json", result_payload)
        self.planned_cell.status = disp
        self.planned_cell.attempt_id = self.attempt_id
        if self._on_persist_ledger:
            self._on_persist_ledger()
        return result_payload


def make_environment_proof(
    *,
    requested_target: str,
    observed_origin: str,
    health: Dict[str, Any],
    browser_family: str,
    browser_version: str,
    width: int,
    context_temperature: str,
    service_store_temperature: str,
    parts_model_cache_state: str,
    data_dir: Optional[Path],
    runner_file: Path,
    fixture_paths: Sequence[Path] = (),
) -> EnvironmentProof:
    cand_digest = str(health.get("candidate_digest") or "UNKNOWN")
    try:
        git_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except Exception:
        git_sha = "UNKNOWN"

    fix_hashes: Dict[str, str] = {}
    for fp in fixture_paths:
        if fp.is_file():
            fix_hashes[fp.name] = hashlib.sha256(fp.read_bytes()).hexdigest()

    d_str = safe_display_path(data_dir) if data_dir is not None else "REMOTE_OR_EXTERNAL"
    ident_ok = bool(health.get("status") == "ok" and health.get("backend_sha256") and cand_digest != "UNKNOWN"
                    and health.get("static_ui_index_sha256") not in (None, "ABSENT"))
    return EnvironmentProof(
        requested_target=requested_target,
        observed_origin=observed_origin,
        identity_verified=ident_ok,
        candidate_digest=cand_digest,
        app_version=str(health.get("version") or "UNKNOWN"),
        kernel_version=str(health.get("kernel_version") or "UNKNOWN"),
        backend_sha256=str(health.get("backend_sha256") or "UNKNOWN"),
        static_ui_index_sha256=str(health.get("static_ui_index_sha256") or "UNKNOWN"),
        harness_commit=git_sha,
        runner_sha256=hashlib.sha256(runner_file.read_bytes()).hexdigest(),
        fixture_hashes=fix_hashes,
        browser_family=browser_family,
        browser_version=browser_version,
        os_platform=platform.platform(),
        viewport=f"{width}x900",
        device_input="desktop_pointer_and_keyboard",
        context_temperature=context_temperature,
        service_store_temperature=service_store_temperature,
        parts_model_cache_state=parts_model_cache_state,
        effective_ai_ldraw_data_dir=d_str,
        effective_mixer_data_dir=d_str,
        ldraw_library_present=str(bool(health.get("ldraw_library_available", True))),
        active_providers={"mlx_disabled": str(bool(health.get("mlx_disabled", True)))},
    )


def finalize_planned_ledger_and_v2_summary(
    run_dir: Path,
    planned_cells: Sequence[PlannedCell],
    *,
    candidate_digest: str,
    profile: str,
    requested_selectors: Optional[Sequence[str]],
    matrix_scope: Optional[Dict[str, Any]] = None,
    prior_run_dir: Optional[Path] = None,
    catalogue: Optional[ScenarioCatalogue] = None,
) -> Dict[str, Any]:
    cat = catalogue or load_scenario_catalogue()
    attempts_by_ck: Dict[str, Dict[str, Any]] = {}
    attempts_root = run_dir / "attempts"
    if attempts_root.is_dir():
        for att_dir in sorted(p for p in attempts_root.iterdir() if p.is_dir()):
            res_p = att_dir / "result.json"
            start_p = att_dir / "start.json"
            if res_p.is_file():
                obj = json.loads(res_p.read_text(encoding="utf-8"))
                ck = str(obj.get("cell_key") or "")
                if ck:
                    attempts_by_ck[ck] = obj
            elif start_p.is_file():
                st = json.loads(start_p.read_text(encoding="utf-8"))
                ck = str(st.get("cell_key") or "")
                if ck:
                    attempts_by_ck[ck] = {
                        **st,
                        "automation_outcome": "INCOMPLETE",
                        "review_verdict": "NOT_APPLICABLE",
                        "cell_disposition": "INCOMPLETE",
                        "assertions": [],
                    }

    for pc in planned_cells:
        ck = pc.cell_key.key_string()
        if ck in attempts_by_ck:
            pc.status = str(attempts_by_ck[ck].get("cell_disposition") or "INCOMPLETE")
            pc.attempt_id = str(attempts_by_ck[ck].get("attempt_id") or pc.attempt_id or "")

    atomic_write_json(
        run_dir / "planned_ledger.json",
        {
            "schema_version": SCHEMA_VERSION_V2,
            "candidate_digest": candidate_digest,
            "profile": profile,
            "prior_run_dir": safe_display_path(prior_run_dir) if prior_run_dir else None,
            "matrix_scope": matrix_scope,
            "requested_selectors": list(requested_selectors) if requested_selectors else None,
            "planned_cells": [pc.to_dict() for pc in planned_cells],
        },
    )

    v2_summary = derive_capability_and_coverage_summary(planned_cells, attempts_by_ck, cat)
    v2_summary["candidate_digest"] = candidate_digest
    v2_summary["profile"] = profile
    v2_summary["run_dir"] = safe_display_path(run_dir)
    v2_summary["prior_run_dir"] = safe_display_path(prior_run_dir) if prior_run_dir else None
    atomic_write_json(run_dir / "run_summary.v2.json", v2_summary)
    return v2_summary
