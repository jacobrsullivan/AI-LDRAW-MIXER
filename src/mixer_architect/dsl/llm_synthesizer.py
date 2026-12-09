"""
Constrained JSON-AST `BrickSceneDSL` Synthesizer & Root-Cause Patch Engine (`dsl/llm_synthesizer.py`).

Implements `FR-2`, `FR-3` & `mixer_architect-implementation-plan.md` (Stage E):
  - Supports `OFFLINE` deterministic synthesis, local Apple Silicon `Qwen3-VL-8B-Instruct-4bit` (MLX),
    separately tracked `Qwen3-VL-30B-A3B-Instruct-4bit` (MLX), and `ollama_tailnet_llm` (`ALLOW_REMOTE`),
    gated strictly through `ProviderRegistry` (`STRICT_PERMISSIVE_DEFAULT` & `LocalityPolicy`).
  - Supports `enable_macro_library=True` (macro-backed synthesis) vs. `enable_macro_library=False`
    (zero-macro raw `BrickSceneDSL` primitive synthesis for matched-budget Ablation 1).
  - Performs bounded root-cause-guided AST patching (`max_dsl_compile_repairs <= 2`,
    `max_refinement_iterations <= 3`) without `eval()` or `exec()`.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Optional, Sequence, Tuple
import httpx

from mixer_architect.contracts import (
    CANONICAL_LANDMARK_ROLES,
    default_mixer_data_dir,
    resolve_local_hf_snapshot,
    ArchitectRequest,
    FailureRootCause,
    FoundationPolicySpec,
    IntentSpec,
    LocalityPolicy,
    PredicateKind,
)
from mixer_architect.dsl.csg_compiler import compile_brick_scene_dsl
from mixer_architect.dsl.macros.library import (
    ALL_MACRO_REGISTRY,
    COTTAGE_WHITE,
    DARK_STONE,
    ROOF_BLUE,
    ROOF_RED,
    SANDSTONE_TAN,
    STONE_GREY,
    TIMBER_BROWN,
)
from mixer_architect.dsl.sanity_filter import run_pre_realization_sanity_filter
from mixer_architect.dsl.schema import (
    ArchOpeningCutout,
    BrickSceneDSL,
    ConeRoofOp,
    CylindricalShellOp,
    GableRoofOp,
    HollowRectWallOp,
    LandmarkAST,
    RectOpeningCutout,
    SolidBoxOp,
    SubmodelAST,
    SymmetryGroupOp,
    WedgeSlopeOp,
)
from mixer_architect.router import synthesize_dsl_from_intent
from mixer_architect.runtime.provider_registry import ProviderRegistry, is_mlx_metal_usable

_MLX_MODEL_CACHE: Dict[str, Tuple[Any, Any]] = {}


def compute_dsl_ast_hash(dsl: BrickSceneDSL) -> str:
    raw = dsl.model_dump_json()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def get_cached_mlx_vlm(
    repo_id: str = "mlx-community/Qwen3-VL-8B-Instruct-4bit",
    required_revision: Optional[str] = None,
    expected_config_sha256: Optional[str] = None,
) -> Tuple[Any, Any, bool]:
    """Load `repo_id` from local HF cache via `mlx_vlm`, returning `(model, processor, was_cold_load)`."""
    if not is_mlx_metal_usable():
        raise RuntimeError("MLX Metal accelerator is disabled or unavailable in this environment.")
    cache_key = f"{repo_id}@{required_revision or 'default'}@{expected_config_sha256 or 'any'}"
    if cache_key in _MLX_MODEL_CACHE:
        m, p = _MLX_MODEL_CACHE[cache_key]
        return m, p, False
    import os

    os.environ.setdefault("HF_HOME", str(default_mixer_data_dir() / "models"))
    from mlx_vlm import load

    snap = resolve_local_hf_snapshot(
        repo_id,
        required_revision=required_revision,
        expected_config_sha256=expected_config_sha256,
    )
    target_path = str(snap) if snap is not None else repo_id
    model, processor = load(target_path)
    _MLX_MODEL_CACHE[cache_key] = (model, processor)
    return model, processor, True


def unload_mlx_vlm_cache() -> None:
    _MLX_MODEL_CACHE.clear()
    from mixer_architect.runtime.scheduler import release_accelerator_caches

    release_accelerator_caches()


def synthesize_zero_macro_baseline_dsl(intent: IntentSpec, foundation: FoundationPolicySpec) -> BrickSceneDSL:
    """
    Zero-macro `BrickSceneDSL` baseline (`enable_macro_library=False` for matched-budget Ablation 1
    and zero-shot comparator): emits generic single-box/wall primitives from coarse subject keywords
    without curated domain macro geometry.
    """
    prefs = intent.editable_preferences
    w_rgb = tuple(prefs.get("wall_rgb", prefs.get("stone_rgb", STONE_GREY)))
    r_rgb = tuple(prefs.get("roof_rgb", ROOF_RED))
    cat = intent.subject_category.lower()

    if "bridge" in cat or "arch" in cat:
        sub = SubmodelAST(
            instance_id="raw_span_1",
            definition_name="raw_span.ldr",
            is_pre_hollowed=False,
            primitives=(SolidBoxOp(id="span", nx_studs=10, ny_studs=4, z0_plates=0, height_plates=9, target_srgb=w_rgb),),
            cutouts=(RectOpeningCutout(id="open_1", x0_studs=3, y0_studs=0, nx_studs=4, ny_studs=4, z0_plates=0, height_plates=6, passage_axis="Y"),),
            target_srgb=w_rgb,
        )
    elif "cottage" in cat:
        sub = SubmodelAST(
            instance_id="raw_house_1",
            definition_name="raw_house.ldr",
            is_pre_hollowed=True,
            primitives=(
                HollowRectWallOp(id="walls", nx_studs=8, ny_studs=6, z0_plates=0, height_plates=9, wall_studs=1, target_srgb=w_rgb),
                GableRoofOp(id="roof", nx_studs=8, ny_studs=6, z0_plates=9, height_plates=6, ridge_axis="X", target_srgb=r_rgb),
            ),
            target_srgb=w_rgb,
        )
    else:
        sub = SubmodelAST(
            instance_id="raw_mass_1",
            definition_name="raw_mass.ldr",
            is_pre_hollowed=True,
            primitives=(
                HollowRectWallOp(id="walls", nx_studs=8, ny_studs=8, z0_plates=0, height_plates=12, wall_studs=1, target_srgb=w_rgb),
            ),
            target_srgb=w_rgb,
        )

    return BrickSceneDSL(
        title=f"Zero-Macro Baseline ({intent.subject_category})",
        foundation_policy=foundation,
        submodels=(sub,),
    )


def _try_extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def sanitize_and_repair_dsl_ast(
    raw_json: Dict[str, Any],
    default_foundation: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE,
) -> Optional[BrickSceneDSL]:
    """
    Validate and auto-repair an untrusted/LLM-emitted `BrickSceneDSL` JSON dict:
      - Ensures `schema_version == "2.0"` and valid `foundation_policy`,
      - Auto-grounds the first root submodel at `z0_plates = 0` (`origin_ldu[2] = 0`),
      - Clamps thin `HollowRectWall` thickness (`>= 1` stud, `2*wall_studs < min(nx, ny)`),
      - Filters invalid landmark roles against `CANONICAL_LANDMARK_ROLES`,
      - Auto-synthesizes missing `InterfaceAST` contacts for `anchor_to` child submodels,
      - Verifies `< 25 ms` `compile_brick_scene_dsl` + `run_pre_realization_sanity_filter` pass!
    """
    try:
        doc = dict(raw_json.get("dsl", raw_json))
        doc["schema_version"] = "2.0"
        doc.setdefault("title", "Open-Domain Structured Scene")
        if doc.get("foundation_policy") not in {e.value for e in FoundationPolicySpec}:
            doc["foundation_policy"] = default_foundation.value

        subs_raw = doc.get("submodels")
        if not isinstance(subs_raw, list) or not subs_raw:
            return None

        repaired_subs = []
        auto_ifaces = list(doc.get("interfaces", []))
        existing_pairs = {(i.get("upper"), i.get("lower")) for i in auto_ifaces if isinstance(i, dict)}

        for idx_s, s_raw in enumerate(subs_raw):
            if not isinstance(s_raw, dict):
                continue
            sd = dict(s_raw)
            sd.setdefault("instance_id", f"sub_{idx_s + 1:02d}")
            sd.setdefault("definition_name", f"{sd['instance_id']}.ldr")
            if idx_s == 0 and not sd.get("anchor_to"):
                orig = list(sd.get("origin_ldu", [0, 0, 0]))
                if len(orig) == 3:
                    orig[2] = 0
                sd["origin_ldu"] = tuple(int(v) for v in orig[:3])

            prims_fixed = []
            for p_idx, pr in enumerate(sd.get("primitives", [])):
                if not isinstance(pr, dict):
                    continue
                pd = dict(pr)
                pd.setdefault("id", f"prim_{p_idx}")
                if idx_s == 0 and p_idx == 0 and not sd.get("anchor_to"):
                    pd["z0_plates"] = 0
                if pd.get("op") == "HollowRectWall":
                    ws = max(1, min(4, int(pd.get("wall_studs", 1))))
                    nx = max(2 * ws + 2, int(pd.get("nx_studs", 8)))
                    ny = max(2 * ws + 2, int(pd.get("ny_studs", 8)))
                    pd["wall_studs"] = ws
                    pd["nx_studs"] = nx
                    pd["ny_studs"] = ny
                prims_fixed.append(pd)
            if not prims_fixed:
                continue
            sd["primitives"] = prims_fixed

            lms_fixed = []
            for lm in sd.get("landmarks", []):
                if isinstance(lm, dict) and lm.get("role") in CANONICAL_LANDMARK_ROLES:
                    lms_fixed.append(lm)
            sd["landmarks"] = lms_fixed

            anc = sd.get("anchor_to")
            if isinstance(anc, dict) and anc.get("instance_id"):
                pair = (sd["instance_id"], anc["instance_id"])
                if pair not in existing_pairs:
                    auto_ifaces.append(
                        {
                            "upper": sd["instance_id"],
                            "lower": anc["instance_id"],
                            "family": "STUD_TUBE",
                            "support_role": "BEARING",
                            "min_mated_studs": 2,
                        }
                    )
                    existing_pairs.add(pair)
            repaired_subs.append(sd)

        if not repaired_subs:
            return None
        doc["submodels"] = repaired_subs
        doc["interfaces"] = auto_ifaces

        dsl = BrickSceneDSL.model_validate(doc)
        comp = compile_brick_scene_dsl(dsl)
        san = run_pre_realization_sanity_filter(comp)
        return dsl if san.passed else None
    except Exception:
        return None


def synthesize_freeform_open_domain_dsl(
    raw_prompt: str,
    intent: IntentSpec,
    foundation: FoundationPolicySpec = FoundationPolicySpec.CLUTCHED_BASEPLATE,
) -> BrickSceneDSL:
    """
    Open-domain compositional `BrickSceneDSL` generator for structured non-macro subjects
    (catamarans, aircraft hangars, industrial smokestack factories, radar stations, bunkers).
    """
    p_low = raw_prompt.lower()
    prefs = intent.editable_preferences
    w_rgb = tuple(prefs.get("wall_rgb", STONE_GREY))
    r_rgb = tuple(prefs.get("roof_rgb", ROOF_RED))

    if "catamaran" in p_low:
        return BrickSceneDSL(
            title="Twin-Hull Sailing Catamaran",
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            submodels=(
                SubmodelAST(
                    instance_id="sub_catamaran",
                    definition_name="catamaran_hulls_and_deck.ldr",
                    is_pre_hollowed=False,
                    primitives=(
                        SymmetryGroupOp(
                            id="twin_pontoons",
                            mode="MIRROR_X",
                            span_x_studs=12,
                            span_y_studs=12,
                            children=(
                                SolidBoxOp(id="pontoon", x0_studs=0, y0_studs=2, nx_studs=3, ny_studs=10, z0_plates=0, height_plates=6, target_srgb=COTTAGE_WHITE),
                                WedgeSlopeOp(id="prow", x0_studs=0, y0_studs=0, nx_studs=3, ny_studs=2, z0_plates=3, height_plates=3, slope_dir="+Y", target_srgb=ROOF_BLUE),
                            ),
                        ),
                        SolidBoxOp(id="bridge_deck", x0_studs=1, y0_studs=3, nx_studs=10, ny_studs=7, z0_plates=6, height_plates=3, target_srgb=TIMBER_BROWN),
                        SolidBoxOp(id="mast_step", x0_studs=5, y0_studs=5, nx_studs=2, ny_studs=2, z0_plates=9, height_plates=12, target_srgb=COTTAGE_WHITE),
                    ),
                    landmarks=(
                        LandmarkAST(id="cat_flag", role="CLIP_FLAG_BANNER", anchor_to="mast_step.apex_top", preferred_color_id=4),
                        LandmarkAST(id="cat_mast", role="BAR_POLE_ANTENNA", anchor_to="mast_step.apex_center"),
                    ),
                    target_srgb=COTTAGE_WHITE,
                    semantic_role="WATERCRAFT_CATAMARAN",
                ),
            ),
        )

    if "hangar" in p_low or "warehouse" in p_low:
        return BrickSceneDSL(
            title="Arched Aircraft Hangar",
            foundation_policy=foundation,
            submodels=(
                SubmodelAST(
                    instance_id="sub_hangar",
                    definition_name="aircraft_hangar.ldr",
                    is_pre_hollowed=True,
                    primitives=(
                        HollowRectWallOp(id="hangar_walls", x0_studs=0, y0_studs=0, nx_studs=14, ny_studs=12, z0_plates=0, height_plates=12, wall_studs=2, target_srgb=w_rgb),
                        CylindricalShellOp(id="barrel_vault_roof", x0_studs=1, y0_studs=0, z0_plates=6, diameter_studs=12, length_studs=12, axis="Y", wall_studs=2, target_srgb=DARK_STONE),
                    ),
                    cutouts=(
                        ArchOpeningCutout(
                            id="hangar_bay_door",
                            x0_studs=4,
                            y0_studs=0,
                            nx_studs=6,
                            ny_studs=2,
                            z0_plates=0,
                            spring_plates=6,
                            crown_plates=9,
                            passage_axis="Y",
                        ),
                    ),
                    landmarks=(
                        LandmarkAST(id="beacon_antenna", role="BAR_POLE_ANTENNA", anchor_to="center_top"),
                    ),
                    target_srgb=w_rgb,
                    semantic_role="INDUSTRIAL_HANGAR",
                ),
            ),
        )

    if "factory" in p_low:
        return BrickSceneDSL(
            title="Industrial Sawtooth Factory With Smokestack",
            foundation_policy=foundation,
            submodels=(
                SubmodelAST(
                    instance_id="sub_factory_hall",
                    definition_name="factory_hall.ldr",
                    is_pre_hollowed=True,
                    primitives=(
                        HollowRectWallOp(id="mill_walls", x0_studs=0, y0_studs=0, nx_studs=14, ny_studs=10, z0_plates=0, height_plates=12, wall_studs=2, target_srgb=ROOF_RED),
                        WedgeSlopeOp(id="sawtooth_1", x0_studs=0, y0_studs=0, nx_studs=7, ny_studs=10, z0_plates=12, height_plates=6, slope_dir="+X", target_srgb=DARK_STONE),
                        WedgeSlopeOp(id="sawtooth_2", x0_studs=7, y0_studs=0, nx_studs=7, ny_studs=10, z0_plates=12, height_plates=6, slope_dir="+X", target_srgb=DARK_STONE),
                        SolidBoxOp(id="chimney_stack", x0_studs=1, y0_studs=1, nx_studs=3, ny_studs=3, z0_plates=12, height_plates=15, target_srgb=STONE_GREY),
                    ),
                    cutouts=(
                        RectOpeningCutout(
                            id="loading_bay",
                            x0_studs=5,
                            y0_studs=0,
                            nx_studs=4,
                            ny_studs=2,
                            z0_plates=0,
                            height_plates=9,
                            passage_axis="Y",
                        ),
                    ),
                    landmarks=(
                        LandmarkAST(id="stack_cap", role="FINIAL_SPIRE_CONE", anchor_to="chimney_stack.apex_top"),
                        LandmarkAST(id="mill_window", role="WINDOW_FRAME_LATTICE", anchor_to="front_wall_mid"),
                    ),
                    target_srgb=ROOF_RED,
                    semantic_role="INDUSTRIAL_FACTORY",
                ),
            ),
        )

    # Radar station / bunker / watchpost default open-domain composition
    return BrickSceneDSL(
        title="Fortified Radar Watchpost",
        foundation_policy=foundation,
        submodels=(
            SubmodelAST(
                instance_id="sub_bunker",
                definition_name="radar_bunker.ldr",
                is_pre_hollowed=True,
                primitives=(
                    HollowRectWallOp(id="bunker_base", x0_studs=0, y0_studs=0, nx_studs=12, ny_studs=12, z0_plates=0, height_plates=12, wall_studs=2, target_srgb=SANDSTONE_TAN),
                    SolidBoxOp(id="radar_pedestal", x0_studs=4, y0_studs=4, nx_studs=4, ny_studs=4, z0_plates=12, height_plates=9, target_srgb=STONE_GREY),
                ),
                cutouts=(
                    RectOpeningCutout(id="bunker_door", x0_studs=4, y0_studs=0, nx_studs=4, ny_studs=2, z0_plates=0, height_plates=6, passage_axis="Y"),
                ),
                landmarks=(
                    LandmarkAST(id="radome", role="DOME_ROOF_CAP", anchor_to="radar_pedestal.apex_top"),
                    LandmarkAST(id="comms_whip", role="BAR_POLE_ANTENNA", anchor_to="nw_corner_wall_top"),
                    LandmarkAST(id="blast_hatch", role="HINGED_PANEL_MOUNT", anchor_to="se_corner_wall_top"),
                ),
                target_srgb=r_rgb if "red" in p_low else SANDSTONE_TAN,
                semantic_role="RADAR_STATION",
            ),
        ),
    )


def synthesize_initial_dsl(
    request: ArchitectRequest,
    intent: IntentSpec,
    reg: ProviderRegistry,
    use_local_mlx_llm: bool = False,
    use_ollama_remote: bool = False,
    enable_macro_library: bool = True,
) -> Tuple[BrickSceneDSL, str, bool, int]:
    """
    Synthesize initial `BrickSceneDSL` JSON AST.
    Returns `(dsl, active_provider_id, was_cold_load, llm_calls_used)`.
    """
    if not enable_macro_library:
        return (
            synthesize_zero_macro_baseline_dsl(intent, request.foundation_policy),
            "rule_based_zero_macro_dsl",
            False,
            0,
        )

    valid_macro_ids = set(ALL_MACRO_REGISTRY.keys()) | {"open_domain_freeform"}

    if use_local_mlx_llm and request.locality_policy != LocalityPolicy.OFFLINE and is_mlx_metal_usable():
        try:
            snap_q = reg.resolve_verified_hf_snapshot(
                "qwen3_vl_8b_mlx",
                request.model_license_policy,
                request.locality_policy,
                repo_id="mlx-community/Qwen3-VL-8B-Instruct-4bit",
            )
            prov_spec = reg.providers.get("qwen3_vl_8b_mlx")
        except Exception:
            snap_q = None
            prov_spec = None
        if prov_spec is not None and snap_q is not None:
            try:
                from mlx_vlm import generate
                from mlx_vlm.prompt_utils import apply_chat_template

                rev_req = prov_spec.primary_pinned_revision
                model, proc, cold = get_cached_mlx_vlm(
                    "mlx-community/Qwen3-VL-8B-Instruct-4bit",
                    required_revision=rev_req,
                    expected_config_sha256=prov_spec.primary_config_sha256,
                )
                sys_msg = (
                    "Emit a single JSON object selecting either a verified macro "
                    '{"mode": "macro", "macro_id": string, "has_gate": bool} from '
                    "[courtyard_single_tower_castle, twin_tower_gatehouse, four_tower_fortress, "
                    "gable_cottage, arched_viaduct_bridge, coastal_lighthouse, stepped_ziggurat, "
                    "bell_chapel, colonnade_pavilion, triumphal_arch_monument, tiered_pagoda_tower, "
                    "walled_courtyard, biplane_aircraft, swept_wing_airliner, sailplane_glider, "
                    "delta_jet_aircraft, medieval_cog_ship, mars_explorer_rover, "
                    "locomotive_train_engine, armored_sentinel_mech, domed_observatory_temple, "
                    "suspension_truss_bridge, multi_wing_manor, open_domain_freeform] "
                    'or {"mode": "freeform_dsl", "dsl": {...BrickSceneDSL...}}. '
                    f"Prompt: {request.text_prompt or ''}"
                )
                chat_p = apply_chat_template(proc, model.config, sys_msg, num_images=0)
                out = generate(model, proc, chat_p, max_tokens=768, temp=0.0, verbose=False)
                raw_txt = out.text if hasattr(out, "text") else str(out)
                parsed = _try_extract_json_object(raw_txt)
                if parsed:
                    if parsed.get("mode") == "freeform_dsl" and isinstance(parsed.get("dsl"), dict) and not intent.hard_predicates:
                        repaired = sanitize_and_repair_dsl_ast(parsed["dsl"], request.foundation_policy)
                        if repaired is not None:
                            return repaired, "qwen3_vl_8b_mlx", cold, 1
                    chosen_macro = parsed.get("macro_id")
                    if isinstance(chosen_macro, str) and chosen_macro in valid_macro_ids:
                        upd_prefs = dict(intent.editable_preferences)
                        for b_key in (
                            "has_gate",
                            "has_door",
                            "has_entrance",
                            "with_roof",
                            "with_guard_tower",
                            "with_central_spire",
                            "has_roof",
                        ):
                            if b_key in parsed and isinstance(parsed[b_key], bool):
                                upd_prefs[b_key] = bool(parsed[b_key])
                        for i_key in ("nx_studs", "ny_studs", "wall_height_plates", "tower_height_plates"):
                            if i_key in parsed and isinstance(parsed[i_key], (int, float)):
                                upd_prefs[i_key] = int(parsed[i_key])

                        # Preserve non-negotiable FR-2 hard_predicates against stochastic 4-bit LLM preference drift!
                        for hp in intent.hard_predicates:
                            if hp.kind == PredicateKind.OPENING_PASSABILITY:
                                upd_prefs["has_gate"] = True
                                upd_prefs["has_door"] = True
                                upd_prefs["has_entrance"] = True
                            elif hp.kind == PredicateKind.ROOF_CLOSURE:
                                upd_prefs["has_roof"] = True
                                upd_prefs["with_roof"] = True
                            elif hp.kind == PredicateKind.TOWER_PROMINENCE_COUNT and hp.expected_int is not None:
                                allowed_by_towers = {
                                    1: {"courtyard_single_tower_castle", "bell_chapel", "coastal_lighthouse"},
                                    2: {"twin_tower_gatehouse", "suspension_truss_bridge"},
                                    4: {"four_tower_fortress"},
                                }.get(int(hp.expected_int))
                                if allowed_by_towers and chosen_macro not in allowed_by_towers:
                                    chosen_macro = intent.macro_template_id or "courtyard_single_tower_castle"
                                if int(upd_prefs.get("tower_height_plates", 24)) < 24:
                                    upd_prefs["tower_height_plates"] = 24

                            elif hp.kind in (PredicateKind.BILATERAL_WINGSPAN_ASPECT, PredicateKind.AFT_TAIL_EMPENNAGE):
                                aircraft_macros = {
                                    "biplane_aircraft",
                                    "swept_wing_airliner",
                                    "sailplane_glider",
                                    "delta_jet_aircraft",
                                }
                                if (
                                    chosen_macro not in aircraft_macros
                                    or intent.macro_template_id in {
                                        "swept_wing_airliner",
                                        "sailplane_glider",
                                        "delta_jet_aircraft",
                                    }
                                ):
                                    chosen_macro = intent.macro_template_id or "biplane_aircraft"

                        if chosen_macro == "open_domain_freeform":
                            upd_prefs.setdefault("raw_prompt", (request.text_prompt or "").lower())
                        intent_eff = intent.model_copy(
                            update={
                                "macro_template_id": chosen_macro,
                                "subject_category": chosen_macro,
                                "editable_preferences": upd_prefs,
                            }
                        )
                        dsl = synthesize_dsl_from_intent(intent_eff).model_copy(
                            update={"foundation_policy": request.foundation_policy}
                        )
                        dsl._selected_macro_id = chosen_macro
                        return dsl, "qwen3_vl_8b_mlx", cold, 1
            except Exception:
                pass

    if use_ollama_remote and request.locality_policy == LocalityPolicy.ALLOW_REMOTE:
        import os

        ok_o, _ = reg.check_provider_allowed(
            "ollama_tailnet_llm", request.model_license_policy, request.locality_policy
        )
        if ok_o:
            ollama_base = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
            try:
                resp = httpx.post(
                    f"{ollama_base}/api/generate",
                    json={
                        "model": os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
                        "prompt": (
                            'Return JSON {"macro_id": string, "has_gate": bool} for architectural prompt: '
                            f"{request.text_prompt}"
                        ),
                        "stream": False,
                        "format": "json",
                    },
                    timeout=6.0,
                )
                if resp.status_code == 200:
                    parsed_o = _try_extract_json_object(resp.json().get("response", "{}")) or {}
                    upd_o = dict(intent.editable_preferences)
                    if isinstance(parsed_o.get("has_gate"), bool):
                        upd_o["has_gate"] = bool(parsed_o["has_gate"])
                    chosen_o = parsed_o.get("macro_id")
                    eff_mid = chosen_o if isinstance(chosen_o, str) and chosen_o in valid_macro_ids else intent.macro_template_id
                    intent_o = intent.model_copy(
                        update={"macro_template_id": eff_mid, "editable_preferences": upd_o}
                    )
                    dsl = synthesize_dsl_from_intent(intent_o).model_copy(
                        update={"foundation_policy": request.foundation_policy}
                    )
                    dsl._selected_macro_id = eff_mid
                    return dsl, "ollama_tailnet_llm", False, 1
            except Exception:
                pass

    dsl = synthesize_dsl_from_intent(intent).model_copy(
        update={"foundation_policy": request.foundation_policy}
    )
    return dsl, "rule_based_offline_dsl", False, 0


def patch_dsl_for_failure_root_cause(
    dsl: BrickSceneDSL,
    intent: IntentSpec,
    root_cause: FailureRootCause,
    failed_predicate_ids: Sequence[str] = (),
    iteration_idx: int = 1,
    enable_macro_library: bool = True,
) -> BrickSceneDSL:
    """
    Bounded deterministic AST repair operator routed by `FailureRootCause`:
      - `SEMANTICS` (missing opening / wrong tower count / missing roof / insufficient height):
        mutates the `BrickSceneDSL` AST directly to satisfy unmet `IntentSpec.hard_predicates`.
      - `INVENTORY` / `MECHANICS`: thins 2-stud walls to 1-stud or downscales footprint cleanly.
    """
    failed_set = set(failed_predicate_ids)
    unmet_preds = [p for p in intent.hard_predicates if (not failed_set or p.predicate_id in failed_set)]

    if root_cause in (FailureRootCause.INVENTORY, FailureRootCause.MECHANICS):
        # Downscale cleanly by 0.85x to reduce brick demand and overturning moment arms
        return dsl.rescale_quantized(0.85, 0.85)

    subs = list(dsl.submodels)
    root_sub = subs[0]

    for pred in unmet_preds:
        if pred.kind == PredicateKind.OPENING_PASSABILITY and len(root_sub.cutouts) == 0:
            # Inject a passable 2-stud x 6-plate front doorway/archway on root_sub!
            p0 = root_sub.primitives[0]
            nx = getattr(p0, "nx_studs", getattr(p0, "diameter_studs", 6))
            ny = getattr(p0, "ny_studs", getattr(p0, "diameter_studs", 6))
            door_x = max(1, (nx - 2) // 2)
            new_cut = ArchOpeningCutout(
                id=f"patched_gate_{iteration_idx}",
                x0_studs=door_x,
                y0_studs=0,
                nx_studs=min(4, max(2, nx - 2)),
                ny_studs=min(3, max(2, ny)),
                z0_plates=0,
                spring_plates=6,
                crown_plates=9,
                passage_axis="Y",
            )
            root_sub = root_sub.model_copy(update={"cutouts": root_sub.cutouts + (new_cut,)})
            subs[0] = root_sub

        elif pred.kind == PredicateKind.ROOF_CLOSURE:
            has_roof = any(isinstance(pr, (GableRoofOp, ConeRoofOp)) for s in subs for pr in s.primitives)
            if not has_roof:
                p0 = root_sub.primitives[0]
                nx = getattr(p0, "nx_studs", getattr(p0, "diameter_studs", 6))
                ny = getattr(p0, "ny_studs", getattr(p0, "diameter_studs", 6))
                hz = getattr(p0, "height_plates", 9)
                roof_op = GableRoofOp(
                    id=f"patched_roof_{iteration_idx}",
                    x0_studs=0,
                    y0_studs=0,
                    nx_studs=nx,
                    ny_studs=ny,
                    z0_plates=hz,
                    height_plates=6,
                    ridge_axis="X",
                    target_srgb=ROOF_RED,
                )
                root_sub = root_sub.model_copy(update={"primitives": root_sub.primitives + (roof_op,)})
                subs[0] = root_sub

        elif pred.kind == PredicateKind.TOWER_PROMINENCE_COUNT and pred.expected_int is not None:
            if enable_macro_library:
                # Switch to canonical macro matching exact tower count when macro library is enabled
                aligned = synthesize_dsl_from_intent(intent).model_copy(
                    update={"foundation_policy": dsl.foundation_policy}
                )
                if compute_dsl_ast_hash(aligned) != compute_dsl_ast_hash(dsl):
                    return aligned
            # Otherwise boost existing upper tower submodels by +6 plates so prominence stands out clearly!
            boosted = []
            for idx_s, s in enumerate(subs):
                if idx_s > 0 or len(subs) == 1:
                    new_prims = []
                    for pr in s.primitives:
                        if hasattr(pr, "height_plates") and not isinstance(pr, (GableRoofOp, ConeRoofOp)):
                            new_prims.append(pr.model_copy(update={"height_plates": min(96, pr.height_plates + 6)}))
                        elif isinstance(pr, (GableRoofOp, ConeRoofOp)):
                            new_prims.append(pr.model_copy(update={"z0_plates": pr.z0_plates + 6}))
                        else:
                            new_prims.append(pr)
                    boosted.append(s.model_copy(update={"primitives": tuple(new_prims)}))
                else:
                    boosted.append(s)
            subs = boosted

        elif pred.kind == PredicateKind.MIN_HEIGHT_COURSES and pred.expected_int is not None:
            min_pl = int(pred.expected_int) * 3 + 3
            p0 = root_sub.primitives[0]
            if hasattr(p0, "height_plates") and p0.height_plates < min_pl:
                prims_l = list(root_sub.primitives)
                prims_l[0] = p0.model_copy(update={"height_plates": min_pl})
                root_sub = root_sub.model_copy(update={"primitives": tuple(prims_l)})
                subs[0] = root_sub

        elif pred.kind in (PredicateKind.BILATERAL_WINGSPAN_ASPECT, PredicateKind.AFT_TAIL_EMPENNAGE):
            if enable_macro_library:
                aligned = synthesize_dsl_from_intent(intent).model_copy(
                    update={"foundation_policy": dsl.foundation_policy}
                )
                return aligned
            # Zero-macro fallback: inject bilateral mirrored wings + aft vertical tailfin & stabilizer
            prims_l = [
                SolidBoxOp(id="raw_fuselage_skid", x0_studs=5, y0_studs=1, nx_studs=4, ny_studs=12, z0_plates=0, height_plates=3, target_srgb=DARK_STONE),
                SolidBoxOp(id="raw_fuselage_body", x0_studs=5, y0_studs=1, nx_studs=4, ny_studs=12, z0_plates=3, height_plates=6, target_srgb=ROOF_RED),
                SymmetryGroupOp(
                    id=f"patched_wings_{iteration_idx}",
                    mode="MIRROR_X",
                    span_x_studs=14,
                    span_y_studs=14,
                    children=(
                        SolidBoxOp(id="patched_wing", x0_studs=0, y0_studs=3, nx_studs=6, ny_studs=4, z0_plates=3, height_plates=3, target_srgb=COTTAGE_WHITE),
                    ),
                ),
                SolidBoxOp(id=f"patched_tailplane_{iteration_idx}", x0_studs=4, y0_studs=11, nx_studs=6, ny_studs=3, z0_plates=6, height_plates=2, target_srgb=COTTAGE_WHITE),
                WedgeSlopeOp(id=f"patched_tailfin_{iteration_idx}", x0_studs=6, y0_studs=10, nx_studs=2, ny_studs=4, z0_plates=9, height_plates=6, slope_dir="+Y", target_srgb=ROOF_RED),
            ]
            root_sub = root_sub.model_copy(
                update={"is_pre_hollowed": False, "primitives": tuple(prims_l), "landmarks": ()}
            )
            subs[0] = root_sub

    return dsl.model_copy(update={"submodels": tuple(subs)})
