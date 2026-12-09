"""
Milestone M4 Exit Gate (`Gate M4`) — Source-Photo Reprojection Independence (`F15`),
Content-Hashed `.dat` Cache Invalidation (§6.3), and Live Physical Memory Profiling (§8).
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw
import pytest

from topo_brick.interface.ldu_frames import LDUFrame
from topo_brick.interface.port_manifold import AssemblyState

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    GenerationRoute,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.field_adapters import (
    DirectFieldAdapter,
    realize_conditioned_material_field,
    reconstruct_field_from_single_image,
)
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.dual_renderer import (
    _load_or_build_dat_triangles_cached,
    _resolve_dat_file_in_dir,
    get_assembly_geometry_provenance,
    get_part_local_triangles_tb_frame,
)


def test_f15_source_photo_iou_detects_mesh_perturbation_and_runs_post_repair(tmp_path: Path) -> None:
    """
    `F15`: Holding the input photograph fixed while perturbing the conditioned 3D mesh degrades
    `source_photo_silhouette_iou_2d` (proving independence from target-mesh error sharing!).
    """
    img = Image.new("RGB", (192, 192), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Wide symmetric red stepped arch/monument in the photograph (`aspect ~ 2.4 : 1` wide)
    draw.rectangle([24, 96, 168, 168], fill=(195, 42, 34))
    draw.rectangle([52, 64, 140, 96], fill=(195, 42, 34))

    reg = ProviderRegistry()
    adapter = KernelCapabilityAdapter()
    verts_ok, faces_ok, c_ok, seg, prov_str, delighted_u8 = reconstruct_field_from_single_image(
        img,
        use_permissive_local_models=False,
        reg=reg,
        locality_policy=LocalityPolicy.OFFLINE,
    )

    req = ArchitectRequest(
        request_id="req-m4-photo-ok",
        text_prompt="red stone monument",
        route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    intent = extract_intent_spec(req)

    field_ok = DirectFieldAdapter.build_field(
        verts_ok,
        faces_ok,
        c_ok,
        subject_category="monument",
        apply_delighting=False,
        provider_id=prov_str,
        source_photo_rgb=delighted_u8,
        source_photo_fg_mask=seg.hard_foreground_mask,
    )
    res_ok = realize_conditioned_material_field(
        JobExecutionContext(job_id="j-m4-ok", request=req),
        intent,
        field_ok,
        SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy),
        adapter,
        reg,
        {},
    )
    assert res_ok.terminal_status == TerminalStatus.SUCCEEDED

    # Perturb conditioned 3D mesh into a tall needle (`0.22x` X width, `2.6x` Z height) while keeping
    # the EXACT SAME input photo (`delighted_u8` & `seg.hard_foreground_mask`)!
    verts_perturbed = verts_ok.copy()
    verts_perturbed[:, 0] *= 0.22
    verts_perturbed[:, 2] *= 2.60

    field_bad = DirectFieldAdapter.build_field(
        verts_perturbed,
        faces_ok,
        c_ok,
        subject_category="monument",
        apply_delighting=False,
        provider_id=prov_str,
        source_photo_rgb=delighted_u8,
        source_photo_fg_mask=seg.hard_foreground_mask,
    )
    req_bad = req.model_copy(update={"request_id": "req-m4-photo-bad"})
    res_bad = realize_conditioned_material_field(
        JobExecutionContext(job_id="j-m4-bad", request=req_bad),
        intent,
        field_bad,
        SceneInventoryLedger(req_bad.inventory_snapshot, req_bad.catalog_license_policy),
        adapter,
        reg,
        {},
    )
    assert res_bad.terminal_status == TerminalStatus.SUCCEEDED

    iou_src_ok = res_ok.reprojection_metrics["source_photo_silhouette_iou_2d"]
    iou_src_bad = res_bad.reprojection_metrics["source_photo_silhouette_iou_2d"]
    assert "target_mesh_silhouette_iou_2d" in res_ok.reprojection_metrics
    assert iou_src_bad < iou_src_ok - 0.15, (
        f"Expected perturbed mesh to degrade source_photo_silhouette_iou_2d significantly: "
        f"ok={iou_src_ok:.4f}, bad={iou_src_bad:.4f}"
    )


def test_s63_content_hashed_dat_cache_invalidates_on_dat_file_modification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """§6.3: Modifying a `.dat` file in `LDRAW_DIR` automatically invalidates its `.npy` mesh cache."""
    fake_ldraw = tmp_path / "custom_ldraw"
    parts_dir = fake_ldraw / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    fake_data = tmp_path / "mixer_data"
    monkeypatch.delenv("AI_LDRAW_MIXER_DATA_DIR", raising=False)
    monkeypatch.setenv("LDRAW_DIR", str(fake_ldraw))
    monkeypatch.setenv("MIXER_DATA_DIR", str(fake_data))
    _resolve_dat_file_in_dir.cache_clear()
    _load_or_build_dat_triangles_cached.cache_clear()

    dat_file = parts_dir / "3005.dat"
    # Version 1: 1 triangle
    dat_file.write_text(
        "0 Brick 1 x 1\n3 16 -10 0 -10 10 0 -10 10 -24 -10\n",
        encoding="utf-8",
    )
    tris_v1 = get_part_local_triangles_tb_frame("3005")
    assert tris_v1.shape == (1, 3, 3)

    # Modify `3005.dat` in place to have 2 triangles (1 quad) -> MUST invalidate old cache automatically!
    dat_file.write_text(
        "0 Brick 1 x 1 v2\n4 16 -10 0 -10 10 0 -10 10 -24 -10 -10 -24 -10\n",
        encoding="utf-8",
    )
    tris_v2 = get_part_local_triangles_tb_frame("3005")
    assert tris_v2.shape == (2, 3, 3)

    cache_files = list((fake_data / "renders" / "dat_mesh_cache").glob("3005_????????????_v5.npy"))
    assert len(cache_files) == 2

    asm = AssemblyState()
    asm.place_root_part("3005", LDUFrame(0, (0, 0, 0)), is_grounded=True, color_id=4)
    asm.place_root_part("3001", LDUFrame(0, (60, 0, 0)), is_grounded=True, color_id=14)
    prov = get_assembly_geometry_provenance(asm)
    assert prov["geometry_source"] == "MIXED_DAT_AND_PARAMETRIC"
    assert prov["dat_backed_parts"] == 1
    assert prov["total_parts"] == 2
    assert prov["dat_coverage_ratio"] == 0.5


def test_s8_live_current_phys_footprint_increases_and_decreases_after_free() -> None:
    """§8: `get_current_phys_footprint_mb()` tracks live physical memory (decreasing after unmapping 200 MiB)."""
    import json
    import subprocess
    import sys

    # Measure inside a fresh subprocess so background GC/page-compression of preceding multi-GB test suites
    # cannot skew the baseline delta around the isolated 200 MiB anonymous mmap allocation.
    probe = """
