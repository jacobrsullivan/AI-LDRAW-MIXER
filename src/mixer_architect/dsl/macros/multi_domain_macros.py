"""
Multi-Domain Parametric `BrickSceneDSL` Macros (`mixer_architect/dsl/macros/multi_domain_macros.py`).

Extends `Route A` procedural synthesis across:
  - Architectural Facilities: `arched_aircraft_hangar`
  - Everyday Automobiles: `roadster_sports_car`, `utility_pickup_truck`, `transit_city_bus`
  - Robotics & Droids: `humanoid_android_robot`, `wheeled_rover_droid`, `quadruped_walker_bot`
  - Furniture: `high_back_chair`, `trestle_table_desk`, `tiered_bookshelf_cabinet`,
    `upholstered_sofa_bench`, `headboard_bed_frame`
  - Iconic Tabletop Objects: `sculpted_teapot_vessel`, `banded_treasure_chest`,
    `tall_grandfather_clock`, `grand_keyboard_piano`, `table_lantern_lamp`

Every macro is strictly `-Z` monotone-insertable (zero downward-hanging undercuts), forms a
single table-excluded mechanical clutch component, and exposes clean top surfaces for
`OPEN_CATALOG` slope/curve/tile resurfacing (`planner/domain_sculpting.py`).
"""

from __future__ import annotations

from typing import Callable, Dict, Tuple

from mixer_architect.contracts import FoundationPolicySpec
from mixer_architect.dsl.schema import (
    ArchOpeningCutout,
    BrickSceneDSL,
    ConeRoofOp,
    GableRoofOp,
    HollowCylinderOp,
    HollowRectWallOp,
    LandmarkAST,
    RectOpeningCutout,
    SolidBoxOp,
    SubmodelAST,
    SymmetryGroupOp,
    WedgeSlopeOp,
)

STONE_GREY: Tuple[int, int, int] = (160, 165, 169)
DARK_STONE: Tuple[int, int, int] = (100, 100, 100)
CHARCOAL_BLACK: Tuple[int, int, int] = (38, 40, 44)
ROOF_RED: Tuple[int, int, int] = (180, 35, 30)
ROOF_BLUE: Tuple[int, int, int] = (30, 90, 168)
BRIGHT_YELLOW: Tuple[int, int, int] = (238, 195, 28)
FOREST_GREEN: Tuple[int, int, int] = (36, 128, 62)
GOLD_BRASS: Tuple[int, int, int] = (212, 168, 52)
SANDSTONE_TAN: Tuple[int, int, int] = (215, 186, 140)
COTTAGE_WHITE: Tuple[int, int, int] = (244, 244, 244)
TIMBER_BROWN: Tuple[int, int, int] = (95, 49, 9)
GLASS_CYAN: Tuple[int, int, int] = (110, 190, 232)


# ---------------------------------------------------------------------------
# 1. Architectural Facility: Arched Aircraft Hangar / Vehicle Depot
# ---------------------------------------------------------------------------


def macro_arched_aircraft_hangar(
    wall_rgb: Tuple[int, int, int] = STONE_GREY,
    roof_rgb: Tuple[int, int, int] = DARK_STONE,
) -> BrickSceneDSL:
    """Wide barrel-vaulted aircraft hangar / depot with passable arched bay portal and ridge vents."""
    return BrickSceneDSL(
        title="Barrel-Vaulted Aircraft Hangar",
        foundation_policy=FoundationPolicySpec.CLUTCHED_BASEPLATE,
        submodels=(
            SubmodelAST(
                instance_id="sub_aircraft_hangar",
                definition_name="arched_aircraft_hangar.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(
                        id="hangar_walls",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=16,
                        ny_studs=14,
                        z0_plates=0,
                        height_plates=12,
                        wall_studs=2,
                        target_srgb=wall_rgb,
                    ),
                    GableRoofOp(
                        id="hangar_lower_shoulders",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=16,
                        ny_studs=14,
                        z0_plates=12,
                        height_plates=6,
                        ridge_axis="Y",
                        target_srgb=roof_rgb,
                    ),
                    SolidBoxOp(
                        id="hangar_vault_crown",
                        x0_studs=4,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=14,
                        z0_plates=16,
                        height_plates=3,
                        target_srgb=roof_rgb,
                    ),
                    SolidBoxOp(
                        id="hangar_ridge_lantern",
                        x0_studs=7,
                        y0_studs=3,
                        nx_studs=2,
                        ny_studs=8,
                        z0_plates=19,
                        height_plates=2,
                        target_srgb=ROOF_RED,
                    ),
                ),
                cutouts=(
                    ArchOpeningCutout(
                        id="hangar_bay_portal",
                        x0_studs=4,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=3,
                        z0_plates=0,
                        spring_plates=6,
                        crown_plates=9,
                        passage_axis="Y",
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="airfield_beacon", role="BAR_POLE_ANTENNA", anchor_to="hangar_ridge_lantern.apex_top"),
                ),
                target_srgb=wall_rgb,
                semantic_role="BUILDING_HANGAR",
            ),
        ),
    )


# ---------------------------------------------------------------------------
# 2. Everyday Automobiles: Sports Car / Convertible, Pickup Truck, City Bus
# ---------------------------------------------------------------------------


