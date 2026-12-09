"""
Phase Y0 Pre-Implementation Exit Gate (`Gate Y0`):
`tests/architect/test_y0_baseline_fixture_integrity.py`

Verifies that pre-change `topo_brick` `v5.2.1` (`d6af74c`) golden parity fixtures (`Route A`, `Route B`,
and `CERT_IMPORTED_EDIT_STATIC`) and the genuine `bundle_version == "3.0"` baseline archive are frozen,
pair `(brick_instance_id, submodel_instance_path, part_id, resolved_color_id, world_R_rounded, world_t_rounded)`
so color swaps cannot hide inside an unchanged multiset, and carry mandatory `100%` official `.dat` +
joint-seating verification (`MISSING_DAT_LIBRARY` rejected).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from mixer_architect.contracts import DatAlignmentStatus
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.verification.artifact_delivery import (
    verify_and_unpack_mixer_zip_bytes,
    verify_persisted_artifact_bundle,
)
from mixer_architect.verification.ldraw_datum_guard import (
    verify_delivered_mpd_dat_and_joints,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "kernel_contract_v521"
V30_BUNDLE_DIR = REPO_ROOT / "tests" / "fixtures" / "bundles_v30_baseline"

REQUIRED_FIXTURE_IDS = (
    "route_a_biplane_open",
    "route_a_biplane_attribution",
    "route_a_castle_10698_400",
    "route_b_mesh_hollow",
    "route_b_photo_relief",
    "edit_frontier_addition",
    "edit_submodel_replacement",
    "edit_structural_repair",
)


def _compute_paired_instances(mpd_text: str) -> list[dict]:
    leaves, _ = parse_mpd_world_instances(mpd_text)
    rows = [
        {
            "brick_instance_id": lf.brick_instance_id,
            "submodel_instance_path": list(lf.submodel_instance_path),
            "part_id": lf.part_id,
            "resolved_color_id": int(lf.resolved_color_id),
            "world_R_rounded": [list(r) for r in lf.world_R_rounded],
            "world_t_rounded": list(lf.world_t_rounded),
        }
        for lf in leaves
    ]
    rows.sort(key=lambda r: (r["brick_instance_id"], r["submodel_instance_path"]))
    return rows


def test_y0_prechange_v521_golden_fixtures_paired_identity_and_dat_coverage(
    official_ldraw_dir: Path,
) -> None:
    manifest_path = FIXTURES_DIR / "manifest.json"
    assert manifest_path.is_file(), f"Missing Phase Y0 manifest at {manifest_path}"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["topo_brick_version"] == "5.2.1"

    ldraw_dir = official_ldraw_dir
    assert ldraw_dir is not None and (ldraw_dir / "parts").is_dir(), (
        "Gate Y0 requires official LDRAW_DIR so .dat coverage and joint gaps are genuinely verified."
    )

    for cid in REQUIRED_FIXTURE_IDS:
        assert cid in manifest["fixtures"], f"Missing required Phase Y0 fixture {cid!r}"
        f_path = FIXTURES_DIR / f"{cid}.json"
        assert f_path.is_file()
        data = json.loads(f_path.read_text(encoding="utf-8"))

        # 1. Reject non-evidence (`MISSING_DAT_LIBRARY` with 0.0 gap must never pass!)
        assert data["dat_alignment_status"] == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS.value
        assert data["resolved_dat_leaves"] == data["num_parts"] > 0
        assert data["total_leaves"] == data["num_parts"]
        assert float(data["max_joint_gap_ldu"]) <= 0.5

        # 2. Re-parse MPD and verify paired (instance_id, mold, color, pose) digest
        recomputed_rows = _compute_paired_instances(data["mpd_text"])
        assert recomputed_rows == data["paired_instances"]
        recomputed_sha = hashlib.sha256(
            json.dumps(recomputed_rows, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert recomputed_sha == data["paired_instances_sha256"]

        # 3. Prove a color swap between two bricks changes `paired_instances_sha256` even when multiset is unchanged
        if len(recomputed_rows) >= 2:
            distinct_pair = None
            for i in range(len(recomputed_rows)):
                for j in range(i + 1, len(recomputed_rows)):
                    if (
                        recomputed_rows[i]["part_id"] == recomputed_rows[j]["part_id"]
                        and recomputed_rows[i]["resolved_color_id"] != recomputed_rows[j]["resolved_color_id"]
                    ):
                        distinct_pair = (i, j)
                        break
                if distinct_pair is not None:
                    break
            if distinct_pair is not None:
                i0, j0 = distinct_pair
                swapped = [dict(r) for r in recomputed_rows]
                swapped[i0]["resolved_color_id"], swapped[j0]["resolved_color_id"] = (
                    swapped[j0]["resolved_color_id"],
                    swapped[i0]["resolved_color_id"],
                )
                swapped_sha = hashlib.sha256(
                    json.dumps(swapped, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                assert swapped_sha != data["paired_instances_sha256"]

        # 4. Re-verify live official .dat & signed joint seating against delivered MPD text
        live_dat = verify_delivered_mpd_dat_and_joints(
            data["mpd_text"],
            ldraw_dir_override=ldraw_dir,
            require_full_dat_coverage=True,
        )
        assert live_dat.status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert live_dat.resolved_dat_leaves == data["num_parts"]
        assert live_dat.max_joint_gap_ldu <= float(data["joint_gap_tolerance_ldu"])


def test_y0_genuine_v30_baseline_bundle_and_zip_fixture() -> None:
    mpd_p = V30_BUNDLE_DIR / "v30_biplane.mpd"
    zip_p = V30_BUNDLE_DIR / "v30_biplane.mixer.zip"
    bundle_p = V30_BUNDLE_DIR / "v30_biplane.bundle.json"
    assert mpd_p.is_file() and zip_p.is_file() and bundle_p.is_file()

    b_data = json.loads(bundle_p.read_text(encoding="utf-8"))
    assert b_data["bundle_version"] == "3.0"
    assert "intent_interpretation" not in b_data
    assert "target_fidelity" not in b_data

    ok_loose, sum_loose = verify_persisted_artifact_bundle(mpd_p)
    assert ok_loose is True
    assert sum_loose["verification_level"] == "COMPLETE_V3_BUNDLE"

    ok_zip, sum_zip = verify_and_unpack_mixer_zip_bytes(zip_p.read_bytes())
    assert ok_zip is True
    assert sum_zip["verification_level"] == "COMPLETE_V3_BUNDLE"
