"""
Open-Source Release Hardening Regression Suite (`tests/remediation/test_oss_release_hardening.py`).

Verifies pre-launch open-source security, packaging, portability, and governance invariants:
  1. Streamed `.mixer.zip` decompression rejects ZIP central-directory `file_size` spoofing,
     UNIX symlink entries, and `> 16` member archives before full memory allocation.
  2. `POST /api/auth/session` enforces per-client-IP sliding-window brute-force throttling (`HTTP 429`),
     resets on valid token login, and honors `X-Forwarded-Proto: https` `Secure` cookie flags in LAN mode.
  3. `/ldraw/*` and `/api/parts/*` enforce post-symlink `is_relative_to(ld_root)` containment.
  4. `ai-ldraw-mixer bootstrap-ldraw` works offline via `--dry-run` and `--archive <complete.zip>`,
     disclosing `CC-BY-4.0` attribution and rejecting traversal/symlink archive entries.
  5. Windows POSIX `resource = None` fallback returns `0.0` without `ModuleNotFoundError`.
  6. Core `pyproject.toml` `dependencies` stays `torch`-free (`torch` isolated in `vision-permissive`),
     and standard OSS governance files + canonical Creative Commons URIs + trademark notices exist.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tomllib
import zipfile

from fastapi.testclient import TestClient
import pytest

from mixer_architect.verification.artifact_delivery import verify_and_unpack_mixer_zip_bytes
from mixer_studio_server.app import create_studio_server_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _spoof_zip_central_dir_uncompressed_size(zip_bytes: bytes, spoofed_size: int = 64) -> bytes:
    """Rewrite central-directory & local-file-header `uncompressed_size` fields to `spoofed_size`."""
    buf = bytearray(zip_bytes)
    # Patch local file headers (`PK\x03\x04`, uncompressed size at offset +22, uint32 LE)
    idx = 0
    while True:
        pos = buf.find(b"PK\x03\x04", idx)
        if pos < 0:
            break
        struct.pack_into("<I", buf, pos + 22, spoofed_size)
        idx = pos + 4
    # Patch central directory headers (`PK\x01\x02`, uncompressed size at offset +24, uint32 LE)
    idx = 0
    while True:
        pos = buf.find(b"PK\x01\x02", idx)
        if pos < 0:
            break
        struct.pack_into("<I", buf, pos + 24, spoofed_size)
        idx = pos + 4
    return bytes(buf)


def test_oss_zip_stream_cap_spoofed_header_symlink_and_member_count_guards() -> None:
    # 1a. Cumulative >64 MiB streamed decompression cap across valid-CRC compressed members
    big_buf = io.BytesIO()
    ten_mib_zeros = b"0" * (10 * 1024 * 1024)
    with zipfile.ZipFile(big_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx in range(7):
            zf.writestr(f"part_{idx}.json", ten_mib_zeros)
    passed_b, sum_b = verify_and_unpack_mixer_zip_bytes(big_buf.getvalue())
    assert not passed_b
    assert any("ZIP_PAYLOAD_EXCEEDS_LIMIT" in r for r in sum_b["reasons"])

    # 1b. Spoofed central-directory uncompressed_size header fails closed cleanly (never unhandled BadZipFile 500)
    spoofed_zip = _spoof_zip_central_dir_uncompressed_size(big_buf.getvalue(), spoofed_size=64)
    passed_sp, sum_sp = verify_and_unpack_mixer_zip_bytes(spoofed_zip)
    assert not passed_sp
    assert any("MALFORMED_MIXER_ZIP" in r or "ZIP_PAYLOAD_EXCEEDS_LIMIT" in r for r in sum_sp["reasons"])

    # 2. Symlink mode bit in ZIP entry rejected immediately
    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, mode="w") as zf:
        zi = zipfile.ZipInfo("evil_link.mpd")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "/etc/passwd")
    passed_s, sum_s = verify_and_unpack_mixer_zip_bytes(sym_buf.getvalue())
    assert not passed_s
    assert any("UNSAFE_ZIP_SYMLINK_MEMBER" in r for r in sum_s["reasons"])

    # 3. > 16 members rejected before unpacking arbitrary files
    many_buf = io.BytesIO()
    with zipfile.ZipFile(many_buf, mode="w") as zf:
        for i in range(20):
            zf.writestr(f"f_{i:02d}.txt", "x")
    passed_m, sum_m = verify_and_unpack_mixer_zip_bytes(many_buf.getvalue())
    assert not passed_m
    assert any("ZIP_TOO_MANY_MEMBERS" in r for r in sum_m["reasons"])


def test_oss_lan_auth_login_rate_limit_and_forwarded_https_cookie(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "studio_data"))
    secret = "oss-lan-secret-token-0123456789abcdef"
    app = create_studio_server_app(allow_lan=True, auth_token=secret)
    client = TestClient(app)

    # 8 bad token attempts return 401; 9th attempt triggers 429 rate-limit lockout
    for _ in range(8):
        r_bad = client.post("/api/auth/session", json={"token": "wrong-token"})
        assert r_bad.status_code == 401
    r_locked = client.post("/api/auth/session", json={"token": secret})
    assert r_locked.status_code == 429

    # Clearing lockout window / fresh auth manager honors X-Forwarded-Proto: https -> Secure cookie
    app.state.auth_manager.clear_login_failures("testclient")
    r_ok = client.post(
        "/api/auth/session",
        json={"token": secret},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert r_ok.status_code == 200
    set_cookie_hdr = r_ok.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie_hdr
    assert "Secure" in set_cookie_hdr


def test_oss_ldraw_asset_post_symlink_containment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ld_root = tmp_path / "ldraw"
    (ld_root / "parts").mkdir(parents=True)
    outside_secret = tmp_path / "outside_secret.dat"
    outside_secret.write_text("0 SECRET OUTSIDE LDRAW_DIR\n", encoding="utf-8")
    escape_link = ld_root / "parts" / "escape999.dat"
    escape_link.symlink_to(outside_secret)

    monkeypatch.setenv("LDRAW_DIR", str(ld_root))
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))
    app = create_studio_server_app()
    client = TestClient(app)

    r_esc = client.get("/ldraw/parts/escape999.dat")
    assert r_esc.status_code == 404
    r_api = client.get("/api/parts/escape999.dat")
    assert r_api.status_code == 404


def test_oss_cli_bootstrap_ldraw_offline_archive_and_windows_resource_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Offline `bootstrap-ldraw --dry-run` & `--archive`
    archive_p = tmp_path / "mini_complete.zip"
    with zipfile.ZipFile(archive_p, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ldraw/LDConfig.ldr", "0 !COLOUR Red CODE 4 VALUE #B40000 EDGE #333333\n")
        zf.writestr("ldraw/parts/3001.dat", "0 Brick 2 x 4\n")

    dest_dir = tmp_path / "extracted_ldraw"
    r_dry = subprocess.run(
        [sys.executable, "-m", "mixer_architect.cli", "bootstrap-ldraw", "--dest", str(dest_dir), "--dry-run"],
        capture_output=True,
        text=True,
        check=True,
    )
    dry_json = json.loads(r_dry.stdout)
    assert dry_json["status"] == "DRY_RUN"
    assert dry_json["license_uri"] == "https://creativecommons.org/licenses/by/4.0/"
    assert not dest_dir.exists()

    r_inst = subprocess.run(
        [
            sys.executable,
            "-m",
            "mixer_architect.cli",
            "bootstrap-ldraw",
            "--archive",
            str(archive_p),
            "--dest",
            str(dest_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    inst_json = json.loads(r_inst.stdout)
    assert inst_json["status"] == "INSTALLED"
    assert (dest_dir / "parts" / "3001.dat").is_file()
    assert (dest_dir / "LDConfig.ldr").is_file()

    # 2. Windows `resource = None` fallback (keeping `vendor/topo_brick/` 100% verbatim against `UPSTREAM_LOCK.json`)
    import mixer_architect
    import mixer_architect.runtime.scheduler as sched

    monkeypatch.setattr(sched, "resource", None)
    assert sched.get_peak_rss_mb() == 0.0
    mixer_architect._ensure_posix_resource_shim_if_missing()


def test_oss_one_command_studio_launcher_ldraw_core_viewer_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify `ai-ldraw-mixer` (zero-subcommand launcher) matches `ldraw-core-viewer` ergonomics:
      - `--version` prints `0.8.1` and exits `0`.
      - Invoking `ai-ldraw-mixer` with no subcommand auto-bootstraps LDraw on first run, schedules
        readiness-gated browser open, and starts `uvicorn.run` on default port `8765`.
      - `--no-open --port 8080 --ldraw <dir>` uses `<dir>` without downloading or opening a browser.
      - `ai-ldraw-mixer serve` remains headless (`open_browser=False`, `bootstrap_ldraw=False` by default).
    """
    import os
    from typer.testing import CliRunner
    import uvicorn
    import mixer_architect
    import mixer_architect.cli as cli_mod
    import mixer_architect.verification.ldraw_datum_guard as ldg

    runner = CliRunner()

    # 1. `--version`
    r_ver = runner.invoke(cli_mod.app, ["--version"])
    assert r_ver.exit_code == 0
    assert r_ver.stdout.strip() == mixer_architect.__version__

    # Prepare synthetic mini `complete.zip` and clean data dir with zero pre-installed LDraw
    archive_p = tmp_path / "first_run_complete.zip"
    with zipfile.ZipFile(archive_p, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ldraw/LDConfig.ldr", "0 !COLOUR Red CODE 4 VALUE #B40000 EDGE #333333\n")
        zf.writestr("ldraw/parts/3001.dat", "0 Brick 2 x 4\n")

    fresh_data = tmp_path / "fresh_user_data"
    monkeypatch.delenv("AI_LDRAW_MIXER_DATA_DIR", raising=False)
    monkeypatch.setenv("MIXER_DATA_DIR", str(fresh_data))
    monkeypatch.setenv("LDRAW_DIR", "")
    monkeypatch.setattr(ldg, "resolve_ldraw_library_dir", lambda: (
        Path(os.environ["LDRAW_DIR"])
        if os.environ.get("LDRAW_DIR") and (Path(os.environ["LDRAW_DIR"]) / "parts").is_dir()
        else (
            (fresh_data / "ldraw" / "official")
            if (fresh_data / "ldraw" / "official" / "parts").is_dir()
            else None
        )
    ))

    uvicorn_calls: list[dict[str, object]] = []
    browser_calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        uvicorn,
        "run",
        lambda app, host="127.0.0.1", port=8765, workers=1, **kw: uvicorn_calls.append(
            {"host": host, "port": port, "workers": workers, "ldraw_env": os.environ.get("LDRAW_DIR")}
        ),
    )
    monkeypatch.setattr(
        cli_mod,
        "_schedule_browser_open_when_healthy",
        lambda host, port, timeout_s=15.0: browser_calls.append((host, port)),
    )

    # 2. Zero-subcommand `ai-ldraw-mixer` auto-bootstraps LDraw + opens browser + serves on 8765
    r_default = runner.invoke(cli_mod.app, ["--ldraw-archive", str(archive_p)])
    assert r_default.exit_code == 0, r_default.output
    assert (fresh_data / "ldraw" / "official" / "parts" / "3001.dat").is_file()
    assert browser_calls == [("127.0.0.1", 8765)]
    assert len(uvicorn_calls) == 1
    assert uvicorn_calls[-1]["port"] == 8765

    # 3. `--no-open --port 8080 --ldraw <custom>` skips browser open and binds custom port & ldraw dir
    custom_ldraw = tmp_path / "custom_ldraw"
    (custom_ldraw / "parts").mkdir(parents=True)
    (custom_ldraw / "parts" / "3005.dat").write_text("0 Brick 1 x 1\n", encoding="utf-8")
    browser_calls.clear()
    r_custom = runner.invoke(
        cli_mod.app,
        ["--no-open", "--port", "8080", "--ldraw", str(custom_ldraw)],
    )
    assert r_custom.exit_code == 0, r_custom.output
    assert browser_calls == []
    assert uvicorn_calls[-1]["port"] == 8080
    assert uvicorn_calls[-1]["ldraw_env"] == str(custom_ldraw.resolve())

    # 4. `ai-ldraw-mixer serve` stays headless (`browser_calls == []`) by default
    r_serve = runner.invoke(cli_mod.app, ["serve", "--port", "8790"])
    assert r_serve.exit_code == 0, r_serve.output
    assert browser_calls == []
    assert uvicorn_calls[-1]["port"] == 8790


