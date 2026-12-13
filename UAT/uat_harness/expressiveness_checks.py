"""
Record-Only UAT 3D Silhouette & Catalog Expressiveness Telemetry Helper
(`UAT/uat_harness/expressiveness_checks.py`).

Implements Issue `#19` (`Track #19a`, `Phase V3a`, zero `ast.Assert` statements):
  - Evaluates `extract_silhouette_and_catalog_telemetry()` deterministically in 3D LDU
    and records the telemetry map on `AttemptExecutionContext` without failing existing
    bundle/silhouette scenarios (`record-only` UAT rollout).
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.verification.expressiveness_telemetry import (  # noqa: E402
    extract_silhouette_and_catalog_telemetry,
)


def record_mpd_expressiveness_telemetry(
    ctx_exec: Any,
    mpd_text: str,
    *,
    label: str,
    inventory_mode: str = "OPEN_CATALOG",
    subject_domain: Optional[str] = None,
    prompt: Optional[str] = None,
    bundle_dict: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute and attach record-only 3D LDU & mold-taxonomy telemetry onto `ctx_exec`."""
    safe_label = re.sub(r"[^a-zA-Z0-9_-]+", "_", label).strip("_") or "model"
    telemetry = extract_silhouette_and_catalog_telemetry(
        mpd_text,
        inventory_mode=inventory_mode,
        subject_domain=subject_domain,
        prompt=prompt,
        bundle_dict=bundle_dict,
    )
    ctx_exec.record_active_mpd(mpd_text, safe_label)
    ctx_exec.expressiveness_telemetry_by_label[safe_label] = telemetry
    ctx_exec.events.append(
        {
            "step": f"expressiveness_telemetry:{safe_label}",
            "rectangular_box_fraction": telemetry["rectangular_box_fraction"],
            "sculpted_slope_wedge_tile_fraction": telemetry["sculpted_slope_wedge_tile_fraction"],
            "exposed_upward_studded_area_fraction": telemetry["exposed_upward_studded_area_fraction"],
            "open_catalog_blockiness_flagged": telemetry["open_catalog_blockiness_flagged"],
        }
    )
    return telemetry
