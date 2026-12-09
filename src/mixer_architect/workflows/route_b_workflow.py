"""Route B Conditioned 3D Mesh & Single-Image 2.5D Relief Workflow (`V1.4`)."""

from __future__ import annotations

from typing import Dict

from mixer_architect.contracts import ArchitectResult, IntentSpec, TerminalStatus
from mixer_architect.coordinator import JobExecutionContext
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.runtime.provider_registry import ProviderRegistry


def execute_route_b_workflow(
    ctx: JobExecutionContext,
    intent: IntentSpec,
    ledger: SceneInventoryLedger,
    adapter: KernelCapabilityAdapter,
    reg: ProviderRegistry,
    timings: Dict[str, float],
) -> ArchitectResult:
    req = ctx.request
    try:
        from mixer_architect.perception.field_adapters import execute_route_b_orchestration

        return execute_route_b_orchestration(
            ctx=ctx,
            intent=intent,
            ledger=ledger,
            adapter=adapter,
            reg=reg,
            timings=timings,
        )
    except ImportError:
        return ArchitectResult(
            request_id=req.request_id,
            job_id=ctx.job_id,
            terminal_status=TerminalStatus.UNSUPPORTED_CAPABILITY,
            stopping_reason="Route B perception & conditioning module (`Stage F`) is not installed.",
            cert_profile=req.required_cert_profile,
            stage_timings_ms=timings,
        )
