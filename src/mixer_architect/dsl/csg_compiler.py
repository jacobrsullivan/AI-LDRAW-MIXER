"""
Bounded Exact `manifold3d` CSG Compiler for `BrickSceneDSL` (`Route A` / `dsl/csg_compiler.py`).

Compiles declarative `BrickSceneDSL` JSON ASTs into:
  - Per-submodel and merged whole-scene watertight LDU meshes `(verts_ldu, faces, vertex_srgb)`,
  - Exact `1:1` LDU-aligned `AdaptiveSurfaceTarget` (`occ_5x5x2`, `occ_5x5x6`) and `SparseTiledTargetField`
    (bypassing `from_triangle_mesh`'s bounding-box rescaling so `1 stud == 20 LDU` is exact!),
  - `TargetBundle` (`MPDSubmodelGraph` separated from physical `AttachmentInterfaceSpec`s,
    `LandmarkSlotSpec`s, and conservative stepped `ArchOpening` `LDUBox` clearance exclusions).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import time
from typing import Dict, List, Optional, Sequence, Tuple
import manifold3d as m3d
import numpy as np

from mixer_architect.contracts import (
    AttachmentInterfaceSpec,
    BRICK_COURSE_LDU,
    LandmarkSlotSpec,
    LDUBoxModel,
    MAX_CSG_FACETS_PER_SUBMODEL,
    MPDSubmodelGraph,
    STUD_LDU,
    SubmodelDefinitionSpec,
    SubmodelInstanceNode,
    TargetBundle,
    plates_to_ldu,
    studs_to_ldu,
)
from mixer_architect.dsl.schema import (
    BrickSceneDSL,
    ConeRoofOp,
    CrenellationRingOp,
    CutoutAST,
    CylindricalShellOp,
    GableRoofOp,
    HollowCylinderOp,
    HollowRectWallOp,
    LeafPrimitiveAST,
    RectOpeningCutout,
    SolidBoxOp,
    SteppedPlinthOp,
    WedgeSlopeOp,
    expand_symmetry_primitives,
)


@dataclass(frozen=True, slots=True)
class OpeningPassageSpec:
    opening_id: str
    owner_instance_id: str
    passage_axis: str  # "X" or "Y"
    world_corridor_box_ldu: LDUBoxModel
    min_clear_width_ldu: int
    min_clear_height_ldu: int


@dataclass(frozen=True, slots=True)
class CompiledSubmodelCSG:
    instance_id: str
    definition_name: str
    world_origin_ldu: Tuple[int, int, int]
    is_pre_hollowed: bool
    manifold: m3d.Manifold
    verts_world_ldu: np.ndarray
    faces: np.ndarray
    vertex_srgb: np.ndarray
    bounds_world_ldu: LDUBoxModel
    volume_ldu3: float
    surface_area_ldu2: float
    num_components: int
    color_verts_world_ldu: Optional[np.ndarray] = None
    color_srgb: Optional[np.ndarray] = None


@dataclass(frozen=True, slots=True)
class CompiledSceneArtifacts:
    dsl: BrickSceneDSL
    target_bundle: TargetBundle
    submodels: Tuple[CompiledSubmodelCSG, ...]
    merged_verts_ldu: np.ndarray
    merged_faces: np.ndarray
    merged_vertex_srgb: np.ndarray
    openings: Tuple[OpeningPassageSpec, ...]
    compile_ms: float
    merged_color_verts_ldu: Optional[np.ndarray] = None
    merged_color_srgb: Optional[np.ndarray] = None


def _points_in_primitive_local(p: LeafPrimitiveAST, pts_local: np.ndarray, eps: float = 1.0) -> np.ndarray:
    """Exact 3D `(X, Y, Z)` containment mask in submodel-local LDU coordinates (`X1.3`, zero Z-slab bleed)."""
    if pts_local.shape[0] == 0:
        return np.zeros((0,), dtype=bool)
    x = pts_local[:, 0]
    y = pts_local[:, 1]
    z = pts_local[:, 2]

    if isinstance(p, SolidBoxOp):
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        x1 = x0 + float(studs_to_ldu(p.nx_studs))
        y1 = y0 + float(studs_to_ldu(p.ny_studs))
        z1 = z0 + float(plates_to_ldu(p.height_plates))
        return (x >= x0 - eps) & (x <= x1 + eps) & (y >= y0 - eps) & (y <= y1 + eps) & (z >= z0 - eps) & (z <= z1 + eps)

    if isinstance(p, HollowRectWallOp):
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        dx, dy, dz = float(studs_to_ldu(p.nx_studs)), float(studs_to_ldu(p.ny_studs)), float(plates_to_ldu(p.height_plates))
        w = float(studs_to_ldu(p.wall_studs))
        in_outer = (x >= x0 - eps) & (x <= x0 + dx + eps) & (y >= y0 - eps) & (y <= y0 + dy + eps) & (z >= z0 - eps) & (z <= z0 + dz + eps)
        in_hole = (x > x0 + w + eps) & (x < x0 + dx - w - eps) & (y > y0 + w + eps) & (y < y0 + dy - w - eps)
        return in_outer & (~in_hole)

    if isinstance(p, HollowCylinderOp):
        r_out = 0.5 * float(studs_to_ldu(p.diameter_studs))
        r_in = max(10.0, r_out - float(studs_to_ldu(p.wall_studs)))
        cx = float(studs_to_ldu(p.x0_studs)) + r_out
        cy = float(studs_to_ldu(p.y0_studs)) + r_out
        z0 = float(plates_to_ldu(p.z0_plates))
        z1 = z0 + float(plates_to_ldu(p.height_plates))
        rad = np.hypot(x - cx, y - cy)
        has_hole = (r_out - float(studs_to_ldu(p.wall_studs))) >= 10.0
        in_r = (rad <= r_out + eps) & ((rad >= r_in - eps) if has_hole else True)
        return (z >= z0 - eps) & (z <= z1 + eps) & in_r

    if isinstance(p, GableRoofOp):
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        dx, dy, dz = float(studs_to_ldu(p.nx_studs)), float(studs_to_ldu(p.ny_studs)), float(plates_to_ldu(p.height_plates))
        in_box = (x >= x0 - eps) & (x <= x0 + dx + eps) & (y >= y0 - eps) & (y <= y0 + dy + eps) & (z >= z0 - eps)
        if p.ridge_axis == "X":
            span = max(1.0, 0.5 * dy)
            z_cap = z0 + dz * np.maximum(0.0, 1.0 - np.abs((y - y0) - 0.5 * dy) / span)
        else:
            span = max(1.0, 0.5 * dx)
            z_cap = z0 + dz * np.maximum(0.0, 1.0 - np.abs((x - x0) - 0.5 * dx) / span)
        return in_box & (z <= z_cap + eps)

    if isinstance(p, ConeRoofOp):
        r_base = 0.5 * float(studs_to_ldu(p.diameter_studs))
        cx = float(studs_to_ldu(p.x0_studs)) + r_base
        cy = float(studs_to_ldu(p.y0_studs)) + r_base
        z0 = float(plates_to_ldu(p.z0_plates))
        dz = max(1.0, float(plates_to_ldu(p.height_plates)))
        in_z = (z >= z0 - eps) & (z <= z0 + dz + eps)
        t_z = np.clip((z - z0) / dz, 0.0, 1.0)
        if p.shape == "PYRAMID":
            half_w = r_base * (1.0 - t_z) + 1.5
            return in_z & (np.abs(x - cx) <= half_w + eps) & (np.abs(y - cy) <= half_w + eps)
        r_cap = r_base * (1.0 - t_z) + 2.0
        return in_z & (np.hypot(x - cx, y - cy) <= r_cap + eps)

    if isinstance(p, CrenellationRingOp):
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        dx, dy, dz = float(studs_to_ldu(p.nx_studs)), float(studs_to_ldu(p.ny_studs)), float(plates_to_ldu(p.height_plates))
        w = float(studs_to_ldu(p.wall_studs))
        in_outer = (x >= x0 - eps) & (x <= x0 + dx + eps) & (y >= y0 - eps) & (y <= y0 + dy + eps) & (z >= z0 - eps) & (z <= z0 + dz + eps)
        in_hole = (x > x0 + w + eps) & (x < x0 + dx - w - eps) & (y > y0 + w + eps) & (y < y0 + dy - w - eps)
        return in_outer & (~in_hole)

    if isinstance(p, SteppedPlinthOp):
        acc = np.zeros((pts_local.shape[0],), dtype=bool)
        for t_idx in range(p.tiers):
            inset = t_idx * p.step_studs
            nx_t = p.nx_studs - 2 * inset
            ny_t = p.ny_studs - 2 * inset
            if nx_t < 2 or ny_t < 2:
                break
            tx0 = float(studs_to_ldu(p.x0_studs + inset))
            ty0 = float(studs_to_ldu(p.y0_studs + inset))
            tz0 = float(plates_to_ldu(p.z0_plates + t_idx * p.tier_height_plates))
            tx1 = tx0 + float(studs_to_ldu(nx_t))
            ty1 = ty0 + float(studs_to_ldu(ny_t))
            tz1 = tz0 + float(plates_to_ldu(p.tier_height_plates))
            acc |= (x >= tx0 - eps) & (x <= tx1 + eps) & (y >= ty0 - eps) & (y <= ty1 + eps) & (z >= tz0 - eps) & (z <= tz1 + eps)
        return acc

    if isinstance(p, WedgeSlopeOp):
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        dx = max(1.0, float(studs_to_ldu(p.nx_studs)))
        dy = max(1.0, float(studs_to_ldu(p.ny_studs)))
        dz = float(plates_to_ldu(p.height_plates))
        in_box = (x >= x0 - eps) & (x <= x0 + dx + eps) & (y >= y0 - eps) & (y <= y0 + dy + eps) & (z >= z0 - eps)
        if p.slope_dir == "+X":
            z_cap = z0 + dz * np.clip((x - x0) / dx, 0.0, 1.0)
        elif p.slope_dir == "-X":
            z_cap = z0 + dz * np.clip(1.0 - (x - x0) / dx, 0.0, 1.0)
        elif p.slope_dir == "+Y":
            z_cap = z0 + dz * np.clip((y - y0) / dy, 0.0, 1.0)
        else:
            z_cap = z0 + dz * np.clip(1.0 - (y - y0) / dy, 0.0, 1.0)
        return in_box & (z <= z_cap + eps)

    if isinstance(p, CylindricalShellOp):
        r_out = 0.5 * float(studs_to_ldu(p.diameter_studs))
        x0, y0, z0 = float(studs_to_ldu(p.x0_studs)), float(studs_to_ldu(p.y0_studs)), float(plates_to_ldu(p.z0_plates))
        if p.axis == "Z":
            dz = float(plates_to_ldu(p.height_plates))
            return (z >= z0 - eps) & (z <= z0 + dz + eps) & (np.hypot(x - (x0 + r_out), y - (y0 + r_out)) <= r_out + eps)
        length = float(studs_to_ldu(p.length_studs))
        if p.axis == "X":
            in_cyl = (x >= x0 - eps) & (x <= x0 + length + eps) & (np.hypot(y - (y0 + r_out), z - (z0 + r_out)) <= r_out + eps)
            in_cradle = (
                (p.wall_studs == 0)
                & (x >= x0 - eps)
                & (x <= x0 + length + eps)
                & (y >= y0 + 0.5 * r_out - eps)
                & (y <= y0 + 1.5 * r_out + eps)
                & (z >= max(0.0, z0 - 1.0) - eps)
                & (z <= z0 + r_out + eps)
            )
            return in_cyl | in_cradle
        in_cyl = (y >= y0 - eps) & (y <= y0 + length + eps) & (np.hypot(x - (x0 + r_out), z - (z0 + r_out)) <= r_out + eps)
        in_cradle = (
            (p.wall_studs == 0)
            & (y >= y0 - eps)
            & (y <= y0 + length + eps)
            & (x >= x0 + 0.5 * r_out - eps)
            & (x <= x0 + 1.5 * r_out + eps)
            & (z >= max(0.0, z0 - 1.0) - eps)
            & (z <= z0 + r_out + eps)
        )
        return in_cyl | in_cradle

    return np.zeros((pts_local.shape[0],), dtype=bool)


def _primitive_local_bounds(p: LeafPrimitiveAST) -> Tuple[float, float, float, float, float, float]:
    """Return conservative `(xmin, ymin, zmin, xmax, ymax, zmax)` in submodel-local LDU."""
    x0 = float(studs_to_ldu(p.x0_studs))
    y0 = float(studs_to_ldu(p.y0_studs))
    z0 = float(plates_to_ldu(p.z0_plates))
    if isinstance(p, (HollowCylinderOp, ConeRoofOp)):
        d = float(studs_to_ldu(p.diameter_studs))
        return (x0, y0, z0, x0 + d, y0 + d, z0 + float(plates_to_ldu(p.height_plates)))
    if isinstance(p, SteppedPlinthOp):
        return (
            x0,
            y0,
            z0,
            x0 + float(studs_to_ldu(p.nx_studs)),
            y0 + float(studs_to_ldu(p.ny_studs)),
            z0 + float(plates_to_ldu(p.tiers * p.tier_height_plates)),
        )
    if isinstance(p, CylindricalShellOp):
        d = float(studs_to_ldu(p.diameter_studs))
        if p.axis == "Z":
            return (x0, y0, z0, x0 + d, y0 + d, z0 + float(plates_to_ldu(p.height_plates)))
        length = float(studs_to_ldu(p.length_studs))
        if p.axis == "X":
            return (x0, y0, max(0.0, z0 - 1.0), x0 + length, y0 + d, z0 + d)
        return (x0, y0, max(0.0, z0 - 1.0), x0 + d, y0 + length, z0 + d)
    return (
        x0,
        y0,
        z0,
        x0 + float(studs_to_ldu(p.nx_studs)),
        y0 + float(studs_to_ldu(p.ny_studs)),
        z0 + float(plates_to_ldu(p.height_plates)),
    )


def _make_box_manifold(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float) -> m3d.Manifold:
    return m3d.Manifold.cube((float(dx), float(dy), float(dz)), False).translate((float(x0), float(y0), float(z0)))


def _make_prism_gable_manifold(
    x0: float, y0: float, z0: float, dx: float, dy: float, dz: float, ridge_axis: str
) -> m3d.Manifold:
    if ridge_axis == "X":
        # Triangular profile in (Y, Z) extruded along +X by dx:
        # rotate X +90 -> (u, -w, v), then rotate Z +90 -> (w, u, v) in [0..dx] x [0..dy] x [0..dz]
        cross = np.array([[0.0, 0.0], [dy, 0.0], [0.5 * dy, dz]], dtype=np.float64)
        ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dx))
        return ext.rotate((90.0, 0.0, 0.0)).rotate((0.0, 0.0, 90.0)).translate((float(x0), float(y0), float(z0)))
    else:
        # Triangular profile in (X, Z) extruded along +Y by dy:
        # rotate X +90 -> (u, -w, v) in [0..dx] x [-dy..0] x [0..dz], then translate Y by +dy
        cross = np.array([[0.0, 0.0], [dx, 0.0], [0.5 * dx, dz]], dtype=np.float64)
        ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dy))
        return ext.rotate((90.0, 0.0, 0.0)).translate((float(x0), float(y0 + dy), float(z0)))


def _make_wedge_manifold(
    x0: float, y0: float, z0: float, dx: float, dy: float, dz: float, slope_dir: str
) -> m3d.Manifold:
    if slope_dir == "+X":
        # Low at x=0, rises to dz at x=dx; extruded along +Y by dy
        cross = np.array([[0.0, 0.0], [dx, 0.0], [dx, dz]], dtype=np.float64)
        ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dy))
        return ext.rotate((90.0, 0.0, 0.0)).translate((float(x0), float(y0 + dy), float(z0)))
    if slope_dir == "-X":
        # High dz at x=0, tapers to 0 at x=dx; extruded along +Y by dy
        cross = np.array([[0.0, 0.0], [dx, 0.0], [0.0, dz]], dtype=np.float64)
        ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dy))
        return ext.rotate((90.0, 0.0, 0.0)).translate((float(x0), float(y0 + dy), float(z0)))
    if slope_dir == "+Y":
        # Low at y=0, rises to dz at y=dy; extruded along +X by dx
        cross = np.array([[0.0, 0.0], [dy, 0.0], [dy, dz]], dtype=np.float64)
        ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dx))
        return ext.rotate((90.0, 0.0, 0.0)).rotate((0.0, 0.0, 90.0)).translate((float(x0), float(y0), float(z0)))
    # "-Y": High dz at y=0, tapers to 0 at y=dy; extruded along +X by dx
    cross = np.array([[0.0, 0.0], [dy, 0.0], [0.0, dz]], dtype=np.float64)
    ext = m3d.Manifold.extrude(m3d.CrossSection([cross]), float(dx))
    return ext.rotate((90.0, 0.0, 0.0)).rotate((0.0, 0.0, 90.0)).translate((float(x0), float(y0), float(z0)))


def _compile_primitive_local(p: LeafPrimitiveAST) -> m3d.Manifold:
    if isinstance(p, SolidBoxOp):
        return _make_box_manifold(
            studs_to_ldu(p.x0_studs),
            studs_to_ldu(p.y0_studs),
            plates_to_ldu(p.z0_plates),
            studs_to_ldu(p.nx_studs),
            studs_to_ldu(p.ny_studs),
            plates_to_ldu(p.height_plates),
        )
    if isinstance(p, HollowRectWallOp):
        x0 = studs_to_ldu(p.x0_studs)
        y0 = studs_to_ldu(p.y0_studs)
        z0 = plates_to_ldu(p.z0_plates)
        dx = studs_to_ldu(p.nx_studs)
        dy = studs_to_ldu(p.ny_studs)
        dz = plates_to_ldu(p.height_plates)
        w = studs_to_ldu(p.wall_studs)
        outer = _make_box_manifold(x0, y0, z0, dx, dy, dz)
        inner = _make_box_manifold(x0 + w, y0 + w, z0 - 1.0, dx - 2 * w, dy - 2 * w, dz + 2.0)
        return outer - inner
    if isinstance(p, HollowCylinderOp):
        r_out = 0.5 * studs_to_ldu(p.diameter_studs)
        r_in = max(10.0, r_out - studs_to_ldu(p.wall_studs))
        cx = studs_to_ldu(p.x0_studs) + r_out
        cy = studs_to_ldu(p.y0_studs) + r_out
        z0 = float(plates_to_ldu(p.z0_plates))
        dz = float(plates_to_ldu(p.height_plates))
        outer = m3d.Manifold.cylinder(dz, r_out, r_out, p.segments, False).translate((cx, cy, z0))
        if r_out - studs_to_ldu(p.wall_studs) >= 10.0:
            inner = m3d.Manifold.cylinder(dz + 2.0, r_in, r_in, p.segments, False).translate(
                (cx, cy, z0 - 1.0)
            )
            return outer - inner
        return outer
    if isinstance(p, GableRoofOp):
        return _make_prism_gable_manifold(
            studs_to_ldu(p.x0_studs),
            studs_to_ldu(p.y0_studs),
            plates_to_ldu(p.z0_plates),
            studs_to_ldu(p.nx_studs),
            studs_to_ldu(p.ny_studs),
            plates_to_ldu(p.height_plates),
            p.ridge_axis,
        )
    if isinstance(p, ConeRoofOp):
        r_base = 0.5 * studs_to_ldu(p.diameter_studs)
        cx = studs_to_ldu(p.x0_studs) + r_base
        cy = studs_to_ldu(p.y0_studs) + r_base
        z0 = float(plates_to_ldu(p.z0_plates))
        dz = float(plates_to_ldu(p.height_plates))
        segs = 4 if p.shape == "PYRAMID" else p.segments
        rot_deg = 45.0 if p.shape == "PYRAMID" else 0.0
        # Use r_base * sqrt(2) for 4-sided pyramid inscribed/circumscribed square alignment
        eff_r = r_base * math.sqrt(2.0) if p.shape == "PYRAMID" else r_base
        cone = m3d.Manifold.cylinder(dz, eff_r, 2.0, segs, False)
        if rot_deg != 0.0:
            cone = cone.rotate((0.0, 0.0, rot_deg))
        return cone.translate((cx, cy, z0))
    if isinstance(p, CrenellationRingOp):
        x0 = studs_to_ldu(p.x0_studs)
        y0 = studs_to_ldu(p.y0_studs)
        z0 = plates_to_ldu(p.z0_plates)
        dz = plates_to_ldu(p.height_plates)
        w = studs_to_ldu(p.wall_studs)
        period = p.merlon_studs + p.gap_studs
        merlons: List[m3d.Manifold] = []
        for ix in range(0, p.nx_studs, period):
            mw = min(p.merlon_studs, p.nx_studs - ix)
            merlons.append(_make_box_manifold(x0 + ix * 20, y0, z0, mw * 20, w, dz))
            merlons.append(_make_box_manifold(x0 + ix * 20, y0 + (p.ny_studs - p.wall_studs) * 20, z0, mw * 20, w, dz))
        for iy in range(p.wall_studs, p.ny_studs - p.wall_studs, period):
            mw = min(p.merlon_studs, (p.ny_studs - p.wall_studs) - iy)
            if mw > 0:
                merlons.append(_make_box_manifold(x0, y0 + iy * 20, z0, w, mw * 20, dz))
                merlons.append(_make_box_manifold(x0 + (p.nx_studs - p.wall_studs) * 20, y0 + iy * 20, z0, w, mw * 20, dz))
        return m3d.Manifold.batch_boolean(merlons, m3d.OpType.Add) if merlons else m3d.Manifold()
    if isinstance(p, SteppedPlinthOp):
        tiers: List[m3d.Manifold] = []
        for t_idx in range(p.tiers):
            inset = t_idx * p.step_studs
            nx_t = p.nx_studs - 2 * inset
            ny_t = p.ny_studs - 2 * inset
            if nx_t < 2 or ny_t < 2:
                break
            tiers.append(
                _make_box_manifold(
                    studs_to_ldu(p.x0_studs + inset),
                    studs_to_ldu(p.y0_studs + inset),
                    plates_to_ldu(p.z0_plates + t_idx * p.tier_height_plates),
                    studs_to_ldu(nx_t),
                    studs_to_ldu(ny_t),
                    plates_to_ldu(p.tier_height_plates),
                )
            )
        return m3d.Manifold.batch_boolean(tiers, m3d.OpType.Add)
    if isinstance(p, WedgeSlopeOp):
        return _make_wedge_manifold(
            studs_to_ldu(p.x0_studs),
            studs_to_ldu(p.y0_studs),
            plates_to_ldu(p.z0_plates),
            studs_to_ldu(p.nx_studs),
            studs_to_ldu(p.ny_studs),
            plates_to_ldu(p.height_plates),
            p.slope_dir,
        )
    if isinstance(p, CylindricalShellOp):
        r_out = 0.5 * studs_to_ldu(p.diameter_studs)
        w_ldu = studs_to_ldu(p.wall_studs)
        x0 = float(studs_to_ldu(p.x0_studs))
        y0 = float(studs_to_ldu(p.y0_studs))
        z0 = float(plates_to_ldu(p.z0_plates))
        if p.axis == "Z":
            length = float(plates_to_ldu(p.height_plates))
            outer = m3d.Manifold.cylinder(length, r_out, r_out, p.segments, False)
            if p.wall_studs > 0 and (r_out - w_ldu) >= 10.0:
                inner = m3d.Manifold.cylinder(length + 2.0, r_out - w_ldu, r_out - w_ldu, p.segments, False).translate(
                    (0.0, 0.0, -1.0)
                )
                outer = outer - inner
            return outer.translate((x0 + r_out, y0 + r_out, z0))
        length = float(studs_to_ldu(p.length_studs))
        outer = m3d.Manifold.cylinder(length, r_out, r_out, p.segments, False)
        if p.wall_studs > 0 and (r_out - w_ldu) >= 10.0:
            inner = m3d.Manifold.cylinder(length + 2.0, r_out - w_ldu, r_out - w_ldu, p.segments, False).translate(
                (0.0, 0.0, -1.0)
            )
            outer = outer - inner
        if p.axis == "X":
            # Cylinder along +Z -> rotate Y +90 -> cylinder along +X, plus grounded saddle cradle from z0..z0+r_out
            cyl_m = outer.rotate((0.0, 90.0, 0.0)).translate((x0, y0 + r_out, z0 + r_out))
            if p.wall_studs == 0:
                cradle = _make_box_manifold(x0, y0 + 0.25 * (2.0 * r_out), max(0.0, z0 - 1.0), length, r_out, r_out + 1.0)
                return cyl_m + cradle
            return cyl_m
        # axis == "Y": rotate X -90 -> cylinder along +Y, plus grounded saddle cradle
        cyl_m = outer.rotate((-90.0, 0.0, 0.0)).translate((x0 + r_out, y0, z0 + r_out))
        if p.wall_studs == 0:
            cradle = _make_box_manifold(x0 + 0.25 * (2.0 * r_out), y0, max(0.0, z0 - 1.0), r_out, length, r_out + 1.0)
            return cyl_m + cradle
        return cyl_m
    raise ValueError(f"Unsupported primitive AST: {p!r}")


def _compile_cutout_and_exclusions_local(
    c: CutoutAST, origin_w: Tuple[int, int, int], owner_id: str
) -> Tuple[m3d.Manifold, List[LDUBoxModel], OpeningPassageSpec]:
    ox, oy, oz = origin_w
    x0 = studs_to_ldu(c.x0_studs)
    y0 = studs_to_ldu(c.y0_studs)
    dx = studs_to_ldu(c.nx_studs)
    dy = studs_to_ldu(c.ny_studs)
    z0 = plates_to_ldu(c.z0_plates)

    # Overshoot along passage axis by 2 LDU for clean boolean CSG subtraction
    pad_x = 2.0 if c.passage_axis == "X" else 0.0
    pad_y = 2.0 if c.passage_axis == "Y" else 0.0

    if isinstance(c, RectOpeningCutout):
        dz = plates_to_ldu(c.height_plates)
        cut_m = _make_box_manifold(x0 - pad_x, y0 - pad_y, z0 - 1.0, dx + 2 * pad_x, dy + 2 * pad_y, dz + 1.0)
        box_w = LDUBoxModel(
            xmin=ox + x0,
            ymin=oy + y0,
            zmin=oz + z0,
            xmax=ox + x0 + dx,
            ymax=oy + y0 + dy,
            zmax=oz + z0 + dz,
        )
        width_ldu = dy if c.passage_axis == "X" else dx
        passage = OpeningPassageSpec(
            opening_id=c.id,
            owner_instance_id=owner_id,
            passage_axis=c.passage_axis,
            world_corridor_box_ldu=box_w,
            min_clear_width_ldu=min(40, width_ldu),
            min_clear_height_ldu=min(48, dz),
        )
        return cut_m, [box_w], passage

    # ArchOpeningCutout: rectangular lower corridor + curved arch crown + stepped interior exclusions
    dz_spring = plates_to_ldu(c.spring_plates)
    dz_crown = plates_to_ldu(c.crown_plates)
    rise = dz_crown - dz_spring
    rect_m = _make_box_manifold(x0 - pad_x, y0 - pad_y, z0 - 1.0, dx + 2 * pad_x, dy + 2 * pad_y, dz_spring + 1.0)

    span = dy if c.passage_axis == "X" else dx
    half_span = 0.5 * float(span)
    # Build smooth arch extrude profile
    n_arc = 12
    arc_pts = [[0.0, 0.0], [float(span), 0.0]]
    for k in range(n_arc + 1):
        theta = math.pi * float(k) / float(n_arc)
        u = half_span + half_span * math.cos(theta)
        v = float(rise) * math.sin(theta)
        arc_pts.append([u, v])
    # Deduplicate & order CCW
    poly = [[0.0, 0.0], [float(span), 0.0]] + [
        [half_span + half_span * math.cos(math.pi * k / n_arc), float(rise) * math.sin(math.pi * k / n_arc)]
        for k in range(1, n_arc)
    ]
    cs_poly = m3d.CrossSection([np.asarray(poly, dtype=np.float64)])
    if c.passage_axis == "Y":
        len_y = float(dy + 2 * pad_y)
        ext = m3d.Manifold.extrude(cs_poly, len_y)
        arch_top_m = ext.rotate((90.0, 0.0, 0.0)).translate((float(x0), float(y0 - pad_y + len_y), float(z0 + dz_spring)))
    else:
        len_x = float(dx + 2 * pad_x)
        ext = m3d.Manifold.extrude(cs_poly, len_x)
        arch_top_m = (
            ext.rotate((90.0, 0.0, 0.0))
            .rotate((0.0, 0.0, 90.0))
            .translate((float(x0 - pad_x), float(y0), float(z0 + dz_spring)))
        )

    cut_m = rect_m + arch_top_m

    # Conservative stepped interior LDUBox exclusions: full width up to spring_plates, inset by 1 stud in crown
    exclusions: List[LDUBoxModel] = [
        LDUBoxModel(
            xmin=ox + x0,
            ymin=oy + y0,
            zmin=oz + z0,
            xmax=ox + x0 + dx,
            ymax=oy + y0 + dy,
            zmax=oz + z0 + dz_spring,
        )
    ]
    if span >= 60 and rise >= 8:
        if c.passage_axis == "Y":
            exclusions.append(
                LDUBoxModel(
                    xmin=ox + x0 + 20,
                    ymin=oy + y0,
                    zmin=oz + z0 + dz_spring,
                    xmax=ox + x0 + dx - 20,
                    ymax=oy + y0 + dy,
                    zmax=oz + z0 + dz_crown,
                )
            )
        else:
            exclusions.append(
                LDUBoxModel(
                    xmin=ox + x0,
                    ymin=oy + y0 + 20,
                    zmin=oz + z0 + dz_spring,
                    xmax=ox + x0 + dx,
                    ymax=oy + y0 + dy - 20,
                    zmax=oz + z0 + dz_crown,
                )
            )

    passage = OpeningPassageSpec(
        opening_id=c.id,
        owner_instance_id=owner_id,
        passage_axis=c.passage_axis,
        world_corridor_box_ldu=exclusions[0],
        min_clear_width_ldu=min(40, span),
        min_clear_height_ldu=min(48, dz_spring),
    )
    return cut_m, exclusions, passage


def compile_brick_scene_dsl(dsl: BrickSceneDSL) -> CompiledSceneArtifacts:
    """Compile a validated `BrickSceneDSL` into watertight LDU CSG artifacts and `TargetBundle`."""
    t0 = time.perf_counter()
    world_origins = dsl.resolve_world_origins_ldu()
    compiled_subs: List[CompiledSubmodelCSG] = []
    all_exclusions: List[LDUBoxModel] = []
    all_openings: List[OpeningPassageSpec] = []
    all_landmarks: List[LandmarkSlotSpec] = []
    defs_seen: Dict[str, SubmodelDefinitionSpec] = {}
    inst_nodes: List[SubmodelInstanceNode] = []

    merged_verts_list: List[np.ndarray] = []
    merged_faces_list: List[np.ndarray] = []
    merged_srgb_list: List[np.ndarray] = []
    merged_color_verts_list: List[np.ndarray] = []
    merged_color_srgb_list: List[np.ndarray] = []
    v_offset = 0

    for sub in dsl.submodels:
        ox, oy, oz = world_origins[sub.instance_id]
        leaf_prims = expand_symmetry_primitives(sub.primitives)
        prim_manifolds = [_compile_primitive_local(p) for p in leaf_prims]
        body_m = (
            m3d.Manifold.batch_boolean(prim_manifolds, m3d.OpType.Add)
            if len(prim_manifolds) > 1
            else prim_manifolds[0]
        )

        for c in sub.cutouts:
            cut_m, ex_boxes, pass_spec = _compile_cutout_and_exclusions_local(c, (ox, oy, oz), sub.instance_id)
            body_m = body_m - cut_m
            all_exclusions.extend(ex_boxes)
            all_openings.append(pass_spec)

        world_m = body_m.translate((float(ox), float(oy), float(oz)))
        mesh = world_m.to_mesh()
        verts_w = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
        faces = np.asarray(mesh.tri_verts, dtype=np.int32)
        if faces.shape[0] > MAX_CSG_FACETS_PER_SUBMODEL:
            raise ValueError(
                f"Submodel {sub.instance_id!r} facet count ({faces.shape[0]}) exceeds limit ({MAX_CSG_FACETS_PER_SUBMODEL})."
            )
        if verts_w.shape[0] == 0 or faces.shape[0] == 0:
            raise ValueError(f"Submodel {sub.instance_id!r} compiled to an empty mesh.")

        # X1.3: Exact 3D `(X, Y, Z)` per-primitive color assignment + dense 3D lattice color samples
        verts_loc = verts_w - np.array([[float(ox), float(oy), float(oz)]], dtype=np.float64)
        v_srgb = np.tile(np.asarray(sub.target_srgb, dtype=np.float64), (verts_w.shape[0], 1))
        for p in leaf_prims:
            eff_rgb = np.asarray(p.target_srgb if p.target_srgb is not None else sub.target_srgb, dtype=np.float64)
            mask_v = _points_in_primitive_local(p, verts_loc, eps=1.0)
            if np.any(mask_v):
                v_srgb[mask_v] = eff_rgb

        # Build dense `10x10x8 LDU` interior/surface color cloud so long box/fuselage bricks always find
        # local `inside` samples rather than falling back to distant boolean-corner vertices!
        p_bounds = [_primitive_local_bounds(p) for p in leaf_prims]
        lx0 = min(b[0] for b in p_bounds)
        ly0 = min(b[1] for b in p_bounds)
        lz0 = min(b[2] for b in p_bounds)
        lx1 = max(b[3] for b in p_bounds)
        ly1 = max(b[4] for b in p_bounds)
        lz1 = max(b[5] for b in p_bounds)
        step_xy = max(10.0, round(max(lx1 - lx0, ly1 - ly0) / 36.0, 1))
        step_z = max(8.0, round((lz1 - lz0) / 28.0, 1))
        gx_c = np.arange(lx0 + 5.0, max(lx0 + 5.1, lx1), step_xy, dtype=np.float64)
        gy_c = np.arange(ly0 + 5.0, max(ly0 + 5.1, ly1), step_xy, dtype=np.float64)
        gz_c = np.arange(lz0 + 4.0, max(lz0 + 4.1, lz1), step_z, dtype=np.float64)
        xx, yy, zz = np.meshgrid(gx_c, gy_c, gz_c, indexing="ij")
        cand_loc = np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])
        cand_rgb = np.zeros((cand_loc.shape[0], 3), dtype=np.float64)
        cand_valid = np.zeros((cand_loc.shape[0],), dtype=bool)
        for p in leaf_prims:
            eff_rgb = np.asarray(p.target_srgb if p.target_srgb is not None else sub.target_srgb, dtype=np.float64)
            m_c = _points_in_primitive_local(p, cand_loc, eps=0.5)
            if np.any(m_c):
                cand_rgb[m_c] = eff_rgb
                cand_valid |= m_c
        if np.any(cand_valid):
            col_verts_w = np.vstack(
                [
                    verts_w,
                    cand_loc[cand_valid] + np.array([[float(ox), float(oy), float(oz)]], dtype=np.float64),
                ]
            )
            col_srgb_w = np.vstack([v_srgb, cand_rgb[cand_valid]])
        else:
            col_verts_w = verts_w
            col_srgb_w = v_srgb

        vmin = np.floor(np.min(verts_w, axis=0)).astype(int)
        vmax = np.ceil(np.max(verts_w, axis=0)).astype(int)
        b_box = LDUBoxModel(
            xmin=int(vmin[0]),
            ymin=int(vmin[1]),
            zmin=int(vmin[2]),
            xmax=max(int(vmin[0]) + 1, int(vmax[0])),
            ymax=max(int(vmin[1]) + 1, int(vmax[1])),
            zmax=max(int(vmin[2]) + 1, int(vmax[2])),
        )
        n_comp = len(world_m.decompose())

        compiled_subs.append(
            CompiledSubmodelCSG(
                instance_id=sub.instance_id,
                definition_name=sub.definition_name,
                world_origin_ldu=(ox, oy, oz),
                is_pre_hollowed=sub.is_pre_hollowed,
                manifold=world_m,
                verts_world_ldu=verts_w,
                faces=faces,
                vertex_srgb=v_srgb,
                bounds_world_ldu=b_box,
                volume_ldu3=float(world_m.volume()),
                surface_area_ldu2=float(world_m.surface_area()),
                num_components=n_comp,
                color_verts_world_ldu=col_verts_w,
                color_srgb=col_srgb_w,
            )
        )

        merged_verts_list.append(verts_w)
        merged_faces_list.append(faces + v_offset)
        merged_srgb_list.append(v_srgb)
        merged_color_verts_list.append(col_verts_w)
        merged_color_srgb_list.append(col_srgb_w)
        v_offset += verts_w.shape[0]

        if sub.definition_name not in defs_seen:
            defs_seen[sub.definition_name] = SubmodelDefinitionSpec(
                definition_name=sub.definition_name,
                is_pre_hollowed=sub.is_pre_hollowed,
                semantic_role=sub.semantic_role,
                target_srgb=sub.target_srgb,
            )
        inst_nodes.append(
            SubmodelInstanceNode(
                submodel_instance_id=sub.instance_id,
                definition_name=sub.definition_name,
                parent_submodel_instance_id=sub.anchor_to.instance_id if sub.anchor_to is not None else None,
                world_offset_ldu=(ox, oy, oz),
                rot_id=0,
            )
        )

        # Resolve landmarks in world LDU (`X1.4`: tight ±4 LDU XY box on `.apex_center` / `.apex_top` so
        # `topo_brick`'s ±12 LDU expansion spans ±16 LDU — capturing only exact center or ±10 LDU nearest studs!)
        local_anchors = dsl.compute_local_anchors_ldu(sub)
        for lm in sub.landmarks:
            if lm.anchor_to not in local_anchors:
                raise ValueError(f"Landmark {lm.id!r} references unknown anchor {lm.anchor_to!r} on {sub.instance_id!r}.")
            lax, lay, laz = local_anchors[lm.anchor_to]
            wx, wy, wz = ox + lax, oy + lay, oz + laz
            cx0, cy0, cz0, cx1, cy1, cz1 = lm.clearance_box_ldu
            is_centered_apex = lm.anchor_to.endswith((".apex_center", ".apex_top"))
            xy_half = 4 if is_centered_apex else 20
            all_landmarks.append(
                LandmarkSlotSpec(
                    slot_id=f"{sub.instance_id}:{lm.id}",
                    owner_instance_id=sub.instance_id,
                    role=lm.role,
                    anchor_box_ldu=LDUBoxModel(
                        xmin=wx - xy_half,
                        ymin=wy - xy_half,
                        zmin=max(0, wz - 24),
                        xmax=wx + xy_half,
                        ymax=wy + xy_half,
                        zmax=wz + 16,
                    ),
                    clearance_box_ldu=LDUBoxModel(
                        xmin=wx + cx0, ymin=wy + cy0, zmin=wz + cz0, xmax=wx + cx1, ymax=wy + cy1, zmax=wz + cz1
                    ),
                    preferred_color_id=lm.preferred_color_id,
                )
            )

    sub_by_id = {cs.instance_id: cs for cs in compiled_subs}
    iface_specs: List[AttachmentInterfaceSpec] = []
    for iface in dsl.interfaces:
        up = sub_by_id[iface.upper].bounds_world_ldu
        lo = sub_by_id[iface.lower].bounds_world_ldu
        ix0 = max(up.xmin, lo.xmin)
        iy0 = max(up.ymin, lo.ymin)
        ix1 = min(up.xmax, lo.xmax)
        iy1 = min(up.ymax, lo.ymax)
        iz = up.zmin
        if ix1 <= ix0 or iy1 <= iy0:
            # Emit nominal 1-LDU box so sanity_filter reports the exact missing contact cleanly
            ib = LDUBoxModel(xmin=up.xmin, ymin=up.ymin, zmin=iz - 4, xmax=up.xmin + 1, ymax=up.ymin + 1, zmax=iz + 4)
        else:
            ib = LDUBoxModel(xmin=ix0, ymin=iy0, zmin=max(0, iz - 8), xmax=ix1, ymax=iy1, zmax=iz + 8)
        iface_specs.append(
            AttachmentInterfaceSpec(
                source_instance_id=iface.upper,
                target_instance_id=iface.lower,
                interface_box_ldu=ib,
                connector_family=iface.family,
                support_role=iface.support_role,
                min_mated_studs=iface.min_mated_studs,
                suppress_studless_cap=iface.suppress_studless_cap,
            )
        )

    merged_v = np.vstack(merged_verts_list)
    merged_f = np.vstack(merged_faces_list)
    merged_c = np.vstack(merged_srgb_list)
    merged_col_v = np.vstack(merged_color_verts_list)
    merged_col_c = np.vstack(merged_color_srgb_list)

    g_min = np.floor(np.min(merged_v, axis=0)).astype(int)
    g_max = np.ceil(np.max(merged_v, axis=0)).astype(int)
    scene_bounds = LDUBoxModel(
        xmin=int(g_min[0]),
        ymin=int(g_min[1]),
        zmin=int(g_min[2]),
        xmax=int(g_max[0]),
        ymax=int(g_max[1]),
        zmax=int(g_max[2]),
    )
    tot_vol = int(round(sum(cs.volume_ldu3 for cs in compiled_subs)))
    tot_area = float(sum(cs.surface_area_ldu2 for cs in compiled_subs))

    geom_hash = hashlib.sha256()
    geom_hash.update(np.round(merged_v, 3).tobytes())
    geom_hash.update(merged_f.tobytes())

    bundle = TargetBundle(
        bundle_id=f"bundle-{geom_hash.hexdigest()[:12]}",
        bounds_ldu=scene_bounds,
        surface_area_ldu2=tot_area,
        solid_envelope_volume_ldu3=max(1, tot_vol),
        mpd_submodel_graph=MPDSubmodelGraph(definitions=tuple(defs_seen.values()), instances=tuple(inst_nodes)),
        attachment_interfaces=tuple(iface_specs),
        landmark_slots=tuple(all_landmarks),
        clearance_exclusions_ldu=tuple(all_exclusions),
        semantic_region_roles={s.instance_id: s.semantic_role for s in dsl.submodels},
        geometry_sha256=geom_hash.hexdigest(),
    )

    return CompiledSceneArtifacts(
        dsl=dsl,
        target_bundle=bundle,
        submodels=tuple(compiled_subs),
        merged_verts_ldu=merged_v,
        merged_faces=merged_f,
        merged_vertex_srgb=merged_c,
        openings=tuple(all_openings),
        compile_ms=(time.perf_counter() - t0) * 1000.0,
        merged_color_verts_ldu=merged_col_v,
        merged_color_srgb=merged_col_c,
    )


def build_exact_ldu_adaptive_target(
    verts_ldu: np.ndarray,
    faces: np.ndarray,
    clearance_boxes: Sequence[LDUBoxModel] = (),
):
    """
    Rasterize `(verts_ldu, faces)` already expressed in `+Z`-up LDU at **exact 1.0 LDU scale**
    into `topo_brick`'s `(AdaptiveSurfaceTarget, SparseTiledTargetField, shift_xy_ldu)`.
    """
    from topo_brick import AdaptiveSurfaceTarget, LDUBox, TargetShapeBoxes

    vmin = np.min(verts_ldu, axis=0)
    # Snap XY shift to integer multiples of 20 LDU so stud alignment is preserved!
    sx = int(math.floor(float(vmin[0]) / float(STUD_LDU))) * STUD_LDU
    sy = int(math.floor(float(vmin[1]) / float(STUD_LDU))) * STUD_LDU
    v_shifted = verts_ldu.copy()
    v_shifted[:, 0] -= float(sx)
    v_shifted[:, 1] -= float(sy)
    v_shifted[:, 2] = np.maximum(0.0, v_shifted[:, 2])

    vmax = np.max(v_shifted, axis=0)
    nx_s = max(2, int(math.ceil(float(vmax[0]) / float(STUD_LDU))))
    ny_s = max(2, int(math.ceil(float(vmax[1]) / float(STUD_LDU))))
    nz_c = max(2, int(math.ceil(float(vmax[2]) / float(BRICK_COURSE_LDU))))

    # Anchor synthetic bounding corners at (0,0,0) and (20*nx_s, 20*ny_s, 24*nz_c)?
    # Better: call from_triangle_mesh with exact span match by computing exact voxel ray-cast!
    # Wait: AdaptiveSurfaceTarget.from_triangle_mesh scales by min(max_xy*20/span_xy, max_z*24/span_z).
    # If span_xy == max_xy*20 and span_z == max_z*24, scale == 1.0! Or we rasterize directly into
    # AdaptiveSurfaceTarget at exact 1:1 LDU without any scale distortion!
    t0 = time.perf_counter()
    gx, gy, gz2, gz6 = 4 * nx_s, 4 * ny_s, 12 * nz_c, 4 * nz_c
    occ2 = np.zeros((gx, gy, gz2), dtype=bool)
    occ6 = np.zeros((gx, gy, gz6), dtype=bool)

    tri = v_shifted[faces]
    t_min = np.min(tri, axis=1)
    t_max = np.max(tri, axis=1)
    fn_raw = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    fn_norm = np.maximum(np.linalg.norm(fn_raw, axis=1, keepdims=True), 1e-12)
    inward_eps = -1e-3 * (fn_raw / fn_norm)
    pts_surf = np.vstack(
        [
            0.998 * tri[:, 0] + 0.001 * tri[:, 1] + 0.001 * tri[:, 2] + inward_eps,
            0.001 * tri[:, 0] + 0.998 * tri[:, 1] + 0.001 * tri[:, 2] + inward_eps,
            0.001 * tri[:, 0] + 0.001 * tri[:, 1] + 0.998 * tri[:, 2] + inward_eps,
            np.mean(tri, axis=1) + inward_eps,
        ]
    )
    ix_s = np.clip((pts_surf[:, 0] // 5.0).astype(np.int32), 0, gx - 1)
    iy_s = np.clip((pts_surf[:, 1] // 5.0).astype(np.int32), 0, gy - 1)
    iz2_s = np.clip((pts_surf[:, 2] // 2.0).astype(np.int32), 0, gz2 - 1)
    iz6_s = np.clip((pts_surf[:, 2] // 6.0).astype(np.int32), 0, gz6 - 1)
    occ2[ix_s, iy_s, iz2_s] = True
    occ6[ix_s, iy_s, iz6_s] = True

    p0 = tri[:, 0]
    e1 = tri[:, 1] - p0
    e2 = tri[:, 2] - p0
    det_yz = e1[:, 1] * e2[:, 2] - e1[:, 2] * e2[:, 1]
    non_deg = np.abs(det_yz) > 1e-8
    p0_nd, e1_nd, e2_nd = p0[non_deg], e1[non_deg], e2[non_deg]
    inv_det = 1.0 / det_yz[non_deg]
    ymin_nd, ymax_nd = t_min[non_deg, 1], t_max[non_deg, 1]
    zmin_nd, zmax_nd = t_min[non_deg, 2], t_max[non_deg, 2]

    xs_grid = np.arange(gx, dtype=np.float64) * 5.0 + 2.5
    zc2_vec = np.arange(gz2, dtype=np.float64)[:, None] * 2.0 + 1.037
    zc6_vec = np.arange(gz6, dtype=np.float64)[:, None] * 6.0 + 3.073
    for iy in range(gy):
        yc = iy * 5.0 + 2.537
        cand_y = np.nonzero((ymin_nd <= yc) & (yc <= ymax_nd))[0]
        if cand_y.size == 0:
            continue
        p0_y, e1_y, e2_y, id_y = p0_nd[cand_y], e1_nd[cand_y], e2_nd[cand_y], inv_det[cand_y]
        zmin_y, zmax_y = zmin_nd[cand_y], zmax_nd[cand_y]
        dy_y = yc - p0_y[:, 1]

        in_z2 = (zmin_y[None, :] <= zc2_vec) & (zc2_vec <= zmax_y[None, :])
        dz2 = zc2_vec - p0_y[None, :, 2]
        u2 = (dy_y[None, :] * e2_y[None, :, 2] - dz2 * e2_y[None, :, 1]) * id_y[None, :]
        v2 = (e1_y[None, :, 1] * dz2 - e1_y[None, :, 2] * dy_y[None, :]) * id_y[None, :]
        hit2 = in_z2 & (u2 >= 0.0) & (v2 >= 0.0) & (u2 + v2 <= 1.0)
        for iz2 in np.nonzero(np.any(hit2, axis=1))[0]:
            h_loc = hit2[iz2]
            x_hits = np.sort(p0_y[h_loc, 0] + u2[iz2, h_loc] * e1_y[h_loc, 0] + v2[iz2, h_loc] * e2_y[h_loc, 0])
            dedup_x: List[float] = []
            for xh in x_hits:
                if not dedup_x or abs(float(xh) - dedup_x[-1]) > 1e-3:
                    dedup_x.append(float(xh))
            if len(dedup_x) >= 2 and len(dedup_x) % 2 == 0:
                parity = np.zeros(gx, dtype=np.int32)
                for xh in dedup_x:
                    parity += (xs_grid >= xh).astype(np.int32)
                occ2[parity % 2 == 1, iy, iz2] = True

        in_z6 = (zmin_y[None, :] <= zc6_vec) & (zc6_vec <= zmax_y[None, :])
        dz6 = zc6_vec - p0_y[None, :, 2]
        u6 = (dy_y[None, :] * e2_y[None, :, 2] - dz6 * e2_y[None, :, 1]) * id_y[None, :]
        v6 = (e1_y[None, :, 1] * dz6 - e1_y[None, :, 2] * dy_y[None, :]) * id_y[None, :]
        hit6 = in_z6 & (u6 >= 0.0) & (v6 >= 0.0) & (u6 + v6 <= 1.0)
        for iz6 in np.nonzero(np.any(hit6, axis=1))[0]:
            h_loc6 = hit6[iz6]
            x_hits6 = np.sort(p0_y[h_loc6, 0] + u6[iz6, h_loc6] * e1_y[h_loc6, 0] + v6[iz6, h_loc6] * e2_y[h_loc6, 0])
            dedup_x6: List[float] = []
            for xh in x_hits6:
                if not dedup_x6 or abs(float(xh) - dedup_x6[-1]) > 1e-3:
                    dedup_x6.append(float(xh))
            if len(dedup_x6) >= 2 and len(dedup_x6) % 2 == 0:
                parity6 = np.zeros(gx, dtype=np.int32)
                for xh in dedup_x6:
                    parity6 += (xs_grid >= xh).astype(np.int32)
                occ6[parity6 % 2 == 1, iy, iz6] = True

    forbidden_tb: List[LDUBox] = []
    for cb in clearance_boxes:
        tb_box = LDUBox(
            cb.xmin - sx, cb.ymin - sy, max(0, cb.zmin), cb.xmax - sx, cb.ymax - sy, max(1, cb.zmax)
        )
        forbidden_tb.append(tb_box)
        fx0, fx1 = max(0, tb_box.xmin // 5), min(gx, (tb_box.xmax + 4) // 5)
        fy0, fy1 = max(0, tb_box.ymin // 5), min(gy, (tb_box.ymax + 4) // 5)
        fz2_0, fz2_1 = max(0, tb_box.zmin // 2), min(gz2, (tb_box.zmax + 1) // 2)
        fz6_0, fz6_1 = max(0, tb_box.zmin // 6), min(gz6, (tb_box.zmax + 5) // 6)
        occ2[fx0:fx1, fy0:fy1, fz2_0:fz2_1] = False
        occ6[fx0:fx1, fy0:fy1, fz6_0:fz6_1] = False

    adap = AdaptiveSurfaceTarget(
        nx_studs=nx_s,
        ny_studs=ny_s,
        nz_courses=nz_c,
        occ_5x5x2=occ2,
        occ_5x5x6=occ6,
        mesh_surf_pts=pts_surf[: min(4096, pts_surf.shape[0])],
        rasterize_ms=(time.perf_counter() - t0) * 1000.0,
    )

    # Build coarse 1-plate LDUBox target field for TopoBrickKernel.realize()
    plate_boxes: List[LDUBox] = []
    for ix in range(nx_s):
        for iy in range(ny_s):
            for ip in range(3 * nz_c):
                sub_blk = occ2[4 * ix : 4 * (ix + 1), 4 * iy : 4 * (iy + 1), 4 * ip : 4 * (ip + 1)]
                if int(np.count_nonzero(sub_blk)) >= 24:  # >= 37.5% of a 1x1 plate occupied
                    plate_boxes.append(
                        LDUBox(ix * 20, iy * 20, ip * 8, (ix + 1) * 20, (iy + 1) * 20, (ip + 1) * 8)
                    )
    target_field = TargetShapeBoxes(boxes=tuple(plate_boxes))
    return adap, target_field, v_shifted, tuple(forbidden_tb), (sx, sy)
