"""
Warm Interactive Physics, Non-Mutating Trial Validation & WebSocket Port-Snapping (`ws_session.py`, `v0.6.0`).

Guarantees (`N04`, `N08`, `N09`, `N10`, `F01`, `F13`):
  - **Separated Trial vs. Committed Sync (`N04`):** `POST /api/session/{scene_id}/validate-trial` evaluates
    strict reconstruction and equilibrium on an isolated state without mutating `WarmSceneSession` or
    `SceneRevisionStore`; `POST /api/session/{scene_id}/sync` supports `expected_base_revision` CAS (`HTTP 409`)
    and updates `SceneRevisionStore` even on `0`-brick `EMPTY_SCENE` clears.
  - **Exact Origin & Session Cookie / Bearer WebSocket Guard (`N08`, `N09`):** Validates handshakes through
    `StudioAuthManager` + `is_allowed_origin` (`urlparse` exact hostname check) prior to `websocket.accept()`.
  - **Off-Loop Async WebSocket Execution (`N10`):** Runs synchronous solver/reconstruction calls inside
    `asyncio.to_thread` serialized per-scene (`async_lock`) so one heavy query never blocks the event loop.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import threading
import time
from typing import Any, Dict, Optional, Tuple
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.contracts import MAX_MPD_BYTES, FoundationPolicySpec
from mixer_architect.full_orchestrator import compute_core_skin_exposure_map
from mixer_architect.identity_and_locks import (
    ABSENT_SCENE_TOKENS,
    EXPECT_SCENE_ABSENT,
    SceneRevisionStore,
)
from mixer_architect.kernel_adapter import KernelCapabilityAdapter
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict
from mixer_studio_server.security import StudioAuthManager, is_allowed_origin

router = APIRouter(prefix="/api/session", tags=["warm_session"])


@dataclass
class WarmSceneSession:
    scene_id: str
    stamped_mpd_text: str
    scene_revision: str
    assembly: Any
    total_mpd_leaves: int
    reconstruction_valid: bool
    leaf_ids_in_order: Tuple[str, ...]
    tb_iids_in_order: Tuple[int, ...]
    unknown_leaf_ids: Tuple[str, ...]
    off_grid_leaf_ids: Tuple[str, ...]
    colliding_leaf_ids: Tuple[str, ...]
    submodel_names: Tuple[str, ...]
    step_count: int
    core_skin_exposure_map: Dict[str, str]
    eq_cache_by_policy: Dict[str, Any] = field(default_factory=dict)
    trial_lock: threading.RLock = field(default_factory=threading.RLock)
    last_touched_s: float = field(default_factory=time.time)


class SyncSceneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mpd_text: str = Field(max_length=MAX_MPD_BYTES)
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE
    expected_base_revision: str = Field(min_length=1)


class ValidateTrialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mpd_text: str = Field(max_length=MAX_MPD_BYTES)
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE


class CertifySceneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE


class ConstrainSnapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part_id: str = "3001"
    color_id: int = 4
    near_pos_ldu: Tuple[float, float, float] = (0.0, 0.0, 24.0)
    max_candidates: int = Field(default=8, ge=1, le=32)
    require_solver_eval: bool = False
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE


class StudioPhysicsSessionManager:
    def __init__(self, revision_store: Optional[SceneRevisionStore] = None, max_sessions: int = 128) -> None:
        self._lock = threading.Lock()
        self._fallback_scene_locks: Dict[str, threading.RLock] = {}
        self._sessions: Dict[str, WarmSceneSession] = {}
        self._async_locks: Dict[Tuple[int, str], asyncio.Lock] = {}
        self._adapter = KernelCapabilityAdapter()
        self._kernel: Any = None
        self.revision_store: Optional[SceneRevisionStore] = None
        self.max_sessions = max(8, int(max_sessions))
        if revision_store is not None:
            self.bind_revision_store(revision_store)

    def bind_revision_store(self, revision_store: SceneRevisionStore) -> None:
        self.revision_store = revision_store
        revision_store.register_commit_hook(self._on_authoritative_revision_committed)

    def _scene_lock(self, scene_id: str) -> threading.RLock:
        if self.revision_store is not None:
            return self.revision_store.scene_lock(scene_id)
        with self._lock:
            lk = self._fallback_scene_locks.get(scene_id)
            if lk is None:
                lk = threading.RLock()
                self._fallback_scene_locks[scene_id] = lk
            return lk

    def _on_authoritative_revision_committed(
        self, scene_id: str, new_rev: str, _mpd_text: str, _sidecar_json: Dict[str, Any]
    ) -> None:
        with self._lock:
            cur_sess = self._sessions.get(scene_id)
            if cur_sess is not None and cur_sess.scene_revision != new_rev:
                self._sessions.pop(scene_id, None)

    def get_session(self, scene_id: str) -> Optional[WarmSceneSession]:
        with self._scene_lock(scene_id):
            with self._lock:
                sess = self._sessions.get(scene_id)
            if self.revision_store is not None:
                auth = self.revision_store.get_scene(scene_id)
                if auth is not None and (sess is None or sess.scene_revision != auth[0]):
                    cand = self._build_candidate_warm_session(scene_id, auth[1])
                    with self._lock:
                        self._sessions[scene_id] = cand
                        self._evict_stale_sessions_locked()
                    return cand
            return sess

    def get_scene_async_lock(self, scene_id: str) -> asyncio.Lock:
        loop_id = id(asyncio.get_running_loop())
        key = (loop_id, scene_id)
        with self._lock:
            lk = self._async_locks.get(key)
            if lk is None:
                lk = asyncio.Lock()
                if len(self._async_locks) > self.max_sessions * 2:
                    self._async_locks.clear()
                self._async_locks[key] = lk
            return lk

    def _get_kernel(self) -> Any:
        if self._kernel is None:
            self._kernel = self._adapter.create_kernel()
        return self._kernel

    def _evict_stale_sessions_locked(self) -> None:
        if len(self._sessions) <= self.max_sessions:
            return
        oldest = sorted(self._sessions.keys(), key=lambda k: self._sessions[k].last_touched_s)
        for k in oldest[: len(self._sessions) - self.max_sessions]:
            self._sessions.pop(k, None)

    def _evaluate_reconstruction_summary(
        self,
        scene_id: str,
        recon: Any,
        foundation_policy: FoundationPolicySpec,
        t0: float,
    ) -> Dict[str, Any]:
        total_leaves = len(recon.leaves)
        non_empty_valid = total_leaves > 0 and not recon.has_errors and int(recon.assembly.num_parts) == total_leaves
        if not non_empty_valid:
            c_state = "EMPTY_SCENE" if (total_leaves == 0 and not recon.has_errors) else "INVALID_SCENE_GEOMETRY"
            omitted = list(recon.unknown_leaf_ids) + list(recon.off_grid_leaf_ids) + list(recon.colliding_leaf_ids)
            return {
                "scene_id": scene_id,
                "scene_revision": recon.scene_revision,
                "foundation_policy": foundation_policy.value,
                "certification_state": c_state,
                "reconstruction_valid": False,
                "is_stable": False,
                "safety_margin": 0.0,
                "peak_utilization": 0.0,
                "max_utilization": 0.0,
                "utilization_available": False,
                "num_parts": int(recon.assembly.num_parts),
                "total_mpd_leaves": total_leaves,
                "collision_skips": len(recon.colliding_leaf_ids),
                "colliding_leaf_ids": list(recon.colliding_leaf_ids),
                "unknown_leaf_ids": list(recon.unknown_leaf_ids),
                "off_grid_leaf_ids": list(recon.off_grid_leaf_ids),
                "omitted_leaf_ids": omitted,
                "pose_warnings": list(recon.off_grid_leaf_ids),
                "utilization_by_instance_id": {},
                "core_skin_exposure_map": {},
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        kernel = self._get_kernel()
        eq = self._adapter.evaluate_warm_equilibrium(
            recon.assembly,
            foundation_policy=foundation_policy.to_kernel_value(),
            kernel=kernel,
        )
        peak_u = round(float(getattr(eq, "peak_utilization", getattr(eq, "max_utilization", 0.0))), 4)
        s_margin = round(float(getattr(eq, "safety_margin", 1.0 - peak_u)), 4)
        return {
            "scene_id": scene_id,
            "scene_revision": recon.scene_revision,
            "foundation_policy": foundation_policy.value,
            "certification_state": "CERTIFIED_STABLE" if eq.is_stable else "UNSTABLE",
            "reconstruction_valid": True,
            "is_stable": bool(eq.is_stable),
            "safety_margin": s_margin,
            "peak_utilization": peak_u,
            "max_utilization": peak_u,
            "utilization_available": bool(getattr(eq, "patch_utilizations", None) or getattr(eq, "contact_utilizations", None)),
            "num_parts": int(recon.assembly.num_parts),
            "total_mpd_leaves": total_leaves,
            "collision_skips": 0,
            "colliding_leaf_ids": [],
            "unknown_leaf_ids": [],
            "off_grid_leaf_ids": [],
            "omitted_leaf_ids": [],
            "pose_warnings": [],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    def validate_trial_scene(
        self,
        scene_id: str,
        mpd_text: str,
        foundation_policy: FoundationPolicySpec,
    ) -> Dict[str, Any]:
        """
        Evaluate a candidate `.mpd` scene strictly on an isolated temporary `AssemblyState`
        WITHOUT mutating `WarmSceneSession` or `SceneRevisionStore` (`N04`).
        """
        t0 = time.perf_counter()
        try:
            recon = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return self._evaluate_reconstruction_summary(scene_id, recon, foundation_policy, t0)

    def _build_candidate_warm_session(self, scene_id: str, mpd_text: str) -> WarmSceneSession:
        recon = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
        submodels = sorted({lf.definition_block for lf in recon.leaves if lf.definition_block})
        step_cnt = max(
            1, sum(1 for ln in recon.stamped_mpd_text.splitlines() if ln.strip().upper() == "0 STEP") + 1
        )
        exposure_map = (
            compute_core_skin_exposure_map(recon.assembly, recon.stamped_mpd_text)
            if recon.assembly.num_parts > 0
            else {}
        )
        non_empty_valid = (
            len(recon.leaves) > 0 and not recon.has_errors and int(recon.assembly.num_parts) == len(recon.leaves)
        )
        return WarmSceneSession(
            scene_id=scene_id,
            stamped_mpd_text=recon.stamped_mpd_text,
            scene_revision=recon.scene_revision,
            assembly=recon.assembly,
            total_mpd_leaves=len(recon.leaves),
            reconstruction_valid=non_empty_valid,
            leaf_ids_in_order=recon.leaf_ids_in_order,
            tb_iids_in_order=recon.tb_iids_in_order,
            unknown_leaf_ids=recon.unknown_leaf_ids,
            off_grid_leaf_ids=recon.off_grid_leaf_ids,
            colliding_leaf_ids=recon.colliding_leaf_ids,
            submodel_names=tuple(submodels),
            step_count=step_cnt,
            core_skin_exposure_map=exposure_map,
        )

    def _evaluate_warm_session(
        self, sess: WarmSceneSession, foundation_policy: FoundationPolicySpec, t0: float
    ) -> Dict[str, Any]:
        sess.last_touched_s = time.time()
        if sess.total_mpd_leaves == 0 or not sess.reconstruction_valid:
            c_state = (
                "EMPTY_SCENE"
                if (
                    sess.total_mpd_leaves == 0
                    and not sess.unknown_leaf_ids
                    and not sess.off_grid_leaf_ids
                    and not sess.colliding_leaf_ids
                )
                else "INVALID_SCENE_GEOMETRY"
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            omitted = list(sess.unknown_leaf_ids) + list(sess.off_grid_leaf_ids) + list(sess.colliding_leaf_ids)
            return {
                "scene_id": sess.scene_id,
                "scene_revision": sess.scene_revision,
                "foundation_policy": foundation_policy.value,
                "certification_state": c_state,
                "reconstruction_valid": False,
                "is_stable": False,
                "safety_margin": 0.0,
                "peak_utilization": 0.0,
                "max_utilization": 0.0,
                "utilization_available": False,
                "num_parts": int(sess.assembly.num_parts),
                "total_mpd_leaves": sess.total_mpd_leaves,
                "collision_skips": len(sess.colliding_leaf_ids),
                "colliding_leaf_ids": list(sess.colliding_leaf_ids),
                "unknown_leaf_ids": list(sess.unknown_leaf_ids),
                "off_grid_leaf_ids": list(sess.off_grid_leaf_ids),
                "omitted_leaf_ids": omitted,
                "pose_warnings": list(sess.off_grid_leaf_ids),
                "utilization_by_instance_id": {},
                "core_skin_exposure_map": sess.core_skin_exposure_map,
                "elapsed_ms": elapsed_ms,
            }

        pol_key = foundation_policy.to_kernel_value()
        with sess.trial_lock:
            eq = sess.eq_cache_by_policy.get(pol_key)
            if eq is None:
                kernel = self._get_kernel()
                eq = self._adapter.evaluate_warm_equilibrium(
                    sess.assembly, foundation_policy=pol_key, kernel=kernel
                )
                sess.eq_cache_by_policy[pol_key] = eq

        tb_to_leaf = dict(zip(sess.tb_iids_in_order, sess.leaf_ids_in_order))
        patch_utils = getattr(eq, "patch_utilizations", None) or {}
        contact_utils = getattr(eq, "contact_utilizations", None) or {}
        has_solver_utils = bool(patch_utils or contact_utils)
        util_by_inst: Dict[str, float] = {lid: 0.0 for lid in sess.leaf_ids_in_order} if has_solver_utils else {}

        if has_solver_utils:
            for k_p, u_val in patch_utils.items():
                if isinstance(k_p, tuple):
                    for tiid in k_p:
                        if tiid in tb_to_leaf:
                            lid = tb_to_leaf[tiid]
                            util_by_inst[lid] = round(max(util_by_inst.get(lid, 0.0), float(u_val)), 4)
            for edge_k, u_val in contact_utils.items():
                if isinstance(edge_k, tuple) and len(edge_k) == 2:
                    for gport in edge_k:
                        if isinstance(gport, tuple) and len(gport) >= 1 and gport[0] in tb_to_leaf:
                            lid = tb_to_leaf[gport[0]]
                            util_by_inst[lid] = round(max(util_by_inst.get(lid, 0.0), float(u_val)), 4)

        peak_u = round(float(getattr(eq, "peak_utilization", getattr(eq, "max_utilization", 0.0))), 4)
        s_margin = round(float(getattr(eq, "safety_margin", 1.0 - peak_u)), 4)
        c_state = "CERTIFIED_STABLE" if eq.is_stable else "UNSTABLE"
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return {
            "scene_id": sess.scene_id,
            "scene_revision": sess.scene_revision,
            "foundation_policy": foundation_policy.value,
            "certification_state": c_state,
            "reconstruction_valid": True,
            "is_stable": bool(eq.is_stable),
            "safety_margin": s_margin,
            "peak_utilization": peak_u,
            "max_utilization": peak_u,
            "utilization_available": has_solver_utils,
            "num_parts": int(sess.assembly.num_parts),
            "total_mpd_leaves": sess.total_mpd_leaves,
            "collision_skips": 0,
            "colliding_leaf_ids": [],
            "unknown_leaf_ids": [],
            "off_grid_leaf_ids": [],
            "omitted_leaf_ids": [],
            "pose_warnings": [],
            "utilization_by_instance_id": util_by_inst,
            "core_skin_exposure_map": sess.core_skin_exposure_map,
            "elapsed_ms": elapsed_ms,
        }

    def sync_scene(
        self,
        scene_id: str,
        mpd_text: str,
        foundation_policy: FoundationPolicySpec,
        expected_base_revision: str,
    ) -> Dict[str, Any]:
        """
        Two-phase transactional scene + warm-physics sync (`W2.1`, `A03`):
          - Phase 1 (unlocked): Reconstruct `mpd_text`, compute exposure map & equilibrium on a local
            `candidate_session` without mutating `SceneRevisionStore` or `self._sessions`.
          - Phase 2 (under `scene_lock(scene_id)`): Atomically CAS `SceneRevisionStore` against mandatory
            `expected_base_revision` and publish `self._sessions[scene_id] = candidate_session` ONLY on CAS success.
        """
        if not isinstance(expected_base_revision, str) or not expected_base_revision.strip():
            raise HTTPException(
                status_code=422,
                detail="expected_base_revision is required ('EXPECT_SCENE_ABSENT' or active 'rev-...' token).",
            )

        t0 = time.perf_counter()
        try:
            recon = reconstruct_assembly_from_mpd_strict(mpd_text, allow_empty_scene=True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        submodels = sorted({lf.definition_block for lf in recon.leaves if lf.definition_block})
        step_cnt = max(
            1, sum(1 for ln in recon.stamped_mpd_text.splitlines() if ln.strip().upper() == "0 STEP") + 1
        )
        exposure_map = (
            compute_core_skin_exposure_map(recon.assembly, recon.stamped_mpd_text)
            if recon.assembly.num_parts > 0
            else {}
        )
        non_empty_valid = (
            len(recon.leaves) > 0 and not recon.has_errors and int(recon.assembly.num_parts) == len(recon.leaves)
        )

        candidate_sess = WarmSceneSession(
            scene_id=scene_id,
            stamped_mpd_text=recon.stamped_mpd_text,
            scene_revision=recon.scene_revision,
            assembly=recon.assembly,
            total_mpd_leaves=len(recon.leaves),
            reconstruction_valid=non_empty_valid,
            leaf_ids_in_order=recon.leaf_ids_in_order,
            tb_iids_in_order=recon.tb_iids_in_order,
            unknown_leaf_ids=recon.unknown_leaf_ids,
            off_grid_leaf_ids=recon.off_grid_leaf_ids,
            colliding_leaf_ids=recon.colliding_leaf_ids,
            submodel_names=tuple(submodels),
            step_count=step_cnt,
            core_skin_exposure_map=exposure_map,
        )
        cert_summary = self._evaluate_warm_session(candidate_sess, foundation_policy, t0)

        authoritative_rev = recon.scene_revision
        with self._scene_lock(scene_id):
            if self.revision_store is not None:
                if not recon.has_errors:
                    ok_cas, cur_or_new = self.revision_store.commit_if_revision_matches(
                        scene_id=scene_id,
                        expected_base_revision=expected_base_revision,
                        new_mpd_text=recon.stamped_mpd_text,
                        new_sidecar_json=recon.sidecar_json,
                        allow_initial_if_absent=False,
                    )
                    if not ok_cas:
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "error": "STALE_SYNC_REVISION_CONFLICT",
                                "message": (
                                    f"STALE_SYNC_REVISION_CONFLICT for scene {scene_id!r}: "
                                    f"expected {expected_base_revision!r}, authoritative revision is {cur_or_new!r}."
                                ),
                                "current_scene_revision": cur_or_new,
                            },
                        )
                    authoritative_rev = cur_or_new
                else:
                    cur_rev = self.revision_store.get_current_revision(scene_id)
                    cas_valid = (
                        expected_base_revision in ABSENT_SCENE_TOKENS
                        if cur_rev is None
                        else expected_base_revision == cur_rev
                    )
                    if not cas_valid:
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "error": "STALE_SYNC_REVISION_CONFLICT",
                                "message": (
                                    f"STALE_SYNC_REVISION_CONFLICT for scene {scene_id!r}: "
                                    f"expected {expected_base_revision!r}, authoritative revision is {cur_rev or 'SCENE_NOT_FOUND'!r}."
                                ),
                                "current_scene_revision": cur_rev or "SCENE_NOT_FOUND",
                            },
                        )
                    authoritative_rev = cur_rev or "EXPECT_SCENE_ABSENT"
            else:
                with self._lock:
                    existing_sess = self._sessions.get(scene_id)
                if existing_sess is None:
                    if expected_base_revision not in ABSENT_SCENE_TOKENS:
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "error": "STALE_SYNC_REVISION_CONFLICT",
                                "message": f"Expected {expected_base_revision!r}, but scene {scene_id!r} is absent.",
                                "current_scene_revision": "SCENE_NOT_FOUND",
                            },
                        )
                elif expected_base_revision != existing_sess.scene_revision:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "error": "STALE_SYNC_REVISION_CONFLICT",
                            "message": (
                                f"Expected {expected_base_revision!r}, current warm revision is {existing_sess.scene_revision!r}."
                            ),
                            "current_scene_revision": existing_sess.scene_revision,
                        },
                    )

            with self._lock:
                self._sessions[scene_id] = candidate_sess
                self._evict_stale_sessions_locked()

        cert_summary["sync_elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        cert_summary["stamped_mpd_text"] = recon.stamped_mpd_text
        cert_summary["scene_revision"] = recon.scene_revision
        cert_summary["authoritative_scene_revision"] = authoritative_rev
        cert_summary["submodels"] = list(candidate_sess.submodel_names)
        cert_summary["step_count"] = step_cnt
        cert_summary["collision_skips"] = len(recon.colliding_leaf_ids)
        return cert_summary

    def certify_scene(self, scene_id: str, foundation_policy: FoundationPolicySpec) -> Dict[str, Any]:
        t0 = time.perf_counter()
        sess = self.get_session(scene_id)
        if sess is None:
            raise KeyError(f"Unknown warm session scene_id={scene_id!r}; call /sync first.")
        return self._evaluate_warm_session(sess, foundation_policy, t0)

    def constrain_snap_candidates(self, scene_id: str, req: ConstrainSnapRequest) -> Dict[str, Any]:
        from topo_brick.interface.brick_catalog import is_known_part_id

        t0 = time.perf_counter()
        sess = self.get_session(scene_id)
        if sess is None:
            raise KeyError(f"Unknown warm session scene_id={scene_id!r}; call /sync first.")
        sess.last_touched_s = time.time()

        pid = req.part_id.lower().strip()
        if not is_known_part_id(pid):
            raise ValueError(f"Unknown part_id {pid!r}")

        if not sess.reconstruction_valid or sess.total_mpd_leaves == 0:
            return {
                "scene_id": scene_id,
                "part_id": pid,
                "base_scene_valid": False,
                "candidates": [],
                "active_port_count": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        kernel = self._get_kernel()
        pol_key = req.foundation_policy.to_kernel_value()

        with sess.trial_lock:
            state = sess.assembly
            eq_base = sess.eq_cache_by_policy.get(pol_key)
            if eq_base is None:
                eq_base = self._adapter.evaluate_warm_equilibrium(
                    state, foundation_policy=pol_key, kernel=kernel
                )
                sess.eq_cache_by_policy[pol_key] = eq_base
            base_stable = bool(eq_base.is_stable)
            candidates, active_port_count = self._adapter.constrain_port_snap(
                state=state,
                part_id=pid,
                color_id=int(req.color_id),
                near_pos_ldu=req.near_pos_ldu,
                max_candidates=int(req.max_candidates),
                require_solver_eval=bool(req.require_solver_eval),
                foundation_policy_str=pol_key,
                base_stable=base_stable,
                kernel=kernel,
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "scene_id": scene_id,
            "part_id": pid,
            "base_scene_valid": True,
            "candidates": candidates,
            "active_port_count": active_port_count,
            "elapsed_ms": elapsed_ms,
        }


def _get_session_mgr(request_or_ws: Request | WebSocket) -> StudioPhysicsSessionManager:
    mgr = getattr(request_or_ws.app.state, "session_manager", None)
    return mgr if mgr is not None else SESSION_MANAGER


def _get_auth_mgr(ws: WebSocket) -> StudioAuthManager:
    auth_mgr = getattr(ws.app.state, "auth_manager", None)
    if isinstance(auth_mgr, StudioAuthManager):
        return auth_mgr
    return StudioAuthManager(
        auth_token=getattr(ws.app.state, "auth_token", None),
        allow_lan=bool(getattr(ws.app.state, "allow_lan", False)),
    )


SESSION_MANAGER = StudioPhysicsSessionManager()


@router.get("/{scene_id}/state")
def get_scene_state_endpoint(scene_id: str, request: Request) -> Dict[str, Any]:
    mgr = _get_session_mgr(request)
    if mgr.revision_store is not None:
        cur = mgr.revision_store.get_scene(scene_id)
        if cur is not None:
            return {
                "scene_id": scene_id,
                "exists": True,
                "scene_revision": cur[0],
                "stamped_mpd_text": cur[1],
            }
    sess = mgr.get_session(scene_id)
    if sess is not None:
        return {
            "scene_id": scene_id,
            "exists": True,
            "scene_revision": sess.scene_revision,
            "stamped_mpd_text": sess.stamped_mpd_text,
        }
    return {
        "scene_id": scene_id,
        "exists": False,
        "scene_revision": EXPECT_SCENE_ABSENT,
        "stamped_mpd_text": None,
    }


@router.post("/{scene_id}/validate-trial")
def validate_trial_scene_endpoint(
    scene_id: str, req: ValidateTrialRequest, request: Request
) -> Dict[str, Any]:
    return _get_session_mgr(request).validate_trial_scene(scene_id, req.mpd_text, req.foundation_policy)


@router.post("/{scene_id}/sync")
def sync_scene_endpoint(scene_id: str, req: SyncSceneRequest, request: Request) -> Dict[str, Any]:
    return _get_session_mgr(request).sync_scene(
        scene_id,
        req.mpd_text,
        req.foundation_policy,
        expected_base_revision=req.expected_base_revision,
    )


@router.post("/{scene_id}/certify")
def certify_scene_endpoint(scene_id: str, req: CertifySceneRequest, request: Request) -> Dict[str, Any]:
    try:
        return _get_session_mgr(request).certify_scene(scene_id, req.foundation_policy)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{scene_id}/constrain")
def constrain_scene_endpoint(scene_id: str, req: ConstrainSnapRequest, request: Request) -> Dict[str, Any]:
    try:
        return _get_session_mgr(request).constrain_snap_candidates(scene_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.websocket("/{scene_id}/live")
async def websocket_live_session(websocket: WebSocket, scene_id: str) -> None:
    # N08 & N09: Exact parsed-hostname Origin check & Session Cookie / Bearer verification BEFORE accept()!
    auth_mgr = _get_auth_mgr(websocket)
    if not auth_mgr.is_ws_authorized(websocket):
        await websocket.close(code=1008)
        return

    mgr = _get_session_mgr(websocket)
    scene_lock = mgr.get_scene_async_lock(scene_id)
    await websocket.accept()
    try:
        while True:
            msg = await websocket.receive_json()
            op = str(msg.get("op", "")).lower()
            try:
                async with scene_lock:
                    if op == "sync":
                        fp = FoundationPolicySpec(msg.get("foundation_policy", "CLUTCHED_BASEPLATE"))
                        exp_rev = msg.get("expected_base_revision")
                        res = await asyncio.to_thread(
                            mgr.sync_scene, scene_id, str(msg.get("mpd_text", "")), fp, exp_rev
                        )
                    elif op == "validate_trial":
                        fp = FoundationPolicySpec(msg.get("foundation_policy", "CLUTCHED_BASEPLATE"))
                        res = await asyncio.to_thread(
                            mgr.validate_trial_scene, scene_id, str(msg.get("mpd_text", "")), fp
                        )
                    elif op == "certify":
                        fp = FoundationPolicySpec(msg.get("foundation_policy", "CLUTCHED_BASEPLATE"))
                        res = await asyncio.to_thread(mgr.certify_scene, scene_id, fp)
                    elif op == "constrain":
                        creq = ConstrainSnapRequest.model_validate(msg.get("params", {}))
                        res = await asyncio.to_thread(mgr.constrain_snap_candidates, scene_id, creq)
                    elif op == "ping":
                        res = {"pong": True}
                    else:
                        res = {"error": f"Unknown WebSocket op {op!r}"}
            except Exception as exc:
                res = {"error": f"{type(exc).__name__}: {exc}"}
            await websocket.send_json({"op": op, "result": res})
    except WebSocketDisconnect:
        return
    finally:
        _ = is_allowed_origin
