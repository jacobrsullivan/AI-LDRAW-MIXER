"""
Unified Single-Process FastAPI Studio Application (`src/mixer_studio_server/app.py`, `v0.8.1`).

Combines:
  - `ArchitectJobCoordinator` (`/api/architect/jobs*`)
  - `< 100 ms` Pre-Flight Scale & Budget Preview (`/api/architect/preflight`)
  - Restart-Resilient Opaque Upload Staging (`/api/architect/upload-media` -> `upload_id`, `N10`)
  - Browser Session Auth (`/api/auth/status`, `/api/auth/session`, `/api/auth/logout`, `N09`)
  - Shared Exact-Origin Loopback / LAN Guard & Streamed `36 MiB` Body Limit (`N08`, `N10`)
  - Building Instructions (`/api/instructions/*`): checked plan, Studio-drawn pictures, PDF booklet
  - Inventory Parse & BOM Export (`/api/inventory/*`) + LDraw Assets (`/api/parts/*`, `/ldraw/*`)
  - Warm `< 25 ms` Session Physics & WebSocket Snapping (`/api/session/*`)
  - Packaged Self-Contained Studio Frontend (`static_ui/` in wheel, dev fallback to `frontend/dist`)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import multiprocessing
import os
from pathlib import Path
import signal
import sys
import threading
import time
from typing import Any, Dict, Optional, Sequence, Tuple

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.contracts import default_mixer_data_dir
from mixer_architect.coordinator import ArchitectJobCoordinator, create_architect_api_app
from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir
from mixer_studio_server.routes_bundle_io import router as bundle_io_router
from mixer_studio_server.routes_instructions import InstructionStore, router as instructions_router
from mixer_studio_server.routes_inventory import router as inventory_router
from mixer_studio_server.routes_ldraw_assets import router as ldraw_assets_router
from mixer_studio_server.routes_preflight import router as preflight_router
from mixer_studio_server.security import (
    MIXER_SESSION_COOKIE,
    SlidingWindowRateLimiter,
    StudioAuthManager,
    effective_request_host,
    extract_client_ip,
    is_allowed_origin,
)
from mixer_studio_server.ws_session import StudioPhysicsSessionManager, router as ws_session_router

MAX_DECODED_MEDIA_BYTES = 25 * 1024 * 1024  # 25 MiB decoded binary limit
MAX_HTTP_BODY_BYTES = 36 * 1024 * 1024  # 36 MiB raw HTTP body limit (covers 25 MiB base64 JSON envelope)


class _PayloadTooLargeError(Exception):
    pass


class MediaUploadBase64Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=256)
    content_base64: str = Field(min_length=1, max_length=36_000_000)


class AuthSessionLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=512)


class UploadMediaStore:
    """
    Server-side opaque `upload_id` registry with bounded TTL cleanup and disk reconciliation across
    service restarts (`F16` + `N10`, zero orphan leaks and zero client path injection).
    """

    def __init__(self, uploads_dir: Optional[Path] = None, ttl_s: float = 3600.0, max_items: int = 128) -> None:
        self.uploads_dir = uploads_dir or (default_mixer_data_dir() / "jobs" / "uploads")
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.ttl_s = float(ttl_s)
        self.max_items = max(16, int(max_items))
        self._lock = threading.Lock()
        self._entries: Dict[str, Tuple[str, Path, float]] = {}
        self._reconcile_existing_files_on_disk()

    @staticmethod
    def _classify_ext(ext: str) -> Optional[str]:
        low = ext.lower()
        if low in (".png", ".jpg", ".jpeg", ".webp"):
            return "image"
        if low in (".stl", ".obj", ".ply", ".glb", ".off"):
            return "mesh"
        return None

    def _reconcile_existing_files_on_disk(self) -> None:
        with self._lock:
            now = time.time()
            for p in sorted(self.uploads_dir.iterdir(), key=lambda f: f.stat().st_mtime if f.exists() else 0.0):
                if not p.is_file() or not p.name.startswith("upl_"):
                    continue
                kind = self._classify_ext(p.suffix)
                if kind is None:
                    p.unlink(missing_ok=True)
                    continue
                mtime = p.stat().st_mtime
                if (now - mtime) > self.ttl_s:
                    p.unlink(missing_ok=True)
                    continue
                upload_id = p.stem
                self._entries[upload_id] = (kind, p, mtime)
            self._evict_expired_locked()

    def _evict_expired_locked(self) -> None:
        now = time.time()
        expired = [uid for uid, (_, _, ts) in self._entries.items() if (now - ts) > self.ttl_s]
        for uid in expired:
            _, p, _ = self._entries.pop(uid, ("", Path(), 0.0))
            p.unlink(missing_ok=True)
        while len(self._entries) > self.max_items:
            oldest_uid = min(self._entries.items(), key=lambda kv: kv[1][2])[0]
            _, p_old, _ = self._entries.pop(oldest_uid)
            p_old.unlink(missing_ok=True)

    def register_upload(self, filename: str, data: bytes) -> Tuple[str, str, str]:
        ext = Path(filename).suffix.lower()
        kind = self._classify_ext(ext) or "mesh"
        digest = hashlib.sha256(data).hexdigest()[:20]
        upload_id = f"upl_{digest}"
        out_path = self.uploads_dir / f"{upload_id}{ext}"
        out_path.write_bytes(data)
        with self._lock:
            self._entries[upload_id] = (kind, out_path, time.time())
            self._evict_expired_locked()
        return upload_id, digest[:16], kind

    def resolve_upload(self, upload_id: str) -> Tuple[str, Path]:
        with self._lock:
            self._evict_expired_locked()
            rec = self._entries.get(upload_id)
        if rec is None or not rec[1].is_file():
            raise HTTPException(status_code=404, detail=f"Unknown or expired upload_id {upload_id!r}")
        return rec[0], rec[1]


def _backend_digest(package_roots: Sequence[Path]) -> str:
    """Fingerprint shipped Python modules and model/kernel assets, excluding caches and the UI."""
    digest = hashlib.sha256()
    for root in sorted(package_roots):
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if "__pycache__" in rel.parts or rel.parts[0] == "static_ui" or not path.is_file():
                continue
            if path.suffix in (".pyc", ".pyo") or path.name.startswith("."):
                continue
            digest.update(f"{root.name}/{rel.as_posix()}".encode("utf-8") + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _frontend_dist_dir() -> Path:
    pkg_static = Path(__file__).resolve().parent / "static_ui"
    if (pkg_static / "index.html").is_file():
        return pkg_static
    repo_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    return repo_dist


class _StreamedBodySizeLimitMiddleware:
    """
    ASGI wrapper counting actual streamed `http.request` body bytes (`N10`) so chunked transfers
    omitting or spoofing `Content-Length` cannot bypass `MAX_HTTP_BODY_BYTES`.
    """

    def __init__(self, app: Any, max_bytes: int = MAX_HTTP_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = int(max_bytes)

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        for k_hdr, v_hdr in scope.get("headers") or ():
            if k_hdr.lower() == b"content-length":
                try:
                    if int(v_hdr.decode("ascii").strip()) > self.max_bytes:
                        resp = JSONResponse(
                            status_code=413,
                            content={"detail": f"Request payload exceeds {self.max_bytes} byte limit."},
                        )
                        await resp(scope, receive, send)
                        return
                except ValueError:
                    pass

        seen_bytes = 0

        async def _limited_receive() -> Dict[str, Any]:
            nonlocal seen_bytes
            message = await receive()
            if message.get("type") == "http.request":
                chunk = message.get("body", b"")
                seen_bytes += len(chunk)
                if seen_bytes > self.max_bytes:
                    raise _PayloadTooLargeError()
            return message

        exceeded = False

        async def _guarded_receive() -> Dict[str, Any]:
            nonlocal seen_bytes, exceeded
            message = await receive()
            if message.get("type") == "http.request":
                chunk = message.get("body", b"")
                seen_bytes += len(chunk)
                if seen_bytes > self.max_bytes:
                    exceeded = True
                    raise _PayloadTooLargeError()
            return message

        sent_response = False

        async def _guarded_send(msg: Dict[str, Any]) -> None:
            nonlocal sent_response
            if exceeded:
                return
            if msg.get("type") == "http.response.start":
                sent_response = True
            await send(msg)

        try:
            await self.app(scope, _guarded_receive, _guarded_send)
        except BaseException as exc:
            if not exceeded and not isinstance(exc, _PayloadTooLargeError):
                raise
        if exceeded and not sent_response:
            resp = JSONResponse(
                status_code=413,
                content={"detail": f"Streamed request payload exceeds {self.max_bytes} byte limit."},
            )
            await resp(scope, receive, send)


def _parse_argv_workers(argv: Sequence[str]) -> Optional[int]:
    for idx, arg in enumerate(argv):
        if arg == "--workers" and idx + 1 < len(argv):
            try:
                return int(argv[idx + 1])
            except ValueError:
                return None
        if arg.startswith("--workers="):
            try:
                return int(arg.split("=", 1)[1])
            except ValueError:
                return None
    return None


def _detect_uvicorn_config_workers_on_stack() -> Optional[int]:
    try:
        frame = sys._getframe(1)
    except Exception:
        return None
    depth = 0
    while frame is not None and depth < 48:
        self_obj = frame.f_locals.get("self")
        if self_obj is not None and type(self_obj).__module__.startswith("uvicorn."):
            workers_val = getattr(self_obj, "workers", None)
            if isinstance(workers_val, int):
                return workers_val
            cfg_obj = getattr(self_obj, "config", None)
            if cfg_obj is not None and isinstance(getattr(cfg_obj, "workers", None), int):
                return int(cfg_obj.workers)
        frame = frame.f_back
        depth += 1
    return None


def enforce_single_worker_authority(
    explicit_workers: Optional[int] = None,
    argv: Optional[Sequence[str]] = None,
) -> None:
    """
    Fail closed whenever multi-worker execution (`workers != 1`) is requested via CLI `--workers`,
    `WEB_CONCURRENCY`, `UVICORN_WORKERS`, or `uvicorn.config.Config(workers=...)` (`Phase Y5.3`).

    `SceneRevisionStore` and `StudioPhysicsSessionManager` hold authoritative in-memory CAS state
    and warm physics sessions that require single-process authority (`workers == 1`).
    """
    violations = []
    if explicit_workers is not None and int(explicit_workers) != 1:
        violations.append(f"--workers={explicit_workers}")

    for env_key in ("WEB_CONCURRENCY", "UVICORN_WORKERS"):
        raw = (os.environ.get(env_key) or "").strip()
        if raw:
            try:
                val = int(raw)
                if val != 1:
                    violations.append(f"{env_key}={val}")
            except ValueError:
                violations.append(f"{env_key}={raw!r}")

    argv_workers = _parse_argv_workers(argv if argv is not None else sys.argv)
    if argv_workers is not None and argv_workers != 1:
        violations.append(f"argv --workers={argv_workers}")

    stack_uvicorn_workers = _detect_uvicorn_config_workers_on_stack()
    if stack_uvicorn_workers is not None and stack_uvicorn_workers != 1:
        violations.append(f"uvicorn.Config.workers={stack_uvicorn_workers}")

    if not violations:
        return

    detail = (
        "SINGLE_AUTHORITY_VIOLATION: AI-LDRAW-MIXER Studio requires single-worker authority "
        f"(workers == 1) for atomic SceneRevisionStore CAS and warm physics sessions; got {', '.join(violations)}."
    )
    sys.stderr.write(detail + "\n")
    sys.stderr.flush()

    parent_proc = multiprocessing.parent_process()
    if parent_proc is not None and stack_uvicorn_workers is not None and stack_uvicorn_workers > 1:
        # Uvicorn Multiprocess ignores USR1/USR2 and returns 0 from Multiprocess.run() on STARTUP_FAILURE;
        # SIGALRM is unhandled by Multiprocess (default Term, no core dump) while every worker self-exits via _exit(3).
        try:
            if parent_proc.pid and hasattr(signal, "SIGALRM"):
                os.kill(parent_proc.pid, signal.SIGALRM)
        except OSError:
            pass
        os._exit(3)

    raise RuntimeError(detail)


def create_studio_server_app(
    coordinator: Optional[ArchitectJobCoordinator] = None,
    *,
    allow_lan: bool = False,
    public_demo: Optional[bool] = None,
    demo_jobs_per_minute: Optional[int] = None,
    auth_token: Optional[str] = None,
    max_body_bytes: int = MAX_HTTP_BODY_BYTES,
) -> FastAPI:
    enforce_single_worker_authority()
    eff_public_demo = (
        bool(public_demo)
        if public_demo is not None
        else (os.environ.get("MIXER_PUBLIC_DEMO") == "1")
    )
    eff_jobs_per_min = (
        int(demo_jobs_per_minute)
        if demo_jobs_per_minute is not None
        else int(os.environ.get("MIXER_PUBLIC_DEMO_JOBS_PER_MIN") or "12")
    )
    eff_token = auth_token if auth_token is not None else (os.environ.get("MIXER_STUDIO_TOKEN") or None)
    auth_mgr = StudioAuthManager(auth_token=eff_token, allow_lan=allow_lan, public_demo=eff_public_demo)
    demo_rate_limiter = (
        SlidingWindowRateLimiter(max_requests=eff_jobs_per_min, window_s=60.0)
        if eff_public_demo
        else None
    )

    app = create_architect_api_app(coordinator=coordinator)
    app.title = "AI-LDRAW-MIXER Unified Studio Server"
    app.version = "0.8.1"
    app.state.allow_lan = allow_lan
    app.state.public_demo = eff_public_demo
    app.state.demo_rate_limiter = demo_rate_limiter
    app.state.auth_token = eff_token
    app.state.auth_manager = auth_mgr

    upload_store = UploadMediaStore(uploads_dir=app.state.coordinator.jobs_dir / "uploads")
    app.state.upload_store = upload_store
    app.state.upload_resolver = upload_store.resolve_upload
    app.state.instruction_store = InstructionStore(root=app.state.coordinator.jobs_dir / "instructions")
    app.state.session_manager = StudioPhysicsSessionManager(
        revision_store=app.state.coordinator.revision_store
    )

    allow_same_host_origin = (allow_lan and bool(eff_token)) or eff_public_demo
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=(
            r"^https?://[^/]+$"
            if allow_same_host_origin
            else r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$"
        ),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Last-Event-ID"],
    )

    class _LocalSecurityAndAuthASGIMiddleware:
        def __init__(self, inner_app: Any) -> None:
            self.inner_app = inner_app

        async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
            if scope.get("type") != "http":
                await self.inner_app(scope, receive, send)
                return
            request = Request(scope)
            path = request.url.path
            is_public_probe = path in ("/api/health", "/api/auth/status", "/api/auth/session", "/api/auth/logout")
            is_protected_surface = (path.startswith("/api/") or path.startswith("/ldraw/")) and not is_public_probe

            origin = request.headers.get("origin")
            if origin and (path.startswith("/api/") or path.startswith("/ldraw/")):
                req_host = effective_request_host(request.headers, allow_forwarded=allow_same_host_origin)
                if not is_allowed_origin(
                    origin,
                    allow_lan=allow_same_host_origin,
                    request_host_header=req_host,
                ):
                    resp = JSONResponse(
                        status_code=403,
                        content={"detail": f"Cross-origin request from {origin!r} blocked by origin security policy."},
                    )
                    await resp(scope, receive, send)
                    return

            if is_protected_surface and auth_mgr.auth_required:
                if not auth_mgr.is_http_authenticated(request):
                    resp = JSONResponse(
                        status_code=401,
                        content={"detail": "Authentication required (Bearer token or Studio session)."},
                    )
                    await resp(scope, receive, send)
                    return

            uat_bypass_secret = (os.environ.get("MIXER_UAT_BYPASS_TOKEN") or "").strip()
            uat_hdr = (request.headers.get("x-mixer-uat-token") or "").strip()
            force_rl_probe = request.headers.get("x-mixer-uat-test-ratelimit") == "1"
            uat_bypass_ok = bool(
                uat_bypass_secret
                and uat_hdr
                and not force_rl_probe
                and hmac.compare_digest(uat_hdr, uat_bypass_secret)
            )
            if (
                demo_rate_limiter is not None
                and not uat_bypass_ok
                and request.method.upper() == "POST"
                and path in ("/api/architect/jobs", "/api/architect/jobs/stream", "/api/instructions/plan", "/api/instructions/compile-pdf")
            ):
                client_ip = extract_client_ip(request, trust_forwarded=True)
                allowed, retry_after_s = demo_rate_limiter.allow(f"{client_ip}:{path}")
                if not allowed:
                    resp = JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(retry_after_s)},
                        content={
                            "detail": (
                                f"Public demo rate limit reached ({demo_rate_limiter.max_requests} requests/min). "
                                f"Please retry in {retry_after_s}s or run locally via `uvx ai-ldraw-mixer`."
                            )
                        },
                    )
                    await resp(scope, receive, send)
                    return

            await self.inner_app(scope, receive, send)

    app.add_middleware(_LocalSecurityAndAuthASGIMiddleware)

    app.add_middleware(_StreamedBodySizeLimitMiddleware, max_bytes=max_body_bytes)

    app.include_router(preflight_router)
    app.include_router(bundle_io_router)
    app.include_router(inventory_router)
    app.include_router(instructions_router)
    app.include_router(ldraw_assets_router)
    app.include_router(ws_session_router)

    import mixer_architect
    import topo_brick

    backend_sha = _backend_digest([
        Path(__file__).resolve().parent,
        Path(mixer_architect.__file__).resolve().parent,
        Path(topo_brick.__file__).resolve().parent,
    ])
    _cached_ui_identity: Dict[str, Any] = {}

    def _compute_ui_identity(dist: Path) -> Dict[str, Any]:
        key = str(dist.resolve()) if dist.exists() else str(dist)
        if key in _cached_ui_identity:
            return _cached_ui_identity[key]
        idx_file = dist / "index.html"
        if not idx_file.is_file():
            ident = {
                "static_ui_index_sha256": "ABSENT",
                "static_ui_bundle_sha256": "ABSENT",
            }
            _cached_ui_identity[key] = ident
            return ident
        idx_sha = hashlib.sha256(idx_file.read_bytes()).hexdigest()
        bundle_hasher = hashlib.sha256()
        for f in sorted(p for p in dist.rglob("*") if p.is_file()):
            rel = f.relative_to(dist).as_posix()
            f_sha = hashlib.sha256(f.read_bytes()).hexdigest()
            bundle_hasher.update(f"{rel}:{f_sha}\n".encode("utf-8"))
        ident = {
            "static_ui_index_sha256": idx_sha,
            "static_ui_bundle_sha256": bundle_hasher.hexdigest(),
        }
        _cached_ui_identity[key] = ident
        return ident

    @app.get("/api/health")
    def studio_health() -> Dict[str, Any]:
        dist = _frontend_dist_dir()
        ui_ident = _compute_ui_identity(dist)
        try:
            import topo_brick

            kernel_ver = str(getattr(topo_brick, "__version__", "5.4.1"))
        except Exception:
            kernel_ver = "UNKNOWN"
        ui_short = str(ui_ident["static_ui_bundle_sha256"])[:12]
        return {
            "status": "ok",
            "version": app.version,
            "kernel_version": kernel_ver,
            "candidate_digest": f"v{app.version}-kernel{kernel_ver}-ui{ui_short}-backend{backend_sha}",
            "backend_sha256": backend_sha,
            "frontend_built": (dist / "index.html").is_file(),
            "static_source": str(dist.name),
            "static_ui_index_sha256": ui_ident["static_ui_index_sha256"],
            "static_ui_bundle_sha256": ui_ident["static_ui_bundle_sha256"],
            "ldraw_library_available": resolve_ldraw_library_dir() is not None,
            "mlx_disabled": os.environ.get("MIXER_DISABLE_MLX") == "1",
            "auth_required": auth_mgr.auth_required,
            "public_demo": eff_public_demo,
        }

    @app.get("/api/auth/status")
    def auth_status(request: Request) -> Dict[str, Any]:
        return {
            "auth_required": auth_mgr.auth_required,
            "authenticated": auth_mgr.is_http_authenticated(request),
            "allow_lan": allow_lan,
            "public_demo": eff_public_demo,
        }

    @app.post("/api/auth/session")
    def create_auth_session(req: AuthSessionLoginRequest, request: Request, response: Response) -> Dict[str, Any]:
        if not auth_mgr.auth_required:
            return {"authenticated": True, "auth_required": False}
        client_key = request.client.host if request.client and request.client.host else "unknown"
        if auth_mgr.is_login_rate_limited(client_key):
            raise HTTPException(
                status_code=429,
                detail="Too many failed Studio access token attempts; wait 60 seconds before retrying.",
            )
        if not auth_mgr.verify_raw_token(req.token):
            auth_mgr.record_login_failure(client_key)
            raise HTTPException(status_code=401, detail="Invalid Studio access token.")
        auth_mgr.clear_login_failures(client_key)
        cookie_val = auth_mgr.issue_session_cookie_value()
        xf_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
        is_https = request.url.scheme == "https" or (allow_lan and xf_proto == "https")
        response.set_cookie(
            key=MIXER_SESSION_COOKIE,
            value=cookie_val,
            httponly=True,
            samesite="strict",
            secure=is_https,
            max_age=auth_mgr.session_ttl_s,
            path="/",
        )
        return {"authenticated": True, "auth_required": True}

    @app.post("/api/auth/logout")
    def clear_auth_session(response: Response) -> Dict[str, Any]:
        response.delete_cookie(key=MIXER_SESSION_COOKIE, path="/")
        return {"authenticated": not auth_mgr.auth_required}

    @app.post("/api/architect/upload-media")
    def upload_media_base64(req: MediaUploadBase64Request) -> Dict[str, Any]:
        ext = Path(req.filename).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".stl", ".obj", ".ply", ".glb", ".off"):
            raise HTTPException(status_code=400, detail=f"Unsupported upload extension {ext!r}")
        raw_b64 = req.content_base64.split(",", 1)[-1]
        try:
            data = base64.b64decode(raw_b64, validate=False)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid base64 payload: {exc}") from exc
        if len(data) > MAX_DECODED_MEDIA_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded media exceeds 25 MB limit.")

        upload_id, sha_prefix, kind = upload_store.register_upload(req.filename, data)
        return {
            "upload_id": upload_id,
            "sha256_prefix": sha_prefix,
            "bytes": len(data),
            "kind": kind,
        }

    dist_dir = _frontend_dist_dir()
    if (dist_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="studio_assets")

    @app.get("/", include_in_schema=False)
    def serve_studio_index() -> Any:
        idx = _frontend_dist_dir() / "index.html"
        if idx.is_file():
            return FileResponse(str(idx))
        return {
            "service": "AI-LDRAW-MIXER Unified Studio Server",
            "docs": "/docs",
            "note": "Build frontend/ (`npm run build`) to serve the interactive 3D Studio UI at `/`.",
        }

    return app
