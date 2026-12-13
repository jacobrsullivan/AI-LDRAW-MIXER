"""Record operator observations, validate guided artifact roles, and list UAT attempts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

UAT = Path(__file__).resolve().parents[1]
if str(UAT) not in sys.path:
    sys.path.insert(0, str(UAT))

from uat_harness.catalogue import load_scenario_catalogue, validate_guided_evidence_roles  # noqa: E402
from uat_harness.reporting import HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER, summarize_attempt_vlm_for_report  # noqa: E402
from uat_harness.schema import canonical_mpd_sha256_from_bytes  # noqa: E402

RUNS = UAT / "runs"
MANUAL = ("save", "settings", "recovery", "kit", "reference", "restart", "usability", "recognition")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _collect_runs_records() -> list[dict]:
    rows = []
    if not RUNS.is_dir():
        return rows
    for path in sorted(RUNS.glob("*/result.json")):
        result = load(path)
        obs = path.with_name("observation.json")
        manifest = path.with_name("artifact_manifest.json")
        review = load(obs) if obs.exists() else {}
        man_obj = load(manifest) if manifest.exists() else {}
        auto = result.get("automation") or result.get("automation_outcome") or "UNKNOWN"
        verdict = review.get("verdict", "PENDING")
        merged_for_vlm = {
            **result,
            "review_verdict": verdict if verdict in ("PASS", "FAIL", "BLOCKED") else "PENDING_REVIEW",
            "observation": review if review else None,
        }
        vlm_rep = summarize_attempt_vlm_for_report(merged_for_vlm)
        vlm_summary_str = None
        if vlm_rep is not None:
            if not vlm_rep["unblinded"]:
                vlm_summary_str = HELD_UNTIL_HUMAN_REVIEW_PLACEHOLDER
            else:
                vlm_summary_str = f"P1={vlm_rep['pass1_display']}; P2={vlm_rep['pass2_display']}"
        row_entry = {
            "attempt_id": path.parent.name,
            "scenario": result.get("scenario") or result.get("scenario_id") or "UNKNOWN",
            "target_build": result.get("target_build", "UNKNOWN"),
            "automation": auto,
            "verdict": verdict,
            "reviewer": review.get("reviewer", ""),
            "note": review.get("note", ""),
            "artifact_count": len(man_obj.get("artifacts", [])),
        }
        if vlm_summary_str is not None:
            row_entry["vlm_advisory"] = vlm_summary_str
        rows.append(row_entry)
    return rows


def report(as_json: bool = False) -> int:
    rows = _collect_runs_records()
    if as_json:
        print(json.dumps({"attempts": rows, "total": len(rows)}, indent=2))
        return 0
    print("attempt | target | browser checks | operator | reviewer / observation")
    for r in rows:
        print(
            " | ".join(
                [
                    r["attempt_id"],
                    r["target_build"],
                    r["automation"],
                    r["verdict"],
                    r["reviewer"],
                    r["note"],
                ]
            )
        )
    return 0


def _parse_role_pairs(raw_pairs: list[str], parser: argparse.ArgumentParser) -> dict[str, Path]:
    role_map: dict[str, Path] = {}
    for item in raw_pairs:
        if "=" not in item:
            parser.error(f"expected ROLE=PATH for --role, got {item!r}")
        role, raw_p = item.split("=", 1)
        role = role.strip()
        p = Path(raw_p.strip())
        if not role or not p.is_file():
            parser.error(f"missing or invalid role file in --role {item!r}")
        role_map[role] = p
    return role_map


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rep_p = sub.add_parser("report")
    rep_p.add_argument("--json", action="store_true", help="Emit machine-readable JSON table of local runs")
    manual = sub.add_parser("manual", help="record a completed manual attempt in one step")
    start = sub.add_parser("start", help="start a guided attempt and print its operator card")
    finish = sub.add_parser("finish", help="attach evidence and a verdict to a guided attempt")
    review = sub.add_parser("review", help="record a visual review of a browser attempt")
    for cmd in (manual, start):
        cmd.add_argument("scenario", choices=MANUAL)
        cmd.add_argument("--target-build", required=True)
        cmd.add_argument("--environment", required=True, help="Target, OS, browser, viewport, parts setup")
    for cmd in (finish, review):
        cmd.add_argument("attempt", type=Path)
    for cmd in (manual, finish, review):
        cmd.add_argument("verdict", choices=("PASS", "FAIL", "BLOCKED"))
        cmd.add_argument("--reviewer", required=True)
        cmd.add_argument("--note", required=True, help="Expected vs observed, timing and recovery")
    for cmd in (manual, finish):
        cmd.add_argument(
            "--evidence",
            type=Path,
            action="append",
            default=[],
            help="Repeat for each screenshot, saved file or completed timing sheet",
        )
        cmd.add_argument(
            "--role",
            action="append",
            default=[],
            help="Optional explicit ROLE=PATH evidence binding (e.g. --role worksheet=sheet.md)",
        )
    args = parser.parse_args()
    if args.command == "report":
        return report(as_json=args.json)

    now = datetime.now(timezone.utc)
    if args.command != "start" and (not args.note.strip() or not args.reviewer.strip()):
        parser.error("record an observation and reviewer")

    explicit_roles: dict[str, Path] = {}
    if args.command in ("finish", "manual"):
        explicit_roles = _parse_role_pairs(args.role, parser)
        all_ev = list(args.evidence) + list(explicit_roles.values())
        if args.verdict != "BLOCKED" and not all_ev:
            parser.error("attach evidence for the observed outcome")
        if any(not p.is_file() for p in args.evidence):
            parser.error("an evidence file is missing")

    catalogue = load_scenario_catalogue()

    if args.command in ("start", "manual"):
        if args.command == "manual" and args.verdict == "PASS":
            roles_ok, missing_roles, assigned_roles = validate_guided_evidence_roles(
                args.scenario, args.evidence, explicit_roles=explicit_roles, catalogue=catalogue
            )
            if not roles_ok:
                parser.error(
                    f"guided scenario {args.scenario!r} PASS requires artifact role(s): {', '.join(missing_roles)}"
                )
        else:
            _, _, assigned_roles = validate_guided_evidence_roles(
                args.scenario, args.evidence, explicit_roles=explicit_roles, catalogue=catalogue
            )
        folder = RUNS / f"{now:%Y%m%dT%H%M%SZ}-{args.scenario}-{uuid4().hex[:8]}"
        folder.mkdir(parents=True)
        result = {
            "schema_version": "2.0",
            "id": folder.name,
            "attempt_id": folder.name,
            "scenario": args.scenario,
            "recorded_utc": now.isoformat(),
            "target_build": args.target_build,
            "environment": args.environment,
            "automation": "MANUAL",
            "automation_outcome": "MANUAL",
        }
        (folder / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        if args.command == "start":
            card = next(
                line
                for line in (UAT / "SCENARIOS.md").read_text(encoding="utf-8").splitlines()
                if line.startswith(f"| **{args.scenario}** ")
            )
            title, task, expected = card.strip("| ").split(" | ")
            print(f"{folder}\n\nOperator card · {title}\n\n{task}\n\n{expected}")
            sheet = (UAT / "templates/observation.md").read_text(encoding="utf-8")
            (folder / "worksheet.md").write_text(sheet, encoding="utf-8")
            req_roles = ", ".join(catalogue.guided_card_roles.get(args.scenario, ("worksheet",)))
            print(f"\nRequired artifact roles to close with PASS: {req_roles}")
            print("Use worksheet.md during the session, then run record.py finish.")
            return 0
    else:
        folder = args.attempt.resolve()
        if not (folder / "result.json").is_file():
            parser.error("supply a UAT attempt directory containing result.json")
        if folder.parent != RUNS and folder.parent.name != "attempts":
            parser.error("supply a UAT attempt directory under UAT/runs or <run>/attempts")
        result = load(folder / "result.json")
        if (folder / "observation.json").exists():
            parser.error("already recorded; create a new attempt for a retest")
        auto_val = result.get("automation") or result.get("automation_outcome")
        if (auto_val == "MANUAL") != (args.command == "finish"):
            parser.error("use finish for guided attempts and review for browser attempts")
        if args.command == "review" and args.verdict == "PASS" and auto_val != "PASS":
            parser.error("a failed, blocked or interrupted browser run cannot pass review")
        if args.command == "finish":
            scen_name = str(result.get("scenario") or "")
            roles_ok, missing_roles, assigned_roles = validate_guided_evidence_roles(
                scen_name, args.evidence, explicit_roles=explicit_roles, catalogue=catalogue
            )
            if args.verdict == "PASS" and not roles_ok:
                parser.error(
                    f"guided scenario {scen_name!r} PASS requires artifact role(s): {', '.join(missing_roles)}"
                )
        else:
            assigned_roles = []

    manifest_entries = []
    for i, (role_name, item) in enumerate(assigned_roles, 1):
        dest_name = f"evidence-{i}-{item.name}"
        dest_path = folder / dest_name
        shutil.copyfile(item, dest_path)
        raw_b = dest_path.read_bytes()
        manifest_entries.append(
            {
                "attempt_id": folder.name,
                "role": role_name,
                "rel_path": dest_name,
                "bytes": len(raw_b),
                "raw_sha256": hashlib.sha256(raw_b).hexdigest(),
                "canonical_mpd_sha256": (
                    canonical_mpd_sha256_from_bytes(raw_b)
                    if dest_path.suffix.lower() in (".mpd", ".ldr")
                    else None
                ),
                "producing_step": args.command,
            }
        )
    if manifest_entries:
        (folder / "artifact_manifest.json").write_text(
            json.dumps({"attempt_id": folder.name, "artifacts": manifest_entries}, indent=2) + "\n",
            encoding="utf-8",
        )

    observation = {
        "recorded_utc": now.isoformat(),
        "reviewer": args.reviewer,
        "verdict": args.verdict,
        "note": args.note,
    }
    with (folder / "observation.json").open("x", encoding="utf-8") as out:
        json.dump(observation, out, indent=2)
        out.write("\n")
    print(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
