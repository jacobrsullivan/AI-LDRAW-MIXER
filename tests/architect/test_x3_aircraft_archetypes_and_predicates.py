"""
Gate X3 Verification Suite (`Phase X3`, `AIR-05` & `AIR-06`):
  1. Distinct aircraft archetypes (`biplane_aircraft`, `swept_wing_airliner`, `sailplane_glider`,
     `delta_jet_aircraft`) + evidence-honest generic `"airplane"` routing: all 4 build end-to-end,
     pass `VERIFIED_OFFICIAL_DAT_AND_JOINTS`, and satisfy `BILATERAL_WINGSPAN_ASPECT` & `AFT_TAIL_EMPENNAGE`.
  2. Malformed negative aircraft assemblies:
     - Wingless fuselage tube -> fails `BILATERAL_WINGSPAN_ASPECT`,
     - Single-wing broken asymmetric build -> fails `BILATERAL_WINGSPAN_ASPECT`,
     - Tailless two-shelf block stack -> fails `AFT_TAIL_EMPENNAGE`.
  3. Matched-condition CLI vs. Studio `provider_selection_diagnostics` parity (preserving
     `resolve_verified_hf_snapshot()` checks).
  4. Honest `vlm_evaluated=False` & `vqa_advisory_score=None` (zero synthetic `0.92`),
     `CandidateResult.lexicographic_key()` ranking behavior, legacy `v2.0`/`v3.0` payload compatibility,
     and `human_recognition_status == "UNMEASURED"` in CLI/bundle outputs.
"""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from typing import Any, List, Tuple
from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from mixer_architect.cli import app
from mixer_architect.contracts import (
    ArchitectRequest,
    ArchitectResult,
    CandidateResult,
    CatalogLicensePolicy,
    CertificationProfile,
    DatAlignmentStatus,
    FoundationPolicySpec,
    InventoryLedgerReport,
    LocalityPolicy,
    PredicateKind,
    SemanticPredicate,
    TerminalStatus,
    VisualCritiqueScores,
)
from mixer_architect.coordinator import ArchitectJobCoordinator, JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.identity_and_locks import EXPECT_SCENE_ABSENT, SceneRevisionStore
from mixer_architect.router import extract_intent_spec
from mixer_architect.verification.semantic_checks import (
    check_aft_tail_empennage,
    check_bilateral_wingspan_aspect,
    evaluate_post_realization_predicates,
)
from mixer_architect.verification.vqa_critic import evaluate_candidate_with_critic
from mixer_studio_server.app import create_studio_server_app


def _mock_assembly_from_boxes(boxes_ldu: List[Tuple[int, int, int, int, int, int]]) -> Any:
    placed = {}
    for idx, (x0, y0, z0, x1, y1, z1) in enumerate(boxes_ldu):
        b = SimpleNamespace(xmin=x0, ymin=y0, zmin=z0, xmax=x1, ymax=y1, zmax=z1)
        placed[f"p_{idx}"] = SimpleNamespace(part_id="3001", color_id=4, world_boxes=(b,))
    return SimpleNamespace(placed_parts=placed)


