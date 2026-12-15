"""
12 Versioned, Domain-Qualified Parametric Architectural Macros (`mixer_architect/dsl/macros/library.py`).

Every macro emits a pure, non-executable `BrickSceneDSL` JSON AST with:
  - Explicit integer stud/plate dimensions and minimum `2`-stud passage widths,
  - Typed `AnchorRefAST`s (including the `408 LDU` roof-apex castle worked example),
  - `is_pre_hollowed=True` on parametric hollow walls (preventing double-hollowing in Stage D),
  - Separation of acyclic submodel hierarchy from multi-parent `InterfaceAST` contacts.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Tuple

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.dsl.macros.multi_domain_macros import MULTI_DOMAIN_MACRO_REGISTRY
from mixer_architect.dsl.schema import (
    AnchorRefAST,
    ArchOpeningCutout,
    BrickSceneDSL,
    ConeRoofOp,
    CrenellationRingOp,
    CylindricalShellOp,
    GableRoofOp,
    HollowCylinderOp,
    HollowRectWallOp,
    InterfaceAST,
    LandmarkAST,
    RectOpeningCutout,
    SolidBoxOp,
    SteppedPlinthOp,
    SubmodelAST,
    SymmetryGroupOp,
    WedgeSlopeOp,
)

STONE_GREY = (160, 165, 169)
DARK_STONE = (100, 100, 100)
ROOF_RED = (180, 35, 30)
ROOF_BLUE = (30, 90, 168)
SANDSTONE_TAN = (215, 186, 140)
COTTAGE_WHITE = (244, 244, 244)
TIMBER_BROWN = (95, 49, 9)


def macro_courtyard_single_tower_castle(
    nx_studs: int = 16,
    ny_studs: int = 16,
    wall_height_plates: int = 15,
    tower_height_plates: int = 24,
    roof_height_plates: int = 12,
    has_gate: bool = True,
    has_roof: bool = True,
    wall_rgb: Tuple[int, int, int] = STONE_GREY,
    roof_rgb: Tuple[int, int, int] = ROOF_RED,
    tower_corner: str = "nw_corner_wall_top",
) -> BrickSceneDSL:
    """
    Canonical worked example (`system-design.md` §3.1):
    `15` plates (`120 LDU`) curtain wall + `24` plates (`192 LDU`) tower shaft + `12` plates (`96 LDU`)
    cone roof => `roof.apex_center` at `120 + 288 = 408 LDU`!
    """
    gate_w = min(4, max(2, nx_studs - 8))
    gate_x0 = (nx_studs - gate_w) // 2
    cuts = (
        (
            ArchOpeningCutout(
                id="main_gate",
                x0_studs=gate_x0,
                y0_studs=0,
                nx_studs=gate_w,
                ny_studs=2,
                z0_plates=0,
                spring_plates=min(9, wall_height_plates - 6),
                crown_plates=min(12, wall_height_plates - 3),
                passage_axis="Y",
            ),
        )
        if has_gate
        else ()
    )
    t_diam = min(8, max(4, nx_studs // 2))
    t_prims = [
        HollowCylinderOp(
            id="shaft",
            x0_studs=0,
            y0_studs=0,
            diameter_studs=t_diam,
            z0_plates=0,
            height_plates=tower_height_plates,
            wall_studs=2 if t_diam >= 6 else 1,
            target_srgb=wall_rgb,
        )
    ]
    landmarks: List[LandmarkAST] = []
    if has_roof:
        t_prims.append(
            ConeRoofOp(
                id="roof",
                x0_studs=0,
                y0_studs=0,
                diameter_studs=t_diam,
                z0_plates=tower_height_plates,
                height_plates=roof_height_plates,
                shape="CONE",
                target_srgb=roof_rgb,
            )
        )
        landmarks = [
            LandmarkAST(
                id="spire_finial",
                role="FINIAL_SPIRE_CONE",
                anchor_to="roof.apex_center",
                clearance_box_ldu=(-20, -20, 0, 20, 20, 48),
            ),
            LandmarkAST(
                id="tower_banner",
                role="CLIP_FLAG_BANNER",
                anchor_to="roof.apex_top",
                clearance_box_ldu=(-20, -20, 0, 40, 20, 64),
                preferred_color_id=4,
            ),
        ]

    # When anchored to nw_corner_wall_top, keep tower footprint overlapping wall corner
    return BrickSceneDSL(
        title="Castle With Single Watchtower",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_walls_01",
                definition_name="courtyard_walls.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="curtain_wall",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=wall_height_plates,
                        wall_studs=2,
                        target_srgb=wall_rgb,
                    ),
                    CrenellationRingOp(
                        id="battlements",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=wall_height_plates,
                        merlon_studs=2,
                        gap_studs=2,
                        wall_studs=1,
                        height_plates=3,
                        target_srgb=wall_rgb,
                    ),
                ),
                cutouts=cuts,
                target_srgb=wall_rgb,
                semantic_role="PERIMETER_PREFERENCE",
            ),
            SubmodelAST(
                instance_id="sub_tower_01",
                definition_name="single_watchtower.ldr",
                anchor_to=AnchorRefAST(
                    instance_id="sub_walls_01",
                    anchor=tower_corner,
                    offset_ldu=(0, 0, 0),
                ),
                is_pre_hollowed=True,
                primitives=tuple(t_prims),
                landmarks=tuple(landmarks),
                target_srgb=wall_rgb,
                semantic_role="HARD_PREDICATE:SINGLE_TOWER",
            ),
        ),
        interfaces=(
            InterfaceAST(
                upper="sub_tower_01",
                lower="sub_walls_01",
                family="STUD_TUBE",
                support_role="BEARING",
                min_mated_studs=4,
                suppress_studless_cap=True,
            ),
        ),
    )


def macro_twin_tower_gatehouse(
    nx_studs: int = 16,
    ny_studs: int = 6,
    wall_height_plates: int = 15,
    tower_extra_plates: int = 12,
    has_roof: bool = True,
    wall_rgb: Tuple[int, int, int] = STONE_GREY,
    roof_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    tower_w = 4
    gate_w = max(2, nx_studs - 2 * tower_w - 2)
    gate_x0 = (nx_studs - gate_w) // 2
    t1_prims = [
        HollowRectWallOp(
            id="left_shaft",
            x0_studs=0,
            y0_studs=0,
            nx_studs=tower_w,
            ny_studs=ny_studs,
            z0_plates=0,
            height_plates=tower_extra_plates,
            wall_studs=1,
            target_srgb=wall_rgb,
        )
    ]
    t2_prims = [
        HollowRectWallOp(
            id="right_shaft",
            x0_studs=0,
            y0_studs=0,
            nx_studs=tower_w,
            ny_studs=ny_studs,
            z0_plates=0,
            height_plates=tower_extra_plates,
            wall_studs=1,
            target_srgb=wall_rgb,
        )
    ]
    if has_roof:
        t1_prims.append(
            ConeRoofOp(
                id="left_roof",
                x0_studs=0,
                y0_studs=0,
                diameter_studs=tower_w,
                z0_plates=tower_extra_plates,
                height_plates=6,
                shape="PYRAMID",
                segments=4,
                target_srgb=roof_rgb,
            )
        )
        t2_prims.append(
            ConeRoofOp(
                id="right_roof",
                x0_studs=0,
                y0_studs=0,
                diameter_studs=tower_w,
                z0_plates=tower_extra_plates,
                height_plates=6,
                shape="PYRAMID",
                segments=4,
                target_srgb=roof_rgb,
            )
        )

    return BrickSceneDSL(
        title="Twin-Tower Arched Gatehouse",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_gate_base",
                definition_name="gatehouse_base.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(
                        id="gate_body",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=wall_height_plates,
                        target_srgb=wall_rgb,
                    ),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="central_arch",
                        x0_studs=gate_x0,
                        y0_studs=0,
                        nx_studs=gate_w,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        spring_plates=9,
                        crown_plates=12,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=wall_rgb,
                semantic_role="GATEHOUSE_SPAN",
            ),
            SubmodelAST(
                instance_id="sub_left_tower",
                definition_name="gate_tower_left.ldr",
                anchor_to=AnchorRefAST(
                    instance_id="sub_gate_base",
                    anchor="nw_corner_wall_top",
                    offset_ldu=(0, 0, 0),
                ),
                is_pre_hollowed=True,
                primitives=tuple(t1_prims),
                target_srgb=wall_rgb,
                semantic_role="HARD_PREDICATE:LEFT_TOWER",
            ),
            SubmodelAST(
                instance_id="sub_right_tower",
                definition_name="gate_tower_right.ldr",
                anchor_to=AnchorRefAST(
                    instance_id="sub_gate_base",
                    anchor="ne_corner_wall_top",
                    offset_ldu=(-tower_w * 20, 0, 0),
                ),
                is_pre_hollowed=True,
                primitives=tuple(t2_prims),
                target_srgb=wall_rgb,
                semantic_role="HARD_PREDICATE:RIGHT_TOWER",
            ),
        ),
        interfaces=(
            InterfaceAST(upper="sub_left_tower", lower="sub_gate_base", min_mated_studs=4),
            InterfaceAST(upper="sub_right_tower", lower="sub_gate_base", min_mated_studs=4),
        ),
    )


def macro_four_tower_fortress(
    nx_studs: int = 18,
    ny_studs: int = 18,
    wall_height_plates: int = 12,
    turret_plates: int = 12,
    wall_rgb: Tuple[int, int, int] = SANDSTONE_TAN,
) -> BrickSceneDSL:
    tw = 4
    corners = [
        ("turret_nw", "nw_corner_wall_top", (0, 0, 0)),
        ("turret_ne", "ne_corner_wall_top", (-tw * 20, 0, 0)),
        ("turret_sw", "sw_corner_wall_top", (0, -tw * 20, 0)),
        ("turret_se", "se_corner_wall_top", (-tw * 20, -tw * 20, 0)),
    ]
    subs: List[SubmodelAST] = [
        SubmodelAST(
            instance_id="sub_fort_wall",
            definition_name="fort_curtain.ldr",
            origin_ldu=(0, 0, 0),
            is_pre_hollowed=True,
            primitives=(
                HollowRectWallOp(
                    id="curtain",
                    x0_studs=0,
                    y0_studs=0,
                    nx_studs=nx_studs,
                    ny_studs=ny_studs,
                    z0_plates=0,
                    height_plates=wall_height_plates,
                    wall_studs=2,
                    target_srgb=wall_rgb,
                ),
            ),
            cutouts=(
                ArchOpeningCutout(
                    id="fort_gate",
                    x0_studs=(nx_studs - 4) // 2,
                    y0_studs=0,
                    nx_studs=4,
                    ny_studs=2,
                    z0_plates=0,
                    spring_plates=6,
                    crown_plates=9,
                    passage_axis="Y",
                ),
            ),
            target_srgb=wall_rgb,
            semantic_role="PERIMETER_WALL",
        )
    ]
    ifaces: List[InterfaceAST] = []
    for tid, anc, off in corners:
        subs.append(
            SubmodelAST(
                instance_id=tid,
                definition_name="corner_turret.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_fort_wall", anchor=anc, offset_ldu=off),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id=f"{tid}_shaft",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=tw,
                        ny_studs=tw,
                        z0_plates=0,
                        height_plates=turret_plates,
                        wall_studs=1,
                        target_srgb=wall_rgb,
                    ),
                ),
                target_srgb=wall_rgb,
                semantic_role="CORNER_TURRET",
            )
        )
        ifaces.append(InterfaceAST(upper=tid, lower="sub_fort_wall", min_mated_studs=4))

    return BrickSceneDSL(
        title="Four-Corner-Tower Fortress",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=tuple(subs),
        interfaces=tuple(ifaces),
    )


def macro_gable_cottage(
    nx_studs: int = 12,
    ny_studs: int = 10,
    wall_height_plates: int = 12,
    roof_height_plates: int = 9,
    wall_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    roof_rgb: Tuple[int, int, int] = ROOF_RED,
    with_chimney: bool = False,
) -> BrickSceneDSL:
    door_w = 2 if nx_studs < 10 else 4
    door_x0 = (nx_studs - door_w) // 2
    roof_prims = [
        GableRoofOp(
            id="gable_roof",
            x0_studs=0,
            y0_studs=0,
            nx_studs=nx_studs,
            ny_studs=ny_studs,
            z0_plates=0,
            height_plates=roof_height_plates,
            ridge_axis="X",
            target_srgb=roof_rgb,
        )
    ]
    if with_chimney and nx_studs >= 8 and ny_studs >= 6:
        roof_prims.append(
            SolidBoxOp(
                id="cottage_chimney",
                x0_studs=max(1, nx_studs - 3),
                y0_studs=max(1, ny_studs // 2 - 1),
                nx_studs=2,
                ny_studs=2,
                z0_plates=0,
                height_plates=roof_height_plates + 4,
                target_srgb=DARK_STONE,
            )
        )
    return BrickSceneDSL(
        title="Sloped Gable Cottage",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_cottage_walls",
                definition_name="cottage_walls.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="walls",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=wall_height_plates,
                        wall_studs=2,
                        target_srgb=wall_rgb,
                    ),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="front_door",
                        x0_studs=door_x0,
                        y0_studs=0,
                        nx_studs=door_w,
                        ny_studs=2,
                        z0_plates=0,
                        height_plates=min(9, wall_height_plates - 3),
                        passage_axis="Y",
                    ),
                ),
                target_srgb=wall_rgb,
                semantic_role="COTTAGE_WALLS",
            ),
            SubmodelAST(
                instance_id="sub_cottage_roof",
                definition_name="cottage_roof.ldr",
                anchor_to=AnchorRefAST(
                    instance_id="sub_cottage_walls",
                    anchor="nw_corner_wall_top",
                    offset_ldu=(0, 0, 0),
                ),
                is_pre_hollowed=False,
                primitives=tuple(roof_prims),
                target_srgb=roof_rgb,
                semantic_role="GABLE_ROOF",
            ),
        ),
        interfaces=(
            InterfaceAST(upper="sub_cottage_roof", lower="sub_cottage_walls", min_mated_studs=8),
        ),
    )


def macro_bell_chapel(
    wall_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    roof_rgb: Tuple[int, int, int] = ROOF_BLUE,
) -> BrickSceneDSL:
    base = macro_gable_cottage(nx_studs=12, ny_studs=10, wall_height_plates=12, roof_height_plates=6, wall_rgb=wall_rgb, roof_rgb=roof_rgb)
    belfry = SubmodelAST(
        instance_id="sub_bell_spire",
        definition_name="bell_spire.ldr",
        anchor_to=AnchorRefAST(
            instance_id="sub_cottage_roof",
            anchor="gable_roof.apex_center",
            offset_ldu=(-40, -40, -24),
        ),
        is_pre_hollowed=True,
        primitives=(
            HollowRectWallOp(
                id="belfry_shaft",
                x0_studs=0,
                y0_studs=0,
                nx_studs=4,
                ny_studs=4,
                z0_plates=0,
                height_plates=15,
                wall_studs=1,
                target_srgb=wall_rgb,
            ),
            ConeRoofOp(
                id="belfry_cap",
                x0_studs=0,
                y0_studs=0,
                diameter_studs=4,
                z0_plates=15,
                height_plates=9,
                shape="PYRAMID",
                segments=4,
                target_srgb=roof_rgb,
            ),
        ),
        target_srgb=wall_rgb,
        semantic_role="HARD_PREDICATE:BELL_SPIRE",
    )
    return base.model_copy(
        update={
            "title": "Chapel With Pitched Roof And Single Bell Spire",
            "submodels": base.submodels + (belfry,),
            "interfaces": base.interfaces + (InterfaceAST(upper="sub_bell_spire", lower="sub_cottage_roof", min_mated_studs=4),),
        }
    )


def macro_arched_viaduct_bridge(
    span_studs: int = 16,
    width_studs: int = 6,
    height_plates: int = 15,
    with_roof: bool = False,
    with_guard_tower: bool = False,
    stone_rgb: Tuple[int, int, int] = STONE_GREY,
) -> BrickSceneDSL:
    arch_w = max(4, span_studs - 8)
    arch_x0 = (span_studs - arch_w) // 2
    subs: List[SubmodelAST] = [
        SubmodelAST(
            instance_id="sub_bridge_span",
            definition_name="bridge_span.ldr",
            origin_ldu=(0, 0, 0),
            is_pre_hollowed=False,
            primitives=(
                SolidBoxOp(
                    id="bridge_mass",
                    x0_studs=0,
                    y0_studs=0,
                    nx_studs=span_studs,
                    ny_studs=width_studs,
                    z0_plates=0,
                    height_plates=height_plates,
                    target_srgb=stone_rgb,
                ),
            ),
            cutouts=(
                ArchOpeningCutout(
                    id="water_arch",
                    x0_studs=arch_x0,
                    y0_studs=0,
                    nx_studs=arch_w,
                    ny_studs=width_studs,
                    z0_plates=0,
                    spring_plates=6,
                    crown_plates=min(12, height_plates - 3),
                    passage_axis="Y",
                ),
            ),
            target_srgb=stone_rgb,
            semantic_role="BRIDGE_DECK",
        )
    ]
    ifaces: List[InterfaceAST] = []
    if with_roof:
        subs.append(
            SubmodelAST(
                instance_id="sub_covered_roof",
                definition_name="covered_bridge_roof.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_bridge_span", anchor="nw_corner_wall_top", offset_ldu=(0, 0, 0)),
                primitives=(
                    HollowRectWallOp(
                        id="gallery",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=span_studs,
                        ny_studs=width_studs,
                        z0_plates=0,
                        height_plates=9,
                        wall_studs=1,
                        target_srgb=TIMBER_BROWN,
                    ),
                    GableRoofOp(
                        id="bridge_roof",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=span_studs,
                        ny_studs=width_studs,
                        z0_plates=9,
                        height_plates=6,
                        ridge_axis="X",
                        target_srgb=ROOF_RED,
                    ),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="road_tunnel",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=span_studs,
                        ny_studs=width_studs - 2,
                        z0_plates=0,
                        height_plates=6,
                        passage_axis="X",
                    ),
                ),
                is_pre_hollowed=True,
                target_srgb=TIMBER_BROWN,
                semantic_role="COVERED_ROOF",
            )
        )
        ifaces.append(InterfaceAST(upper="sub_covered_roof", lower="sub_bridge_span", min_mated_studs=6))
    if with_guard_tower:
        subs.append(
            SubmodelAST(
                instance_id="sub_bridge_tower",
                definition_name="bridge_guard_tower.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_bridge_span", anchor="nw_corner_wall_top", offset_ldu=(0, 0, 0)),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="guard_shaft",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=width_studs,
                        z0_plates=0,
                        height_plates=15,
                        wall_studs=1,
                        target_srgb=stone_rgb,
                    ),
                ),
                target_srgb=stone_rgb,
                semantic_role="GUARD_TOWER",
            )
        )
        ifaces.append(InterfaceAST(upper="sub_bridge_tower", lower="sub_bridge_span", min_mated_studs=4))

    return BrickSceneDSL(
        title="Arched Viaduct Bridge",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=tuple(subs),
        interfaces=tuple(ifaces),
    )


def macro_triumphal_arch_monument(
    nx_studs: int = 12,
    ny_studs: int = 6,
    height_plates: int = 18,
    stone_rgb: Tuple[int, int, int] = SANDSTONE_TAN,
) -> BrickSceneDSL:
    return BrickSceneDSL(
        title="Triumphal Arch Monument",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_arch_monument",
                definition_name="triumphal_arch.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(
                        id="arch_block",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=height_plates,
                        target_srgb=stone_rgb,
                    ),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="triumphal_passage",
                        x0_studs=(nx_studs - 4) // 2,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        spring_plates=9,
                        crown_plates=12,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=stone_rgb,
                semantic_role="MONUMENT_ARCH",
            ),
        ),
    )


def macro_coastal_lighthouse(
    diameter_studs: int = 8,
    shaft_plates: int = 21,
    cap_plates: int = 9,
    has_door: bool = True,
    shaft_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    cap_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    cuts = (
        (
            RectOpeningCutout(
                id="base_door",
                x0_studs=(diameter_studs - 2) // 2,
                y0_studs=0,
                nx_studs=2,
                ny_studs=2,
                z0_plates=0,
                height_plates=6,
                passage_axis="Y",
            ),
        )
        if has_door
        else ()
    )
    return BrickSceneDSL(
        title="Freestanding Lighthouse / Tower Monument",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_tower_shaft",
                definition_name="lighthouse_shaft.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowCylinderOp(
                        id="shaft",
                        x0_studs=0,
                        y0_studs=0,
                        diameter_studs=diameter_studs,
                        z0_plates=0,
                        height_plates=shaft_plates,
                        wall_studs=2,
                        target_srgb=shaft_rgb,
                    ),
                    ConeRoofOp(
                        id="lantern_cap",
                        x0_studs=0,
                        y0_studs=0,
                        diameter_studs=diameter_studs,
                        z0_plates=shaft_plates,
                        height_plates=cap_plates,
                        shape="CONE",
                        target_srgb=cap_rgb,
                    ),
                ),
                cutouts=cuts,
                landmarks=(
                    LandmarkAST(
                        id="beacon_finial",
                        role="DOME_ROOF_CAP",
                        anchor_to="lantern_cap.apex_center",
                        clearance_box_ldu=(-20, -20, 0, 20, 20, 48),
                    ),
                ),
                target_srgb=shaft_rgb,
                semantic_role="FREESTANDING_TOWER",
            ),
        ),
    )


def macro_stepped_ziggurat(
    nx_studs: int = 14,
    ny_studs: int = 14,
    tiers: int = 3,
    tier_plates: int = 6,
    has_entrance: bool = False,
    with_central_spire: bool = False,
    stone_rgb: Tuple[int, int, int] = SANDSTONE_TAN,
) -> BrickSceneDSL:
    cuts = (
        (
            RectOpeningCutout(
                id="chamber_entry",
                x0_studs=(nx_studs - 4) // 2,
                y0_studs=0,
                nx_studs=4,
                ny_studs=nx_studs,
                z0_plates=0,
                height_plates=6,
                passage_axis="Y",
            ),
        )
        if has_entrance
        else ()
    )
    subs: List[SubmodelAST] = [
        SubmodelAST(
            instance_id="sub_ziggurat_base",
            definition_name="ziggurat_tiers.ldr",
            origin_ldu=(0, 0, 0),
            is_pre_hollowed=False,
            primitives=(
                SteppedPlinthOp(
                    id="ziggurat",
                    x0_studs=0,
                    y0_studs=0,
                    nx_studs=nx_studs,
                    ny_studs=ny_studs,
                    z0_plates=0,
                    tiers=tiers,
                    step_studs=2,
                    tier_height_plates=tier_plates,
                    target_srgb=stone_rgb,
                ),
            ),
            cutouts=cuts,
            target_srgb=stone_rgb,
            semantic_role="STEPPED_MONUMENT",
        )
    ]
    ifaces: List[InterfaceAST] = []
    if with_central_spire:
        subs.append(
            SubmodelAST(
                instance_id="sub_summit_spire",
                definition_name="summit_spire.ldr",
                anchor_to=AnchorRefAST(
                    instance_id="sub_ziggurat_base",
                    anchor="center_top",
                    offset_ldu=(-40, -40, 0),
                ),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(
                        id="spire_col",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=4,
                        z0_plates=0,
                        height_plates=15,
                        target_srgb=STONE_GREY,
                    ),
                ),
                target_srgb=STONE_GREY,
                semantic_role="CENTRAL_SPIRE",
            )
        )
        ifaces.append(InterfaceAST(upper="sub_summit_spire", lower="sub_ziggurat_base", min_mated_studs=4))
    return BrickSceneDSL(
        title="Stepped Ziggurat Pyramid",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=tuple(subs),
        interfaces=tuple(ifaces),
    )


def macro_colonnade_pavilion(
    nx_studs: int = 12,
    ny_studs: int = 10,
    pillar_plates: int = 12,
    stone_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    return BrickSceneDSL(
        title="Classical Colonnade Pavilion",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_colonnade",
                definition_name="colonnade_hall.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="pillars",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=pillar_plates,
                        wall_studs=2,
                        target_srgb=stone_rgb,
                    ),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="front_bay",
                        x0_studs=(nx_studs - 4) // 2,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=pillar_plates - 3,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=stone_rgb,
                semantic_role="COLONNADE",
            ),
            SubmodelAST(
                instance_id="sub_pediment",
                definition_name="pediment_roof.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_colonnade", anchor="nw_corner_wall_top", offset_ldu=(0, 0, 0)),
                primitives=(
                    GableRoofOp(
                        id="pediment",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=6,
                        ridge_axis="Y",
                        target_srgb=SANDSTONE_TAN,
                    ),
                ),
                target_srgb=SANDSTONE_TAN,
                semantic_role="PEDIMENT_ROOF",
            ),
        ),
        interfaces=(InterfaceAST(upper="sub_pediment", lower="sub_colonnade", min_mated_studs=8),),
    )


def macro_tiered_pagoda_tower() -> BrickSceneDSL:
    return BrickSceneDSL(
        title="Tiered Pagoda Tower",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_pagoda",
                definition_name="pagoda_tower.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SteppedPlinthOp(
                        id="pagoda_tiers",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=12,
                        ny_studs=12,
                        z0_plates=0,
                        tiers=3,
                        step_studs=1,
                        tier_height_plates=6,
                        target_srgb=TIMBER_BROWN,
                    ),
                    ConeRoofOp(
                        id="pagoda_cap",
                        x0_studs=2,
                        y0_studs=2,
                        diameter_studs=8,
                        z0_plates=18,
                        height_plates=9,
                        shape="PYRAMID",
                        segments=4,
                        target_srgb=ROOF_RED,
                    ),
                ),
                target_srgb=TIMBER_BROWN,
                semantic_role="PAGODA_TOWER",
            ),
        ),
    )


def macro_walled_courtyard(
    nx_studs: int = 16,
    ny_studs: int = 16,
    wall_height_plates: int = 12,
    stone_rgb: Tuple[int, int, int] = STONE_GREY,
) -> BrickSceneDSL:
    return BrickSceneDSL(
        title="Walled Medieval Courtyard",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_courtyard",
                definition_name="walled_courtyard.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="ramparts",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=0,
                        height_plates=wall_height_plates,
                        wall_studs=2,
                        target_srgb=stone_rgb,
                    ),
                    CrenellationRingOp(
                        id="crenellations",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=nx_studs,
                        ny_studs=ny_studs,
                        z0_plates=wall_height_plates,
                        merlon_studs=2,
                        gap_studs=2,
                        wall_studs=1,
                        height_plates=3,
                        target_srgb=stone_rgb,
                    ),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="courtyard_gate",
                        x0_studs=(nx_studs - 4) // 2,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=2,
                        z0_plates=0,
                        spring_plates=6,
                        crown_plates=9,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=stone_rgb,
                semantic_role="WALLED_COURTYARD",
            ),
        ),
    )


def macro_biplane_aircraft(
    body_rgb: Tuple[int, int, int] = ROOF_RED,
    wing_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    thin_wings: bool = True,
) -> BrickSceneDSL:
    """
    Upgraded classic twin-wing biplane (`Phase X3.1` + `Issue #16` `Phase A1`):
      - `22 x 18` stud planform (`wingspan : fuselage_width = 5.5 : 1`),
      - Grounded twin main landing gear + central keel & rear tailwheel skid (`z = 0`),
      - Unburied `WedgeSlopeOp` nose cowling, cockpit windscreen & aft vertical tailfin,
      - Mode-conditional wings: `2`-plate (`16 LDU`) stepped lap-jointed wings in `OPEN_CATALOG`
        (`thin_wings=True`) vs. `3`-plate (`24 LDU`) brick-backed wings for finite kits (`thin_wings=False`),
      - Zero upper-wing `3957b` mast landmark.
    """
    if not thin_wings:
        return BrickSceneDSL(
            title="Twin-Wing Biplane Aircraft",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            submodels=(
                SubmodelAST(
                    instance_id="sub_fuselage",
                    definition_name="biplane_fuselage_and_wings.ldr",
                    origin_ldu=(0, 0, 0),
                    is_pre_hollowed=False,
                    primitives=(
                        SolidBoxOp(id="landing_skid", x0_studs=5, y0_studs=2, nx_studs=4, ny_studs=11, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                        SolidBoxOp(id="tail_skid", x0_studs=4, y0_studs=10, nx_studs=6, ny_studs=2, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                        SymmetryGroupOp(
                            id="main_wheels_sym",
                            mode="MIRROR_X",
                            span_x_studs=14,
                            span_y_studs=14,
                            children=(
                                SolidBoxOp(id="wheel_strut", x0_studs=3, y0_studs=2, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                            ),
                        ),
                        WedgeSlopeOp(id="nose_cowl", x0_studs=5, y0_studs=0, nx_studs=4, ny_studs=2, z0_plates=3, height_plates=6, slope_dir="+Y", target_srgb=body_rgb),
                        SolidBoxOp(id="fuselage", x0_studs=5, y0_studs=2, nx_studs=4, ny_studs=12, z0_plates=3, height_plates=6, target_srgb=body_rgb),
                        SolidBoxOp(id="cockpit_coaming", x0_studs=6, y0_studs=8, nx_studs=2, ny_studs=2, z0_plates=9, height_plates=2, target_srgb=DARK_STONE),
                        SymmetryGroupOp(
                            id="wings_sym",
                            mode="MIRROR_X",
                            span_x_studs=14,
                            span_y_studs=14,
                            children=(
                                SolidBoxOp(id="wing_strut", x0_studs=2, y0_studs=4, nx_studs=1, ny_studs=2, z0_plates=6, height_plates=6, target_srgb=DARK_STONE),
                                SolidBoxOp(id="low_wing", x0_studs=1, y0_studs=4, nx_studs=5, ny_studs=3, z0_plates=3, height_plates=3, target_srgb=wing_rgb),
                                SolidBoxOp(id="top_wing", x0_studs=1, y0_studs=4, nx_studs=5, ny_studs=3, z0_plates=12, height_plates=3, target_srgb=wing_rgb),
                            ),
                        ),
                        SolidBoxOp(id="top_wing_center", x0_studs=5, y0_studs=4, nx_studs=4, ny_studs=3, z0_plates=12, height_plates=3, target_srgb=wing_rgb),
                        SolidBoxOp(id="tailplane", x0_studs=4, y0_studs=10, nx_studs=6, ny_studs=2, z0_plates=3, height_plates=3, target_srgb=body_rgb),
                        WedgeSlopeOp(id="tailfin", x0_studs=6, y0_studs=10, nx_studs=2, ny_studs=4, z0_plates=9, height_plates=6, slope_dir="+Y", target_srgb=body_rgb),
                    ),
                    landmarks=(),
                    target_srgb=body_rgb,
                    semantic_role="VEHICLE_AIRCRAFT",
                ),
            ),
        )

    wing_children = (
        SolidBoxOp(id="wing_strut", x0_studs=4, y0_studs=5, nx_studs=1, ny_studs=2, z0_plates=5, height_plates=7, target_srgb=DARK_STONE),
        SolidBoxOp(id="cabane_strut", x0_studs=9, y0_studs=5, nx_studs=1, ny_studs=2, z0_plates=9, height_plates=3, target_srgb=body_rgb),
        SolidBoxOp(id="low_wing_base", x0_studs=1, y0_studs=4, nx_studs=9, ny_studs=4, z0_plates=3, height_plates=1, target_srgb=wing_rgb),
        SolidBoxOp(id="low_wing_deck", x0_studs=2, y0_studs=5, nx_studs=8, ny_studs=3, z0_plates=4, height_plates=1, target_srgb=wing_rgb),
        SolidBoxOp(id="top_wing_base", x0_studs=0, y0_studs=4, nx_studs=10, ny_studs=4, z0_plates=12, height_plates=1, target_srgb=wing_rgb),
        SolidBoxOp(id="top_wing_deck", x0_studs=1, y0_studs=5, nx_studs=8, ny_studs=3, z0_plates=13, height_plates=1, target_srgb=wing_rgb),
    )
    center_and_tail_prims = (
        SolidBoxOp(id="top_wing_center_base", x0_studs=9, y0_studs=4, nx_studs=4, ny_studs=4, z0_plates=12, height_plates=1, target_srgb=wing_rgb),
        SolidBoxOp(id="top_wing_center_deck", x0_studs=8, y0_studs=5, nx_studs=6, ny_studs=3, z0_plates=13, height_plates=1, target_srgb=wing_rgb),
        SolidBoxOp(id="tailplane", x0_studs=8, y0_studs=12, nx_studs=6, ny_studs=3, z0_plates=7, height_plates=2, target_srgb=body_rgb),
        WedgeSlopeOp(id="tailfin", x0_studs=10, y0_studs=13, nx_studs=2, ny_studs=5, z0_plates=9, height_plates=6, slope_dir="+Y", target_srgb=body_rgb),
    )

    return BrickSceneDSL(
        title="Twin-Wing Biplane Aircraft",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_fuselage",
                definition_name="biplane_fuselage_and_wings.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="landing_skid", x0_studs=9, y0_studs=3, nx_studs=4, ny_studs=10, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    SolidBoxOp(id="tailwheel_skid", x0_studs=10, y0_studs=13, nx_studs=2, ny_studs=5, z0_plates=0, height_plates=4, target_srgb=DARK_STONE),
                    SymmetryGroupOp(
                        id="main_wheels_sym",
                        mode="MIRROR_X",
                        span_x_studs=22,
                        span_y_studs=18,
                        children=(
                            SolidBoxOp(id="wheel_strut", x0_studs=5, y0_studs=4, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                        ),
                    ),
                    WedgeSlopeOp(id="nose_cowl", x0_studs=9, y0_studs=0, nx_studs=4, ny_studs=3, z0_plates=3, height_plates=6, slope_dir="+Y", target_srgb=body_rgb),
                    SolidBoxOp(id="fuselage", x0_studs=9, y0_studs=3, nx_studs=4, ny_studs=10, z0_plates=3, height_plates=6, target_srgb=body_rgb),
                    SolidBoxOp(id="aft_tailboom", x0_studs=10, y0_studs=13, nx_studs=2, ny_studs=5, z0_plates=4, height_plates=5, target_srgb=body_rgb),
                    WedgeSlopeOp(id="cockpit_windshield", x0_studs=9, y0_studs=8, nx_studs=4, ny_studs=2, z0_plates=9, height_plates=2, slope_dir="+Y", target_srgb=DARK_STONE),
                    SolidBoxOp(id="cockpit_coaming", x0_studs=10, y0_studs=10, nx_studs=2, ny_studs=2, z0_plates=9, height_plates=1, target_srgb=DARK_STONE),
                    SymmetryGroupOp(
                        id="wings_sym",
                        mode="MIRROR_X",
                        span_x_studs=22,
                        span_y_studs=18,
                        children=wing_children,
                    ),
                    *center_and_tail_prims,
                ),
                landmarks=(),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_AIRCRAFT",
            ),
        ),
    )


def macro_swept_wing_airliner(
    fuselage_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    accent_rgb: Tuple[int, int, int] = ROOF_RED,
    thin_wings: bool = True,
) -> BrickSceneDSL:
    """
    Distinct commercial swept-wing jetliner archetype (`Phase X3.1` + `Issue #16` `Phase A1`):
      - `24 x 22` stud planform (`wingspan : fuselage_width = 6.0 : 1`),
      - Unburied `WedgeSlopeOp` nose cone, cockpit windshield & aft tail cone,
      - `2`-plate (`16 LDU`) lapped swept monoplane wings + grounded twin underwing jet engine pods,
      - Aft horizontal tailplane + swept red vertical tailfin.
    """
    if thin_wings:
        wing_children = (
            SolidBoxOp(id="engine_pod", x0_studs=6, y0_studs=7, nx_studs=2, ny_studs=4, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
            SolidBoxOp(id="wing_inboard_low", x0_studs=4, y0_studs=7, nx_studs=7, ny_studs=4, z0_plates=3, height_plates=1, target_srgb=fuselage_rgb),
            SolidBoxOp(id="wing_outboard_low", x0_studs=0, y0_studs=8, nx_studs=4, ny_studs=4, z0_plates=3, height_plates=1, target_srgb=fuselage_rgb),
            SolidBoxOp(id="wing_inboard_top", x0_studs=3, y0_studs=8, nx_studs=8, ny_studs=3, z0_plates=4, height_plates=1, target_srgb=fuselage_rgb),
            SolidBoxOp(id="wing_outboard_top", x0_studs=0, y0_studs=9, nx_studs=4, ny_studs=3, z0_plates=4, height_plates=1, target_srgb=accent_rgb),
        )
        tail_z0 = 9
        tail_h = 2
        fin_z0 = 11
    else:
        wing_children = (
            SolidBoxOp(id="engine_pod", x0_studs=6, y0_studs=7, nx_studs=2, ny_studs=4, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
            SolidBoxOp(id="wing_inboard", x0_studs=4, y0_studs=7, nx_studs=7, ny_studs=4, z0_plates=3, height_plates=3, target_srgb=fuselage_rgb),
            SolidBoxOp(id="wing_outboard", x0_studs=0, y0_studs=8, nx_studs=5, ny_studs=4, z0_plates=3, height_plates=3, target_srgb=fuselage_rgb),
        )
        tail_z0 = 6
        tail_h = 3
        fin_z0 = 9

    return BrickSceneDSL(
        title="Swept-Wing Commercial Airliner",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_airliner",
                definition_name="swept_wing_airliner.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="belly_gear", x0_studs=10, y0_studs=1, nx_studs=4, ny_studs=18, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    SolidBoxOp(id="tail_gear", x0_studs=11, y0_studs=19, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    SolidBoxOp(id="nose_plinth", x0_studs=10, y0_studs=0, nx_studs=4, ny_studs=3, z0_plates=3, height_plates=1, target_srgb=fuselage_rgb),
                    WedgeSlopeOp(id="nose_cone", x0_studs=10, y0_studs=0, nx_studs=4, ny_studs=3, z0_plates=4, height_plates=5, slope_dir="+Y", target_srgb=fuselage_rgb),
                    SolidBoxOp(id="cabin_fuselage", x0_studs=10, y0_studs=3, nx_studs=4, ny_studs=16, z0_plates=3, height_plates=6, target_srgb=fuselage_rgb),
                    WedgeSlopeOp(id="cockpit_windshield", x0_studs=10, y0_studs=3, nx_studs=4, ny_studs=2, z0_plates=9, height_plates=2, slope_dir="+Y", target_srgb=DARK_STONE),
                    SolidBoxOp(id="tail_plinth", x0_studs=11, y0_studs=19, nx_studs=2, ny_studs=3, z0_plates=3, height_plates=2, target_srgb=fuselage_rgb),
                    WedgeSlopeOp(id="tail_cone", x0_studs=10, y0_studs=19, nx_studs=4, ny_studs=3, z0_plates=5, height_plates=4, slope_dir="-Y", target_srgb=fuselage_rgb),
                    SymmetryGroupOp(
                        id="swept_wings_sym",
                        mode="MIRROR_X",
                        span_x_studs=24,
                        span_y_studs=22,
                        children=wing_children,
                    ),
                    SolidBoxOp(id="horiz_tailplane", x0_studs=8, y0_studs=16, nx_studs=8, ny_studs=3, z0_plates=tail_z0, height_plates=tail_h, target_srgb=fuselage_rgb),
                    WedgeSlopeOp(id="vertical_tailfin", x0_studs=11, y0_studs=16, nx_studs=2, ny_studs=5, z0_plates=fin_z0, height_plates=6, slope_dir="+Y", target_srgb=accent_rgb),
                ),
                target_srgb=fuselage_rgb,
                semantic_role="VEHICLE_AIRCRAFT",
            ),
        ),
    )


def macro_sailplane_glider(
    body_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    accent_rgb: Tuple[int, int, int] = ROOF_BLUE,
    thin_wings: bool = True,
) -> BrickSceneDSL:
    """
    Distinct high-aspect-ratio sailplane glider archetype (`Phase X3.1` + `Issue #16` `Phase A1`):
      - `26 x 18` stud planform (`wingspan : fuselage_width = 6.5 : 1`),
      - Slender fuselage pod + unburied `WedgeSlopeOp` nose & blue canopy,
      - `2`-plate (`16 LDU`) lapped stepped-chord high-aspect wings + T-tail empennage.
    """
    if thin_wings:
        wing_children = (
            SolidBoxOp(id="wing_support_pad", x0_studs=9, y0_studs=5, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=4, target_srgb=DARK_STONE),
            SolidBoxOp(id="glider_wing_inboard_low", x0_studs=5, y0_studs=5, nx_studs=7, ny_studs=3, z0_plates=4, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="glider_wing_outboard_low", x0_studs=0, y0_studs=5, nx_studs=5, ny_studs=3, z0_plates=4, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="glider_wing_inboard_top", x0_studs=3, y0_studs=6, nx_studs=9, ny_studs=2, z0_plates=5, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="glider_wing_tip_top", x0_studs=1, y0_studs=6, nx_studs=2, ny_studs=2, z0_plates=5, height_plates=1, target_srgb=accent_rgb),
        )
        tail_h = 2
    else:
        wing_children = (
            SolidBoxOp(id="wing_support_pad", x0_studs=9, y0_studs=5, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=4, target_srgb=DARK_STONE),
            SolidBoxOp(id="glider_wing", x0_studs=0, y0_studs=5, nx_studs=12, ny_studs=3, z0_plates=4, height_plates=3, target_srgb=body_rgb),
        )
        tail_h = 3

    return BrickSceneDSL(
        title="High-Aspect Sailplane Glider",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_glider",
                definition_name="sailplane_glider.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="belly_skid", x0_studs=11, y0_studs=2, nx_studs=4, ny_studs=15, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    WedgeSlopeOp(id="glider_nose", x0_studs=11, y0_studs=0, nx_studs=4, ny_studs=3, z0_plates=3, height_plates=4, slope_dir="+Y", target_srgb=body_rgb),
                    SolidBoxOp(id="glider_boom", x0_studs=11, y0_studs=3, nx_studs=4, ny_studs=15, z0_plates=3, height_plates=4, target_srgb=body_rgb),
                    WedgeSlopeOp(id="glider_canopy", x0_studs=12, y0_studs=3, nx_studs=2, ny_studs=4, z0_plates=7, height_plates=2, slope_dir="+Y", target_srgb=accent_rgb),
                    SymmetryGroupOp(
                        id="glider_wings_sym",
                        mode="MIRROR_X",
                        span_x_studs=26,
                        span_y_studs=18,
                        children=wing_children,
                    ),
                    SolidBoxOp(id="t_tail_fin", x0_studs=12, y0_studs=13, nx_studs=2, ny_studs=4, z0_plates=7, height_plates=4, target_srgb=accent_rgb),
                    SolidBoxOp(id="t_tail_plane", x0_studs=10, y0_studs=13, nx_studs=6, ny_studs=3, z0_plates=11, height_plates=tail_h, target_srgb=body_rgb),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_AIRCRAFT",
            ),
        ),
    )


def macro_delta_jet_aircraft(
    body_rgb: Tuple[int, int, int] = STONE_GREY,
    accent_rgb: Tuple[int, int, int] = ROOF_RED,
    thin_wings: bool = True,
) -> BrickSceneDSL:
    """
    Distinct supersonic delta-wing fighter jet archetype (`Phase X3.1` + `Issue #16` `Phase A1`):
      - `22 x 20` stud planform (`wingspan : fuselage_width = 5.5 : 1`),
      - Elongated unburied `WedgeSlopeOp` radome + dark canopy spine,
      - `3`-tier lapped `2`-plate (`16 LDU`) stepped delta planform + grounded intake pylons + swept tailfin.
    """
    if thin_wings:
        wing_children = (
            SolidBoxOp(id="intake_pylon", x0_studs=7, y0_studs=7, nx_studs=2, ny_studs=4, z0_plates=0, height_plates=4, target_srgb=DARK_STONE),
            SolidBoxOp(id="delta_inboard_low", x0_studs=4, y0_studs=7, nx_studs=6, ny_studs=6, z0_plates=4, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="delta_mid_low", x0_studs=2, y0_studs=8, nx_studs=2, ny_studs=5, z0_plates=4, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="delta_tip_low", x0_studs=0, y0_studs=9, nx_studs=2, ny_studs=4, z0_plates=4, height_plates=1, target_srgb=accent_rgb),
            SolidBoxOp(id="delta_root_top", x0_studs=4, y0_studs=8, nx_studs=6, ny_studs=5, z0_plates=5, height_plates=1, target_srgb=body_rgb),
            SolidBoxOp(id="delta_outer_top", x0_studs=0, y0_studs=9, nx_studs=4, ny_studs=4, z0_plates=5, height_plates=1, target_srgb=accent_rgb),
        )
        stab_z0 = 7
        stab_h = 2
        fin_z0 = 9
    else:
        wing_children = (
            SolidBoxOp(id="intake_pylon", x0_studs=7, y0_studs=7, nx_studs=2, ny_studs=4, z0_plates=0, height_plates=4, target_srgb=DARK_STONE),
            SolidBoxOp(id="delta_inboard", x0_studs=3, y0_studs=7, nx_studs=7, ny_studs=6, z0_plates=4, height_plates=3, target_srgb=body_rgb),
            SolidBoxOp(id="delta_outboard", x0_studs=0, y0_studs=9, nx_studs=4, ny_studs=4, z0_plates=4, height_plates=3, target_srgb=accent_rgb),
        )
        stab_z0 = 5
        stab_h = 3
        fin_z0 = 7

    return BrickSceneDSL(
        title="Supersonic Delta-Wing Fighter Jet",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_delta_jet",
                definition_name="delta_jet_aircraft.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="jet_gear_keel", x0_studs=9, y0_studs=1, nx_studs=4, ny_studs=17, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    SolidBoxOp(id="jet_nozzle_skid", x0_studs=10, y0_studs=17, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                    SolidBoxOp(id="jet_nose_plinth", x0_studs=9, y0_studs=0, nx_studs=4, ny_studs=5, z0_plates=3, height_plates=1, target_srgb=body_rgb),
                    WedgeSlopeOp(id="jet_nose", x0_studs=9, y0_studs=0, nx_studs=4, ny_studs=5, z0_plates=4, height_plates=3, slope_dir="+Y", target_srgb=body_rgb),
                    SolidBoxOp(id="jet_fuselage", x0_studs=9, y0_studs=5, nx_studs=4, ny_studs=13, z0_plates=3, height_plates=4, target_srgb=body_rgb),
                    SolidBoxOp(id="jet_tail_nozzle", x0_studs=10, y0_studs=18, nx_studs=2, ny_studs=2, z0_plates=3, height_plates=4, target_srgb=DARK_STONE),
                    WedgeSlopeOp(id="jet_canopy", x0_studs=10, y0_studs=5, nx_studs=2, ny_studs=4, z0_plates=7, height_plates=2, slope_dir="+Y", target_srgb=DARK_STONE),
                    SolidBoxOp(id="jet_spine", x0_studs=10, y0_studs=9, nx_studs=2, ny_studs=6, z0_plates=7, height_plates=2, target_srgb=body_rgb),
                    SymmetryGroupOp(
                        id="delta_wings_sym",
                        mode="MIRROR_X",
                        span_x_studs=22,
                        span_y_studs=20,
                        children=wing_children,
                    ),
                    SolidBoxOp(id="aft_stabilizer", x0_studs=8, y0_studs=15, nx_studs=6, ny_studs=3, z0_plates=stab_z0, height_plates=stab_h, target_srgb=body_rgb),
                    WedgeSlopeOp(id="jet_tailfin", x0_studs=10, y0_studs=14, nx_studs=2, ny_studs=6, z0_plates=fin_z0, height_plates=6, slope_dir="+Y", target_srgb=accent_rgb),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_AIRCRAFT",
            ),
        ),
    )


def macro_medieval_cog_ship(
    hull_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    sail_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """Two-submodel (`sub_hull` + `sub_mast`) square-rigged sailing cog with tapered bowsprit prow, sterncastle, and billowed white square sail."""
    return BrickSceneDSL(
        title="Medieval Sailing Cog Ship",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_hull",
                definition_name="cog_hull.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="keel_foot", x0_studs=1, y0_studs=2, nx_studs=6, ny_studs=14, z0_plates=0, height_plates=3, target_srgb=hull_rgb),
                    SolidBoxOp(id="keel", x0_studs=0, y0_studs=2, nx_studs=8, ny_studs=14, z0_plates=3, height_plates=3, target_srgb=hull_rgb),
                    WedgeSlopeOp(id="bow_prow", x0_studs=1, y0_studs=0, nx_studs=6, ny_studs=4, z0_plates=3, height_plates=6, slope_dir="+Y", target_srgb=hull_rgb),
                    HollowRectWallOp(id="sterncastle", x0_studs=0, y0_studs=11, nx_studs=8, ny_studs=5, z0_plates=6, height_plates=9, wall_studs=1, target_srgb=hull_rgb),
                ),
                landmarks=(
                    LandmarkAST(id="cabin_window", role="WINDOW_FRAME_LATTICE", anchor_to="sterncastle.apex_center"),
                ),
                target_srgb=hull_rgb,
                semantic_role="WATERCRAFT_HULL",
            ),
            SubmodelAST(
                instance_id="sub_mast",
                definition_name="main_mast_and_sail.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_hull", anchor="keel.apex_center", offset_ldu=(-60, -60, 0)),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="mast_deckhouse", x0_studs=1, y0_studs=0, nx_studs=4, ny_studs=4, z0_plates=0, height_plates=3, target_srgb=hull_rgb),
                    SolidBoxOp(id="square_sail", x0_studs=0, y0_studs=1, nx_studs=6, ny_studs=2, z0_plates=3, height_plates=12, target_srgb=sail_rgb),
                    SolidBoxOp(id="mast_top", x0_studs=2, y0_studs=1, nx_studs=2, ny_studs=2, z0_plates=15, height_plates=3, target_srgb=hull_rgb),
                ),
                landmarks=(
                    LandmarkAST(id="mast_pennant", role="CLIP_FLAG_BANNER", anchor_to="mast_top.apex_top", preferred_color_id=4),
                    LandmarkAST(id="crow_pole", role="BAR_POLE_ANTENNA", anchor_to="mast_top.apex_center"),
                ),
                target_srgb=sail_rgb,
                semantic_role="MAST_TOWER",
            ),
        ),
        interfaces=(
            InterfaceAST(upper="sub_mast", lower="sub_hull", family="STUD_TUBE", support_role="BEARING", min_mated_studs=4),
        ),
    )


def macro_mars_explorer_rover(
    body_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    wheel_rgb: Tuple[int, int, int] = (38, 40, 44),
) -> BrickSceneDSL:
    """6-wheel rocker-bogie planetary explorer rover (`10 x 16` studs) with protruding dark tires, cab windshield, and camera mast."""
    return BrickSceneDSL(
        title="Planetary Explorer Rover",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_rover_chassis",
                definition_name="rover_chassis.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="six_wheel_bogies",
                        mode="MIRROR_X",
                        span_x_studs=10,
                        span_y_studs=16,
                        children=(
                            SolidBoxOp(id="wheel_front", x0_studs=0, y0_studs=1, nx_studs=3, ny_studs=2, z0_plates=0, height_plates=3, target_srgb=wheel_rgb),
                            SolidBoxOp(id="wheel_mid", x0_studs=0, y0_studs=7, nx_studs=3, ny_studs=2, z0_plates=0, height_plates=3, target_srgb=wheel_rgb),
                            SolidBoxOp(id="wheel_rear", x0_studs=0, y0_studs=13, nx_studs=3, ny_studs=2, z0_plates=0, height_plates=3, target_srgb=wheel_rgb),
                            SolidBoxOp(id="axle_front", x0_studs=0, y0_studs=0, nx_studs=4, ny_studs=3, z0_plates=3, height_plates=1, target_srgb=DARK_STONE),
                            SolidBoxOp(id="axle_mid", x0_studs=0, y0_studs=6, nx_studs=4, ny_studs=4, z0_plates=3, height_plates=1, target_srgb=DARK_STONE),
                            SolidBoxOp(id="axle_rear", x0_studs=0, y0_studs=13, nx_studs=4, ny_studs=3, z0_plates=3, height_plates=1, target_srgb=DARK_STONE),
                        ),
                    ),
                    SolidBoxOp(id="chassis_tie_deck", x0_studs=2, y0_studs=0, nx_studs=6, ny_studs=16, z0_plates=3, height_plates=1, target_srgb=DARK_STONE),
                    SolidBoxOp(id="chassis_spine", x0_studs=1, y0_studs=0, nx_studs=8, ny_studs=16, z0_plates=4, height_plates=2, target_srgb=body_rgb),
                    WedgeSlopeOp(id="front_canopy", x0_studs=2, y0_studs=0, nx_studs=6, ny_studs=4, z0_plates=6, height_plates=3, slope_dir="+Y", target_srgb=(110, 190, 232)),
                    SolidBoxOp(id="cabin_bay", x0_studs=2, y0_studs=4, nx_studs=6, ny_studs=6, z0_plates=6, height_plates=3, target_srgb=body_rgb),
                    SolidBoxOp(id="solar_array_deck", x0_studs=2, y0_studs=10, nx_studs=6, ny_studs=6, z0_plates=6, height_plates=3, target_srgb=ROOF_BLUE),
                    SolidBoxOp(id="sensor_mast", x0_studs=4, y0_studs=6, nx_studs=2, ny_studs=2, z0_plates=9, height_plates=9, target_srgb=STONE_GREY),
                ),
                landmarks=(
                    LandmarkAST(id="high_gain_dish", role="DOME_ROOF_CAP", anchor_to="solar_array_deck.apex_center"),
                    LandmarkAST(id="mast_antenna", role="BAR_POLE_ANTENNA", anchor_to="sensor_mast.apex_top"),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_ROVER",
            ),
        ),
    )


def macro_locomotive_train_engine(
    boiler_rgb: Tuple[int, int, int] = DARK_STONE,
    cab_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    """Steam locomotive (`6 x 18` studs) with 3 separated wheel pairs, red cowcatcher, long cylindrical boiler, smokestack, and cab."""
    return BrickSceneDSL(
        title="Steam Locomotive Engine",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_loco",
                definition_name="locomotive_engine.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="loco_drive_wheels",
                        mode="MIRROR_X",
                        span_x_studs=6,
                        span_y_studs=18,
                        children=(
                            SolidBoxOp(id="wheel_lead", x0_studs=0, y0_studs=3, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                            SolidBoxOp(id="wheel_mid", x0_studs=0, y0_studs=8, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                            SolidBoxOp(id="wheel_rear", x0_studs=0, y0_studs=13, nx_studs=2, ny_studs=3, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                        ),
                    ),
                    SolidBoxOp(id="center_keel", x0_studs=2, y0_studs=2, nx_studs=2, ny_studs=15, z0_plates=1, height_plates=2, target_srgb=DARK_STONE),
                    SolidBoxOp(id="running_board", x0_studs=0, y0_studs=2, nx_studs=6, ny_studs=16, z0_plates=3, height_plates=2, target_srgb=ROOF_RED),
                    WedgeSlopeOp(id="cowcatcher", x0_studs=0, y0_studs=0, nx_studs=6, ny_studs=3, z0_plates=2, height_plates=3, slope_dir="+Y", target_srgb=ROOF_RED),
                    CylindricalShellOp(id="boiler", x0_studs=1, y0_studs=2, z0_plates=5, diameter_studs=4, length_studs=10, axis="Y", wall_studs=0, target_srgb=boiler_rgb),
                    SolidBoxOp(id="smokestack_base", x0_studs=2, y0_studs=3, nx_studs=2, ny_studs=2, z0_plates=13, height_plates=6, target_srgb=boiler_rgb),
                    SolidBoxOp(id="steam_dome", x0_studs=2, y0_studs=8, nx_studs=2, ny_studs=2, z0_plates=13, height_plates=3, target_srgb=SANDSTONE_TAN),
                    HollowRectWallOp(id="engineer_cab", x0_studs=0, y0_studs=12, nx_studs=6, ny_studs=6, z0_plates=5, height_plates=10, wall_studs=1, target_srgb=cab_rgb),
                    GableRoofOp(id="cab_roof", x0_studs=0, y0_studs=12, nx_studs=6, ny_studs=6, z0_plates=15, height_plates=3, ridge_axis="Y", target_srgb=DARK_STONE),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="cab_rear_entry",
                        x0_studs=2,
                        y0_studs=17,
                        nx_studs=2,
                        ny_studs=1,
                        z0_plates=5,
                        height_plates=8,
                        passage_axis="Y",
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="funnel_cone", role="FINIAL_SPIRE_CONE", anchor_to="smokestack_base.apex_top"),
                    LandmarkAST(id="dome_cap", role="DOME_ROOF_CAP", anchor_to="steam_dome.apex_top"),
                ),
                target_srgb=boiler_rgb,
                semantic_role="VEHICLE_TRAIN",
            ),
        ),
    )


def macro_armored_sentinel_mech(
    armor_rgb: Tuple[int, int, int] = ROOF_BLUE,
    frame_rgb: Tuple[int, int, int] = STONE_GREY,
) -> BrickSceneDSL:
    """
    Bipedal armored sentinel mech (`14 x 10` studs) with 2 widely separated legs & sloped toes,
    compact pelvis waist, angled chest armor, wide outward-extending shoulder arms + forward cannons,
    and visor helmet + antenna.
    """
    return BrickSceneDSL(
        title="Armored Sentinel Mech",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_mech_full",
                definition_name="armored_sentinel_mech.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="biped_legs",
                        mode="MIRROR_X",
                        span_x_studs=14,
                        span_y_studs=10,
                        children=(
                            SolidBoxOp(id="foot", x0_studs=2, y0_studs=2, nx_studs=3, ny_studs=6, z0_plates=0, height_plates=2, target_srgb=frame_rgb),
                            WedgeSlopeOp(id="toe_armor", x0_studs=2, y0_studs=2, nx_studs=3, ny_studs=3, z0_plates=2, height_plates=2, slope_dir="+Y", target_srgb=armor_rgb),
                            SolidBoxOp(id="shin", x0_studs=3, y0_studs=4, nx_studs=2, ny_studs=4, z0_plates=2, height_plates=10, target_srgb=armor_rgb),
                        ),
                    ),
                    SolidBoxOp(id="pelvis_bridge", x0_studs=3, y0_studs=4, nx_studs=8, ny_studs=4, z0_plates=12, height_plates=3, target_srgb=frame_rgb),
                    SolidBoxOp(id="chest_core", x0_studs=4, y0_studs=3, nx_studs=6, ny_studs=5, z0_plates=15, height_plates=8, target_srgb=armor_rgb),
                    WedgeSlopeOp(id="chest_glacis", x0_studs=4, y0_studs=2, nx_studs=6, ny_studs=2, z0_plates=17, height_plates=5, slope_dir="+Y", target_srgb=COTTAGE_WHITE),
                    SymmetryGroupOp(
                        id="shoulder_arms",
                        mode="MIRROR_X",
                        span_x_studs=14,
                        span_y_studs=10,
                        children=(
                            SolidBoxOp(id="arm_mount_yoke", x0_studs=1, y0_studs=4, nx_studs=4, ny_studs=3, z0_plates=17, height_plates=2, target_srgb=frame_rgb),
                            SolidBoxOp(id="forearm_cannon", x0_studs=0, y0_studs=2, nx_studs=2, ny_studs=5, z0_plates=19, height_plates=2, target_srgb=COTTAGE_WHITE),
                            SolidBoxOp(id="pauldron", x0_studs=0, y0_studs=3, nx_studs=3, ny_studs=4, z0_plates=21, height_plates=4, target_srgb=armor_rgb),
                        ),
                    ),
                    SolidBoxOp(id="neck_post", x0_studs=5, y0_studs=4, nx_studs=4, ny_studs=3, z0_plates=23, height_plates=2, target_srgb=frame_rgb),
                    SolidBoxOp(id="sensor_head", x0_studs=5, y0_studs=3, nx_studs=4, ny_studs=4, z0_plates=25, height_plates=3, target_srgb=COTTAGE_WHITE),
                    SolidBoxOp(id="visor_eye", x0_studs=5, y0_studs=2, nx_studs=4, ny_studs=1, z0_plates=26, height_plates=1, target_srgb=(110, 190, 232)),
                    ConeRoofOp(id="helmet_crest", x0_studs=5, y0_studs=3, diameter_studs=4, z0_plates=28, height_plates=3, shape="CONE", target_srgb=armor_rgb),
                ),
                landmarks=(
                    LandmarkAST(id="head_comms", role="BAR_POLE_ANTENNA", anchor_to="helmet_crest.apex_top"),
                ),
                target_srgb=armor_rgb,
                semantic_role="MECH_UPPER",
            ),
        ),
    )


def macro_domed_observatory_temple(
    wall_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    dome_rgb: Tuple[int, int, int] = STONE_GREY,
    has_door: bool = True,
) -> BrickSceneDSL:
    """Domed planetarium observatory with cylindrical rotunda drum, entrance portico pediment, and tall cupola dome."""
    cuts = (
        (
            ArchOpeningCutout(
                id="rotunda_portal",
                x0_studs=4,
                y0_studs=0,
                nx_studs=4,
                ny_studs=3,
                z0_plates=0,
                spring_plates=6,
                crown_plates=9,
                passage_axis="Y",
            ),
        )
        if has_door
        else ()
    )
    return BrickSceneDSL(
        title="Domed Observatory Rotunda",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_rotunda",
                definition_name="observatory_rotunda.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowCylinderOp(id="drum_walls", x0_studs=0, y0_studs=2, diameter_studs=12, z0_plates=0, height_plates=12, wall_studs=2, target_srgb=wall_rgb),
                    SolidBoxOp(id="entrance_portico", x0_studs=3, y0_studs=0, nx_studs=6, ny_studs=4, z0_plates=0, height_plates=10, target_srgb=wall_rgb),
                    GableRoofOp(id="portico_pediment", x0_studs=3, y0_studs=0, nx_studs=6, ny_studs=4, z0_plates=10, height_plates=3, ridge_axis="Y", target_srgb=dome_rgb),
                    ConeRoofOp(id="cupola_dome", x0_studs=1, y0_studs=3, diameter_studs=10, z0_plates=12, height_plates=12, shape="CONE", segments=16, target_srgb=dome_rgb),
                    SolidBoxOp(id="telescope_shutter_ridge", x0_studs=5, y0_studs=3, nx_studs=2, ny_studs=6, z0_plates=15, height_plates=7, target_srgb=DARK_STONE),
                ),
                cutouts=cuts,
                landmarks=(
                    LandmarkAST(id="apex_dome_cap", role="DOME_ROOF_CAP", anchor_to="cupola_dome.apex_top"),
                ),
                target_srgb=wall_rgb,
                semantic_role="OBSERVATORY_ROTUNDA",
            ),
        ),
    )


def macro_suspension_truss_bridge(
    stone_rgb: Tuple[int, int, int] = STONE_GREY,
    tower_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    """Twin-pylon suspension bridge with passable central waterway arch, continuous deck, and twin towers."""
    return BrickSceneDSL(
        title="Twin-Pylon Suspension Bridge",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_bridge_span",
                definition_name="suspension_span.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="main_span", x0_studs=0, y0_studs=0, nx_studs=16, ny_studs=6, z0_plates=0, height_plates=12, target_srgb=stone_rgb),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="waterway_arch",
                        x0_studs=5,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=6,
                        z0_plates=0,
                        spring_plates=6,
                        crown_plates=9,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=stone_rgb,
                semantic_role="BRIDGE_DECK",
            ),
            SubmodelAST(
                instance_id="sub_west_pylon",
                definition_name="west_suspension_pylon.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_bridge_span", anchor="nw_corner_wall_top", offset_ldu=(20, 0, 0)),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="w_pylon", x0_studs=0, y0_studs=0, nx_studs=3, ny_studs=6, z0_plates=0, height_plates=15, target_srgb=tower_rgb),
                ),
                landmarks=(LandmarkAST(id="w_beacon", role="BAR_POLE_ANTENNA", anchor_to="w_pylon.apex_top"),),
                target_srgb=tower_rgb,
                semantic_role="PYLON_TOWER",
            ),
            SubmodelAST(
                instance_id="sub_east_pylon",
                definition_name="east_suspension_pylon.ldr",
                anchor_to=AnchorRefAST(instance_id="sub_bridge_span", anchor="ne_corner_wall_top", offset_ldu=(-80, 0, 0)),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(id="e_pylon", x0_studs=0, y0_studs=0, nx_studs=3, ny_studs=6, z0_plates=0, height_plates=15, target_srgb=tower_rgb),
                ),
                landmarks=(LandmarkAST(id="e_beacon", role="BAR_POLE_ANTENNA", anchor_to="e_pylon.apex_top"),),
                target_srgb=tower_rgb,
                semantic_role="PYLON_TOWER",
            ),
        ),
        interfaces=(
            InterfaceAST(upper="sub_west_pylon", lower="sub_bridge_span", family="STUD_TUBE", support_role="BEARING", min_mated_studs=4),
            InterfaceAST(upper="sub_east_pylon", lower="sub_bridge_span", family="STUD_TUBE", support_role="BEARING", min_mated_studs=4),
        ),
    )


def macro_multi_wing_manor(
    wall_rgb: Tuple[int, int, int] = SANDSTONE_TAN,
    roof_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    """Symmetric multi-wing manor house with central arched hall, SymmetryGroupOp wings, windows, and gable roofs."""
    return BrickSceneDSL(
        title="Symmetric Multi-Wing Manor Hall",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_manor_hall",
                definition_name="manor_central_and_wings.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(id="central_hall", x0_studs=4, y0_studs=0, nx_studs=8, ny_studs=10, z0_plates=0, height_plates=12, wall_studs=1, target_srgb=wall_rgb),
                    GableRoofOp(id="central_roof", x0_studs=4, y0_studs=0, nx_studs=8, ny_studs=10, z0_plates=12, height_plates=6, ridge_axis="Y", target_srgb=roof_rgb),
                    SymmetryGroupOp(
                        id="flanking_wings",
                        mode="MIRROR_X",
                        span_x_studs=16,
                        span_y_studs=10,
                        children=(
                            HollowRectWallOp(id="wing_wall", x0_studs=0, y0_studs=2, nx_studs=5, ny_studs=6, z0_plates=0, height_plates=9, wall_studs=1, target_srgb=wall_rgb),
                            GableRoofOp(id="wing_roof", x0_studs=0, y0_studs=2, nx_studs=5, ny_studs=6, z0_plates=9, height_plates=6, ridge_axis="X", target_srgb=roof_rgb),
                        ),
                    ),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="manor_entry",
                        x0_studs=6,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=2,
                        z0_plates=0,
                        spring_plates=6,
                        crown_plates=9,
                        passage_axis="Y",
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="roof_crest", role="FINIAL_SPIRE_CONE", anchor_to="central_roof.apex_center"),
                    LandmarkAST(id="dormer_window", role="WINDOW_FRAME_LATTICE", anchor_to="front_wall_mid"),
                ),
                target_srgb=wall_rgb,
                semantic_role="MULTI_WING_BUILDING",
            ),
        ),
    )


MACRO_REGISTRY: Dict[str, Callable[..., BrickSceneDSL]] = {
    "courtyard_single_tower_castle": macro_courtyard_single_tower_castle,
    "twin_tower_gatehouse": macro_twin_tower_gatehouse,
    "four_tower_fortress": macro_four_tower_fortress,
    "gable_cottage": macro_gable_cottage,
    "bell_chapel": macro_bell_chapel,
    "arched_viaduct_bridge": macro_arched_viaduct_bridge,
    "triumphal_arch_monument": macro_triumphal_arch_monument,
    "coastal_lighthouse": macro_coastal_lighthouse,
    "stepped_ziggurat": macro_stepped_ziggurat,
    "colonnade_pavilion": macro_colonnade_pavilion,
    "tiered_pagoda_tower": macro_tiered_pagoda_tower,
    "walled_courtyard": macro_walled_courtyard,
}

OPEN_DOMAIN_MACRO_REGISTRY: Dict[str, Callable[..., BrickSceneDSL]] = {
    "biplane_aircraft": macro_biplane_aircraft,
    "swept_wing_airliner": macro_swept_wing_airliner,
    "sailplane_glider": macro_sailplane_glider,
    "delta_jet_aircraft": macro_delta_jet_aircraft,
    "medieval_cog_ship": macro_medieval_cog_ship,
    "mars_explorer_rover": macro_mars_explorer_rover,
    "locomotive_train_engine": macro_locomotive_train_engine,
    "armored_sentinel_mech": macro_armored_sentinel_mech,
    "domed_observatory_temple": macro_domed_observatory_temple,
    "suspension_truss_bridge": macro_suspension_truss_bridge,
    "multi_wing_manor": macro_multi_wing_manor,
    **MULTI_DOMAIN_MACRO_REGISTRY,
}

ALL_MACRO_REGISTRY: Dict[str, Callable[..., BrickSceneDSL]] = {
    **MACRO_REGISTRY,
    **OPEN_DOMAIN_MACRO_REGISTRY,
}