def macro_roadster_sports_car(
    body_rgb: Tuple[int, int, int] = ROOF_RED,
    trim_rgb: Tuple[int, int, int] = CHARCOAL_BLACK,
    open_top: bool = False,
) -> BrickSceneDSL:
    """
    Low-slung sports car / convertible automobile (`8 x 16` studs) with 4 separated wheel pods,
    raked front hood wedge, windscreen slope, cockpit/roof deck, and raised rear spoiler wing.
    """
    cabin_prims = (
        (
            WedgeSlopeOp(
                id="windscreen",
                x0_studs=1,
                y0_studs=5,
                nx_studs=6,
                ny_studs=2,
                z0_plates=6,
                height_plates=3,
                slope_dir="+Y",
                target_srgb=GLASS_CYAN,
            ),
            HollowRectWallOp(
                id="open_cockpit_tub",
                x0_studs=1,
                y0_studs=7,
                nx_studs=6,
                ny_studs=5,
                z0_plates=6,
                height_plates=3,
                wall_studs=1,
                target_srgb=trim_rgb,
            ),
        )
        if open_top
        else (
            WedgeSlopeOp(
                id="windscreen",
                x0_studs=1,
                y0_studs=5,
                nx_studs=6,
                ny_studs=3,
                z0_plates=6,
                height_plates=3,
                slope_dir="+Y",
                target_srgb=GLASS_CYAN,
            ),
            SolidBoxOp(
                id="coupe_roof",
                x0_studs=1,
                y0_studs=8,
                nx_studs=6,
                ny_studs=3,
                z0_plates=6,
                height_plates=3,
                target_srgb=body_rgb,
            ),
            WedgeSlopeOp(
                id="fastback_glass",
                x0_studs=1,
                y0_studs=11,
                nx_studs=6,
                ny_studs=3,
                z0_plates=6,
                height_plates=3,
                slope_dir="-Y",
                target_srgb=GLASS_CYAN,
            ),
        )
    )
    return BrickSceneDSL(
        title="Convertible Roadster Automobile" if open_top else "Aerodynamic Sports Car",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_sports_car",
                definition_name="roadster_sports_car.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="car_wheels",
                        mode="MIRROR_X",
                        span_x_studs=8,
                        span_y_studs=16,
                        children=(
                            SolidBoxOp(
                                id="front_wheel",
                                x0_studs=0,
                                y0_studs=2,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                            SolidBoxOp(
                                id="rear_wheel",
                                x0_studs=0,
                                y0_studs=12,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="car_undercarriage",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=8,
                        ny_studs=15,
                        z0_plates=3,
                        height_plates=1,
                        target_srgb=trim_rgb,
                    ),
                    SolidBoxOp(
                        id="body_deck_core",
                        x0_studs=1,
                        y0_studs=1,
                        nx_studs=6,
                        ny_studs=15,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="side_skirts",
                        x0_studs=0,
                        y0_studs=4,
                        nx_studs=8,
                        ny_studs=8,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="rear_valance",
                        x0_studs=0,
                        y0_studs=14,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                    WedgeSlopeOp(
                        id="front_bumper_lip",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=4,
                        height_plates=2,
                        slope_dir="+Y",
                        target_srgb=body_rgb,
                    ),
                    WedgeSlopeOp(
                        id="front_splitter_hood",
                        x0_studs=1,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=5,
                        z0_plates=4,
                        height_plates=2,
                        slope_dir="+Y",
                        target_srgb=body_rgb,
                    ),
                    *cabin_prims,
                    SolidBoxOp(
                        id="rear_spoiler_wing",
                        x0_studs=0,
                        y0_studs=14,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=6,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_AUTOMOBILE",
            ),
        ),
    )


def macro_utility_pickup_truck(
    body_rgb: Tuple[int, int, int] = BRIGHT_YELLOW,
    trim_rgb: Tuple[int, int, int] = CHARCOAL_BLACK,
) -> BrickSceneDSL:
    """Utility pickup truck (`8 x 16` studs) with 4 wheel pods, bluff hood, tall glass cab, and open cargo bed."""
    return BrickSceneDSL(
        title="Utility Pickup Truck",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_pickup_truck",
                definition_name="utility_pickup_truck.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="truck_wheels",
                        mode="MIRROR_X",
                        span_x_studs=8,
                        span_y_studs=16,
                        children=(
                            SolidBoxOp(
                                id="front_tire",
                                x0_studs=0,
                                y0_studs=2,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=trim_rgb,
                            ),
                            SolidBoxOp(
                                id="rear_tire",
                                x0_studs=0,
                                y0_studs=12,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=trim_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="truck_frame_rails",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=16,
                        z0_plates=3,
                        height_plates=1,
                        target_srgb=trim_rgb,
                    ),
                    SolidBoxOp(
                        id="truck_sill_core",
                        x0_studs=1,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=16,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="truck_front_bumper",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=4,
                        height_plates=1,
                        target_srgb=STONE_GREY,
                    ),
                    SolidBoxOp(
                        id="truck_running_boards",
                        x0_studs=0,
                        y0_studs=4,
                        nx_studs=8,
                        ny_studs=8,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="truck_rear_bumper",
                        x0_studs=0,
                        y0_studs=14,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=4,
                        height_plates=2,
                        target_srgb=STONE_GREY,
                    ),
                    WedgeSlopeOp(
                        id="engine_hood",
                        x0_studs=1,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=5,
                        z0_plates=6,
                        height_plates=3,
                        slope_dir="+Y",
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="truck_cab",
                        x0_studs=1,
                        y0_studs=5,
                        nx_studs=6,
                        ny_studs=5,
                        z0_plates=6,
                        height_plates=3,
                        target_srgb=body_rgb,
                    ),
                    WedgeSlopeOp(
                        id="cab_windshield",
                        x0_studs=1,
                        y0_studs=4,
                        nx_studs=6,
                        ny_studs=2,
                        z0_plates=9,
                        height_plates=3,
                        slope_dir="+Y",
                        target_srgb=GLASS_CYAN,
                    ),
                    SolidBoxOp(
                        id="truck_cab_windows",
                        x0_studs=1,
                        y0_studs=6,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=9,
                        height_plates=3,
                        target_srgb=GLASS_CYAN,
                    ),
                    SolidBoxOp(
                        id="cab_roof_visor",
                        x0_studs=1,
                        y0_studs=6,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=12,
                        height_plates=1,
                        target_srgb=COTTAGE_WHITE,
                    ),
                    HollowRectWallOp(
                        id="open_cargo_bed",
                        x0_studs=0,
                        y0_studs=10,
                        nx_studs=8,
                        ny_studs=6,
                        z0_plates=6,
                        height_plates=4,
                        wall_studs=1,
                        target_srgb=body_rgb,
                    ),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_TRUCK",
            ),
        ),
    )


def macro_transit_city_bus(
    body_rgb: Tuple[int, int, int] = ROOF_RED,
    roof_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """Long passenger transit city bus (`8 x 18` studs) with panoramic window band, destination brow, and roof AC pods."""
    return BrickSceneDSL(
        title="Passenger Transit City Bus",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_city_bus",
                definition_name="transit_city_bus.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="bus_wheels",
                        mode="MIRROR_X",
                        span_x_studs=8,
                        span_y_studs=18,
                        children=(
                            SolidBoxOp(
                                id="front_bus_wheel",
                                x0_studs=0,
                                y0_studs=2,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                            SolidBoxOp(
                                id="rear_bus_wheel",
                                x0_studs=0,
                                y0_studs=14,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="bus_chassis_frame",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=18,
                        z0_plates=3,
                        height_plates=1,
                        target_srgb=CHARCOAL_BLACK,
                    ),
                    SolidBoxOp(
                        id="bus_lower_skirt",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=18,
                        z0_plates=4,
                        height_plates=5,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="bus_window_band",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=18,
                        z0_plates=9,
                        height_plates=3,
                        target_srgb=GLASS_CYAN,
                    ),
                    WedgeSlopeOp(
                        id="bus_front_brow",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=12,
                        height_plates=3,
                        slope_dir="+Y",
                        target_srgb=roof_rgb,
                    ),
                    SolidBoxOp(
                        id="bus_roof_deck",
                        x0_studs=0,
                        y0_studs=2,
                        nx_studs=8,
                        ny_studs=16,
                        z0_plates=12,
                        height_plates=3,
                        target_srgb=roof_rgb,
                    ),
                    SolidBoxOp(
                        id="bus_hvac_pod",
                        x0_studs=2,
                        y0_studs=7,
                        nx_studs=4,
                        ny_studs=5,
                        z0_plates=15,
                        height_plates=1,
                        target_srgb=STONE_GREY,
                    ),
                ),
                target_srgb=body_rgb,
                semantic_role="VEHICLE_BUS",
            ),
        ),
    )


# ---------------------------------------------------------------------------
# 3. Robotics & Droids: Humanoid Robot, Wheeled Droid, Quadruped Spider Bot
# ---------------------------------------------------------------------------


def macro_humanoid_android_robot(
    body_rgb: Tuple[int, int, int] = ROOF_BLUE,
    accent_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """
    Bipedal humanoid service robot with 2 clearly separated legs & forward feet, tapered waist,
    outward-extending forearms + shoulders (`12`-stud arm span), distinct neck, and visor head + antenna.
    """
    return BrickSceneDSL(
        title="Humanoid Android Service Robot",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_humanoid_robot",
                definition_name="humanoid_android_robot.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="biped_stance",
                        mode="MIRROR_X",
                        span_x_studs=12,
                        span_y_studs=8,
                        children=(
                            SolidBoxOp(
                                id="robot_foot",
                                x0_studs=2,
                                y0_studs=1,
                                nx_studs=3,
                                ny_studs=5,
                                z0_plates=0,
                                height_plates=2,
                                target_srgb=DARK_STONE,
                            ),
                            WedgeSlopeOp(
                                id="robot_toe",
                                x0_studs=2,
                                y0_studs=1,
                                nx_studs=3,
                                ny_studs=2,
                                z0_plates=2,
                                height_plates=2,
                                slope_dir="+Y",
                                target_srgb=accent_rgb,
                            ),
                            SolidBoxOp(
                                id="robot_leg",
                                x0_studs=3,
                                y0_studs=3,
                                nx_studs=2,
                                ny_studs=3,
                                z0_plates=2,
                                height_plates=8,
                                target_srgb=accent_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="pelvis_waist",
                        x0_studs=3,
                        y0_studs=3,
                        nx_studs=6,
                        ny_studs=3,
                        z0_plates=10,
                        height_plates=3,
                        target_srgb=DARK_STONE,
                    ),
                    SolidBoxOp(
                        id="torso_chest",
                        x0_studs=3,
                        y0_studs=2,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=13,
                        height_plates=6,
                        target_srgb=body_rgb,
                    ),
                    WedgeSlopeOp(
                        id="chest_plate",
                        x0_studs=4,
                        y0_studs=1,
                        nx_studs=4,
                        ny_studs=2,
                        z0_plates=14,
                        height_plates=4,
                        slope_dir="+Y",
                        target_srgb=accent_rgb,
                    ),
                    SymmetryGroupOp(
                        id="extending_arms",
                        mode="MIRROR_X",
                        span_x_studs=12,
                        span_y_studs=8,
                        children=(
                            SolidBoxOp(
                                id="elbow_bridge",
                                x0_studs=1,
                                y0_studs=2,
                                nx_studs=3,
                                ny_studs=4,
                                z0_plates=13,
                                height_plates=2,
                                target_srgb=DARK_STONE,
                            ),
                            SolidBoxOp(
                                id="forearm_hand",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=5,
                                z0_plates=15,
                                height_plates=2,
                                target_srgb=accent_rgb,
                            ),
                            SolidBoxOp(
                                id="shoulder_arm",
                                x0_studs=0,
                                y0_studs=2,
                                nx_studs=3,
                                ny_studs=3,
                                z0_plates=17,
                                height_plates=3,
                                target_srgb=body_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="neck_collar",
                        x0_studs=4,
                        y0_studs=3,
                        nx_studs=4,
                        ny_studs=2,
                        z0_plates=19,
                        height_plates=2,
                        target_srgb=DARK_STONE,
                    ),
                    SolidBoxOp(
                        id="robot_head",
                        x0_studs=4,
                        y0_studs=2,
                        nx_studs=4,
                        ny_studs=4,
                        z0_plates=21,
                        height_plates=3,
                        target_srgb=accent_rgb,
                    ),
                    SolidBoxOp(
                        id="eye_visor",
                        x0_studs=4,
                        y0_studs=1,
                        nx_studs=4,
                        ny_studs=1,
                        z0_plates=22,
                        height_plates=1,
                        target_srgb=GLASS_CYAN,
                    ),
                    ConeRoofOp(
                        id="head_crown",
                        x0_studs=4,
                        y0_studs=2,
                        diameter_studs=4,
                        z0_plates=24,
                        height_plates=3,
                        shape="CONE",
                        target_srgb=body_rgb,
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="robot_antenna", role="BAR_POLE_ANTENNA", anchor_to="head_crown.apex_top"),
                ),
                target_srgb=body_rgb,
                semantic_role="ROBOT_HUMANOID",
            ),
        ),
    )


def macro_wheeled_rover_droid(
    body_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    accent_rgb: Tuple[int, int, int] = ROOF_BLUE,
) -> BrickSceneDSL:
    """Astromech / wheeled delivery droid with twin flanking drive struts, cylindrical body, and domed sensor head."""
    return BrickSceneDSL(
        title="Wheeled Astromech Delivery Droid",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_wheeled_droid",
                definition_name="wheeled_rover_droid.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="droid_drive_tracks",
                        mode="MIRROR_X",
                        span_x_studs=10,
                        span_y_studs=8,
                        children=(
                            SolidBoxOp(
                                id="wheel_pod",
                                x0_studs=0,
                                y0_studs=1,
                                nx_studs=2,
                                ny_studs=6,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                            SolidBoxOp(
                                id="side_strut",
                                x0_studs=0,
                                y0_studs=2,
                                nx_studs=2,
                                ny_studs=4,
                                z0_plates=3,
                                height_plates=9,
                                target_srgb=accent_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="center_caster",
                        x0_studs=4,
                        y0_studs=1,
                        nx_studs=2,
                        ny_studs=6,
                        z0_plates=0,
                        height_plates=3,
                        target_srgb=DARK_STONE,
                    ),
                    SolidBoxOp(
                        id="axle_yoke",
                        x0_studs=0,
                        y0_studs=2,
                        nx_studs=10,
                        ny_studs=4,
                        z0_plates=3,
                        height_plates=3,
                        target_srgb=body_rgb,
                    ),
                    HollowCylinderOp(
                        id="droid_drum",
                        x0_studs=2,
                        y0_studs=1,
                        diameter_studs=6,
                        z0_plates=6,
                        height_plates=9,
                        wall_studs=3,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="shoulder_yoke",
                        x0_studs=1,
                        y0_studs=2,
                        nx_studs=8,
                        ny_studs=4,
                        z0_plates=12,
                        height_plates=2,
                        target_srgb=accent_rgb,
                    ),
                    ConeRoofOp(
                        id="droid_dome_head",
                        x0_studs=2,
                        y0_studs=1,
                        diameter_studs=6,
                        z0_plates=15,
                        height_plates=5,
                        shape="CONE",
                        target_srgb=accent_rgb,
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="droid_eye_cap", role="DOME_ROOF_CAP", anchor_to="droid_dome_head.apex_top"),
                    LandmarkAST(id="droid_periscope", role="BAR_POLE_ANTENNA", anchor_to="shoulder_yoke.apex_center"),
                ),
                target_srgb=body_rgb,
                semantic_role="ROBOT_DROID",
            ),
        ),
    )


def macro_quadruped_walker_bot(
    body_rgb: Tuple[int, int, int] = DARK_STONE,
    accent_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    """Four-legged spider / quadruped walker robot with 4 splayed corner legs, elevated carapace, and sensor turret."""
    return BrickSceneDSL(
        title="Quadruped Spider Walker Robot",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_spider_bot",
                definition_name="quadruped_walker_bot.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="quad_splayed_legs",
                        mode="RADIAL_C4",
                        span_x_studs=14,
                        span_y_studs=14,
                        children=(
                            SolidBoxOp(
                                id="claw_foot",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=3,
                                ny_studs=3,
                                z0_plates=0,
                                height_plates=6,
                                target_srgb=CHARCOAL_BLACK,
                            ),
                            SolidBoxOp(
                                id="femur_joint",
                                x0_studs=1,
                                y0_studs=1,
                                nx_studs=4,
                                ny_studs=4,
                                z0_plates=6,
                                height_plates=3,
                                target_srgb=accent_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="spider_chassis",
                        x0_studs=3,
                        y0_studs=3,
                        nx_studs=8,
                        ny_studs=8,
                        z0_plates=6,
                        height_plates=6,
                        target_srgb=body_rgb,
                    ),
                    WedgeSlopeOp(
                        id="mandible_visor",
                        x0_studs=4,
                        y0_studs=2,
                        nx_studs=6,
                        ny_studs=3,
                        z0_plates=9,
                        height_plates=3,
                        slope_dir="+Y",
                        target_srgb=accent_rgb,
                    ),
                    ConeRoofOp(
                        id="carapace_dome",
                        x0_studs=4,
                        y0_studs=4,
                        diameter_studs=6,
                        z0_plates=12,
                        height_plates=6,
                        shape="CONE",
                        target_srgb=body_rgb,
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="turret_antenna", role="BAR_POLE_ANTENNA", anchor_to="carapace_dome.apex_top"),
                ),
                target_srgb=body_rgb,
                semantic_role="ROBOT_QUADRUPED",
            ),
        ),
    )


