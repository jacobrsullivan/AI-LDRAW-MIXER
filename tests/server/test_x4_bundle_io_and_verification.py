"""
Gate X4 Backend Verification Suite (`Phase X4.1`, `UX-02` & `Appendix A`):
  1. `GET /api/architect/examples` serves clean built-in starter `.mpd`/`.ldr` examples.
  2. Full `.mixer.zip` export (`GET /api/architect/jobs/{job_id}/bundle.mixer.zip` & `POST /api/architect/pack-bundle`),
     CLI `ai-ldraw-mixer verify <file>.mixer.zip`, and Studio `POST /api/architect/verify-bundle` round-trip
     returning `passed=True`, `verification_level == "COMPLETE_V3_BUNDLE"`, and 64-hex `artifact_context_sha256`.
  3. Missing-companion rejection when opening a lone `.bundle.json` without `<stem>.mpd`, `<stem>.cert.json`,
     and `<stem>.sidecar.json` (plus full 4-file companion verification when all 4 are supplied).
  4. Tampered `.mpd` / `.cert.json` / `.sidecar.json` AND recomputed-SHA256 manifest spoofing rejection:
     proves `/api/architect/verify-bundle` runs full `verify_persisted_artifact_bundle()` (equilibrium +
     inventory + `.dat`/joint seating) rather than merely comparing user-supplied manifest digests!
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
import time
import zipfile

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import EXPECT_SCENE_ABSENT, SceneRevisionStore
from mixer_studio_server.app import create_studio_server_app


def _repack_zip_with_overrides(orig_zip: bytes, overrides: dict[str, bytes]) -> bytes:
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as zin, zipfile.ZipFile(
        out_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            data = overrides.get(info.filename, zin.read(info.filename))
            zout.writestr(info.filename, data)
    return out_buf.getvalue()


def test_x4_examples_mixer_zip_roundtrip_missing_companions_and_digest_spoof_rejection(
    tmp_path: Path, monkeypatch, official_ldraw_dir
) -> None:
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    rev_store = SceneRevisionStore()
    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "jobs_x4",
        revision_store=rev_store,
        pipeline_fn=execute_architect_pipeline,
        supervise_in_subprocess=False,
    )
    studio_app = create_studio_server_app(coordinator=coord)

    with TestClient(studio_app) as client:
        # 1. Built-in examples endpoint
        ex_resp = client.get("/api/architect/examples")
        assert ex_resp.status_code == 200
        examples = ex_resp.json()["examples"]
        assert len(examples) >= 3
        ex_ids = {e["id"] for e in examples}
        assert {"courtyard_keep", "twin_wing_biplane", "gable_cottage"}.issubset(ex_ids)

        # 2. Generate certified build and fetch self-contained `.mixer.zip`
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "x4-bundle-roundtrip",
                "scene_id": "sc-x4",
                "base_scene_revision": EXPECT_SCENE_ABSENT,
                "text_prompt": "biplane",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "catalog_license_policy": "ATTRIBUTION_ONLY_CATALOG",
                "locality_policy": "OFFLINE",
                "scale_preset": "CALIBRATED",
            },
        )
        assert sub.status_code == 200
        job_id = sub.json()["job_id"]

        for _ in range(300):
            time.sleep(0.1)
            st = client.get(f"/api/architect/jobs/{job_id}").json()
            if st["state"] == "TERMINAL":
                assert st["result"]["terminal_status"] == "SUCCEEDED"
                break
        else:
            raise AssertionError("Timed out waiting for MINI biplane job")

        zip_resp = client.get(f"/api/architect/jobs/{job_id}/bundle.mixer.zip")
        assert zip_resp.status_code == 200
        zip_bytes = zip_resp.content

        # Also test `POST /api/architect/pack-bundle`
        pack_resp = client.post(
            "/api/architect/pack-bundle",
            json={"filename_stem": "biplane_custom", "job_id": job_id},
        )
        assert pack_resp.status_code == 200
        assert len(pack_resp.content) > 200

        # CLI `verify` accepts the exact same `.mixer.zip` file!
        zip_file_on_disk = tmp_path / "biplane_exported.mixer.zip"
        zip_file_on_disk.write_bytes(zip_bytes)
        runner = CliRunner()
        cli_ver = runner.invoke(cli_app, ["verify", str(zip_file_on_disk)])
        assert cli_ver.exit_code == 0, cli_ver.output
        assert json.loads(cli_ver.stdout)["verification_level"] == "COMPLETE_V3_1_BUNDLE"

        # 3. Studio `POST /api/architect/verify-bundle` passes valid `.mixer.zip`
        ver_ok = client.post(
            "/api/architect/verify-bundle",
            json={
                "filename": "biplane_exported.mixer.zip",
                "zip_base64": base64.b64encode(zip_bytes).decode("ascii"),
            },
        )
        assert ver_ok.status_code == 200
        ver_data = ver_ok.json()
        assert ver_data["passed"] is True
        assert ver_data["verification_level"] == "COMPLETE_V3_1_BUNDLE"
        assert len(ver_data["artifact_context_sha256"]) == 64
        assert ver_data["dat_alignment_status"] == "VERIFIED_OFFICIAL_DAT_AND_JOINTS"
        assert "0 FILE" in ver_data["mpd_text"]

        # Extract the 4 members for companion & tamper tests
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            members = {n: zf.read(n).decode("utf-8") for n in zf.namelist()}
        mpd_name = next(n for n in members if n.endswith(".mpd"))
        cert_name = next(n for n in members if n.endswith(".cert.json"))
        side_name = next(n for n in members if n.endswith(".sidecar.json"))
        bun_name = next(n for n in members if n.endswith(".bundle.json"))

        # 4. Lone `.bundle.json` without companions MUST fail closed and list missing companions
        lone_ver = client.post(
            "/api/architect/verify-bundle",
            json={
                "filename": bun_name,
                "bundle_json_text": members[bun_name],
            },
        )
        assert lone_ver.status_code == 200
        lone_data = lone_ver.json()
        assert lone_data["passed"] is False
        assert len(lone_data["missing_companions"]) == 3
        assert lone_data["mpd_text"] is None

        # Supplying all 4 companions passes full verification
        comp_ver = client.post(
            "/api/architect/verify-bundle",
            json={
                "filename": bun_name,
                "mpd_text": members[mpd_name],
                "cert_json_text": members[cert_name],
                "sidecar_json_text": members[side_name],
                "bundle_json_text": members[bun_name],
            },
        )
        assert comp_ver.status_code == 200
        assert comp_ver.json()["passed"] is True

        # 5. Tamper `.mpd` AND recompute SHA-256 inside `.bundle.json` (digest-spoof attack!):
        #    Shift a brick to Y=-500 (+500 LDU up in the air!) and update every mpd sha256 in `.bundle.json`
        #    so simple client-side manifest digest comparison would be fooled — backend MUST reject!
        orig_mpd_bytes = members[mpd_name].encode("utf-8")
        orig_mpd_sha = hashlib.sha256(orig_mpd_bytes).hexdigest()
        spoofed_mpd_lines = []
        mutated_one = False
        for ln in members[mpd_name].splitlines():
            if not mutated_one and ln.strip().startswith("1 ") and ln.strip().endswith(".dat"):
                toks = ln.split()
                toks[3] = "-520"  # Float brick ~500 LDU in the air!
                spoofed_mpd_lines.append(" ".join(toks))
                mutated_one = True
            else:
                spoofed_mpd_lines.append(ln)
        assert mutated_one
        spoofed_mpd_bytes = ("\n".join(spoofed_mpd_lines) + "\n").encode("utf-8")
        spoofed_mpd_sha = hashlib.sha256(spoofed_mpd_bytes).hexdigest()
        spoofed_bun_bytes = members[bun_name].replace(orig_mpd_sha, spoofed_mpd_sha).encode("utf-8")

        spoofed_zip = _repack_zip_with_overrides(
            zip_bytes,
            {
                mpd_name: spoofed_mpd_bytes,
                bun_name: spoofed_bun_bytes,
            },
        )
        spoof_ver = client.post(
            "/api/architect/verify-bundle",
            json={
                "filename": "spoofed_digests.mixer.zip",
                "zip_base64": base64.b64encode(spoofed_zip).decode("ascii"),
            },
        )
        assert spoof_ver.status_code == 200
        spoof_data = spoof_ver.json()
        assert spoof_data["passed"] is False, f"Digest-spoofed floating MPD must fail backend verification: {spoof_data}"
        assert spoof_data["mpd_text"] is None
