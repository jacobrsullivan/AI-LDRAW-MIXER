"""
Pre-Realization Sanity Filter (`mixer_architect/dsl/sanity_filter.py`, `< 25 ms` early rejection).

Explicitly positioned per `technical-assessment-mixer_architect-20Nov.md` (§5.3) as an **early
target-geometry rejection screen** (catching floating submodels, severed cutouts, non-grounded
roots, and zero-thickness walls on actual compiled CSG manifolds), NEVER as a substitute for
`topo_brick` mechanical or post-realization semantic verification.
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import List, Tuple
import manifold3d as m3d

from mixer_architect.contracts import HalfStudPolicy, STUD_LDU
from mixer_architect.dsl.csg_compiler import CompiledSceneArtifacts
from mixer_architect.dsl.schema import CrenellationRingOp


@dataclass(frozen=True, slots=True)
class SanityFilterReport:
    passed: bool
    errors: Tuple[str, ...]
    elapsed_ms: float


def run_pre_realization_sanity_filter(compiled: CompiledSceneArtifacts) -> SanityFilterReport:
    t0 = time.perf_counter()
    errors: List[str] = []
    dsl = compiled.dsl
    sub_ast_by_id = {s.instance_id: s for s in dsl.submodels}
    sub_csg_by_id = {c.instance_id: c for c in compiled.submodels}

    min_allowed_xy = 10 if dsl.half_stud_policy == HalfStudPolicy.JUMPER_ENABLED else STUD_LDU

    # 1. Check root submodels touch ground plane z = 0
    referenced_uppers = {iface.upper for iface in dsl.interfaces}
    for cs in compiled.submodels:
        s_ast = sub_ast_by_id[cs.instance_id]
        is_root = (s_ast.anchor_to is None or s_ast.anchor_to.instance_id is None) and (
            cs.instance_id not in referenced_uppers
        )
        if is_root and cs.bounds_world_ldu.zmin > 0:
            errors.append(
                f"Root submodel {cs.instance_id!r} floats above z=0 (zmin={cs.bounds_world_ldu.zmin} LDU)."
            )
        if cs.bounds_world_ldu.zmin < 0:
            errors.append(
                f"Submodel {cs.instance_id!r} penetrates below z=0 ground plane (zmin={cs.bounds_world_ldu.zmin} LDU)."
            )
        if cs.manifold.status() != m3d.Error.NoError:
            errors.append(f"Submodel {cs.instance_id!r} failed manifold3d status: {cs.manifold.status()}.")
        if (cs.bounds_world_ldu.xmax - cs.bounds_world_ldu.xmin) < min_allowed_xy or (
            cs.bounds_world_ldu.ymax - cs.bounds_world_ldu.ymin
        ) < min_allowed_xy:
            errors.append(
                f"Submodel {cs.instance_id!r} XY span thinner than minimum allowed ({min_allowed_xy} LDU)."
            )

        # 2. Cutout severing check: if a submodel has no discrete CrenellationRingOp, cutouts must not
        # split it into disconnected floating islands!
        has_merlons = any(isinstance(p, CrenellationRingOp) for p in s_ast.primitives)
        if not has_merlons and cs.num_components > 1:
            # Check if every component reaches the submodel's base zmin; if an upper island floats, reject!
            parts_m = cs.manifold.decompose()
            base_z = cs.bounds_world_ldu.zmin
            for idx_c, pm in enumerate(parts_m):
                v_pm = pm.to_mesh().vert_properties[:, :3]
                if float(v_pm[:, 2].min()) > float(base_z) + 1.0:
                    errors.append(
                        f"Submodel {cs.instance_id!r} severed by cutouts into a floating upper island (component {idx_c})."
                    )
                    break

    # 3. Child/anchored submodels must declare an AttachmentInterfaceSpec and have actual 3D contact!
    for s_ast in dsl.submodels:
        if s_ast.anchor_to is not None and s_ast.anchor_to.instance_id is not None:
            has_iface = any(
                (iface.upper == s_ast.instance_id and iface.lower == s_ast.anchor_to.instance_id)
                or (iface.lower == s_ast.instance_id and iface.upper == s_ast.anchor_to.instance_id)
                for iface in dsl.interfaces
            )
            if not has_iface:
                errors.append(
                    f"Anchored submodel {s_ast.instance_id!r} -> {s_ast.anchor_to.instance_id!r} lacks an InterfaceAST contract."
                )

    for iface in dsl.interfaces:
        up_cs = sub_csg_by_id[iface.upper]
        lo_cs = sub_csg_by_id[iface.lower]
        # Dilate lower manifold upward by 2 LDU and intersect with upper manifold to measure true contact footprint!
        inter_m = up_cs.manifold ^ lo_cs.manifold.translate((0.0, 0.0, 2.0))
        contact_vol = float(inter_m.volume())
        # 1 mated stud over a 2-LDU slab = 20 * 20 * 2 = 800 LDU^3 (use 550 LDU^3 for curved cylinder edges)
        est_studs = contact_vol / 600.0
        if est_studs < float(iface.min_mated_studs) * 0.75:
            errors.append(
                f"Interface {iface.upper!r} -> {iface.lower!r} has insufficient physical contact "
                f"(estimated {est_studs:.2f} studs < required {iface.min_mated_studs} studs; floating/misaligned!)."
            )

    return SanityFilterReport(
        passed=(len(errors) == 0),
        errors=tuple(errors),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )
