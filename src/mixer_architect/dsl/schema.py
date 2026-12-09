"""
Non-Executable Declarative `BrickSceneDSL` Schema, Canonical Integer LDU Anchor Resolution,
and Integer Stud/Plate Rescaling (`FR-3` & `mixer_architect-system-design.md` §3.1).

Security & Determinism Guarantees:
  - Pure Pydantic JSON AST: ZERO `eval()`, `exec()`, or untrusted Python execution.
  - Hard bounds on submodel count, primitive count, and LDU span.
  - Typed `AnchorRefAST` resolves parent->child and roof->landmark attachments in exact integer LDU,
    fixing mixed-unit fractional bugs (such as the `408 LDU` castle roof apex worked example).
"""

from __future__ import annotations

from typing import Dict, List, Literal, Optional, Tuple, Union
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from mixer_architect.contracts import (
    CANONICAL_LANDMARK_ROLES,
    FoundationPolicySpec,
    HalfStudPolicy,
    MAX_DSL_PRIMITIVES,
    MAX_DSL_SPAN_LDU,
    MAX_DSL_SUBMODELS,
    PLATE_LDU,
    STUD_LDU,
    plates_to_ldu,
    studs_to_ldu,
)


class AnchorRefAST(BaseModel):
    """Symbolic attachment reference resolved in exact integer LDU."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    instance_id: Optional[str] = Field(
        default=None,
        description="Target submodel instance_id (omit when referencing a primitive port inside the same submodel).",
    )
    anchor: str = Field(
        description="Named anchor port, e.g. 'nw_corner_wall_top', 'center_top', 'roof.apex_center', 'roof.apex_top'."
    )
    offset_ldu: Tuple[int, int, int] = (0, 0, 0)


# ---------------------------------------------------------------------------
# Declarative Volumetric Primitives (Integer Studs & Plates)
# ---------------------------------------------------------------------------


class SolidBoxOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["SolidBox"] = "SolidBox"
    id: str = "box"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=1, le=64)
    ny_studs: int = Field(ge=1, le=64)
    z0_plates: int = Field(default=0, ge=0, le=240)
    height_plates: int = Field(ge=1, le=180)
    target_srgb: Optional[Tuple[int, int, int]] = None


class HollowRectWallOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["HollowRectWall"] = "HollowRectWall"
    id: str = "wall"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=4, le=64)
    ny_studs: int = Field(ge=4, le=64)
    z0_plates: int = Field(default=0, ge=0, le=240)
    height_plates: int = Field(ge=3, le=180)
    wall_studs: int = Field(default=2, ge=1, le=8)
    target_srgb: Optional[Tuple[int, int, int]] = None

    @model_validator(mode="after")
    def _check_thickness(self) -> "HollowRectWallOp":
        if 2 * self.wall_studs >= min(self.nx_studs, self.ny_studs):
            raise ValueError(
                f"HollowRectWall 2*wall_studs ({2*self.wall_studs}) must be < min(nx, ny) ({min(self.nx_studs, self.ny_studs)})."
            )
        return self


class HollowCylinderOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["HollowCylinder"] = "HollowCylinder"
    id: str = "cyl"
    x0_studs: int = 0
    y0_studs: int = 0
    diameter_studs: int = Field(ge=4, le=48)
    z0_plates: int = Field(default=0, ge=0, le=240)
    height_plates: int = Field(ge=3, le=180)
    wall_studs: int = Field(default=2, ge=1, le=8)
    segments: int = Field(default=16, ge=8, le=32)
    target_srgb: Optional[Tuple[int, int, int]] = None


class GableRoofOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["GableRoof"] = "GableRoof"
    id: str = "roof"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=2, le=64)
    ny_studs: int = Field(ge=2, le=64)
    z0_plates: int = Field(ge=0, le=240)
    height_plates: int = Field(ge=3, le=120)
    ridge_axis: Literal["X", "Y"] = "Y"
    target_srgb: Optional[Tuple[int, int, int]] = None


class ConeRoofOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["ConeRoof"] = "ConeRoof"
    id: str = "roof"
    x0_studs: int = 0
    y0_studs: int = 0
    diameter_studs: int = Field(ge=2, le=48)
    z0_plates: int = Field(ge=0, le=240)
    height_plates: int = Field(ge=3, le=120)
    shape: Literal["CONE", "PYRAMID"] = "CONE"
    segments: int = Field(default=16, ge=4, le=32)
    target_srgb: Optional[Tuple[int, int, int]] = None


class CrenellationRingOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["CrenellationRing"] = "CrenellationRing"
    id: str = "battlements"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=4, le=64)
    ny_studs: int = Field(ge=4, le=64)
    z0_plates: int = Field(ge=0, le=240)
    merlon_studs: int = Field(default=2, ge=1, le=8)
    gap_studs: int = Field(default=2, ge=1, le=8)
    wall_studs: int = Field(default=1, ge=1, le=4)
    height_plates: int = Field(default=3, ge=2, le=12)
    target_srgb: Optional[Tuple[int, int, int]] = None


class SteppedPlinthOp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["SteppedPlinth"] = "SteppedPlinth"
    id: str = "plinth"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=4, le=64)
    ny_studs: int = Field(ge=4, le=64)
    z0_plates: int = Field(default=0, ge=0, le=240)
    tiers: int = Field(default=3, ge=2, le=10)
    step_studs: int = Field(default=1, ge=1, le=6)
    tier_height_plates: int = Field(default=6, ge=2, le=36)
    target_srgb: Optional[Tuple[int, int, int]] = None


class WedgeSlopeOp(BaseModel):
    """Right-triangular sloped ramp/bow/nose/shed wedge rising along `slope_dir`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["WedgeSlope"] = "WedgeSlope"
    id: str = "wedge"
    x0_studs: int = 0
    y0_studs: int = 0
    nx_studs: int = Field(ge=1, le=64)
    ny_studs: int = Field(ge=1, le=64)
    z0_plates: int = Field(default=0, ge=0, le=240)
    height_plates: int = Field(ge=2, le=120)
    slope_dir: Literal["+X", "-X", "+Y", "-Y"] = "+X"
    target_srgb: Optional[Tuple[int, int, int]] = None


