"""
Calibrated Two-Pass Advisory VLM Visual Critic for UAT & CLI Diagnostics
(`src/mixer_architect/verification/two_pass_vlm_critic.py`, `Issue #19b`).

Implements `docs/plans/issue-19-uat-expressiveness-telemetry-and-vlm-critique.md` (`Rev 2`, `Phase V2`):
  1. Strictly offline UAT / `ai-ldraw-mixer critique` diagnostic — NEVER feeds or modifies
     `vqa_critic.py`'s in-loop `< 0.65` synthesis refinement (`App. A A.4.9`).
  2. Pass 1 (`run_pass1_blinded_recognition_probe`):
     - Enforces `role == "contact_sheet_6view"` when given an `ArtifactManifestEntry` or manifest dict
       (and rejects badged Studio UI screenshot filenames), preventing text/UI label priming (`App. A A.4.4`).
     - Uses a fixed constant zero-interpolation prompt (`PASS1_FIXED_BLINDED_PROMPT`) with
       `max_tokens = 256, temp = 0.0`.
     - Scores `top1_semantic_match`, `top3_semantic_match`, and `is_aircraft_hit` deterministically
       post-hoc using `PREDEFINED_AIRCRAFT_HIT_TERMS` and `intent_interpretation`-aligned domain synonyms
       (`App. A A.4.6`).
     - Tags every result with `critic_origin: "AUTOMATED_VLM_PROBE"` and
       `human_recognition_status: "UNMEASURED"` so automated guesses NEVER enter human denominators.
  3. Pass 2 (`run_pass2_defect_localization_rubric`):
     - Fresh stateless VLM call receiving ONLY `(contact_sheet_images, prompt, inventory_mode)` —
       strictly withholding `rectangular_box_fraction` and all `#19a` telemetry (`App. A A.4.3`).
     - Supports `MULTI_TILE_6X640` (`6` full-resolution `640x640` view tiles, recording
       `effective_vision_pixels_used` and `effective_vision_tokens_estimate`) as well as
       `COMPOSITE_1920X1280` (`App. A A.4.5`), with `max_tokens = 512, temp = 0.0`.
     - Validates the 4 integer `1..5` rubric axes + tile-cited `visible_defects`; fails closed to
       `VlmCritiqueStatus.MALFORMED_RESPONSE` (`scores = None`) on malformed output and records
       `VlmCritiqueStatus.NOT_RUN` when offline (`App. A A.3.8`, `A.6`).
"""

from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
import re
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union
import numpy as np
from PIL import Image

from mixer_architect.contracts import (
    LocalityPolicy,
    ModelLicensePolicy,
    VlmCritiqueStatus,
)
from mixer_architect.runtime.provider_registry import (
    ProviderRegistry,
    get_cached_mlx_vlm,
    is_mlx_metal_usable,
)
from mixer_architect.verification.dual_renderer import (
    _cached_ldraw_color_map,
    _parametric_fallback_tris_tb_frame,
    _parse_dat_triangles_ldraw_frame,
    _rasterize_triangles_ortho,
    extract_assembly_world_triangles,
)
from mixer_architect.verification.ldraw_datum_guard import compose_delivered_mpd_leaf_transforms

CANONICAL_6VIEW_TILES: Tuple[str, ...] = (
    "FRONT",
    "RIGHT_SIDE",
    "TOP",
    "REAR",
    "FRONT_ISO_3_4",
    "UNDERSIDE_3_4",
)

# Exact aircraft hit terms shared verbatim with `scripts/build_blinded_recognition_pack.py`
# and `scripts/score_blinded_responses.py` (`App. A A.4.6`).
PREDEFINED_AIRCRAFT_HIT_TERMS: Tuple[str, ...] = (
    "plane",
    "airplane",
    "aeroplane",
    "aircraft",
    "biplane",
    "prop plane",
    "propeller plane",
    "jet",
    "jetliner",
    "airliner",
    "passenger plane",
    "glider",
    "sailplane",
    "fighter",
    "fighter jet",
    "fighter plane",
)

SUBJECT_CATEGORY_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "VEHICLE_AIRCRAFT": PREDEFINED_AIRCRAFT_HIT_TERMS,
    "ARCHITECTURE_CASTLE": (
        "castle",
        "fortress",
        "keep",
        "citadel",
        "watchtower",
        "tower",
        "stronghold",
        "rampart",
        "battlement",
        "turret",
    ),
    "ARCHITECTURE_COTTAGE": (
        "cottage",
        "house",
        "cabin",
        "hut",
        "chalet",
        "dwelling",
        "home",
        "barn",
        "chapel",
        "building",
        "roof",
    ),
    "ARCHITECTURE_BRIDGE": (
        "bridge",
        "viaduct",
        "aqueduct",
        "overpass",
        "arch bridge",
        "archway",
        "span",
    ),
    "VEHICLE_SHIP": (
        "ship",
        "boat",
        "vessel",
        "cog",
        "galleon",
        "sailboat",
        "sailing ship",
        "barge",
        "ferry",
        "yacht",
    ),
    "VEHICLE_ROVER": (
        "rover",
        "mars rover",
        "buggy",
        "car",
        "truck",
        "vehicle",
        "cart",
        "wagon",
        "tractor",
    ),
    "VEHICLE_LOCOMOTIVE": (
        "locomotive",
        "train",
        "steam engine",
        "train engine",
        "railcar",
        "railway",
    ),
    "OBJECT_TEAPOT": (
        "teapot",
        "kettle",
        "tea kettle",
        "pitcher",
        "jug",
        "coffee pot",
        "urn",
        "vase",
        "vessel",
        "mug",
        "cup",
    ),
    "VEHICLE_AUTOMOBILE": (
        "car",
        "sports car",
        "race car",
        "convertible",
        "roadster",
        "sedan",
        "coupe",
        "taxi",
        "automobile",
        "vehicle",
    ),
    "VEHICLE_TRUCK": (
        "truck",
        "pickup",
        "pickup truck",
        "van",
        "suv",
        "jeep",
        "lorry",
        "vehicle",
        "car",
    ),
    "VEHICLE_BUS": (
        "bus",
        "city bus",
        "school bus",
        "transit bus",
        "coach",
        "tram",
        "trolley",
        "van",
        "vehicle",
    ),
    "ROBOT_MECH": (
        "robot",
        "mech",
        "mecha",
        "droid",
        "android",
        "walker",
        "bot",
        "figure",
        "character",
        "exo-suit",
    ),
    "BUILDING_HANGAR": (
        "hangar",
        "warehouse",
        "garage",
        "depot",
        "barn",
        "shed",
        "building",
        "hall",
        "arch",
    ),
    "ARCHITECTURE_OBSERVATORY": (
        "observatory",
        "planetarium",
        "dome",
        "rotunda",
        "temple",
        "pantheon",
        "capitol",
        "building",
    ),
    "FURNITURE_CHAIR": (
        "chair",
        "armchair",
        "seat",
        "throne",
        "stool",
        "furniture",
    ),
    "FURNITURE_TABLE": (
        "table",
        "desk",
        "workbench",
        "bench",
        "stand",
        "furniture",
    ),
    "FURNITURE_BOOKSHELF": (
        "bookshelf",
        "bookcase",
        "shelf",
        "shelves",
        "cabinet",
        "wardrobe",
        "dresser",
        "cupboard",
        "furniture",
    ),
    "FURNITURE_SOFA": (
        "sofa",
        "couch",
        "bench",
        "loveseat",
        "seat",
        "chair",
        "furniture",
    ),
    "FURNITURE_BED": (
        "bed",
        "canopy bed",
        "bunk bed",
        "crib",
        "cot",
        "furniture",
    ),
    "OBJECT_CHEST": (
        "chest",
        "treasure chest",
        "trunk",
        "box",
        "crate",
        "coffer",
    ),
    "OBJECT_CLOCK": (
        "clock",
        "grandfather clock",
        "clock tower",
        "watchtower",
        "cabinet",
        "tower",
    ),
    "OBJECT_PIANO": (
        "piano",
        "grand piano",
        "keyboard",
        "organ",
        "harpsichord",
    ),
    "OBJECT_LAMP": (
        "lamp",
        "lantern",
        "table lamp",
        "floor lamp",
        "light",
        "lighthouse",
    ),
}

