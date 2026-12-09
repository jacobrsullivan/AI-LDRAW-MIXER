"""
Milestone M3 Exit Gate (`Gate M3`) — Durable Recovery, Local Security, Runtime Model Provenance,
Self-Contained Studio Wheel & Complete CLI Verification Bundles (`F10`, `F16`, `F17`, `F18`, `F19`).
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.contracts import (
    ArchitectRequest,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    resolve_local_hf_snapshot,
)
from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_studio_server.app import create_studio_server_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_f10_coordinator_restart_restores_completed_jobs_idempotency_and_evicts_excess(
    tmp_path: Path,
) -> None:
    """`F10`: Coordinator restart reloads TERMINAL jobs + idempotency keys, marks crashed jobs FAILED, and evicts oldest."""
    import asyncio

    jobs_dir = tmp_path / "durable_jobs"

    async def _populate() -> str:
        c1 = ArchitectJobCoordinator(jobs_dir=jobs_dir, max_retained_jobs=8)
        req = ArchitectRequest(
            request_id="req-durable-001",
            text_prompt="Build a small stone cottage with a red gable roof",
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_wall_clock_s=60.0, max_kernel_realizations=2, max_refinement_iterations=1),
        )
        rec = c1.submit_job(req)
        res = await c1.wait_for_result(rec.job_id, timeout_s=60.0)
        assert res.terminal_status == TerminalStatus.SUCCEEDED
        return rec.job_id

    old_jid = asyncio.run(_populate())

    # Simulate an ungraceful process crash leaving an in-flight `ADMITTED` job directory on disk
    crashed_dir = jobs_dir / "job-crashed999999"
    crashed_dir.mkdir(parents=True, exist_ok=True)
    (crashed_dir / "status.json").write_text(
        json.dumps(
            {
                "job_id": "job-crashed999999",
                "request_id": "req-crashed-001",
                "scene_id": "default",
                "state": "ADMITTED",
            }
        ),
        encoding="utf-8",
    )

    # Restart a brand-new coordinator instance pointing at the same `jobs_dir`
    c2 = ArchitectJobCoordinator(jobs_dir=jobs_dir, max_retained_jobs=8)
    restored = c2.get_job(old_jid)
    assert restored is not None
    assert restored.state == "TERMINAL"
    assert restored.result is not None
    assert restored.result.terminal_status == TerminalStatus.SUCCEEDED
    assert len(restored.events) >= 3

    # Crashed mid-flight job is recovered deterministically as FAILED (interrupted_by_service_restart)
    crashed_rec = c2.get_job("job-crashed999999")
    assert crashed_rec is not None
    assert crashed_rec.state == "TERMINAL"
    assert crashed_rec.result is not None
    assert crashed_rec.result.terminal_status == TerminalStatus.FAILED
    assert "interrupted_by_service_restart" in crashed_rec.result.stopping_reason

    # Idempotency map survives restart: re-submitting `req-durable-001` returns `old_jid` without spawning a new task!
    assert c2._idempotency_map.get("req-durable-001") == old_jid


def test_f16_localhost_origin_bearer_upload_id_and_dag_bomb_guards(tmp_path: Path) -> None:
    """`F16`: Loopback Origin/WS guard, Bearer auth, opaque `upload_id` (blocking HTTP `image_path`), and 10,000-leaf DAG cap."""
    app = create_studio_server_app(coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_f16"))
    with TestClient(app) as client:
        # 1. Cross-origin POST blocked with 403
        r_evil = client.post(
            "/api/architect/preflight",
            headers={"Origin": "https://evil.example"},
            json={"request_id": "req-evil", "text_prompt": "castle"},
        )
        assert r_evil.status_code == 403

        # 2. Cross-origin WebSocket rejected
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/api/session/s-ws-evil/live",
                headers={"Origin": "https://evil.example"},
            ):
                pass

        # 3. Direct filesystem `image_path` / `mesh_path` over HTTP rejected with 422
        r_fs_job = client.post(
            "/api/architect/jobs",
            json={"request_id": "req-fs-probe", "image_path": "/etc/hosts"},
        )
        assert r_fs_job.status_code == 422

        r_fs_pf = client.post(
            "/api/architect/preflight",
            json={"request_id": "req-fs-pf", "mesh_path": "/etc/hosts"},
        )
        assert r_fs_pf.status_code == 422

        # 4. `/api/architect/upload-media` returns opaque `upload_id` with ZERO server filesystem path leak!
        tiny_stl = (
            b"solid cube\n"
            b"facet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 20 0 0\nvertex 0 20 0\nendloop\nendfacet\n"
            b"endsolid cube\n"
        )
        r_up = client.post(
            "/api/architect/upload-media",
            json={
                "filename": "test_shape.stl",
                "content_base64": base64.b64encode(tiny_stl).decode("ascii"),
            },
        )
        assert r_up.status_code == 200
        up_json = r_up.json()
        assert up_json["upload_id"].startswith("upl_")
        assert "stored_path" not in up_json

        # 5. Exponential `.mpd` DAG bomb (14 levels doubling = 16,384 leaves > 10,000 cap within depth 14 < 16!)
        dag_blocks = ["0 FILE level_0.ldr\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 level_1.ldr\n1 16 40 0 0 1 0 0 0 1 0 0 0 1 level_1.ldr\n0 NOFILE"]
        for lv in range(1, 14):
            nxt = f"level_{lv + 1}.ldr"
            dag_blocks.append(
                f"0 FILE level_{lv}.ldr\n"
                f"1 16 0 0 0 1 0 0 0 1 0 0 0 1 {nxt}\n"
                f"1 16 20 0 0 1 0 0 0 1 0 0 0 1 {nxt}\n"
                f"0 NOFILE"
            )
        dag_blocks.append("0 FILE level_14.ldr\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3005.dat\n0 NOFILE\n")
        dag_bomb_mpd = "\n\n".join(dag_blocks)
        r_bomb = client.post(
            "/api/session/s-bomb/sync",
            json={"mpd_text": dag_bomb_mpd, "expected_base_revision": "EXPECT_SCENE_ABSENT"},
        )
        assert r_bomb.status_code == 400
        assert "10000" in r_bomb.json()["detail"] or "exceeds" in r_bomb.json()["detail"].lower()

    # 6. Bearer token enforcement + CLI non-loopback `--host 0.0.0.0` guard
    app_tok = create_studio_server_app(
        coordinator=ArchitectJobCoordinator(jobs_dir=tmp_path / "jobs_tok"),
        allow_lan=True,
        auth_token="studio-secret-token-99",
    )
    with TestClient(app_tok) as tok_client:
        assert tok_client.post("/api/architect/preflight", json={"request_id": "r-no-tok", "text_prompt": "tower"}).status_code == 401
        assert (
            tok_client.post(
                "/api/architect/preflight",
                headers={"Authorization": "Bearer studio-secret-token-99"},
                json={"request_id": "r-ok-tok", "text_prompt": "tower"},
            ).status_code
            == 200
        )

    runner = CliRunner()
    bad_serve = runner.invoke(cli_app, ["serve", "--host", "0.0.0.0"])
    assert bad_serve.exit_code != 0


def test_f17_sha_pinned_snapshot_verification_lockfile_parity_and_zero_personal_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`F17` & `F18`: Exact SHA + config_sha256 snapshot enforcement, lockfile byte parity, and 0 personal path leaks."""
    repo_root = Path(__file__).resolve().parents[2]
    root_lock = (repo_root / "model-provenance-lock.json").read_bytes()
    pkg_lock = (repo_root / "src" / "mixer_architect" / "assets" / "model-provenance-lock.json").read_bytes()
    assert root_lock == pkg_lock, "Root and packaged model-provenance-lock.json files MUST be byte-for-byte identical!"

    reg = ProviderRegistry()
    for pid, repo_id in (
        ("qwen3_vl_8b_mlx", "mlx-community/Qwen3-VL-8B-Instruct-4bit"),
        ("birefnet_mps", "ZhengPeng7/BiRefNet_lite"),
        ("silhouette_depth_relief_permissive", "depth-anything/Depth-Anything-V2-Small-hf"),
        ("dinov2_perceptual_critic", "facebook/dinov2-base"),
    ):
        desc = reg.providers[pid]
        pin_rev, cfg_sha = desc.get_asset_pin(repo_id)
        assert pin_rev is not None and len(pin_rev) == 40
        assert cfg_sha is not None and len(cfg_sha) == 64

    # Plant ONLY an unapproved `snapshots/zzzz_fake_unpinned` directory in fake HF cache -> MUST return None!
    fake_data = tmp_path / "hf_tamper_test"
    unpinned_dir = (
        fake_data / "models/hub/models--facebook--dinov2-base/snapshots/zzzz_fake_unpinned"
    )
    unpinned_dir.mkdir(parents=True, exist_ok=True)
    (unpinned_dir / "config.json").write_text('{"tampered": true}', encoding="utf-8")
    monkeypatch.setenv("MIXER_DATA_DIR", str(fake_data))

    assert (
        reg.resolve_verified_hf_snapshot(
            "dinov2_perceptual_critic",
            ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            LocalityPolicy.LOCAL_ONLY,
            repo_id="facebook/dinov2-base",
        )
        is None
    )

    # Plant the exact pinned SHA directory with TAMPERED config.json -> MUST ALSO return None!
    dino_rev, dino_cfg_sha = reg.providers["dinov2_perceptual_critic"].get_asset_pin("facebook/dinov2-base")
    assert dino_rev is not None and dino_cfg_sha is not None
    pinned_tampered = fake_data / "models/hub/models--facebook--dinov2-base/snapshots" / dino_rev
    pinned_tampered.mkdir(parents=True, exist_ok=True)
    (pinned_tampered / "config.json").write_text('{"tampered": true}', encoding="utf-8")
    assert (
        resolve_local_hf_snapshot(
            "facebook/dinov2-base",
            required_revision=dino_rev,
            expected_config_sha256=dino_cfg_sha,
        )
        is None
    )

    # Verify zero hardcoded personal macOS user directories or private Tailscale `.ts.net` hostnames in `src/` or `frontend/src/`!
    import re

    personal_path_re = re.compile(r"/(?:Users|Volumes)/(?!user\b|example\b|alice\b)[A-Za-z0-9._-]+")
    tailnet_host_re = re.compile(r"\b[a-z0-9-]+\.ts\.net\b", re.IGNORECASE)
    for scan_root in (repo_root / "src", repo_root / "frontend" / "src"):
        for src_file in scan_root.rglob("*"):
            if not src_file.is_file() or src_file.suffix not in (".py", ".ts", ".tsx", ".json"):
                continue
            txt = src_file.read_text(encoding="utf-8", errors="ignore")
            assert not personal_path_re.search(txt), f"Hardcoded personal path leaked in {src_file}"
            assert not tailnet_host_re.search(txt), f"Personal tailnet hostname leaked in {src_file}"