class CylindricalShellOp(BaseModel):
    """Vertical or horizontal solid/hollow cylindrical hull, fuselage, boiler, or round tower."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["CylindricalShell"] = "CylindricalShell"
    id: str = "cyl_shell"
    x0_studs: int = 0
    y0_studs: int = 0
    z0_plates: int = Field(default=0, ge=0, le=240)
    diameter_studs: int = Field(ge=2, le=48)
    length_studs: int = Field(default=6, ge=2, le=64)
    height_plates: int = Field(default=12, ge=3, le=180)
    axis: Literal["X", "Y", "Z"] = "Z"
    wall_studs: int = Field(default=0, ge=0, le=8)
    segments: int = Field(default=16, ge=8, le=32)
    target_srgb: Optional[Tuple[int, int, int]] = None


LeafPrimitiveAST = Union[
    SolidBoxOp,
    HollowRectWallOp,
    HollowCylinderOp,
    GableRoofOp,
    ConeRoofOp,
    CrenellationRingOp,
    SteppedPlinthOp,
    WedgeSlopeOp,
    CylindricalShellOp,
]


class SymmetryGroupOp(BaseModel):
    """Bilateral (`MIRROR_X`, `MIRROR_Y`) or radial (`RADIAL_C4`) symmetry group over leaf primitives."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["SymmetryGroup"] = "SymmetryGroup"
    id: str = "sym_group"
    mode: Literal["MIRROR_X", "MIRROR_Y", "RADIAL_C4"] = "MIRROR_X"
    span_x_studs: int = Field(default=16, ge=2, le=64)
    span_y_studs: int = Field(default=16, ge=2, le=64)
    children: Tuple[LeafPrimitiveAST, ...] = Field(min_length=1, max_length=16)


