"""
Freeze `MARC-1`, `MARC-2` (`n = 50` held-out architectural prompts with independent expert predicates),
and `MARC-4` (`n = 30` stratified ground-truth 3D/albedo/mask/camera single-subject specs) in Stage A
BEFORE macro, router, or sizer tuning begins.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
FIX_DIR = REPO_ROOT / "benchmarks" / "fixtures"


def build_marc1_mutations() -> Dict[str, Any]:
    return {
        "suite_id": "MARC-1-Adversarial-Tamper-Suite-v2",
        "mutations": [
            {
                "id": "M1_POST_CERT_COLOR_SWAP",
                "description": "Mutate a placed brick's LDraw color code in exported .mpd after certificate generation.",
                "expected_rejection": "MPD_REPARSE_OR_INVENTORY_COLOR_MISMATCH",
            },
            {
                "id": "M2_ANCESTOR_SUBMODEL_POSE_SHIFT",
                "description": "Translate parent submodel Type-1 reference by +20 LDU while keeping locked child Type-1 line identical.",
                "expected_rejection": "LOCKED_WORLD_POSE_VIOLATION",
            },
            {
                "id": "M3_DELETED_TRACE_STEP",
                "description": "Delete one PLACE_PART / subtrace step from VersionedCertificateArtifact.execution_operations.",
                "expected_rejection": "INDEPENDENT_VERIFIER_TRACE_FAILURE",
            },
            {
                "id": "M4_DUPLICATE_PERSISTENT_INSTANCE_ID",
                "description": "Duplicate a 0 !MIXER_INST tag across two distinct Type-1 lines.",
                "expected_rejection": "DUPLICATE_INSTANCE_ID_REJECTED",
            },
            {
                "id": "M5_FOUNDATION_POLICY_MISMATCH",
                "description": "Claim TABLE_FRICTION_ONLY on request while certificate used CLUTCHED_BASEPLATE.",
                "expected_rejection": "FOUNDATION_POLICY_MISMATCH",
            },
            {
                "id": "M6_PLUS_ONE_COLOR_INVENTORY_OVERRUN",
                "description": "Use N+1 bricks of (part_id, color_id) when finite ledger supplies N.",
                "expected_rejection": "INVENTORY_LEDGER_OVERRUN",
            },
        ],
    }


def build_marc2_50_heldout_prompts() -> Dict[str, Any]:
    prompts: List[Dict[str, Any]] = []

    # 50 held-out prompts (25 Extended-1 finite-inventory + 25 Extended-2 open-catalog)
    specs = [
        # Single-tower castles & keeps (1..8)
        ("stone castle with a single watchtower and an arched front gate", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "a single watchtower"), ("OPENING_PASSABILITY", 1, "arched front gate"), ("ROOF_CLOSURE", 1, "watchtower")]),
        ("compact medieval keep with one corner tower and pitched roof", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "one corner tower"), ("ROOF_CLOSURE", 1, "pitched roof")]),
        ("fortified courtyard castle featuring a single tall spire tower and main gateway", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 1, "single tall spire tower"), ("OPENING_PASSABILITY", 1, "main gateway"), ("ROOF_CLOSURE", 1, "spire tower")]),
        ("desert sandstone fortress with a single central tower and arched entrance", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "a single central tower"), ("OPENING_PASSABILITY", 1, "arched entrance")]),
        ("hilltop citadel with one round turret and crenellated curtain wall", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 1, "one round turret")]),
        ("royal castle keep with a single red-roofed tower and courtyard gate", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "a single red-roofed tower"), ("OPENING_PASSABILITY", 1, "courtyard gate"), ("ROOF_CLOSURE", 1, "red-roofed tower")]),
        ("border outpost castle with exactly one watchtower and open archway", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 1, "exactly one watchtower"), ("OPENING_PASSABILITY", 1, "open archway")]),
        ("compact stone bastion with a single lookout tower", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "a single lookout tower")]),

        # Twin-tower gatehouses & facades (9..16)
        ("medieval gatehouse with two flanking towers and a central arched passage", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 2, "two flanking towers"), ("OPENING_PASSABILITY", 1, "central arched passage")]),
        ("twin-tower city gate with a walkthrough arch between two turrets", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 2, "twin-tower"), ("OPENING_PASSABILITY", 1, "walkthrough arch")]),
        ("cathedral west facade with two bell towers and a central doorway", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 2, "two bell towers"), ("OPENING_PASSABILITY", 1, "central doorway")]),
        ("fortress entrance flanked by two square towers with conical roofs", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 2, "two square towers"), ("ROOF_CLOSURE", 1, "conical roofs"), ("OPENING_PASSABILITY", 1, "fortress entrance")]),
        ("symmetrical castle gatehouse with twin watchtowers and open portal", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 2, "twin watchtowers"), ("OPENING_PASSABILITY", 1, "open portal")]),
        ("harbor fortress gate with two defensive towers and central arch", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 2, "two defensive towers"), ("OPENING_PASSABILITY", 1, "central arch")]),
        ("palace entrance with two slender minarets and central arched gate", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 2, "two slender minarets"), ("OPENING_PASSABILITY", 1, "central arched gate")]),
        ("stone barbican with two towers straddling a main road arch", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 2, "two towers"), ("OPENING_PASSABILITY", 1, "main road arch")]),

        # Cottages, houses & halls with pitched roofs & doors (17..24)
        ("cozy village cottage with a sloped gable roof and front doorway", "FINITE_10698", [("ROOF_CLOSURE", 1, "sloped gable roof"), ("OPENING_PASSABILITY", 1, "front doorway")]),
        ("alpine chalet house with a steep pitched red roof and entrance", "FINITE_10698", [("ROOF_CLOSURE", 1, "steep pitched red roof"), ("OPENING_PASSABILITY", 1, "entrance")]),
        ("medieval timber-and-stone tavern with a gable roof and arched door", "OPEN_CATALOG", [("ROOF_CLOSURE", 1, "gable roof"), ("OPENING_PASSABILITY", 1, "arched door")]),
        ("small country chapel with a pitched roof and single bell spire", "OPEN_CATALOG", [("ROOF_CLOSURE", 1, "pitched roof"), ("TOWER_PROMINENCE_COUNT", 1, "single bell spire")]),
        ("blacksmith workshop cottage with a sloped roof and wide open doorway", "FINITE_10698", [("ROOF_CLOSURE", 1, "sloped roof"), ("OPENING_PASSABILITY", 1, "wide open doorway")]),
        ("nordic longhouse hall with a continuous gable roof and front portal", "OPEN_CATALOG", [("ROOF_CLOSURE", 1, "continuous gable roof"), ("OPENING_PASSABILITY", 1, "front portal")]),
        ("whitewashed cottage with a blue sloped roof and doorway", "FINITE_10698", [("ROOF_CLOSURE", 1, "blue sloped roof"), ("OPENING_PASSABILITY", 1, "doorway")]),
        ("stone barn with a high gable roof and central wagon archway", "FINITE_10698", [("ROOF_CLOSURE", 1, "high gable roof"), ("OPENING_PASSABILITY", 1, "central wagon archway")]),

        # Bridges, viaducts & triumphal arches (25..32)
        ("stone footbridge with a central arch opening underneath a flat deck", "FINITE_10698", [("BRIDGE_DECK_CONTINUITY", 1, "flat deck"), ("OPENING_PASSABILITY", 1, "central arch opening")]),
        ("roman aqueduct bridge with an arched span and continuous top channel", "OPEN_CATALOG", [("BRIDGE_DECK_CONTINUITY", 1, "continuous top channel"), ("OPENING_PASSABILITY", 1, "arched span")]),
        ("classical triumphal arch monument with a wide central passage", "FINITE_10698", [("OPENING_PASSABILITY", 1, "wide central passage")]),
        ("river viaduct bridge with an arched waterway opening and parapet deck", "OPEN_CATALOG", [("BRIDGE_DECK_CONTINUITY", 1, "parapet deck"), ("OPENING_PASSABILITY", 1, "arched waterway opening")]),
        ("ceremonial stone gateway arch with flat entablature roof", "FINITE_10698", [("OPENING_PASSABILITY", 1, "stone gateway arch"), ("ROOF_CLOSURE", 1, "flat entablature roof")]),
        ("covered bridge with a continuous deck, pitched roof, and water arch below", "OPEN_CATALOG", [("BRIDGE_DECK_CONTINUITY", 1, "continuous deck"), ("ROOF_CLOSURE", 1, "pitched roof"), ("OPENING_PASSABILITY", 1, "water arch below")]),
        ("garden moon-gate arch wall with an open walkthrough portal", "FINITE_10698", [("OPENING_PASSABILITY", 1, "open walkthrough portal")]),
        ("fortified bridge span with a single guard tower at one end and arch below", "OPEN_CATALOG", [("BRIDGE_DECK_CONTINUITY", 1, "bridge span"), ("TOWER_PROMINENCE_COUNT", 1, "single guard tower"), ("OPENING_PASSABILITY", 1, "arch below")]),

        # Lighthouses, obelisks & freestanding towers (33..40)
        ("coastal lighthouse tower with a lantern cap roof and base doorway", "FINITE_10698", [("MIN_HEIGHT_COURSES", 6, "lighthouse tower"), ("ROOF_CLOSURE", 1, "lantern cap roof"), ("OPENING_PASSABILITY", 1, "base doorway")]),
        ("tall medieval bellfry tower with a pointed roof and ground arch", "OPEN_CATALOG", [("MIN_HEIGHT_COURSES", 6, "tall medieval bellfry tower"), ("ROOF_CLOSURE", 1, "pointed roof"), ("OPENING_PASSABILITY", 1, "ground arch")]),
        ("red-and-white striped lighthouse tower with domed lantern top", "FINITE_10698", [("MIN_HEIGHT_COURSES", 6, "lighthouse tower"), ("ROOF_CLOSURE", 1, "domed lantern top")]),
        ("stone clocktower monument with a peaked spire roof", "OPEN_CATALOG", [("MIN_HEIGHT_COURSES", 6, "stone clocktower"), ("ROOF_CLOSURE", 1, "peaked spire roof")]),
        ("square wizard tower with a conical roof and arched entrance", "FINITE_10698", [("MIN_HEIGHT_COURSES", 6, "wizard tower"), ("ROOF_CLOSURE", 1, "conical roof"), ("OPENING_PASSABILITY", 1, "arched entrance")]),
        ("harbor beacon tower on a stone plinth with capped lantern", "OPEN_CATALOG", [("MIN_HEIGHT_COURSES", 5, "harbor beacon tower"), ("ROOF_CLOSURE", 1, "capped lantern")]),
        ("slender stone obelisk monument tapering to a pyramidion cap", "FINITE_10698", [("MIN_HEIGHT_COURSES", 6, "slender stone obelisk"), ("ROOF_CLOSURE", 1, "pyramidion cap")]),
        ("watchtower keep with crenellated battlement crown and doorway", "FINITE_10698", [("MIN_HEIGHT_COURSES", 5, "watchtower keep"), ("OPENING_PASSABILITY", 1, "doorway")]),

        # Stepped pyramids, ziggurats, pavilions & four-tower forts (41..50)
        ("three-tier stepped ziggurat pyramid with a flat summit shrine", "FINITE_10698", [("MIN_HEIGHT_COURSES", 4, "three-tier stepped ziggurat"), ("ROOF_CLOSURE", 1, "flat summit shrine")]),
        ("ancient stepped pyramid temple with an entrance chamber opening", "OPEN_CATALOG", [("MIN_HEIGHT_COURSES", 5, "stepped pyramid temple"), ("OPENING_PASSABILITY", 1, "entrance chamber opening")]),
        ("square four-corner-tower fortress enclosing an open courtyard with front gate", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 4, "four-corner-tower"), ("OPENING_PASSABILITY", 1, "front gate")]),
        ("desert caravanserai fort with four corner turrets and main archway", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 4, "four corner turrets"), ("OPENING_PASSABILITY", 1, "main archway")]),
        ("classical colonnade pavilion with four corner pillars supporting a pitched pediment roof", "OPEN_CATALOG", [("ROOF_CLOSURE", 1, "pitched pediment roof"), ("OPENING_PASSABILITY", 1, "colonnade pavilion")]),
        ("japanese pagoda tower with tiered eaves and capped spire", "OPEN_CATALOG", [("MIN_HEIGHT_COURSES", 6, "pagoda tower"), ("ROOF_CLOSURE", 1, "capped spire")]),
        ("walled medieval courtyard with crenellated ramparts and arched gate", "FINITE_10698", [("OPENING_PASSABILITY", 1, "arched gate")]),
        ("stepped stone memorial plinth with a single central spire column", "FINITE_10698", [("TOWER_PROMINENCE_COUNT", 1, "single central spire column")]),
        ("monastery cloister courtyard with a single bell tower and arched entry", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 1, "single bell tower"), ("OPENING_PASSABILITY", 1, "arched entry")]),
        ("harbor customs house with twin gables, two corner turrets, and central arch", "OPEN_CATALOG", [("TOWER_PROMINENCE_COUNT", 2, "two corner turrets"), ("OPENING_PASSABILITY", 1, "central arch"), ("ROOF_CLOSURE", 1, "twin gables")]),
    ]

    assert len(specs) == 50
    for i, (prompt, inv_mode, preds) in enumerate(specs, start=1):
        pred_objs = []
        for j, (pkind, exp_val, span) in enumerate(preds, start=1):
            pred_objs.append(
                {
                    "predicate_id": f"M2_{i:02d}_P{j}",
                    "kind": pkind,
                    "is_hard": True,
                    "prompt_span": span,
                    "expected_int": exp_val,
                }
            )
        prompts.append(
            {
                "item_id": f"MARC2_{i:02d}",
                "prompt": prompt,
                "inventory_regime": inv_mode,
                "preset_id": "10698-1" if inv_mode == "FINITE_10698" else None,
                "expert_predicates": pred_objs,
            }
        )

    # Also freeze 3 negative / deferred motion prompts to verify honest UNSUPPORTED_CAPABILITY gating
    negative_motion_prompts = [
        {
            "item_id": "MARC2_NEG_01",
            "prompt": "castle gatehouse with a working raising and lowering drawbridge mechanism",
            "expected_terminal_status": "UNSUPPORTED_CAPABILITY",
        },
        {
            "item_id": "MARC2_NEG_02",
            "prompt": "windmill with functional spinning rotor blades that turn freely",
            "expected_terminal_status": "UNSUPPORTED_CAPABILITY",
        },
        {
            "item_id": "MARC2_NEG_03",
            "prompt": "crane tower with a working winch mechanism lifting loads through 90 degrees",
            "expected_terminal_status": "UNSUPPORTED_CAPABILITY",
        },
    ]

    return {
        "suite_id": "MARC-2-HeldOut-50-Architectural-Prompts-v2",
        "count": len(prompts),
        "items": prompts,
        "negative_motion_controls": negative_motion_prompts,
    }


def build_marc4_30_reference_subjects() -> Dict[str, Any]:
    """
    30 stratified single-subject benchmark specs with exact procedural 3D ground-truth parameters,
    unlit diffuse sRGB palette, directional sun lighting vector (creating cast shadows in the input
    photograph!), calibrated camera pose, and inventory assignment (25 Set 10698-1 + 5 monochrome controls).
    """
    strata = [
        ("BLOCKY_CABIN", "sloped_cabin", [210, 55, 45], [240, 240, 240]),
        ("STEPPED_SHRINE", "stepped_shrine", [215, 186, 140], [180, 50, 40]),
        ("CYLINDER_LIGHTHOUSE", "lighthouse_column", [240, 240, 240], [190, 30, 30]),
        ("ARCH_MONUMENT", "triumphal_arch", [160, 165, 169], [215, 186, 140]),
        ("CREATURE_TOTEM", "quadruped_figurine", [250, 200, 10], [40, 90, 180]),
        ("PAGODA_LANTERN", "tiered_lantern", [95, 49, 9], [88, 171, 65]),
    ]
    items: List[Dict[str, Any]] = []
    idx = 0
    for s_idx, (stratum, shape_family, primary_rgb, accent_rgb) in enumerate(strata):
        for v in range(5):
            idx += 1
            is_mono_ctrl = v == 4  # Every 5th item is an explicit monochrome ceiling control
            items.append(
                {
                    "item_id": f"MARC4_{idx:02d}",
                    "stratum": stratum,
                    "shape_family": shape_family,
                    "scale_variant": v,
                    "primary_albedo_srgb": primary_rgb,
                    "accent_albedo_srgb": accent_rgb,
                    "sun_light_dir": [0.65, 0.45, 0.61] if (v % 2 == 0) else [-0.70, 0.40, 0.59],
                    "ambient_intensity": 0.28,
                    "camera_azimuth_deg": 25.0 + 12.0 * v,
                    "camera_elevation_deg": 20.0 + 3.0 * (v % 3),
                    "inventory_preset": "adversarial-monochrome" if is_mono_ctrl else "10698-1",
                    "is_monochrome_ceiling_control": is_mono_ctrl,
                }
            )
    assert len(items) == 30
    return {
        "suite_id": "MARC-4-Controlled-30-Single-Subject-Suite-v2",
        "count": 30,
        "feasible_multicolor_count": 25,
        "monochrome_control_count": 5,
        "items": items,
    }


def main() -> None:
    FIX_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "marc1_adversarial_mutations.json": build_marc1_mutations(),
        "marc2_heldout_50_prompts.json": build_marc2_50_heldout_prompts(),
        "marc4_30_reference_subjects.json": build_marc4_30_reference_subjects(),
    }
    manifest: Dict[str, str] = {}
    for fname, payload in files.items():
        p = FIX_DIR / fname
        txt = json.dumps(payload, indent=2, sort_keys=True)
        p.write_text(txt, encoding="utf-8")
        manifest[fname] = hashlib.sha256(txt.encode("utf-8")).hexdigest()
    m4c_dir = FIX_DIR / "marc4c_real_photos"
    if m4c_dir.is_dir():
        for asset in sorted(m4c_dir.iterdir()):
            if asset.is_file() and not asset.name.startswith("."):
                rel = f"marc4c_real_photos/{asset.name}"
                manifest[rel] = hashlib.sha256(asset.read_bytes()).hexdigest()
    (FIX_DIR / "frozen_fixtures_sha256.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    print("Frozen MARC fixtures:", manifest)


if __name__ == "__main__":
    main()
