"""
Unified Intent Interpretation, Explicit Synonym Lexicon & Unchecked-Modifier Extractor
(`src/mixer_architect/intent_interpretation.py`, `Phase Y1` / `ARCH-01` / `Appendix A Y1`).

Shared by `routes_preflight.py`, `router.py`, `cli.py`, `default_pipeline.py`, `llm_synthesizer.py`,
`field_adapters.py`, and `imported_edit_workflow.py` so preview, generation, and persisted `.bundle.json`
outcomes agree on one authoritative `IntentInterpretation`.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from mixer_architect.contracts import (
    ArchitectRequest,
    CapabilityTier,
    GenerationRoute,
    IntentEvidenceSource,
    IntentInterpretation,
    IntentMatchStatus,
    IntentSpec,
    PredicateKind,
    RequiredMotionMode,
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
)
from mixer_architect.dsl.macros.multi_domain_macros import (
    BRIGHT_YELLOW,
    CHARCOAL_BLACK,
    FOREST_GREEN,
    GOLD_BRASS,
)

MOTION_PATTERNS: Tuple[str, ...] = (
    r"(?<!non-)(?<!non\s)(?<!not\s)(?<!without\s)\bmotori[sz]ed\b",
    r"(?<!non-)(?<!non\s)(?<!not\s)(?<!without\s)\b(?:clockwork|wind[- ]up|actuated)\b",
    r"(?<!non-)(?<!non\s)(?<!not\s)(?<!without\s)\b(?:working|functional)(?:\s+[a-z-]+){0,2}\s+(?:raising|lowering|spinning|turning|moving|rotating|winch|drawbridge|gears?|gearbox|rotors?|propellers?|cranes?|pistons?|linkages?|mechanisms?|hinges?|turntables?)\b",
    r"(?<!non-)(?<!non\s)(?<!not\s)(?<!without\s)\b(?:moving|spinning|rotating|turning|meshing|revolving)\s+(?:gears?|gearbox|blades?|rotors?|propellers?|pistons?|axles?|shafts?|wheels?|turrets?|mechanisms?)\b",
    r"\b(?:raising\s+and\s+lowering|blades\s+that\s+turn\s+freely|lifting\s+loads|gears?\s+that\s+(?:turn|spin|mesh|rotate))\b",
)

ORGANIC_KEYWORDS: Tuple[str, ...] = (
    "golden retriever",
    "bonsai tree",
    "gnarled tree",
    "oak tree",
    "pine tree",
    "palm tree",
    "cherry blossom",
    "sea turtle",
    "dragon",
    "dog",
    "puppy",
    "cat",
    "kitten",
    "lion",
    "tiger",
    "duck",
    "swan",
    "eagle",
    "hawk",
    "parrot",
    "owl",
    "frog",
    "retriever",
    "bonsai",
    "turtle",
    "whale",
    "dolphin",
    "penguin",
    "fox",
    "wolf",
    "panda",
    "mushroom",
    "cactus",
    "bird",
    "statue",
    "bust",
    "figurine",
    "totem",
)

_ROBOT_HEAD_NOUN_RE = re.compile(
    r"\b(robots?|robotic|mechs?|mechas?|droids?|bots?|androids?|cyborgs?|exo[- ]?suits?|walkers?|automatons?)\b",
    re.I,
)

_ARCHITECTURAL_FACILITY_HEAD_NOUN_RE = re.compile(
    r"\b(hangars?|museums?|stations?|terminals?|depots?|garages?|warehouses?|factories|factory|barns?|sheds?|boathouses?|firehouses?)\b",
    re.I,
)

MEDIA_REQUIRED_ORGANIC_KEYWORDS: Tuple[str, ...] = (
    "elephant",
    "giraffe",
    "octopus",
    "seahorse",
    "butterfly",
    "horse",
    "dinosaur",
    "bear",
    "rabbit",
    "crab",
    "spider",
    "snake",
    "shark",
    "deer",
    "gorilla",
    "kangaroo",
    "creature",
)

UNCHECKED_MODIFIER_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\b(retractable\s+(?:landing\s+)?gear|folding\s+wings?|movable\s+(?:flaps?|ailerons?|rudder)|hinged\s+roof|sliding\s+doors?)\b", "articulated_or_retractable_feature"),
    (r"\b(cabin\s+seats?|interior\s+furniture|furnished\s+(?:rooms?|interior)|interior\s+fireplace(?:\s+and\s+table)?|bedroom\s+and\s+kitchen|cockpit\s+instruments?)\b", "unverified_interior_furnishings"),
    (r"\b(stained[- ]glass(?:\s+rose)?\s+windows?|glowing\s+leds?|electric\s+lights?|illuminated\s+lantern|smoke\s+generator)\b", "unverified_lighting_or_glazing"),
    (r"\b(with\s+(?:pilot|passengers?|crew|knight|guard)\s+(?:minifigures?|figures?)|pulled\s+by\s+horses?)\b", "unverified_accompanying_figures"),
)

DEFAULT_UNSUPPORTED_ALTERNATIVES: Tuple[str, ...] = (
    "Upload a reference photo for a 2.5D sculptural brick relief (Extended-3 / --image).",
    "Upload a watertight 3D mesh (.stl, .obj, .glb) for direct realization (UC1 / --mesh).",
    "Choose an explicit supported procedural archetype (--archetype <id>, e.g. biplane_aircraft, gable_cottage, courtyard_single_tower_castle).",
)


def canonical_prompt_sha256(raw_prompt: str) -> str:
    norm = " ".join((raw_prompt or "").strip().lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _detect_motion(p_low: str) -> Tuple[RequiredMotionMode, Optional[str]]:
    for pat in MOTION_PATTERNS:
        m = re.search(pat, p_low)
        if m:
            return RequiredMotionMode.FUNCTIONAL_MOTION, m.group(0)
    if any(w in p_low for w in ("posed", "static pose", "angled")):
        return RequiredMotionMode.STATIC_POSE, None
    return RequiredMotionMode.NONE, None


def _detect_organic_span(prompt: str) -> Optional[str]:
    for kw in ORGANIC_KEYWORDS:
        m = re.search(rf"\b({re.escape(kw)}s?)\b", prompt, flags=re.I)
        if m:
            return m.group(1)
    return None


def _detect_media_required_organic_span(prompt: str) -> Optional[str]:
    for kw in MEDIA_REQUIRED_ORGANIC_KEYWORDS:
        m = re.search(rf"\b({re.escape(kw)}s?)\b", prompt, flags=re.I)
        if m:
            return m.group(1)
    return None


def _extract_unchecked_modifiers(prompt: str) -> Tuple[str, ...]:
    found: List[str] = []
    seen = set()
    for pat, _tag in UNCHECKED_MODIFIER_PATTERNS:
        for m in re.finditer(pat, prompt, flags=re.I):
            span = m.group(1).strip()
            low = span.lower()
            if low not in seen:
                seen.add(low)
                found.append(span)
    return tuple(found)


def _extract_explicit_predicates(prompt: str, p_low: str, route: GenerationRoute) -> List[SemanticPredicate]:
    preds: List[SemanticPredicate] = []
    pid_idx = 1

    m_four = re.search(r"\b(four[- ]corner[- ]tower|four\s+(?:corner\s+)?(?:towers|turrets))\b", prompt, re.I)
    m_two = re.search(
        r"\b(twin[- ](?:tower|watchtowers)|two\s+(?:[a-z]+\s+)?(?:towers|turrets|minarets|watchtowers))\b",
        prompt,
        re.I,
    )
    m_one = re.search(
        r"\b((?:a\s+)?single\s+(?:[a-z-]+\s+){0,2}(?:tower|watchtower|turret|spire(?:\s+tower|\s+column)?)|"
        r"exactly\s+one\s+watchtower|one\s+(?:corner|round)\s+(?:tower|turret))\b",
        prompt,
        re.I,
    )
    if m_four:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=m_four.group(1),
                expected_int=4,
            )
        )
        pid_idx += 1
    elif m_two:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=m_two.group(1),
                expected_int=2,
            )
        )
        pid_idx += 1
    elif m_one:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=m_one.group(1),
                expected_int=1,
            )
        )
        pid_idx += 1

    m_open = re.search(
        r"\b((?:arched|open|central|front|main|walkthrough|water|waterway|wagon|base|ground|courtyard|chamber|colonnade)"
        r"(?:\s+[a-z-]+){0,2}\s+(?:gate|gateway|arch|archway|passage|portal|door|doorway|entrance|opening|span|pavilion)|"
        r"arch\s+below|doorway|entrance)\b",
        prompt,
        re.I,
    )
    if m_open:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.OPENING_PASSABILITY,
                is_hard=True,
                prompt_span=m_open.group(1),
                expected_int=1,
                min_width_ldu=40,
                min_height_ldu=48,
            )
        )
        pid_idx += 1

    m_bridge = re.search(
        r"\b((?:flat|continuous|parapet)\s+(?:top\s+)?(?:deck|channel)|bridge\s+span)\b",
        prompt,
        re.I,
    )
    if m_bridge or ("bridge" in p_low or "aqueduct" in p_low or "viaduct" in p_low):
        if m_bridge or "arch" in p_low:
            preds.append(
                SemanticPredicate(
                    predicate_id=f"P{pid_idx}",
                    kind=PredicateKind.BRIDGE_DECK_CONTINUITY,
                    is_hard=True,
                    prompt_span=m_bridge.group(1) if m_bridge else "bridge",
                    expected_int=1,
                )
            )
            pid_idx += 1

    m_roof = re.search(
        r"\b((?:sloped|pitched|gable|conical|pointed|peaked|lantern|domed|capped|summit|flat)(?:\s+[a-z-]+){0,2}\s+"
        r"(?:roof|roofs|spire|top|lantern|cap|shrine|gables)|red-roofed\s+tower|spire\s+tower)\b",
        prompt,
        re.I,
    )
    if m_roof:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.ROOF_CLOSURE,
                is_hard=True,
                prompt_span=m_roof.group(1),
                expected_int=1,
            )
        )
        pid_idx += 1

    m_tall = re.search(
        r"\b(lighthouse\s+tower|bellfry\s+tower|belfry\s+tower|clocktower|wizard\s+tower|beacon\s+tower|obelisk|watchtower\s+keep|pagoda\s+tower|ziggurat|stepped\s+pyramid)\b",
        prompt,
        re.I,
    )
    if m_tall and not (m_one or m_two or m_four):
        exp_h = 4 if "ziggurat" in m_tall.group(1).lower() else 5
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.MIN_HEIGHT_COURSES,
                is_hard=True,
                prompt_span=m_tall.group(1),
                expected_int=exp_h,
            )
        )
        pid_idx += 1

    m_aircraft = re.search(
        r"\b(biplane|airliner|jetliner|passenger\s+plane|commercial\s+airplane|commercial\s+airliner|"
        r"sailplane|glider|fighter\s+jet|fighter\s+plane|delta\s+jet|supersonic\s+jet|"
        r"propeller\s+plane|vintage\s+plane|twin-wing\s+plane|airplane|aeroplane|aircraft|plane)\b",
        prompt,
        re.I,
    )
    if m_aircraft and not _ARCHITECTURAL_FACILITY_HEAD_NOUN_RE.search(prompt) and route == GenerationRoute.ROUTE_A_PROCEDURAL_DSL:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.BILATERAL_WINGSPAN_ASPECT,
                is_hard=True,
                prompt_span=m_aircraft.group(1),
                expected_int=1,
            )
        )
        pid_idx += 1
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{pid_idx}",
                kind=PredicateKind.AFT_TAIL_EMPENNAGE,
                is_hard=True,
                prompt_span=m_aircraft.group(1),
                expected_int=1,
            )
        )
        pid_idx += 1

    return preds


def _match_terms(prompt: str, exact_terms: Tuple[str, ...], synonym_terms: Tuple[str, ...]) -> Tuple[Optional[str], Optional[IntentMatchStatus]]:
    for term in exact_terms:
        m = re.search(rf"\b({re.escape(term)}s?)\b", prompt, flags=re.I)
        if m:
            return m.group(1), IntentMatchStatus.EXACT_ARCHETYPE_MATCH
    for term in synonym_terms:
        m = re.search(rf"\b({re.escape(term)}s?)\b", prompt, flags=re.I)
        if m:
            return m.group(1), IntentMatchStatus.SYNONYM_ARCHETYPE_MATCH
    return None, None


def _resolve_prompt_primary_rgb(
    p_low: str,
    default_rgb: Tuple[int, int, int],
) -> Tuple[int, int, int]:
    if any(w in p_low for w in ("yellow", "taxi", "school bus")):
        return BRIGHT_YELLOW
    if any(w in p_low for w in ("green", "emerald", "forest", "olive")):
        return FOREST_GREEN
    if any(w in p_low for w in ("blue", "navy", "azure", "cobalt", "sapphire")):
        return ROOF_BLUE
    if any(w in p_low for w in ("red", "crimson", "scarlet", "fire")):
        return ROOF_RED
    if any(w in p_low for w in ("black", "ebony", "obsidian", "stealth", "charcoal")):
        return CHARCOAL_BLACK
    if any(w in p_low for w in ("white", "ivory", "porcelain", "ceramic", "cream", "pearl")):
        return COTTAGE_WHITE
    if any(w in p_low for w in ("gold", "golden", "brass", "bronze")):
        return GOLD_BRASS
    if any(w in p_low for w in ("tan", "sandstone", "beige", "oak", "pine", "maple", "bamboo")):
        return SANDSTONE_TAN
    if any(w in p_low for w in ("walnut", "mahogany", "wooden", "wood", "timber", "teak", "chestnut", "brown")):
        return TIMBER_BROWN
    if any(w in p_low for w in ("silver", "steel", "grey", "gray", "chrome", "titanium")):
        return STONE_GREY
    return default_rgb


def _select_procedural_archetype(
    prompt: str,
    p_low: str,
    preds: List[SemanticPredicate],
) -> Tuple[Optional[str], Dict[str, Any], Optional[str], IntentMatchStatus]:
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
    elif "green" in p_low and "roof" in p_low:
        roof_rgb = FOREST_GREEN

    tower_pred = next((p.expected_int for p in preds if p.kind == PredicateKind.TOWER_PROMINENCE_COUNT), None)

    # 0. Compound Architectural Facility Head-Nouns (MUST win over vehicle modifier nouns, e.g. "aircraft hangar", "bus depot", "train station")
    if tower_pred not in (2, 4):
        span, st = _match_terms(
            prompt,
            ("aircraft hangar", "airplane hangar", "airship hangar", "blimp hangar", "aviation hangar", "airfield hangar", "hangar"),
            ("bus depot", "train depot", "rail depot", "car garage", "parking garage", "vehicle garage", "boathouse"),
        )
        if span and st:
            return "arched_aircraft_hangar", {"wall_rgb": wall_rgb, "roof_rgb": DARK_STONE}, span, st

        span, st = _match_terms(
            prompt,
            ("industrial factory", "warehouse", "radar station", "bunker", "watchpost"),
            ("factory",),
        )
        if span and st:
            return "open_domain_freeform", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb, "raw_prompt": p_low}, span, st

        span, st = _match_terms(
            prompt,
            ("airplane museum", "aviation museum", "airport terminal", "bus terminal"),
            (),
        )
        if span and st:
            return "colonnade_pavilion", {"stone_rgb": wall_rgb}, span, st

        span, st = _match_terms(
            prompt,
            ("train station", "railway station", "fire station", "firehouse"),
            (),
        )
        if span and st:
            return "gable_cottage", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, span, st

    # 1. Aircraft archetypes (exact + ordinary synonyms such as "plane")
    span, st = _match_terms(
        prompt,
        ("airliner", "jetliner", "commercial airliner"),
        ("passenger plane", "commercial airplane", "jumbo jet", "passenger jet", "widebody jet", "regional jet"),
    )
    if span and st:
        return "swept_wing_airliner", {"fuselage_rgb": COTTAGE_WHITE, "accent_rgb": ROOF_BLUE if "blue" in p_low else FOREST_GREEN if "green" in p_low else ROOF_RED}, span, st

    span, st = _match_terms(prompt, ("sailplane", "glider"), ("soaring plane", "motor glider"))
    if span and st:
        return "sailplane_glider", {"body_rgb": COTTAGE_WHITE, "accent_rgb": ROOF_RED if "red" in p_low else ROOF_BLUE}, span, st

    span, st = _match_terms(
        prompt,
        ("delta jet", "fighter jet", "supersonic jet"),
        ("fighter plane", "jet fighter", "stealth jet", "interceptor jet", "strike fighter"),
    )
    if span and st:
        return (
            "delta_jet_aircraft",
            {"body_rgb": DARK_STONE if ("dark" in p_low or "stealth" in p_low or "black" in p_low) else STONE_GREY, "accent_rgb": ROOF_BLUE if "blue" in p_low else BRIGHT_YELLOW if "yellow" in p_low else ROOF_RED},
            span,
            st,
        )

    span, st = _match_terms(
        prompt,
        ("biplane", "airplane", "aeroplane", "aircraft"),
        ("plane", "propeller plane", "vintage plane", "twin-wing plane", "crop duster", "bush plane", "seaplane", "triplane"),
    )
    if span and st:
        bp_rgb = _resolve_prompt_primary_rgb(p_low, ROOF_RED)
        return (
            "biplane_aircraft",
            {"body_rgb": bp_rgb, "wing_rgb": COTTAGE_WHITE},
            span,
            st,
        )

    # 2. Ships, rovers, everyday automobiles, trains, robots/mechs & suspension bridges
    span, st = _match_terms(
        prompt,
        ("cog ship", "sailing ship", "galleon", "caravel", "viking ship", "frigate", "clipper ship"),
        ("sailboat", "pirate ship", "fishing boat", "cargo ship", "tugboat", "yacht", "ship", "boat"),
    )
    if span and st:
        return "medieval_cog_ship", {"hull_rgb": TIMBER_BROWN, "sail_rgb": COTTAGE_WHITE}, span, st

    span, st = _match_terms(
        prompt,
        ("mars rover", "rover", "lunar buggy", "mars buggy", "moon buggy", "space crawler", "dune buggy"),
        ("armored truck", "explorer vehicle", "all-terrain rover", "buggy"),
    )
    if span and st:
        body_c = _resolve_prompt_primary_rgb(p_low, COTTAGE_WHITE)
        return "mars_explorer_rover", {"body_rgb": body_c, "wheel_rgb": DARK_STONE}, span, st

    span, st = _match_terms(
        prompt,
        ("city bus", "transit bus", "school bus", "double-decker bus", "shuttle bus", "tour bus", "coach bus"),
        ("trolleybus", "streetcar", "bus"),
    )
    if span and st:
        bus_c = _resolve_prompt_primary_rgb(p_low, ROOF_RED)
        return "transit_city_bus", {"body_rgb": bus_c, "roof_rgb": COTTAGE_WHITE}, span, st

    span, st = _match_terms(
        prompt,
        ("pickup truck", "flatbed truck", "delivery truck", "cargo truck", "dump truck", "fire truck", "tow truck", "off-road truck"),
        ("pickup", "4x4 truck", "suv", "jeep", "delivery van", "camper van", "ambulance", "van", "truck"),
    )
    if span and st:
        trk_c = _resolve_prompt_primary_rgb(p_low, BRIGHT_YELLOW)
        return "utility_pickup_truck", {"body_rgb": trk_c, "trim_rgb": CHARCOAL_BLACK}, span, st

    span, st = _match_terms(
        prompt,
        ("sports car", "race car", "racing car", "supercar", "roadster", "convertible", "coupe", "muscle car", "sedan", "hatchback"),
        ("convertible automobile", "vintage car", "classic car", "compact car", "police car", "patrol car", "taxicab", "taxi", "automobile", "car"),
    )
    if span and st:
        car_c = _resolve_prompt_primary_rgb(p_low, ROOF_RED)
        open_top = any(w in p_low for w in ("convertible", "roadster", "cabriolet", "open-top", "open top"))
        return "roadster_sports_car", {"body_rgb": car_c, "trim_rgb": CHARCOAL_BLACK, "open_top": open_top}, span, st

    span, st = _match_terms(
        prompt,
        ("locomotive", "steam train", "train engine", "steam engine"),
        ("freight train", "railway engine", "express train", "diesel locomotive", "train"),
    )
    if span and st:
        return "locomotive_train_engine", {"boiler_rgb": DARK_STONE, "cab_rgb": _resolve_prompt_primary_rgb(p_low, roof_rgb)}, span, st

    # Robotics & Mechs (specific quadruped / wheeled droid -> heavy mech -> humanoid android)
    span, st = _match_terms(
        prompt,
        ("spider robot", "spider mech", "spider walker", "quadruped robot", "four-legged robot", "four-legged walker", "hexapod robot", "crab mech", "crab robot", "crab walker", "scorpion robot"),
        ("robot dog", "robotic dog", "robo-dog", "beetle bot", "insectoid robot", "quadruped bot"),
    )
    if span and st:
        q_c = _resolve_prompt_primary_rgb(p_low, DARK_STONE)
        return "quadruped_walker_bot", {"body_rgb": q_c, "accent_rgb": ROOF_RED if q_c != ROOF_RED else GOLD_BRASS}, span, st

    span, st = _match_terms(
        prompt,
        ("wheeled droid", "delivery droid", "astromech droid", "rover droid", "rolling droid", "service droid", "wheeled robot"),
        ("courier bot", "warehouse robot", "tracked robot", "droid"),
    )
    if span and st:
        d_acc = _resolve_prompt_primary_rgb(p_low, ROOF_BLUE)
        return "wheeled_rover_droid", {"body_rgb": COTTAGE_WHITE, "accent_rgb": d_acc if d_acc != COTTAGE_WHITE else ROOF_BLUE}, span, st

    span, st = _match_terms(
        prompt,
        ("sentinel mech", "combat mech", "titan mech", "mech", "mecha", "bipedal walker", "battle walker"),
        ("sentinel robot", "exo-suit", "exosuit", "power loader", "walker"),
    )
    if span and st:
        arm_c = _resolve_prompt_primary_rgb(p_low, STONE_GREY)
        return "armored_sentinel_mech", {"armor_rgb": arm_c, "frame_rgb": DARK_STONE}, span, st

    span, st = _match_terms(
        prompt,
        ("humanoid robot", "service robot", "companion robot", "helper robot", "security robot", "retro robot", "tin robot", "android", "cyborg"),
        ("industrial robot", "automaton", "robot", "bot"),
    )
    if span and st:
        rob_c = _resolve_prompt_primary_rgb(p_low, ROOF_BLUE)
        return "humanoid_android_robot", {"body_rgb": rob_c, "accent_rgb": COTTAGE_WHITE if rob_c != COTTAGE_WHITE else ROOF_BLUE}, span, st

    span, st = _match_terms(
        prompt,
        ("suspension bridge", "cable-stayed bridge", "twin-pylon bridge", "truss bridge"),
        (),
    )
    if span and st:
        return "suspension_truss_bridge", {"stone_rgb": wall_rgb, "tower_rgb": roof_rgb}, span, st

    # 3. Observatory, manor, catamaran, pagoda, colonnade, ziggurat, bridge, arch
    if any(w in p_low for w in ("observatory", "planetarium", "pantheon", "capitol dome")) or ("rotunda" in p_low and "dome" in p_low):
        m_obs = re.search(r"\b(observatory|planetarium|rotunda|pantheon|capitol\s+dome)\b", prompt, re.I)
        return "domed_observatory_temple", {"wall_rgb": wall_rgb, "dome_rgb": STONE_GREY, "has_door": True}, (m_obs.group(1) if m_obs else "observatory"), IntentMatchStatus.EXACT_ARCHETYPE_MATCH

    span, st = _match_terms(
        prompt,
        ("multi-wing manor", "country manor", "winged mansion"),
        ("symmetric manor", "chateau with flanking wings", "manor", "mansion", "chateau", "villa", "palace"),
    )
    if span and st and tower_pred not in (2, 4):
        return "multi_wing_manor", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, span, st

    span, st = _match_terms(
        prompt,
        ("catamaran",),
        (),
    )
    if span and st:
        return "open_domain_freeform", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb, "raw_prompt": p_low}, span, st

    span, st = _match_terms(prompt, ("pagoda",), ("tiered shrine",))
    if span and st:
        return "tiered_pagoda_tower", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, span, st

    span, st = _match_terms(prompt, ("colonnade", "pediment"), ("pavilion", "greek temple", "roman temple", "parthenon", "gazebo", "museum"))
    if span and st:
        return "colonnade_pavilion", {"stone_rgb": wall_rgb}, span, st

    span, st = _match_terms(
        prompt,
        ("ziggurat", "stepped pyramid", "memorial plinth"),
        ("stepped stone pyramid", "stepped shrine", "pyramid", "shrine", "plinth"),
    )
    if span and st:
        return (
            "stepped_ziggurat",
            {
                "stone_rgb": wall_rgb,
                "has_entrance": any(w in p_low for w in ("entrance", "opening", "chamber")),
                "with_central_spire": (tower_pred == 1),
            },
            span,
            st,
        )

    span, st = _match_terms(prompt, ("viaduct", "aqueduct", "footbridge", "covered bridge"), ("bridge",))
    if span and st:
        return (
            "arched_viaduct_bridge",
            {
                "stone_rgb": wall_rgb,
                "with_roof": ("covered" in p_low or "roof" in p_low),
                "with_guard_tower": (tower_pred == 1),
            },
            span,
            st,
        )

    if any(w in p_low for w in ("triumphal arch", "ceremonial stone gateway", "moon-gate")) or (
        "triumphal" in p_low and "arch" in p_low
    ):
        m_ar = re.search(r"\b(triumphal(?:\s+stone)?\s+arch|ceremonial\s+stone\s+gateway|moon-gate)\b", prompt, re.I)
        return (
            "triumphal_arch_monument",
            {"stone_rgb": wall_rgb},
            (m_ar.group(1) if m_ar else "triumphal arch"),
            IntentMatchStatus.EXACT_ARCHETYPE_MATCH,
        )

    # 4. Fortifications, gatehouses, chapels, cottages, towers, castles & explicit courtyards
    if tower_pred == 4:
        span_f = next((p.prompt_span for p in preds if p.kind == PredicateKind.TOWER_PROMINENCE_COUNT), "four towers")
        return "four_tower_fortress", {"wall_rgb": wall_rgb}, span_f, IntentMatchStatus.EXACT_ARCHETYPE_MATCH

    if tower_pred == 2 or any(w in p_low for w in ("gatehouse", "barbican", "city gate")):
        m_gh = re.search(r"\b(gatehouse|barbican|city\s+gate)\b", prompt, re.I)
        span_2 = m_gh.group(1) if m_gh else next((p.prompt_span for p in preds if p.kind == PredicateKind.TOWER_PROMINENCE_COUNT), "twin towers")
        return "twin_tower_gatehouse", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, span_2, IntentMatchStatus.EXACT_ARCHETYPE_MATCH

    if "chapel" in p_low and (tower_pred == 1 or "spire" in p_low or "bell" in p_low):
        return "bell_chapel", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, "chapel", IntentMatchStatus.EXACT_ARCHETYPE_MATCH

    span, st = _match_terms(
        prompt,
        ("gable cottage", "cottage", "chalet", "tavern", "longhouse", "barn", "workshop", "farmhouse", "townhouse", "schoolhouse"),
        ("cabin", "house", "hut", "lodge", "chapel", "bakery", "inn", "smithy"),
    )
    if span and st:
        return "gable_cottage", {"wall_rgb": wall_rgb, "roof_rgb": roof_rgb}, span, st

    if "castle" not in p_low and "courtyard" not in p_low and "citadel" not in p_low and "bastion" not in p_low and "fortress" not in p_low:
        span, st = _match_terms(
            prompt,
            ("lighthouse", "bellfry", "belfry", "clocktower", "clock tower", "bell tower", "water tower", "control tower", "wizard tower", "beacon tower", "obelisk", "watchtower keep"),
            ("watchtower", "lookout tower", "spire tower", "minaret", "tower", "turret"),
        )
        if span and st:
            return (
                "coastal_lighthouse",
                {
                    "shaft_rgb": wall_rgb,
                    "cap_rgb": roof_rgb,
                    "has_door": any(w in p_low for w in ("door", "doorway", "arch", "entrance")),
                },
                span,
                st,
            )

    if tower_pred == 1 or any(w in p_low for w in ("castle", "citadel", "bastion", "keep", "fortress", "fort", "outpost")):
        m_cs = re.search(r"\b(castle|citadel|bastion|keep|fortress|fort|outpost)\b", prompt, re.I)
        span_c = m_cs.group(1) if m_cs else next((p.prompt_span for p in preds if p.kind == PredicateKind.TOWER_PROMINENCE_COUNT), "castle")
        return (
            "courtyard_single_tower_castle",
            {
                "wall_rgb": wall_rgb,
                "roof_rgb": roof_rgb,
                "has_gate": any(w in p_low for w in ("gate", "gateway", "arch", "archway", "entrance", "entry")),
            },
            span_c,
            IntentMatchStatus.EXACT_ARCHETYPE_MATCH,
        )

    # ONLY match `walled_courtyard` when an explicit courtyard/enclosure noun appears!
    span, st = _match_terms(
        prompt,
        ("walled courtyard", "courtyard", "cloister", "bailey"),
        (
            "walled yard",
            "walled compound",
            "fortified enclosure",
            "curtain wall",
            "perimeter wall",
            "ceremonial sanctuary",
            "sanctuary",
        ),
    )
    if span and st:
        return "walled_courtyard", {"stone_rgb": wall_rgb}, span, st

    # 5. Furniture Archetypes (evaluated after buildings so "cottage with interior table" stays a cottage!)
    wood_c = _resolve_prompt_primary_rgb(p_low, TIMBER_BROWN)
    span, st = _match_terms(
        prompt,
        ("canopy bed", "four-poster bed", "four-poster canopy bed", "bunk bed", "sleigh bed", "king bed", "queen bed", "twin bed", "double bed"),
        ("single bed", "daybed", "crib", "bed"),
    )
    if span and st:
        bed_c = ROOF_RED if "red" in p_low else FOREST_GREEN if "green" in p_low else COTTAGE_WHITE if "white" in p_low else ROOF_BLUE
        is_poster = any(w in p_low for w in ("canopy", "four-poster", "four poster", "poster"))
        return "headboard_bed_frame", {"wood_rgb": TIMBER_BROWN, "bedding_rgb": bed_c, "four_poster": is_poster}, span, st

    span, st = _match_terms(
        prompt,
        ("living room sofa", "sectional sofa", "sofa", "couch", "loveseat", "park bench", "garden bench", "wooden bench"),
        ("settee", "chaise", "pew", "bench"),
    )
    if span and st:
        is_bench = "bench" in p_low or "pew" in p_low
        fab_c = _resolve_prompt_primary_rgb(p_low, TIMBER_BROWN if is_bench else ROOF_BLUE)
        return "upholstered_sofa_bench", {"fabric_rgb": fab_c, "frame_rgb": DARK_STONE if is_bench else TIMBER_BROWN}, span, st

    span, st = _match_terms(
        prompt,
        ("bookshelf", "bookcase", "display cabinet", "china cabinet", "wardrobe", "armoire", "dresser", "sideboard", "credenza"),
        ("shelving unit", "chest of drawers", "cupboard", "cabinet", "locker", "shelf"),
    )
    if span and st:
        return "tiered_bookshelf_cabinet", {"wood_rgb": wood_c, "book_rgb": ROOF_BLUE}, span, st

    span, st = _match_terms(
        prompt,
        ("desk lamp", "table lamp", "floor lamp", "street lamp", "lamppost", "lantern"),
        ("chandelier", "candelabra", "lamp"),
    )
    if span and st:
        sh_c = _resolve_prompt_primary_rgb(p_low, COTTAGE_WHITE)
        return "table_lantern_lamp", {"base_rgb": GOLD_BRASS, "shade_rgb": sh_c}, span, st

    span, st = _match_terms(
        prompt,
        ("dining table", "coffee table", "kitchen table", "picnic table", "conference table", "side table", "end table", "writing desk", "office desk", "study desk", "computer desk"),
        ("workbench", "reception desk", "vanity desk", "table", "desk"),
    )
    if span and st:
        is_desk = "desk" in p_low or "workbench" in p_low
        top_c = SANDSTONE_TAN if wood_c == TIMBER_BROWN else TIMBER_BROWN
        return "trestle_table_desk", {"wood_rgb": wood_c, "inlay_rgb": top_c, "with_hutch": is_desk}, span, st

    span, st = _match_terms(
        prompt,
        ("dining chair", "armchair", "rocking chair", "office chair", "lounge chair", "wooden chair", "kitchen chair", "throne"),
        ("barstool", "stool", "chair"),
    )
    if span and st:
        cush_c = ROOF_BLUE if "blue" in p_low else FOREST_GREEN if "green" in p_low else ROOF_RED
        return "high_back_chair", {"wood_rgb": wood_c, "cushion_rgb": cush_c}, span, st

    # 6. Iconic Tabletop & Household Objects (NOTE: string instruments like "violin" remain UNSUPPORTED_SUBJECT!)
    span, st = _match_terms(
        prompt,
        ("teapot", "tea kettle", "kettle", "coffee pot", "pitcher", "watering can"),
        ("amphora", "trophy cup", "chalice", "goblet", "urn", "vase", "jug", "mug"),
    )
    if span and st:
        v_c = _resolve_prompt_primary_rgb(p_low, COTTAGE_WHITE)
        acc_c = GOLD_BRASS if v_c in (ROOF_BLUE, ROOF_RED, CHARCOAL_BLACK) else ROOF_BLUE
        return "sculpted_teapot_vessel", {"vessel_rgb": v_c, "accent_rgb": acc_c}, span, st

    span, st = _match_terms(
        prompt,
        ("treasure chest", "pirate chest", "pirate treasure chest", "wooden trunk", "steamer trunk", "storage chest", "coffer"),
        ("jewelry box", "toolbox", "crate", "chest"),
    )
    if span and st:
        return "banded_treasure_chest", {"wood_rgb": TIMBER_BROWN, "band_rgb": GOLD_BRASS}, span, st

    span, st = _match_terms(
        prompt,
        ("grandfather clock", "pendulum clock", "floor clock", "mantel clock", "cuckoo clock"),
        ("alarm clock", "hourglass", "sundial"),
    )
    if span and st:
        return "tall_grandfather_clock", {"wood_rgb": wood_c, "dial_rgb": COTTAGE_WHITE}, span, st

    span, st = _match_terms(
        prompt,
        ("grand piano", "baby grand piano", "upright piano", "harpsichord", "pipe organ"),
        ("piano",),
    )
    if span and st:
        p_c = COTTAGE_WHITE if "white" in p_low else TIMBER_BROWN if any(w in p_low for w in ("wood", "wooden", "brown", "mahogany", "walnut")) else CHARCOAL_BLACK
        return "grand_keyboard_piano", {"body_rgb": p_c, "key_rgb": COTTAGE_WHITE}, span, st

    # Unrecognized prompt subject (e.g. "violin"): NEVER silently return walled_courtyard!
    return None, {}, None, IntentMatchStatus.UNSUPPORTED_SUBJECT


def _ensure_archetype_baseline_predicates(
    macro_id: str,
    recognized_span: str,
    preds: List[SemanticPredicate],
) -> List[SemanticPredicate]:
    """Ensure every supported Route A archetype carries >= 1 non-vacuous structural SemanticPredicate (`Phase Y1`)."""
    existing_kinds = {p.kind for p in preds}
    next_idx = len(preds) + 1

    if macro_id == "walled_courtyard" and PredicateKind.COURTYARD_PERIMETER_ENCLOSURE not in existing_kinds:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.COURTYARD_PERIMETER_ENCLOSURE,
                is_hard=True,
                prompt_span=recognized_span or "courtyard",
                expected_int=1,
            )
        )
        return preds

    if macro_id in ("biplane_aircraft", "swept_wing_airliner", "sailplane_glider", "delta_jet_aircraft"):
        if PredicateKind.BILATERAL_WINGSPAN_ASPECT not in existing_kinds:
            preds.append(
                SemanticPredicate(
                    predicate_id=f"P{next_idx}",
                    kind=PredicateKind.BILATERAL_WINGSPAN_ASPECT,
                    is_hard=True,
                    prompt_span=recognized_span or macro_id,
                    expected_int=1,
                )
            )
            next_idx += 1
        if PredicateKind.AFT_TAIL_EMPENNAGE not in existing_kinds:
            preds.append(
                SemanticPredicate(
                    predicate_id=f"P{next_idx}",
                    kind=PredicateKind.AFT_TAIL_EMPENNAGE,
                    is_hard=True,
                    prompt_span=recognized_span or macro_id,
                    expected_int=1,
                )
            )
        return preds

    if macro_id in (
        "medieval_cog_ship",
        "locomotive_train_engine",
        "mars_explorer_rover",
        "roadster_sports_car",
        "utility_pickup_truck",
        "transit_city_bus",
    ):
        if PredicateKind.LONGITUDINAL_VEHICLE_ASPECT not in existing_kinds:
            preds.append(
                SemanticPredicate(
                    predicate_id=f"P{next_idx}",
                    kind=PredicateKind.LONGITUDINAL_VEHICLE_ASPECT,
                    is_hard=True,
                    prompt_span=recognized_span or macro_id,
                    expected_int=1,
                )
            )
        return preds

    if macro_id == "arched_aircraft_hangar":
        if PredicateKind.OPENING_PASSABILITY not in existing_kinds:
            preds.append(
                SemanticPredicate(
                    predicate_id=f"P{next_idx}",
                    kind=PredicateKind.OPENING_PASSABILITY,
                    is_hard=True,
                    prompt_span=recognized_span or "hangar",
                    expected_int=1,
                    min_width_ldu=40,
                    min_height_ldu=48,
                )
            )
        return preds

    if preds:
        return preds

    if macro_id in ("gable_cottage", "bell_chapel"):
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.ROOF_CLOSURE,
                is_hard=True,
                prompt_span=recognized_span or macro_id,
                expected_int=1,
            )
        )
    elif macro_id in (
        "coastal_lighthouse",
        "tiered_pagoda_tower",
        "stepped_ziggurat",
        "armored_sentinel_mech",
        "humanoid_android_robot",
        "tall_grandfather_clock",
        "tiered_bookshelf_cabinet",
        "table_lantern_lamp",
    ):
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.MIN_HEIGHT_COURSES,
                is_hard=True,
                prompt_span=recognized_span or macro_id,
                expected_int=3,
            )
        )
    elif macro_id in ("arched_viaduct_bridge", "suspension_truss_bridge"):
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.BRIDGE_DECK_CONTINUITY,
                is_hard=True,
                prompt_span=recognized_span or macro_id,
                expected_int=1,
            )
        )
    elif macro_id == "courtyard_single_tower_castle":
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=recognized_span or "castle",
                expected_int=1,
            )
        )
    elif macro_id == "twin_tower_gatehouse":
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=recognized_span or "gatehouse",
                expected_int=2,
            )
        )
    elif macro_id == "four_tower_fortress":
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.TOWER_PROMINENCE_COUNT,
                is_hard=True,
                prompt_span=recognized_span or "fortress",
                expected_int=4,
            )
        )
    else:
        preds.append(
            SemanticPredicate(
                predicate_id=f"P{next_idx}",
                kind=PredicateKind.STRUCTURAL_FOOTPRINT_ASPECT,
                is_hard=True,
                prompt_span=recognized_span or macro_id,
                expected_int=1,
            )
        )
    return preds


def resolve_request_interpretation(request: ArchitectRequest) -> IntentSpec:
    """
    Single authoritative `ArchitectRequest -> IntentSpec` (+ `IntentInterpretation`) resolver
    shared across `/api/architect/preflight`, `router.py`, CLI `build`/`edit`, and all workflows.
    """
    prompt = (request.text_prompt or "").strip()
    p_low = prompt.lower()
    p_sha = canonical_prompt_sha256(prompt)

    detected_motion, motion_span = _detect_motion(p_low)
    eff_motion = detected_motion
    static_sub_accepted = False
    extra_unchecked: List[str] = []
    if detected_motion == RequiredMotionMode.FUNCTIONAL_MOTION and request.accept_static_pose_substitute:
        eff_motion = RequiredMotionMode.STATIC_POSE
        static_sub_accepted = True
        extra_unchecked.append(f"functional_motion_substituted_by_static_pose ({motion_span or 'mechanism'})")

    has_media = any(
        (
            request.mesh_path is not None,
            request.image_path is not None,
            request.image_base64 is not None,
            request.upload_id is not None,
        )
    )
    has_robot_or_facility_head = bool(
        _ROBOT_HEAD_NOUN_RE.search(prompt) or _ARCHITECTURAL_FACILITY_HEAD_NOUN_RE.search(prompt)
    )
    organic_span = None if has_robot_or_facility_head else _detect_organic_span(prompt)
    media_req_organic_span = None if has_robot_or_facility_head else _detect_media_required_organic_span(prompt)

    # 1. Imported `.mpd` scene edit (`UC5` / `CERT_IMPORTED_EDIT_STATIC`)
    if request.existing_mpd_text is not None:
        m_status = (
            IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
            if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION
            else IntentMatchStatus.IMPORTED_SCENE_EDIT
        )
        tier = CapabilityTier.DEFERRED if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION else CapabilityTier.TIER_V1_CORE
        unchecked_ed = tuple([*extra_unchecked, *_extract_unchecked_modifiers(prompt)])
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=m_status,
            evidence_source=IntentEvidenceSource.IMPORTED_MPD_ACTION,
            recognized_subject_span=None,
            accepted_archetype_id=None,
            executed_target_id=f"imported_edit:{request.edit_mode.lower()}",
            assumed_interpretation_summary=(
                "Functional motion edit is outside Tier V1 static certification scope."
                if m_status == IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
                else f"Transactional {request.edit_mode.lower()} on imported LDraw scene."
            ),
            edit_action_summary=prompt or request.edit_mode,
            requested_motion=detected_motion,
            accepted_static_interpretation=static_sub_accepted,
            checked_requirements=("imported_mpd_delta_and_equilibrium",),
            unchecked_modifiers=unchecked_ed,
        )
        return IntentSpec(
            subject_category="imported_scene_edit",
            selected_route=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            capability_tier=tier,
            required_motion=eff_motion,
            hard_predicates=(),
            editable_preferences={"raw_prompt": p_low},
            macro_template_id=None,
            interpretation=interp,
        )

    # 2. Conditioned Media Input (`mesh_path`, `image_path`, `image_base64`, `upload_id`)
    if has_media and request.route_override not in (GenerationRoute.ROUTE_A_PROCEDURAL_DSL, GenerationRoute.HYBRID_COMPOSITE):
        is_mesh = bool(request.mesh_path) or (
            bool(request.upload_id) and str(request.upload_id).lower().endswith((".stl", ".obj", ".glb", ".gltf", ".ply"))
        )
        ev_src = IntentEvidenceSource.UPLOADED_MESH if is_mesh else IntentEvidenceSource.UPLOADED_PHOTO
        subj_cat = "conditioned_mesh_subject" if is_mesh else "conditioned_photo_subject"
        preds_media = _extract_explicit_predicates(prompt, p_low, GenerationRoute.ROUTE_B_CONDITIONED_FIELD) if prompt else []
        m_status = (
            IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
            if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION
            else IntentMatchStatus.CONDITIONED_MEDIA_INPUT
        )
        tier = (
            CapabilityTier.DEFERRED
            if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION
            else (CapabilityTier.TIER_V1_CORE if is_mesh else CapabilityTier.TIER_V1_EXPERIMENTAL)
        )
        unchecked_m = tuple([*extra_unchecked, *_extract_unchecked_modifiers(prompt)])
        checked_m = tuple(
            [("watertight_mesh_conditioning" if is_mesh else "photo_2_5d_relief_conditioning")]
            + [p.prompt_span for p in preds_media]
        )
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=m_status,
            evidence_source=ev_src,
            recognized_subject_span=organic_span or (prompt if prompt else None),
            accepted_archetype_id=None,
            executed_target_id="uploaded_watertight_mesh" if is_mesh else "single_photo_2_5d_relief",
            assumed_interpretation_summary=(
                "Direct 3D watertight mesh conditioning."
                if is_mesh
                else "Single-photo de-lit 2.5D bilateral sculptural relief."
            ),
            requested_motion=detected_motion,
            accepted_static_interpretation=static_sub_accepted,
            checked_requirements=checked_m,
            unchecked_modifiers=unchecked_m,
        )
        return IntentSpec(
            subject_category=subj_cat,
            selected_route=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            capability_tier=tier,
            required_motion=eff_motion,
            hard_predicates=tuple(preds_media),
            editable_preferences={"raw_prompt": p_low},
            macro_template_id=None,
            interpretation=interp,
        )

    # 3. Deferred `HYBRID_COMPOSITE`
    if request.route_override == GenerationRoute.HYBRID_COMPOSITE:
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=IntentMatchStatus.UNSUPPORTED_SUBJECT,
            evidence_source=IntentEvidenceSource.NONE,
            assumed_interpretation_summary="HYBRID_COMPOSITE multi-regime scenes are deferred outside Tier V1.",
            requested_motion=detected_motion,
            proposed_alternatives=DEFAULT_UNSUPPORTED_ALTERNATIVES,
        )
        return IntentSpec(
            subject_category="hybrid_composite_deferred",
            selected_route=GenerationRoute.HYBRID_COMPOSITE,
            capability_tier=CapabilityTier.DEFERRED,
            required_motion=eff_motion,
            hard_predicates=(),
            macro_template_id=None,
            interpretation=interp,
        )

    # 4. Text-Only Organic (`ORGANIC_CONCEPT_ANCHOR` vs `ORGANIC_TEXT_REQUIRES_MEDIA`; NEVER carries `walled_courtyard`!)
    if request.accepted_archetype_override is None and organic_span is not None and request.route_override in (
        GenerationRoute.AUTO,
        GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
    ):
        clean_slug = re.sub(r"[^a-z0-9]+", "_", organic_span.lower()).strip("_")
        preds_org = _extract_explicit_predicates(prompt, p_low, GenerationRoute.ROUTE_B_CONDITIONED_FIELD)
        m_status = (
            IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
            if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION
            else IntentMatchStatus.ORGANIC_CONCEPT_ANCHOR
        )
        tier = CapabilityTier.DEFERRED if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION else CapabilityTier.TIER_V1_EXPERIMENTAL
        unchecked_o = tuple([*extra_unchecked, *_extract_unchecked_modifiers(prompt)])
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=m_status,
            evidence_source=IntentEvidenceSource.ORGANIC_2D_3D_CONCEPT_ANCHOR,
            recognized_subject_span=organic_span,
            accepted_archetype_id=None,
            executed_target_id=f"organic_2d_3d_concept_anchor:{clean_slug}",
            assumed_interpretation_summary=(
                f"Text-only sculptural concept anchor for '{organic_span}' (no courtyard template)."
            ),
            requested_motion=detected_motion,
            accepted_static_interpretation=static_sub_accepted,
            checked_requirements=tuple(["organic_3d_sculptural_envelope"] + [p.prompt_span for p in preds_org]),
            unchecked_modifiers=unchecked_o,
        )
        return IntentSpec(
            subject_category=f"organic_{clean_slug}",
            selected_route=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            capability_tier=tier,
            required_motion=eff_motion,
            hard_predicates=tuple(preds_org),
            editable_preferences={"raw_prompt": p_low},
            macro_template_id=None,
            interpretation=interp,
        )

    if request.accepted_archetype_override is None and (
        media_req_organic_span is not None or request.route_override == GenerationRoute.ROUTE_B_CONDITIONED_FIELD
    ):
        span_lbl = media_req_organic_span or (prompt if prompt else "sculptural subject")
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=(
                IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED
                if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION
                else IntentMatchStatus.ORGANIC_TEXT_REQUIRES_MEDIA
            ),
            evidence_source=IntentEvidenceSource.NONE,
            recognized_subject_span=media_req_organic_span,
            accepted_archetype_id=None,
            executed_target_id=None,
            assumed_interpretation_summary=(
                f"Organic/sculptural subject {span_lbl!r} has no uploaded reference media and no offline "
                "procedural template; upload a reference photo (--image) or 3D mesh (--mesh)."
            ),
            requested_motion=detected_motion,
            accepted_static_interpretation=static_sub_accepted,
            checked_requirements=(),
            unchecked_modifiers=(),
            proposed_alternatives=DEFAULT_UNSUPPORTED_ALTERNATIVES,
        )
        return IntentSpec(
            subject_category="organic_text_requires_media",
            selected_route=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
            capability_tier=CapabilityTier.DEFERRED,
            required_motion=eff_motion,
            hard_predicates=(),
            editable_preferences={},
            macro_template_id=None,
            interpretation=interp,
        )

    # 5. Procedural `Route A` (explicit override OR lexical/synonym table)
    preds = _extract_explicit_predicates(prompt, p_low, GenerationRoute.ROUTE_A_PROCEDURAL_DSL)

    if request.accepted_archetype_override is not None:
        macro_id = request.accepted_archetype_override.strip()
        _, prefs, _, _ = _select_procedural_archetype(prompt or macro_id.replace("_", " "), (prompt or macro_id).lower(), preds)
        prefs.setdefault("raw_prompt", p_low)
        rec_span = prompt or macro_id
        match_status = IntentMatchStatus.EXPLICIT_ARCHETYPE_OVERRIDE
        ev_source = IntentEvidenceSource.USER_ARCHETYPE_OVERRIDE
    else:
        macro_id, prefs, rec_span, match_status = _select_procedural_archetype(prompt, p_low, preds)
        ev_source = IntentEvidenceSource.LEXICAL_ARCHETYPE_TABLE if macro_id is not None else IntentEvidenceSource.NONE

    if eff_motion == RequiredMotionMode.FUNCTIONAL_MOTION:
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=IntentMatchStatus.FUNCTIONAL_MOTION_UNSUPPORTED,
            evidence_source=ev_source,
            recognized_subject_span=rec_span,
            accepted_archetype_id=macro_id,
            executed_target_id=None,
            assumed_interpretation_summary=(
                f"Functional moving mechanism ({motion_span or 'motion'}) is outside Tier V1 static certification scope; "
                "request a static pose or pass --accept-static-pose."
            ),
            requested_motion=detected_motion,
            accepted_static_interpretation=False,
            checked_requirements=tuple(p.prompt_span for p in preds),
            unchecked_modifiers=tuple(_extract_unchecked_modifiers(prompt)),
            proposed_alternatives=(
                "Re-prompt for a static display pose without moving mechanisms.",
                "Pass --accept-static-pose / accept_static_pose_substitute=True to build a static CERTIFIED_PARTIAL model.",
            ),
        )
        return IntentSpec(
            subject_category=macro_id or "functional_motion_unsupported",
            selected_route=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            capability_tier=CapabilityTier.DEFERRED,
            required_motion=eff_motion,
            hard_predicates=tuple(preds),
            editable_preferences=prefs,
            macro_template_id=macro_id,
            interpretation=interp,
        )

    if macro_id is None:
        summary_unrec = (
            f"Unrecognized procedural subject for prompt {prompt!r}: Mixer refuses to substitute an unrelated "
            "courtyard template. Upload a reference photo/3D mesh or choose a supported procedural archetype."
        )
        interp = IntentInterpretation(
            raw_prompt=prompt,
            canonical_prompt_sha256=p_sha,
            match_status=IntentMatchStatus.UNSUPPORTED_SUBJECT,
            evidence_source=IntentEvidenceSource.NONE,
            recognized_subject_span=None,
            accepted_archetype_id=None,
            executed_target_id=None,
            assumed_interpretation_summary=summary_unrec,
            requested_motion=detected_motion,
            accepted_static_interpretation=static_sub_accepted,
            checked_requirements=(),
            unchecked_modifiers=(),
            proposed_alternatives=DEFAULT_UNSUPPORTED_ALTERNATIVES,
        )
        return IntentSpec(
            subject_category="unsupported_subject",
            selected_route=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
            capability_tier=CapabilityTier.DEFERRED,
            required_motion=eff_motion,
            hard_predicates=(),
            editable_preferences={},
            macro_template_id=None,
            interpretation=interp,
        )

    if macro_id in ("biplane_aircraft", "swept_wing_airliner", "sailplane_glider", "delta_jet_aircraft"):
        prefs["thin_wings"] = bool(request.inventory_snapshot.mode == "OPEN_CATALOG")
    elif macro_id == "gable_cottage" and request.accepted_archetype_override is None:
        prefs["with_chimney"] = bool(request.inventory_snapshot.mode == "OPEN_CATALOG")
    preds = _ensure_archetype_baseline_predicates(macro_id, rec_span or macro_id, preds)
    unchecked_all = tuple([*extra_unchecked, *_extract_unchecked_modifiers(prompt)])
    checked_spans = tuple(dict.fromkeys(p.prompt_span for p in preds if p.prompt_span))

    if match_status == IntentMatchStatus.EXPLICIT_ARCHETYPE_OVERRIDE:
        summary = f"Explicit user archetype override '{macro_id}'."
    elif match_status == IntentMatchStatus.SYNONYM_ARCHETYPE_MATCH:
        summary = f"Mapped synonym '{rec_span}' to procedural archetype '{macro_id}'."
    else:
        summary = f"Matched '{rec_span}' to procedural archetype '{macro_id}'."

    interp = IntentInterpretation(
        raw_prompt=prompt,
        canonical_prompt_sha256=p_sha,
        match_status=match_status,
        evidence_source=ev_source,
        recognized_subject_span=rec_span,
        accepted_archetype_id=macro_id,
        executed_target_id=macro_id,
        assumed_interpretation_summary=summary,
        requested_motion=detected_motion,
        accepted_static_interpretation=static_sub_accepted,
        checked_requirements=checked_spans,
        unchecked_modifiers=unchecked_all,
    )
    return IntentSpec(
        subject_category=macro_id,
        selected_route=GenerationRoute.ROUTE_A_PROCEDURAL_DSL,
        capability_tier=CapabilityTier.TIER_V1_CORE,
        required_motion=eff_motion,
        hard_predicates=tuple(preds),
        editable_preferences=prefs,
        macro_template_id=macro_id,
        interpretation=interp,
    )


def rebind_intent_for_llm_selected_macro(
    request: ArchitectRequest,
    intent: IntentSpec,
    selected_macro_id: str,
) -> IntentSpec:
    """
    When model-assisted DSL synthesis (`qwen3_vl_8b_mlx` / `ollama_tailnet_llm`) selects a different
    `selected_macro_id` than the initial lexical router match, preserve explicit user-prompt predicates
    and `accepted_archetype_id` while refreshing the archetype-baseline predicate to match the template
    actually synthesized (`Appendix A Y1`).
    """
    prompt = (request.text_prompt or "").strip()
    p_low = prompt.lower()
    explicit_preds = _extract_explicit_predicates(prompt, p_low, GenerationRoute.ROUTE_A_PROCEDURAL_DSL)
    preds = _ensure_archetype_baseline_predicates(selected_macro_id, selected_macro_id, explicit_preds)
    checked_spans = tuple(dict.fromkeys(p.prompt_span for p in preds if p.prompt_span))
    upd_interp = (
        intent.interpretation.model_copy(update={"checked_requirements": checked_spans})
        if intent.interpretation is not None
        else None
    )
    upd_prefs = dict(intent.editable_preferences)
    if selected_macro_id in ("biplane_aircraft", "swept_wing_airliner", "sailplane_glider", "delta_jet_aircraft"):
        upd_prefs["thin_wings"] = bool(request.inventory_snapshot.mode == "OPEN_CATALOG")
    return intent.model_copy(
        update={
            "subject_category": selected_macro_id,
            "macro_template_id": selected_macro_id,
            "hard_predicates": tuple(preds),
            "editable_preferences": upd_prefs,
            "interpretation": upd_interp,
        }
    )
