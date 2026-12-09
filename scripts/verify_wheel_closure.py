"""
Isolated Clean-Venv Wheel Dependency-Closure & `.pth` Bridge Audit Gate (`scripts/verify_wheel_closure.py`).

Enforces `remediation-v060-plan.md` (`W5.1` / Assessment `§6.4`):
  1. Builds (or consumes) a local wheelhouse containing all runtime dependencies declared in `pyproject.toml`.
  2. Builds both the standard `ai-ldraw-mixer` wheel and the attribution-only wheel
     (`scripts/build_attribution_only_wheel.py`).
  3. Installs each wheel into a brand-new `venv.EnvBuilder(with_pip=True, system_site_packages=False)`
     via `pip install --no-index --find-links <wheelhouse> <wheel>` with `PYTHONPATH` stripped.
  4. Audits every `.pth` file in `<isolated_venv>/lib/.../site-packages`, explicitly prohibiting:
       - `zz_deps.pth`,
       - `import ` hooks that mutate `sys.path`, call `addsitedir`, or embed path literals, and
       - any path entry resolving outside `<isolated_venv>`.
  5. Verifies `mixer_architect`, `mixer_studio_server`, and `topo_brick` resolve strictly inside
     `<isolated_venv>`, executes `ai-ldraw-mixer build` + `ai-ldraw-mixer verify`, and requires
     `verification_level == "COMPLETE_V3_BUNDLE"` with `WHEEL_INSTALL_MODE=isolated_dependency_closure`.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional
import venv


def _default_wheelhouse_dir() -> Path:
    env_wh = os.environ.get("MIXER_WHEELHOUSE_DIR", "").strip()
    if env_wh:
        return Path(env_wh).expanduser().resolve()
    data_env = os.environ.get("MIXER_DATA_DIR", "").strip()
    base = Path(data_env).expanduser() if data_env else (Path.home() / ".ai_ldraw_mixer")
    return (base / "wheelhouse").resolve()


def has_usable_wheelhouse(wheelhouse_dir: Optional[Path] = None) -> bool:
    wh = wheelhouse_dir or _default_wheelhouse_dir()
    if not wh.is_dir():
        return False
    whls = list(wh.glob("*.whl"))
    return len(whls) >= 15


def audit_site_packages_pth_files(site_packages_dir: Path, isolated_venv_root: Path) -> List[str]:
    """
    Inspect all `.pth` files inside `site_packages_dir` and return violation strings (`[]` if clean).
    """
    violations: List[str] = []
    venv_resolved = isolated_venv_root.resolve()
    if not site_packages_dir.is_dir():
        return [f"SITE_PACKAGES_NOT_FOUND: {site_packages_dir}"]

    for pth_file in sorted(site_packages_dir.glob("*.pth")):
        if pth_file.name == "zz_deps.pth":
            violations.append(f"EXTERNAL_PTH_BRIDGE_FORBIDDEN: {pth_file.name}")
            continue
        raw_text = pth_file.read_text(encoding="utf-8", errors="replace")
        for line_no, raw_ln in enumerate(raw_text.splitlines(), start=1):
            ln = raw_ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.startswith(("import ", "import\t")):
                forbidden_tokens = ("sys.path", "addsitedir", "PYTHONPATH", "/", "\\")
                if any(tok in ln for tok in forbidden_tokens):
                    violations.append(
                        f"EXTERNAL_PTH_IMPORT_HOOK_FORBIDDEN: {pth_file.name}:{line_no}: {ln[:120]}"
                    )
                continue
            resolved_entry = (site_packages_dir / ln).resolve()
            if not resolved_entry.is_relative_to(venv_resolved):
                violations.append(
                    f"EXTERNAL_PTH_PATH_ESCAPE: {pth_file.name}:{line_no} -> {resolved_entry} "
                    f"(outside {venv_resolved})"
                )
    return violations


def _clean_subprocess_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "PYTHONHOME", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV")
    }
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["MIXER_DISABLE_MLX"] = "1"
    if extra:
        env.update(extra)
    return env


def _parse_cli_json(stdout: str) -> Dict[str, Any]:
    idx = stdout.find("{")
    if idx < 0:
        raise ValueError(f"Expected JSON object in CLI output, got: {stdout!r}")
    return json.loads(stdout[idx:])


def build_local_wheelhouse(repo_root: Path, wheelhouse_dir: Path) -> Path:
    """Populate `wheelhouse_dir` with `.whl` artifacts for `repo_root` and all declared runtime dependencies."""
    import shutil

    wheelhouse_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mixer_wh_builder_") as tmp:
        tmp_p = Path(tmp)
        builder_venv = tmp_p / "builder_venv"
        venv.EnvBuilder(with_pip=True, system_site_packages=False).create(builder_venv)
        pip_bin = builder_venv / "bin" / "pip"
        pip_cmd = [str(pip_bin), "wheel", "--wheel-dir", str(wheelhouse_dir)]

        uv_bin = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
        if Path(uv_bin).is_file() and (repo_root / "uv.lock").is_file():
            exported = subprocess.check_output(
                [
                    uv_bin,
                    "export",
                    "--frozen",
                    "--no-dev",
                    "--no-emit-project",
                    "--no-hashes",
                ],
                cwd=str(repo_root),
                env=_clean_subprocess_env(),
                text=True,
            )
            constraints_file = tmp_p / "constraints.txt"
            constraints_file.write_text(exported, encoding="utf-8")
            pip_cmd.extend(["-c", str(constraints_file)])

        pip_cmd.append(str(repo_root))
        subprocess.run(
            pip_cmd,
            cwd=str(repo_root),
            env=_clean_subprocess_env(),
            check=True,
        )
    return wheelhouse_dir


def build_standard_wheel(repo_root: Path, out_dir: Path, wheelhouse_dir: Optional[Path] = None) -> Path:
    """Build the standard `ai-ldraw-mixer` `.whl` into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    import shutil

    uv_bin = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    if Path(uv_bin).is_file():
        subprocess.run(
            [uv_bin, "build", "--wheel", "--out-dir", str(out_dir), str(repo_root)],
            cwd=str(repo_root),
            env=_clean_subprocess_env(),
            check=True,
        )
    else:
        with tempfile.TemporaryDirectory(prefix="mixer_std_whl_") as tmp:
            b_venv = Path(tmp) / "b_venv"
            venv.EnvBuilder(with_pip=True, system_site_packages=False).create(b_venv)
            pip_cmd = [str(b_venv / "bin" / "pip"), "wheel", "--no-deps", "--no-build-isolation"]
            if wheelhouse_dir and wheelhouse_dir.is_dir():
                pip_cmd.extend(["--find-links", str(wheelhouse_dir)])
            pip_cmd.extend(["--wheel-dir", str(out_dir), str(repo_root)])
            subprocess.run(pip_cmd, cwd=str(repo_root), env=_clean_subprocess_env(), check=True)
    shutil.rmtree(repo_root / "build", ignore_errors=True)
    whls = sorted(out_dir.glob("ai_ldraw_mixer-*.whl"))
    if not whls:
        raise FileNotFoundError(f"No ai_ldraw_mixer wheel built in {out_dir}")
    return whls[-1]