# ---------------------------------------------------------------------------
# 4. Furniture: Chair, Table/Desk, Bookshelf/Cabinet, Sofa/Bench, Canopy Bed
# ---------------------------------------------------------------------------


def macro_high_back_chair(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    cushion_rgb: Tuple[int, int, int] = ROOF_RED,
) -> BrickSceneDSL:
    """Classic high-back dining / armchair (`8 x 6` studs) with 4 corner legs, cushioned seat, armrests, and tall backrest."""
    return BrickSceneDSL(
        title="High-Back Wooden Dining Chair",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_chair",
                definition_name="high_back_chair.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="chair_four_legs",
                        mode="MIRROR_X",
                        span_x_studs=8,
                        span_y_studs=6,
                        children=(
                            SolidBoxOp(
                                id="front_chair_leg",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=6,
                                target_srgb=wood_rgb,
                            ),
                            SolidBoxOp(
                                id="rear_chair_leg",
                                x0_studs=0,
                                y0_studs=4,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=6,
                                target_srgb=wood_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="seat_frame",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=6,
                        z0_plates=6,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="seat_cushion",
                        x0_studs=2,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=4,
                        z0_plates=8,
                        height_plates=1,
                        target_srgb=cushion_rgb,
                    ),
                    SymmetryGroupOp(
                        id="chair_armrests",
                        mode="MIRROR_X",
                        span_x_studs=8,
                        span_y_studs=6,
                        children=(
                            SolidBoxOp(
                                id="chair_arm",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=4,
                                z0_plates=8,
                                height_plates=2,
                                target_srgb=wood_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="backrest_stiles",
                        x0_studs=1,
                        y0_studs=4,
                        nx_studs=6,
                        ny_studs=2,
                        z0_plates=8,
                        height_plates=8,
                        target_srgb=wood_rgb,
                    ),
                    WedgeSlopeOp(
                        id="backrest_crest",
                        x0_studs=1,
                        y0_studs=4,
                        nx_studs=6,
                        ny_studs=2,
                        z0_plates=16,
                        height_plates=3,
                        slope_dir="+Y",
                        target_srgb=wood_rgb,
                    ),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="slat_back_window",
                        x0_studs=3,
                        y0_studs=4,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=9,
                        height_plates=6,
                        passage_axis="Y",
                    ),
                ),
                target_srgb=wood_rgb,
                semantic_role="FURNITURE_CHAIR",
            ),
        ),
    )


