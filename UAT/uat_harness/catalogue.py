"""
Versioned UAT Scenario Catalogue Loader, Selector Validation, Planned Matrix Expander,
and Guided Artifact Role Validator (`UAT/uat_harness/catalogue.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

UAT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CATALOGUE_PATH = UAT_DIR / "catalogue" / "scenarios.v1.json"
V2_CATALOGUE_PATH = UAT_DIR / "catalogue" / "scenarios.v2.json"

KNOWN_FINDING_IDS: Tuple[str, ...] = tuple(f"UAT-{i:03d}" for i in range(1, 14))


# Canonical mapping from legacy `UAT-NNN` finding IDs to primary automated scenario in `run_uat_26nov_matrix.py`
LEGACY_MATRIX_FINDING_PRIMARY_SCENARIO: Dict[str, str] = {
    "UAT-013": "save.switch-document-during-write",
    "UAT-010": "save.rejected-open-clean-and-dirty",
    "UAT-003": "restart.starter-sync-409-and-competing-writer",
    "UAT-011": "save.dirty-refresh-and-guard",
    "UAT-012": "recovery.auth-valid-and-invalid-first",
    "UAT-001": "airplane.generate-bundle-reopen",
    "UAT-006": "recovery.poll-drop-and-cold-offline",
    "UAT-004": "kit.preset-400-custom-csv-and-xml-lots",
    "UAT-008": "kit.preset-400-custom-csv-and-xml-lots",
    "UAT-005": "reference.teapot-paired-and-second-silhouette",
    "UAT-002": "recovery.castle-kit-and-acyclic-budget-ladder",
    "UAT-009": "recovery.gearbox-motion-refusal-vs-static-stl",
    "UAT-007": "recognition.stimulus-chirality-and-pack-hygiene",
}


class UnknownUATIdentifierError(ValueError):
    """Raised when a caller requests an unknown scenario ID, starter card, or UAT-NNN finding ID."""


class DuplicateCellKeyError(ValueError):
    """Raised when a planned execution matrix contains duplicate CellKeys."""


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    starter_card: Optional[str]
    priority: str
    title: str
    prerequisite: str
    user_action: str
    required_assertions: Tuple[str, ...]
    allowed_terminal_outcomes: Tuple[str, ...]
    applicable_environments: Tuple[str, ...]
    default_evidence_method: str
    evidence_method_by_browser: Dict[str, str]
    profiles: Tuple[str, ...]
    mandatory_artifact_roles: Tuple[str, ...]
    requires_human_review: bool
    responsible_reviewer_role: str
    related_findings: Tuple[str, ...]

    def evidence_method_for_browser(self, browser_family: str) -> str:
        return self.evidence_method_by_browser.get(browser_family, self.default_evidence_method)


@dataclass(frozen=True)
class ScenarioCatalogue:
    catalogue_version: str
    updated_date: str
    profiles: Dict[str, Dict[str, Any]]
    guided_card_roles: Dict[str, Tuple[str, ...]]
    scenarios: Tuple[ScenarioSpec, ...]
    by_id: Dict[str, ScenarioSpec]
    by_finding: Dict[str, Tuple[ScenarioSpec, ...]]
    by_starter_card: Dict[str, Tuple[ScenarioSpec, ...]]

    def resolve_requested_selectors(self, selectors: Sequence[str]) -> List[ScenarioSpec]:
        """
        Resolve a list of scenario IDs (`save.switch-document-during-write`), finding IDs (`UAT-013`),
        or starter card names (`open`, `kit`), rejecting any unknown token immediately!
        """
        if not selectors:
            raise UnknownUATIdentifierError("Empty selector list provided; specify at least one valid scenario or finding ID.")
        resolved: List[ScenarioSpec] = []
        seen: set[str] = set()
        unknown: List[str] = []
        for raw_tok in selectors:
            tok = str(raw_tok).strip()
            if not tok:
                unknown.append(raw_tok)
                continue
            if tok in self.by_id:
                sc = self.by_id[tok]
                if sc.scenario_id not in seen:
                    seen.add(sc.scenario_id)
                    resolved.append(sc)
                continue
            upper_tok = tok.upper()
            if upper_tok in self.by_finding:
                for sc in self.by_finding[upper_tok]:
                    if sc.scenario_id not in seen:
                        seen.add(sc.scenario_id)
                        resolved.append(sc)
                continue
            low_tok = tok.lower()
            if low_tok in self.by_starter_card:
                for sc in self.by_starter_card[low_tok]:
                    if sc.scenario_id not in seen:
                        seen.add(sc.scenario_id)
                        resolved.append(sc)
                continue
            unknown.append(raw_tok)
        if unknown:
            raise UnknownUATIdentifierError(
                f"Unrecognized UAT scenario/finding selector(s): {unknown!r}. "
                f"Known findings: {list(KNOWN_FINDING_IDS)}; known scenarios: {sorted(self.by_id.keys())}."
            )
        return resolved

    def validate_finding_subset_ids(self, subset_ids: Optional[Sequence[str]]) -> Optional[Tuple[str, ...]]:
        """Validate `--subset` IDs for `run_uat_26nov_matrix.py`, failing closed on unknown or empty IDs."""
        if subset_ids is None:
            return None
        if len(subset_ids) == 0:
            raise UnknownUATIdentifierError("Empty --subset provided; omit --subset for full matrix or pass valid IDs.")
        normalized: List[str] = []
        unknown: List[str] = []
        seen: set[str] = set()
        for raw_id in subset_ids:
            tok = str(raw_id).strip()
            up = tok.upper()
            if up in KNOWN_FINDING_IDS:
                if up not in seen:
                    seen.add(up)
                    normalized.append(up)
            elif tok in self.by_id:
                if tok not in seen:
                    seen.add(tok)
                    normalized.append(tok)
            else:
                unknown.append(raw_id)
        if unknown:
            raise UnknownUATIdentifierError(
                f"Unknown UAT subset identifier(s): {unknown!r}. Valid finding IDs are {list(KNOWN_FINDING_IDS)}."
            )
        return tuple(normalized)

    def matrix_subset(self, selectors: Optional[Sequence[str]]) -> Optional[List[ScenarioSpec]]:
        tokens = self.validate_finding_subset_ids(selectors)
        if tokens is None:
            return None
        ids = dict.fromkeys(LEGACY_MATRIX_FINDING_PRIMARY_SCENARIO.get(token, token) for token in tokens)
        return [self.by_id[sid] for sid in ids]

    def scenarios_for_profile(self, profile: str) -> List[ScenarioSpec]:
        if profile == "all_release":
            return list(self.scenarios)
        if profile not in self.profiles:
            raise UnknownUATIdentifierError(
                f"Unknown UAT execution profile {profile!r}; expected one of {sorted(self.profiles.keys()) + ['all_release']}."
            )
        return [s for s in self.scenarios if profile in s.profiles]


def load_scenario_catalogue(path: Path = DEFAULT_CATALOGUE_PATH) -> ScenarioCatalogue:
    raw = json.loads(path.read_text(encoding="utf-8"))
    specs: List[ScenarioSpec] = []
    by_id: Dict[str, ScenarioSpec] = {}
    by_finding_lists: Dict[str, List[ScenarioSpec]] = {fid: [] for fid in KNOWN_FINDING_IDS}
    by_card_lists: Dict[str, List[ScenarioSpec]] = {}

    for item in raw.get("scenarios", []):
        sid = str(item["scenario_id"])
        if sid in by_id:
            raise ValueError(f"Duplicate scenario_id in catalogue: {sid}")
        spec = ScenarioSpec(
            scenario_id=sid,
            starter_card=item.get("starter_card"),
            priority=str(item["priority"]),
            title=str(item["title"]),
            prerequisite=str(item["prerequisite"]),
            user_action=str(item["user_action"]),
            required_assertions=tuple(str(x) for x in item.get("required_assertions", [])),
            allowed_terminal_outcomes=tuple(str(x) for x in item.get("allowed_terminal_outcomes", [])),
            applicable_environments=tuple(str(x) for x in item.get("applicable_environments", [])),
            default_evidence_method=str(item["default_evidence_method"]),
            evidence_method_by_browser=dict(item.get("default_evidence_method_by_browser") or {}),
            profiles=tuple(str(x) for x in item.get("profiles", [])),
            mandatory_artifact_roles=tuple(str(x) for x in item.get("mandatory_artifact_roles", [])),
            requires_human_review=bool(item.get("requires_human_review", False)),
            responsible_reviewer_role=str(item["responsible_reviewer_role"]),
            related_findings=tuple(str(x) for x in item.get("related_findings", [])),
        )
        specs.append(spec)
        by_id[sid] = spec
        for fid in spec.related_findings:
            by_finding_lists.setdefault(fid, []).append(spec)
        if spec.starter_card:
            by_card_lists.setdefault(spec.starter_card, []).append(spec)

    guided_roles = {
        str(k): tuple(str(r) for r in v) for k, v in (raw.get("guided_card_roles") or {}).items()
    }
    return ScenarioCatalogue(
        catalogue_version=str(raw["catalogue_version"]),
        updated_date=str(raw["updated_date"]),
        profiles=dict(raw.get("profiles") or {}),
        guided_card_roles=guided_roles,
        scenarios=tuple(specs),
        by_id=by_id,
        by_finding={k: tuple(v) for k, v in by_finding_lists.items() if v},
        by_starter_card={k: tuple(v) for k, v in by_card_lists.items()},
    )


def infer_guided_artifact_role(path: Path, explicit_role: Optional[str] = None) -> str:
    if explicit_role:
        return explicit_role.strip()
    name = path.name.lower()
    suffix = path.suffix.lower()
    if name.endswith(".md") and any(
        tok in name for tok in ("worksheet", "observation", "checklist", "picker", "deployed", "note")
    ):
        return "worksheet"
    if suffix == ".md":
        return "worksheet"
    if suffix in (".xml", ".csv") or name.endswith(".mixer.zip") or suffix == ".zip":
        return "exported_bom_or_bundle"
    if suffix in (".mpd", ".ldr"):
        return "visual_or_saved_model"
    if suffix in (".png", ".jpg", ".jpeg", ".webp"):
        return "screenshot"
    if suffix in (".json", ".jsonl"):
        return "study_log"
    return "attachment"


def validate_guided_evidence_roles(
    scenario: str,
    evidence_paths: Iterable[Path],
    explicit_roles: Optional[Dict[str, Path]] = None,
    catalogue: Optional[ScenarioCatalogue] = None,
) -> Tuple[bool, List[str], List[Tuple[str, Path]]]:
    """
    Validate mandatory artifact roles before closing a guided (`manual` / `finish`) task (`P1` finding #8).
    Allows `visual_or_saved_model` to be satisfied by a screenshot (`.png`), saved `.mpd`/`.ldr`, or `.mixer.zip`.
    """
    cat = catalogue or load_scenario_catalogue()
    required_roles = list(cat.guided_card_roles.get(scenario, ("worksheet",)))
    assigned: List[Tuple[str, Path]] = []
    seen_paths: set[Path] = set()

    if explicit_roles:
        for role_name, p in explicit_roles.items():
            rp = p.resolve()
            assigned.append((role_name, rp))
            seen_paths.add(rp)

    for p in evidence_paths:
        rp = p.resolve()
        if rp in seen_paths:
            continue
        assigned.append((infer_guided_artifact_role(p), p))
        seen_paths.add(rp)

    observed_roles = {r for r, _ in assigned}
    missing: List[str] = []
    for req in required_roles:
        if req in observed_roles:
            continue
        if req == "visual_or_saved_model" and (
            "screenshot" in observed_roles or "exported_bom_or_bundle" in observed_roles
        ):
            continue
        missing.append(req)
    return len(missing) == 0, missing, assigned


def render_catalogue_markdown_table(catalogue: Optional[ScenarioCatalogue] = None) -> str:
    cat = catalogue or load_scenario_catalogue()
    lines = [
        "| Scenario ID | Priority | Starter Card | Profiles | Evidence Method | Findings | Reviewer |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for sc in cat.scenarios:
        card = f"`{sc.starter_card}`" if sc.starter_card else "—"
        profs = ", ".join(f"`{p}`" for p in sc.profiles)
        fids = ", ".join(f"`{f}`" for f in sc.related_findings) if sc.related_findings else "—"
        lines.append(
            f"| `{sc.scenario_id}` | {sc.priority} | {card} | {profs} | `{sc.default_evidence_method}` | {fids} | {sc.responsible_reviewer_role} |"
        )
    return "\n".join(lines) + "\n"