PrimitiveAST = Union[
    SolidBoxOp,
    HollowRectWallOp,
    HollowCylinderOp,
    GableRoofOp,
    ConeRoofOp,
    CrenellationRingOp,
    SteppedPlinthOp,
    WedgeSlopeOp,
    CylindricalShellOp,
    SymmetryGroupOp,
]


def _prim_xy_spans_studs(p: LeafPrimitiveAST) -> Tuple[int, int]:
    if isinstance(p, (HollowCylinderOp, ConeRoofOp)):
        return p.diameter_studs, p.diameter_studs
    if isinstance(p, CylindricalShellOp):
        if p.axis == "X":
            return p.length_studs, p.diameter_studs
        if p.axis == "Y":
            return p.diameter_studs, p.length_studs
        return p.diameter_studs, p.diameter_studs
    return p.nx_studs, p.ny_studs


def expand_symmetry_primitives(prims: Tuple[PrimitiveAST, ...]) -> Tuple[LeafPrimitiveAST, ...]:
    """Deterministically expand `SymmetryGroupOp` instances into concrete leaf primitives."""
    out: List[LeafPrimitiveAST] = []
    for p in prims:
        if not isinstance(p, SymmetryGroupOp):
            out.append(p)
            continue
        for idx_c, ch in enumerate(p.children):
            out.append(ch)
            cnx, cny = _prim_xy_spans_studs(ch)
            if p.mode == "MIRROR_X":
                mx0 = p.span_x_studs - ch.x0_studs - cnx
                if mx0 == ch.x0_studs and not isinstance(ch, WedgeSlopeOp):
                    continue
                upd: Dict[str, object] = {"id": f"{p.id}_{ch.id}_mx{idx_c}", "x0_studs": mx0}
                if isinstance(ch, WedgeSlopeOp):
                    if ch.slope_dir == "+X":
                        upd["slope_dir"] = "-X"
                    elif ch.slope_dir == "-X":
                        upd["slope_dir"] = "+X"
                out.append(ch.model_copy(update=upd))  # type: ignore[arg-type]
            elif p.mode == "MIRROR_Y":
                my0 = p.span_y_studs - ch.y0_studs - cny
                if my0 == ch.y0_studs and not isinstance(ch, WedgeSlopeOp):
                    continue
                upd = {"id": f"{p.id}_{ch.id}_my{idx_c}", "y0_studs": my0}
                if isinstance(ch, WedgeSlopeOp):
                    if ch.slope_dir == "+Y":
                        upd["slope_dir"] = "-Y"
                    elif ch.slope_dir == "-Y":
                        upd["slope_dir"] = "+Y"
                out.append(ch.model_copy(update=upd))  # type: ignore[arg-type]
            elif p.mode == "RADIAL_C4":
                # 90, 180, 270 deg rotations inside [0..span_x_studs] x [0..span_y_studs]
                coords_90 = (p.span_x_studs - ch.y0_studs - cny, ch.x0_studs, cny, cnx)
                coords_180 = (p.span_x_studs - ch.x0_studs - cnx, p.span_y_studs - ch.y0_studs - cny, cnx, cny)
                coords_270 = (ch.y0_studs, p.span_y_studs - ch.x0_studs - cnx, cny, cnx)
                for tag, (rx0, ry0, rnx, rny) in (("r90", coords_90), ("r180", coords_180), ("r270", coords_270)):
                    rupd: Dict[str, object] = {"id": f"{p.id}_{ch.id}_{tag}_{idx_c}", "x0_studs": rx0, "y0_studs": ry0}
                    if hasattr(ch, "nx_studs") and hasattr(ch, "ny_studs"):
                        rupd["nx_studs"] = rnx
                        rupd["ny_studs"] = rny
                    out.append(ch.model_copy(update=rupd))  # type: ignore[arg-type]
    return tuple(out)