def macro_trestle_table_desk(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    inlay_rgb: Tuple[int, int, int] = SANDSTONE_TAN,
    with_hutch: bool = False,
) -> BrickSceneDSL:
    """Four-legged dining table / writing desk (`12 x 8` studs) with clear open legroom and smooth tabletop."""
    extra = (
        (
            SolidBoxOp(
                id="desk_organizer_hutch",
                x0_studs=1,
                y0_studs=6,
                nx_studs=10,
                ny_studs=2,
                z0_plates=10,
                height_plates=3,
                target_srgb=wood_rgb,
            ),
        )
        if with_hutch
        else ()
    )
    return BrickSceneDSL(
        title="Writing Desk With Rear Organizer" if with_hutch else "Four-Legged Wooden Dining Table",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_table_desk",
                definition_name="trestle_table_desk.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="table_four_legs",
                        mode="MIRROR_X",
                        span_x_studs=12,
                        span_y_studs=8,
                        children=(
                            SolidBoxOp(
                                id="front_leg",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=7,
                                target_srgb=wood_rgb,
                            ),
                            SolidBoxOp(
                                id="rear_leg",
                                x0_studs=0,
                                y0_studs=6,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=7,
                                target_srgb=wood_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="table_apron",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=12,
                        ny_studs=8,
                        z0_plates=7,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="table_top_surface",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=12,
                        ny_studs=8,
                        z0_plates=9,
                        height_plates=1,
                        target_srgb=inlay_rgb,
                    ),
                    *extra,
                ),
                target_srgb=wood_rgb,
                semantic_role="FURNITURE_TABLE",
            ),
        ),
    )


