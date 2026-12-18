"""
`KernelCapabilityAdapter` & `KernelBoundaryContract` (`src/mixer_architect/kernel_adapter.py`, `Phase Y5.1`).

Single first-party boundary between `mixer_architect` / `mixer_studio_server` and `topo_brick` (`v5.4.1`):
  - Introspects `topo_brick` version, certificate schema, `topo_brick.api` (`SUPPORTED_CONSUMER_EXPORTS`),
    and `Phase 11`–`Phase 16` capability flags.
  - Exposes typed `KernelBoundaryContract` operations (`realize_target`, `repair_assembly`,
    `evaluate_warm_equilibrium`, `check_insertion_corridor`, `constrain_port_snap`,
    `build_place_part_step`, `build_execution_trace`, `classify_surface_exposure`,
    `make_landmark_request`, `attach_landmarks`) so first-party planner, workflow, perception,
    and server modules never import `topo_brick.kernel.*` or `topo_brick.evaluation.*` internals directly.
  - Reports separate, non-conflated catalog population denominators (`get_catalog_population_summary`).
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import inspect
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple, runtime_checkable
import numpy as np

from mixer_architect.contracts import (
    ArchitectRequest,
    CatalogLicensePolicy,
    CertificationProfile,
    GenerationRoute,
    IntentSpec,
    RequiredMotionMode,
)


@dataclass(frozen=True, slots=True)
class KernelCapabilities:
    package_available: bool
    package_version: str
    certificate_schema_version: str
    catalog_sha256: str
    supports_colored_inventory: bool        # Phase 11 Ext 1 & 2
    supports_inventory_shortfall: bool      # Phase 11 Ext 2
    supports_hollow_shell_policy: bool      # Phase 11 Ext 3
    supports_compositional_mpd: bool        # Phase 11 Ext 4A
    supports_landmark_attacher: bool        # Phase 11 Ext 4B
    supports_recursive_subtrace_cert: bool  # Phase 11 Ext 4C
    supports_view_priority: bool            # Phase 11 Ext 5
    supports_solver_deadline: bool = False  # v5.2.1 TB-FIX-02
    supports_ground_plane_datum: bool = False  # v5.2.1 TB-FIX-05
    supports_consumer_api: bool = False  # v5.4.1 Phase 15-16.1 torch-free topo_brick.api
    supports_relying_party_obligations: bool = False  # v5.4.1 build_relying_party_obligations
    supports_mpd_roundtrip_verifier: bool = False  # v5.4.1 verify_exported_mpd_roundtrip
    supports_world_workbench_frame: bool = False  # v5.4.1 origin-invariant world workbench & RealizeRequestSpec


@dataclass(frozen=True, slots=True)
class CatalogPopulationSummary:
    catalog_license_policy: str
    combined_catalog_ids: int
    canonical_system_molds: int
    active_buildable_molds: int
    valid_sculptural_molds: int
    dat_quarantined_molds_total: int
    dat_quarantined_active_buildable_molds: int
    usable_active_buildable_molds: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "catalog_license_policy": self.catalog_license_policy,
            "combined_catalog_ids": self.combined_catalog_ids,
            "canonical_system_molds": self.canonical_system_molds,
            "active_buildable_molds": self.active_buildable_molds,
            "valid_sculptural_molds": self.valid_sculptural_molds,
            "dat_quarantined_molds_total": self.dat_quarantined_molds_total,
            "dat_quarantined_active_buildable_molds": self.dat_quarantined_active_buildable_molds,
            "usable_active_buildable_molds": self.usable_active_buildable_molds,
        }


@dataclass(frozen=True, slots=True)
class TraceCertification:
    """Outcome of replaying one build order through the kernel."""

    passed: bool
    prefix_status: str
    insertion_status: str
    first_unstable_step: Optional[int]
    blocked_instance_ids: Tuple[int, ...]


@runtime_checkable
class KernelBoundaryContract(Protocol):
    """Explicit typed boundary protocol for first-party `topo_brick` execution (`Phase Y5.1`)."""

    def get_capabilities(self) -> KernelCapabilities: ...

    def get_catalog_population_summary(
        self, catalog_license_policy: CatalogLicensePolicy = CatalogLicensePolicy.FULL_COMPILED_CATALOG
    ) -> CatalogPopulationSummary: ...

    def create_kernel(self) -> Any: ...

    def realize_target(self, target_field: Any, *, kernel: Optional[Any] = None, **kwargs: Any) -> Any: ...

    def repair_assembly(self, state: Any, *, kernel: Optional[Any] = None, **kwargs: Any) -> Any: ...

    def evaluate_warm_equilibrium(
        self, state: Any, *, foundation_policy: str, kernel: Optional[Any] = None
    ) -> Any: ...

    def check_insertion_corridor(self, state: Any, part_id: str, pose: Any) -> bool: ...

    def constrain_port_snap(
        self,
        *,
        state: Any,
        part_id: str,
        color_id: int,
        near_pos_ldu: Tuple[float, float, float],
        max_candidates: int,
        require_solver_eval: bool,
        foundation_policy_str: str,
        base_stable: bool,
        kernel: Optional[Any] = None,
    ) -> Tuple[List[Dict[str, Any]], int]: ...


_PLAIN_RECTANGULAR_MOLDS = frozenset(
    {
        "3001", "3002", "3003", "3004", "3005", "3006", "3007", "3008", "3009", "3010",
        "3622", "2456", "3020", "3021", "3022", "3023", "3024", "3460", "3623", "3666", "3710", "3795",
    }
)


class KernelCapabilityAdapter:
    """Introspects a `topo_brick` module (defaulting to installed `topo_brick`) and mediates kernel calls."""

    def __init__(self, topo_brick_module: Optional[Any] = None) -> None:
        self._tb = topo_brick_module
        self._tb_api: Optional[Any] = None
        self._caps: Optional[KernelCapabilities] = None
        self._default_kernel: Optional[Any] = None

    def _load_module(self) -> Any:
        if self._tb is not None:
            return self._tb
        self._tb = importlib.import_module("topo_brick")
        return self._tb

    def _load_api_module(self) -> Any:
        if self._tb_api is not None:
            return self._tb_api
        tb = self._load_module()
        try:
            self._tb_api = importlib.import_module(f"{tb.__name__}.api")
        except Exception:
            self._tb_api = tb
        return self._tb_api

    def create_kernel(self) -> Any:
        tb_api = self._load_api_module()
        return tb_api.TopoBrickKernel()

    def _get_default_kernel(self) -> Any:
        if self._default_kernel is None:
            self._default_kernel = self.create_kernel()
        return self._default_kernel

    def _sanitize_sculpted_inventory_kwargs(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """
        Ensure finite inventories passed into `topo_brick` `v5.4.1`'s sculpted stages
        (`surface_refinement == 'open_catalog_sculpted'` or `subassembly_graph`) contain only
        canonical `CATALOG_RETRIEVAL_INDEX` mold IDs (`resolve_canonical_mold_id(pid) in (None, pid)`).
        Non-canonical decorative/variant IDs (e.g. `33291 -> 6141`) are excluded from sculpted-stage
        solver pools so `SculptedLiveSession.verify_commit_transition` and `verify_standalone_sculpted_state_invariants`
        never conflate variant and canonical mold counters while strict subset conservation holds.
        """
        is_sculpted = (
            kwargs.get("surface_refinement") == "open_catalog_sculpted"
            or kwargs.get("subassembly_graph") is not None
        )
        if not is_sculpted:
            return kwargs
        col_inv = kwargs.get("colored_inventory")
        inv_cnt = kwargs.get("inventory_counts")
        if col_inv is None and inv_cnt is None:
            return kwargs

        tb = self._load_module()
        ret_idx = getattr(tb, "CATALOG_RETRIEVAL_INDEX", None)
        if ret_idx is None or not hasattr(ret_idx, "resolve_canonical_mold_id"):
            return kwargs

        def _is_canonical_sculpted_mold(pid_raw: Any) -> bool:
            p_str = str(pid_raw).strip()
            can_m = ret_idx.resolve_canonical_mold_id(p_str)
            return can_m is None or str(can_m).lower() == p_str.lower()

        updated: Optional[Dict[str, Any]] = None
        if col_inv is not None and hasattr(col_inv, "counts"):
            orig_counts = getattr(col_inv, "counts")
            filt_counts = {
                (pid, cid): qty
                for (pid, cid), qty in orig_counts.items()
                if int(qty) > 0 and _is_canonical_sculpted_mold(pid)
            }
            if filt_counts and len(filt_counts) < len(orig_counts):
                from dataclasses import replace as _dc_replace

                updated = dict(kwargs)
                updated["colored_inventory"] = _dc_replace(col_inv, counts=filt_counts)

        if inv_cnt is not None and isinstance(inv_cnt, dict):
            filt_inv = {
                pid: qty
                for pid, qty in inv_cnt.items()
                if int(qty) > 0 and _is_canonical_sculpted_mold(pid)
            }
            if filt_inv and len(filt_inv) < len(inv_cnt):
                if updated is None:
                    updated = dict(kwargs)
                updated["inventory_counts"] = filt_inv

        return updated if updated is not None else kwargs

    def realize_target(self, target_field: Any, *, kernel: Optional[Any] = None, **kwargs: Any) -> Any:
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()
        eff_kwargs = self._sanitize_sculpted_inventory_kwargs(kwargs)
        return eff_kernel.realize(target_field, **eff_kwargs)

    def repair_assembly(self, state: Any, *, kernel: Optional[Any] = None, **kwargs: Any) -> Any:
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()
        return eff_kernel.repair(state, **kwargs)

    def evaluate_warm_equilibrium(
        self, state: Any, *, foundation_policy: str, kernel: Optional[Any] = None
    ) -> Any:
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()
        return eff_kernel.validator.evaluate(state, foundation_policy=foundation_policy)

    def check_insertion_corridor(self, state: Any, part_id: str, pose: Any) -> bool:
        tb = self._load_module()
        ck = importlib.import_module(f"{tb.__name__}.kernel.construction_kernel")
        return bool(ck.check_monotone_insertion_corridor(state, part_id, pose))

    def build_place_part_step(
        self,
        *,
        instance_id: int,
        part_id: str,
        pose: Any,
        is_grounded: bool,
    ) -> Any:
        tb = self._load_module()
        ck = importlib.import_module(f"{tb.__name__}.kernel.construction_kernel")
        return ck.AtomicBuildStep(
            op_type=ck.AtomicOpType.PLACE_PART,
            instance_ids=(int(instance_id),),
            part_id=str(part_id),
            pose=pose,
            is_grounded=bool(is_grounded),
        )

    def build_place_subassembly_step(
        self,
        *,
        instance_ids: Sequence[int],
        subtrace: Sequence[Any],
        pose: Any,
        is_grounded: bool = False,
    ) -> Any:
        """One finished sub-assembly joined as a rigid piece. `subtrace` lists its parts, one per step."""
        tb = self._load_module()
        ck = importlib.import_module(f"{tb.__name__}.kernel.construction_kernel")
        return ck.AtomicBuildStep(
            op_type=ck.AtomicOpType.PLACE_SUBASSEMBLY,
            instance_ids=tuple(int(i) for i in instance_ids),
            pose=pose,
            is_grounded=bool(is_grounded),
            subtrace=tuple(subtrace),
        )

    def certify_trace(
        self,
        assembly: Any,
        trace: Any,
        *,
        foundation_policy: str = "clutched_baseplate",
        max_wall_clock_s: Optional[float] = None,
        kernel: Optional[Any] = None,
    ) -> TraceCertification:
        """Check that every step of `trace` can be inserted and leaves a stable partial assembly."""
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()
        bundle = eff_kernel.certify(
            assembly,
            verify_prefix=True,
            verify_insertion=True,
            foundation_policy=foundation_policy,
            execution_trace=trace,
            max_wall_clock_s=max_wall_clock_s,
        )
        return TraceCertification(
            passed=bool(bundle.overall_certified),
            prefix_status=str(bundle.prefix_mechanics.status.value),
            insertion_status=str(bundle.insertion.status.value),
            first_unstable_step=bundle.prefix_mechanics.first_unstable_step,
            blocked_instance_ids=tuple(int(i) for i in bundle.insertion.blocked_steps),
        )

    def build_execution_trace(
        self,
        steps: Sequence[Any],
        *,
        allow_subassemblies: bool = False,
        trace_source: str = "mixer_architect",
    ) -> Any:
        tb = self._load_module()
        ck = importlib.import_module(f"{tb.__name__}.kernel.construction_kernel")
        return ck.ExecutionTrace(
            steps=tuple(steps),
            allow_subassemblies=bool(allow_subassemblies),
            trace_source=str(trace_source),
        )

    def reconstruct_execution_trace_from_operations(
        self,
        execution_operations: Sequence[Any],
        placed_parts: Sequence[Any],
    ) -> Any:
        from mixer_architect.scene_reconstructor import (
            reconstruct_execution_trace_from_operations as _reconstruct_trace,
        )

        return _reconstruct_trace(execution_operations, placed_parts)

    def classify_surface_exposure(
        self, assembly: Any, *, view_priority: Optional[Any] = None
    ) -> Dict[int, Any]:
        tb = self._load_module()
        alloc = importlib.import_module(f"{tb.__name__}.kernel.colored_inventory_allocator")
        if view_priority is not None:
            return dict(alloc.classify_part_surface_exposure(assembly, view_priority=view_priority))
        return dict(alloc.classify_part_surface_exposure(assembly))

    def make_landmark_request(
        self,
        *,
        role: str,
        anchor_box_ldu: Any,
        preferred_color_id: Optional[int],
        license_filter: str,
    ) -> Any:
        tb_api = self._load_api_module()
        return tb_api.LandmarkAttachmentRequest(
            role=role,
            anchor_box_ldu=anchor_box_ldu,
            preferred_color_id=preferred_color_id,
            license_filter=license_filter,
        )

    def attach_landmarks(
        self,
        *,
        kernel: Optional[Any] = None,
        state: Any,
        requests: Sequence[Any],
        default_license_filter: str,
        allowed_part_ids: Optional[Sequence[str]] = None,
        rem_inv: Optional[Dict[str, int]] = None,
        foundation_policy_str: str = "table_friction_only",
    ) -> List[Any]:
        tb = self._load_module()
        tb_api = self._load_api_module()
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()
        return list(
            tb.attach_semantic_landmarks(
                kernel=eff_kernel,
                state=state,
                requests=list(requests),
                default_license_filter=default_license_filter,
                allowed_part_ids=list(allowed_part_ids) if allowed_part_ids is not None else None,
                rem_inv=rem_inv,
                foundation_policy=tb_api.FoundationPolicy(foundation_policy_str),
            )
        )

    def verify_mpd_roundtrip(
        self,
        mpd_text: str,
        *,
        expected_assembly: Optional[Any] = None,
        certificate_artifact: Optional[Any] = None,
        **kwargs: Any,
    ) -> Any:
        tb_api = self._load_api_module()
        return tb_api.verify_exported_mpd_roundtrip(
            mpd_text,
            expected_assembly=expected_assembly,
            certificate_artifact=certificate_artifact,
            **kwargs,
        )

    def constrain_port_snap(
        self,
        *,
        state: Any,
        part_id: str,
        color_id: int,
        near_pos_ldu: Tuple[float, float, float],
        max_candidates: int,
        require_solver_eval: bool,
        foundation_policy_str: str,
        base_stable: bool,
        kernel: Optional[Any] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        from topo_brick.interface.brick_catalog import are_connectors_compatible, get_brick_primitive
        from topo_brick.interface.ldu_frames import (
            C4_Z_ROT_IDS,
            LDUFrame,
            relative_transform,
            rot_id_to_matrix,
        )
        from topo_brick.interface.se3_kinematics import (
            ContinuousSE3Pose,
            _topo_brick_se3_to_ldraw_line,
        )

        pid = part_id.lower().strip()
        prim = get_brick_primitive(pid)
        eff_kernel = kernel if kernel is not None else self._get_default_kernel()

        grounded_footprints = [
            (b.xmin, b.ymin, b.xmax, b.ymax)
            for p_g in state.placed_parts.values()
            if p_g.is_grounded
            for b in p_g.world_boxes
        ]

        fr = state.get_active_frontier()
        q_pos = np.asarray(near_pos_ldu, dtype=np.float64)

        scored_ports = []
        for ep in fr.ports:
            p_pos = np.asarray(ep.world_frame.pos, dtype=np.float64)
            dist = float(np.linalg.norm(p_pos - q_pos))
            scored_ports.append((dist, ep))
        scored_ports.sort(key=lambda item: item[0])

        candidates: List[Dict[str, Any]] = []
        seen_poses: set[Tuple[int, Tuple[int, int, int]]] = set()

        for dist, ep in scored_ports[:24]:
            for ps in prim.ports:
                if not are_connectors_compatible(
                    ep.connector_type, ep.polarity, ps.connector_type, ps.polarity
                ):
                    continue
                for yaw in C4_Z_ROT_IDS:
                    tw = ep.world_frame.compose(LDUFrame(yaw, (0, 0, 0)))
                    inv_l = relative_transform(ps.local_frame, LDUFrame(0, (0, 0, 0)))
                    c_pose = tw.compose(inv_l)
                    pose_key = (c_pose.rot_id, c_pose.pos)
                    if pose_key in seen_poses:
                        continue
                    seen_poses.add(pose_key)

                    wbs = tuple(b.transform(c_pose) for b in prim.hull_boxes)
                    if state.check_boxes_collision(wbs):
                        status = "RED"
                        reason = "Collision with existing brick"
                        val_mode = "GEOMETRIC_COLLISION_CHECK"
                    elif not self.check_insertion_corridor(state, pid, c_pose):
                        status = "RED"
                        reason = "Insertion corridor blocked"
                        val_mode = "GEOMETRIC_CORRIDOR_CHECK"
                    else:
                        cx = 0.5 * (min(b.xmin for b in wbs) + max(b.xmax for b in wbs))
                        cy = 0.5 * (min(b.ymin for b in wbs) + max(b.ymax for b in wbs))
                        is_directly_plumb_over_ground = any(
                            gx0 <= cx <= gx1 and gy0 <= cy <= gy1
                            for gx0, gy0, gx1, gy1 in grounded_footprints
                        )
                        use_fast_plumb = (
                            not require_solver_eval
                            and state.num_parts >= 120
                            and base_stable
                            and is_directly_plumb_over_ground
                        )
                        if use_fast_plumb:
                            status = "GREEN"
                            reason = "Legal port snap (plumb over grounded base)"
                            val_mode = "DIRECT_GROUNDED_PLUMB_ESTIMATE"
                        else:
                            tok = None
                            try:
                                tok = state.push_trial_part(
                                    pid, c_pose, is_grounded=(min(b.zmin for b in wbs) <= 0)
                                )
                                eq_t = self.evaluate_warm_equilibrium(
                                    state, foundation_policy=foundation_policy_str, kernel=eff_kernel
                                )
                                status = "GREEN" if eq_t.is_stable else "AMBER"
                                reason = (
                                    "Legal & statically stable"
                                    if eq_t.is_stable
                                    else "Legal snap, but assembly tips without support"
                                )
                                val_mode = "SOLVER_CERTIFIED"
                            except ValueError:
                                status = "RED"
                                reason = "Trial placement rejected"
                                val_mode = "SOLVER_CERTIFIED"
                            finally:
                                if tok is not None:
                                    state.pop_trial_part(tok)

                    cp_se3 = ContinuousSE3Pose.from_matrix_and_pos(
                        np.asarray(rot_id_to_matrix(c_pose.rot_id), dtype=np.float64),
                        (float(c_pose.pos[0]), float(c_pose.pos[1]), float(c_pose.pos[2])),
                        orthonormalize=False,
                    )
                    ldraw_line = _topo_brick_se3_to_ldraw_line(pid, cp_se3, int(color_id))
                    candidates.append(
                        {
                            "status": status,
                            "validation_mode": val_mode,
                            "reason": reason,
                            "distance_ldu": round(dist, 2),
                            "connector_type": ep.connector_type.name,
                            "pose_zup_ldu": {"rot_id": c_pose.rot_id, "pos": list(c_pose.pos)},
                            "ldraw_type1_line": ldraw_line,
                        }
                    )
                    if len([c for c in candidates if c["status"] == "GREEN"]) >= max_candidates:
                        break
                if len([c for c in candidates if c["status"] == "GREEN"]) >= max_candidates:
                    break
            if len([c for c in candidates if c["status"] == "GREEN"]) >= max_candidates:
                break

        rank_order = {"GREEN": 0, "AMBER": 1, "RED": 2}
        candidates.sort(key=lambda c: (rank_order[c["status"]], c["distance_ldu"]))
        return candidates[:max_candidates], len(fr.ports)

    def get_catalog_population_summary(
        self,
        catalog_license_policy: CatalogLicensePolicy = CatalogLicensePolicy.FULL_COMPILED_CATALOG,
    ) -> CatalogPopulationSummary:
        """
        Return separate, non-conflated catalog population denominators (`Phase Y5.1`):
          - `combined_catalog_ids`: total catalog entries eligible under `catalog_license_policy`
          - `canonical_system_molds`: canonical retrieval molds eligible under `catalog_license_policy`
          - `active_buildable_molds`: active buildable open-catalog molds under `catalog_license_policy`
          - `valid_sculptural_molds`: sculptural non-rectangular subset of `active_buildable_molds`
          - `dat_quarantined_molds_total`: total quarantined molds across the full LDraw `.dat` audit
          - `dat_quarantined_active_buildable_molds`: intersection of `active_buildable_molds` and quarantined set
          - `usable_active_buildable_molds`: exact `active_buildable_molds - dat_quarantined_active_buildable_molds`
        """
        from mixer_architect.verification.ldraw_datum_guard import get_quarantined_mold_ids

        tb = self._load_module()
        quar_low = {m.lower() for m in get_quarantined_mold_ids()}
        attr_only = catalog_license_policy == CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG

        def _lic_ok(lic_val: Any) -> bool:
            if not attr_only:
                return True
            s = str(lic_val or "").upper()
            return "CC-BY-SA" not in s and "CC_BY_SA" not in s and "TIER_B" not in s

        ext_cat = getattr(tb, "EXTENDED_BRICK_CATALOG", {})
        ret_idx = getattr(tb, "CATALOG_RETRIEVAL_INDEX", None)
        if ret_idx is not None and hasattr(ret_idx, "funnel_metadata"):
            fmeta = ret_idx.funnel_metadata()
            combined_ids = int(fmeta.get("combined_catalog_ids", len(ext_cat)))
            all_entries = getattr(ret_idx, "entries", ())
            buildable_entries = getattr(ret_idx, "buildable_entries", ())
            if callable(buildable_entries):
                buildable_entries = buildable_entries()
            if attr_only:
                filt_entries = [
                    e for e in all_entries if _lic_ok(getattr(e, "license_tier", getattr(e, "license", "")))
                ]
                filt_buildable = [
                    e for e in buildable_entries if _lic_ok(getattr(e, "license_tier", getattr(e, "license", "")))
                ]
                canonical_molds = len(filt_entries)
            else:
                filt_buildable = list(buildable_entries)
                canonical_molds = int(fmeta.get("canonical_system_molds", len(all_entries)))

            active_ids_low = {str(getattr(e, "mold_id", getattr(e, "part_id", ""))).lower() for e in filt_buildable}
            active_ids_low.discard("")
            active_buildable = len(active_ids_low)
            sculptural_molds = (
                sum(1 for pid in active_ids_low if pid not in _PLAIN_RECTANGULAR_MOLDS)
                if attr_only
                else int(
                    fmeta.get(
                        "valid_sculptural_molds",
                        sum(1 for pid in active_ids_low if pid not in _PLAIN_RECTANGULAR_MOLDS),
                    )
                )
            )
            quar_active = len(active_ids_low & quar_low)
            usable_active = active_buildable - quar_active
        else:
            combined_ids = len(ext_cat)
            canonical_molds = combined_ids
            active_buildable = 0
            sculptural_molds = 0
            quar_active = 0
            usable_active = 0

        return CatalogPopulationSummary(
            catalog_license_policy=catalog_license_policy.value,
            combined_catalog_ids=combined_ids,
            canonical_system_molds=canonical_molds,
            active_buildable_molds=active_buildable,
            valid_sculptural_molds=sculptural_molds,
            dat_quarantined_molds_total=len(quar_low),
            dat_quarantined_active_buildable_molds=quar_active,
            usable_active_buildable_molds=usable_active,
        )

    def get_capabilities(self) -> KernelCapabilities:
        if self._caps is not None:
            return self._caps
        try:
            tb = self._load_module()
        except Exception:
            self._caps = KernelCapabilities(
                package_available=False,
                package_version="unavailable",
                certificate_schema_version="unavailable",
                catalog_sha256="unavailable",
                supports_colored_inventory=False,
                supports_inventory_shortfall=False,
                supports_hollow_shell_policy=False,
                supports_compositional_mpd=False,
                supports_landmark_attacher=False,
                supports_recursive_subtrace_cert=False,
                supports_view_priority=False,
            )
            return self._caps

        pkg_ver = getattr(tb, "__version__", None)
        if not pkg_ver:
            try:
                import json
                from pathlib import Path

                tb_file = getattr(tb, "__file__", None)
                if tb_file:
                    lock_path = Path(tb_file).resolve().parents[1] / "UPSTREAM_LOCK.json"
                    if lock_path.is_file():
                        pkg_ver = json.loads(lock_path.read_text(encoding="utf-8")).get("upstream_version")
            except Exception:
                pkg_ver = None
        if not pkg_ver:
            try:
                import importlib.metadata as im

                pkg_ver = im.version("topographical-tensors")
            except Exception:
                pkg_ver = "5.4.1"

        tb_api = self._load_api_module()
        ind_ver = importlib.import_module(f"{tb.__name__}.evaluation.independent_verifier")
        cert_ver = str(getattr(ind_ver, "CERTIFICATE_SCHEMA_VERSION", "1.0.0"))
        cat_sha = str(ind_ver.compute_catalog_sha256())

        kernel_cls = getattr(tb_api, "TopoBrickKernel", getattr(tb, "TopoBrickKernel"))
        realize_params = set(inspect.signature(kernel_cls.realize).parameters.keys())
        certify_params = (
            set(inspect.signature(kernel_cls.certify).parameters.keys())
            if hasattr(kernel_cls, "certify")
            else set()
        )
        cert_fields = set(getattr(ind_ver.VersionedCertificateArtifact, "__dataclass_fields__", {}).keys())

        has_colored_inv = (
            "colored_inventory" in realize_params
            and hasattr(tb, "ColoredInventorySpec")
            and "colored_inventory_spec" in cert_fields
            and cert_ver >= "1.1.0"
        )
        has_shortfall = hasattr(tb, "InventoryShortfallReport")
        has_hollow = "hollow_shell_policy" in realize_params and hasattr(tb, "HollowShellPolicy")
        has_comp_mpd = "subassembly_graph" in realize_params and hasattr(tb, "SubmodelNodeSpec")
        has_landmarks = "landmark_requests" in realize_params and hasattr(tb, "LandmarkAttachmentRequest")
        has_subtrace_cert = bool(
            getattr(ind_ver, "SUPPORTS_RECURSIVE_SUBTRACE_REPLAY", False)
            or (
                has_comp_mpd
                and hasattr(ind_ver, "VerificationObligations")
                and hasattr(ind_ver, "_serialize_atomic_step")
            )
        )
        has_view_prio = "view_priority" in realize_params and hasattr(tb, "ViewPrioritySpec")
        has_deadline = "max_wall_clock_s" in realize_params and "deadline_monotonic_s" in realize_params
        has_ground_datum = "ground_plane_z_ldu" in certify_params and "ground_plane_z_ldu" in cert_fields
        has_consumer_api = hasattr(tb_api, "SUPPORTED_CONSUMER_EXPORTS") and len(
            getattr(tb_api, "SUPPORTED_CONSUMER_EXPORTS", ())
        ) >= 40
        has_relying_party = hasattr(tb_api, "build_relying_party_obligations")
        has_mpd_roundtrip = hasattr(tb_api, "verify_exported_mpd_roundtrip")
        has_workbench_frame = hasattr(tb_api, "RealizeRequestSpec") and "request_spec" in realize_params

        self._caps = KernelCapabilities(
            package_available=True,
            package_version=str(pkg_ver),
            certificate_schema_version=cert_ver,
            catalog_sha256=cat_sha,
            supports_colored_inventory=has_colored_inv,
            supports_inventory_shortfall=has_shortfall,
            supports_hollow_shell_policy=has_hollow,
            supports_compositional_mpd=has_comp_mpd,
            supports_landmark_attacher=has_landmarks,
            supports_recursive_subtrace_cert=has_subtrace_cert,
            supports_view_priority=has_view_prio,
            supports_solver_deadline=has_deadline,
            supports_ground_plane_datum=has_ground_datum,
            supports_consumer_api=has_consumer_api,
            supports_relying_party_obligations=has_relying_party,
            supports_mpd_roundtrip_verifier=has_mpd_roundtrip,
            supports_world_workbench_frame=has_workbench_frame,
        )
        return self._caps

    def check_request_compatibility(
        self,
        request: ArchitectRequest,
        intent: Optional[IntentSpec] = None,
        requires_hollow_shell: bool = False,
        requires_compositional_submodels: bool = False,
        requires_landmarks: bool = False,
        requires_view_priority: bool = False,
    ) -> Tuple[bool, Optional[str]]:
        """
        Verify whether the active `topo_brick` kernel & product tier support `request`.
        Returns `(True, None)` if supported, else `(False, diagnostic_reason)`.
        """
        caps = self.get_capabilities()
        if not caps.package_available:
            return False, "topo_brick kernel package is not installed or importable."

        if intent is not None and intent.required_motion == RequiredMotionMode.FUNCTIONAL_MOTION:
            return (
                False,
                "Functional multi-pose moving mechanisms (swept-path clearance & dynamic mechanism motion) "
                "are outside Tier V1 static certification scope; request a static pose instead.",
            )

        if (
            intent is not None
            and intent.interpretation is not None
            and intent.interpretation.match_status.value in ("UNSUPPORTED_SUBJECT", "ORGANIC_TEXT_REQUIRES_MEDIA")
        ):
            return (
                False,
                intent.interpretation.assumed_interpretation_summary
                or "Unrecognized prompt subject; upload a reference photo/mesh or select a supported archetype.",
            )

        if (
            request.route_override == GenerationRoute.HYBRID_COMPOSITE
            or (intent is not None and intent.selected_route == GenerationRoute.HYBRID_COMPOSITE)
        ):
            return (
                False,
                "HYBRID_COMPOSITE multi-regime scenes are deferred pending dedicated joint-certification qualification.",
            )

        if request.inventory_snapshot.mode == "FINITE_COLORED" and not caps.supports_colored_inventory:
            return (
                False,
                f"Active topo_brick ({caps.package_version}, cert schema {caps.certificate_schema_version}) "
                "exposes shape-only inventory_counts and lacks Phase 11 ColoredInventorySpec / v1.1.0 replay.",
            )

        if requires_hollow_shell and not caps.supports_hollow_shell_policy:
            return (
                False,
                f"Active topo_brick ({caps.package_version}) lacks Phase 11 HollowShellPolicy (Ext 3).",
            )

        if requires_compositional_submodels and (
            not caps.supports_compositional_mpd or not caps.supports_recursive_subtrace_cert
        ):
            return (
                False,
                f"Active topo_brick ({caps.package_version}) lacks Phase 11 compositional .mpd / recursive subtrace replay (Ext 4).",
            )

        if requires_landmarks and not caps.supports_landmark_attacher:
            return (
                False,
                f"Active topo_brick ({caps.package_version}) lacks Phase 11 LandmarkDetailIndex attacher (Ext 4B).",
            )

        if requires_view_priority and not caps.supports_view_priority:
            return (
                False,
                f"Active topo_brick ({caps.package_version}) lacks Phase 11 ViewPrioritySpec (Ext 5).",
            )

        if (
            request.required_cert_profile == CertificationProfile.CERT_IMPORTED_EDIT_STATIC
            and request.existing_mpd_text is None
        ):
            return (
                False,
                "CERT_IMPORTED_EDIT_STATIC applies only when editing an existing imported .mpd scene.",
            )

        return True, None