def test_x3_distinct_aircraft_archetypes_end_to_end_and_dat_verified(official_ldraw_dir) -> None:
    cases = [
        ("biplane", "biplane_aircraft"),
        ("airplane", "biplane_aircraft"),  # Evidence-gated default until human recognition study runs
        ("commercial airliner", "swept_wing_airliner"),
        ("sailplane glider", "sailplane_glider"),
        ("supersonic fighter jet", "delta_jet_aircraft"),
    ]
    seen_archetype_dims = {}

    for prompt, expected_macro in cases:
        req = ArchitectRequest(
            request_id=f"x3-air-{expected_macro}-{prompt.split()[0]}",
            text_prompt=prompt,
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            scale_preset="CALIBRATED",
        )
        intent = extract_intent_spec(req)
        assert intent.macro_template_id == expected_macro
        pred_kinds = {p.kind for p in intent.hard_predicates}
        assert PredicateKind.BILATERAL_WINGSPAN_ASPECT in pred_kinds
        assert PredicateKind.AFT_TAIL_EMPENNAGE in pred_kinds

        if prompt == "airplane":
            continue
        res = execute_architect_pipeline(JobExecutionContext(req, f"job-{expected_macro}", threading.Event()))
        assert res.terminal_status == TerminalStatus.SUCCEEDED, f"{prompt} failed: {res.stopping_reason}"
        assert res.dat_alignment_status == DatAlignmentStatus.VERIFIED_OFFICIAL_DAT_AND_JOINTS
        assert res.physical_validation_status == "UNKNOWN"
        assert res.human_recognition_status == "UNMEASURED"
        assert res.vlm_evaluated is False
        assert len(res.achieved_predicates) >= 2
        assert len(res.unmet_predicates) == 0
        assert res.achieved_dims_studs_plates is not None
        seen_archetype_dims[expected_macro] = (res.achieved_dims_studs_plates, len(res.mpd_text or ""))

    assert len(seen_archetype_dims) == 4
    unique_envelopes = {dims for dims, _ in seen_archetype_dims.values()}
    assert len(unique_envelopes) >= 3, f"Archetypes collapsed to identical envelopes: {seen_archetype_dims}"


def test_x3_aircraft_predicates_reject_malformed_negatives() -> None:
    aircraft_preds = (
        SemanticPredicate(
            predicate_id="P1",
            kind=PredicateKind.BILATERAL_WINGSPAN_ASPECT,
            is_hard=True,
            prompt_span="airplane",
            expected_int=1,
        ),
        SemanticPredicate(
            predicate_id="P2",
            kind=PredicateKind.AFT_TAIL_EMPENNAGE,
            is_hard=True,
            prompt_span="airplane",
            expected_int=1,
        ),
    )

    # 1. Negative A: Wingless fuselage tube (4x14 studs along Y, vertical tailfin at rear, zero lateral wings)
    wingless_tube = _mock_assembly_from_boxes(
        [
            (100, 0, 0, 180, 280, 72),      # 4x14 fuselage spine
            (80, 220, 48, 200, 280, 64),    # 6-stud aft stabilizer only (+1 stud per side < 3 studs!)
            (120, 200, 72, 160, 280, 120),  # aft vertical fin
        ]
    )
    ok_w1, msg_w1, _ = check_bilateral_wingspan_aspect(wingless_tube)
    assert not ok_w1, f"Wingless fuselage tube must fail wingspan check: {msg_w1}"
    res_1, frac_1 = evaluate_post_realization_predicates(wingless_tube, aircraft_preds)
    assert frac_1 < 1.0 and any(not r.passed for r in res_1)

    # 2. Negative B: Single-wing broken asymmetric build (left wing extends 5 studs, right wing missing!)
    single_wing_broken = _mock_assembly_from_boxes(
        [
            (100, 0, 0, 180, 280, 72),      # 4x14 fuselage spine
            (0, 60, 24, 100, 140, 48),      # Left wing ONLY (-X side, 5 studs)
            (80, 220, 48, 200, 280, 64),    # Aft tailplane
            (120, 200, 72, 160, 280, 120),  # Aft tailfin
        ]
    )
    ok_w2, msg_w2, _ = check_bilateral_wingspan_aspect(single_wing_broken)
    assert not ok_w2, f"Single-wing asymmetric build must fail bilateral symmetry: {msg_w2}"
    res_2, frac_2 = evaluate_post_realization_predicates(single_wing_broken, aircraft_preds)
    assert frac_2 < 1.0 and not res_2[0].passed

    # 3. Negative C: Tailless two-shelf block stack (bilateral lower & upper wings, flat rear spine with NO tailfin/empennage)
    tailless_two_shelf = _mock_assembly_from_boxes(
        [
            (100, 0, 0, 180, 280, 72),      # 4x14 flat fuselage block (z=72 all the way to y=280)
            (0, 60, 24, 280, 140, 48),      # Lower bilateral wing shelf (14 studs wide)
            (0, 60, 96, 280, 140, 120),     # Upper bilateral wing shelf (14 studs wide)
        ]
    )
    ok_w3, _ = check_bilateral_wingspan_aspect(tailless_two_shelf)[:2]
    ok_t3, msg_t3, _ = check_aft_tail_empennage(tailless_two_shelf)
    assert ok_w3 is True  # Wingspan alone passes, proving AFT_TAIL_EMPENNAGE is strictly necessary!
    assert not ok_t3, f"Tailless two-shelf stack must fail aft empennage check: {msg_t3}"
    res_3, frac_3 = evaluate_post_realization_predicates(tailless_two_shelf, aircraft_preds)
    assert frac_3 == 0.5 and res_3[0].passed and not res_3[1].passed