def macro_tiered_bookshelf_cabinet(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    book_rgb: Tuple[int, int, int] = ROOF_BLUE,
) -> BrickSceneDSL:
    """Tall tiered wooden bookshelf / cabinet (`10 x 4` studs, `21` plates tall) with recessed book alcoves and crown."""
    return BrickSceneDSL(
        title="Tall Tiered Wooden Bookshelf",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_bookshelf",
                definition_name="tiered_bookshelf_cabinet.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SolidBoxOp(
                        id="plinth_base",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=10,
                        ny_studs=4,
                        z0_plates=0,
                        height_plates=3,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="backboard",
                        x0_studs=0,
                        y0_studs=2,
                        nx_studs=10,
                        ny_studs=2,
                        z0_plates=3,
                        height_plates=16,
                        target_srgb=wood_rgb,
                    ),
                    SymmetryGroupOp(
                        id="side_gables",
                        mode="MIRROR_X",
                        span_x_studs=10,
                        span_y_studs=4,
                        children=(
                            SolidBoxOp(
                                id="side_upright",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=3,
                                height_plates=16,
                                target_srgb=wood_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="books_row_low",
                        x0_studs=2,
                        y0_studs=1,
                        nx_studs=3,
                        ny_studs=1,
                        z0_plates=3,
                        height_plates=4,
                        target_srgb=ROOF_RED,
                    ),
                    SolidBoxOp(
                        id="middle_shelf_1",
                        x0_studs=2,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=2,
                        z0_plates=8,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="books_row_mid",
                        x0_studs=5,
                        y0_studs=1,
                        nx_studs=3,
                        ny_studs=1,
                        z0_plates=10,
                        height_plates=3,
                        target_srgb=book_rgb,
                    ),
                    SolidBoxOp(
                        id="middle_shelf_2",
                        x0_studs=2,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=2,
                        z0_plates=14,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="crown_cornice",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=10,
                        ny_studs=4,
                        z0_plates=19,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                ),
                target_srgb=wood_rgb,
                semantic_role="FURNITURE_BOOKSHELF",
            ),
        ),
    )


