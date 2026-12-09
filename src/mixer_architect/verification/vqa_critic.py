"""
Bounded Hybrid Verification Critic: Deterministic Geometry/Air-BFS + Advisory Multi-View VLM VQA,
Root-Cause Failure Router, Cycle-Hash Detector & Monotonic Best-So-Far Tracker (`verification/vqa_critic.py`).

Implements `FR-6` & `mixer_architect-implementation-plan.md` (Stage E):
  - Deterministic checks (`semantic_checks.py`) are authoritative on counts, passability, roof closure,
    and height; VLM VQA (`Qwen3-VL-8B-Instruct-4bit` over Mode 1 4-view renders) is strictly advisory
    and NEVER overrides a failed deterministic predicate or mechanical certificate!
  - Supports `deterministic_checks_enabled=False` mode exclusively for controlled Ablation 3
    (`deterministic + VQA` vs. `VQA-only` under matched compute budgets).
  - Detects candidate-hash cycles (`CandidateCycleDetector`) and retains the lexicographically best
    certified candidate (`MonotonicBestCandidateTracker`) across `max_refinement_iterations = 3`.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
from typing import List, Optional, Set, Tuple
from PIL import Image

from mixer_architect.contracts import (
    ArchitectRequest,
    CandidateResult,
    FailureRootCause,
    IntentSpec,
    LocalityPolicy,
    MeasurementAvailability,
    PredicateCheckResult,
    VlmCritiqueStatus,
)
from mixer_architect.runtime.provider_registry import ProviderRegistry, is_mlx_metal_usable
from mixer_architect.verification.dual_renderer import render_presentation_4view


@dataclass(frozen=True, slots=True)
class CriticEvaluation:
    updated_candidate: CandidateResult
    should_refine: bool
    root_cause: Optional[FailureRootCause]
    failed_predicate_ids: Tuple[str, ...]
    vlm_calls_used: int


class CandidateCycleDetector:
    """Tracks visited AST and candidate hashes to halt oscillating refinement loops immediately."""

    def __init__(self) -> None:
        self._seen: Set[str] = set()

    def mark_and_check_is_cycle(self, key: str) -> bool:
        if key in self._seen:
            return True
        self._seen.add(key)
        return False


class MonotonicBestCandidateTracker:
    """Retains the strictly highest-ranked `CandidateResult` under `CandidateResult.lexicographic_key()`."""

    def __init__(self) -> None:
        self.best: Optional[CandidateResult] = None
        self.history: List[CandidateResult] = []

    def observe(self, cand: CandidateResult) -> CandidateResult:
        self.history.append(cand)
        if self.best is None or cand.lexicographic_key() > self.best.lexicographic_key():
            self.best = cand
        return self.best


def evaluate_candidate_with_critic(
    request: ArchitectRequest,
    intent: IntentSpec,
    cand: CandidateResult,
    reg: ProviderRegistry,
    use_local_mlx_vqa: bool = False,
    deterministic_checks_enabled: bool = True,
) -> CriticEvaluation:
    """
    Combine deterministic predicate outcomes on `cand` with optional Mode 1 4-view VQA critique,
    classify `FailureRootCause`, and decide whether another refinement iteration is warranted.
    """
    vlm_calls = 0
    vlm_evaluated = False
    vlm_status = cand.visual_scores.vlm_status
    vlm_failure_reason = cand.visual_scores.vlm_failure_reason
    vqa_score: Optional[float] = cand.visual_scores.vqa_advisory_score if cand.visual_scores.vlm_evaluated else None
    vqa_hint: Optional[str] = cand.visual_scores.vqa_patch_hint

    if not cand.cert_profile_passed or cand.mpd_text is None:
        rc = cand.failure_root_cause or FailureRootCause.MECHANICS
        return CriticEvaluation(
            updated_candidate=cand,
            should_refine=True,
            root_cause=rc,
            failed_predicate_ids=(),
            vlm_calls_used=0,
        )

    # Render Mode 1 4-view shaded + edge preview directly from delivered MPD (or certificate fallback) for VQA
    from mixer_architect.scene_reconstructor import reconstruct_assembly_from_certificate_strict
    from topo_brick.interface.port_manifold import AssemblyState

    asm_v = (
        reconstruct_assembly_from_certificate_strict(cand.certificate_json)
        if cand.certificate_json is not None
        else AssemblyState()
    )

    if use_local_mlx_vqa and request.locality_policy != LocalityPolicy.OFFLINE:
        try:
            snap_q = reg.resolve_verified_hf_snapshot(
                "qwen3_vl_8b_mlx",
                request.model_license_policy,
                request.locality_policy,
                repo_id="mlx-community/Qwen3-VL-8B-Instruct-4bit",
            )
            prov_q = reg.providers.get("qwen3_vl_8b_mlx")
        except Exception as exc_res:
            snap_q = None
            prov_q = None
            vlm_status = VlmCritiqueStatus.UNAVAILABLE
            vlm_failure_reason = f"{type(exc_res).__name__}: {exc_res}"
        if snap_q is not None and asm_v.num_parts > 0 and is_mlx_metal_usable():
            try:
                from mixer_architect.dsl.llm_synthesizer import get_cached_mlx_vlm
                from mlx_vlm import generate
                from mlx_vlm.prompt_utils import apply_chat_template

                panel_img: Image.Image = render_presentation_4view(cand.mpd_text or asm_v, panel_size=192)
                model, proc, _ = get_cached_mlx_vlm(
                    "mlx-community/Qwen3-VL-8B-Instruct-4bit",
                    required_revision=prov_q.primary_pinned_revision if prov_q else None,
                    expected_config_sha256=prov_q.primary_config_sha256 if prov_q else None,
                )
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf_img:
                    panel_img.save(tf_img.name)
                    tmp_p = Path(tf_img.name)
                try:
                    q_txt = (
                        f'Inspect this brick build for "{request.text_prompt or intent.subject_category}". '
                        'Reply ONLY JSON: {"visual_score": 0.9, "hint": "ok"}'
                    )
                    chat_p = apply_chat_template(proc, model.config, q_txt, num_images=1)
                    out = generate(model, proc, chat_p, image=[str(tmp_p)], max_tokens=48, temp=0.0, verbose=False)
                    raw_s = out.text if hasattr(out, "text") else str(out)
                    vlm_calls += 1
                    start = raw_s.find("{")
                    end = raw_s.rfind("}")
                    parsed_ok = False
                    if start >= 0 and end > start:
                        try:
                            obj = json.loads(raw_s[start : end + 1])
                        except Exception:
                            obj = None
                        raw_vs = obj.get("visual_score") if isinstance(obj, dict) else None
                        if isinstance(raw_vs, (int, float)) and not isinstance(raw_vs, bool):
                            vqa_score = max(0.0, min(1.0, float(raw_vs)))
                            vqa_hint = str(obj.get("hint", "")) or None
                            vlm_evaluated = True
                            vlm_status = VlmCritiqueStatus.MEASURED
                            vlm_failure_reason = None
                            parsed_ok = True
                    if not parsed_ok:
                        vlm_evaluated = False
                        vqa_score = None
                        vlm_status = VlmCritiqueStatus.MALFORMED_RESPONSE
                        vlm_failure_reason = "Malformed or missing numeric visual_score in VLM response."
                finally:
                    tmp_p.unlink(missing_ok=True)
            except Exception as exc_vlm:
                vlm_evaluated = False
                vqa_score = None
                vlm_status = VlmCritiqueStatus.UNAVAILABLE
                vlm_failure_reason = f"{type(exc_vlm).__name__}: {exc_vlm}"

    if deterministic_checks_enabled:
        eff_preds = cand.predicate_results
        hard_frac = cand.hard_predicate_pass_fraction
    else:
        # Ablation 3 (`VQA-only` control): uses VLM score when evaluated, else measured 2D silhouette IoU (never float(None))
        fallback_sil = (
            float(cand.visual_scores.silhouette_iou_2d)
            if (
                cand.visual_scores.target_reprojection_status == MeasurementAvailability.MEASURED
                and cand.visual_scores.silhouette_iou_2d is not None
            )
            else None
        )
        ablation_sc = vqa_score if (vlm_evaluated and vqa_score is not None) else fallback_sil
        if ablation_sc is None:
            adv_preds = tuple(
                PredicateCheckResult(
                    predicate_id=p.predicate_id,
                    is_hard=p.is_hard,
                    passed=False,
                    verifier_source="ADVISORY_VLM_VQA",
                    measured_value=None,
                    reason="UNAVAILABLE: neither VLM score nor measured 2D silhouette IoU is available",
                )
                for p in intent.hard_predicates
            )
        else:
            adv_preds = tuple(
                PredicateCheckResult(
                    predicate_id=p.predicate_id,
                    is_hard=p.is_hard,
                    passed=(ablation_sc >= 0.70),
                    verifier_source="ADVISORY_VLM_VQA",
                    measured_value=round(ablation_sc, 4),
                    reason="Advisory VQA-only ablation proxy",
                )
                for p in intent.hard_predicates
            )
        eff_preds = adv_preds
        hard_frac = (
            sum(1.0 for r in adv_preds if r.passed) / float(len(adv_preds))
            if adv_preds
            else None
        )

    failed_ids = tuple(r.predicate_id for r in eff_preds if r.is_hard and not r.passed)
    new_vis = cand.visual_scores.model_copy(
        update={
            "vlm_status": vlm_status,
            "vlm_evaluated": vlm_evaluated,
            "vlm_failure_reason": vlm_failure_reason,
            "vqa_advisory_score": round(vqa_score, 4) if vqa_score is not None else None,
            "vqa_patch_hint": vqa_hint,
        }
    )
    rc_out: Optional[FailureRootCause] = None
    should_ref = False
    if failed_ids:
        rc_out = FailureRootCause.SEMANTICS
        should_ref = True
    elif vlm_evaluated and vqa_score is not None and vqa_score < 0.65:
        rc_out = FailureRootCause.AESTHETICS
        should_ref = True

    updated = cand.model_copy(
        update={
            "predicate_results": eff_preds,
            "hard_predicate_pass_fraction": round(hard_frac, 4) if hard_frac is not None else None,
            "predicates_evaluated_count": len(eff_preds),
            "predicate_applicability": "EVALUATED" if eff_preds else "NOT_APPLICABLE",
            "visual_scores": new_vis,
            "failure_root_cause": rc_out,
        }
    )
    return CriticEvaluation(
        updated_candidate=updated,
        should_refine=should_ref,
        root_cause=rc_out,
        failed_predicate_ids=failed_ids,
        vlm_calls_used=vlm_calls,
    )