# ---------------------------------------------------------------------------
# Declarative Cutouts (Doors, Gates, Arches)
# ---------------------------------------------------------------------------


class RectOpeningCutout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["RectOpening"] = "RectOpening"
    id: str = "doorway"
    x0_studs: int
    y0_studs: int
    nx_studs: int = Field(ge=2, le=32)
    ny_studs: int = Field(ge=1, le=32)
    z0_plates: int = Field(default=0, ge=0, le=240)
    height_plates: int = Field(ge=6, le=120)
    passage_axis: Literal["X", "Y"] = "Y"


class ArchOpeningCutout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    op: Literal["ArchOpening"] = "ArchOpening"
    id: str = "arch_gate"
    x0_studs: int
    y0_studs: int
    nx_studs: int = Field(ge=2, le=32)
    ny_studs: int = Field(ge=1, le=32)
    z0_plates: int = Field(default=0, ge=0, le=240)
    spring_plates: int = Field(ge=3, le=96)
    crown_plates: int = Field(ge=6, le=120)
    passage_axis: Literal["X", "Y"] = "Y"

    @model_validator(mode="after")
    def _validate_arch(self) -> "ArchOpeningCutout":
        if self.crown_plates <= self.spring_plates:
            raise ValueError(
                f"ArchOpening crown_plates ({self.crown_plates}) must exceed spring_plates ({self.spring_plates})."
            )
        return self


CutoutAST = Union[RectOpeningCutout, ArchOpeningCutout]


# ---------------------------------------------------------------------------
# Landmarks, Submodels & Interfaces
# ---------------------------------------------------------------------------


