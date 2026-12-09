"""
Deterministically sync `vendor/topo_brick/` verbatim from published `topographical-tensors`
(`Phase E0` Upstream Cutover & Zero-Shim Parity Gate).

Guarantees:
  1. `vendor/topo_brick/` contains **zero** local shims or edits — every file is copied byte-for-byte
     from `src/topo_brick/` of the pinned upstream release tag/commit (`v5.4.1`).
  2. Writes `vendor/UPSTREAM_LOCK.json` recording the upstream repository URL, tag, 40-char commit SHA,
     package version, and SHA-256 digest of every tracked file under `vendor/topo_brick/`.
  3. Supports `--check` to verify 100% byte-for-byte parity in CI/tests without mutating the tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, Tuple


DEFAULT_UPSTREAM_REPO = "https://github.com/jacobrsullivan/topographical-tensors.git"
DEFAULT_UPSTREAM_TAG = "v5.4.1"

_IGNORED_NAMES = {"__pycache__", ".DS_Store"}
_IGNORED_SUFFIXES = {".pyc", ".pyo"}


def _is_ignored(rel_path: Path) -> bool:
    if any(part in _IGNORED_NAMES for part in rel_path.parts):
        return True
    if rel_path.suffix in _IGNORED_SUFFIXES:
        return True
    return False


def compute_directory_sha256_map(root_dir: Path) -> Dict[str, str]:
    if not root_dir.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {root_dir}")
    out: Dict[str, str] = {}
    for p in sorted(root_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root_dir)
        if _is_ignored(rel):
            continue
        out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _extract_upstream_metadata(source_repo: Path, fallback_tag: str) -> Tuple[str, str]:
    commit_sha = subprocess.check_output(
        ["git", "-C", str(source_repo), "rev-parse", "HEAD"], text=True
    ).strip()
    version_str = fallback_tag.lstrip("v")
    pyproj = source_repo / "pyproject.toml"
    if pyproj.is_file():
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproj.read_text(encoding="utf-8"))
        if m:
            version_str = m.group(1).strip()
    return commit_sha, version_str


def verify_vendor_lock(repo_root: Path) -> Tuple[bool, list[str]]:
    vendor_tb = repo_root / "vendor" / "topo_brick"
    lock_path = repo_root / "vendor" / "UPSTREAM_LOCK.json"
    errors: list[str] = []
    if not lock_path.is_file():
        return False, [f"Missing lockfile: {lock_path}"]
    if not vendor_tb.is_dir():
        return False, [f"Missing vendored package directory: {vendor_tb}"]

    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    expected_map: Dict[str, str] = dict(lock_data.get("files_sha256", {}))
    actual_map = compute_directory_sha256_map(vendor_tb)

    extra_files = sorted(set(actual_map.keys()) - set(expected_map.keys()))
    missing_files = sorted(set(expected_map.keys()) - set(actual_map.keys()))
    mismatched_files = sorted(
        rel for rel in (set(actual_map.keys()) & set(expected_map.keys())) if actual_map[rel] != expected_map[rel]
    )

    if extra_files:
        errors.append(f"Untracked/local shim files inside vendor/topo_brick: {extra_files}")
    if missing_files:
        errors.append(f"Missing upstream files inside vendor/topo_brick: {missing_files}")
    if mismatched_files:
        errors.append(f"Modified files inside vendor/topo_brick (SHA-256 mismatch): {mismatched_files}")
    if int(lock_data.get("file_count", -1)) != len(expected_map):
        errors.append(
            f"UPSTREAM_LOCK.json file_count={lock_data.get('file_count')} != len(files_sha256)={len(expected_map)}"
        )

    return len(errors) == 0, errors


def sync_from_source_repo(
    repo_root: Path,
    source_repo: Path,
    *,
    upstream_repo_url: str = DEFAULT_UPSTREAM_REPO,
    upstream_tag: str = DEFAULT_UPSTREAM_TAG,
) -> Dict[str, object]:
    src_tb = source_repo / "src" / "topo_brick"
    if not src_tb.is_dir():
        raise FileNotFoundError(f"Expected upstream package at {src_tb}")

    commit_sha, pkg_version = _extract_upstream_metadata(source_repo, upstream_tag)
    src_hashes = compute_directory_sha256_map(src_tb)

    vendor_tb = repo_root / "vendor" / "topo_brick"
    if vendor_tb.exists():
        shutil.rmtree(vendor_tb)
    vendor_tb.mkdir(parents=True, exist_ok=True)

    for rel_posix in sorted(src_hashes.keys()):
        src_file = src_tb / rel_posix
        dst_file = vendor_tb / rel_posix
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)

    dst_hashes = compute_directory_sha256_map(vendor_tb)
    if dst_hashes != src_hashes:
        raise RuntimeError("Post-copy SHA-256 verification failed!")

    lock_payload: Dict[str, object] = {
        "schema_version": "1.0",
        "package_name": "topo_brick",
        "upstream_distribution": "topographical-tensors",
        "upstream_repo": upstream_repo_url,
        "upstream_tag": upstream_tag,
        "upstream_commit": commit_sha,
        "upstream_version": pkg_version,
        "file_count": len(dst_hashes),
        "files_sha256": dst_hashes,
    }
    lock_path = repo_root / "vendor" / "UPSTREAM_LOCK.json"
    lock_path.write_text(json.dumps(lock_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return lock_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync or verify verbatim upstream topo_brick in vendor/topo_brick/.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify vendor/topo_brick/ byte-for-byte against vendor/UPSTREAM_LOCK.json without modifying files.",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="Local checkout of topographical-tensors at the target tag/commit (clones --git-url if omitted).",
    )
    parser.add_argument("--git-url", type=str, default=DEFAULT_UPSTREAM_REPO)
    parser.add_argument("--ref", type=str, default=DEFAULT_UPSTREAM_TAG)
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    if args.check:
        ok, errs = verify_vendor_lock(repo_root)
        if not ok:
            print(json.dumps({"verified": False, "errors": errs}, indent=2), file=sys.stderr)
            sys.exit(1)
        lock_data = json.loads((repo_root / "vendor" / "UPSTREAM_LOCK.json").read_text(encoding="utf-8"))
        print(
            json.dumps(
                {
                    "verified": True,
                    "upstream_tag": lock_data.get("upstream_tag"),
                    "upstream_commit": lock_data.get("upstream_commit"),
                    "upstream_version": lock_data.get("upstream_version"),
                    "file_count": lock_data.get("file_count"),
                },
                indent=2,
            )
        )
        return

    if args.source_dir is not None:
        summary = sync_from_source_repo(
            repo_root, args.source_dir.resolve(), upstream_repo_url=args.git_url, upstream_tag=args.ref
        )
    else:
        with tempfile.TemporaryDirectory(prefix="tt_upstream_sync_") as tmp:
            clone_dir = Path(tmp) / "topographical-tensors"
            subprocess.run(
                ["git", "clone", "--depth", "1", "--branch", args.ref, args.git_url, str(clone_dir)],
                check=True,
            )
            summary = sync_from_source_repo(
                repo_root, clone_dir, upstream_repo_url=args.git_url, upstream_tag=args.ref
            )

    print(
        json.dumps(
            {
                "synced": True,
                "upstream_tag": summary["upstream_tag"],
                "upstream_commit": summary["upstream_commit"],
                "upstream_version": summary["upstream_version"],
                "file_count": summary["file_count"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
