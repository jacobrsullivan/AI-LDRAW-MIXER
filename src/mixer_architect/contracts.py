"""
Canonical Rev 2 Data Contracts, Unit Types, Certification Profiles, and Terminal Outcomes
for `mixer_architect` (`AI-LDRAW-MIXER`).

Implements `mixer_architect-technical-requirements.md` (Rev 2) & `mixer_architect-system-design.md` (§2.2–2.3):
  - Canonical integer LDU unit conversions (`1 stud = 20 LDU`, `1 plate = 8 LDU`, `1 course = 24 LDU`,
    `1 half_stud = 10 LDU` gated by `HalfStudPolicy`).
  - Named certification profiles (`CERT_CORE_STATIC_BUILD`, `CERT_IMPORTED_EDIT_STATIC`,
    `CERT_EMPIRICAL_STUD_CALIBRATED`) with explicit non-claims and zero `UNKNOWN`/`FAIL` tolerance
    on mandatory checks.
  - Six canonical system contracts (`ArchitectRequest`, `IntentSpec`, `TargetBundle`, `CandidatePlan`,
    `CandidateResult`, `ArchitectResult`) and separation of acyclic `MPDSubmodelGraph` from multi-parent
    physical `AttachmentInterfaceSpec` networks.
"""

from __future__ import annotations

from enum import Enum
import hashlib
import os
from pathlib import Path
import json
from typing import Any, Dict, Literal, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

# ---------------------------------------------------------------------------
# 1. Canonical Integer LDU Constants & Unit Helpers
# ---------------------------------------------------------------------------

STUD_LDU: int = 20
HALF_STUD_LDU: int = 10
PLATE_LDU: int = 8
HALF_PLATE_LDU: int = 4
BRICK_COURSE_LDU: int = 24  # 3 plates = 24 LDU

# Hard input safety bounds (FR-1)
MAX_PROMPT_CHARS: int = 8_000
MAX_MPD_BYTES: int = 10 * 1024 * 1024
MAX_MPD_RECURSION_DEPTH: int = 14
MAX_EXPANDED_MPD_LEAVES: int = 10_000
MAX_IMAGE_DIMENSION_PX: int = 4096
MAX_UPLOADED_MESH_TRIANGLES: int = 250_000
MAX_DSL_SUBMODELS: int = 16
MAX_DSL_PRIMITIVES: int = 64
MAX_DSL_SPAN_LDU: int = 2_000
MAX_CSG_FACETS_PER_SUBMODEL: int = 4_096

CANONICAL_LANDMARK_ROLES: Tuple[str, ...] = (
    "FINIAL_SPIRE_CONE",
    "DOME_ROOF_CAP",
    "CLIP_FLAG_BANNER",
    "BAR_POLE_ANTENNA",
    "WINDOW_FRAME_LATTICE",
    "DOOR_PORTCULLIS",
    "TEXTURED_MASONRY_BRICK",
    "HINGED_PANEL_MOUNT",
)


class HalfStudPolicy(str, Enum):
    WHOLE_STUD_ONLY = "WHOLE_STUD_ONLY"
    JUMPER_ENABLED = "JUMPER_ENABLED"


def studs_to_ldu(studs: int) -> int:
    if not isinstance(studs, int) or isinstance(studs, bool):
        raise ValueError(f"studs must be an exact integer, got {studs!r}")
    return studs * STUD_LDU


def half_studs_to_ldu(half_studs: int, policy: HalfStudPolicy = HalfStudPolicy.WHOLE_STUD_ONLY) -> int:
    if not isinstance(half_studs, int) or isinstance(half_studs, bool):
        raise ValueError(f"half_studs must be an exact integer, got {half_studs!r}")
    if (half_studs % 2 != 0) and policy != HalfStudPolicy.JUMPER_ENABLED:
        raise ValueError(
            f"Odd half_studs={half_studs} requires HalfStudPolicy.JUMPER_ENABLED (got {policy.value})."
        )
    return half_studs * HALF_STUD_LDU


def plates_to_ldu(plates: int) -> int:
    if not isinstance(plates, int) or isinstance(plates, bool):
        raise ValueError(f"plates must be an exact integer, got {plates!r}")
    return plates * PLATE_LDU


def courses_to_ldu(courses: int) -> int:
    if not isinstance(courses, int) or isinstance(courses, bool):
        raise ValueError(f"courses must be an exact integer, got {courses!r}")
    return courses * BRICK_COURSE_LDU


# ---------------------------------------------------------------------------
# 2. Policies, Capability Tiers, Profiles & Terminal Outcomes
# ---------------------------------------------------------------------------


class CapabilityTier(str, Enum):
    TIER_V1_CORE = "TIER_V1_CORE"
    TIER_V1_EXPERIMENTAL = "TIER_V1_EXPERIMENTAL"
    DEFERRED = "DEFERRED"


class GenerationRoute(str, Enum):
    AUTO = "AUTO"
    ROUTE_A_PROCEDURAL_DSL = "ROUTE_A_PROCEDURAL_DSL"
    ROUTE_B_CONDITIONED_FIELD = "ROUTE_B_CONDITIONED_FIELD"
    HYBRID_COMPOSITE = "HYBRID_COMPOSITE"


class FoundationPolicySpec(str, Enum):
    TABLE_FRICTION_ONLY = "TABLE_FRICTION_ONLY"
    CLUTCHED_BASEPLATE = "CLUTCHED_BASEPLATE"
    FIXED_ANCHOR = "FIXED_ANCHOR"

    def to_kernel_value(self) -> str:
        return self.value.lower()


class CertificationProfile(str, Enum):
    CERT_CORE_STATIC_BUILD = "CERT_CORE_STATIC_BUILD"
    CERT_IMPORTED_EDIT_STATIC = "CERT_IMPORTED_EDIT_STATIC"
    CERT_EMPIRICAL_STUD_CALIBRATED = "CERT_EMPIRICAL_STUD_CALIBRATED"


class VerificationLevel(str, Enum):
    COMPLETE_V3_1_BUNDLE = "COMPLETE_V3_1_BUNDLE"
    COMPLETE_V3_BUNDLE = "COMPLETE_V3_BUNDLE"
    LEGACY_V2_BUNDLE = "LEGACY_V2_BUNDLE"
    STANDALONE_MPD_CERT_PAIR = "STANDALONE_MPD_CERT_PAIR"


SUPPORTED_PROCEDURAL_ARCHETYPE_IDS: Tuple[str, ...] = (
    "courtyard_single_tower_castle",
    "twin_tower_gatehouse",
    "four_tower_fortress",
    "gable_cottage",
    "bell_chapel",
    "arched_viaduct_bridge",
    "triumphal_arch_monument",
    "coastal_lighthouse",
    "stepped_ziggurat",
    "colonnade_pavilion",
    "tiered_pagoda_tower",
    "walled_courtyard",
    "biplane_aircraft",
    "swept_wing_airliner",
    "sailplane_glider",
    "delta_jet_aircraft",
    "medieval_cog_ship",
    "mars_explorer_rover",
    "locomotive_train_engine",
    "armored_sentinel_mech",
    "domed_observatory_temple",
    "suspension_truss_bridge",
    "multi_wing_manor",
    "open_domain_freeform",
)


CERTIFICATION_PROFILE_NON_CLAIMS: Dict[CertificationProfile, Tuple[str, ...]] = {
    CertificationProfile.CERT_CORE_STATIC_BUILD: (
        "Does NOT establish destructive pull-out calibration on non-stud connectors (hinges, clips, pins, axles).",
        "Does NOT test arbitrary non-monotone 6-DoF extraction paths or dynamic impact/drop survival.",
        "Does NOT certify functional multi-pose mechanism motion or swept-path clearance.",
    ),
    CertificationProfile.CERT_IMPORTED_EDIT_STATIC: (
        "Does NOT claim step-1-to-N build-sequence verification for pre-existing untraced imported bricks.",
        "Does NOT establish destructive pull-out calibration on non-stud connectors or functional motion.",
    ),
    CertificationProfile.CERT_EMPIRICAL_STUD_CALIBRATED: (
        "Restricted strictly to STUD_TUBE-only assemblies within calibrated bounds; blocked if non-stud load-bearing connectors participate.",
        "Does NOT certify dynamic drop survival or functional mechanism motion.",
    ),
}


class ImportedSceneTracePolicy(str, Enum):
    FULL_TRACE_RECONSTRUCTION = "FULL_TRACE_RECONSTRUCTION"
    FINAL_STATE_AND_DELTA_EQUILIBRIUM = "FINAL_STATE_AND_DELTA_EQUILIBRIUM"


class CatalogLicensePolicy(str, Enum):
    ATTRIBUTION_ONLY_CATALOG = "ATTRIBUTION_ONLY_CATALOG"  # Excludes CC-BY-SA-4.0 derived data
    FULL_COMPILED_CATALOG = "FULL_COMPILED_CATALOG"        # Includes CC-BY-SA-4.0 LDCad Shadow adaptations


class ModelLicensePolicy(str, Enum):
    STRICT_PERMISSIVE_DEFAULT = "STRICT_PERMISSIVE_DEFAULT"  # MIT / Apache-2.0 / BSD across all transitive weights
    OPT_IN_EXTENDED_WEIGHTS = "OPT_IN_EXTENDED_WEIGHTS"      # Allows explicit opt-in to DINOv3 / Open RAIL++-M


class LocalityPolicy(str, Enum):
    OFFLINE = "OFFLINE"          # Zero network calls, zero implicit downloads
    LOCAL_ONLY = "LOCAL_ONLY"    # Local host execution only; never sends user data to cloud/remote workers
    ALLOW_REMOTE = "ALLOW_REMOTE"


class TerminalStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    CERTIFIED_PARTIAL = "CERTIFIED_PARTIAL"
    NO_CERTIFIED_RESULT_WITHIN_BUDGET = "NO_CERTIFIED_RESULT_WITHIN_BUDGET"
    PROVEN_INFEASIBLE_IN_SCOPE = "PROVEN_INFEASIBLE_IN_SCOPE"
    UNSUPPORTED_CAPABILITY = "UNSUPPORTED_CAPABILITY"
    INVALID_INPUT = "INVALID_INPUT"
    STALE_REVISION_CONFLICT = "STALE_REVISION_CONFLICT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class FailureRootCause(str, Enum):
    SYNTAX = "SYNTAX"
    TARGET_GEOMETRY = "TARGET_GEOMETRY"
    INVENTORY = "INVENTORY"
    MECHANICS = "MECHANICS"
    MASK_CAMERA = "MASK_CAMERA"
    SEMANTICS = "SEMANTICS"
    AESTHETICS = "AESTHETICS"


class RequiredMotionMode(str, Enum):
    NONE = "NONE"
    STATIC_POSE = "STATIC_POSE"
    FUNCTIONAL_MOTION = "FUNCTIONAL_MOTION"


# ---------------------------------------------------------------------------
# 3. Geometry, Inventory & Budget Primitives
# ---------------------------------------------------------------------------


class LDUBoxModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    xmin: int
    ymin: int
    zmin: int
    xmax: int
    ymax: int
    zmax: int

    @model_validator(mode="after")
    def _validate_bounds(self) -> "LDUBoxModel":
        if not (self.xmax > self.xmin and self.ymax > self.ymin and self.zmax > self.zmin):
            raise ValueError(
                f"Invalid LDUBoxModel bounds: ({self.xmin},{self.ymin},{self.zmin}) -> "
                f"({self.xmax},{self.ymax},{self.zmax})"
            )
        return self

    @property
    def volume_ldu3(self) -> int:
        return (self.xmax - self.xmin) * (self.ymax - self.ymin) * (self.zmax - self.zmin)