class LandmarkAST(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = "landmark"
    role: str
    anchor_to: str = Field(description="Local anchor port within this submodel, e.g. 'roof.apex_center'.")
    clearance_box_ldu: Tuple[int, int, int, int, int, int] = (-20, -20, 0, 20, 20, 48)
    preferred_color_id: Optional[int] = None

    @model_validator(mode="after")
    def _validate_role(self) -> "LandmarkAST":
        if self.role not in CANONICAL_LANDMARK_ROLES:
            raise ValueError(
                f"Unknown LandmarkAST role {self.role!r}; must be one of {CANONICAL_LANDMARK_ROLES}."
            )
        return self


class SubmodelAST(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    instance_id: str
    definition_name: str
    origin_ldu: Tuple[int, int, int] = (0, 0, 0)
    anchor_to: Optional[AnchorRefAST] = None
    is_pre_hollowed: bool = False
    primitives: Tuple[PrimitiveAST, ...] = Field(min_length=1)
    cutouts: Tuple[CutoutAST, ...] = ()
    landmarks: Tuple[LandmarkAST, ...] = ()
    target_srgb: Tuple[int, int, int] = (160, 165, 169)
    semantic_role: str = "BODY"


class InterfaceAST(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    upper: str
    lower: str
    family: str = "STUD_TUBE"
    support_role: Literal["BEARING", "BRIDGING", "LATERAL_SNOT"] = "BEARING"
    min_mated_studs: int = Field(default=2, ge=1)
    suppress_studless_cap: bool = True


class BrickSceneDSL(BaseModel):
    """Root schema-bounded JSON AST for `Route A` procedural architectural scenes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["2.0"] = "2.0"
    title: str
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE
    half_stud_policy: HalfStudPolicy = HalfStudPolicy.WHOLE_STUD_ONLY
    submodels: Tuple[SubmodelAST, ...] = Field(min_length=1, max_length=MAX_DSL_SUBMODELS)
    interfaces: Tuple[InterfaceAST, ...] = ()
    _selected_macro_id: Optional[str] = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _validate_graph_and_bounds(self) -> "BrickSceneDSL":
        total_prims = sum(len(s.primitives) for s in self.submodels)
        if total_prims > MAX_DSL_PRIMITIVES:
            raise ValueError(f"Total primitives ({total_prims}) exceeds MAX_DSL_PRIMITIVES ({MAX_DSL_PRIMITIVES}).")
        ids = {s.instance_id for s in self.submodels}
        if len(ids) != len(self.submodels):
            raise ValueError("Duplicate submodel instance_id in BrickSceneDSL.")
        by_id = {s.instance_id: s for s in self.submodels}
        for s in self.submodels:
            seen = {s.instance_id}
            cur = s.anchor_to.instance_id if s.anchor_to is not None else None
            while cur is not None:
                if cur not in by_id:
                    raise ValueError(f"Submodel {s.instance_id!r} anchors to unknown {cur!r}.")
                if cur in seen:
                    raise ValueError(f"Cyclic anchor_to chain involving {cur!r}.")
                seen.add(cur)
                cur = by_id[cur].anchor_to.instance_id if by_id[cur].anchor_to is not None else None
        for iface in self.interfaces:
            if iface.upper not in ids or iface.lower not in ids:
                raise ValueError(f"Interface references unknown submodel: {iface}")
        return self

    def compute_local_anchors_ldu(self, sub: SubmodelAST) -> Dict[str, Tuple[int, int, int]]:
        """Compute named integer-LDU anchor ports for `sub` in its local frame."""
        anchors: Dict[str, Tuple[int, int, int]] = {"origin": (0, 0, 0)}
        xs0: List[int] = []
        ys0: List[int] = []
        xs1: List[int] = []
        ys1: List[int] = []
        zs1: List[int] = []
        wall_top_z: Optional[int] = None
        wall_inset_studs: int = 0

        leaf_prims = expand_symmetry_primitives(sub.primitives)
        for p in leaf_prims:
            p_nx, p_ny = _prim_xy_spans_studs(p)
            x0 = studs_to_ldu(p.x0_studs)
            y0 = studs_to_ldu(p.y0_studs)
            x1 = studs_to_ldu(p.x0_studs + p_nx)
            y1 = studs_to_ldu(p.y0_studs + p_ny)

            z0 = plates_to_ldu(p.z0_plates)
            if isinstance(p, SteppedPlinthOp):
                z1 = z0 + plates_to_ldu(p.tiers * p.tier_height_plates)
            elif isinstance(p, CylindricalShellOp) and p.axis != "Z":
                z1 = z0 + studs_to_ldu(p.diameter_studs)
            else:
                z1 = z0 + plates_to_ldu(p.height_plates)

            cx = ((x0 + x1) // (2 * STUD_LDU)) * STUD_LDU
            cy = ((y0 + y1) // (2 * STUD_LDU)) * STUD_LDU
            anchors[f"{p.id}.base_center"] = (cx, cy, z0)
            anchors[f"{p.id}.apex_center"] = (cx, cy, z1)
            anchors[f"{p.id}.apex_top"] = (cx, cy, z1)

            if isinstance(p, HollowRectWallOp) and wall_top_z is None:
                wall_top_z = z1
                wall_inset_studs = p.wall_studs
            xs0.append(x0)
            ys0.append(y0)
            xs1.append(x1)
            ys1.append(y1)
            zs1.append(z1)

        bx0, by0, bx1, by1, bz1 = min(xs0), min(ys0), max(xs1), max(ys1), max(zs1)
        eff_wall_z = wall_top_z if wall_top_z is not None else bz1
        mid_x = ((bx0 + bx1) // (2 * STUD_LDU)) * STUD_LDU
        mid_y = ((by0 + by1) // (2 * STUD_LDU)) * STUD_LDU
        anchors["nw_corner_wall_top"] = (bx0, by0, eff_wall_z)
        anchors["ne_corner_wall_top"] = (bx1, by0, eff_wall_z)
        anchors["sw_corner_wall_top"] = (bx0, by1, eff_wall_z)
        anchors["se_corner_wall_top"] = (bx1, by1, eff_wall_z)
        anchors["front_wall_mid"] = (mid_x, by0, eff_wall_z)
        anchors["rear_wall_mid"] = (mid_x, by1, eff_wall_z)
        anchors["west_wall_mid"] = (bx0, mid_y, eff_wall_z)
        anchors["east_wall_mid"] = (bx1, mid_y, eff_wall_z)
        anchors["front_wall_base"] = (mid_x, by0, 0)
        anchors["center_top"] = (mid_x, mid_y, bz1)
        _ = wall_inset_studs
        return anchors

    def resolve_world_origins_ldu(self) -> Dict[str, Tuple[int, int, int]]:
        """Resolve every submodel's world-space integer LDU origin across `anchor_to` chains."""
        by_id = {s.instance_id: s for s in self.submodels}
        cache: Dict[str, Tuple[int, int, int]] = {}

        def _resolve(iid: str) -> Tuple[int, int, int]:
            if iid in cache:
                return cache[iid]
            sub = by_id[iid]
            if sub.anchor_to is None or sub.anchor_to.instance_id is None:
                ox, oy, oz = sub.origin_ldu
                res = (int(ox), int(oy), int(oz))
            else:
                parent_id = sub.anchor_to.instance_id
                px, py, pz = _resolve(parent_id)
                p_anchors = self.compute_local_anchors_ldu(by_id[parent_id])
                if sub.anchor_to.anchor not in p_anchors:
                    raise ValueError(
                        f"Anchor {sub.anchor_to.anchor!r} not found on parent {parent_id!r} "
                        f"(available: {sorted(p_anchors.keys())})."
                    )
                ax, ay, az = p_anchors[sub.anchor_to.anchor]
                dx, dy, dz = sub.anchor_to.offset_ldu
                res = (px + ax + int(dx), py + ay + int(dy), pz + az + int(dz))
            if any(abs(c) > MAX_DSL_SPAN_LDU for c in res):
                raise ValueError(f"Resolved world origin {res} exceeds MAX_DSL_SPAN_LDU ({MAX_DSL_SPAN_LDU}).")
            cache[iid] = res
            return res

        for s in self.submodels:
            _resolve(s.instance_id)
        return cache

    def rescale_quantized(self, scale_xy: float, scale_z: float) -> "BrickSceneDSL":
        """
        Deterministically rescale horizontal stud dimensions by `scale_xy` and vertical plate heights
        by `scale_z`, snapping to valid integer studs/courses while preserving minimum wall thicknesses
        (`>= 1` stud) and minimum opening passability (`>= 2` studs wide, `>= 6` plates tall).
        """
        s_xy = max(0.35, min(2.5, float(scale_xy)))
        s_z = max(0.35, min(2.5, float(scale_z)))

        def _q_stud(val: int, lo: int = 1) -> int:
            return max(lo, int(round(val * s_xy)))

        def _q_courses_in_plates(plates: int, min_plates: int = 3) -> int:
            # Quantize to multiples of 3 plates (1 brick course = 24 LDU) where original was course-aligned
            raw_p = max(min_plates, int(round(plates * s_z)))
            if plates % 3 == 0:
                return max(min_plates, int(max(1, round(raw_p / 3.0)) * 3))
            return raw_p

        new_subs: List[SubmodelAST] = []
        for sub in self.submodels:
            # Expand symmetry groups before rescaling so all children rescale & anchor cleanly
            leaf_in = expand_symmetry_primitives(sub.primitives)
            new_prims: List[PrimitiveAST] = []
            z_cursor_map: Dict[int, int] = {0: 0}
            for p in leaf_in:
                z0_new = z_cursor_map.get(p.z0_plates, _q_courses_in_plates(p.z0_plates, min_plates=0) if p.z0_plates > 0 else 0)
                if isinstance(p, HollowRectWallOp):
                    w_new = max(1, min(2, _q_stud(p.wall_studs, lo=1)))
                    nx_new = max(2 * w_new + 2, _q_stud(p.nx_studs, lo=6))
                    ny_new = max(2 * w_new + 2, _q_stud(p.ny_studs, lo=6))
                    hp_new = _q_courses_in_plates(p.height_plates, min_plates=6)
                    z_cursor_map[p.z0_plates + p.height_plates] = z0_new + hp_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "nx_studs": nx_new,
                                "ny_studs": ny_new,
                                "z0_plates": z0_new,
                                "height_plates": hp_new,
                                "wall_studs": w_new,
                            }
                        )
                    )
                elif isinstance(p, HollowCylinderOp):
                    w_new = max(1, min(2, _q_stud(p.wall_studs, lo=1)))
                    d_new = max(2 * w_new + 2, _q_stud(p.diameter_studs, lo=4))
                    if d_new % 2 != 0:
                        d_new += 1
                    hp_new = _q_courses_in_plates(p.height_plates, min_plates=6)
                    z_cursor_map[p.z0_plates + p.height_plates] = z0_new + hp_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "diameter_studs": d_new,
                                "z0_plates": z0_new,
                                "height_plates": hp_new,
                                "wall_studs": w_new,
                            }
                        )
                    )
                elif isinstance(p, CylindricalShellOp):
                    d_new = max(2, _q_stud(p.diameter_studs, lo=2))
                    if d_new % 2 != 0 and d_new >= 3:
                        d_new += 1
                    l_new = max(2, _q_stud(p.length_studs, lo=2))
                    hp_new = _q_courses_in_plates(p.height_plates, min_plates=3)
                    w_new = 0 if p.wall_studs == 0 else max(1, min(2, _q_stud(p.wall_studs, lo=1)))
                    top_old = p.z0_plates + (p.height_plates if p.axis == "Z" else (p.diameter_studs * 20) // 8)
                    top_new = z0_new + (hp_new if p.axis == "Z" else (d_new * 20) // 8)
                    z_cursor_map[top_old] = top_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "diameter_studs": d_new,
                                "length_studs": l_new,
                                "z0_plates": z0_new,
                                "height_plates": hp_new,
                                "wall_studs": w_new,
                            }
                        )
                    )
                elif isinstance(p, ConeRoofOp):
                    d_new = max(4, _q_stud(p.diameter_studs, lo=4))
                    if d_new % 2 != 0:
                        d_new += 1
                    hp_new = _q_courses_in_plates(p.height_plates, min_plates=3)
                    z_cursor_map[p.z0_plates + p.height_plates] = z0_new + hp_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "diameter_studs": d_new,
                                "z0_plates": z0_new,
                                "height_plates": hp_new,
                            }
                        )
                    )
                elif isinstance(p, SteppedPlinthOp):
                    th_new = _q_courses_in_plates(p.tier_height_plates, min_plates=3)
                    nx_new = max(2 * p.tiers * p.step_studs + 2, _q_stud(p.nx_studs, lo=6))
                    ny_new = max(2 * p.tiers * p.step_studs + 2, _q_stud(p.ny_studs, lo=6))
                    z_cursor_map[p.z0_plates + p.tiers * p.tier_height_plates] = z0_new + p.tiers * th_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "nx_studs": nx_new,
                                "ny_studs": ny_new,
                                "z0_plates": z0_new,
                                "tier_height_plates": th_new,
                            }
                        )
                    )
                else:
                    nx_new = _q_stud(p.nx_studs, lo=2)
                    ny_new = _q_stud(p.ny_studs, lo=2)
                    hp_new = _q_courses_in_plates(p.height_plates, min_plates=3)
                    z_cursor_map[p.z0_plates + p.height_plates] = z0_new + hp_new
                    new_prims.append(
                        p.model_copy(
                            update={
                                "x0_studs": int(round(p.x0_studs * s_xy)),
                                "y0_studs": int(round(p.y0_studs * s_xy)),
                                "nx_studs": nx_new,
                                "ny_studs": ny_new,
                                "z0_plates": z0_new,
                                "height_plates": hp_new,
                            }
                        )
                    )

            # Rescale cutouts while guaranteeing >= 2 studs width, >= 6 plates height, and >= 3 plates lintel!
            max_wall_hp = max(
                (
                    np_p.z0_plates + (np_p.tiers * np_p.tier_height_plates if isinstance(np_p, SteppedPlinthOp) else np_p.height_plates)
                    for np_p in new_prims
                    if not isinstance(np_p, CrenellationRingOp)
                ),
                default=12,
            )
            wall_nx = getattr(new_prims[0], "nx_studs", getattr(new_prims[0], "diameter_studs", 8))
            wall_ny = getattr(new_prims[0], "ny_studs", getattr(new_prims[0], "diameter_studs", 8))

            new_cuts: List[CutoutAST] = []
            for c in sub.cutouts:
                if c.passage_axis == "Y":
                    cnx = max(2, min(wall_nx - 4, _q_stud(c.nx_studs, lo=2)))
                    cx0 = max(2, min(wall_nx - cnx - 2, int(round(c.x0_studs * s_xy))))
                    cny = max(2, _q_stud(c.ny_studs, lo=2))
                    cy0 = int(round(c.y0_studs * s_xy))
                else:
                    cny = max(2, min(wall_ny - 4, _q_stud(c.ny_studs, lo=2)))
                    cy0 = max(2, min(wall_ny - cny - 2, int(round(c.y0_studs * s_xy))))
                    cnx = max(2, _q_stud(c.nx_studs, lo=2))
                    cx0 = int(round(c.x0_studs * s_xy))

                cz0 = z_cursor_map.get(c.z0_plates, int(round(c.z0_plates * s_z)))
                if isinstance(c, ArchOpeningCutout):
                    crown_max = max(6, max_wall_hp - 3)
                    ccrown = max(6, min(crown_max, _q_courses_in_plates(c.crown_plates, min_plates=6)))
                    cspring = max(3, min(ccrown - 3, _q_courses_in_plates(c.spring_plates, min_plates=3)))
                    new_cuts.append(
                        c.model_copy(
                            update={
                                "x0_studs": cx0,
                                "y0_studs": cy0,
                                "nx_studs": cnx,
                                "ny_studs": cny,
                                "z0_plates": cz0,
                                "spring_plates": cspring,
                                "crown_plates": ccrown,
                            }
                        )
                    )
                else:
                    h_max = max(6, max_wall_hp - 3)
                    chp = max(6, min(h_max, _q_courses_in_plates(c.height_plates, min_plates=6)))
                    new_cuts.append(
                        c.model_copy(
                            update={
                                "x0_studs": cx0,
                                "y0_studs": cy0,
                                "nx_studs": cnx,
                                "ny_studs": cny,
                                "z0_plates": cz0,
                                "height_plates": chp,
                            }
                        )
                    )

            ox, oy, oz = sub.origin_ldu
            new_origin = (
                int(round((ox / STUD_LDU) * s_xy)) * STUD_LDU,
                int(round((oy / STUD_LDU) * s_xy)) * STUD_LDU,
                int(round((oz / PLATE_LDU) * s_z)) * PLATE_LDU,
            )
            new_anchor = sub.anchor_to
            if sub.anchor_to is not None and sub.anchor_to.offset_ldu != (0, 0, 0):
                adx, ady, adz = sub.anchor_to.offset_ldu
                new_anchor = sub.anchor_to.model_copy(
                    update={
                        "offset_ldu": (
                            int(round((adx / STUD_LDU) * s_xy)) * STUD_LDU,
                            int(round((ady / STUD_LDU) * s_xy)) * STUD_LDU,
                            int(round((adz / PLATE_LDU) * s_z)) * PLATE_LDU,
                        )
                    }
                )
            new_subs.append(
                sub.model_copy(
                    update={
                        "origin_ldu": new_origin,
                        "anchor_to": new_anchor,
                        "primitives": tuple(new_prims),
                        "cutouts": tuple(new_cuts),
                    }
                )
            )

        return self.model_copy(update={"submodels": tuple(new_subs)})