import gc, json, mmap
from mixer_architect.runtime.scheduler import get_current_phys_footprint_mb, get_peak_rss_mb
gc.collect()
base_mb = get_current_phys_footprint_mb()
size_bytes = 200 * 1024 * 1024
mm = mmap.mmap(-1, size_bytes)
try:
    for offset in range(0, size_bytes, 4096):
        mm[offset] = 7
    during_mb = get_current_phys_footprint_mb()
finally:
    mm.close()
gc.collect()
after_mb = get_current_phys_footprint_mb()
peak_mb = get_peak_rss_mb()
print(json.dumps({"base_mb": base_mb, "during_mb": during_mb, "after_mb": after_mb, "peak_mb": peak_mb}))
"""
    out = json.loads(subprocess.check_output([sys.executable, "-c", probe], text=True).strip())
    base_mb = float(out["base_mb"])
    during_mb = float(out["during_mb"])
    after_mb = float(out["after_mb"])
    peak_mb = float(out["peak_mb"])
    assert during_mb >= base_mb + 140.0, f"Expected >= +140 MiB increase, got {base_mb} -> {during_mb}"
    assert after_mb <= during_mb - 140.0, (
        f"Expected live footprint to drop by >= 140 MiB after munmap, got during={during_mb} -> after={after_mb}"
    )
    assert peak_mb >= after_mb
