#!/usr/bin/env python3
"""
Side-by-Side Aircraft Recognizability Comparison Renderer (`scripts/render_aircraft_side_by_side_comparison.py`, Issue #16 `Phase A3`).

Renders a deterministic side-by-side 4-view presentation sheet comparing the pre-Issue-#16 boxy
open-catalog airplane (`airplane_touching_unclutched_94.mpd`) against the `Rev 2` sculpted aircraft
(`airplane_calibrated_tabletop.mpd` or a freshly generated `.mpd`) for identified human review while
keeping `human_recognition_status == "UNMEASURED"` until moderated human scoring is recorded.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from mixer_architect.verification.dual_renderer import render_presentation_4view  # noqa: E402
from mixer_architect.verification.expressiveness_telemetry import (  # noqa: E402
    extract_silhouette_and_catalog_telemetry,
)

DEFAULT_OLD_MPD = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "airplane_v081_touching_unclutched_94"
    / "airplane_touching_unclutched_94.mpd"
)
DEFAULT_NEW_MPD = (
    REPO_ROOT / "tests" / "fixtures" / "airplane_v082_calibrated" / "airplane_calibrated_tabletop.mpd"
)


def render_side_by_side_aircraft_comparison_png(
    *,
    old_mpd_text: str,
    new_mpd_text: str,
    out_path: Path,
    panel_size: int = 240,
    old_label: str = "Pre-Issue #16 Boxy Open-Catalog Airplane",
    new_label: str = "Rev 2 Sculpted Open-Catalog Airplane",
) -> Path:
    img_old = render_presentation_4view(old_mpd_text, panel_size=panel_size).convert("RGB")
    img_new = render_presentation_4view(new_mpd_text, panel_size=panel_size).convert("RGB")
    tel_old = extract_silhouette_and_catalog_telemetry(old_mpd_text, subject_domain="VEHICLE_AIRCRAFT")
    tel_new = extract_silhouette_and_catalog_telemetry(new_mpd_text, subject_domain="VEHICLE_AIRCRAFT")

    header_h = 68
    gutter = 20
    pad = 16
    w_tot = pad * 2 + img_old.width + gutter + img_new.width
    h_tot = pad * 2 + header_h + max(img_old.height, img_new.height)

    canvas = Image.new("RGB", (w_tot, h_tot), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)

    left_x = pad
    right_x = pad + img_old.width + gutter
    y_img = pad + header_h

    draw.text((left_x, pad), old_label, fill=(248, 250, 252))
    draw.text(
        (left_x, pad + 22),
        (
            f"rect={tel_old['rectangular_box_fraction']:.3f}  "
            f"sculpt={tel_old['sculpted_slope_wedge_tile_fraction']:.3f}  "
            f"stud={tel_old['exposed_upward_studded_area_fraction']:.3f}  "
            f"span={tel_old['wingspan_to_fuselage_width']}"
        ),
        fill=(148, 163, 184),
    )

    draw.text((right_x, pad), new_label, fill=(248, 250, 252))
    draw.text(
        (right_x, pad + 22),
        (
            f"rect={tel_new['rectangular_box_fraction']:.3f}  "
            f"sculpt={tel_new['sculpted_slope_wedge_tile_fraction']:.3f}  "
            f"stud={tel_new['exposed_upward_studded_area_fraction']:.3f}  "
            f"span={tel_new['wingspan_to_fuselage_width']}"
        ),
        fill=(56, 189, 248),
    )

    canvas.paste(img_old, (left_x, y_img))
    canvas.paste(img_new, (right_x, y_img))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Render side-by-side pre-vs-Rev2 aircraft comparison PNG.")
    parser.add_argument("--old-mpd", type=Path, default=DEFAULT_OLD_MPD)
    parser.add_argument("--new-mpd", type=Path, default=DEFAULT_NEW_MPD)
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "UAT" / "runs" / "aircraft_side_by_side_comparison.png",
    )
    parser.add_argument("--panel-size", type=int, default=240)
    args = parser.parse_args()

    render_side_by_side_aircraft_comparison_png(
        old_mpd_text=args.old_mpd.read_text(encoding="utf-8"),
        new_mpd_text=args.new_mpd.read_text(encoding="utf-8"),
        out_path=args.out,
        panel_size=args.panel_size,
    )
    print(str(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
