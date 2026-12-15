"""
Module 1: Structure- & Capability-Aware Router & `IntentSpec` Compiler (`mixer_architect/router.py`).

Implements `FR-2` & `mixer_architect-system-design.md` (§2.2):
  - Separates **explicit hard semantic predicates** (linked to exact prompt substrings, never
    truncated to a fixed question cap!) from **editable structural preferences**.
  - Detects out-of-scope **functional moving mechanisms** (`FUNCTIONAL_MOTION`, e.g., working
    drawbridges, spinning rotors, working winches) so `KernelCapabilityAdapter` rejects them
    cleanly rather than misapplying static equilibrium certificates.
  - Routes by target geometric structure (`ROUTE_A_PROCEDURAL_DSL` vs. `ROUTE_B_CONDITIONED_FIELD`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from mixer_architect.contracts import (
    ArchitectRequest,
    IntentSpec,
    PredicateKind,
    SemanticPredicate,
)
from mixer_architect.dsl.macros.library import (
    COTTAGE_WHITE,
    DARK_STONE,
    ROOF_BLUE,
    ROOF_RED,
    SANDSTONE_TAN,
    STONE_GREY,
    TIMBER_BROWN,
    BrickSceneDSL,
    macro_arched_viaduct_bridge,
    macro_armored_sentinel_mech,
    macro_bell_chapel,
    macro_biplane_aircraft,
    macro_coastal_lighthouse,
    macro_colonnade_pavilion,
    macro_courtyard_single_tower_castle,
    macro_delta_jet_aircraft,
    macro_domed_observatory_temple,
    macro_four_tower_fortress,
    macro_gable_cottage,
    macro_locomotive_train_engine,
    macro_mars_explorer_rover,
    macro_medieval_cog_ship,
    macro_multi_wing_manor,
    macro_sailplane_glider,
    macro_stepped_ziggurat,
    macro_suspension_truss_bridge,
    macro_swept_wing_airliner,
    macro_tiered_pagoda_tower,
    macro_triumphal_arch_monument,
    macro_twin_tower_gatehouse,
    macro_walled_courtyard,
)
from mixer_architect.dsl.macros.multi_domain_macros import (
    BRIGHT_YELLOW,
    CHARCOAL_BLACK,
    GOLD_BRASS,
    macro_arched_aircraft_hangar,
    macro_banded_treasure_chest,
    macro_grand_keyboard_piano,
    macro_headboard_bed_frame,
    macro_high_back_chair,
    macro_humanoid_android_robot,
    macro_quadruped_walker_bot,
    macro_roadster_sports_car,
    macro_sculpted_teapot_vessel,
    macro_table_lantern_lamp,
    macro_tall_grandfather_clock,
    macro_tiered_bookshelf_cabinet,
    macro_transit_city_bus,
    macro_trestle_table_desk,
    macro_upholstered_sofa_bench,
    macro_utility_pickup_truck,
    macro_wheeled_rover_droid,
)

_MOTION_PATTERNS = (
    r"\bworking\s+(?:raising|lowering|spinning|turning|moving|winch|drawbridge|gear)",
    r"\bfunctional\s+(?:spinning|moving|rotating|drawbridge|winch|hinge)",
    r"\b(?:raising\s+and\s+lowering|blades\s+that\s+turn\s+freely|lifting\s+loads)",
)

_ORGANIC_KEYWORDS = (
    "dragon", "dog", "cat", "lion", "horse", "duck", "bird", "statue", "bust",
    "figurine", "dinosaur", "frog", "owl", "elephant", "bear", "creature", "totem",
    "retriever", "bonsai", "gnarled tree", "oak tree", "pine tree", "turtle",
    "whale", "dolphin", "penguin", "octopus", "fox", "rabbit", "mushroom", "cactus",
)


def extract_intent_spec(request: ArchitectRequest) -> IntentSpec:
    """Delegate to unified `resolve_request_interpretation` authority (`Phase Y1`, `Appendix A Y1`)."""
    from mixer_architect.intent_interpretation import resolve_request_interpretation

    return resolve_request_interpretation(request)


def _select_macro_and_preferences(
    p_low: str, preds: List[SemanticPredicate]
) -> Tuple[str, Dict[str, Any]]:
    # Palette preferences from prompt adjectives
    wall_rgb = STONE_GREY
    roof_rgb = ROOF_RED
    if any(w in p_low for w in ("sandstone", "desert", "caravanserai", "tan", "pyramid", "ziggurat")):
        wall_rgb = SANDSTONE_TAN
    elif any(w in p_low for w in ("whitewashed", "white", "lighthouse", "chapel", "colonnade")):
        wall_rgb = COTTAGE_WHITE
    elif any(w in p_low for w in ("timber", "pagoda", "nordic")):
        wall_rgb = TIMBER_BROWN

    if "blue" in p_low and "roof" in p_low:
        roof_rgb = ROOF_BLUE

    tower_pred = next((p.expected_int for p in preds if p.kind == PredicateKind.TOWER_PROMINENCE_COUNT), None)

    if any(w in p_low for w in ("airliner", "jetliner", "passenger plane", "commercial airplane")):
        return "swept_wing_airliner", {
            "fuselage_rgb": COTTAGE_WHITE,
            "accent_rgb": ROOF_BLUE if "blue" in p_low else ROOF_RED,
        }
    if any(w in p_low for w in ("sailplane", "glider")):
        return "sailplane_glider", {
            "body_rgb": COTTAGE_WHITE,
            "accent_rgb": ROOF_RED if "red" in p_low else ROOF_BLUE,
        }
    if any(w in p_low for w in ("fighter jet", "fighter plane", "delta jet", "supersonic jet")):
        return "delta_jet_aircraft", {
            "body_rgb": DARK_STONE if "dark" in p_low or "stealth" in p_low else STONE_GREY,
            "accent_rgb": ROOF_BLUE if "blue" in p_low else ROOF_RED,
        }
    if any(w in p_low for w in ("biplane", "propeller plane", "vintage plane", "airplane", "aeroplane", "aircraft")):
        return "biplane_aircraft", {
            "body_rgb": roof_rgb if "red" in p_low else ROOF_BLUE if "blue" in p_low else ROOF_RED,
            "wing_rgb": COTTAGE_WHITE,
        }
    if any(w in p_low for w in ("cog ship", "sailing ship", "galleon", "sailboat", "pirate ship", "caravel", "viking ship", "fishing boat", "cargo ship")):
        return "medieval_cog_ship", {"hull_rgb": TIMBER_BROWN, "sail_rgb": COTTAGE_WHITE}
    if any(w in p_low for w in ("rover", "lunar buggy", "mars buggy", "space crawler", "armored truck", "explorer vehicle")):
        return "mars_explorer_rover", {"body_rgb": COTTAGE_WHITE if "white" in p_low else SANDSTONE_TAN if "tan" in p_low else COTTAGE_WHITE, "wheel_rgb": DARK_STONE}
    if any(w in p_low for w in ("locomotive", "steam train", "train engine", "steam engine", "freight train")):
        return "locomotive_train_engine", {"boiler_rgb": DARK_STONE, "cab_rgb": roof_rgb}
    if any(w in p_low for w in ("mech", "mecha", "sentinel robot", "bipedal walker", "battle walker", "exo-suit")):
        return "armored_sentinel_mech", {"armor_rgb": ROOF_BLUE if "blue" in p_low else ROOF_RED if "red" in p_low else STONE_GREY, "frame_rgb": DARK_STONE}
    if any(w in p_low for w in ("suspension bridge", "cable-stayed bridge", "twin-pylon bridge", "truss bridge")):
        return "suspension_truss_bridge", {"stone_rgb": wall_rgb, "tower_rgb": roof_rgb}
    if any(w in p_low for w in ("observatory", "planetarium")) or ("rotunda" in p_low and "dome" in p_low):
        return "domed_observatory_temple", {"wall_rgb": wall_rgb, "dome_rgb": STONE_GREY, "has_door": True}
    if any(w in p_low for w in ("multi-wing manor", "symmetric manor", "country manor", "winged mansion", "chateau with flanking wings")):
        return "multi_wing_manor", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}
    if any(w in p_low for w in ("catamaran", "hangar", "industrial factory", "warehouse", "radar station", "bunker", "watchpost")):
        return "open_domain_freeform", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb, "raw_prompt": p_low}

    if "pagoda" in p_low:
        return "tiered_pagoda_tower", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}
    if "colonnade" in p_low or "pediment" in p_low:
        return "colonnade_pavilion", {"stone_rgb": wall_rgb}
    if "ziggurat" in p_low or "stepped pyramid" in p_low or "memorial plinth" in p_low:
        return "stepped_ziggurat", {
            "stone_rgb": wall_rgb,
            "has_entrance": any(w in p_low for w in ("entrance", "opening", "chamber")),
            "with_central_spire": (tower_pred == 1),
        }
    if any(w in p_low for w in ("bridge", "aqueduct", "viaduct")):
        return "arched_viaduct_bridge", {
            "stone_rgb": wall_rgb,
            "with_roof": ("covered" in p_low or "roof" in p_low),
            "with_guard_tower": (tower_pred == 1),
        }
    if any(w in p_low for w in ("triumphal arch", "ceremonial stone gateway", "moon-gate")):
        return "triumphal_arch_monument", {"stone_rgb": wall_rgb}
    if tower_pred == 4:
        return "four_tower_fortress", {"wall_rgb": wall_rgb}
    if tower_pred == 2:
        return "twin_tower_gatehouse", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}
    if "chapel" in p_low and tower_pred == 1:
        return "bell_chapel", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}
    if any(w in p_low for w in ("cottage", "chalet", "tavern", "longhouse", "barn", "workshop")):
        return "gable_cottage", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}
    if any(w in p_low for w in ("lighthouse", "bellfry", "clocktower", "wizard tower", "beacon tower", "obelisk", "watchtower keep")) and "castle" not in p_low and "courtyard" not in p_low:
        return "coastal_lighthouse", {
            "shaft_rgb": wall_rgb,
            "cap_rgb": roof_rgb,
            "has_door": any(w in p_low for w in ("door", "doorway", "arch", "entrance")),
        }
    if tower_pred == 1 or "castle" in p_low or "citadel" in p_low or "bastion" in p_low or "keep" in p_low:
        return "courtyard_single_tower_castle", {
            "wall_rgb": wall_rgb,
            "roof_rgb": roof_rgb,
            "has_gate": any(w in p_low for w in ("gate", "gateway", "arch", "archway", "entrance", "entry")),
        }
    return "walled_courtyard", {"stone_rgb": wall_rgb}


def synthesize_dsl_from_intent(intent: IntentSpec) -> BrickSceneDSL:
    if intent.macro_template_id is None:
        raise ValueError(
            f"Cannot synthesize a Route A procedural BrickSceneDSL when macro_template_id is None "
            f"(subject_category={intent.subject_category!r})."
        )
    prefs = intent.editable_preferences
    mid = intent.macro_template_id
    if mid == "tiered_pagoda_tower":
        return macro_tiered_pagoda_tower()
    if mid == "colonnade_pavilion":
        return macro_colonnade_pavilion(stone_rgb=tuple(prefs.get("stone_rgb", COTTAGE_WHITE)))
    if mid == "stepped_ziggurat":
        return macro_stepped_ziggurat(
            has_entrance=bool(prefs.get("has_entrance", False)),
            with_central_spire=bool(prefs.get("with_central_spire", False)),
            stone_rgb=tuple(prefs.get("stone_rgb", SANDSTONE_TAN)),
        )
    if mid == "arched_viaduct_bridge":
        return macro_arched_viaduct_bridge(
            with_roof=bool(prefs.get("with_roof", False)),
            with_guard_tower=bool(prefs.get("with_guard_tower", False)),
            stone_rgb=tuple(prefs.get("stone_rgb", STONE_GREY)),
        )
    if mid == "triumphal_arch_monument":
        return macro_triumphal_arch_monument(stone_rgb=tuple(prefs.get("stone_rgb", SANDSTONE_TAN)))
    if mid == "four_tower_fortress":
        return macro_four_tower_fortress(wall_rgb=tuple(prefs.get("wall_rgb", SANDSTONE_TAN)))
    if mid == "twin_tower_gatehouse":
        return macro_twin_tower_gatehouse(
            wall_rgb=tuple(prefs.get("wall_rgb", STONE_GREY)),
            roof_rgb=tuple(prefs.get("roof_rgb", ROOF_RED)),
        )
    if mid == "bell_chapel":
        return macro_bell_chapel(
            wall_rgb=tuple(prefs.get("wall_rgb", COTTAGE_WHITE)),
            roof_rgb=tuple(prefs.get("roof_rgb", ROOF_BLUE)),
        )
    if mid == "gable_cottage":
        return macro_gable_cottage(
            wall_rgb=tuple(prefs.get("wall_rgb", COTTAGE_WHITE)),
            roof_rgb=tuple(prefs.get("roof_rgb", ROOF_RED)),
            with_chimney=bool(prefs.get("with_chimney", False)),
        )
    if mid == "coastal_lighthouse":
        return macro_coastal_lighthouse(
            has_door=bool(prefs.get("has_door", True)),
            shaft_rgb=tuple(prefs.get("shaft_rgb", COTTAGE_WHITE)),
            cap_rgb=tuple(prefs.get("cap_rgb", ROOF_RED)),
        )
    if mid == "walled_courtyard":
        return macro_walled_courtyard(stone_rgb=tuple(prefs.get("stone_rgb", STONE_GREY)))
    if mid == "biplane_aircraft":
        return macro_biplane_aircraft(
            body_rgb=tuple(prefs.get("body_rgb", ROOF_RED)),
            wing_rgb=tuple(prefs.get("wing_rgb", COTTAGE_WHITE)),
            thin_wings=bool(prefs.get("thin_wings", True)),
        )
    if mid == "swept_wing_airliner":
        return macro_swept_wing_airliner(
            fuselage_rgb=tuple(prefs.get("fuselage_rgb", COTTAGE_WHITE)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_RED)),
            thin_wings=bool(prefs.get("thin_wings", True)),
        )
    if mid == "sailplane_glider":
        return macro_sailplane_glider(
            body_rgb=tuple(prefs.get("body_rgb", COTTAGE_WHITE)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_BLUE)),
            thin_wings=bool(prefs.get("thin_wings", True)),
        )
    if mid == "delta_jet_aircraft":
        return macro_delta_jet_aircraft(
            body_rgb=tuple(prefs.get("body_rgb", STONE_GREY)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_RED)),
            thin_wings=bool(prefs.get("thin_wings", True)),
        )
    if mid == "medieval_cog_ship":
        return macro_medieval_cog_ship(
            hull_rgb=tuple(prefs.get("hull_rgb", TIMBER_BROWN)),
            sail_rgb=tuple(prefs.get("sail_rgb", COTTAGE_WHITE)),
        )
    if mid == "mars_explorer_rover":
        return macro_mars_explorer_rover(
            body_rgb=tuple(prefs.get("body_rgb", COTTAGE_WHITE)),
            wheel_rgb=tuple(prefs.get("wheel_rgb", DARK_STONE)),
        )
    if mid == "locomotive_train_engine":
        return macro_locomotive_train_engine(
            boiler_rgb=tuple(prefs.get("boiler_rgb", DARK_STONE)),
            cab_rgb=tuple(prefs.get("cab_rgb", ROOF_RED)),
        )
    if mid == "armored_sentinel_mech":
        return macro_armored_sentinel_mech(
            armor_rgb=tuple(prefs.get("armor_rgb", ROOF_BLUE)),
            frame_rgb=tuple(prefs.get("frame_rgb", DARK_STONE)),
        )
    if mid == "domed_observatory_temple":
        return macro_domed_observatory_temple(
            wall_rgb=tuple(prefs.get("wall_rgb", COTTAGE_WHITE)),
            dome_rgb=tuple(prefs.get("dome_rgb", STONE_GREY)),
            has_door=bool(prefs.get("has_door", True)),
        )
    if mid == "suspension_truss_bridge":
        return macro_suspension_truss_bridge(
            stone_rgb=tuple(prefs.get("stone_rgb", STONE_GREY)),
            tower_rgb=tuple(prefs.get("tower_rgb", ROOF_RED)),
        )
    if mid == "multi_wing_manor":
        return macro_multi_wing_manor(
            wall_rgb=tuple(prefs.get("wall_rgb", SANDSTONE_TAN)),
            roof_rgb=tuple(prefs.get("roof_rgb", ROOF_RED)),
        )
    if mid == "arched_aircraft_hangar":
        return macro_arched_aircraft_hangar(
            wall_rgb=tuple(prefs.get("wall_rgb", STONE_GREY)),
            roof_rgb=tuple(prefs.get("roof_rgb", DARK_STONE)),
        )
    if mid == "roadster_sports_car":
        return macro_roadster_sports_car(
            body_rgb=tuple(prefs.get("body_rgb", ROOF_RED)),
            trim_rgb=tuple(prefs.get("trim_rgb", CHARCOAL_BLACK)),
            open_top=bool(prefs.get("open_top", False)),
        )
    if mid == "utility_pickup_truck":
        return macro_utility_pickup_truck(
            body_rgb=tuple(prefs.get("body_rgb", BRIGHT_YELLOW)),
            trim_rgb=tuple(prefs.get("trim_rgb", CHARCOAL_BLACK)),
        )
    if mid == "transit_city_bus":
        return macro_transit_city_bus(
            body_rgb=tuple(prefs.get("body_rgb", ROOF_RED)),
            roof_rgb=tuple(prefs.get("roof_rgb", COTTAGE_WHITE)),
        )
    if mid == "humanoid_android_robot":
        return macro_humanoid_android_robot(
            body_rgb=tuple(prefs.get("body_rgb", ROOF_BLUE)),
            accent_rgb=tuple(prefs.get("accent_rgb", COTTAGE_WHITE)),
        )
    if mid == "wheeled_rover_droid":
        return macro_wheeled_rover_droid(
            body_rgb=tuple(prefs.get("body_rgb", COTTAGE_WHITE)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_BLUE)),
        )
    if mid == "quadruped_walker_bot":
        return macro_quadruped_walker_bot(
            body_rgb=tuple(prefs.get("body_rgb", DARK_STONE)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_RED)),
        )
    if mid == "high_back_chair":
        return macro_high_back_chair(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            cushion_rgb=tuple(prefs.get("cushion_rgb", ROOF_RED)),
        )
    if mid == "trestle_table_desk":
        return macro_trestle_table_desk(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            inlay_rgb=tuple(prefs.get("inlay_rgb", SANDSTONE_TAN)),
            with_hutch=bool(prefs.get("with_hutch", False)),
        )
    if mid == "tiered_bookshelf_cabinet":
        return macro_tiered_bookshelf_cabinet(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            book_rgb=tuple(prefs.get("book_rgb", ROOF_BLUE)),
        )
    if mid == "upholstered_sofa_bench":
        return macro_upholstered_sofa_bench(
            fabric_rgb=tuple(prefs.get("fabric_rgb", ROOF_BLUE)),
            frame_rgb=tuple(prefs.get("frame_rgb", TIMBER_BROWN)),
        )
    if mid == "headboard_bed_frame":
        return macro_headboard_bed_frame(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            bedding_rgb=tuple(prefs.get("bedding_rgb", ROOF_BLUE)),
            four_poster=bool(prefs.get("four_poster", False)),
        )
    if mid == "sculpted_teapot_vessel":
        return macro_sculpted_teapot_vessel(
            vessel_rgb=tuple(prefs.get("vessel_rgb", COTTAGE_WHITE)),
            accent_rgb=tuple(prefs.get("accent_rgb", ROOF_BLUE)),
        )
    if mid == "banded_treasure_chest":
        return macro_banded_treasure_chest(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            band_rgb=tuple(prefs.get("band_rgb", GOLD_BRASS)),
        )
    if mid == "tall_grandfather_clock":
        return macro_tall_grandfather_clock(
            wood_rgb=tuple(prefs.get("wood_rgb", TIMBER_BROWN)),
            dial_rgb=tuple(prefs.get("dial_rgb", COTTAGE_WHITE)),
        )
    if mid == "grand_keyboard_piano":
        return macro_grand_keyboard_piano(
            body_rgb=tuple(prefs.get("body_rgb", CHARCOAL_BLACK)),
            key_rgb=tuple(prefs.get("key_rgb", COTTAGE_WHITE)),
        )
    if mid == "table_lantern_lamp":
        return macro_table_lantern_lamp(
            base_rgb=tuple(prefs.get("base_rgb", GOLD_BRASS)),
            shade_rgb=tuple(prefs.get("shade_rgb", COTTAGE_WHITE)),
        )
    if mid == "open_domain_freeform":
        from mixer_architect.dsl.llm_synthesizer import synthesize_freeform_open_domain_dsl

        return synthesize_freeform_open_domain_dsl(str(prefs.get("raw_prompt", "")), intent)
    return macro_courtyard_single_tower_castle(
        nx_studs=max(10, min(24, int(prefs.get("nx_studs", 16)))),
        ny_studs=max(10, min(24, int(prefs.get("ny_studs", 16)))),
        wall_height_plates=max(9, min(30, int(prefs.get("wall_height_plates", 15)))),
        tower_height_plates=max(12, min(36, int(prefs.get("tower_height_plates", 24)))),
        has_gate=bool(prefs.get("has_gate", True)),
        has_roof=bool(prefs.get("has_roof", True)),
        wall_rgb=tuple(prefs.get("wall_rgb", STONE_GREY)),
        roof_rgb=tuple(prefs.get("roof_rgb", ROOF_RED)),
    )
