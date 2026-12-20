"""
Unified Exact-Origin Validation, Public-Demo Rate Limiting & Studio Session Authentication
(`src/mixer_studio_server/security.py`, `N08`, `N09`).

Guarantees:
  - **Exact parsed hostname Origin checks (`N08`):** Rejects lookalike domains (`http://localhost.evil.example`,
    `http://127.0.0.1.evil.example`, `http://test-attacker.example`), malformed URLs, and non-HTTP(S) schemes
    identically across HTTP and WebSocket entrypoints.
  - **Dual Bearer + `HttpOnly; SameSite=Strict` Session Cookie Auth (`N09`):** Allows programmatic CLI/API
    callers to pass `Authorization: Bearer <token>`, while the browser Studio exchanges the user-entered token
    once at `POST /api/auth/session` for an `HttpOnly; SameSite=Strict` HMAC-signed session cookie that
    transparently authenticates `fetch`, `EventSource`, `WebSocket`, and `/ldraw` asset requests without
    scattering secrets into URLs!
  - **Opt-In Public Demo Guardrails (`MIXER_PUBLIC_DEMO=1`):** Honors proxy `X-Forwarded-Host` for exact
    same-host CSRF checks while rejecting cross-site origins, supports env-pinned `MIXER_SESSION_SECRET`,
    and enforces bounded per-client-IP sliding-window rate limits on CPU-heavy synthesis/planning routes.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import secrets
import threading
import time
from typing import Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlparse

from fastapi import Request, WebSocket

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MIXER_SESSION_COOKIE = "mixer_studio_session"


def _extract_host_without_port(host_header: Optional[str]) -> Optional[str]:
    if not host_header:
        return None
    raw = host_header.split(",", 1)[0].strip()
    if not raw:
        return None
    try:
        parsed = urlparse(f"http://{raw}")
        return (parsed.hostname or "").lower() or None
    except Exception:
        return None


def effective_request_host(headers: Mapping[str, str], *, allow_forwarded: bool = False) -> Optional[str]:
    """Resolve active `Host` header, honoring `X-Forwarded-Host` only when proxy/LAN/public-demo mode is active."""
    if allow_forwarded:
        xf_host = headers.get("x-forwarded-host", "").split(",", 1)[0].strip()
        if xf_host:
            return xf_host
    return headers.get("host")


def extract_client_ip(request: Request, *, trust_forwarded: bool = False) -> str:
    """Resolve client IP for rate limiting, honoring `X-Real-IP` / `X-Forwarded-For` behind trusted proxies."""
    if trust_forwarded:
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            return real_ip
        xff = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        if xff:
            return xff
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def is_allowed_origin(
    origin: Optional[str],
    *,
    allow_lan: bool = False,
    request_host_header: Optional[str] = None,
) -> bool:
    """
    Validate an HTTP or WebSocket `Origin` header by exact parsed hostname (`N08`):
      - Rejects missing/invalid scheme, credentials in URL, or missing hostname.
      - Allows exact loopback hostnames (`127.0.0.1`, `localhost`, `::1`).
      - When `allow_lan=True` (including `public_demo=True`), also allows exact same-host origin matching
        the request's active `Host` / `X-Forwarded-Host` header.
    """
    if not origin:
        return False
    try:
        parsed = urlparse(origin.strip())
    except Exception:
        return False

    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        return False

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return False
    if hostname in LOOPBACK_HOSTS:
        return True

    if allow_lan and request_host_header:
        req_host = _extract_host_without_port(request_host_header)
        if req_host and hostname == req_host:
            return True

    return False


class SlidingWindowRateLimiter:
    """Bounded thread-safe per-client sliding-window rate limiter for CPU-heavy public demo endpoints."""

    def __init__(
        self,
        max_requests: int = 12,
        window_s: float = 60.0,
        max_tracked_clients: int = 2048,
    ) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_s = max(1.0, float(window_s))
        self.max_tracked_clients = max(32, int(max_tracked_clients))
        self._lock = threading.Lock()
        self._hits_by_client: Dict[str, List[float]] = {}

    def allow(self, client_key: str) -> Tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_s
        key = client_key or "unknown"
        with self._lock:
            hits = [ts for ts in self._hits_by_client.get(key, []) if ts >= cutoff]
            if len(hits) >= self.max_requests:
                self._hits_by_client[key] = hits
                retry_after = max(1, int(math.ceil(self.window_s - (now - hits[0]))))
                return False, retry_after
            if not hits and len(self._hits_by_client) >= self.max_tracked_clients and key not in self._hits_by_client:
                oldest_key = next(iter(self._hits_by_client))
                self._hits_by_client.pop(oldest_key, None)
            hits.append(now)
            self._hits_by_client[key] = hits
            return True, 0


class StudioAuthManager:
    """Manages `--auth-token` (`MIXER_STUDIO_TOKEN`) verification and signed `HttpOnly` browser sessions."""

    def __init__(
        self,
        auth_token: Optional[str] = None,
        *,
        allow_lan: bool = False,
        public_demo: bool = False,
        session_secret: Optional[bytes] = None,
        session_ttl_s: int = 43200,
        max_failed_login_attempts: int = 8,
        login_lockout_window_s: float = 60.0,
    ) -> None:
        self.auth_token: Optional[str] = auth_token or None
        self.allow_lan: bool = bool(allow_lan)
        self.public_demo: bool = bool(public_demo)
        self.session_ttl_s: int = int(session_ttl_s)
        self.max_failed_login_attempts: int = max(3, int(max_failed_login_attempts))
        self.login_lockout_window_s: float = max(1.0, float(login_lockout_window_s))
        env_secret = (os.environ.get("MIXER_SESSION_SECRET") or "").strip()
        if session_secret is not None:
            self._session_secret: bytes = bytes(session_secret)
        elif env_secret:
            self._session_secret = hashlib.sha256(env_secret.encode("utf-8")).digest()
        else:
            self._session_secret = secrets.token_bytes(32)
        self._failed_login_lock = threading.Lock()
        self._failed_logins_by_client: Dict[str, List[float]] = {}

    def is_login_rate_limited(self, client_key: str) -> bool:
        if not self.auth_required:
            return False
        now = time.monotonic()
        cutoff = now - self.login_lockout_window_s
        with self._failed_login_lock:
            attempts = [ts for ts in self._failed_logins_by_client.get(client_key, []) if ts >= cutoff]
            if attempts:
                self._failed_logins_by_client[client_key] = attempts
            else:
                self._failed_logins_by_client.pop(client_key, None)
            return len(attempts) >= self.max_failed_login_attempts

    def record_login_failure(self, client_key: str) -> None:
        if not self.auth_required:
            return
        now = time.monotonic()
        cutoff = now - self.login_lockout_window_s
        with self._failed_login_lock:
            if len(self._failed_logins_by_client) >= 1024 and client_key not in self._failed_logins_by_client:
                oldest_key = next(iter(self._failed_logins_by_client))
                self._failed_logins_by_client.pop(oldest_key, None)
            attempts = [ts for ts in self._failed_logins_by_client.get(client_key, []) if ts >= cutoff]
            attempts.append(now)
            self._failed_logins_by_client[client_key] = attempts

    def clear_login_failures(self, client_key: str) -> None:
        with self._failed_login_lock:
            self._failed_logins_by_client.pop(client_key, None)

    @property
    def auth_required(self) -> bool:
        return bool(self.auth_token)

    def verify_raw_token(self, candidate: Optional[str]) -> bool:
        if not self.auth_token:
            return True
        if not candidate:
            return False
        return hmac.compare_digest(candidate.strip(), self.auth_token)

    def issue_session_cookie_value(self) -> str:
        issued = str(int(time.time()))
        nonce = secrets.token_hex(12)
        payload = f"{issued}.{nonce}"
        sig = hmac.new(self._session_secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def verify_session_cookie_value(self, cookie_val: Optional[str]) -> bool:
        if not cookie_val:
            return False
        parts = cookie_val.split(".")
        if len(parts) != 3:
            return False
        issued_s, nonce, sig_hex = parts
        if not issued_s.isdigit() or not nonce or not sig_hex:
            return False
        payload = f"{issued_s}.{nonce}"
        expected_sig = hmac.new(self._session_secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig_hex, expected_sig):
            return False
        age = time.time() - int(issued_s)
        return -60 <= age <= self.session_ttl_s

    def is_http_authenticated(self, request: Request) -> bool:
        if not self.auth_required:
            return True
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            if self.verify_raw_token(auth_hdr[7:]):
                return True
        cookie_val = request.cookies.get(MIXER_SESSION_COOKIE)
        if self.verify_session_cookie_value(cookie_val):
            # Cookie-authenticated mutating requests with an Origin header must match same-host/loopback (CSRF guard)
            origin = request.headers.get("origin")
            if origin and request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
                allow_same_host = self.allow_lan or self.public_demo
                host_hdr = effective_request_host(request.headers, allow_forwarded=allow_same_host)
                if not is_allowed_origin(
                    origin,
                    allow_lan=allow_same_host,
                    request_host_header=host_hdr,
                ):
                    return False
            return True
        return False

    def is_ws_authorized(self, websocket: WebSocket) -> bool:
        origin = websocket.headers.get("origin")
        allow_unauth_same_host = self.public_demo
        host_hdr = effective_request_host(
            websocket.headers,
            allow_forwarded=(self.allow_lan or self.public_demo),
        )

        if not self.auth_required:
            # Unauthenticated local mode: Origin MUST be exact loopback (`N08`);
            # public_demo=True additionally permits exact same-host origin (`wss://ai-ldraw-mixer.vercel.app`).
            if origin and not is_allowed_origin(
                origin,
                allow_lan=allow_unauth_same_host,
                request_host_header=host_hdr,
            ):
                return False
            return True

        # Authenticated mode: check Bearer header or query token first (CLI/scripts)
        auth_hdr = websocket.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer ") and self.verify_raw_token(auth_hdr[7:]):
            return True
        tok_q = websocket.query_params.get("token", "")
        if tok_q and self.verify_raw_token(tok_q):
            return True

        # Browser session cookie check + mandatory Origin check when Origin header is present
        cookie_val = websocket.cookies.get(MIXER_SESSION_COOKIE)
        if self.verify_session_cookie_value(cookie_val):
            if origin and not is_allowed_origin(
                origin,
                allow_lan=(self.allow_lan or self.public_demo),
                request_host_header=host_hdr,
            ):
                return False
            return True
        return False
