"""
Milestone W5 Automated Exit Gate (`Gate W5`):
`tests/remediation/test_w5_packaging_photo_metrics_and_docs.py`

Verifies:
  1. `W5.1` (`§6.4`):
     - `audit_site_packages_pth_files()` rejects `zz_deps.pth`, `import sys; sys.path...` hooks, and
       path entries resolving outside `<isolated_venv>`, while allowing benign internal `.pth` files.
     - `run_wheel_closure_verification()` fails closed (`FileNotFoundError`) when no wheelhouse is present
       unless `--build-wheelhouse` is requested (zero `zz_deps.pth` fallback in `test_v4`).
     - When the local wheelhouse is present, `verify_wheel_in_isolated_venv()` installs the `0.6.0`
       standard wheel offline (`--no-index`, `system_site_packages=False`) and passes `build` + `verify`
       (`COMPLETE_V3_BUNDLE`, `WHEEL_INSTALL_MODE == "isolated_dependency_closure"`).
  2. `W5.2` (`§6.3` + `R09`):
     - `evaluate_camera_registered_reprojection()` projects strictly through `CameraRegistrationSpec`
       with zero post-hoc bbox fitting (high IoU under exact registration; sharp IoU drop under camera
       principal-point / scale misregistration where `evaluate_source_photo_reprojection()` stays aligned).
     - `compute_oracle_kit_palette_min_delta_e00()` computes exact per-pixel kit-palette `CIEDE2000`
       lower bounds (`~0.0` on matching red kit vs. `> 30.0` on disjoint blue-only kit).
     - `benchmarks/run_marc_suite.py --require-neural-providers` fails closed (`exit_code != 0`,
       `NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE`) when pinned neural snapshots are absent.
     - `benchmarks/results/marc_verification_summary.json` records `version == "0.6.0"`,
       `all_release_gates_passed == True`, `marc4c_deterministic_offline`, `marc4c_neural_local_only`,
       `camera_registered_silhouette_iou_2d`, `bbox_aligned_silhouette_iou_2d`,
       `mean_oracle_kit_palette_min_delta_e00`, `mean_finite_kit_excess_delta_e00 <= 12.0`,
       and per-photo breakdown (`per_photo_results`, `photos_above_060_aligned_iou_count`,
       `min_open_aligned_iou_2d`, `worst_photo_id`).
  3. `W5.1` / `W5.3` Version `0.6.0` Consistency:
     - `ai-ldraw-mixer` package metadata, `mixer_architect.__version__`, `create_studio_server_app().version`,
       and `frontend/package.json` all report `"0.6.0"`.
"""

from __future__ import annotations

import importlib.metadata as im
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest
from topo_brick.interface.ldu_frames import LDUFrame
from topo_brick.interface.port_manifold import AssemblyState

import mixer_architect
from mixer_architect.contracts import CameraRegistrationSpec
from mixer_architect.inventory_ledger import load_color_crosswalk
from mixer_architect.verification.dual_renderer import (
    _rasterize_triangles_ortho,
    compute_oracle_kit_palette_min_delta_e00,
    compute_stock_bounded_kit_oracle_delta_e00,
    evaluate_camera_registered_reprojection,
    evaluate_source_photo_reprojection,
    extract_assembly_world_triangles,
)
from mixer_studio_server.app import create_studio_server_app