def test_x3_matched_condition_cli_vs_studio_provider_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    req = ArchitectRequest(
        request_id="x3-matched-prov",
        text_prompt="gable cottage",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
        locality_policy=LocalityPolicy.LOCAL_ONLY,
        scale_preset="MINI",
    )

    # 1. Direct CLI pipeline execution
    cli_res = execute_architect_pipeline(JobExecutionContext(req, "job-cli-parity", threading.Event()))

    # 2. Coordinator (Studio server) execution under identical environment & cache state
    rev_store = SceneRevisionStore()
    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "coord_jobs",
        revision_store=rev_store,
        pipeline_fn=execute_architect_pipeline,
        supervise_in_subprocess=False,
    )
    studio_app = create_studio_server_app(coordinator=coord)
    with TestClient(studio_app) as client:
        sub = client.post(
            "/api/architect/jobs",
            json={
                "request_id": "x3-matched-prov-studio",
                "scene_id": "scene-parity",
                "base_scene_revision": EXPECT_SCENE_ABSENT,
                "text_prompt": "gable cottage",
                "foundation_policy": "CLUTCHED_BASEPLATE",
                "catalog_license_policy": "ATTRIBUTION_ONLY_CATALOG",
                "locality_policy": "LOCAL_ONLY",
                "scale_preset": "MINI",
            },
        )
        assert sub.status_code == 200
        job_id = sub.json()["job_id"]
        studio_res_dict = None
        for _ in range(300):
            time.sleep(0.1)
            st = client.get(f"/api/architect/jobs/{job_id}").json()
            if st["state"] == "TERMINAL":
                studio_res_dict = st["result"]
                break
        assert studio_res_dict is not None

    assert cli_res.terminal_status == TerminalStatus.SUCCEEDED
    assert studio_res_dict["terminal_status"] == "SUCCEEDED"
    assert cli_res.provider_selection_diagnostics == studio_res_dict["provider_selection_diagnostics"]
    diag = cli_res.provider_selection_diagnostics
    assert diag["requested_locality"] == "LOCAL_ONLY"
    assert diag["mlx_metal_usable"] is False
    assert diag["selected_provider"] == "deterministic_macro_dsl"
    assert diag["fallback_reason"] == "mlx_metal_unavailable_or_disabled"