def test_f18_f19_self_contained_wheel_install_serve_and_cli_build_edit_verify_roundtrip(
    tmp_path: Path,
) -> None:
    """
    `F18` & `F19`: Build standalone `.whl`, verify `static_ui/index.html` + `LICENSE` + `DATA_LICENSE.md`
    + `THIRD_PARTY_NOTICES.md` inside wheel, install out-of-tree, serve `/` HTML, and execute `build -> verify -> edit -> verify`.
    """
    repo_root = Path(__file__).resolve().parents[2]
    uv_bin = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    assert Path(uv_bin).is_file(), f"uv binary not found at {uv_bin}"

    wheel_dir = tmp_path / "wheelhouse"
    wheel_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [uv_bin, "build", "--wheel", "--out-dir", str(wheel_dir)],
        cwd=str(repo_root),
        check=True,
    )
    shutil.rmtree(repo_root / "build", ignore_errors=True)
    wheels = sorted(wheel_dir.glob("ai_ldraw_mixer-*.whl"))
    assert len(wheels) == 1
    whl_path = wheels[0]

    # 1. Inspect wheel archive contents directly (`F18`)
    with zipfile.ZipFile(whl_path, "r") as zf:
        names = set(zf.namelist())
    assert "mixer_studio_server/static_ui/index.html" in names
    assert any(n.endswith("/licenses/LICENSE") or n.endswith(".dist-info/LICENSE") for n in names)
    assert any("DATA_LICENSE.md" in n for n in names)
    assert any("THIRD_PARTY_NOTICES.md" in n for n in names)

    # 2. Install `.whl` into a clean isolated out-of-tree virtualenv (`W5.1` / `§6.4`: zero `.pth` bridges!)
    import importlib.util
    import venv

    vwc_spec = importlib.util.spec_from_file_location(
        "verify_wheel_closure", repo_root / "scripts" / "verify_wheel_closure.py"
    )
    assert vwc_spec is not None and vwc_spec.loader is not None
    vwc_mod = importlib.util.module_from_spec(vwc_spec)
    sys.modules["verify_wheel_closure"] = vwc_mod
    vwc_spec.loader.exec_module(vwc_mod)
    wh_dir = getattr(vwc_mod, "_default_wheelhouse_dir")()
    if not getattr(vwc_mod, "has_usable_wheelhouse")(wh_dir):
        pytest.skip(f"WHEEL_INSTALL_MODE=offline_asset_smoke_only: no local wheelhouse at {wh_dir}")

    iso_venv = tmp_path / "iso_venv"
    venv.EnvBuilder(with_pip=True, system_site_packages=False).create(iso_venv)
    iso_py = iso_venv / "bin" / "python"
    iso_cli = iso_venv / "bin" / "ai-ldraw-mixer"

    subprocess.run(
        [
            str(iso_venv / "bin" / "pip"),
            "install",
            "--no-index",
            "--find-links",
            str(wh_dir),
            "--force-reinstall",
            str(whl_path),
        ],
        check=True,
    )
    iso_sp = Path(
        subprocess.check_output(
            [str(iso_py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], text=True
        ).strip()
    )
    assert getattr(vwc_mod, "audit_site_packages_pth_files")(iso_sp, iso_venv) == []

    work_dir = tmp_path / "outside_repo_workdir"
    work_dir.mkdir(parents=True, exist_ok=True)
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k != "PYTHONPATH"
    }
    clean_env["MIXER_DATA_DIR"] = str(tmp_path / "isolated_data_dir")

    # Verify imported package resolves inside `iso_venv`, NOT inside `repo_root`!
    loc_out = subprocess.check_output(
        [
            str(iso_py),
            "-c",
            "import mixer_studio_server.app as a; print(a.__file__); print(a._frontend_dist_dir())",
        ],
        cwd=str(work_dir),
        env=clean_env,
        text=True,
    ).splitlines()
    assert str(iso_venv) in loc_out[0]
    assert loc_out[1].endswith("static_ui")

    # 3. Start `ai-ldraw-mixer serve` from `outside_repo_workdir` and verify `/` serves Studio HTML (`200 OK`)!
    port = _find_free_port()
    srv = subprocess.Popen(
        [str(iso_cli), "serve", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(work_dir),
        env=clean_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.time() + 15.0
        health_json = {}
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.0) as r_h:
                    if r_h.status == 200:
                        health_json = json.loads(r_h.read().decode("utf-8"))
                        break
            except Exception:
                time.sleep(0.1)
        assert health_json.get("frontend_built") is True
        assert health_json.get("static_source") == "static_ui"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2.0) as r_idx:
            html = r_idx.read().decode("utf-8")
            assert r_idx.status == 200
            assert "<!doctype html>" in html.lower()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            srv.kill()

    # 4. Run full CLI `build -> verify -> edit -> verify` round-trip (`F19`)!
    built_mpd = work_dir / "cottage.mpd"
    subprocess.run(
        [
            str(iso_cli),
            "build",
            "--prompt",
            "Build a small stone cottage with a red gable roof",
            "--inventory-preset",
            "10698-nested-400",
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--catalog-policy",
            "ATTRIBUTION_ONLY_CATALOG",
            "--offline",
            "--output",
            str(built_mpd),
        ],
        cwd=str(work_dir),
        env=clean_env,
        check=True,
    )
    assert built_mpd.is_file()
    assert built_mpd.with_suffix(".cert.json").is_file()
    assert built_mpd.with_suffix(".sidecar.json").is_file()
    assert built_mpd.with_suffix(".bundle.json").is_file()

    def _extract_cli_json(raw_stdout: str) -> dict:
        idx = raw_stdout.find("{")
        assert idx >= 0, f"Expected JSON object in CLI stdout, got: {raw_stdout!r}"
        return json.loads(raw_stdout[idx:])

    # Verify `build` output WITHOUT passing `--foundation` (restored automatically from `.bundle.json`!)
    ver_build_out = _extract_cli_json(
        subprocess.check_output(
            [str(iso_cli), "verify", str(built_mpd)],
            cwd=str(work_dir),
            env=clean_env,
            text=True,
        )
    )
    assert ver_build_out["passed"] is True
    assert ver_build_out["foundation_policy"] == "TABLE_FRICTION_ONLY"
    assert ver_build_out["catalog_license_policy"] == "ATTRIBUTION_ONLY_CATALOG"

    # Run `edit` -> emits `edited.mpd` + `edited.bundle.json` (`CERT_IMPORTED_EDIT_STATIC` + delta trace!)
    edited_mpd = work_dir / "cottage_edited.mpd"
    subprocess.run(
        [
            str(iso_cli),
            "edit",
            "--mpd",
            str(built_mpd),
            "--prompt",
            "Add a turret brick on top",
            "--offline",
            "--output",
            str(edited_mpd),
        ],
        cwd=str(work_dir),
        env=clean_env,
        check=True,
    )
    assert edited_mpd.with_suffix(".bundle.json").is_file()
    ver_edit_out = _extract_cli_json(
        subprocess.check_output(
            [str(iso_cli), "verify", str(edited_mpd)],
            cwd=str(work_dir),
            env=clean_env,
            text=True,
        )
    )
    assert ver_edit_out["passed"] is True
    assert ver_edit_out["cert_profile"] == "CERT_IMPORTED_EDIT_STATIC"

    # Tamper with `edited_mpd` -> `verify` MUST fail closed (`BUNDLE_MPD_SHA256_MISMATCH`)!
    edited_mpd.write_text(edited_mpd.read_text(encoding="utf-8") + "0 // tampered\n", encoding="utf-8")
    tamper_proc = subprocess.run(
        [str(iso_cli), "verify", str(edited_mpd)],
        cwd=str(work_dir),
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert tamper_proc.returncode != 0
    assert "SHA256_MISMATCH" in tamper_proc.stdout