def verify_wheel_in_isolated_venv(
    wheel_path: Path,
    wheelhouse_dir: Path,
    work_dir: Path,
    *,
    catalog_policy: str = "FULL_COMPILED_CATALOG",
) -> Dict[str, Any]:
    """
    Install `wheel_path` + all runtime dependencies strictly from `wheelhouse_dir` (`--no-index`),
    audit `.pth` files, verify module paths inside `isolated_venv`, and run `build` + `verify`.
    """
    venv_dir = (work_dir / "isolated_venv").resolve()
    venv.EnvBuilder(with_pip=True, system_site_packages=False).create(venv_dir)
    py_bin = venv_dir / "bin" / "python"
    pip_bin = venv_dir / "bin" / "pip"
    cli_bin = venv_dir / "bin" / "ai-ldraw-mixer"

    data_dir = work_dir / "isolated_mixer_data"
    env = _clean_subprocess_env({"MIXER_DATA_DIR": str(data_dir)})

    subprocess.run(
        [
            str(pip_bin),
            "install",
            "--no-index",
            "--find-links",
            str(wheelhouse_dir),
            str(wheel_path),
        ],
        cwd=str(work_dir),
        env=env,
        check=True,
    )

    sp_str = subprocess.check_output(
        [str(py_bin), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        cwd=str(work_dir),
        env=env,
        text=True,
    ).strip()
    sp_dir = Path(sp_str).resolve()
    pth_violations = audit_site_packages_pth_files(sp_dir, venv_dir)
    if pth_violations:
        raise RuntimeError(f"Isolated venv failed .pth bridge audit: {pth_violations}")

    probe_code = (
        "import importlib.metadata as im, json, pathlib, sys, mixer_architect, mixer_studio_server, topo_brick; "
        "v_root = pathlib.Path(r'''" + str(venv_dir) + "''').resolve(); "
        "paths = {m.__name__: str(pathlib.Path(m.__file__).resolve()) for m in (mixer_architect, mixer_studio_server, topo_brick)}; "
        "outside = {k: p for k, p in paths.items() if not pathlib.Path(p).is_relative_to(v_root)}; "
        "print(json.dumps({'version': im.version('ai-ldraw-mixer'), 'paths': paths, 'outside': outside, 'torch_loaded_at_import': 'torch' in sys.modules}))"
    )
    probe_info = json.loads(
        subprocess.check_output([str(py_bin), "-c", probe_code], cwd=str(work_dir), env=env, text=True)
    )
    if probe_info["outside"]:
        raise RuntimeError(f"Package imports escaped isolated venv: {probe_info['outside']}")
    if probe_info.get("torch_loaded_at_import"):
        raise RuntimeError("Core package import unexpectedly loaded torch at import time")

    out_mpd = work_dir / "closure_tower.mpd"
    subprocess.run(
        [
            str(cli_bin),
            "build",
            "--prompt",
            "stone watchtower",
            "--catalog-policy",
            catalog_policy,
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--offline",
            "--output",
            str(out_mpd),
        ],
        cwd=str(work_dir),
        env=env,
        check=True,
    )
    ver_json = _parse_cli_json(
        subprocess.check_output(
            [str(cli_bin), "verify", str(out_mpd)],
            cwd=str(work_dir),
            env=env,
            text=True,
        )
    )
    if not ver_json.get("passed"):
        raise RuntimeError(f"CLI verify failed in isolated venv: {ver_json}")
    if ver_json.get("verification_level") != "COMPLETE_V3_1_BUNDLE":
        raise RuntimeError(f"Expected COMPLETE_V3_1_BUNDLE, got {ver_json.get('verification_level')!r}")

    return {
        "wheel": wheel_path.name,
        "wheel_install_mode": "isolated_dependency_closure",
        "version": probe_info["version"],
        "catalog_policy": catalog_policy,
        "verification_level": ver_json["verification_level"],
        "passed": True,
        "pth_files_checked": [p.name for p in sorted(sp_dir.glob("*.pth"))],
    }


def run_wheel_closure_verification(
    *,
    wheelhouse_dir: Optional[Path] = None,
    build_wheelhouse_if_needed: bool = False,
) -> Dict[str, Any]:
    repo_root = Path(__file__).resolve().parents[1]
    eff_wh = (wheelhouse_dir or _default_wheelhouse_dir()).resolve()
    if build_wheelhouse_if_needed or not has_usable_wheelhouse(eff_wh):
        if not build_wheelhouse_if_needed:
            raise FileNotFoundError(
                f"Wheelhouse not found or incomplete at {eff_wh}; pass --build-wheelhouse or set MIXER_WHEELHOUSE_DIR."
            )
        build_local_wheelhouse(repo_root, eff_wh)

    from scripts.build_attribution_only_wheel import build_attribution_only_wheel

    with tempfile.TemporaryDirectory(prefix="mixer_wheel_closure_") as tmp:
        root_tmp = Path(tmp)
        std_whl = build_standard_wheel(repo_root, root_tmp / "dist_std", wheelhouse_dir=eff_wh)
        attr_whl = build_attribution_only_wheel(root_tmp / "dist_attr")

        std_res = verify_wheel_in_isolated_venv(
            std_whl,
            eff_wh,
            root_tmp / "run_std",
            catalog_policy="FULL_COMPILED_CATALOG",
        )
        attr_res = verify_wheel_in_isolated_venv(
            attr_whl,
            eff_wh,
            root_tmp / "run_attr",
            catalog_policy="ATTRIBUTION_ONLY_CATALOG",
        )

    print("WHEEL_INSTALL_MODE=isolated_dependency_closure")
    return {
        "wheel_install_mode": "isolated_dependency_closure",
        "wheelhouse_dir": str(eff_wh),
        "wheelhouse_wheel_count": len(list(eff_wh.glob("*.whl"))),
        "standard_wheel": std_res,
        "attribution_only_wheel": attr_res,
        "passed": bool(std_res["passed"] and attr_res["passed"]),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify isolated wheel dependency closure without .pth bridges.")
    parser.add_argument("--wheelhouse", type=Path, default=None, help="Directory of prebuilt .whl dependencies")
    parser.add_argument(
        "--build-wheelhouse",
        action="store_true",
        help="Populate --wheelhouse via `pip wheel` before running offline isolated installs",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report output path")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    report = run_wheel_closure_verification(
        wheelhouse_dir=args.wheelhouse,
        build_wheelhouse_if_needed=args.build_wheelhouse,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