def test_x3_vlm_evaluated_false_lexicographic_key_legacy_compat_and_cli_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, official_ldraw_dir
) -> None:
    monkeypatch.setenv("MIXER_DISABLE_MLX", "1")
    from mixer_architect.runtime.provider_registry import ProviderRegistry

    open_led = InventoryLedgerReport(
        mode="OPEN_CATALOG",
        is_total_stock=True,
        supplied={},
        usable_under_policy={},
        reserved={},
        used={"3001:4": 10},
        remaining={},
    )
    c_no_vlm = CandidateResult(
        plan_id="H1",
        candidate_hash="abc123",
        cert_profile=CertificationProfile.CERT_CORE_STATIC_BUILD,
        cert_profile_passed=True,
        mandatory_cert_statuses={"static_equilibrium": "PASS"},
        inventory_ledger=open_led,
        hard_predicate_pass_fraction=1.0,
        visual_scores=VisualCritiqueScores(
            exterior_crust_iou=0.70,
            silhouette_iou_2d=0.80,
            vlm_evaluated=False,
            vqa_advisory_score=None,
        ),
        useful_volume_ldu3=10000,
        num_parts_placed=40,
        safety_margin=0.25,
    )

    # 1. Non-VLM critic evaluation never fabricates 0.92
    req_pol = ArchitectRequest(request_id="x3-pol", text_prompt="biplane", locality_policy=LocalityPolicy.OFFLINE)
    crit_eval = evaluate_candidate_with_critic(
        request=req_pol,
        intent=extract_intent_spec(req_pol),
        cand=c_no_vlm,
        reg=ProviderRegistry(),
        use_local_mlx_vqa=False,
    )
    assert crit_eval.updated_candidate.visual_scores.vlm_evaluated is False
    assert crit_eval.updated_candidate.visual_scores.vqa_advisory_score is None
    assert crit_eval.vlm_calls_used == 0

    # 2. CandidateResult.lexicographic_key() handles vlm_evaluated=False cleanly without 0.92 bias
    key_no_vlm = crit_eval.updated_candidate.lexicographic_key()
    assert key_no_vlm[2] == 1
    # Expected geom_score = 0.55*0.70 + 0.25*0.80 - 0.0 = 0.585 (NOT 0.55*0.70 + 0.25*0.92 = 0.615!)
    assert key_no_vlm[3] == pytest.approx(0.585, abs=1e-5)

    c_with_vlm = c_no_vlm.model_copy(
        update={
            "visual_scores": VisualCritiqueScores(
                exterior_crust_iou=0.70,
                silhouette_iou_2d=0.80,
                vlm_evaluated=True,
                vqa_advisory_score=0.96,
            )
        }
    )
    assert c_with_vlm.lexicographic_key()[2] == 1
    assert c_with_vlm.lexicographic_key()[3] == pytest.approx(0.55 * 0.70 + 0.25 * 0.96, abs=1e-5)

    # 3. Legacy early v3.0 payload deserialization (missing vlm_evaluated & human_recognition_status)
    from mixer_architect.contracts import VerifiedConstraintContext

    v_ctx = VerifiedConstraintContext.from_request(req_pol)
    legacy_res = ArchitectResult.model_validate(
        {
            "request_id": "legacy-req-01",
            "job_id": "legacy-job-01",
            "terminal_status": "SUCCEEDED",
            "stopping_reason": "LEGACY_OK",
            "cert_profile": "CERT_CORE_STATIC_BUILD",
            "constraint_context": v_ctx.canonical_dict(),
            "constraint_context_sha256": v_ctx.sha256(),
        }
    )
    assert legacy_res.vlm_evaluated is False
    assert legacy_res.human_recognition_status == "UNMEASURED"

    # 4. CLI build JSON reports honest fields
    out_mpd = tmp_path / "airliner_cli.mpd"
    runner = CliRunner()
    res_cli = runner.invoke(
        app,
        [
            "build",
            "--prompt",
            "airliner",
            "--foundation",
            "TABLE_FRICTION_ONLY",
            "--catalog-policy",
            "ATTRIBUTION_ONLY_CATALOG",
            "--offline",
            "--output",
            str(out_mpd),
        ],
    )
    assert res_cli.exit_code == 0, res_cli.output
    payload = json.loads(res_cli.stdout)
    assert payload["terminal_status"] == "SUCCEEDED"
    assert payload["dat_alignment_status"] == "VERIFIED_OFFICIAL_DAT_AND_JOINTS"
    assert payload["physical_validation_status"] == "UNKNOWN"
    assert payload["vlm_evaluated"] is False
    assert payload["human_recognition_status"] == "UNMEASURED"
    assert payload["provider_selection_diagnostics"]["selected_provider"] == "deterministic_macro_dsl"