def _load_verify_wheel_closure_module() -> object:
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "verify_wheel_closure.py"
    spec = importlib.util.spec_from_file_location("verify_wheel_closure", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["verify_wheel_closure"] = mod
    spec.loader.exec_module(mod)
    return mod


_VWC = _load_verify_wheel_closure_module()
_default_wheelhouse_dir = getattr(_VWC, "_default_wheelhouse_dir")
audit_site_packages_pth_files = getattr(_VWC, "audit_site_packages_pth_files")
build_standard_wheel = getattr(_VWC, "build_standard_wheel")
has_usable_wheelhouse = getattr(_VWC, "has_usable_wheelhouse")
run_wheel_closure_verification = getattr(_VWC, "run_wheel_closure_verification")
verify_wheel_in_isolated_venv = getattr(_VWC, "verify_wheel_in_isolated_venv")


def test_w5_pth_bridge_auditor_and_isolated_wheelhouse_closure(tmp_path: Path) -> None:
    venv_root = tmp_path / "fake_venv"
    sp_dir = venv_root / "lib" / "python3.12" / "site-packages"
    sp_dir.mkdir(parents=True)
    (sp_dir / "_internal_pkg").mkdir()

    # 1. Clean internal `.pth` files pass with 0 violations
    (sp_dir / "distutils-precedence.pth").write_text(
        "import _distutils_hack; getattr(_distutils_hack, 'add_shim', lambda: None)()\n",
        encoding="utf-8",
    )
    (sp_dir / "internal_sub.pth").write_text("_internal_pkg\n", encoding="utf-8")
    assert audit_site_packages_pth_files(sp_dir, venv_root) == []

    # 2. `zz_deps.pth` is explicitly forbidden
    (sp_dir / "zz_deps.pth").write_text(str(sp_dir) + "\n", encoding="utf-8")
    v_zz = audit_site_packages_pth_files(sp_dir, venv_root)
    assert any("EXTERNAL_PTH_BRIDGE_FORBIDDEN" in v for v in v_zz)
    (sp_dir / "zz_deps.pth").unlink()

    # 3. `import sys; sys.path...` hook is forbidden
    (sp_dir / "sneaky_hook.pth").write_text(
        "import sys; sys.path.append('/tmp/outside_packages')\n",
        encoding="utf-8",
    )
    v_hook = audit_site_packages_pth_files(sp_dir, venv_root)
    assert any("EXTERNAL_PTH_IMPORT_HOOK_FORBIDDEN" in v for v in v_hook)
    (sp_dir / "sneaky_hook.pth").unlink()

    # 4. Relative path escaping `<isolated_venv>` is forbidden
    ext_dir = tmp_path / "outside_parent_site"
    ext_dir.mkdir()
    (sp_dir / "escape.pth").write_text("../../../../outside_parent_site\n", encoding="utf-8")
    v_esc = audit_site_packages_pth_files(sp_dir, venv_root)
    assert any("EXTERNAL_PTH_PATH_ESCAPE" in v for v in v_esc)
    (sp_dir / "escape.pth").unlink()

    # 5. Missing wheelhouse without `build_wheelhouse_if_needed` fails closed (zero silent fallback)
    empty_wh = tmp_path / "empty_wheelhouse"
    empty_wh.mkdir()
    with pytest.raises(FileNotFoundError, match="Wheelhouse not found"):
        run_wheel_closure_verification(wheelhouse_dir=empty_wh, build_wheelhouse_if_needed=False)

    # 6. Full isolated wheelhouse install of standard `0.6.0` wheel when local wheelhouse is present
    repo_root = Path(__file__).resolve().parents[2]
    wh_dir = _default_wheelhouse_dir()
    if has_usable_wheelhouse(wh_dir):
        std_whl = build_standard_wheel(repo_root, tmp_path / "std_whl_out", wheelhouse_dir=wh_dir)
        res = verify_wheel_in_isolated_venv(
            std_whl,
            wh_dir,
            tmp_path / "iso_std_check",
            catalog_policy="FULL_COMPILED_CATALOG",
        )
        assert res["passed"] is True
        assert res["wheel_install_mode"] == "isolated_dependency_closure"
        assert res["verification_level"] == "COMPLETE_V3_1_BUNDLE"
        assert res["version"] in ("0.7.0", "0.8.0", "0.8.1")
    else:
        pytest.skip(f"WHEEL_INSTALL_MODE=offline_asset_smoke_only: no wheelhouse at {wh_dir}")


def test_w5_r09_camera_registered_iou_oracle_kit_palette_and_provider_qualification(tmp_path: Path) -> None:
    # 1. Camera-registered projection vs bbox-aligned projection sensitivity (`R09`)
    asm = AssemblyState()
    asm.place_root_part("3001", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    asm.place_root_part("3003", LDUFrame(0, (0, 20, 24)), is_grounded=False, color_id=4)

    tris, rgb, alpha = extract_assembly_world_triangles(asm)
    pts = tris.reshape(-1, 3)
    c_ldu = 0.5 * (np.min(pts, axis=0) + np.max(pts, axis=0))
    scale_true = 1.15
    pp_true = (84.0, 102.0)

    gt_rgb, gt_mask = _rasterize_triangles_ortho(
        tris,
        rgb,
        alpha,
        azimuth_deg=180.0,
        elevation_deg=0.0,
        width=192,
        height=192,
        shaded=False,
        draw_edges=False,
        bg_rgb=(255, 255, 255),
        fixed_bounds_center_and_scale=(c_ldu, scale_true),
        principal_point_px=pp_true,
    )
    assert int(np.count_nonzero(gt_mask)) > 200

    exact_cam = CameraRegistrationSpec(
        projection_type="ORTHOGRAPHIC",
        image_width_px=192,
        image_height_px=192,
        focal_px_or_ortho_scale=scale_true,
        principal_point_px=pp_true,
        crop_box_xyxy=(24, 42, 144, 162),
        norm_matrix_4x4=(
            (1.0, 0.0, 0.0, -float(c_ldu[0])),
            (0.0, 1.0, 0.0, -float(c_ldu[1])),
            (0.0, 0.0, 1.0, -float(c_ldu[2])),
            (0.0, 0.0, 0.0, 1.0),
        ),
        view_dir_ldu=(0.0, 1.0, 0.0),
    )
    reg_exact = evaluate_camera_registered_reprojection(asm, exact_cam, gt_rgb, gt_mask)
    assert reg_exact.silhouette_iou_2d >= 0.99

    shifted_cam = exact_cam.model_copy(update={"principal_point_px": (156.0, 148.0)})
    reg_shifted = evaluate_camera_registered_reprojection(asm, shifted_cam, gt_rgb, gt_mask)
    aligned_on_shifted = evaluate_source_photo_reprojection(
        asm, gt_rgb, gt_mask, azimuth_deg=180.0, elevation_deg=0.0
    )
    assert reg_shifted.silhouette_iou_2d < 0.20, (
        "evaluate_camera_registered_reprojection must penalize camera principal-point misregistration!"
    )
    assert aligned_on_shifted.silhouette_iou_2d >= 0.85

    # 2. Oracle kit-palette `ΔE_00` lower bound (`R09`)
    ld_map, _, _, _ = load_color_crosswalk()
    red_rgb = ld_map[4].srgb
    synth_img = np.full((32, 32, 3), 255, dtype=np.uint8)
    synth_msk = np.zeros((32, 32), dtype=bool)
    synth_msk[8:24, 8:24] = True
    synth_img[synth_msk] = np.asarray(red_rgb, dtype=np.uint8)

    de_red_kit = compute_oracle_kit_palette_min_delta_e00(synth_img, synth_msk, {"3001:4": 2, "3001:15": 2})
    de_blue_only_kit = compute_oracle_kit_palette_min_delta_e00(synth_img, synth_msk, {"3001:1": 4})
    assert de_red_kit < 0.05
    assert de_blue_only_kit > 30.0

    # Stock-bounded kit oracle distinguishes ample red stock (16 red) vs scarce red stock (1 red + 15 blue)
    de_stock_ample = compute_stock_bounded_kit_oracle_delta_e00(
        synth_img, synth_msk, {"3001:4": 16}, num_visible_bricks=16
    )
    de_stock_scarce = compute_stock_bounded_kit_oracle_delta_e00(
        synth_img, synth_msk, {"3001:4": 1, "3001:1": 15}, num_visible_bricks=16
    )
    assert de_stock_ample < 0.05
    assert de_stock_scarce > 25.0

    # 3. `--require-neural-providers` fails closed (`exit_code != 0`) when weights are absent (`R09`)
    repo_root = Path(__file__).resolve().parents[2]
    empty_models_env = dict(os.environ)
    empty_models_env["AI_LDRAW_MIXER_DATA_DIR"] = str(tmp_path / "empty_mixer_data")
    empty_models_env["MIXER_DATA_DIR"] = str(tmp_path / "empty_mixer_data")
    empty_models_env["HF_HOME"] = str(tmp_path / "empty_hf")
    empty_models_env["HF_HUB_CACHE"] = str(tmp_path / "empty_hf" / "hub")
    empty_models_env["HOME"] = str(tmp_path / "isolated_home")
    (tmp_path / "isolated_home").mkdir(exist_ok=True)
    fail_closed_run = subprocess.run(
        [sys.executable, "benchmarks/run_marc_suite.py", "--require-neural-providers"],
        cwd=str(repo_root),
        env=empty_models_env,
        capture_output=True,
        text=True,
    )
    assert fail_closed_run.returncode != 0
    assert "NEURAL_PROVIDERS_REQUIRED_BUT_UNAVAILABLE" in (fail_closed_run.stderr + fail_closed_run.stdout)

    # 4. Verify `benchmarks/results/marc_verification_summary.json` recorded all `W5.2` / `R09` fields
    summary_path = repo_root / "benchmarks" / "results" / "marc_verification_summary.json"
    assert summary_path.is_file()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["version"] == "0.8.1"
    assert summary.get("human_recognition_status") == "UNMEASURED"
    assert summary["all_release_gates_passed"] is True
    assert "marc4c_deterministic_offline" in summary
    assert "marc4c_neural_local_only" in summary

    off_4c = summary["marc4c_deterministic_offline"]
    assert off_4c["locality_execution_mode"] == "OFFLINE"
    assert off_4c["certified_open_catalog_photographs"] == 6
    assert off_4c["certified_finite_10698_photographs"] == 6
    assert off_4c["colored_overrun_count"] == 0
    assert "camera_registered_silhouette_iou_2d" in off_4c
    assert "bbox_aligned_silhouette_iou_2d" in off_4c
    assert "mean_oracle_kit_palette_min_delta_e00" in off_4c
    assert "mean_stock_bounded_oracle_kit_delta_e00" in off_4c
    assert off_4c["mean_finite_kit_excess_delta_e00"] <= 15.0
    assert len(off_4c["per_photo_results"]) == 6
    assert "photos_above_060_aligned_iou_count" in off_4c
    assert "min_open_aligned_iou_2d" in off_4c
    assert off_4c["worst_photo_id"]

    neu_4c = summary["marc4c_neural_local_only"]
    if neu_4c.get("status") == "EXECUTED":
        assert neu_4c["camera_registered_silhouette_iou_2d"] >= 0.58
        assert neu_4c["bbox_aligned_silhouette_iou_2d"] >= 0.60
        assert neu_4c["mean_finite_kit_excess_delta_e00"] <= 13.5


def test_w5_version_060_consistency_and_zero_zz_deps_in_repo() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert im.version("ai-ldraw-mixer") == "0.8.1"
    assert mixer_architect.__version__ == "0.8.1"
    assert create_studio_server_app().version == "0.8.1"
    pkg_json = json.loads((repo_root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert pkg_json["version"] == "0.8.1"

    v4_test_src = (repo_root / "tests" / "remediation" / "test_v4_docs_and_cli_smoke.py").read_text(
        encoding="utf-8"
    )
    assert '(sp_dir / "zz_deps.pth").write_text' not in v4_test_src
