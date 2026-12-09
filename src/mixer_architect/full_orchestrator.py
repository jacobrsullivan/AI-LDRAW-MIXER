"""
Public Orchestration Dispatch Facade (`mixer_architect/full_orchestrator.py`, `V1.4` / §6.4).

Delegates cleanly to single-responsibility workflow modules in `mixer_architect.workflows/`:
  - `imported_edit_workflow`: Transactional `UC5` frontier & submodel-scoped `.mpd` edits
  - `repair_workflow`: Hero-locked structural auto-repair (`REPAIR_STABILIZE`)
  - `route_b_workflow`: Conditioned 3D mesh & single-photo 2.5D sculptural relief
  - `route_a_workflow`: Procedural `BrickSceneDSL`, portfolio search, VQA critique & refinement
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from mixer_architect.contracts import ArchitectResult, GenerationRoute, IntentSpec
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry
from mixer_architect.runtime.scheduler import pin_single_threaded_blas
from mixer_architect.verification.final_artifact_gate import verify_and_seal_final_artifact
from mixer_architect.workflows.common import compute_core_skin_exposure_map
from mixer_architect.workflows.imported_edit_workflow import execute_transactional_uc5_edit
from mixer_architect.workflows.route_a_workflow import execute_route_a_workflow
from mixer_architect.workflows.route_b_workflow import execute_route_b_workflow

__all__ = [
    "compute_core_skin_exposure_map",
    "execute_full_architect_orchestrator",
    "verify_and_seal_final_artifact",
]


def execute_full_architect_orchestrator(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
    *,
    use_local_mlx: bool = False,
    enable_macro_library: bool = True,
    enable_sanity_filter: bool = True,
    enable_portfolio: bool = True,
    deterministic_checks_enabled: bool = True,
    provider_selection_diagnostics: Optional[Dict[str, Any]] = None,
) -> ArchitectResult:
    """Dispatch `UC5` edit, `Route B`, or `Route A` workflow under unified `JobBudget`."""
    pin_single_threaded_blas()
    req = ctx.request

    if req.existing_mpd_text is not None:
        res = execute_transactional_uc5_edit(ctx, intent, ledger, adapter, reg, timings)
        if provider_selection_diagnostics and not res.provider_selection_diagnostics:
            res = res.model_copy(update={"provider_selection_diagnostics": dict(provider_selection_diagnostics)})
        return res

    if intent.selected_route == GenerationRoute.ROUTE_B_CONDITIONED_FIELD:
        res = execute_route_b_workflow(ctx, intent, ledger, adapter, reg, timings)
        if provider_selection_diagnostics and not res.provider_selection_diagnostics:
            res = res.model_copy(update={"provider_selection_diagnostics": dict(provider_selection_diagnostics)})
        return res

    return execute_route_a_workflow(
        ctx,
        intent,
        ledger,
        adapter,
        reg,
        timings,
        use_local_mlx=use_local_mlx,
        enable_macro_library=enable_macro_library,
        enable_sanity_filter=enable_sanity_filter,
        enable_portfolio=enable_portfolio,
        deterministic_checks_enabled=deterministic_checks_enabled,
        provider_selection_diagnostics=provider_selection_diagnostics,
    )