def test_oss_pyproject_torch_free_core_governance_files_and_legal_links() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    core_deps = [d.lower() for d in pyproject["project"]["dependencies"]]
    assert not any(d.startswith("torch") for d in core_deps), f"torch must stay out of core dependencies: {core_deps}"
    opt_vis = [d.lower() for d in pyproject["project"]["optional-dependencies"]["vision-permissive"]]
    assert any(d.startswith("torch>=") for d in opt_vis)
    assert "Repository" in pyproject["project"]["urls"]
    assert pyproject["project"].get("classifiers")

    for req_file in (
        "LICENSE",
        "DATA_LICENSE.md",
        "THIRD_PARTY_NOTICES.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CODE_OF_CONDUCT.md",
        "CHANGELOG.md",
        ".github/workflows/release.yml",
    ):
        assert (REPO_ROOT / req_file).is_file(), f"Missing required OSS file {req_file}"

    rel_wf = (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "pypa/gh-action-pypi-publish@release/v1" in rel_wf
    assert "softprops/action-gh-release@v2" in rel_wf

    data_lic = (REPO_ROOT / "DATA_LICENSE.md").read_text(encoding="utf-8")
    notices = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "https://creativecommons.org/licenses/by-sa/4.0/" in data_lic
    assert "https://creativecommons.org/licenses/by/4.0/" in data_lic
    assert "https://creativecommons.org/licenses/by-sa/4.0/" in notices
    assert "LEGO Group" in readme and "Estate of James Jessiman" in readme

    # Verify zero tracked files outside gitignored UAT/evidence contain personal paths or private Tailnet IDs
    personal_re = re.compile(r"/(?:Users|Volumes)/(?!user\b|example\b|alice\b)[A-Za-z0-9._-]+")
    tailnet_re = re.compile(r"\b[a-z0-9-]+\.ts\.net\b", re.IGNORECASE)
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=str(REPO_ROOT), text=True
    ).splitlines()
    for rel in tracked:
        if rel.startswith("UAT/evidence/"):
            continue
        p = REPO_ROOT / rel
        if not p.is_file() or p.suffix in (".gz", ".npz", ".png", ".jpg", ".jpeg", ".webp", ".stl", ".glb"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        assert not personal_re.search(txt), f"Personal path leaked in tracked file {rel}"
        assert not tailnet_re.search(txt), f"Private tailnet domain leaked in tracked file {rel}"
