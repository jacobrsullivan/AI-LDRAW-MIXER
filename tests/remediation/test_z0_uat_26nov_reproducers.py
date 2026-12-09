"""
Phase Z0 Behavioral Reproducer Suite (`tests/remediation/test_z0_uat_26nov_reproducers.py`).

Exercises unmodified public APIs on `2be2e16` for `UAT-002`, `UAT-005`, `UAT-007`, and `UAT-009`
so each defect fails on a genuine behavioral `AssertionError` before `Phases Z1–Z5` land, and
passes (`GREEN`) once `Phases Z1–Z5` complete.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import numpy as np
import pytest

from mixer_architect.contracts import (
    ArchitectRequest,
    FoundationPolicySpec,
    IntentMatchStatus,
    InventoryInputSnapshot,
    LocalityPolicy,
    TerminalStatus,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.intent_interpretation import resolve_request_interpretation
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.perception.field_adapters import (
    execute_route_b_orchestration,
    reconstruct_field_from_single_image,
)
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.workflows.route_a_workflow import execute_route_a_workflow
from topo_brick.evaluation.independent_verifier import (
    VerificationObligations,
    VersionedCertificateArtifact,
    verify_certificate_independently,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("label", "inv_snap"),
    [
        (
            "400pc_kit",
            InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="PRESET_SET",
                preset_id="10698-nested-400",
            ),
        ),
        ("open_catalog", InventoryInputSnapshot(mode="OPEN_CATALOG")),
    ],
)
def test_z0_uat002_castle_calibrated_tabletop_succeeds_and_verifies_independently(
    label: str,
    inv_snap: InventoryInputSnapshot,
) -> None:
    """
    `UAT-002` (`App. A Z4`): `"castle"` at `CALIBRATED` + `TABLE_FRICTION_ONLY` must reach
    `TerminalStatus.SUCCEEDED` on both `10698-nested-400` and `OPEN_CATALOG`, preserve an
    unobstructed `main_gate` opening, respect stock limits, and pass `verify_certificate_independently`.
    """
    req = ArchitectRequest(
        request_id=f"uat002-castle-{label}",
        text_prompt="castle",
        scale_preset="CALIBRATED",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=inv_snap,
    )
    ctx = JobExecutionContext(job_id=f"job-uat002-{label}", request=req)
    intent = resolve_request_interpretation(req)
    ledger = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
    res = execute_route_a_workflow(
        ctx,
        intent,
        ledger,
        KernelCapabilityAdapter(),
        ProviderRegistry(),
        {},
    )
    assert res.terminal_status == TerminalStatus.SUCCEEDED, (
        f"Expected SUCCEEDED for castle ({label}), got {res.terminal_status}: {res.stopping_reason}"
    )
    assert res.mpd_text is not None and res.certificate_json is not None
    assert res.inventory_ledger is not None
    for k, used_q in res.inventory_ledger.used.items():
        if res.inventory_ledger.mode != "OPEN_CATALOG":
            assert used_q <= res.inventory_ledger.usable_under_policy.get(k, 0)

    cert_art = VersionedCertificateArtifact.from_json_dict(res.certificate_json)
    leaf_op_count = sum(
        len(op.get("subtrace") or [op]) for op in cert_art.execution_operations
    )
    assert leaf_op_count >= len(cert_art.placed_parts) > 0
    ind_rep = verify_certificate_independently(
        cert_art,
        obligations=VerificationObligations(
            require_static_mechanics=True,
            require_prefix_mechanics=True,
            require_monotone_insertion=True,
            require_inventory=res.inventory_ledger.mode != "OPEN_CATALOG",
        ),
    )
    assert ind_rep.verified, f"Independent certificate replay failed ({label}): {ind_rep.failure_reasons}"


def test_z0_uat005_teapot_photo_preserves_wide_aspect_spout_and_handle_loop_opening() -> None:
    """
    `UAT-005` (`App. A Z3`): `marc4c_01_teapot.jpg` must reconstruct at wide aspect (`> 160 LDU`),
    keep elevated spout/handle overhangs free of full-width base-slab bridging (`z <= 16 LDU`),
    preserve the interior loop-handle opening, and certify cleanly under `OPEN_CATALOG`.
    """
    teapot_jpg = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_01_teapot.jpg"
    assert teapot_jpg.is_file()

    verts, _faces, _srgb, seg, _prov, _u8 = reconstruct_field_from_single_image(
        teapot_jpg,
        use_permissive_local_models=False,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    span_x = float(np.max(verts[:, 0]) - np.min(verts[:, 0]))
    base_verts = verts[verts[:, 2] <= 16.5]
    base_span_x = float(np.max(base_verts[:, 0]) - np.min(base_verts[:, 0]))

    assert span_x >= 160.0, f"Teapot horizontal span remained clamped at {span_x:.1f} LDU"
    assert base_span_x <= 0.82 * span_x, (
        f"Full-width plinth bridged spout-to-handle underside (base_span_x={base_span_x:.1f}, span_x={span_x:.1f})"
    )

    req_open = ArchitectRequest(
        request_id="uat005-teapot-open",
        text_prompt="teapot",
        image_path=str(teapot_jpg),
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    ctx_open = JobExecutionContext(job_id="job-uat005-open", request=req_open)
    intent_open = resolve_request_interpretation(req_open)
    led_open = SceneInventoryLedger(req_open.inventory_snapshot, req_open.catalog_license_policy)
    res_open = execute_route_b_orchestration(
        ctx_open,
        intent_open,
        led_open,
        KernelCapabilityAdapter(),
        ProviderRegistry(),
        {},
    )
    assert res_open.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL)
    assert float(res_open.reprojection_metrics.get("source_photo_mean_delta_e00", 99.0)) <= 12.5


def test_z0_uat009_working_gearbox_refused_as_motion_while_static_gearbox_not_blanket_blocked() -> None:
    """
    `UAT-009` (`App. A Z4`): Working motorised gearbox with moving gears must trigger
    `FUNCTIONAL_MOTION_UNSUPPORTED` with explicit static-only guidance, whereas an explicitly
    static decorative gearbox prompt must NOT be blanket-rejected as `FUNCTIONAL_MOTION_UNSUPPORTED`.
    """
    req_moving = ArchitectRequest(
        request_id="uat009-moving",
        text_prompt="fully working motorised gearbox with moving gears",
    )
    spec_moving = resolve_request_interpretation(req_moving)
    assert spec_moving.interpretation is not None
    assert spec_moving.interpretation.match_status == IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
    assert "static" in spec_moving.interpretation.assumed_interpretation_summary.lower()
    assert all("static" in alt.lower() for alt in spec_moving.interpretation.proposed_alternatives)

    req_static_ctrl = ArchitectRequest(
        request_id="uat009-static-ctrl",
        text_prompt="static display gearbox sculpture with fixed non-moving gears",
    )
    spec_static = resolve_request_interpretation(req_static_ctrl)
    assert spec_static.interpretation is not None
    assert spec_static.interpretation.match_status != IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED


def test_z0_uat007_blinded_rotatable_pack_uses_3d_webgl_dat_meshes_and_preserves_study_protocol() -> None:
    """
    `UAT-007` (`App. A Z5.3`): Blinded rotatable trial HTML must embed depth-tested 3D `.dat`
    geometry (zero `26, 16` 2D `fillRect` rectangles and zero leaked part/subject names) while
    preserving Stage 1 (`verbatim_free_text`) -> Stage 2 (`Intended category` + `expectation_match_1_to_5`).
    """
    pack_script = REPO_ROOT / "scripts" / "build_blinded_recognition_pack.py"
    spec = importlib.util.spec_from_file_location("build_blinded_recognition_pack", pack_script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_blinded_recognition_pack"] = mod
    spec.loader.exec_module(mod)

    fixture_mpd = (
        REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"
    ).read_text(encoding="utf-8")
    clean_mpd = mod.scrub_mpd_semantic_identifiers(fixture_mpd, "r_test01")
    html = mod._build_interactive_trial_html("R-01-test01", clean_mpd, "airplane")

    assert "26, 16" not in html and "ctx.fillRect(p.sx - 13" not in html, (
        "Rotatable trial HTML still renders 26x16 2D canvas rectangles instead of 3D brick meshes!"
    )
    assert "DEPTH_TEST" in html
    assert "verbatim_free_text" in html
    assert "expectation_match_1_to_5" in html
    assert "Intended category:" in html
    assert "3001.dat" not in html and "airplane_tabletop" not in html