class JobBudget(BaseModel):
    """Unified hard resource budget across all candidate realizations, DSL patches, VQA calls & reseeds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_wall_clock_s: float = Field(default=120.0, gt=0.0, le=600.0)
    max_total_llm_vlm_calls: int = Field(default=8, ge=0, le=32)
    max_kernel_realizations: int = Field(default=9, ge=1, le=32)
    max_refinement_iterations: int = Field(
        default=3,
        ge=1,
        le=6,
        description="Total outer attempts (e.g., 3 = 1 initial attempt + up to 2 refinements).",
    )
    max_dsl_compile_repairs: int = Field(default=2, ge=0, le=5)
    max_route_b_reseeds: int = Field(default=1, ge=0, le=3)
    max_remote_cost_usd: float = Field(default=0.25, ge=0.0, le=10.0)


class InventoryInputSnapshot(BaseModel):
    """Input inventory specification with explicit stock & alias-substitution semantics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["FINITE_COLORED", "FINITE_SHAPE_ONLY", "OPEN_CATALOG"] = "OPEN_CATALOG"
    format_kind: Literal["DICT", "LDR_MPD", "REBRICKABLE_CSV", "BRICKLINK_XML", "PRESET_SET"] = "DICT"
    preset_id: Optional[str] = None
    raw_payload: Optional[str] = None
    colored_counts: Dict[str, int] = Field(
        default_factory=dict,
        description="Map of 'part_id:ldraw_color_id' -> non-negative integer count.",
    )
    shape_counts: Dict[str, int] = Field(default_factory=dict)
    is_total_stock: bool = Field(
        default=True,
        description="True if counts represent total owned stock (subtract retained scene bricks); "
        "False if counts already represent net remaining available stock.",
    )
    allow_mold_alias_substitution: bool = Field(
        default=False,
        description="If False, printed/variant part IDs are NOT silently substituted with canonical molds.",
    )
    allow_hidden_color_substitution: bool = True
    allow_same_footprint_split: bool = True
    exclude_spares: bool = True

    def canonical_dict(self) -> Dict[str, Any]:
        return {
            "allow_hidden_color_substitution": bool(self.allow_hidden_color_substitution),
            "allow_mold_alias_substitution": bool(self.allow_mold_alias_substitution),
            "allow_same_footprint_split": bool(self.allow_same_footprint_split),
            "colored_counts": {str(k): int(self.colored_counts[k]) for k in sorted(self.colored_counts.keys())},
            "exclude_spares": bool(self.exclude_spares),
            "format_kind": str(self.format_kind),
            "is_total_stock": bool(self.is_total_stock),
            "mode": str(self.mode),
            "preset_id": self.preset_id if self.preset_id is not None else None,
            "raw_payload": self.raw_payload if self.raw_payload is not None else None,
            "shape_counts": {str(k): int(self.shape_counts[k]) for k in sorted(self.shape_counts.keys())},
        }

    def canonical_json(self) -> str:
        return json.dumps(self.canonical_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class InventoryLedgerReport(BaseModel):
    """Conserved 5-bucket inventory accounting report (FR-1 & FR-5)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: str
    is_total_stock: bool
    supplied: Dict[str, int]
    usable_under_policy: Dict[str, int]
    reserved: Dict[str, int]
    used: Dict[str, int]
    remaining: Dict[str, int]
    policy_excluded_items: Dict[str, str] = Field(default_factory=dict)
    unknown_or_sticker_items: Dict[str, int] = Field(default_factory=dict)
    open_catalog_retail_caveat: Optional[str] = None

    @property
    def has_overrun(self) -> bool:
        if self.mode == "OPEN_CATALOG":
            return False
        for k, u in self.used.items():
            avail = self.usable_under_policy.get(k, 0)
            if u > avail:
                return True
        return any(v < 0 for v in self.remaining.values())

    @property
    def is_conserved(self) -> bool:
        if self.mode == "OPEN_CATALOG":
            return True
        all_keys = set(self.usable_under_policy) | set(self.used) | set(self.remaining)
        for k in all_keys:
            if self.usable_under_policy.get(k, 0) - self.used.get(k, 0) != self.remaining.get(k, 0):
                return False
        return not self.has_overrun


# ---------------------------------------------------------------------------
# 4. Contract 1: `ArchitectRequest`
# ---------------------------------------------------------------------------


class EditScopeSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_submodel_instance_ids: Tuple[str, ...] = ()
    region_bounds_ldu: Optional[LDUBoxModel] = None
    imported_trace_policy: ImportedSceneTracePolicy = (
        ImportedSceneTracePolicy.FINAL_STATE_AND_DELTA_EQUILIBRIUM
    )


class ArchitectRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["2.0"] = "2.0"
    request_id: str = Field(min_length=4, max_length=128)
    scene_id: str = Field(default="default", min_length=1, max_length=128)
    text_prompt: Optional[str] = Field(default=None, max_length=MAX_PROMPT_CHARS)
    image_path: Optional[str] = None
    mesh_path: Optional[str] = None
    upload_id: Optional[str] = Field(default=None, max_length=128)
    existing_mpd_text: Optional[str] = Field(default=None, max_length=MAX_MPD_BYTES)
    instance_sidecar_json: Optional[Dict[str, Any]] = None
    base_scene_revision: Optional[str] = None
    edit_scope: Optional[EditScopeSpec] = None
    locked_instance_ids: Tuple[str, ...] = ()

    route_override: GenerationRoute = GenerationRoute.AUTO
    half_stud_policy: HalfStudPolicy = HalfStudPolicy.WHOLE_STUD_ONLY
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.TABLE_FRICTION_ONLY
    baseplate_in_bom: bool = True
    required_cert_profile: CertificationProfile = CertificationProfile.CERT_CORE_STATIC_BUILD

    inventory_snapshot: InventoryInputSnapshot = Field(default_factory=InventoryInputSnapshot)
    catalog_license_policy: CatalogLicensePolicy = CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG
    model_license_policy: ModelLicensePolicy = ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT
    locality_policy: LocalityPolicy = LocalityPolicy.LOCAL_ONLY

    enable_material_translucency: bool = False
    scale_preset: Literal["AUTO", "MINI", "CALIBRATED", "MAX_HOLLOW_SHELL", "MEGASTRUCTURE"] = "AUTO"
    surface_style: Literal["CLASSIC_STUDDED", "SMOOTH_STUDLESS"] = "CLASSIC_STUDDED"
    edit_mode: Literal["ADD_OR_REPROMPT", "REPAIR_STABILIZE"] = "ADD_OR_REPROMPT"
    accepted_archetype_override: Optional[str] = Field(
        default=None,
        description="Explicitly chosen procedural archetype ID validated against SUPPORTED_PROCEDURAL_ARCHETYPE_IDS.",
    )
    accept_static_pose_substitute: bool = Field(
        default=False,
        description="Explicitly accept a static pose build (`CERTIFIED_PARTIAL`) when prompt requests functional motion.",
    )
    image_base64: Optional[str] = Field(default=None, max_length=25_000_000)
    user_up_axis_override: Optional[Literal["+Z", "-Z", "+Y", "-Y", "+X", "-X"]] = None
    deterministic_seed: int = 42
    budget: JobBudget = Field(default_factory=JobBudget)

    @model_validator(mode="after")
    def _validate_modality_presence(self) -> "ArchitectRequest":
        if self.accepted_archetype_override is not None:
            clean_ov = self.accepted_archetype_override.strip()
            if clean_ov not in SUPPORTED_PROCEDURAL_ARCHETYPE_IDS:
                raise ValueError(
                    f"Unknown accepted_archetype_override {self.accepted_archetype_override!r}; "
                    f"expected one of {list(SUPPORTED_PROCEDURAL_ARCHETYPE_IDS)}."
                )
        if not any(
            (
                self.text_prompt,
                self.accepted_archetype_override,
                self.image_path,
                self.image_base64,
                self.mesh_path,
                self.upload_id,
                self.existing_mpd_text,
            )
        ):
            raise ValueError(
                "ArchitectRequest requires at least one of text_prompt, accepted_archetype_override, "
                "image_path, image_base64, mesh_path, upload_id, or existing_mpd_text."
            )
        return self


# ---------------------------------------------------------------------------
# 5. Contract 2: `IntentSpec` & `IntentInterpretation` (`Phase Y1`)
# ---------------------------------------------------------------------------


class PredicateKind(str, Enum):
    TOWER_PROMINENCE_COUNT = "TOWER_PROMINENCE_COUNT"
    OPENING_PASSABILITY = "OPENING_PASSABILITY"
    ROOF_CLOSURE = "ROOF_CLOSURE"
    BRIDGE_DECK_CONTINUITY = "BRIDGE_DECK_CONTINUITY"
    SYMMETRY_AXIS = "SYMMETRY_AXIS"
    MIN_HEIGHT_COURSES = "MIN_HEIGHT_COURSES"
    BILATERAL_WINGSPAN_ASPECT = "BILATERAL_WINGSPAN_ASPECT"
    AFT_TAIL_EMPENNAGE = "AFT_TAIL_EMPENNAGE"
    COURTYARD_PERIMETER_ENCLOSURE = "COURTYARD_PERIMETER_ENCLOSURE"
    LONGITUDINAL_VEHICLE_ASPECT = "LONGITUDINAL_VEHICLE_ASPECT"
    STRUCTURAL_FOOTPRINT_ASPECT = "STRUCTURAL_FOOTPRINT_ASPECT"
    VISUAL_RECOGNIZABILITY = "VISUAL_RECOGNIZABILITY"


class IntentMatchStatus(str, Enum):
    EXACT_ARCHETYPE_MATCH = "EXACT_ARCHETYPE_MATCH"
    SYNONYM_ARCHETYPE_MATCH = "SYNONYM_ARCHETYPE_MATCH"
    EXPLICIT_ARCHETYPE_OVERRIDE = "EXPLICIT_ARCHETYPE_OVERRIDE"
    CONDITIONED_MEDIA_INPUT = "CONDITIONED_MEDIA_INPUT"
    ORGANIC_CONCEPT_ANCHOR = "ORGANIC_CONCEPT_ANCHOR"
    ORGANIC_TEXT_REQUIRES_MEDIA = "ORGANIC_TEXT_REQUIRES_MEDIA"
    IMPORTED_SCENE_EDIT = "IMPORTED_SCENE_EDIT"
    FUNCTIONAL_MOTION_UNSUPPORTED = "FUNCTIONAL_MOTION_UNSUPPORTED"
    UNSUPPORTED_SUBJECT = "UNSUPPORTED_SUBJECT"


class IntentEvidenceSource(str, Enum):
    LEXICAL_ARCHETYPE_TABLE = "LEXICAL_ARCHETYPE_TABLE"
    USER_ARCHETYPE_OVERRIDE = "USER_ARCHETYPE_OVERRIDE"
    UPLOADED_MESH = "UPLOADED_MESH"
    UPLOADED_PHOTO = "UPLOADED_PHOTO"
    ORGANIC_2D_3D_CONCEPT_ANCHOR = "ORGANIC_2D_3D_CONCEPT_ANCHOR"
    IMPORTED_MPD_ACTION = "IMPORTED_MPD_ACTION"
    NONE = "NONE"


class IntentInterpretation(BaseModel):
    """Unified interpretation persisted across preflight, router, synthesis, bundle & Inspect (`Phase Y1`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    raw_prompt: str = ""
    canonical_prompt_sha256: str = Field(min_length=64, max_length=64)
    match_status: IntentMatchStatus
    evidence_source: IntentEvidenceSource
    recognized_subject_span: Optional[str] = None
    accepted_archetype_id: Optional[str] = None
    executed_target_id: Optional[str] = None
    assumed_interpretation_summary: str = ""
    edit_action_summary: Optional[str] = None
    requested_motion: RequiredMotionMode = RequiredMotionMode.NONE
    accepted_static_interpretation: bool = False
    checked_requirements: Tuple[str, ...] = ()
    unchecked_modifiers: Tuple[str, ...] = ()
    proposed_alternatives: Tuple[str, ...] = ()

    def with_executed_target(self, executed_target_id: str) -> "IntentInterpretation":
        return self.model_copy(update={"executed_target_id": executed_target_id})

    def canonical_dict(self) -> Dict[str, Any]:
        return {
            "accepted_archetype_id": self.accepted_archetype_id,
            "accepted_static_interpretation": bool(self.accepted_static_interpretation),
            "assumed_interpretation_summary": self.assumed_interpretation_summary,
            "canonical_prompt_sha256": self.canonical_prompt_sha256,
            "checked_requirements": list(self.checked_requirements),
            "edit_action_summary": self.edit_action_summary,
            "evidence_source": self.evidence_source.value,
            "executed_target_id": self.executed_target_id,
            "match_status": self.match_status.value,
            "proposed_alternatives": list(self.proposed_alternatives),
            "raw_prompt": self.raw_prompt,
            "recognized_subject_span": self.recognized_subject_span,
            "requested_motion": self.requested_motion.value,
            "unchecked_modifiers": list(self.unchecked_modifiers),
        }

    def canonical_json(self) -> str:
        return json.dumps(self.canonical_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class DatAlignmentStatus(str, Enum):
    """Independent delivered-MPD `.dat` mesh & joint-seating verification status (`X1.1`, distinct from physical validation)."""

    VERIFIED_OFFICIAL_DAT_AND_JOINTS = "VERIFIED_OFFICIAL_DAT_AND_JOINTS"
    PARTIAL_DAT_COVERAGE = "PARTIAL_DAT_COVERAGE"
    BAD_DAT_SUBFILE = "BAD_DAT_SUBFILE"
    MISSING_DAT_LIBRARY = "MISSING_DAT_LIBRARY"
    DAT_FRAME_OR_JOINT_MISMATCH = "DAT_FRAME_OR_JOINT_MISMATCH"
    UNCHECKED = "UNCHECKED"


class BudgetExhaustionKind(str, Enum):
    """Distinguishes wall-clock timeout from candidate/refinement count exhaustion or memory ceiling (`X2.3`)."""

    WALL_CLOCK_TIMEOUT = "WALL_CLOCK_TIMEOUT"
    CANDIDATE_BUDGET_EXHAUSTED = "CANDIDATE_BUDGET_EXHAUSTED"
    REFINEMENT_BUDGET_EXHAUSTED = "REFINEMENT_BUDGET_EXHAUSTED"
    MEMORY_CEILING = "MEMORY_CEILING"


class SemanticPredicate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    predicate_id: str
    kind: PredicateKind
    is_hard: bool = True
    prompt_span: str = Field(description="Exact substring from user prompt justifying this predicate.")
    expected_int: Optional[int] = None
    min_width_ldu: Optional[int] = None
    min_height_ldu: Optional[int] = None
    target_region_role: Optional[str] = None
    vqa_question: Optional[str] = None


class IntentSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    subject_category: str
    selected_route: GenerationRoute
    capability_tier: CapabilityTier
    required_motion: RequiredMotionMode = RequiredMotionMode.NONE
    hard_predicates: Tuple[SemanticPredicate, ...] = ()
    editable_preferences: Dict[str, Any] = Field(default_factory=dict)
    macro_template_id: Optional[str] = None
    interpretation: Optional[IntentInterpretation] = None


# ---------------------------------------------------------------------------
# 6. Contract 3: `TargetBundle` (Acyclic MPD Tree != Physical Contact Graph)
# ---------------------------------------------------------------------------


class SubmodelDefinitionSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    definition_name: str
    is_pre_hollowed: bool = False
    semantic_role: str = "BODY"
    target_srgb: Tuple[int, int, int] = (160, 165, 169)


class SubmodelInstanceNode(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    submodel_instance_id: str
    definition_name: str
    parent_submodel_instance_id: Optional[str] = None
    world_offset_ldu: Tuple[int, int, int] = (0, 0, 0)
    rot_id: int = 0


class MPDSubmodelGraph(BaseModel):
    """Acyclic MPD definition-to-instance hierarchy for serialization & studio selection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    definitions: Tuple[SubmodelDefinitionSpec, ...]
    instances: Tuple[SubmodelInstanceNode, ...]

    @model_validator(mode="after")
    def _validate_acyclic_and_defined(self) -> "MPDSubmodelGraph":
        defs = {d.definition_name for d in self.definitions}
        by_id = {inst.submodel_instance_id: inst for inst in self.instances}
        if len(by_id) != len(self.instances):
            raise ValueError("Duplicate submodel_instance_id in MPDSubmodelGraph.")
        for inst in self.instances:
            if inst.definition_name not in defs:
                raise ValueError(f"Unknown definition_name {inst.definition_name!r}")
            seen = {inst.submodel_instance_id}
            cur = inst.parent_submodel_instance_id
            depth = 0
            while cur is not None:
                if cur not in by_id:
                    raise ValueError(f"Unknown parent_submodel_instance_id {cur!r}")
                if cur in seen or depth > MAX_MPD_RECURSION_DEPTH:
                    raise ValueError(f"Cycle or excessive depth in MPDSubmodelGraph at {cur!r}")
                seen.add(cur)
                cur = by_id[cur].parent_submodel_instance_id
                depth += 1
        return self


class AttachmentInterfaceSpec(BaseModel):
    """Physical mechanical contact contract (allows multi-parent bridging & cyclical structures)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_instance_id: str
    target_instance_id: str
    interface_box_ldu: LDUBoxModel
    connector_family: str = "STUD_TUBE"
    support_role: Literal["BEARING", "BRIDGING", "LATERAL_SNOT"] = "BEARING"
    min_mated_studs: int = 2
    suppress_studless_cap: bool = True


class LandmarkSlotSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    slot_id: str
    owner_instance_id: str
    role: str
    anchor_box_ldu: LDUBoxModel
    clearance_box_ldu: LDUBoxModel
    preferred_color_id: Optional[int] = None


class CameraRegistrationSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    projection_type: Literal["PERSPECTIVE", "ORTHOGRAPHIC"] = "ORTHOGRAPHIC"
    image_width_px: int = 512
    image_height_px: int = 512
    focal_px_or_ortho_scale: float = 1.0
    principal_point_px: Tuple[float, float] = (256.0, 256.0)
    crop_box_xyxy: Tuple[int, int, int, int] = (0, 0, 512, 512)
    norm_matrix_4x4: Tuple[Tuple[float, float, float, float], ...] = (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    upright_grounding_matrix_4x4: Tuple[Tuple[float, float, float, float], ...] = (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    view_dir_ldu: Tuple[float, float, float] = (0.0, 1.0, -0.25)
    grounding_confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ConditioningReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_watertight: bool = True
    removed_floater_components: int = 0
    repaired_holes: int = 0
    thickened_thin_regions: int = 0
    hausdorff_distortion_ratio: float = 0.0
    volume_distortion_ratio: float = 0.0
    passed_distortion_guard: bool = True


class TargetBundle(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle_id: str
    coordinate_frame: Literal["+Z_UP_INTEGER_LDU"] = "+Z_UP_INTEGER_LDU"
    bounds_ldu: LDUBoxModel
    surface_area_ldu2: float
    solid_envelope_volume_ldu3: int
    mpd_submodel_graph: MPDSubmodelGraph
    attachment_interfaces: Tuple[AttachmentInterfaceSpec, ...] = ()
    landmark_slots: Tuple[LandmarkSlotSpec, ...] = ()
    clearance_exclusions_ldu: Tuple[LDUBoxModel, ...] = ()
    semantic_region_roles: Dict[str, str] = Field(default_factory=dict)
    camera_registration: Optional[CameraRegistrationSpec] = None
    conditioning_report: ConditioningReport = Field(default_factory=ConditioningReport)
    geometry_sha256: str


# ---------------------------------------------------------------------------
# 7. Contracts 4, 5 & 6: `CandidatePlan`, `CandidateResult`, `ArchitectResult`
# ---------------------------------------------------------------------------


class CandidatePlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    plan_id: str
    hypothesis_tag: str
    target_bundle_sha256: str
    scale_xy: float = 1.0
    scale_z: float = 1.0
    quantized_dims_studs_plates: Tuple[int, int, int]
    hollow_shell_enabled: bool = False
    wall_thickness_studs: int = 1
    diaphragm_pitch_studs: int = 6
    is_pre_hollowed: bool = False
    estimated_required_envelope_ldu3: int
    reserved_counts: Dict[str, int] = Field(default_factory=dict)
    seed: int = 42

    def candidate_hash(self) -> str:
        payload = {
            "target_bundle_sha256": self.target_bundle_sha256,
            "dims": self.quantized_dims_studs_plates,
            "hollow": self.hollow_shell_enabled,
            "wall": self.wall_thickness_studs,
            "pitch": self.diaphragm_pitch_studs,
            "hypothesis": self.hypothesis_tag,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class PredicateCheckResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    predicate_id: str
    is_hard: bool
    passed: bool
    verifier_source: Literal["DETERMINISTIC_GEOMETRY", "ADVISORY_VLM_VQA"]
    measured_value: Any = None
    reason: str = ""


class MeasurementAvailability(str, Enum):
    MEASURED = "MEASURED"
    UNAVAILABLE = "UNAVAILABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class VlmCritiqueStatus(str, Enum):
    MEASURED = "MEASURED"
    NOT_RUN = "NOT_RUN"
    UNAVAILABLE = "UNAVAILABLE"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"


class VisualCritiqueScores(BaseModel):
    """Per-family visual measurement & VLM critique observations (`Phase Y2`, zero synthetic `0.85` defaults)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Family 1: 3D Target Volumetric & Crust Overlap (`5x5x6 LDU`)
    mesh_overlap_status: MeasurementAvailability = MeasurementAvailability.UNAVAILABLE
    mesh_overlap_source: Optional[str] = None
    target_volumetric_iou: Optional[float] = None
    exterior_crust_iou: Optional[float] = None

    # Family 2: 2D Target-Mesh Unlit Reprojection
    target_reprojection_status: MeasurementAvailability = MeasurementAvailability.UNAVAILABLE
    target_reprojection_source: Optional[str] = None
    target_reprojection_failure_reason: Optional[str] = None
    silhouette_iou_2d: Optional[float] = None
    silhouette_precision_2d: Optional[float] = None
    silhouette_recall_2d: Optional[float] = None
    visible_pixel_mean_delta_e00: Optional[float] = None

    # Family 3: 2D Source-Photo Reprojection (`Route B` photo workflows; `NOT_APPLICABLE` elsewhere)
    source_photo_status: MeasurementAvailability = MeasurementAvailability.NOT_APPLICABLE
    source_photo_source: Optional[str] = None
    source_photo_failure_reason: Optional[str] = None
    source_photo_silhouette_iou_2d: Optional[float] = None
    source_photo_mean_delta_e00: Optional[float] = None

    # Family 4: Advisory VLM Critique
    vlm_status: VlmCritiqueStatus = VlmCritiqueStatus.NOT_RUN
    vlm_evaluated: bool = False
    vlm_failure_reason: Optional[str] = None
    vqa_advisory_score: Optional[float] = None
    vqa_patch_hint: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _infer_legacy_explicit_numeric_statuses(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "mesh_overlap_status" not in out and (
            out.get("target_volumetric_iou") is not None or out.get("exterior_crust_iou") is not None
        ):
            out["mesh_overlap_status"] = MeasurementAvailability.MEASURED.value
        if "target_reprojection_status" not in out and out.get("silhouette_iou_2d") is not None:
            out["target_reprojection_status"] = MeasurementAvailability.MEASURED.value
        if "source_photo_status" not in out and out.get("source_photo_silhouette_iou_2d") is not None:
            out["source_photo_status"] = MeasurementAvailability.MEASURED.value
        if "vlm_status" not in out and out.get("vlm_evaluated") is True and out.get("vqa_advisory_score") is not None:
            out["vlm_status"] = VlmCritiqueStatus.MEASURED.value
        return out


class TargetFidelityMode(str, Enum):
    REPLAYABLE_PROCEDURAL_DSL = "REPLAYABLE_PROCEDURAL_DSL"
    RECORDED_MEDIA_CONDITIONED = "RECORDED_MEDIA_CONDITIONED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class TransformationSource(str, Enum):
    AS_REQUESTED = "AS_REQUESTED"
    USER_ACCEPTED_PRESET = "USER_ACCEPTED_PRESET"
    AUTOMATIC_ENVELOPE_DOWNSCALE = "AUTOMATIC_ENVELOPE_DOWNSCALE"
    AUTOMATIC_HOLLOW_SHELL_FALLBACK = "AUTOMATIC_HOLLOW_SHELL_FALLBACK"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class TargetFidelityRecord(BaseModel):
    """Persisted target-fidelity specification kept strictly separate from the mechanical certificate (`Phase Y3`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fidelity_mode: TargetFidelityMode
    delivered_mpd_sha256: str = Field(min_length=64, max_length=64)
    target_identifier: str = ""
    coordinate_convention: Dict[str, Any] = Field(default_factory=dict)
    caller_target_spec: Dict[str, Any] = Field(default_factory=dict)
    winning_candidate_transformation: Dict[str, Any] = Field(default_factory=dict)
    replay_recipe_dsl_json: Optional[str] = None
    overlap_threshold_policy: Dict[str, float] = Field(default_factory=dict)
    visual_scores: VisualCritiqueScores = Field(default_factory=VisualCritiqueScores)

    def canonical_dict(self) -> Dict[str, Any]:
        return {
            "caller_target_spec": self.caller_target_spec,
            "coordinate_convention": self.coordinate_convention,
            "delivered_mpd_sha256": self.delivered_mpd_sha256,
            "fidelity_mode": self.fidelity_mode.value,
            "overlap_threshold_policy": {
                str(k): round(float(self.overlap_threshold_policy[k]), 6)
                for k in sorted(self.overlap_threshold_policy.keys())
            },
            "replay_recipe_dsl_json": self.replay_recipe_dsl_json,
            "target_identifier": self.target_identifier,
            "visual_scores": self.visual_scores.model_dump(mode="json"),
            "winning_candidate_transformation": self.winning_candidate_transformation,
        }

    def canonical_json(self) -> str:
        return json.dumps(self.canonical_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()


class SuggestedPartAddition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    part_id: str
    color_id: int
    suggested_quantity: int
    reason: str


class CandidateResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    plan_id: str
    candidate_hash: str
    cert_profile: CertificationProfile
    cert_profile_passed: bool
    mandatory_cert_statuses: Dict[str, str]
    inventory_ledger: InventoryLedgerReport
    predicate_results: Tuple[PredicateCheckResult, ...] = ()
    hard_predicate_pass_fraction: Optional[float] = None
    predicates_evaluated_count: int = 0
    predicate_applicability: Literal["EVALUATED", "NOT_APPLICABLE", "UNRUNNABLE"] = "NOT_APPLICABLE"
    visual_scores: VisualCritiqueScores = Field(default_factory=VisualCritiqueScores)
    target_fidelity: Optional[TargetFidelityRecord] = None
    useful_volume_ldu3: int = 0
    num_parts_placed: int = 0
    safety_margin: float = 0.0
    failure_root_cause: Optional[FailureRootCause] = None
    exhausted_molds: Tuple[str, ...] = ()
    heuristic_suggested_additions: Tuple[SuggestedPartAddition, ...] = ()
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    dat_alignment_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    landmark_substitutions_or_omissions: Tuple[str, ...] = ()
    quarantined_kit_molds_skipped: Tuple[str, ...] = ()
    requested_dims_studs_plates: Optional[Tuple[int, int, int]] = None
    achieved_dims_studs_plates: Optional[Tuple[int, int, int]] = None
    mpd_text: Optional[str] = None
    certificate_json: Optional[Dict[str, Any]] = None
    instance_sidecar_json: Optional[Dict[str, Any]] = None
    stage_timings_ms: Dict[str, float] = Field(default_factory=dict)
    _execution_trace: Any = PrivateAttr(default=None)

    @model_validator(mode="before")
    @classmethod
    def _normalize_predicate_applicability(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        preds = out.get("predicate_results") or ()
        if "predicates_evaluated_count" not in out:
            out["predicates_evaluated_count"] = len(preds)
        if "predicate_applicability" not in out:
            if out.get("hard_predicate_pass_fraction") is not None or len(preds) > 0:
                out["predicate_applicability"] = "EVALUATED"
            else:
                out["predicate_applicability"] = "NOT_APPLICABLE"
        return out

    def lexicographic_key(self) -> Tuple[int, Tuple[int, float], int, float, int, float, str]:
        """
        Deterministic lexicographic rank key (`Phase Y2` monotone missing-evidence policy):
          (1) `cert_ok`: Required Certification Profile & inventory conservation passed (`1` > `0`),
          (2) `pred_rank`: `(1, fraction)` when evaluated, `(1, 1.0)` when `NOT_APPLICABLE` (promptless media/edit), `(0, 0.0)` if unrunnable,
          (3) `visual_avail_rank`: `1` if 2D visual reprojection is `MEASURED`, `0` if `UNAVAILABLE` / `NOT_APPLICABLE`,
          (4) `geom_score`: `0.0`-safe perceptual/geometric quality (never synthesizes `0.85` on failure),
          (5) Useful target scale (`LDU^3`),
          (6) Mechanical safety margin,
          (7) Deterministic hash tie-breaker.
        """
        cert_ok = 1 if (self.cert_profile_passed and self.inventory_ledger.is_conserved) else 0

        if self.predicate_applicability == "UNRUNNABLE":
            pred_rank = (0, 0.0)
        elif self.hard_predicate_pass_fraction is not None:
            pred_rank = (1, round(float(self.hard_predicate_pass_fraction), 6))
        elif self.predicate_applicability == "NOT_APPLICABLE" and len(self.predicate_results) == 0:
            pred_rank = (1, 1.0)
        else:
            pred_rank = (0, 0.0)

        vs = self.visual_scores
        has_2d_meas = (
            (vs.target_reprojection_status == MeasurementAvailability.MEASURED and vs.silhouette_iou_2d is not None)
            or (vs.source_photo_status == MeasurementAvailability.MEASURED and vs.source_photo_silhouette_iou_2d is not None)
        )
        visual_avail_rank = 1 if has_2d_meas else 0

        sil_2d = (
            float(vs.source_photo_silhouette_iou_2d)
            if (vs.source_photo_status == MeasurementAvailability.MEASURED and vs.source_photo_silhouette_iou_2d is not None)
            else (
                float(vs.silhouette_iou_2d)
                if (vs.target_reprojection_status == MeasurementAvailability.MEASURED and vs.silhouette_iou_2d is not None)
                else None
            )
        )
        if vs.vlm_evaluated and vs.vqa_advisory_score is not None:
            percep_2d = max(sil_2d, float(vs.vqa_advisory_score)) if sil_2d is not None else float(vs.vqa_advisory_score)
        else:
            percep_2d = sil_2d if sil_2d is not None else 0.0

        crust = float(vs.exterior_crust_iou) if vs.exterior_crust_iou is not None else 0.0
        vol_iou = float(vs.target_volumetric_iou) if vs.target_volumetric_iou is not None else 0.0
        de00 = (
            float(vs.source_photo_mean_delta_e00)
            if (vs.source_photo_status == MeasurementAvailability.MEASURED and vs.source_photo_mean_delta_e00 is not None)
            else (
                float(vs.visible_pixel_mean_delta_e00)
                if (vs.target_reprojection_status == MeasurementAvailability.MEASURED and vs.visible_pixel_mean_delta_e00 is not None)
                else 0.0
            )
        )
        geom_score = (
            0.55 * max(crust, vol_iou)
            + 0.25 * percep_2d
            - 0.20 * min(1.0, max(0.0, de00) / 25.0)
        )
        return (
            cert_ok,
            pred_rank,
            visual_avail_rank,
            round(float(geom_score), 6),
            int(self.useful_volume_ldu3),
            round(float(self.safety_margin), 6),
            self.candidate_hash,
        )


class ImportedEditKind(str, Enum):
    FRONTIER_ADDITION = "FRONTIER_ADDITION"
    SUBMODEL_REPLACEMENT = "SUBMODEL_REPLACEMENT"
    STRUCTURAL_REPAIR = "STRUCTURAL_REPAIR"


class ImportedEditEvidence(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    edit_kind: ImportedEditKind
    before_mpd_text: str
    before_mpd_sha256: str
    retained_instance_ids: Tuple[str, ...] = ()
    removed_instance_ids: Tuple[str, ...] = ()
    added_instance_ids: Tuple[str, ...] = ()
    delta_tb_iid_steps: Tuple[Tuple[int, ...], ...] = ()


class VerifiedConstraintContext(BaseModel):
    """Canonical hash-bound constraint envelope shared across gate, bundles, coordinator & CLI (`W1.1`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    context_version: Literal["1.0"] = "1.0"
    inventory_input_snapshot: InventoryInputSnapshot = Field(default_factory=InventoryInputSnapshot)
    foundation_policy: FoundationPolicySpec = FoundationPolicySpec.TABLE_FRICTION_ONLY
    baseplate_in_bom: bool = True
    catalog_license_policy: CatalogLicensePolicy = CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG
    model_license_policy: ModelLicensePolicy = ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT
    locked_instance_ids: Tuple[str, ...] = ()
    before_mpd_sha256: Optional[str] = None
    edit_kind: Optional[ImportedEditKind] = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_locks(cls, data: Any) -> Any:
        if isinstance(data, dict) and "locked_instance_ids" in data and data["locked_instance_ids"] is not None:
            norm = tuple(sorted({str(s).strip() for s in data["locked_instance_ids"] if str(s).strip()}))
            if tuple(data["locked_instance_ids"]) != norm:
                data = dict(data)
                data["locked_instance_ids"] = norm
        return data

    def canonical_dict(self) -> Dict[str, Any]:
        return {
            "baseplate_in_bom": bool(self.baseplate_in_bom),
            "before_mpd_sha256": self.before_mpd_sha256 if self.before_mpd_sha256 is not None else None,
            "catalog_license_policy": self.catalog_license_policy.value,
            "context_version": self.context_version,
            "edit_kind": self.edit_kind.value if self.edit_kind is not None else None,
            "foundation_policy": self.foundation_policy.value,
            "inventory_input_snapshot": self.inventory_input_snapshot.canonical_dict(),
            "locked_instance_ids": list(self.locked_instance_ids),
            "model_license_policy": self.model_license_policy.value,
        }

    def canonical_json(self) -> str:
        return json.dumps(self.canonical_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()

    def inventory_input_snapshot_sha256(self) -> str:
        return self.inventory_input_snapshot.sha256()

    @classmethod
    def from_request(
        cls,
        request: "ArchitectRequest",
        *,
        imported_edit_evidence: Optional[ImportedEditEvidence] = None,
    ) -> "VerifiedConstraintContext":
        return cls(
            inventory_input_snapshot=request.inventory_snapshot,
            foundation_policy=request.foundation_policy,
            baseplate_in_bom=request.baseplate_in_bom,
            catalog_license_policy=request.catalog_license_policy,
            model_license_policy=request.model_license_policy,
            locked_instance_ids=request.locked_instance_ids,
            before_mpd_sha256=(
                imported_edit_evidence.before_mpd_sha256 if imported_edit_evidence is not None else None
            ),
            edit_kind=(
                imported_edit_evidence.edit_kind if imported_edit_evidence is not None else None
            ),
        )

    @classmethod
    def result_fields_from_request(
        cls,
        request: "ArchitectRequest",
        *,
        imported_edit_evidence: Optional[ImportedEditEvidence] = None,
    ) -> Dict[str, Any]:
        ctx = cls.from_request(request, imported_edit_evidence=imported_edit_evidence)
        return {
            "constraint_context": ctx,
            "constraint_context_sha256": ctx.sha256(),
        }


class ProvenanceManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mpd_sha256: str
    sidecar_sha256: str = ""
    reparsed_bijection_sha256: str
    certificate_artifact_sha256: str
    inventory_snapshot_sha256: str
    inventory_input_snapshot_sha256: str = ""
    inventory_ledger_sha256: str = ""
    constraint_context_sha256: str = ""
    before_mpd_sha256: Optional[str] = None
    imported_edit_evidence_sha256: Optional[str] = None
    catalog_sha256: str
    ldconfig_sha256: str
    kernel_version: str
    certificate_schema_version: str
    catalog_license_policy: CatalogLicensePolicy
    model_license_policy: ModelLicensePolicy
    active_providers: Dict[str, str] = Field(default_factory=dict)
    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    physical_validation_status: str = "UNKNOWN"
    profile_non_claims: Tuple[str, ...] = ()


class ArchitectResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["2.0"] = "2.0"
    request_id: str
    job_id: str
    terminal_status: TerminalStatus
    stopping_reason: str
    infeasibility_domain: Optional[str] = None
    budget_exhaustion_kind: Optional[BudgetExhaustionKind] = None
    detached_artifact_available: bool = False
    new_scene_revision: Optional[str] = None

    cert_profile: CertificationProfile
    constraint_context: Optional[VerifiedConstraintContext] = None
    constraint_context_sha256: Optional[str] = None
    mpd_text: Optional[str] = None
    instance_sidecar_json: Optional[Dict[str, Any]] = None
    certificate_json: Optional[Dict[str, Any]] = None

    dat_alignment_status: DatAlignmentStatus = DatAlignmentStatus.UNCHECKED
    physical_validation_status: Literal["UNKNOWN"] = "UNKNOWN"
    dat_alignment_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    landmark_substitutions_or_omissions: Tuple[str, ...] = ()
    quarantined_kit_molds_skipped: Tuple[str, ...] = ()
    requested_dims_studs_plates: Optional[Tuple[int, int, int]] = None
    achieved_dims_studs_plates: Optional[Tuple[int, int, int]] = None

    achieved_predicates: Tuple[str, ...] = ()
    unmet_predicates: Tuple[str, ...] = ()
    intent_interpretation: Optional[IntentInterpretation] = None
    target_fidelity: Optional[TargetFidelityRecord] = None
    visual_scores: Optional[VisualCritiqueScores] = None
    inventory_ledger: Optional[InventoryLedgerReport] = None
    heuristic_suggested_additions: Tuple[SuggestedPartAddition, ...] = ()
    shortfall_optimization_objective: str = "heuristic_unconstrained_slack_diff (not proven minimum)"
    provenance_manifest: Optional[ProvenanceManifest] = None
    imported_edit_evidence: Optional[ImportedEditEvidence] = None
    active_providers: Dict[str, str] = Field(default_factory=dict)
    provider_selection_diagnostics: Dict[str, Any] = Field(default_factory=dict)
    vlm_evaluated: bool = False
    human_recognition_status: Literal["UNMEASURED"] = "UNMEASURED"
    core_skin_exposure_map: Dict[str, str] = Field(default_factory=dict)
    camera_registration: Optional[CameraRegistrationSpec] = None
    reprojection_metrics: Dict[str, float] = Field(default_factory=dict)

    candidates_evaluated: int = 0
    refinement_iterations_used: int = 0
    llm_vlm_calls_used: int = 0
    is_cold_start: bool = False
    peak_phys_footprint_mb: float = 0.0
    stage_timings_ms: Dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_certified_constraint_context(self) -> "ArchitectResult":
        if self.terminal_status in (TerminalStatus.SUCCEEDED, TerminalStatus.CERTIFIED_PARTIAL):
            if self.constraint_context is None or not self.constraint_context_sha256:
                raise ValueError(
                    "Certified ArchitectResult (SUCCEEDED / CERTIFIED_PARTIAL) requires non-null "
                    "constraint_context and constraint_context_sha256."
                )
            expected_sha = self.constraint_context.sha256()
            if self.constraint_context_sha256 != expected_sha:
                raise ValueError(
                    f"ArchitectResult constraint_context_sha256 mismatch: "
                    f"{self.constraint_context_sha256!r} != {expected_sha!r}"
                )
        elif self.constraint_context is not None and self.constraint_context_sha256:
            expected_sha = self.constraint_context.sha256()
            if self.constraint_context_sha256 != expected_sha:
                raise ValueError(
                    f"ArchitectResult constraint_context_sha256 mismatch: "
                    f"{self.constraint_context_sha256!r} != {expected_sha!r}"
                )
        return self



def default_mixer_data_dir() -> Path:
    """
    Portable external data custody root (`F18`, zero hardcoded user paths):
      1. `AI_LDRAW_MIXER_DATA_DIR` or `MIXER_DATA_DIR` environment variable,
      2. `~/data/ai-ldraw-mixer` if already provisioned on the workstation,
      3. `~/Library/Application Support/ai-ldraw-mixer` (macOS) if provisioned,
      4. `~/.local/share/ai-ldraw-mixer` / `~/.cache/ai-ldraw-mixer`.
    """
    for env_key in ("AI_LDRAW_MIXER_DATA_DIR", "MIXER_DATA_DIR"):
        env_dir = os.environ.get(env_key)
        if env_dir:
            return Path(env_dir)
    if os.environ.get("VERCEL") == "1" or os.environ.get("MIXER_PUBLIC_DEMO") == "1":
        import tempfile

        return Path(tempfile.gettempdir()) / "ai-ldraw-mixer"
    home_data = Path.home() / "data" / "ai-ldraw-mixer"
    if home_data.is_dir():
        return home_data
    mac_app_support = Path.home() / "Library" / "Application Support" / "ai-ldraw-mixer"
    if mac_app_support.is_dir():
        return mac_app_support
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "ai-ldraw-mixer"
    if xdg_data.is_dir():
        return xdg_data
    return Path.home() / ".cache" / "ai-ldraw-mixer"



def resolve_local_hf_snapshot(
    repo_id: str,
    required_revision: Optional[str] = None,
    expected_config_sha256: Optional[str] = None,
) -> Optional[Path]:
    """
    Resolve a locally cached Hugging Face snapshot directory under `default_mixer_data_dir()/models/hub`.
    When `required_revision` (40-char commit SHA) is provided, ONLY that exact snapshot directory is
    accepted (never `sorted()[-1]`, `F17`). When `expected_config_sha256` is provided, verifies the
    SHA-256 digest of `config.json` before returning!
    """
    import hashlib

    slug = "models--" + repo_id.replace("/", "--")
    snaps_dir = default_mixer_data_dir() / "models" / "hub" / slug / "snapshots"
    if not snaps_dir.is_dir():
        return None
    if required_revision and required_revision != "main":
        cand = snaps_dir / required_revision
        if not cand.is_dir():
            return None
        chosen = cand
    else:
        snaps = sorted([p for p in snaps_dir.iterdir() if p.is_dir()])
        if not snaps:
            return None
        chosen = snaps[-1]

    if expected_config_sha256:
        cfg_file = chosen / "config.json"
        if not cfg_file.is_file():
            return None
        actual_sha = hashlib.sha256(cfg_file.read_bytes()).hexdigest()
        if actual_sha.lower() != expected_config_sha256.lower():
            return None
    return chosen
