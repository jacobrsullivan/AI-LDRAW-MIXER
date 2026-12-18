"""
Build `assets/inventories/bricklink_part_numbers.json` from the official LDraw library.

An LDraw part file names its BrickLink number in `0 !KEYWORDS BrickLink <number>`, usually only when the two
differ. This table keeps those that differ, so exports work without the library installed.

Usage: python scripts/build_bricklink_part_numbers.py [--ldraw-dir PATH] [--check]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
for entry in (str(REPO_ROOT / "src"), str(REPO_ROOT / "vendor")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

OUT_PATH = REPO_ROOT / "src/mixer_architect/assets/inventories/bricklink_part_numbers.json"
_NUMBER = re.compile(r"^[0-9a-z]+(?:-[0-9a-z]+)?$", re.I)


def _header(path: Path) -> str:
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        return "".join(line for _, line in zip(range(60), fh))


def _bricklink_numbers(header: str) -> List[str]:
    found = []
    for line in re.findall(r"^0 !KEYWORDS (.*)$", header, re.M):
        for word in line.split(","):
            m = re.match(r"^\s*BrickLink\s+(\S+)\s*$", word, re.I)
            if m and _NUMBER.match(m.group(1)):
                found.append(m.group(1).lower())
    return list(dict.fromkeys(found))


def build(parts_dir: Path) -> Dict[str, object]:
    from topo_brick.interface.ldraw_shadow_catalog_compiler import COMBINED_BRICK_CATALOG

    to_bricklink: Dict[str, str] = {}
    redirected: Dict[str, bool] = {}
    for part_id in sorted(COMBINED_BRICK_CATALOG):
        path = parts_dir / f"{part_id}.dat"
        if not path.is_file():
            continue
        header = _header(path)
        redirected[part_id] = bool(re.search(r"^0 ~Moved to ", header, re.M))
        numbers = _bricklink_numbers(header)
        # A part listed under several BrickLink numbers has no single right answer, so it is left out.
        if len(numbers) == 1 and numbers[0] != part_id:
            to_bricklink[part_id] = numbers[0]

    # Read a BrickLink number back as another LDraw part only when that is the single sensible answer: one part
    # claims it, and LDraw has no real part of its own under the same number.
    claims: Dict[str, List[str]] = {}
    for part_id, number in to_bricklink.items():
        claims.setdefault(number, []).append(part_id)
    from_bricklink = {
        number: parts[0]
        for number, parts in sorted(claims.items())
        if len(parts) == 1 and redirected.get(number, True)
    }
    return {
        "source": "LDraw parts library, '0 !KEYWORDS BrickLink' lines (CC BY 4.0)",
        "ldraw_to_bricklink": to_bricklink,
        "bricklink_to_ldraw": from_bricklink,
    }


def main(argv: Optional[List[str]] = None) -> int:
    from mixer_architect.verification.ldraw_datum_guard import resolve_ldraw_library_dir

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ldraw-dir", type=Path, default=None)
    ap.add_argument("--check", action="store_true", help="Exit 1 if the packaged table is out of date")
    args = ap.parse_args(argv)
    root = resolve_ldraw_library_dir(args.ldraw_dir)
    if root is None:
        print("LDraw library not found. Run 'ai-ldraw-mixer bootstrap-ldraw' first.", file=sys.stderr)
        return 2
    text = json.dumps(build(root / "parts"), indent=1, sort_keys=True) + "\n"
    if args.check:
        same = OUT_PATH.is_file() and OUT_PATH.read_text(encoding="utf-8") == text
        print("up to date" if same else "OUT OF DATE")
        return 0 if same else 1
    OUT_PATH.write_text(text, encoding="utf-8")
    data = json.loads(text)
    print(f"{len(data['ldraw_to_bricklink'])} numbers differ; {len(data['bricklink_to_ldraw'])} can be read back")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
