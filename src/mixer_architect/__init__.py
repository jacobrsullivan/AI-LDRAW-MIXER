"""mixer_architect: Certified semantic intent compiler & target conditioner for AI-LDRAW-MIXER."""

from __future__ import annotations

import sys
import types

__version__ = "0.8.1"


def _ensure_posix_resource_shim_if_missing() -> None:
    """Provide a minimal `resource` fallback on non-POSIX hosts (Windows) without altering verbatim `vendor/topo_brick`."""
    if "resource" in sys.modules:
        return
    try:
        import resource as _res  # noqa: F401
    except ImportError:  # pragma: no cover - Windows lacks stdlib `resource`
        shim = types.ModuleType("resource")
        shim.RUSAGE_SELF = 0  # type: ignore[attr-defined]
        shim.RLIMIT_AS = 9  # type: ignore[attr-defined]
        shim.getrusage = lambda _who=0: types.SimpleNamespace(ru_maxrss=0)  # type: ignore[attr-defined]
        shim.setrlimit = lambda _res_id, _limits: None  # type: ignore[attr-defined]
        sys.modules["resource"] = shim


_ensure_posix_resource_shim_if_missing()
