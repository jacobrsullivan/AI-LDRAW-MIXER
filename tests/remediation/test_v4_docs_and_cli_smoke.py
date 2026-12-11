"""
Milestone V4 Exit Gate (`Gate V4`) — Attribution-Only Wheel `0 CC-BY-SA` Audit, Clean-Venv Install,
`frontend/dist` == `static_ui/` Byte Parity, Executable `README.md` / `.kb/` CLI Smoke Tests &
Markdown Link / `.kb/` Index Integrity (`N11`, `N12`, `§6.1–6.3`).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app


def _parse_cli_json(stdout: str) -> dict:
    idx = stdout.find("{")
    assert idx >= 0, f"Expected JSON object in CLI output, got: {stdout!r}"
    return json.loads(stdout[idx:])


def test_v4_attribution_only_wheel_zero_cc_by_sa_clean_venv_and_static_ui_parity(
    tmp_path: Path,
) -> None:
    """
    `V4.2`:
      1. Every file in `frontend/dist/` matches `src/mixer_studio_server/static_ui/` byte-for-byte.
      2. `build_attribution_only_wheel()` emits a `.whl` whose `compiled_ldraw_catalog.json.gz` has
         `attribution_only_stripped == True` and `0` `TIER_B` / `CC-BY-SA` records.
      3. Installing the attribution-only `.whl` into a clean venv (zero `.pth` parent-repo link when
         wheel cache is available) passes `build --catalog-policy ATTRIBUTION_ONLY_CATALOG` + `verify`.
    """
    repo_root = Path(__file__).resolve().parents[2]
    dist_dir = repo_root / "frontend" / "dist"
    static_dir = repo_root / "src" / "mixer_studio_server" / "static_ui"
    assert (dist_dir / "index.html").is_file()
    assert (static_dir / "index.html").is_file()

    dist_files = {p.relative_to(dist_dir): p.read_bytes() for p in dist_dir.rglob("*") if p.is_file()}
    static_files = {p.relative_to(static_dir): p.read_bytes() for p in static_dir.rglob("*") if p.is_file()}
    assert dist_files == static_files, (
        "frontend/dist/ and src/mixer_studio_server/static_ui/ are out of sync! "
        "Run `cd frontend && npm run build` and mirror dist/* into static_ui/."
    )

    out_wheel_dir = tmp_path / "dist_attr_only"
    subprocess.run(
        [sys.executable, str(repo_root / "scripts" / "build_attribution_only_wheel.py"), "--out-dir", str(out_wheel_dir)],
        cwd=str(repo_root),
        check=True,
    )
    whl_path = sorted(out_wheel_dir.glob("ai_ldraw_mixer-*.whl"))[-1]
    assert whl_path.is_file()

    with zipfile.ZipFile(whl_path, "r") as zf:
        cat_bytes = zf.read("topo_brick/interface/compiled_ldraw_catalog.json.gz")
        man_bytes = zf.read("topo_brick/interface/compiled_catalog_manifest.json")
        ui_index = zf.read("mixer_studio_server/static_ui/index.html")

    assert ui_index == (dist_dir / "index.html").read_bytes()
    cat_json = json.loads(gzip.decompress(cat_bytes).decode("utf-8"))
    man_json = json.loads(man_bytes.decode("utf-8"))
    assert cat_json["attribution_only_stripped"] is True
    assert cat_json["cc_by_sa_records_included"] == 0
    assert man_json["attribution_only_stripped"] is True
    assert "connector_license_shadow" not in man_json
    for pid, rec in cat_json["parts"].items():
        assert not str(rec.get("t", "")).startswith("TIER_B"), f"TIER_B CC-BY-SA record leaked: {pid}"
        assert "CC-BY-SA" not in json.dumps(rec), f"CC-BY-SA string leaked in {pid}"

    # Clean isolated venv install check (`W5.1` / `§6.4`: ZERO `zz_deps.pth` bridges allowed!)
    import importlib.util

    vwc_spec = importlib.util.spec_from_file_location(
        "verify_wheel_closure", repo_root / "scripts" / "verify_wheel_closure.py"
    )
    assert vwc_spec is not None and vwc_spec.loader is not None
    vwc_mod = importlib.util.module_from_spec(vwc_spec)
    sys.modules["verify_wheel_closure"] = vwc_mod
    vwc_spec.loader.exec_module(vwc_mod)
    _default_wheelhouse_dir = getattr(vwc_mod, "_default_wheelhouse_dir")
    has_usable_wheelhouse = getattr(vwc_mod, "has_usable_wheelhouse")
    verify_wheel_in_isolated_venv = getattr(vwc_mod, "verify_wheel_in_isolated_venv")

    wh_dir = _default_wheelhouse_dir()
    if has_usable_wheelhouse(wh_dir):
        closure_res = verify_wheel_in_isolated_venv(
            whl_path,
            wh_dir,
            tmp_path / "clean_attr_closure",
            catalog_policy="ATTRIBUTION_ONLY_CATALOG",
        )
        assert closure_res["wheel_install_mode"] == "isolated_dependency_closure"
        assert closure_res["passed"] is True
        assert closure_res["verification_level"] == "COMPLETE_V3_1_BUNDLE"
    else:
        import pytest

        print("WHEEL_INSTALL_MODE=offline_asset_smoke_only")
        pytest.skip(
            f"WHEEL_INSTALL_MODE=offline_asset_smoke_only: no local wheelhouse at {wh_dir} "
            "(run `python3 scripts/verify_wheel_closure.py --build-wheelhouse` for full isolated closure)."
        )


def test_v4_readme_and_kb_cli_commands_smoke_execution(tmp_path: Path, monkeypatch) -> None:
    """
    `N12`: Execute the exact CLI commands & flags documented in `README.md` and `.kb/` so CLI flag
    drift (`--inventory-file`, `models status`, `models setup --dry-run`, `catalog export-attribution-only`)
    is caught automatically.
    """
    repo_root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "smoke_data"))
    runner = CliRunner()

    r_ver_flag = runner.invoke(cli_app, ["--version"])
    assert r_ver_flag.exit_code == 0, r_ver_flag.stdout
    assert r_ver_flag.stdout.strip() == "0.8.1"

    preset_mpd = tmp_path / "castle_preset.mpd"
    r_preset = runner.invoke(
        cli_app,
        [
            "build",
            "--prompt",
            "stone castle with a single watchtower and arched gate",
            "--inventory-preset",
            "10698-1",
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--offline",
            "--output",
            str(preset_mpd),
        ],
    )
    assert r_preset.exit_code == 0, r_preset.stdout

    inv_790 = repo_root / "src" / "mixer_architect" / "assets" / "inventories" / "set_10698_1_790.json"
    castle_mpd = tmp_path / "castle.mpd"
    r_build = runner.invoke(
        cli_app,
        [
            "build",
            "--prompt",
            "stone castle with a single watchtower and arched gate",
            "--inventory-file",
            str(inv_790),
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--offline",
            "--output",
            str(castle_mpd),
        ],
    )
    assert r_build.exit_code == 0, r_build.stdout

    edited_mpd = tmp_path / "castle_edited.mpd"
    r_edit = runner.invoke(
        cli_app,
        [
            "edit",
            "--mpd",
            str(castle_mpd),
            "--prompt",
            "add turret brick on top",
            "--offline",
            "--output",
            str(edited_mpd),
        ],
    )
    assert r_edit.exit_code == 0, r_edit.stdout

    r_ver = runner.invoke(cli_app, ["verify", str(edited_mpd)])
    assert r_ver.exit_code == 0, r_ver.stdout
    assert _parse_cli_json(r_ver.stdout)["passed"] is True

    r_status = runner.invoke(cli_app, ["models", "status"])
    assert r_status.exit_code == 0, r_status.stdout
    assert "providers" in _parse_cli_json(r_status.stdout)

    r_setup = runner.invoke(cli_app, ["models", "setup", "--policy", "STRICT_PERMISSIVE_DEFAULT", "--dry-run"])
    assert r_setup.exit_code == 0, r_setup.stdout
    setup_json = _parse_cli_json(r_setup.stdout)
    assert setup_json["dry_run"] is True
    assert len(setup_json["eligible_downloads"]) >= 3

    cat_out = tmp_path / "catalog_attr.json.gz"
    r_cat = runner.invoke(cli_app, ["catalog", "export-attribution-only", "--output", str(cat_out)])
    assert r_cat.exit_code == 0, r_cat.stdout
    assert cat_out.is_file()
    with gzip.open(cat_out, "rt", encoding="utf-8") as gz:
        exported = json.load(gz)
    assert exported["attribution_only_stripped"] is True
    assert exported["cc_by_sa_records_included"] == 0


def test_v4_markdown_relative_links_kb_frontmatter_and_zero_personal_leaks() -> None:
    """
    `V4.3`: Verify zero broken relative Markdown links, complete `.kb/` frontmatter & `.kb/INDEX.md`
    registration, and zero personal path/hostname leaks across `README.md`, `docs/`, and `.kb/`.
    """
    repo_root = Path(__file__).resolve().parents[2]
    md_files = [
        repo_root / "README.md",
        repo_root / "AGENTS.md",
        repo_root / "DATA_LICENSE.md",
        repo_root / "THIRD_PARTY_NOTICES.md",
        *sorted((repo_root / "docs").rglob("*.md")),
        *sorted((repo_root / ".kb").rglob("*.md")),
        *[p for p in repo_root.glob("*/INDEX.md") if p.is_file()],
    ]

    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    fence_re = re.compile(r"```.*?```", re.DOTALL)

    personal_path_re = re.compile(r"/(?:Users|Volumes)/(?!user\b|example\b|alice\b)[A-Za-z0-9._-]+")
    tailnet_host_re = re.compile(r"\b[a-z0-9-]+\.ts\.net\b", re.IGNORECASE)

    for md in md_files:
        txt = md.read_text(encoding="utf-8")
        assert not personal_path_re.search(txt), f"Personal path leaked in {md}"
        assert not tailnet_host_re.search(txt), f"Personal tailnet hostname leaked in {md}"

        if "/_templates/" in md.as_posix():
            continue
        stripped = re.sub(r"`[^`]*`", "", fence_re.sub("", txt))
        for m in link_re.finditer(stripped):
            raw_target = m.group(1).strip()
            if (
                not raw_target
                or raw_target.startswith(("http://", "https://", "mailto:", "#", "file://", "conversation://"))
            ):
                continue
            clean_rel = raw_target.split("#", 1)[0].split("?", 1)[0].strip()
            if not clean_rel or "<" in clean_rel or ">" in clean_rel:
                continue
            resolved = (md.parent / clean_rel).resolve()
            assert resolved.exists(), f"Broken relative Markdown link {raw_target!r} in {md} (expected {resolved})"

    kb_root = repo_root / ".kb"
    kb_index_txt = (kb_root / "INDEX.md").read_text(encoding="utf-8")
    required_fm_keys = {"title", "type", "status", "created", "last-verified", "verified-against"}

    for kb_doc in sorted(kb_root.rglob("*.md")):
        rel_kb = kb_doc.relative_to(kb_root).as_posix()
        if rel_kb in ("README.md", "INDEX.md") or rel_kb.endswith(("/INDEX.md", "/README.md")) or rel_kb.startswith("_templates/"):
            continue
        content = kb_doc.read_text(encoding="utf-8")
        assert content.startswith("---\n"), f"Missing YAML frontmatter in .kb/{rel_kb}"
        end_fm = content.find("\n---\n", 4)
        assert end_fm > 0, f"Unterminated YAML frontmatter in .kb/{rel_kb}"
        fm_lines = content[4:end_fm].splitlines()
        fm_keys = {ln.split(":", 1)[0].strip() for ln in fm_lines if ":" in ln}
        missing = required_fm_keys - fm_keys
        assert not missing, f"Missing frontmatter keys {missing} in .kb/{rel_kb}"
        assert f"({rel_kb})" in kb_index_txt, f".kb/{rel_kb} is not registered in .kb/INDEX.md!"
