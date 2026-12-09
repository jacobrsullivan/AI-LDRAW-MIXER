"""Shared helpers across `mixer_architect.workflows` (`V1.1`–`V1.4`)."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Sequence, Tuple

from mixer_architect.contracts import ImportedEditEvidence, ImportedEditKind
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.scene_reconstructor import (
    StrictSceneReconstruction,
    reconstruct_assembly_from_mpd_strict,
)


def call_final_artifact_gate(**kwargs: Any) -> Any:
    """
    Resolve `verify_and_seal_final_artifact` through `mixer_architect.full_orchestrator` so test
    harnesses monkeypatching `full_orchestrator.verify_and_seal_final_artifact` intercept every workflow.
    """
    import mixer_architect.full_orchestrator as fo

    return fo.verify_and_seal_final_artifact(**kwargs)


def compute_core_skin_exposure_map(assembly: object, stamped_mpd_text: str) -> Dict[str, str]:
    """
    Map persistent `brick_instance_id`s in `stamped_mpd_text` to `"EXTERIOR_SKIN"` vs. `"OCCLUDED_CORE"`
    via `topo_brick`'s `classify_part_surface_exposure`.
    """
    try:
        from mixer_architect.kernel_adapter import KernelCapabilityAdapter

        leaves, _ = parse_mpd_world_instances(stamped_mpd_text)
        parts_list = list(getattr(assembly, "placed_parts", {}).items())
        if not parts_list or not leaves:
            return {}
        exp_by_iid = KernelCapabilityAdapter().classify_surface_exposure(assembly)
        core_iids = {iid for iid, exp in exp_by_iid.items() if exp.is_occluded_core}
        out: Dict[str, str] = {}
        for idx, lf in enumerate(leaves):
            if idx < len(parts_list):
                tb_iid = parts_list[idx][0]
                out[lf.brick_instance_id] = "OCCLUDED_CORE" if tb_iid in core_iids else "EXTERIOR_SKIN"
        return out
    except Exception:
        return {}


def detect_requested_landmark_roles(prompt_low: str) -> Tuple[str, ...]:
    roles: List[str] = []
    if any(w in prompt_low for w in ("spire", "cone", "finial", "pinnacle", "smokestack")):
        roles.append("FINIAL_SPIRE_CONE")
    if any(w in prompt_low for w in ("dome", "cupola", "radome", "dish")):
        roles.append("DOME_ROOF_CAP")
    if any(w in prompt_low for w in ("flag", "banner", "pennant")):
        roles.append("CLIP_FLAG_BANNER")
    if any(w in prompt_low for w in ("antenna", "mast", "pole", "torch", "beacon")):
        roles.append("BAR_POLE_ANTENNA")
    if any(w in prompt_low for w in ("window", "lattice", "casement")):
        roles.append("WINDOW_FRAME_LATTICE")
    if any(w in prompt_low for w in ("door", "portcullis", "grille")):
        roles.append("DOOR_PORTCULLIS")
    if any(w in prompt_low for w in ("masonry", "brickwork", "palisade")):
        roles.append("TEXTURED_MASONRY_BRICK")
    if any(w in prompt_low for w in ("hinge", "hatch", "solar", "mount")):
        roles.append("HINGED_PANEL_MOUNT")
    return tuple(roles)


def split_mpd_blocks(mpd_text: str) -> List[Tuple[str, List[str]]]:
    """Split an `.mpd` string into `[(file_name, lines_including_header_and_nofile), ...]`, or `[('', lines)]` if flat."""
    lines = mpd_text.splitlines()
    blocks: List[Tuple[str, List[str]]] = []
    cur_name: str | None = None
    cur_lines: List[str] = []
    for ln in lines:
        s = ln.strip()
        if s.upper().startswith("0 FILE "):
            if cur_name is not None and cur_lines:
                blocks.append((cur_name, cur_lines))
            cur_name = s[7:].strip()
            cur_lines = [ln]
        elif cur_name is not None:
            cur_lines.append(ln)
            if s.upper() == "0 NOFILE":
                blocks.append((cur_name, cur_lines))
                cur_name = None
                cur_lines = []
    if cur_name is not None and cur_lines:
        blocks.append((cur_name, cur_lines))
    if not blocks:
        return [("", lines)]
    return blocks


def build_imported_edit_evidence(
    *,
    edit_kind: ImportedEditKind,
    before_rec: StrictSceneReconstruction,
    after_mpd_text: str,
    delta_tb_iid_steps: Sequence[Tuple[int, ...]],
) -> ImportedEditEvidence:
    after_rec = reconstruct_assembly_from_mpd_strict(after_mpd_text, pos_tol_ldu=0.05, rot_tol=1e-3)
    before_ids = set(before_rec.leaf_ids_in_order)
    after_ids = set(after_rec.leaf_ids_in_order)
    retained = tuple(sorted(before_ids & after_ids))
    removed = tuple(sorted(before_ids - after_ids))
    added = tuple(sorted(after_ids - before_ids))
    before_sha = hashlib.sha256(before_rec.stamped_mpd_text.encode("utf-8")).hexdigest()
    return ImportedEditEvidence(
        edit_kind=edit_kind,
        before_mpd_text=before_rec.stamped_mpd_text,
        before_mpd_sha256=before_sha,
        retained_instance_ids=retained,
        removed_instance_ids=removed,
        added_instance_ids=added,
        delta_tb_iid_steps=tuple(tuple(int(x) for x in grp) for grp in delta_tb_iid_steps),
    )
