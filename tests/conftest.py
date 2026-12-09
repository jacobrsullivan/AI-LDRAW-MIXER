"""
Shared Pytest Configuration & Official LDraw Library Availability Gate (`tests/conftest.py`).

Behavior for tests requiring the external ~478 MB official LDraw `.dat` library (`official_ldraw_dir`):
  - When `LDRAW_DIR` (or `MIXER_DATA_DIR/ldraw/official`) is present, returns the resolved `Path`.
  - When absent AND `MIXER_REQUIRE_LDRAW=1` is set (mandatory in CI), fails closed via `pytest.fail(...)`
    so CI can never silently skip `.dat` alignment or WebGL part-loading gates.
  - When absent in a local contributor checkout without `MIXER_REQUIRE_LDRAW=1`, cleanly skips with
    an actionable hint pointing to `ai-ldraw-mixer bootstrap-ldraw`.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest

from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir


def require_official_ldraw_dir() -> Path:
    ldraw_dir = resolve_ldraw_library_dir()
    if ldraw_dir is not None and (ldraw_dir / "parts").is_dir():
        return ldraw_dir

    msg = (
        "Official LDraw Parts Library not found. Run 'uv run ai-ldraw-mixer bootstrap-ldraw' "
        "or export LDRAW_DIR=/path/to/ldraw."
    )
    if os.environ.get("MIXER_REQUIRE_LDRAW", "").strip() == "1":
        pytest.fail(f"MIXER_REQUIRE_LDRAW=1 enforced: {msg}")
    pytest.skip(msg)


@pytest.fixture(scope="module")
def official_ldraw_dir() -> Path:
    return require_official_ldraw_dir()
