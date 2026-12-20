"""
Vercel Container Function ASGI Entrypoint (`src/mixer_studio_server/vercel_entry.py`).

Runs the unified FastAPI Studio Server on Vercel Fluid Compute (`Dockerfile.vercel`) with:
  - Single-worker authority (`workers=1`) honoring `enforce_single_worker_authority()`,
  - In-process worker thread execution (`supervise_in_subprocess=False` by default on `2 GB / 1 vCPU`
    containers to avoid duplicate `400 MB` Python process trees while keeping cooperative cancellation),
  - Cold-instance CAS initialization (`allow_cold_instance_cas_create=True`) so autoscaled / scale-to-zero
    container instances commit cleanly across requests,
  - Same-host `Origin` CSRF validation + per-IP sliding-window rate limiting (`public_demo=True`).
"""

from __future__ import annotations

import os

from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_studio_server.app import create_studio_server_app

os.environ.setdefault("MIXER_PUBLIC_DEMO", "1")
os.environ.setdefault("MIXER_DISABLE_MLX", "1")

_coordinator = ArchitectJobCoordinator(
    max_concurrent_jobs=int(os.environ.get("MIXER_DEMO_MAX_CONCURRENT_JOBS") or "1"),
    max_queued_jobs=int(os.environ.get("MIXER_DEMO_MAX_QUEUED_JOBS") or "4"),
    max_retained_jobs=int(os.environ.get("MIXER_DEMO_MAX_RETAINED_JOBS") or "24"),
    supervise_in_subprocess=(os.environ.get("MIXER_SUPERVISE_SUBPROCESS") == "1"),
    allow_cold_instance_cas_create=True,
)

app = create_studio_server_app(
    coordinator=_coordinator,
    public_demo=True,
)
