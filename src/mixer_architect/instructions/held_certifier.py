"""
Kernel check for one held assembly while a build order is being chosen.

The builder holds the first part; everything else must hang from it through real connections at every step.
When that is too strict for a wide model, the bottom course may also rest on the table. Both are weaker
promises than the model's own certificate, which covers the finished model standing free.
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence

from mixer_architect.instructions.build_model import BuildModel
from mixer_architect.instructions.contracts import Support
from mixer_architect.instructions.sequencer import AttachGroup, BuildOp, PlacePart, flatten
from mixer_architect.kernel_adapter import KernelCapabilityAdapter

QUICK_CHECKS = 24  # partial builds tested before the full, slower replay


class HeldAssemblyCertifier:
    def __init__(self, model: BuildModel, adapter: Optional[KernelCapabilityAdapter] = None) -> None:
        self._model = model
        self._adapter = adapter or KernelCapabilityAdapter()
        self._kernel = self._adapter.create_kernel()

    def __call__(self, ops: Sequence[BuildOp], support: Support = Support.HELD) -> bool:
        from topo_brick.interface.ldu_frames import LDUFrame
        from topo_brick.interface.port_manifold import AssemblyState

        order = list(flatten(ops))
        held = order[0]
        carried = {held}
        if support is Support.HELD_ON_TABLE:
            carried |= {i for i in order if self._model.parts[i].on_table}

        state = AssemblyState()
        interval = max(1, len(order) // QUICK_CHECKS)
        since_check = 0
        for op in ops:
            # Only test between operations: a half-attached sub-assembly is not something the builder ever holds.
            for cert_id in flatten([op]):
                part = self._model.parts[cert_id]
                state._next_instance_id = cert_id
                state.place_root_part(
                    part.part_id, part.pose, is_grounded=cert_id in carried, color_id=part.color_id
                )
                since_check += 1
            if since_check < interval and op is not ops[-1]:
                continue
            since_check = 0
            if not self._adapter.evaluate_warm_equilibrium(
                state, foundation_policy="clutched_baseplate", kernel=self._kernel
            ).is_stable:
                return False

        def place(cert_id: int, grounded: bool) -> Any:
            part = self._model.parts[cert_id]
            return self._adapter.build_place_part_step(
                instance_id=cert_id, part_id=part.part_id, pose=part.pose, is_grounded=grounded
            )

        steps: List[Any] = []
        for op in ops:
            if isinstance(op, PlacePart):
                steps.append(place(op.part, op.part in carried))
                continue
            assert isinstance(op, AttachGroup)
            inner = list(flatten(op.ops))
            steps.append(
                self._adapter.build_place_subassembly_step(
                    instance_ids=inner,
                    subtrace=[place(i, i == inner[0]) for i in inner],
                    pose=LDUFrame(0, (0, 0, 0)),
                    is_grounded=bool(carried.intersection(inner)),
                )
            )
        trace = self._adapter.build_execution_trace(
            steps, allow_subassemblies=any(isinstance(op, AttachGroup) for op in ops), trace_source="instructions"
        )
        return self._adapter.certify_trace(state, trace, kernel=self._kernel).passed
