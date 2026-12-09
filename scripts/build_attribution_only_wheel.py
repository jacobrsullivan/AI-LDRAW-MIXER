"""
Build an Attribution-Only (`CC-BY-4.0` + `MIT`, zero `CC-BY-SA-4.0` Tier-B LDCad Shadow records)
Python wheel of `ai-ldraw-mixer` (`F18` / `V4.2` / `DATA_LICENSE.md` compliance helper).

Strips `CC-BY-SA-4.0` (`TIER_B_*` / `cc_by_sa_4_0`) entries consistently across:
  1. `topo_brick/interface/compiled_ldraw_catalog.json.gz` + `compiled_catalog_manifest.json`
  2. `topo_brick/interface/compiled_mold_retrieval_index.npz`
  3. `topo_brick/interface/compiled_landmark_detail_index.json.gz`
while keeping the source repository checkout completely untouched.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

import numpy as np


def _get_curated_extended_ids(repo_root: Path) -> set[str]:
    vendor_dir = str(repo_root / "vendor")
    if vendor_dir not in sys.path:
        sys.path.insert(0, vendor_dir)
    from topo_brick.interface.brick_catalog import EXTENDED_BRICK_CATALOG

    return {str(k).lower() for k in EXTENDED_BRICK_CATALOG.keys()}


def build_attribution_only_wheel(out_dir: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    out_dir.mkdir(parents=True, exist_ok=True)
    uv_bin = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    if not Path(uv_bin).is_file():
        raise FileNotFoundError(f"uv binary not found at {uv_bin}")

    curated_ids = _get_curated_extended_ids(repo_root)

    with tempfile.TemporaryDirectory(prefix="mixer_attr_wheel_") as tmp:
        stage = Path(tmp) / "repo"
        shutil.copytree(
            repo_root,
            stage,
            ignore=shutil.ignore_patterns(
                ".git", ".venv", "node_modules", "dist", "dist-*", "build", "*.egg-info", "__pycache__", ".pytest_cache"
            ),
        )

        iface_dir = stage / "vendor" / "topo_brick" / "interface"
        cat_gz = iface_dir / "compiled_ldraw_catalog.json.gz"
        if not cat_gz.is_file():
            raise FileNotFoundError(f"Expected compiled catalog at {cat_gz}")

        # 1. Strip TIER_B / CC-BY-SA records from `compiled_ldraw_catalog.json.gz`
        with gzip.open(cat_gz, "rt", encoding="utf-8") as f:
            data = json.load(f)

        parts = data.get("parts", {})
        cleaned_parts = {
            pid: rec
            for pid, rec in parts.items()
            if not str(rec.get("t", "")).startswith("TIER_B")
            and "CC-BY-SA" not in str(rec.get("connector_license", ""))
            and "CC-BY-SA" not in str(rec.get("provenance", {}).get("connector_license", ""))
        }
        allowed_mold_ids = curated_ids | {str(k).lower() for k in cleaned_parts.keys()}

        data["parts"] = cleaned_parts
        data["total_compiled_parts"] = len(cleaned_parts)
        data["tier_counts"] = {"TIER_C_LDRAW_PRIMITIVE_GEOMETRIC": len(cleaned_parts)}
        data["attribution_only_stripped"] = True
        data["cc_by_sa_records_included"] = 0

        with gzip.open(cat_gz, "wt", encoding="utf-8") as f_out:
            json.dump(data, f_out, sort_keys=True)

        new_gz_sha = hashlib.sha256(cat_gz.read_bytes()).hexdigest()
        man_path = iface_dir / "compiled_catalog_manifest.json"
        if man_path.is_file():
            man_data = json.loads(man_path.read_text(encoding="utf-8"))
            man_data["catalog_gz_sha256"] = new_gz_sha
            man_data["total_compiled_parts"] = len(cleaned_parts)
            man_data["tier_counts"] = {"TIER_C_LDRAW_PRIMITIVE_GEOMETRIC": len(cleaned_parts)}
            man_data["attribution_only_stripped"] = True
            man_data.pop("connector_license_shadow", None)
            man_data.pop("shadow_source", None)
            man_path.write_text(json.dumps(man_data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        # 2. Strip `cc_by_sa_4_0` & unkept molds from `compiled_mold_retrieval_index.npz`
        retr_npz = iface_dir / "compiled_mold_retrieval_index.npz"
        if retr_npz.is_file():
            with np.load(io.BytesIO(retr_npz.read_bytes()), allow_pickle=False) as idx_data:
                meta = json.loads(bytes(idx_data["meta_json"]).decode("utf-8"))
            kept_molds = [
                m
                for m in meta.get("molds", [])
                if str(m.get("l", "")) == "cc_by_4_0" and str(m.get("id", "")).lower() in allowed_mold_ids
            ]
            meta["molds"] = kept_molds
            meta["total_catalog_parts"] = len(allowed_mold_ids)
            meta["attribution_only_stripped"] = True

            v_mold_idx: list[int] = []
            v_u64: list[int] = []
            v_n6: list[list[float]] = []
            buildable_list = [m for m in kept_molds if bool(m.get("b")) and bool(m.get("f"))]
            for b_idx, m in enumerate(buildable_list):
                for fp in m.get("fp", []):
                    u_t = [int(u_s) for u_s in fp[4]]
                    nz_cells = [u for u in u_t if u != 0]
                    if not nz_cells:
                        continue
                    nz_cells.sort(key=lambda u: bin(u).count("1"))
                    v_mold_idx.append(b_idx)
                    v_u64.append(nz_cells[0])
                    v_n6.append([float(x) for x in fp[5]])

            meta_bytes = json.dumps(meta, sort_keys=True, separators=(",", ":")).encode("utf-8")
            buf = io.BytesIO()
            np.savez_compressed(
                buf,
                meta_json=np.frombuffer(meta_bytes, dtype=np.uint8),
                pose_mold_idx=np.asarray(v_mold_idx, dtype=np.int32),
                pose_rep_u64=np.asarray(v_u64, dtype=np.uint64),
                pose_normals_6d=np.asarray(v_n6, dtype=np.float32).reshape((-1, 6)) if v_n6 else np.zeros((0, 6), dtype=np.float32),
            )
            retr_npz.write_bytes(buf.getvalue())

        # 3. Strip `cc_by_sa_4_0` & unkept molds from `compiled_landmark_detail_index.json.gz`
        lm_gz = iface_dir / "compiled_landmark_detail_index.json.gz"
        if lm_gz.is_file():
            lm_data = json.loads(gzip.decompress(lm_gz.read_bytes()).decode("utf-8"))
            if isinstance(lm_data.get("records"), list):
                cleaned_records = [
                    ent
                    for ent in lm_data["records"]
                    if str(ent.get("license_tier", "")) == "cc_by_4_0"
                    and str(ent.get("part_id", "")).lower() in allowed_mold_ids
                ]
                lm_data["records"] = cleaned_records
                lm_data["total_records"] = len(cleaned_records)
            elif isinstance(lm_data.get("roles"), dict):
                cleaned_roles = {
                    role: [
                        ent
                        for ent in entries
                        if str(ent.get("license_tier", "")) == "cc_by_4_0"
                        and str(ent.get("part_id", "")).lower() in allowed_mold_ids
                    ]
                    for role, entries in lm_data.get("roles", {}).items()
                }
                lm_data["roles"] = cleaned_roles
            lm_data["attribution_only_stripped"] = True
            lm_gz.write_bytes(
                gzip.compress(json.dumps(lm_data, sort_keys=True).encode("utf-8"), mtime=0)
            )

        # 4. Record build-pinned stripped catalog SHA-256 digests (`v5.2.1` `S8` `trusted_custom_catalog_sha256`)
        sha_out = subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import json, sys; sys.path.insert(0, sys.argv[1]); "
                "from topo_brick.evaluation.independent_verifier import compute_catalog_sha256; "
                "print(json.dumps({s: compute_catalog_sha256(schema_version=s, recompute_from_disk=True) for s in ('1.0.0', '1.1.0', '1.1.1')}))",
                str(stage / "vendor"),
            ],
            text=True,
        ).strip()
        attr_lock_path = stage / "src" / "mixer_architect" / "assets" / "attribution_only_catalog_lock.json"
        attr_lock_path.write_text(
            json.dumps(
                {
                    "attribution_only_stripped": True,
                    "catalog_sha256_by_schema": json.loads(sha_out),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )

        subprocess.run([uv_bin, "build", "--wheel", "--out-dir", str(out_dir)], cwd=str(stage), check=True)

    wheels = sorted(out_dir.glob("ai_ldraw_mixer-*.whl"))
    if not wheels:
        raise RuntimeError(f"No wheel produced in {out_dir}")
    whl = wheels[-1]

    with zipfile.ZipFile(whl, "r") as zf:
        raw_cat = zf.read("topo_brick/interface/compiled_ldraw_catalog.json.gz")
        raw_retr = zf.read("topo_brick/interface/compiled_mold_retrieval_index.npz")
        raw_lm = zf.read("topo_brick/interface/compiled_landmark_detail_index.json.gz")

    packaged_data = json.loads(gzip.decompress(raw_cat).decode("utf-8"))
    assert packaged_data.get("attribution_only_stripped") is True
    assert all(not str(r.get("t", "")).startswith("TIER_B") for r in packaged_data.get("parts", {}).values())
    with np.load(io.BytesIO(raw_retr), allow_pickle=False) as r_npz:
        r_meta = json.loads(bytes(r_npz["meta_json"]).decode("utf-8"))
    assert all(str(m.get("l")) == "cc_by_4_0" for m in r_meta.get("molds", []))
    lm_pkg = json.loads(gzip.decompress(raw_lm).decode("utf-8"))
    if isinstance(lm_pkg.get("records"), list):
        assert all(str(e.get("license_tier")) == "cc_by_4_0" for e in lm_pkg["records"])
    else:
        assert all(
            str(e.get("license_tier")) == "cc_by_4_0"
            for entries in lm_pkg.get("roles", {}).values()
            for e in entries
        )
    return whl


def main() -> None:
    parser = argparse.ArgumentParser(description="Build attribution-only ai-ldraw-mixer wheel.")
    parser.add_argument("--out-dir", type=Path, default=Path("dist-attribution-only"))
    args = parser.parse_args()
    whl = build_attribution_only_wheel(args.out_dir.resolve())
    print(json.dumps({"wheel": str(whl), "cc_by_sa_stripped": True}, indent=2))


if __name__ == "__main__":
    main()