def macro_upholstered_sofa_bench(
    fabric_rgb: Tuple[int, int, int] = ROOF_BLUE,
    frame_rgb: Tuple[int, int, int] = TIMBER_BROWN,
) -> BrickSceneDSL:
    """Wide cushioned living-room sofa / park bench (`14 x 6` studs) with 4 corner feet, armrests, and high backrest."""
    return BrickSceneDSL(
        title="Upholstered Sofa / Bench",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_sofa_bench",
                definition_name="upholstered_sofa_bench.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SymmetryGroupOp(
                        id="sofa_feet",
                        mode="MIRROR_X",
                        span_x_studs=14,
                        span_y_studs=6,
                        children=(
                            SolidBoxOp(
                                id="front_foot",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=2,
                                target_srgb=frame_rgb,
                            ),
                            SolidBoxOp(
                                id="rear_foot",
                                x0_studs=0,
                                y0_studs=4,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=2,
                                target_srgb=frame_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="center_foot",
                        x0_studs=6,
                        y0_studs=1,
                        nx_studs=2,
                        ny_studs=4,
                        z0_plates=0,
                        height_plates=3,
                        target_srgb=frame_rgb,
                    ),
                    SolidBoxOp(
                        id="sofa_deck",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=14,
                        ny_studs=6,
                        z0_plates=2,
                        height_plates=3,
                        target_srgb=frame_rgb,
                    ),
                    SolidBoxOp(
                        id="seat_cushions",
                        x0_studs=2,
                        y0_studs=0,
                        nx_studs=10,
                        ny_studs=4,
                        z0_plates=5,
                        height_plates=1,
                        target_srgb=fabric_rgb,
                    ),
                    SymmetryGroupOp(
                        id="sofa_armrests",
                        mode="MIRROR_X",
                        span_x_studs=14,
                        span_y_studs=6,
                        children=(
                            SolidBoxOp(
                                id="armrest",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=6,
                                z0_plates=5,
                                height_plates=3,
                                target_srgb=fabric_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="sofa_backrest",
                        x0_studs=0,
                        y0_studs=4,
                        nx_studs=14,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=6,
                        target_srgb=fabric_rgb,
                    ),
                ),
                target_srgb=fabric_rgb,
                semantic_role="FURNITURE_SOFA",
            ),
        ),
    )


def macro_headboard_bed_frame(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    bedding_rgb: Tuple[int, int, int] = ROOF_BLUE,
    four_poster: bool = False,
) -> BrickSceneDSL:
    """Wooden bed frame (`10 x 14` studs) with corner posts, headboard, footboard, mattress quilt, and twin pillows."""
    poster_prims = (
        (
            SymmetryGroupOp(
                id="canopy_posts",
                mode="MIRROR_X",
                span_x_studs=10,
                span_y_studs=14,
                children=(
                    SolidBoxOp(
                        id="front_post",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=7,
                        height_plates=8,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="rear_post",
                        x0_studs=0,
                        y0_studs=12,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=11,
                        height_plates=4,
                        target_srgb=wood_rgb,
                    ),
                ),
            ),
            HollowRectWallOp(
                id="canopy_frame",
                x0_studs=0,
                y0_studs=0,
                nx_studs=10,
                ny_studs=14,
                z0_plates=15,
                height_plates=3,
                wall_studs=2,
                target_srgb=COTTAGE_WHITE,
            ),
        )
        if four_poster
        else ()
    )
    return BrickSceneDSL(
        title="Four-Poster Canopy Bed" if four_poster else "Wooden Headboard Bed",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_bed_frame",
                definition_name="headboard_bed_frame.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=False,
                primitives=(
                    SymmetryGroupOp(
                        id="bed_legs",
                        mode="MIRROR_X",
                        span_x_studs=10,
                        span_y_studs=14,
                        children=(
                            SolidBoxOp(
                                id="foot_leg",
                                x0_studs=0,
                                y0_studs=0,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=wood_rgb,
                            ),
                            SolidBoxOp(
                                id="head_leg",
                                x0_studs=0,
                                y0_studs=12,
                                nx_studs=2,
                                ny_studs=2,
                                z0_plates=0,
                                height_plates=3,
                                target_srgb=wood_rgb,
                            ),
                        ),
                    ),
                    SolidBoxOp(
                        id="bed_rails",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=10,
                        ny_studs=14,
                        z0_plates=3,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="footboard",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=10,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=2,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="mattress_quilt",
                        x0_studs=1,
                        y0_studs=2,
                        nx_studs=8,
                        ny_studs=8,
                        z0_plates=5,
                        height_plates=2,
                        target_srgb=bedding_rgb,
                    ),
                    SolidBoxOp(
                        id="pillows",
                        x0_studs=1,
                        y0_studs=10,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=3,
                        target_srgb=COTTAGE_WHITE,
                    ),
                    SolidBoxOp(
                        id="headboard",
                        x0_studs=0,
                        y0_studs=12,
                        nx_studs=10,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=6,
                        target_srgb=wood_rgb,
                    ),
                    *poster_prims,
                ),
                target_srgb=bedding_rgb,
                semantic_role="FURNITURE_BED",
            ),
        ),
    )


# ---------------------------------------------------------------------------
# 5. Iconic Objects: Teapot, Treasure Chest, Grandfather Clock, Piano, Lamp
# ---------------------------------------------------------------------------


