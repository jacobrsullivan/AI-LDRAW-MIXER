"""
Gate Y2 Automated Verification Suite (`tests/architect/test_y2_visual_measurement_availability_and_ranking.py`).

Verifies `Phase Y2` (`ARCH-02` & `Appendix A Y2`):
  1. Paired `"airplane"` `RuntimeError` probe on `portfolio_search.render_mesh_measurement_view`:
     records `target_reprojection_status == "UNAVAILABLE"`, `silhouette_iou_2d is None`,
     `target_reprojection_failure_reason` containing `"RuntimeError"`, zero `0.85` defaults, and
     `failed_cand.lexicographic_key() < measured_cand.lexicographic_key()`.
  2. Exercises `MEASURED` `0.0`, `UNAVAILABLE` (`None`), `NOT_APPLICABLE` (`None`), and
     `MALFORMED_RESPONSE` VLM states through `evaluate_candidate_with_critic` (both normal and
     `deterministic_checks_enabled=False` Ablation 3 mode), `CandidateResult.lexicographic_key()`,
     and `Route B` promptless photo vs. mesh builds (distinct `source_photo_*` vs. `conditioned_mesh_*`
     provenance with zero `TypeError`s).
  3. Mechanical dominance: an uncertified candidate (`cert_profile_passed=False`) with `0.98` measured
     IoU strictly ranks below a certified candidate (`cert_profile_passed=True`) with `UNAVAILABLE`
     visual measurement or `0.0` measured IoU.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from types import SimpleNamespace
import manifold3d as m3d
import numpy as np
from PIL import Image, ImageDraw

from mixer_architect.contracts import (
    ArchitectRequest,
    CandidateResult,
    CertificationProfile,
    FoundationPolicySpec,
    InventoryLedgerReport,
    JobBudget,
    LocalityPolicy,
    MeasurementAvailability,
    PredicateCheckResult,
    TerminalStatus,
    VlmCritiqueStatus,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
import mixer_architect.planner.portfolio_search as ps_mod
from mixer_architect.planner.portfolio_search import evaluate_hypothesis_portfolio
from mixer_architect.router import extract_intent_spec, synthesize_dsl_from_intent
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.vqa_critic import evaluate_candidate_with_critic


def _open_ledger_report() -> InventoryLedgerReport:
    return InventoryLedgerReport(
        mode="OPEN_CATALOG",
        is_total_stock=True,
        supplied={},
        usable_under_policy={},
        reserved={},
        used={"3001:4": 6},
        remaining={},
    )


def test_y2_paired_airplane_render_failure_never_boosts_rank(monkeypatch) -> None:
    req = ArchitectRequest(
        request_id="y2-airplane-pair",
        text_prompt="airplane",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        baseplate_in_bom=False,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
    )
    intent = extract_intent_spec(req)
    dsl = synthesize_dsl_from_intent(intent)
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()

    # Arm A: Normal Mode 2 measurement
    out_measured = evaluate_hypothesis_portfolio(
        ctx=JobExecutionContext("job-y2-meas", req),
        intent=intent,
        base_dsl=dsl,
        base_ledger=SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy),
        adapter=adapter,
        reg=reg,
        active_providers={},
        enable_portfolio=False,
    )
    measured_cand = out_measured.best_candidate
    assert measured_cand is not None and measured_cand.cert_profile_passed
    assert measured_cand.visual_scores.target_reprojection_status == MeasurementAvailability.MEASURED
    assert measured_cand.visual_scores.silhouette_iou_2d is not None
    assert measured_cand.visual_scores.silhouette_iou_2d != 0.85

    # Arm B: Identical candidate with simulated renderer crash
    def _boom_render(*_args, **_kwargs):
        raise RuntimeError("simulated offscreen renderer crash")

    monkeypatch.setattr(ps_mod, "render_mesh_measurement_view", _boom_render)
    out_failed = evaluate_hypothesis_portfolio(
        ctx=JobExecutionContext("job-y2-fail", req),
        intent=intent,
        base_dsl=dsl,
        base_ledger=SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy),
        adapter=adapter,
        reg=reg,
        active_providers={},
        enable_portfolio=False,
    )
    failed_cand = out_failed.best_candidate
    assert failed_cand is not None and failed_cand.cert_profile_passed
    assert failed_cand.visual_scores.target_reprojection_status == MeasurementAvailability.UNAVAILABLE
    assert failed_cand.visual_scores.silhouette_iou_2d is None
    assert failed_cand.visual_scores.silhouette_precision_2d is None
    assert failed_cand.visual_scores.silhouette_recall_2d is None
    assert failed_cand.visual_scores.target_reprojection_failure_reason is not None
    assert "RuntimeError" in failed_cand.visual_scores.target_reprojection_failure_reason

    # Monotone missing-evidence ordering: failed measurement MUST rank strictly below measured!
    assert failed_cand.lexicographic_key() < measured_cand.lexicographic_key()


def test_y2_measured_zero_unavailable_inapplicable_malformed_vlm_and_mechanical_dominance(
    tmp_path: Path, monkeypatch
) -> None:
    led = _open_ledger_report()
    preds_ok = (
        PredicateCheckResult(
            predicate_id="P1",
            is_hard=True,
            passed=True,
            verifier_source="DETERMINISTIC_GEOMETRY",
            measured_value=1,
        ),
    )

    # 1. Mechanical dominance: uncertified candidate with 0.98 IoU MUST rank below certified with UNAVAILABLE or 0.0 IoU!
    cand_uncert_high_vis = CandidateResult(
        plan_id="uncert-high",
        candidate_hash="aaaa000000000001",
        cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        cert_profile_passed=False,
        mandatory_cert_statuses={"static_mechanics": "FAIL"},
        inventory_ledger=led,
        predicate_results=preds_ok,
        hard_predicate_pass_fraction=1.0,
        visual_scores=VisualCritiqueScores(
            mesh_overlap_status=MeasurementAvailability.MEASURED,
            target_volumetric_iou=0.98,
            exterior_crust_iou=0.98,
            target_reprojection_status=MeasurementAvailability.MEASURED,
            silhouette_iou_2d=0.98,
            visible_pixel_mean_delta_e00=1.0,
        ),
        useful_volume_ldu3=500_000,
    )
    cand_cert_unavail = CandidateResult(
        plan_id="cert-unavail",
        candidate_hash="aaaa000000000002",
        cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        cert_profile_passed=True,
        mandatory_cert_statuses={"static_mechanics": "PASS"},
        inventory_ledger=led,
        predicate_results=preds_ok,
        hard_predicate_pass_fraction=1.0,
        visual_scores=VisualCritiqueScores(
            mesh_overlap_status=MeasurementAvailability.MEASURED,
            target_volumetric_iou=0.40,
            exterior_crust_iou=0.40,
            target_reprojection_status=MeasurementAvailability.UNAVAILABLE,
            silhouette_iou_2d=None,
        ),
        useful_volume_ldu3=80_000,
        mpd_text="0 FILE ok.ldr\n1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n",
    )
    cand_cert_zero_iou = cand_cert_unavail.model_copy(
        update={
            "plan_id": "cert-zero-iou",
            "candidate_hash": "aaaa000000000003",
            "visual_scores": VisualCritiqueScores(
                mesh_overlap_status=MeasurementAvailability.MEASURED,
                target_volumetric_iou=0.40,
                exterior_crust_iou=0.40,
                target_reprojection_status=MeasurementAvailability.MEASURED,
                target_reprojection_source="mode2_dat_mesh_reprojection",
                silhouette_iou_2d=0.0,
                silhouette_precision_2d=0.0,
                silhouette_recall_2d=0.0,
                visible_pixel_mean_delta_e00=10.0,
            ),
        }
    )

    assert cand_uncert_high_vis.lexicographic_key() < cand_cert_unavail.lexicographic_key()
    assert cand_uncert_high_vis.lexicographic_key() < cand_cert_zero_iou.lexicographic_key()
    # Measured 0.0 has visual_avail_rank == 1 > UNAVAILABLE visual_avail_rank == 0
    assert cand_cert_unavail.lexicographic_key() < cand_cert_zero_iou.lexicographic_key()

    # 2. Exercise UNAVAILABLE & MALFORMED_RESPONSE through evaluate_candidate_with_critic
    #    in BOTH normal mode and Ablation 3 (deterministic_checks_enabled=False)!
    req_c = ArchitectRequest(
        request_id="y2-critic",
        text_prompt="biplane",
        locality_policy=LocalityPolicy.LOCAL_ONLY,
    )
    intent_c = extract_intent_spec(req_c)
    reg = ProviderRegistry()

    # Offline / VLM not run + UNAVAILABLE silhouette in Ablation 3 -> zero float(None) TypeError!
    crit_abl_unavail = evaluate_candidate_with_critic(
        req_c,
        intent_c,
        cand_cert_unavail,
        reg,
        use_local_mlx_vqa=False,
        deterministic_checks_enabled=False,
    )
    assert crit_abl_unavail.updated_candidate.hard_predicate_pass_fraction == 0.0
    assert all(r.measured_value is None and not r.passed for r in crit_abl_unavail.updated_candidate.predicate_results)

    # Simulate malformed VLM reply ("not valid json" / missing visual_score) on a real certified candidate
    import mixer_architect.dsl.llm_synthesizer as syn_mod
    import mixer_architect.verification.vqa_critic as vc_mod
    import sys

    real_biplane = execute_architect_pipeline(
        JobExecutionContext(
            "job-y2-vlm-base",
            ArchitectRequest(
                request_id="y2-vlm-base",
                text_prompt="biplane",
                foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
                baseplate_in_bom=False,
                locality_policy=LocalityPolicy.OFFLINE,
                budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
            ),
        )
    )
    assert real_biplane.certificate_json is not None and real_biplane.mpd_text is not None
    cand_with_cert = cand_cert_zero_iou.model_copy(
        update={
            "mpd_text": real_biplane.mpd_text,
            "certificate_json": real_biplane.certificate_json,
            "visual_scores": cand_cert_zero_iou.visual_scores.model_copy(update={"silhouette_iou_2d": 0.91}),
        }
    )

    monkeypatch.setattr(vc_mod, "is_mlx_metal_usable", lambda: True)
    monkeypatch.setattr(reg, "resolve_verified_hf_snapshot", lambda *_a, **_kw: tmp_path)
    monkeypatch.setattr(
        syn_mod,
        "get_cached_mlx_vlm",
        lambda *_a, **_kw: (SimpleNamespace(config={}), SimpleNamespace(), False),
    )
    fake_mlx_vlm = SimpleNamespace(
        generate=lambda *_a, **_kw: SimpleNamespace(text='{"hint": "no score key here"}'),
    )
    fake_prompt_utils = SimpleNamespace(apply_chat_template=lambda *_a, **_kw: "prompt")
    monkeypatch.setitem(sys.modules, "mlx_vlm", fake_mlx_vlm)
    monkeypatch.setitem(sys.modules, "mlx_vlm.prompt_utils", fake_prompt_utils)

    crit_malformed = evaluate_candidate_with_critic(
        req_c,
        intent_c,
        cand_with_cert,
        reg,
        use_local_mlx_vqa=True,
        deterministic_checks_enabled=True,
    )
    vs_mal = crit_malformed.updated_candidate.visual_scores
    assert vs_mal.vlm_status == VlmCritiqueStatus.MALFORMED_RESPONSE
    assert vs_mal.vlm_evaluated is False
    assert vs_mal.vqa_advisory_score is None  # NEVER copies 0.91 silhouette_iou_2d into vqa_advisory_score!
    assert vs_mal.vlm_failure_reason is not None

    # 3. Route B promptless photo build (0 textual predicates) vs. Route B mesh build:
    #    distinct source_photo_* vs. conditioned_mesh_* provenance!
    rgba = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.polygon([(64, 16), (108, 56), (96, 112), (32, 112), (20, 56)], fill=(200, 48, 42, 255))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    b64_png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    res_photo = execute_architect_pipeline(
        JobExecutionContext(
            "job-y2-photo",
            ArchitectRequest(
                request_id="y2-photo-promptless",
                text_prompt="",
                image_base64=b64_png,
                foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
                baseplate_in_bom=False,
                locality_policy=LocalityPolicy.OFFLINE,
                budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
            ),
        )
    )
    assert res_photo.terminal_status == TerminalStatus.SUCCEEDED
    assert res_photo.visual_scores is not None
    assert res_photo.visual_scores.mesh_overlap_status == MeasurementAvailability.MEASURED
    assert res_photo.visual_scores.mesh_overlap_source == "conditioned_mesh_5x5x6"
    assert res_photo.visual_scores.target_reprojection_status == MeasurementAvailability.MEASURED
    assert res_photo.visual_scores.target_reprojection_source == "conditioned_mesh_silhouette"
    assert res_photo.visual_scores.source_photo_status == MeasurementAvailability.MEASURED
    assert res_photo.visual_scores.source_photo_source == "camera_registered_split_view"
    assert res_photo.visual_scores.source_photo_silhouette_iou_2d is not None

    # Route B mesh build (no source photo -> source_photo_status == NOT_APPLICABLE, values None!)
    import struct

    cube = m3d.Manifold.cube((80.0, 80.0, 72.0), False).to_mesh()
    verts = np.asarray(cube.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(cube.tri_verts, dtype=np.int32)
    stl_p = tmp_path / "y2_mesh.stl"
    chunks = [b"Y2_STL".ljust(80, b"\0"), struct.pack("<I", int(faces.shape[0]))]
    for f in faces:
        v0, v1, v2 = verts[int(f[0])], verts[int(f[1])], verts[int(f[2])]
        chunks.append(struct.pack("<12fH", 0.0, 0.0, 1.0, *v0, *v1, *v2, 0))
    stl_p.write_bytes(b"".join(chunks))

    res_mesh = execute_architect_pipeline(
        JobExecutionContext(
            "job-y2-mesh",
            ArchitectRequest(
                request_id="y2-mesh-promptless",
                text_prompt="",
                mesh_path=str(stl_p),
                foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
                baseplate_in_bom=False,
                locality_policy=LocalityPolicy.OFFLINE,
                budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1),
            ),
        )
    )
    assert res_mesh.terminal_status == TerminalStatus.SUCCEEDED
    assert res_mesh.visual_scores is not None
    assert res_mesh.visual_scores.source_photo_status == MeasurementAvailability.NOT_APPLICABLE
    assert res_mesh.visual_scores.source_photo_source is None
    assert res_mesh.visual_scores.source_photo_silhouette_iou_2d is None
