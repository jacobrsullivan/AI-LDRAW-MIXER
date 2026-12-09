"""
Unified Studio Server for `AI-LDRAW-MIXER` (`src/mixer_studio_server/`).

Serves:
  - Fast `< 100 ms` Pre-Flight Scale & Budget Preview (`/api/architect/preflight`)
  - Multi-format Inventory Parsing & BrickLink XML / Rebrickable CSV BOM Export (`/api/inventory/*`)
  - Async SSE Generative Architect Jobs (`/api/architect/jobs*`)
  - Shared Official LDraw `.dat` & `LDConfig.ldr` Geometry Library (`/api/parts/*`, `/ldraw/*`)
  - Warm `< 25 ms` Interactive Physics, Port-Snap & Stress Heatmap Session (`/api/session/*`, `WS /live`)
  - Built Single-Page Studio Frontend (`frontend/dist`)
"""

from mixer_studio_server.app import create_studio_server_app

__all__ = ["create_studio_server_app"]