def macro_sculpted_teapot_vessel(
    vessel_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
    accent_rgb: Tuple[int, int, int] = ROOF_BLUE,
) -> BrickSceneDSL:
    """
    Sculpted ceramic teapot / vessel with circular foot ring, round pot belly, stepped pouring
    spout on `-X`, opposing handle loop on `+X`, and domed lid finial (matches Issue #19 Pass 2 exemplar).
    """
    return BrickSceneDSL(
        title="Sculpted Ceramic Teapot",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_teapot",
                definition_name="sculpted_teapot_vessel.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowCylinderOp(
                        id="pot_foot",
                        x0_studs=4,
                        y0_studs=2,
                        diameter_studs=6,
                        z0_plates=0,
                        height_plates=3,
                        wall_studs=3,
                        target_srgb=accent_rgb,
                    ),
                    HollowCylinderOp(
                        id="pot_belly",
                        x0_studs=3,
                        y0_studs=1,
                        diameter_studs=8,
                        z0_plates=3,
                        height_plates=9,
                        wall_studs=4,
                        target_srgb=vessel_rgb,
                    ),
                    # Pouring spout rising smoothly upward & outward on -X (zero downward undercut)
                    SolidBoxOp(
                        id="spout_root",
                        x0_studs=1,
                        y0_studs=4,
                        nx_studs=3,
                        ny_studs=2,
                        z0_plates=4,
                        height_plates=3,
                        target_srgb=vessel_rgb,
                    ),
                    SolidBoxOp(
                        id="spout_neck",
                        x0_studs=0,
                        y0_studs=4,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=7,
                        height_plates=4,
                        target_srgb=vessel_rgb,
                    ),
                    WedgeSlopeOp(
                        id="spout_lip",
                        x0_studs=0,
                        y0_studs=4,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=11,
                        height_plates=2,
                        slope_dir="+X",
                        target_srgb=accent_rgb,
                    ),
                    # Opposing handle loop on +X with central pass-through cutout
                    SolidBoxOp(
                        id="handle_ear",
                        x0_studs=10,
                        y0_studs=4,
                        nx_studs=4,
                        ny_studs=2,
                        z0_plates=3,
                        height_plates=10,
                        target_srgb=accent_rgb,
                    ),
                    ConeRoofOp(
                        id="pot_domed_lid",
                        x0_studs=4,
                        y0_studs=2,
                        diameter_studs=6,
                        z0_plates=12,
                        height_plates=4,
                        shape="CONE",
                        target_srgb=accent_rgb,
                    ),
                ),
                cutouts=(
                    RectOpeningCutout(
                        id="handle_grip_hole",
                        x0_studs=11,
                        y0_studs=4,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=6,
                        passage_axis="Y",
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="lid_knob", role="DOME_ROOF_CAP", anchor_to="pot_domed_lid.apex_top"),
                ),
                target_srgb=vessel_rgb,
                semantic_role="OBJECT_TEAPOT",
            ),
        ),
    )


def macro_banded_treasure_chest(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    band_rgb: Tuple[int, int, int] = GOLD_BRASS,
) -> BrickSceneDSL:
    """Iron/gold-banded wooden pirate treasure chest with vaulted barrel lid and front clasp lock."""
    return BrickSceneDSL(
        title="Banded Pirate Treasure Chest",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_treasure_chest",
                definition_name="banded_treasure_chest.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SolidBoxOp(
                        id="chest_feet_plinth",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=10,
                        ny_studs=6,
                        z0_plates=0,
                        height_plates=2,
                        target_srgb=band_rgb,
                    ),
                    SolidBoxOp(
                        id="chest_box",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=10,
                        ny_studs=6,
                        z0_plates=2,
                        height_plates=5,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="chest_rim_band",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=10,
                        ny_studs=6,
                        z0_plates=6,
                        height_plates=2,
                        target_srgb=band_rgb,
                    ),
                    SolidBoxOp(
                        id="front_lock_hasp",
                        x0_studs=4,
                        y0_studs=0,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=5,
                        height_plates=4,
                        target_srgb=band_rgb,
                    ),
                    GableRoofOp(
                        id="vaulted_chest_lid",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=10,
                        ny_studs=6,
                        z0_plates=7,
                        height_plates=5,
                        ridge_axis="X",
                        target_srgb=wood_rgb,
                    ),
                    SymmetryGroupOp(
                        id="lid_straps",
                        mode="MIRROR_X",
                        span_x_studs=10,
                        span_y_studs=8,
                        children=(
                            SolidBoxOp(
                                id="gold_strap",
                                x0_studs=1,
                                y0_studs=2,
                                nx_studs=1,
                                ny_studs=4,
                                z0_plates=7,
                                height_plates=4,
                                target_srgb=band_rgb,
                            ),
                        ),
                    ),
                ),
                target_srgb=wood_rgb,
                semantic_role="OBJECT_CHEST",
            ),
        ),
    )


def macro_tall_grandfather_clock(
    wood_rgb: Tuple[int, int, int] = TIMBER_BROWN,
    dial_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """Tall freestanding wooden grandfather clock with plinth base, pendulum waist window, white dial face, and bonnet pediment."""
    return BrickSceneDSL(
        title="Tall Wooden Grandfather Clock",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_grandfather_clock",
                definition_name="tall_grandfather_clock.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SolidBoxOp(
                        id="clock_plinth",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=0,
                        height_plates=4,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="pendulum_trunk",
                        x0_studs=1,
                        y0_studs=1,
                        nx_studs=4,
                        ny_studs=3,
                        z0_plates=4,
                        height_plates=11,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="pendulum_bob",
                        x0_studs=2,
                        y0_studs=0,
                        nx_studs=2,
                        ny_studs=1,
                        z0_plates=7,
                        height_plates=5,
                        target_srgb=GOLD_BRASS,
                    ),
                    SolidBoxOp(
                        id="clock_hood",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=15,
                        height_plates=7,
                        target_srgb=wood_rgb,
                    ),
                    SolidBoxOp(
                        id="clock_dial_face",
                        x0_studs=1,
                        y0_studs=0,
                        nx_studs=4,
                        ny_studs=1,
                        z0_plates=16,
                        height_plates=5,
                        target_srgb=dial_rgb,
                    ),
                    GableRoofOp(
                        id="clock_bonnet_pediment",
                        x0_studs=0,
                        y0_studs=0,
                        nx_studs=6,
                        ny_studs=4,
                        z0_plates=22,
                        height_plates=3,
                        ridge_axis="Y",
                        target_srgb=wood_rgb,
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="clock_finial", role="FINIAL_SPIRE_CONE", anchor_to="clock_bonnet_pediment.apex_center"),
                ),
                target_srgb=wood_rgb,
                semantic_role="OBJECT_CLOCK",
            ),
        ),
    )


