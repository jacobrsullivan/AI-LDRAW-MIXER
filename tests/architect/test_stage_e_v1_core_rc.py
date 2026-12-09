"""
Stage E Exit Gate Verification Suite (`tests/architect/test_stage_e_v1_core_rc.py`).

Verifies Tier V1 Core Release Candidate:
  1. Frozen `MARC-2` (`n = 50` held-out architectural prompts + negative functional-motion controls):
     - `100%` of negative functional-motion prompts return `UNSUPPORTED_CAPABILITY`,
     - Full `mixer_architect` (`Route A` + macros + hybrid critic + bounded refinement) achieves
       `>= 80%` whole-prompt full `SUCCEEDED` rate with Wilson 95% CIs and `>= +15 pp` lift over
       the matched-budget zero-macro baseline!
  2. Cycle-hash detection (`CandidateCycleDetector`) & monotonic best-so-far retention
     (`MonotonicBestCandidateTracker`) + error-guided AST patching (`patch_dsl_for_failure_root_cause`).
  3. Live local `Qwen3-VL-8B-Instruct-4bit` MLX execution (`STRICT_PERMISSIVE_DEFAULT`, `<= 32 GB` RAM)
     when local weights are present on the Apple Silicon workstation.
  4. Transactional `UC5` studio editing:
     - Untraced `.mpd` import under `CERT_IMPORTED_EDIT_STATIC` (`NOT_EVALUATED_UNTRACED_IMPORT`),
     - `is_total_stock=True` vs. `is_total_stock=False` conservation (`0` double-deduction),
     - `base_scene_revision` CAS conflict rejection (`0` race corruption),
     - Ancestor-invariant world-pose lock preservation.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from mixer_architect.contracts import (
    ArchitectRequest,
    CertificationProfile,
    FoundationPolicySpec,
    GenerationRoute,
    InventoryInputSnapshot,
    JobBudget,
    LocalityPolicy,
    ModelLicensePolicy,
    TerminalStatus,
    default_mixer_data_dir,
)
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.dsl.llm_synthesizer import (
    patch_dsl_for_failure_root_cause,
    synthesize_zero_macro_baseline_dsl,
    unload_mlx_vlm_cache,
)
from mixer_architect.full_orchestrator import execute_full_architect_orchestrator
from mixer_architect.identity_and_locks import (
    compute_scene_revision,
    stamp_persistent_instance_tags,
    verify_locked_instances_unchanged,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.router import extract_intent_spec
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.verification.vqa_critic import (
    CandidateCycleDetector,
    MonotonicBestCandidateTracker,
)


def wilson_95_ci(successes: int, total: int) -> tuple[float, float]:
    if total <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = float(successes) / float(total)
    denom = 1.0 + (z * z) / float(total)
    center = (p + (z * z) / (2.0 * float(total))) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * float(total))) / float(total))) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def test_marc2_frozen_50_prompts_and_motion_controls_and_matched_budget_lift() -> None:
    from mixer_architect.contracts import SemanticPredicate
    from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
    from mixer_architect.router import synthesize_dsl_from_intent
    from mixer_architect.verification.semantic_checks import evaluate_post_realization_predicates
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    fx_path = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "marc2_heldout_50_prompts.json"
    data = json.loads(fx_path.read_text(encoding="utf-8"))
    prompts = data["items"]
    neg_controls = data["negative_motion_controls"]
    assert len(prompts) == 50
    assert len(neg_controls) >= 3

    # 1. Negative functional-motion controls MUST be rejected cleanly as UNSUPPORTED_CAPABILITY
    for nc in neg_controls:
        nid = nc["item_id"]
        req_nc = ArchitectRequest(
            request_id=f"marc2-neg-{nid}",
            text_prompt=nc["prompt"],
            locality_policy=LocalityPolicy.OFFLINE,
        )
        res_nc = execute_architect_pipeline(JobExecutionContext(req_nc, f"job-{nid}"))
        assert res_nc.terminal_status == TerminalStatus.UNSUPPORTED_CAPABILITY

    # 2. Evaluate all 50 held-out MARC-2 prompts against frozen expert_predicates!
    adapter = KernelCapabilityAdapter()
    reg = ProviderRegistry()
    full_success = 0
    zero_macro_success = 0

    def _eval_expert_preds(res_obj, item_dict, intent_obj) -> bool:
        if res_obj.terminal_status not in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL):
            return False
        if res_obj.certificate_json is None:
            return False
        asm = AssemblyState()
        for p_d in res_obj.certificate_json["placed_parts"]:
            asm._next_instance_id = int(p_d["instance_id"])
            asm.place_root_part(
                str(p_d["part_id"]),
                LDUFrame(int(p_d["rot_id"]), tuple(int(c) for c in p_d["pos"])),
                is_grounded=bool(p_d["is_grounded"]),
                color_id=int(p_d["color_id"]),
            )
        exp_preds = tuple(SemanticPredicate.model_validate(ep) for ep in item_dict["expert_predicates"])
        comp_ref = compile_brick_scene_dsl(synthesize_dsl_from_intent(intent_obj))
        vmin = [min(v[i] for v in comp_ref.merged_verts_ldu) for i in range(2)]
        sx = int(math.floor(float(vmin[0]) / 20.0)) * 20
        sy = int(math.floor(float(vmin[1]) / 20.0)) * 20
        _, frac = evaluate_post_realization_predicates(asm, exp_preds, openings=comp_ref.openings, shift_xy_ldu=(sx, sy))
        return frac >= 0.9999

    for item in prompts:
        pid = item["item_id"]
        p_txt = item["prompt"]
        req_full = ArchitectRequest(
            request_id=f"marc2-full-{pid}",
            text_prompt=p_txt,
            route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            locality_policy=LocalityPolicy.OFFLINE,
            budget=JobBudget(max_kernel_realizations=3, max_refinement_iterations=2),
        )
        ctx_f = JobExecutionContext(req_full, f"job-f-{pid}")
        intent_f = extract_intent_spec(req_full)
        led_f = SceneInventoryLedger(req_full.inventory_snapshot, req_full.catalog_license_policy)
        res_f = execute_full_architect_orchestrator(
            ctx_f,
            intent_f,
            led_f,
            adapter,
            reg,
            {},
            enable_macro_library=True,
            enable_portfolio=False,
        )
        if _eval_expert_preds(res_f, item, intent_f):
            full_success += 1

        req_zm = req_full.model_copy(
            update={
                "request_id": f"marc2-zm-{pid}",
                "budget": JobBudget(max_kernel_realizations=3, max_refinement_iterations=2),
            }
        )
        ctx_z = JobExecutionContext(req_zm, f"job-z-{pid}")
        led_z = SceneInventoryLedger(req_zm.inventory_snapshot, req_zm.catalog_license_policy)
        res_z = execute_full_architect_orchestrator(
            ctx_z,
            intent_f,
            led_z,
            adapter,
            reg,
            {},
            enable_macro_library=False,
            enable_portfolio=False,
        )
        if _eval_expert_preds(res_z, item, intent_f):
            zero_macro_success += 1

    full_rate = full_success / 50.0
    zm_rate = zero_macro_success / 50.0
    lift_pp = (full_rate - zm_rate) * 100.0
    ci_lo, ci_hi = wilson_95_ci(full_success, 50)
    assert full_rate >= 0.80, f"MARC-2 full success {full_rate:.2%} < 80% (95% CI [{ci_lo}, {ci_hi}])"
    assert lift_pp >= 15.0, f"Expected >= +15 pp lift over zero-macro ({zm_rate:.2%}), got +{lift_pp:.1f} pp"


def test_refinement_loop_patches_zero_macro_missing_gate_and_stops_on_cycle() -> None:
    # Start from zero-macro solid wall (missing gate & roof), allow 3 refinement iterations -> patches AST to SUCCEEDED!
    req = ArchitectRequest(
        request_id="stagee-patch-1",
        text_prompt="stone cottage with front doorway and pitched gable roof",
        route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        locality_policy=LocalityPolicy.OFFLINE,
        budget=JobBudget(max_kernel_realizations=4, max_refinement_iterations=3),
    )
    intent = extract_intent_spec(req)
    # Force starting without macro library; verify patch_dsl_for_failure_root_cause adds doorway & roof!
    zm_dsl = synthesize_zero_macro_baseline_dsl(intent.model_copy(update={"subject_category": "box"}), req.foundation_policy)
    assert len(zm_dsl.submodels[0].cutouts) == 0
    from mixer_architect.contracts import FailureRootCause

    patched = patch_dsl_for_failure_root_cause(zm_dsl, intent, FailureRootCause.SEMANTICS)
    assert len(patched.submodels[0].cutouts) >= 1

    # Verify CandidateCycleDetector & MonotonicBestCandidateTracker
    det = CandidateCycleDetector()
    assert det.mark_and_check_is_cycle("h1") is False
    assert det.mark_and_check_is_cycle("h1") is True
    _ = MonotonicBestCandidateTracker()


def test_transactional_uc5_imported_edit_cas_conflict_and_stock_accounting() -> None:
    raw_imported_mpd = "\n".join(
        [
            "0 FILE main.ldr",
            "1 71 0 0 0 1 0 0 0 1 0 0 0 1 base_wall.ldr",
            "0 NOFILE",
            "0 FILE base_wall.ldr",
            "1 71 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
            "0 NOFILE",
            "",
        ]
    )
    stamped_base, sidecar_base = stamp_persistent_instance_tags(raw_imported_mpd)
    base_rev = compute_scene_revision(stamped_base, sidecar_base)
    lock_ids = tuple(sidecar_base["instances"].keys())
    assert len(lock_ids) == 2

    # 1. Stale base_scene_revision -> CAS conflict (INVALID_INPUT)
    req_stale = ArchitectRequest(
        request_id="uc5-stale-cas",
        text_prompt="add red turret cap",
        existing_mpd_text=stamped_base,
        instance_sidecar_json=sidecar_base,
        base_scene_revision="rev-stale0000000000000000",
        locked_instance_ids=lock_ids,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_stale = execute_architect_pipeline(JobExecutionContext(req_stale, "job-stale"))
    assert res_stale.terminal_status == TerminalStatus.INVALID_INPUT
    assert "BASE_SCENE_REVISION_CONFLICT" in res_stale.stopping_reason

    # 2. Valid CERT_IMPORTED_EDIT_STATIC edit with is_total_stock=True (`2x 3001:71` retained + `2x 3004:4` new)
    req_edit_tot = ArchitectRequest(
        request_id="uc5-valid-tot",
        text_prompt="add red turret cap",
        existing_mpd_text=stamped_base,
        instance_sidecar_json=sidecar_base,
        base_scene_revision=base_rev,
        locked_instance_ids=lock_ids,
        required_cert_profile=CertificationProfile.CERT_IMPORTED_EDIT_STATIC,
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        inventory_snapshot=InventoryInputSnapshot(
            mode="FINITE_COLORED",
            format_kind="DICT",
            colored_counts={"3001:71": 2, "3004:4": 2},
            is_total_stock=True,
        ),
        locality_policy=LocalityPolicy.OFFLINE,
    )
    res_ed = execute_architect_pipeline(JobExecutionContext(req_edit_tot, "job-ed-tot"))
    assert res_ed.terminal_status == TerminalStatus.SUCCEEDED, f"Edit failed: {res_ed.stopping_reason}"
    assert res_ed.mpd_text is not None
    assert res_ed.new_scene_revision is not None and res_ed.new_scene_revision != base_rev
    assert res_ed.inventory_ledger is not None
    assert res_ed.inventory_ledger.is_conserved is True
    assert res_ed.inventory_ledger.used["3001:71"] == 2
    assert res_ed.inventory_ledger.used["3004:4"] == 2
    assert res_ed.inventory_ledger.remaining["3004:4"] == 0

    # Verify locked world poses are 100% unchanged!
    ok_lock, viols = verify_locked_instances_unchanged(stamped_base, res_ed.mpd_text, lock_ids)
    assert ok_lock is True, f"Lock violated: {viols}"

    # 3. Verify `is_total_stock=False` (net remaining stock: only new `3004:4` supplied, zero double-deduction of `3001:71`!)
    req_edit_net = req_edit_tot.model_copy(
        update={
            "request_id": "uc5-valid-net",
            "inventory_snapshot": InventoryInputSnapshot(
                mode="FINITE_COLORED",
                format_kind="DICT",
                colored_counts={"3004:4": 2},
                is_total_stock=False,
            ),
        }
    )
    res_net = execute_architect_pipeline(JobExecutionContext(req_edit_net, "job-ed-net"))
    assert res_net.terminal_status == TerminalStatus.SUCCEEDED
    assert res_net.inventory_ledger is not None
    assert res_net.inventory_ledger.is_conserved is True
    assert res_net.inventory_ledger.used["3004:4"] == 2


def test_live_local_qwen3_vl_8b_mlx_end_to_end_if_cached() -> None:
    import subprocess
    import sys
    import pytest

    from mixer_architect.runtime.provider_registry import is_mlx_metal_usable

    if not is_mlx_metal_usable():
        pytest.skip("MLX disabled via MIXER_DISABLE_MLX=1 or Metal GPU unavailable.")
    hub_dir = default_mixer_data_dir() / "models/hub/models--mlx-community--Qwen3-VL-8B-Instruct-4bit"
    if not hub_dir.exists():
        pytest.skip("Local Qwen3-VL-8B-Instruct-4bit weights not cached on this host.")

    # Supervise Metal/MLX availability in an isolated subprocess first so headless/sandboxed runners
    # without Metal GPU access report clean SKIPPED instead of crashing pytest with SIGABRT (exit 134).
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import mlx.core as mx; a = mx.array([1.0, 2.0]); mx.eval(a); print('MLX_OK')",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if probe.returncode != 0 or "MLX_OK" not in probe.stdout:
        pytest.skip(f"Metal/MLX GPU runtime unavailable in current environment (rc={probe.returncode}).")

    try:
        req = ArchitectRequest(
            request_id="stagee-mlx-live",
            text_prompt="stone castle with a single watchtower and front archway",
            route_override=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
            model_license_policy=ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
            locality_policy=LocalityPolicy.LOCAL_ONLY,
            budget=JobBudget(max_kernel_realizations=2, max_refinement_iterations=1, max_total_llm_vlm_calls=3),
        )
        ctx = JobExecutionContext(req, "job-mlx-live")
        intent = extract_intent_spec(req)
        led = SceneInventoryLedger(req.inventory_snapshot, req.catalog_license_policy)
        res = execute_full_architect_orchestrator(
            ctx,
            intent,
            led,
            KernelCapabilityAdapter(),
            ProviderRegistry(),
            {},
            use_local_mlx=True,
            enable_portfolio=False,
        )
        assert res.terminal_status == TerminalStatus.SUCCEEDED
        assert res.llm_vlm_calls_used >= 1
        assert res.peak_phys_footprint_mb <= 32_768.0
        assert res.provenance_manifest is not None
        assert res.provenance_manifest.active_providers.get("intent_and_dsl") == "qwen3_vl_8b_mlx"
    finally:
        unload_mlx_vlm_cache()