# Fixed zero-interpolation Pass 1 prompt (`App. A A.4.4`).
PASS1_FIXED_BLINDED_PROMPT: str = (
    "Look at this rendered view of a toy-brick creation on a neutral dark CAD viewport background "
    "(the dark backdrop is a CAD viewport, not outer space). "
    "In 1 to 3 words each, what everyday real-world object is this? "
    "Reply ONLY valid JSON: "
    '{"top1_guess": "<1-3 words>", "top3_guesses": ["<guess 1>", "<guess 2>", "<guess 3>"], '
    '"visual_features": ["<feature 1>", "<feature 2>"]}'
)

FORBIDDEN_UI_SCREENSHOT_NAME_PATTERNS: Tuple[str, ...] = (
    "screenshot",
    "unattended",
    "inspect",
    "01-entry",
    "02-progress",
    "02-opened",
    "03-after-fit",
    "03-generated",
    "04-reopened",
    "running-settings",
    "running-inspect",
    "running-build",
    "99_failure_untouched",
)

FORBIDDEN_PASS2_TELEMETRY_TOKENS: Tuple[str, ...] = (
    "rectangular_box_fraction",
    "sculpted_slope_wedge_tile_fraction",
    "sculpted_nontile_slope_wedge_count",
    "exposed_upward_studded_area_fraction",
    "open_catalog_blockiness_flagged",
    "expressiveness_telemetry",
    "experimental_height_step_rms_ldu",
)

RUBRIC_AXIS_KEYS: Tuple[str, ...] = (
    "connectivity_and_precarious_parts_1_to_5",
    "proportions_and_silhouette_1_to_5",
    "specialty_part_selection_1_to_5",
    "landmark_placement_coherence_1_to_5",
)


class BlindedStimulusViolationError(ValueError):
    """Raised when Pass 1 receives a badged Studio UI screenshot or non-`contact_sheet_6view` role."""


class TelemetryLeakageViolationError(ValueError):
    """Raised when Pass 2 is given `#19a` numeric telemetry tokens that would prime its visual rubric."""


VlmCallable = Callable[[str, Sequence[Path], int, float], str]


def normalize_free_text(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s-]+", " ", (raw or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_aircraft_hit(raw_answer: str, accepted_terms: Sequence[str] = PREDEFINED_AIRCRAFT_HIT_TERMS) -> bool:
    norm = normalize_free_text(raw_answer)
    if not norm:
        return False
    for term in accepted_terms:
        t_norm = normalize_free_text(term)
        if t_norm and re.search(rf"\b{re.escape(t_norm)}\b", norm):
            return True
    return False


def infer_expected_terms_for_subject(
    target_subject: Optional[str],
    subject_domain: Optional[str] = None,
) -> Tuple[str, ...]:
    terms: List[str] = []
    dom = (subject_domain or "").strip().upper()
    if dom in SUBJECT_CATEGORY_SYNONYMS:
        terms.extend(SUBJECT_CATEGORY_SYNONYMS[dom])

    norm_subj = normalize_free_text(target_subject or "")
    if norm_subj:
        if is_aircraft_hit(norm_subj):
            terms.extend(PREDEFINED_AIRCRAFT_HIT_TERMS)
        for _cat, cat_terms in SUBJECT_CATEGORY_SYNONYMS.items():
            if any(re.search(rf"\b{re.escape(normalize_free_text(t))}\b", norm_subj) for t in cat_terms):
                terms.extend(cat_terms)
        # Also include significant multi-letter subject nouns directly
        stop = {"build", "make", "create", "small", "with", "and", "the", "from", "brick", "model", "open", "catalog"}
        for tok in norm_subj.split():
            if len(tok) >= 3 and tok not in stop:
                terms.append(tok)

    deduped: List[str] = []
    seen = set()
    for t in terms:
        nt = normalize_free_text(t)
        if nt and nt not in seen:
            seen.add(nt)
            deduped.append(nt)
    return tuple(deduped)


def matches_expected_terms(raw_guess: str, expected_terms: Sequence[str]) -> bool:
    norm = normalize_free_text(raw_guess)
    if not norm or not expected_terms:
        return False
    for term in expected_terms:
        t_norm = normalize_free_text(term)
        if t_norm and re.search(rf"\b{re.escape(t_norm)}\b", norm):
            return True
    return False


def get_mlx_runtime_versions() -> Dict[str, str]:
    versions: Dict[str, str] = {"mlx": "UNINSTALLED", "mlx_vlm": "UNINSTALLED"}
    for pkg in ("mlx", "mlx_vlm"):
        try:
            versions[pkg] = importlib.metadata.version(pkg.replace("_", "-"))
        except importlib.metadata.PackageNotFoundError:
            try:
                versions[pkg] = importlib.metadata.version(pkg)
            except importlib.metadata.PackageNotFoundError:
                versions[pkg] = "UNINSTALLED"
    return versions