def macro_grand_keyboard_piano(
    body_rgb: Tuple[int, int, int] = CHARCOAL_BLACK,
    key_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """Concert grand piano (`10 x 12` studs) with 3 tripod legs, pedal lyre, white keyboard ledge, and raised angled lid."""
    return BrickSceneDSL(
        title="Concert Grand Piano",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_grand_piano",
                definition_name="grand_keyboard_piano.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    SolidBoxOp(
                        id="front_left_leg",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=0,
                        height_plates=6,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="front_right_leg",
                        x0_studs=8,
                        y0_studs=1,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=0,
                        height_plates=6,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="rear_tail_leg",
                        x0_studs=3,
                        y0_studs=9,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=0,
                        height_plates=6,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="pedal_lyre",
                        x0_studs=4,
                        y0_studs=2,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=0,
                        height_plates=6,
                        target_srgb=GOLD_BRASS,
                    ),
                    SolidBoxOp(
                        id="soundboard_front",
                        x0_studs=0,
                        y0_studs=1,
                        nx_studs=10,
                        ny_studs=6,
                        z0_plates=6,
                        height_plates=3,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="soundboard_tail",
                        x0_studs=0,
                        y0_studs=7,
                        nx_studs=7,
                        ny_studs=5,
                        z0_plates=6,
                        height_plates=3,
                        target_srgb=body_rgb,
                    ),
                    SolidBoxOp(
                        id="ivory_keyboard",
                        x0_studs=1,
                        y0_studs=0,
                        nx_studs=8,
                        ny_studs=2,
                        z0_plates=7,
                        height_plates=1,
                        target_srgb=key_rgb,
                    ),
                    SolidBoxOp(
                        id="music_desk",
                        x0_studs=2,
                        y0_studs=2,
                        nx_studs=6,
                        ny_studs=1,
                        z0_plates=9,
                        height_plates=2,
                        target_srgb=GOLD_BRASS,
                    ),
                    WedgeSlopeOp(
                        id="raised_piano_lid",
                        x0_studs=0,
                        y0_studs=3,
                        nx_studs=8,
                        ny_studs=8,
                        z0_plates=9,
                        height_plates=5,
                        slope_dir="-X",
                        target_srgb=body_rgb,
                    ),
                ),
                target_srgb=body_rgb,
                semantic_role="OBJECT_PIANO",
            ),
        ),
    )


def macro_table_lantern_lamp(
    base_rgb: Tuple[int, int, int] = GOLD_BRASS,
    shade_rgb: Tuple[int, int, int] = COTTAGE_WHITE,
) -> BrickSceneDSL:
    """Table / floor lamp with weighted circular pedestal, slender column stem, and flared conical lampshade."""
    return BrickSceneDSL(
        title="Conical-Shade Table Lamp",
        foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
        submodels=(
            SubmodelAST(
                instance_id="sub_table_lamp",
                definition_name="table_lantern_lamp.ldr",
                origin_ldu=(0, 0, 0),
                is_pre_hollowed=True,
                primitives=(
                    HollowCylinderOp(
                        id="lamp_base",
                        x0_studs=1,
                        y0_studs=1,
                        diameter_studs=6,
                        z0_plates=0,
                        height_plates=3,
                        wall_studs=3,
                        target_srgb=base_rgb,
                    ),
                    SolidBoxOp(
                        id="lamp_stem",
                        x0_studs=3,
                        y0_studs=3,
                        nx_studs=2,
                        ny_studs=2,
                        z0_plates=3,
                        height_plates=10,
                        target_srgb=base_rgb,
                    ),
                    HollowCylinderOp(
                        id="lampshade_skirt",
                        x0_studs=0,
                        y0_studs=0,
                        diameter_studs=8,
                        z0_plates=13,
                        height_plates=3,
                        wall_studs=4,
                        target_srgb=shade_rgb,
                    ),
                    ConeRoofOp(
                        id="lampshade_cone",
                        x0_studs=0,
                        y0_studs=0,
                        diameter_studs=8,
                        z0_plates=16,
                        height_plates=6,
                        shape="CONE",
                        target_srgb=shade_rgb,
                    ),
                ),
                landmarks=(
                    LandmarkAST(id="shade_finial", role="DOME_ROOF_CAP", anchor_to="lampshade_cone.apex_top"),
                ),
                target_srgb=shade_rgb,
                semantic_role="OBJECT_LAMP",
            ),
        ),
    )


MULTI_DOMAIN_MACRO_REGISTRY: Dict[str, Callable[..., BrickSceneDSL]] = {
    "arched_aircraft_hangar": macro_arched_aircraft_hangar,
    "roadster_sports_car": macro_roadster_sports_car,
    "utility_pickup_truck": macro_utility_pickup_truck,
    "transit_city_bus": macro_transit_city_bus,
    "humanoid_android_robot": macro_humanoid_android_robot,
    "wheeled_rover_droid": macro_wheeled_rover_droid,
    "quadruped_walker_bot": macro_quadruped_walker_bot,
    "high_back_chair": macro_high_back_chair,
    "trestle_table_desk": macro_trestle_table_desk,
    "tiered_bookshelf_cabinet": macro_tiered_bookshelf_cabinet,
    "upholstered_sofa_bench": macro_upholstered_sofa_bench,
    "headboard_bed_frame": macro_headboard_bed_frame,
    "sculpted_teapot_vessel": macro_sculpted_teapot_vessel,
    "banded_treasure_chest": macro_banded_treasure_chest,
    "tall_grandfather_clock": macro_tall_grandfather_clock,
    "grand_keyboard_piano": macro_grand_keyboard_piano,
    "table_lantern_lamp": macro_table_lantern_lamp,
}