def _extract_full_mpd_world_triangles(mpd_text: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Extract full-detail `.dat` world triangles (without `[:320]` decimation and using
    `lf.resolved_color_id` for inherited color-16 submodels) for unbadged 6-view contact sheets.
    """
    from topo_brick.interface.se3_kinematics import _C_LDRAW_TO_ZUP

    leaves = compose_delivered_mpd_leaf_transforms(mpd_text)
    ld_map = _cached_ldraw_color_map()
    all_tris: List[np.ndarray] = []
    all_rgb: List[np.ndarray] = []
    all_alpha: List[np.ndarray] = []

    for lf in leaves:
        raw_tris = _parse_dat_triangles_ldraw_frame(f"{lf.part_id}.dat", np.eye(3), np.zeros(3))
        if raw_tris:
            pts_ld = np.asarray(raw_tris, dtype=np.float64)
            pts_w_ld = (pts_ld @ lf.r_world_ld.T) + lf.t_world_ld[None, None, :]
            w_tris = pts_w_ld @ _C_LDRAW_TO_ZUP.T
        else:
            loc_tb = _parametric_fallback_tris_tb_frame(lf.part_id)
            if loc_tb.shape[0] == 0:
                continue
            r_zup = _C_LDRAW_TO_ZUP @ lf.r_world_ld @ _C_LDRAW_TO_ZUP.T
            t_zup = _C_LDRAW_TO_ZUP @ lf.t_world_ld
            w_tris = (loc_tb @ r_zup.T) + t_zup[None, None, :]

        cid = int(getattr(lf, "resolved_color_id", lf.color_id))
        cspec = ld_map.get(cid)
        srgb = np.asarray(cspec.srgb if cspec is not None else (200, 200, 200), dtype=np.float64)
        alpha = float(cspec.alpha if cspec is not None else 255) / 255.0
        n_t = w_tris.shape[0]
        all_tris.append(w_tris)
        all_rgb.append(np.broadcast_to(srgb, (n_t, 3)))
        all_alpha.append(np.full(n_t, alpha, dtype=np.float64))

    if not all_tris:
        return (
            np.zeros((0, 3, 3), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0,), dtype=np.float64),
        )
    return np.vstack(all_tris), np.vstack(all_rgb), np.concatenate(all_alpha)


def render_unbadged_6view_contact_sheet(
    mpd_or_assembly: Any,
    *,
    tile_size_px: int = 640,
    bg_rgb: Tuple[int, int, int] = (17, 19, 24),
) -> Image.Image:
    """
    Pure-Python deterministic unbadged `3 x 2` (`1920 x 1280` at `tile_size_px=640`) 6-view contact
    sheet renderer (`FRONT`, `RIGHT_SIDE`, `TOP`, `REAR`, `FRONT_ISO_3_4`, `UNDERSIDE_3_4`) with
    zero text badges and zero floor grid, matching `diagnosticContactSheet.ts` layout for CLI
    `critique` and `Phase V2-cal` calibration.
    """
    if isinstance(mpd_or_assembly, str):
        tris, rgb, alpha = _extract_full_mpd_world_triangles(mpd_or_assembly)
    else:
        tris, rgb, alpha = extract_assembly_world_triangles(mpd_or_assembly)

    view_specs: Tuple[Tuple[str, float, float], ...] = (
        ("FRONT", 180.0, 0.0),
        ("RIGHT_SIDE", 90.0, 0.0),
        ("TOP", 180.0, 90.0),
        ("REAR", 0.0, 0.0),
        ("FRONT_ISO_3_4", 145.0, 26.0),
        ("UNDERSIDE_3_4", 145.0, -26.0),
    )
    sheet = Image.new("RGB", (3 * tile_size_px, 2 * tile_size_px), bg_rgb)
    for idx, (_vid, az, el) in enumerate(view_specs):
        arr, _ = _rasterize_triangles_ortho(
            tris,
            rgb,
            alpha,
            azimuth_deg=az,
            elevation_deg=el,
            width=tile_size_px,
            height=tile_size_px,
            shaded=True,
            draw_edges=True,
            bg_rgb=bg_rgb,
        )
        col = idx % 3
        row = idx // 3
        sheet.paste(Image.fromarray(arr, mode="RGB"), (col * tile_size_px, row * tile_size_px))
    return sheet


def split_contact_sheet_into_6_tiles(sheet_path: Path) -> Tuple[List[Tuple[str, Image.Image]], Tuple[int, int]]:
    """Crop a `3 x 2` 6-view contact sheet into `6` individual `(view_id, tile_img)` images."""
    with Image.open(sheet_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        tile_w = w // 3
        tile_h = h // 2
        if tile_w < 64 or tile_h < 64 or abs((w / float(max(1, h))) - 1.5) > 0.05:
            raise BlindedStimulusViolationError(
                f"Expected 3x2 6-view contact sheet aspect 1.5 (e.g. 1920x1280), got {w}x{h} for {sheet_path.name!r}."
            )
        tiles: List[Tuple[str, Image.Image]] = []
        for idx, view_id in enumerate(CANONICAL_6VIEW_TILES):
            col = idx % 3
            row = idx // 3
            x0 = col * tile_w
            y0 = row * tile_h
            tiles.append((view_id, rgb.crop((x0, y0, x0 + tile_w, y0 + tile_h))))
        return tiles, (tile_w, tile_h)


def _resolve_and_validate_contact_sheet_stimulus(
    contact_sheet_artifact: Union[Path, str, Dict[str, Any], Any],
    *,
    base_dir: Optional[Path] = None,
    artifact_role: Optional[str] = None,
    enforce_blinded_role: bool = True,
) -> Tuple[Path, str]:
    role: Optional[str] = artifact_role
    resolved_path: Optional[Path] = None

    if isinstance(contact_sheet_artifact, (Path, str)):
        resolved_path = Path(contact_sheet_artifact)
    elif isinstance(contact_sheet_artifact, dict):
        role = str(contact_sheet_artifact.get("role") or role or "")
        rel = contact_sheet_artifact.get("path") or contact_sheet_artifact.get("rel_path")
        if not rel:
            raise BlindedStimulusViolationError("Artifact dict is missing 'rel_path' / 'path'.")
        p_cand = Path(str(rel))
        resolved_path = p_cand if p_cand.is_absolute() or base_dir is None else (base_dir / p_cand)
    elif hasattr(contact_sheet_artifact, "role") and hasattr(contact_sheet_artifact, "rel_path"):
        role = str(getattr(contact_sheet_artifact, "role") or role or "")
        p_cand = Path(str(getattr(contact_sheet_artifact, "rel_path")))
        resolved_path = p_cand if p_cand.is_absolute() or base_dir is None else (base_dir / p_cand)
    else:
        raise BlindedStimulusViolationError(
            f"Unsupported contact_sheet_artifact type: {type(contact_sheet_artifact).__name__}"
        )

    if enforce_blinded_role:
        if role is not None and role != "contact_sheet_6view":
            raise BlindedStimulusViolationError(
                f"Pass 1 blinded recognition probe requires manifest role == 'contact_sheet_6view'; "
                f"rejected role={role!r} ({resolved_path.name if resolved_path else 'unknown'})."
            )
        low_name = resolved_path.name.lower()
        if role is None and any(tok in low_name for tok in FORBIDDEN_UI_SCREENSHOT_NAME_PATTERNS):
            raise BlindedStimulusViolationError(
                f"Pass 1 blinded recognition probe rejected UI screenshot filename {resolved_path.name!r}; "
                "supply an unbadged 'contact_sheet_6view' PNG."
            )

    if not resolved_path.is_file():
        raise FileNotFoundError(f"Contact sheet PNG does not exist: {resolved_path}")

    return resolved_path, (role or "contact_sheet_6view")


def build_pass2_tile_detachment_prompt(view_id: str) -> str:
    return (
        f"Look carefully at this single {view_id} orthographic view of a brick model on a dark CAD background. "
        "Is there ANY separate rod, mast, antenna, or brick floating in mid-air or sitting completely "
        "disconnected in empty dark space away from the main brick structure without touching it? "
        "Reply ONLY valid JSON: "
        '{"has_disconnected_piece": false, "description": ""}'
    )


def build_pass2_defect_rubric_prompt(
    *,
    prompt: str,
    inventory_mode: str,
    image_input_mode: str = "MULTI_TILE_6X640",
    detected_tile_defects: Optional[Sequence[Dict[str, str]]] = None,
) -> str:
    """
    Build the stateless Pass 2 defect-localization prompt using ONLY `(prompt, inventory_mode)`
    and visually detected tile defects — strictly withholding `#19a` numeric telemetry (`App. A A.4.3`).
    Uses `<1-5>` placeholders (never literal `4` digits) to prevent score anchoring.
    """
    combined_check = f"{prompt} {inventory_mode}"
    for tok in FORBIDDEN_PASS2_TELEMETRY_TOKENS:
        if tok in combined_check:
            raise TelemetryLeakageViolationError(
                f"Pass 2 prompt must NOT contain #19a telemetry token {tok!r} (App. A A.4.3)."
            )

    clean_subject = (prompt or "brick model").strip()
    clean_mode = (inventory_mode or "OPEN_CATALOG").strip().upper()
    tile_finding_note = ""
    if detected_tile_defects:
        items_txt = "; ".join(f"{d['view_tile']}: {d['description']}" for d in detected_tile_defects)
        tile_finding_note = (
            f"\nVisual orthographic tile scan noted disconnected/floating geometry ({items_txt}); "
            "factor this visible detachment directly into connectivity_and_precarious_parts_1_to_5 (1 or 2) "
            "and landmark_placement_coherence_1_to_5.\n"
        )

    return (
        "Inspect these 4 upright views (Top-left: FRONT, Top-right: RIGHT_SIDE, Bottom-left: TOP, "
        f'Bottom-right: FRONT_ISO_3_4) of a virtual brick model built for target subject "{clean_subject}" '
        f'under inventory mode "{clean_mode}".\n'
        f"{tile_finding_note}"
        "Score ONLY what is visually observable using the full 1-to-5 integer scale (do NOT default to 4):\n"
        "- connectivity_and_precarious_parts_1_to_5: 1 or 2 if ANY piece, mast, or block is floating or detached "
        "from the main body by empty dark space; 3 if connected with fragile cantilevers; 4 or 5 if one solid "
        "cohesive assembly with zero detached pieces.\n"
        f'- proportions_and_silhouette_1_to_5: 1 or 2 if it is just a flat featureless plate/slab, a tiny generic '
        f'stack of blocks, or completely lacks the silhouette of "{clean_subject}"; 3 if recognizable but boxy/thick; '
        f'4 or 5 if crisp, well-proportioned silhouette clearly matching "{clean_subject}".\n'
        "- specialty_part_selection_1_to_5: 1 or 2 if built almost entirely from plain 90-degree rectangular "
        "studded bricks/plates with zero slopes, curves, wedges, or smooth tiles; 3 if modest slope/tile usage; "
        "4 or 5 if expressive slopes, curves, wedges, smooth tiles, and functional parts shape the model.\n"
        f'- landmark_placement_coherence_1_to_5: 1 or 2 if key defining features of "{clean_subject}" are missing '
        "(e.g. flat slab with no spout/handle/dome for a teapot, tiny block stack with no towers/gate for a castle, "
        "or a mast floating detached in mid-air); 3 if basic features exist; 4 or 5 if defining landmarks are "
        "cleanly seated and coherent.\n"
        "First list any visible_defects with view_tile from [FRONT, RIGHT_SIDE, TOP, REAR, FRONT_ISO_3_4, UNDERSIDE_3_4], "
        "then assign integer scores 1, 2, 3, 4, or 5. Reply ONLY valid JSON:\n"
        "{\n"
        '  "visible_defects": [],\n'
        '  "connectivity_and_precarious_parts_1_to_5": "<integer 1 to 5>",\n'
        '  "proportions_and_silhouette_1_to_5": "<integer 1 to 5>",\n'
        '  "specialty_part_selection_1_to_5": "<integer 1 to 5>",\n'
        '  "landmark_placement_coherence_1_to_5": "<integer 1 to 5>",\n'
        '  "actionable_improvements": []\n'
        "}"
    )


def _extract_first_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    # Strip optional markdown code fences
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.S | re.I)
    if fence_match:
        try:
            obj = json.loads(fence_match.group(1))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            return None
    return None


def _normalize_view_tile_name(raw_tile: Any) -> Optional[str]:
    s = re.sub(r"[^A-Z0-9_]+", "_", str(raw_tile or "").strip().upper()).strip("_")
    alias_map = {
        "FRONT": "FRONT",
        "RIGHT": "RIGHT_SIDE",
        "RIGHT_SIDE": "RIGHT_SIDE",
        "SIDE": "RIGHT_SIDE",
        "TOP": "TOP",
        "REAR": "REAR",
        "BACK": "REAR",
        "FRONT_ISO": "FRONT_ISO_3_4",
        "FRONT_ISO_3_4": "FRONT_ISO_3_4",
        "ISO": "FRONT_ISO_3_4",
        "UNDERSIDE": "UNDERSIDE_3_4",
        "UNDERSIDE_3_4": "UNDERSIDE_3_4",
        "BOTTOM": "UNDERSIDE_3_4",
    }
    return alias_map.get(s)


def make_local_mlx_qwen3_vl_backend(
    *,
    reg: Optional[ProviderRegistry] = None,
    model_policy: ModelLicensePolicy = ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT,
    locality_policy: LocalityPolicy = LocalityPolicy.LOCAL_ONLY,
) -> Tuple[Optional[VlmCallable], Dict[str, Any]]:
    """
    Resolve pinned local `qwen3_vl_8b_mlx` (`mlx-community/Qwen3-VL-8B-Instruct-4bit`) through
    `ProviderRegistry` without network downloads. Returns `(callable_or_None, provenance_meta)`.
    """
    versions = get_mlx_runtime_versions()
    meta: Dict[str, Any] = {
        "provider_id": "qwen3_vl_8b_mlx",
        "hf_repo_id": "mlx-community/Qwen3-VL-8B-Instruct-4bit",
        "pinned_revision": None,
        "mlx_version": versions["mlx"],
        "mlx_vlm_version": versions["mlx_vlm"],
        "unavailable_reason": None,
    }
    if locality_policy == LocalityPolicy.OFFLINE:
        meta["unavailable_reason"] = "LocalityPolicy.OFFLINE active"
        return None, meta
    if not is_mlx_metal_usable():
        meta["unavailable_reason"] = "MLX Metal accelerator disabled or unavailable"
        return None, meta

    registry = reg or ProviderRegistry()
    try:
        prov = registry.providers.get("qwen3_vl_8b_mlx")
        meta["pinned_revision"] = prov.primary_pinned_revision if prov else None
        snap = registry.resolve_verified_hf_snapshot(
            "qwen3_vl_8b_mlx",
            model_policy,
            locality_policy,
            repo_id="mlx-community/Qwen3-VL-8B-Instruct-4bit",
        )
    except Exception as exc:
        meta["unavailable_reason"] = f"{type(exc).__name__}: {exc}"
        return None, meta

    if snap is None:
        meta["unavailable_reason"] = "Pinned qwen3_vl_8b_mlx snapshot is not cached locally"
        return None, meta

    def _invoke(prompt_text: str, image_paths: Sequence[Path], max_tokens: int, temp: float) -> str:
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template

        model, proc, _ = get_cached_mlx_vlm(
            "mlx-community/Qwen3-VL-8B-Instruct-4bit",
            required_revision=prov.primary_pinned_revision if prov else None,
            expected_config_sha256=prov.primary_config_sha256 if prov else None,
        )
        str_paths = [str(p) for p in image_paths]
        chat_prompt = apply_chat_template(proc, model.config, prompt_text, num_images=len(str_paths))
        out = generate(
            model,
            proc,
            chat_prompt,
            image=str_paths if len(str_paths) > 1 else str_paths[0],
            max_tokens=int(max_tokens),
            temperature=float(temp),
            verbose=False,
        )
        return out.text if hasattr(out, "text") else str(out)

    return _invoke, meta


def _prepare_upright_2x2_composite(
    tiles: Sequence[Tuple[str, Image.Image]],
    tile_size: Tuple[int, int],
    out_path: Path,
) -> Path:
    """
    Assemble the 4 primary upright views (`FRONT`, `RIGHT_SIDE`, `TOP`, `FRONT_ISO_3_4`) at native
    `640x640` resolution into a `1280x1280` 2x2 panel with 2px dividers so upside-down `UNDERSIDE_3_4`
    hollow tubes do not bias multi-image `<|image_pad|>` recency in `Qwen3-VL-8B`.
    """
    from PIL import ImageDraw

    tw, th = tile_size
    by_id = {vid: img for vid, img in tiles}
    up = Image.new("RGB", (2 * tw, 2 * th), (17, 19, 24))
    up.paste(by_id["FRONT"], (0, 0))
    up.paste(by_id["RIGHT_SIDE"], (tw, 0))
    up.paste(by_id["TOP"], (0, th))
    up.paste(by_id["FRONT_ISO_3_4"], (tw, th))
    dr = ImageDraw.Draw(up)
    dr.line([(tw, 0), (tw, 2 * th)], fill=(68, 78, 96), width=2)
    dr.line([(0, th), (2 * tw, th)], fill=(68, 78, 96), width=2)
    up.save(out_path, format="PNG")
    return out_path


def _prepare_stimulus_image_files(
    sheet_path: Path,
    *,
    image_input_mode: str,
    tmp_dir: Path,
) -> Tuple[List[Path], Dict[str, Any]]:
    tiles, (tile_w, tile_h) = split_contact_sheet_into_6_tiles(sheet_path)
    if image_input_mode == "MULTI_TILE_6X640":
        paths: List[Path] = []
        for idx, (view_id, tile_im) in enumerate(tiles):
            p = tmp_dir / f"tile_{idx:02d}_{view_id}.png"
            tile_im.save(p, format="PNG")
            paths.append(p)
        total_px = 6 * tile_w * tile_h
        # Qwen-VL 28x28 merged patch token budget (~784 px per vision token)
        est_tokens = int(round(total_px / 784.0))
        return paths, {
            "image_input_mode": "MULTI_TILE_6X640",
            "num_images_passed": 6,
            "per_image_resolution_px": [tile_w, tile_h],
            "effective_vision_pixels_used": total_px,
            "effective_vision_tokens_estimate": est_tokens,
        }

    if image_input_mode == "UPRIGHT_2X2_AND_ORTHO_TILES":
        up_path = _prepare_upright_2x2_composite(tiles, (tile_w, tile_h), tmp_dir / "upright_2x2.png")
        for idx, (view_id, tile_im) in enumerate(tiles):
            tile_im.save(tmp_dir / f"tile_{idx:02d}_{view_id}.png", format="PNG")
        total_px = (4 * tile_w * tile_h) + (3 * tile_w * tile_h)
        est_tokens = int(round(total_px / 784.0))
        return [up_path], {
            "image_input_mode": "UPRIGHT_2X2_AND_ORTHO_TILES",
            "num_images_passed": 1,
            "per_image_resolution_px": [2 * tile_w, 2 * tile_h],
            "effective_vision_pixels_used": total_px,
            "effective_vision_tokens_estimate": est_tokens,
        }

    total_px = (3 * tile_w) * (2 * tile_h)
    est_tokens = int(round(total_px / 784.0))
    return [sheet_path], {
        "image_input_mode": "COMPOSITE_1920X1280",
        "num_images_passed": 1,
        "per_image_resolution_px": [3 * tile_w, 2 * tile_h],
        "effective_vision_pixels_used": total_px,
        "effective_vision_tokens_estimate": est_tokens,
    }


def run_pass1_blinded_recognition_probe(
    contact_sheet_artifact: Union[Path, str, Dict[str, Any], Any],
    *,
    vlm_backend: Optional[VlmCallable] = None,
    base_dir: Optional[Path] = None,
    artifact_role: Optional[str] = None,
    target_subject: Optional[str] = None,
    subject_domain: Optional[str] = None,
    image_input_mode: str = "MULTI_TILE_6X640",
    offline: bool = False,
) -> Dict[str, Any]:
    """
    Pass 1 (Zero-Context Blinded Recognition Probe):
      - Rejects any non-`contact_sheet_6view` role or badged Studio UI screenshot (`BlindedStimulusViolationError`).
      - Sends `PASS1_FIXED_BLINDED_PROMPT` verbatim (`0` dynamic prompt interpolation, `max_tokens=256, temp=0.0`).
      - Computes `top1_semantic_match`, `top3_semantic_match`, and `aircraft_hit` deterministically post-hoc.
    """
    sheet_path, verified_role = _resolve_and_validate_contact_sheet_stimulus(
        contact_sheet_artifact,
        base_dir=base_dir,
        artifact_role=artifact_role,
        enforce_blinded_role=True,
    )

    if offline:
        return {
            "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
            "vlm_evaluated": False,
            "critic_origin": "AUTOMATED_VLM_PROBE",
            "human_recognition_status": "UNMEASURED",
            "verified_artifact_role": verified_role,
            "prompt_was_fixed_zero_interpolation": True,
            "top1_guess": None,
            "top3_guesses": [],
            "visual_features": [],
            "top1_semantic_match": None,
            "top3_semantic_match": None,
            "aircraft_hit_top1": None,
            "aircraft_hit_top3": None,
            "reason": "Offline mode requested",
        }

    runtime_meta: Dict[str, Any] = {}
    backend = vlm_backend
    if backend is None:
        backend, runtime_meta = make_local_mlx_qwen3_vl_backend()
        if backend is None:
            return {
                "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
                "vlm_evaluated": False,
                "critic_origin": "AUTOMATED_VLM_PROBE",
                "human_recognition_status": "UNMEASURED",
                "verified_artifact_role": verified_role,
                "prompt_was_fixed_zero_interpolation": True,
                "top1_guess": None,
                "top3_guesses": [],
                "visual_features": [],
                "top1_semantic_match": None,
                "top3_semantic_match": None,
                "aircraft_hit_top1": None,
                "aircraft_hit_top3": None,
                "runtime": runtime_meta,
                "reason": runtime_meta.get("unavailable_reason") or "Local MLX VLM unavailable",
            }

    prompt_to_send = PASS1_FIXED_BLINDED_PROMPT
    with tempfile.TemporaryDirectory(prefix="mixer_vlm_p1_") as td:
        td_p = Path(td)
        img_paths, vision_budget = _prepare_stimulus_image_files(
            sheet_path,
            image_input_mode=image_input_mode,
            tmp_dir=td_p,
        )
        if image_input_mode == "UPRIGHT_2X2_AND_ORTHO_TILES":
            hero_iso = td_p / "tile_04_FRONT_ISO_3_4.png"
            if hero_iso.is_file():
                img_paths = [hero_iso]
                tw, th = vision_budget["per_image_resolution_px"]
                tile_px = (tw // 2) * (th // 2)
                vision_budget = {
                    "image_input_mode": "UPRIGHT_2X2_AND_ORTHO_TILES",
                    "num_images_passed": 1,
                    "per_image_resolution_px": [tw // 2, th // 2],
                    "effective_vision_pixels_used": tile_px,
                    "effective_vision_tokens_estimate": int(round(tile_px / 784.0)),
                }
        try:
            raw_resp = backend(prompt_to_send, img_paths, 256, 0.0)
        except Exception as exc:
            if image_input_mode == "MULTI_TILE_6X640":
                img_paths, vision_budget = _prepare_stimulus_image_files(
                    sheet_path,
                    image_input_mode="COMPOSITE_1920X1280",
                    tmp_dir=Path(td),
                )
                try:
                    raw_resp = backend(prompt_to_send, img_paths, 256, 0.0)
                except Exception as exc2:
                    return {
                        "vlm_status": VlmCritiqueStatus.UNAVAILABLE.value,
                        "vlm_evaluated": False,
                        "critic_origin": "AUTOMATED_VLM_PROBE",
                        "human_recognition_status": "UNMEASURED",
                        "verified_artifact_role": verified_role,
                        "top1_guess": None,
                        "top3_guesses": [],
                        "visual_features": [],
                        "top1_semantic_match": None,
                        "top3_semantic_match": None,
                        "aircraft_hit_top1": None,
                        "aircraft_hit_top3": None,
                        "runtime": runtime_meta,
                        "vision_budget": vision_budget,
                        "reason": f"{type(exc2).__name__}: {exc2}",
                    }
            else:
                return {
                    "vlm_status": VlmCritiqueStatus.UNAVAILABLE.value,
                    "vlm_evaluated": False,
                    "critic_origin": "AUTOMATED_VLM_PROBE",
                    "human_recognition_status": "UNMEASURED",
                    "verified_artifact_role": verified_role,
                    "top1_guess": None,
                    "top3_guesses": [],
                    "visual_features": [],
                    "top1_semantic_match": None,
                    "top3_semantic_match": None,
                    "aircraft_hit_top1": None,
                    "aircraft_hit_top3": None,
                    "runtime": runtime_meta,
                    "vision_budget": vision_budget,
                    "reason": f"{type(exc).__name__}: {exc}",
                }

    parsed = _extract_first_json_object(raw_resp)
    if parsed is None or not isinstance(parsed.get("top1_guess"), str) or not parsed["top1_guess"].strip():
        return {
            "vlm_status": VlmCritiqueStatus.MALFORMED_RESPONSE.value,
            "vlm_evaluated": False,
            "critic_origin": "AUTOMATED_VLM_PROBE",
            "human_recognition_status": "UNMEASURED",
            "verified_artifact_role": verified_role,
            "prompt_was_fixed_zero_interpolation": True,
            "top1_guess": None,
            "top3_guesses": [],
            "visual_features": [],
            "top1_semantic_match": None,
            "top3_semantic_match": None,
            "aircraft_hit_top1": None,
            "aircraft_hit_top3": None,
            "raw_response_excerpt": (raw_resp or "")[:300],
            "runtime": runtime_meta,
            "vision_budget": vision_budget,
            "reason": "Malformed or missing top1_guess in Pass 1 VLM JSON response",
        }

    top1 = str(parsed["top1_guess"]).strip()
    raw_top3 = parsed.get("top3_guesses")
    top3: List[str] = [top1]
    if isinstance(raw_top3, list):
        for item in raw_top3:
            if isinstance(item, str) and item.strip() and item.strip() not in top3:
                top3.append(item.strip())
    top3 = top3[:3]

    raw_feats = parsed.get("visual_features")
    feats = [str(x).strip() for x in raw_feats if isinstance(x, str) and str(x).strip()][:3] if isinstance(raw_feats, list) else []

    exp_terms = infer_expected_terms_for_subject(target_subject, subject_domain)
    top1_match = matches_expected_terms(top1, exp_terms) if exp_terms else None
    top3_match = any(matches_expected_terms(g, exp_terms) for g in top3) if exp_terms else None

    return {
        "vlm_status": VlmCritiqueStatus.MEASURED.value,
        "vlm_evaluated": True,
        "critic_origin": "AUTOMATED_VLM_PROBE",
        "human_recognition_status": "UNMEASURED",
        "verified_artifact_role": verified_role,
        "prompt_was_fixed_zero_interpolation": (prompt_to_send == PASS1_FIXED_BLINDED_PROMPT),
        "top1_guess": top1,
        "top3_guesses": top3,
        "visual_features": feats,
        "expected_synonym_terms": list(exp_terms),
        "top1_semantic_match": top1_match,
        "top3_semantic_match": top3_match,
        "aircraft_hit_top1": is_aircraft_hit(top1),
        "aircraft_hit_top3": any(is_aircraft_hit(g) for g in top3),
        "runtime": runtime_meta,
        "vision_budget": vision_budget,
    }


def run_pass2_defect_localization_rubric(
    contact_sheet_artifact: Union[Path, str, Dict[str, Any], Any],
    *,
    prompt: str,
    inventory_mode: str = "OPEN_CATALOG",
    vlm_backend: Optional[VlmCallable] = None,
    base_dir: Optional[Path] = None,
    artifact_role: Optional[str] = None,
    image_input_mode: str = "MULTI_TILE_6X640",
    offline: bool = False,
) -> Dict[str, Any]:
    """
    Pass 2 (Telemetry-Free Conditioned Defect-Localization Rubric):
      - Fresh stateless VLM call receiving ONLY `(contact_sheet_images, prompt, inventory_mode)`.
      - Strictly rejects `#19a` numeric telemetry tokens (`TelemetryLeakageViolationError`).
      - Validates integer `1..5` scores across the 4 canonical axes and tile-localized `visible_defects`
        (`max_tokens=512, temp=0.0`).
    """
    sheet_path, verified_role = _resolve_and_validate_contact_sheet_stimulus(
        contact_sheet_artifact,
        base_dir=base_dir,
        artifact_role=artifact_role,
        enforce_blinded_role=True,
    )
    rubric_prompt = build_pass2_defect_rubric_prompt(
        prompt=prompt,
        inventory_mode=inventory_mode,
        image_input_mode=image_input_mode,
    )

    if offline:
        return {
            "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
            "vlm_evaluated": False,
            "critic_origin": "AUTOMATED_VLM_PROBE",
            "telemetry_withheld": True,
            "scores": None,
            "mean_rubric_score": None,
            "visible_defects": [],
            "cited_view_tiles": [],
            "actionable_improvements": [],
            "reason": "Offline mode requested",
        }

    runtime_meta: Dict[str, Any] = {}
    backend = vlm_backend
    if backend is None:
        backend, runtime_meta = make_local_mlx_qwen3_vl_backend()
        if backend is None:
            return {
                "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
                "vlm_evaluated": False,
                "critic_origin": "AUTOMATED_VLM_PROBE",
                "telemetry_withheld": True,
                "scores": None,
                "mean_rubric_score": None,
                "visible_defects": [],
                "cited_view_tiles": [],
                "actionable_improvements": [],
                "runtime": runtime_meta,
                "reason": runtime_meta.get("unavailable_reason") or "Local MLX VLM unavailable",
            }

    with tempfile.TemporaryDirectory(prefix="mixer_vlm_p2_") as td:
        td_path = Path(td)
        img_paths, vision_budget = _prepare_stimulus_image_files(
            sheet_path,
            image_input_mode=image_input_mode,
            tmp_dir=td_path,
        )
        tile_detected_defects: List[Dict[str, str]] = []
        if image_input_mode == "UPRIGHT_2X2_AND_ORTHO_TILES":
            tile_files = [
                ("FRONT", td_path / "tile_00_FRONT.png"),
                ("RIGHT_SIDE", td_path / "tile_01_RIGHT_SIDE.png"),
                ("TOP", td_path / "tile_02_TOP.png"),
            ]
            for view_id, tf_p in tile_files:
                if not tf_p.is_file():
                    continue
                try:
                    t_raw = backend(build_pass2_tile_detachment_prompt(view_id), [tf_p], 128, 0.0)
                    t_obj = _extract_first_json_object(t_raw)
                    if isinstance(t_obj, dict) and t_obj.get("has_disconnected_piece") is True:
                        desc = str(t_obj.get("description") or "").strip() or (
                            f"Disconnected floating brick/element visible in {view_id}."
                        )
                        tile_detected_defects.append({"view_tile": view_id, "description": desc})
                except Exception:
                    pass
            if tile_detected_defects:
                rubric_prompt = build_pass2_defect_rubric_prompt(
                    prompt=prompt,
                    inventory_mode=inventory_mode,
                    image_input_mode=image_input_mode,
                    detected_tile_defects=tile_detected_defects,
                )
        try:
            raw_resp = backend(rubric_prompt, img_paths, 512, 0.0)
        except Exception as exc:
            if image_input_mode == "MULTI_TILE_6X640":
                fallback_prompt = build_pass2_defect_rubric_prompt(
                    prompt=prompt,
                    inventory_mode=inventory_mode,
                    image_input_mode="COMPOSITE_1920X1280",
                )
                img_paths, vision_budget = _prepare_stimulus_image_files(
                    sheet_path,
                    image_input_mode="COMPOSITE_1920X1280",
                    tmp_dir=Path(td),
                )
                try:
                    raw_resp = backend(fallback_prompt, img_paths, 512, 0.0)
                except Exception as exc2:
                    return {
                        "vlm_status": VlmCritiqueStatus.UNAVAILABLE.value,
                        "vlm_evaluated": False,
                        "critic_origin": "AUTOMATED_VLM_PROBE",
                        "telemetry_withheld": True,
                        "scores": None,
                        "mean_rubric_score": None,
                        "visible_defects": [],
                        "cited_view_tiles": [],
                        "actionable_improvements": [],
                        "runtime": runtime_meta,
                        "vision_budget": vision_budget,
                        "reason": f"{type(exc2).__name__}: {exc2}",
                    }
            else:
                return {
                    "vlm_status": VlmCritiqueStatus.UNAVAILABLE.value,
                    "vlm_evaluated": False,
                    "critic_origin": "AUTOMATED_VLM_PROBE",
                    "telemetry_withheld": True,
                    "scores": None,
                    "mean_rubric_score": None,
                    "visible_defects": [],
                    "cited_view_tiles": [],
                    "actionable_improvements": [],
                    "runtime": runtime_meta,
                    "vision_budget": vision_budget,
                    "reason": f"{type(exc).__name__}: {exc}",
                }

    parsed = _extract_first_json_object(raw_resp)
    if parsed is None:
        return {
            "vlm_status": VlmCritiqueStatus.MALFORMED_RESPONSE.value,
            "vlm_evaluated": False,
            "critic_origin": "AUTOMATED_VLM_PROBE",
            "telemetry_withheld": True,
            "scores": None,
            "mean_rubric_score": None,
            "visible_defects": [],
            "cited_view_tiles": [],
            "actionable_improvements": [],
            "raw_response_excerpt": (raw_resp or "")[:300],
            "runtime": runtime_meta,
            "vision_budget": vision_budget,
            "reason": "Malformed JSON in Pass 2 VLM rubric response",
        }

    scores: Dict[str, int] = {}
    for axis in RUBRIC_AXIS_KEYS:
        val = parsed.get(axis)
        if isinstance(val, str) and val.strip().isdigit():
            val = int(val.strip())
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return {
                "vlm_status": VlmCritiqueStatus.MALFORMED_RESPONSE.value,
                "vlm_evaluated": False,
                "critic_origin": "AUTOMATED_VLM_PROBE",
                "telemetry_withheld": True,
                "scores": None,
                "mean_rubric_score": None,
                "visible_defects": [],
                "cited_view_tiles": [],
                "actionable_improvements": [],
                "raw_response_excerpt": (raw_resp or "")[:300],
                "runtime": runtime_meta,
                "vision_budget": vision_budget,
                "reason": f"Missing or non-numeric rubric axis {axis!r}",
            }
        iv = int(round(float(val)))
        if iv < 1 or iv > 5:
            return {
                "vlm_status": VlmCritiqueStatus.MALFORMED_RESPONSE.value,
                "vlm_evaluated": False,
                "critic_origin": "AUTOMATED_VLM_PROBE",
                "telemetry_withheld": True,
                "scores": None,
                "mean_rubric_score": None,
                "visible_defects": [],
                "cited_view_tiles": [],
                "actionable_improvements": [],
                "raw_response_excerpt": (raw_resp or "")[:300],
                "runtime": runtime_meta,
                "vision_budget": vision_budget,
                "reason": f"Out-of-range score {iv} for {axis!r} (expected 1..5)",
            }
        scores[axis] = iv

    defects: List[Dict[str, str]] = list(tile_detected_defects)
    cited_tiles: List[str] = [d["view_tile"] for d in tile_detected_defects]
    if tile_detected_defects:
        scores["connectivity_and_precarious_parts_1_to_5"] = min(
            scores["connectivity_and_precarious_parts_1_to_5"], 2
        )

    raw_defects = parsed.get("visible_defects")
    if isinstance(raw_defects, list):
        for item in raw_defects:
            if isinstance(item, dict):
                vt = _normalize_view_tile_name(item.get("view_tile") or item.get("tile"))
                desc = str(item.get("description") or "").strip()
                if vt and desc:
                    if not any(d["view_tile"] == vt and d["description"] == desc for d in defects):
                        defects.append({"view_tile": vt, "description": desc})
                    if vt not in cited_tiles:
                        cited_tiles.append(vt)

    raw_imps = parsed.get("actionable_improvements")
    improvements = (
        [str(x).strip() for x in raw_imps if isinstance(x, str) and str(x).strip()][:6]
        if isinstance(raw_imps, list)
        else []
    )
    mean_score = round(float(np.mean(list(scores.values()))), 3)

    return {
        "vlm_status": VlmCritiqueStatus.MEASURED.value,
        "vlm_evaluated": True,
        "critic_origin": "AUTOMATED_VLM_PROBE",
        "verified_artifact_role": verified_role,
        "telemetry_withheld": True,
        "scores": scores,
        "mean_rubric_score": mean_score,
        "visible_defects": defects,
        "cited_view_tiles": cited_tiles,
        "actionable_improvements": improvements,
        "runtime": runtime_meta,
        "vision_budget": vision_budget,
    }


def run_two_pass_vlm_critique(
    contact_sheet_artifact: Union[Path, str, Dict[str, Any], Any],
    *,
    prompt: str,
    inventory_mode: str = "OPEN_CATALOG",
    subject_domain: Optional[str] = None,
    vlm_backend: Optional[VlmCallable] = None,
    base_dir: Optional[Path] = None,
    artifact_role: Optional[str] = None,
    image_input_mode: str = "UPRIGHT_2X2_AND_ORTHO_TILES",
    offline: bool = False,
) -> Dict[str, Any]:
    """
    Execute stateless Pass 1 (blinded recognition probe) followed by stateless Pass 2
    (telemetry-free defect localization rubric) on an unbadged `contact_sheet_6view` artifact.
    """
    p1 = run_pass1_blinded_recognition_probe(
        contact_sheet_artifact,
        vlm_backend=vlm_backend,
        base_dir=base_dir,
        artifact_role=artifact_role,
        target_subject=prompt,
        subject_domain=subject_domain,
        image_input_mode=image_input_mode,
        offline=offline,
    )
    p2 = run_pass2_defect_localization_rubric(
        contact_sheet_artifact,
        prompt=prompt,
        inventory_mode=inventory_mode,
        vlm_backend=vlm_backend,
        base_dir=base_dir,
        artifact_role=artifact_role,
        image_input_mode=image_input_mode,
        offline=offline,
    )

    both_measured = bool(p1.get("vlm_evaluated")) and bool(p2.get("vlm_evaluated"))
    if offline:
        top_status = VlmCritiqueStatus.NOT_RUN.value
    elif both_measured:
        top_status = VlmCritiqueStatus.MEASURED.value
    elif (
        p1.get("vlm_status") == VlmCritiqueStatus.MALFORMED_RESPONSE.value
        or p2.get("vlm_status") == VlmCritiqueStatus.MALFORMED_RESPONSE.value
    ):
        top_status = VlmCritiqueStatus.MALFORMED_RESPONSE.value
    else:
        top_status = str(p1.get("vlm_status") or p2.get("vlm_status") or VlmCritiqueStatus.NOT_RUN.value)

    return {
        "vlm_status": top_status,
        "vlm_evaluated": both_measured,
        "critic_origin": "AUTOMATED_VLM_PROBE",
        "human_recognition_status": "UNMEASURED",
        "non_gating_advisory": True,
        "pass1_blinded_probe": p1,
        "pass2_defect_rubric": p2,
        "reason": None if both_measured else (p1.get("reason") or p2.get("reason")),
    }
