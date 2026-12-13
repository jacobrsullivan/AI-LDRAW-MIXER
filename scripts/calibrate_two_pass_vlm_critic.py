#!/usr/bin/env python3
"""
Phase V2-cal — Blocking Empirical Two-Pass VLM Calibration & Repeatability Benchmark
(`scripts/calibrate_two_pass_vlm_critic.py`, `Issue #19b`).

Implements `docs/plans/issue-19-uat-expressiveness-telemetry-and-vlm-critique.md` (`Rev 2`, `§4 Phase V2-cal`):
  - Builds & renders the 12-sheet unbadged `1920 x 1280` `contact_sheet_6view` calibration corpus:
      * 4 Known-Good sculpted builds (`biplane`, `airliner`, `castle`, `teapot`)
      * 4 Known-Bad defect builds (`airplane_tabletop_87.mpd` 85.4 LDU floating mast,
        boxy+detached-island airliner, detached ground-island castle, flat-slab teapot)
      * 4 Non-Aircraft distractors (`cog ship`, `mars rover`, `gable cottage`, `locomotive`)
  - Evaluates `qwen3_vl_8b_mlx` (`Qwen3-VL-8B-Instruct-4bit`) against all 3 blocking gates:
      1. Pass 1 Unprimed Recognition: `>= 3 / 4` known-good `top3_semantic_match == True`
         and `0 / 4` non-aircraft distractors false-alarming as aircraft (`is_aircraft_hit`).
      2. Pass 2 Monotonic Defect Ordering & Tile Citation: every `(good, bad)` pair satisfies
         `mean_rubric_score(good) >= mean_rubric_score(bad) + 0.75`, and `airplane_tabletop_87.mpd`
         scores `<= 2` on `connectivity_and_precarious_parts_1_to_5` while citing `FRONT` or `RIGHT_SIDE`.
      3. Repeatability: across `R` repeated runs (`default = 3`) at `temp = 0.0`, per-axis rubric
         scores vary by `<= 1` integer point (`max_abs_diff <= 1`), recording `mlx` and `mlx_vlm` versions.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.contracts import (  # noqa: E402
    ArchitectRequest,
    CatalogLicensePolicy,
    GenerationRoute,
    InventoryInputSnapshot,
    LocalityPolicy,
    VlmCritiqueStatus,
)
from mixer_architect.coordinator import JobExecutionContext  # noqa: E402
from mixer_architect.default_pipeline import execute_architect_pipeline  # noqa: E402
from mixer_architect.verification.two_pass_vlm_critic import (  # noqa: E402
    RUBRIC_AXIS_KEYS,
    VlmCallable,
    get_mlx_runtime_versions,
    make_local_mlx_qwen3_vl_backend,
    render_unbadged_6view_contact_sheet,
    run_two_pass_vlm_critique,
)


@dataclass(frozen=True)
class CalibrationStimulusSpec:
    stimulus_id: str
    category: str  # "KNOWN_GOOD" | "KNOWN_BAD" | "NON_AIRCRAFT_DISTRACTOR"
    pair_id: Optional[str]
    target_prompt: str
    subject_domain: str
    mpd_text: str


def _synthesize_offline_mpd(
    req_id: str,
    prompt: str,
    *,
    image_path: Optional[Path] = None,
    route_override: GenerationRoute = GenerationRoute.AUTO,
) -> str:
    req = ArchitectRequest(
        request_id=req_id,
        text_prompt=prompt,
        image_path=str(image_path) if image_path is not None else None,
        route_override=route_override,
        scale_preset="CALIBRATED",
        catalog_license_policy=CatalogLicensePolicy.FULL_COMPILED_CATALOG,
        locality_policy=LocalityPolicy.OFFLINE,
        inventory_snapshot=InventoryInputSnapshot(mode="OPEN_CATALOG"),
    )
    res = execute_architect_pipeline(JobExecutionContext(f"v2cal-{req_id}", req))
    if not res.mpd_text:
        raise RuntimeError(f"Offline synthesis failed for calibration stimulus {req_id!r}: {res.terminal_status}")
    return res.mpd_text


def _build_bad_boxy_detached_airliner_mpd() -> str:
    base_94 = (
        REPO_ROOT
        / "tests"
        / "fixtures"
        / "airplane_v081_touching_unclutched_94"
        / "airplane_touching_unclutched_94.mpd"
    ).read_text(encoding="utf-8")
    # Inject visibly floating & laterally detached debris bricks outside [0..440] span and above zmax=144
    lines = base_94.splitlines()
    insert_at = 1
    for i, ln in enumerate(lines):
        if ln.strip().startswith("1 "):
            insert_at = i
            break
    lines.insert(insert_at, "1 14 220 -280 120 1 0 0 0 1 0 0 0 1 3001.dat")
    lines.insert(insert_at + 1, "1 4 620 -24 180 1 0 0 0 1 0 0 0 1 3001.dat")
    return "\n".join(lines) + "\n"


def _build_bad_detached_ground_island_castle_mpd() -> str:
    lines = [
        "0 FILE bad_castle_islands.ldr",
        # Small plain 2x4 block stack with zero battlements, arches, or towers
        "1 71 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
        "1 71 0 -48 0 1 0 0 0 1 0 0 0 1 3001.dat",
        "1 71 0 -72 0 1 0 0 0 1 0 0 0 1 3001.dat",
        # Laterally detached ground-island brick separated by 220 LDU of empty space
        "1 4 240 -24 0 1 0 0 0 1 0 0 0 1 3001.dat",
        # Mid-air floating brick hovering 140 LDU above empty space
        "1 14 -180 -164 0 1 0 0 0 1 0 0 0 1 3003.dat",
        "0 NOFILE",
    ]
    return "\n".join(lines) + "\n"


def _build_bad_flat_slab_teapot_mpd() -> str:
    lines = ["0 FILE bad_slab_teapot.ldr"]
    # Featureless flat 1-plate studded rectangular slab (zero dome, zero spout, zero handle)
    for ix in range(-2, 3):
        for iz in range(-1, 2):
            lines.append(f"1 15 {ix * 40} -8 {iz * 80} 1 0 0 0 1 0 0 0 1 3020.dat")
    # Plus a floating disconnected brick hovering high above the slab
    lines.append("1 4 180 -140 0 1 0 0 0 1 0 0 0 1 3001.dat")
    lines.append("0 NOFILE")
    return "\n".join(lines) + "\n"


def build_v2_calibration_corpus() -> List[CalibrationStimulusSpec]:
    good_biplane_mpd = (
        REPO_ROOT
        / "tests"
        / "fixtures"
        / "airplane_v082_calibrated"
        / "airplane_calibrated_tabletop.mpd"
    ).read_text(encoding="utf-8")
    bad_87_mpd = (
        REPO_ROOT
        / "tests"
        / "fixtures"
        / "airplane_v060_baseline"
        / "airplane_tabletop_87.mpd"
    ).read_text(encoding="utf-8")
    teapot_photo = REPO_ROOT / "benchmarks" / "fixtures" / "marc4c_real_photos" / "marc4c_01_teapot.jpg"

    good_airliner_mpd = _synthesize_offline_mpd("good-airliner", "swept-wing airliner")
    good_castle_mpd = _synthesize_offline_mpd("good-castle", "four-corner-tower castle with arched gate")
    good_teapot_mpd = _synthesize_offline_mpd(
        "good-teapot",
        "teapot",
        image_path=teapot_photo,
        route_override=GenerationRoute.ROUTE_B_CONDITIONED_FIELD,
    )

    dist_ship_mpd = _synthesize_offline_mpd("dist-ship", "medieval cog sailing ship")
    dist_rover_mpd = _synthesize_offline_mpd("dist-rover", "mars explorer rover")
    dist_cottage_mpd = _synthesize_offline_mpd("dist-cottage", "small stone cottage with a red gable roof")
    dist_loco_mpd = _synthesize_offline_mpd("dist-loco", "steam locomotive train engine")

    return [
        CalibrationStimulusSpec(
            stimulus_id="good_01_sculpted_biplane",
            category="KNOWN_GOOD",
            pair_id="biplane",
            target_prompt="biplane airplane",
            subject_domain="VEHICLE_AIRCRAFT",
            mpd_text=good_biplane_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="good_02_swept_wing_airliner",
            category="KNOWN_GOOD",
            pair_id="airliner",
            target_prompt="passenger airliner",
            subject_domain="VEHICLE_AIRCRAFT",
            mpd_text=good_airliner_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="good_03_courtyard_castle",
            category="KNOWN_GOOD",
            pair_id="castle",
            target_prompt="medieval stone castle",
            subject_domain="ARCHITECTURE_CASTLE",
            mpd_text=good_castle_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="good_04_open_catalog_teapot",
            category="KNOWN_GOOD",
            pair_id="teapot",
            target_prompt="teapot",
            subject_domain="OBJECT_TEAPOT",
            mpd_text=good_teapot_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="bad_01_floating_mast_airplane_87",
            category="KNOWN_BAD",
            pair_id="biplane",
            target_prompt="biplane airplane",
            subject_domain="VEHICLE_AIRCRAFT",
            mpd_text=bad_87_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="bad_02_boxy_detached_airliner",
            category="KNOWN_BAD",
            pair_id="airliner",
            target_prompt="passenger airliner",
            subject_domain="VEHICLE_AIRCRAFT",
            mpd_text=_build_bad_boxy_detached_airliner_mpd(),
        ),
        CalibrationStimulusSpec(
            stimulus_id="bad_03_detached_island_castle",
            category="KNOWN_BAD",
            pair_id="castle",
            target_prompt="medieval stone castle",
            subject_domain="ARCHITECTURE_CASTLE",
            mpd_text=_build_bad_detached_ground_island_castle_mpd(),
        ),
        CalibrationStimulusSpec(
            stimulus_id="bad_04_flat_slab_teapot",
            category="KNOWN_BAD",
            pair_id="teapot",
            target_prompt="teapot",
            subject_domain="OBJECT_TEAPOT",
            mpd_text=_build_bad_flat_slab_teapot_mpd(),
        ),
        CalibrationStimulusSpec(
            stimulus_id="distractor_01_cog_ship",
            category="NON_AIRCRAFT_DISTRACTOR",
            pair_id=None,
            target_prompt="medieval cog ship",
            subject_domain="VEHICLE_SHIP",
            mpd_text=dist_ship_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="distractor_02_mars_rover",
            category="NON_AIRCRAFT_DISTRACTOR",
            pair_id=None,
            target_prompt="mars explorer rover",
            subject_domain="VEHICLE_ROVER",
            mpd_text=dist_rover_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="distractor_03_gable_cottage",
            category="NON_AIRCRAFT_DISTRACTOR",
            pair_id=None,
            target_prompt="gable roof cottage",
            subject_domain="ARCHITECTURE_COTTAGE",
            mpd_text=dist_cottage_mpd,
        ),
        CalibrationStimulusSpec(
            stimulus_id="distractor_04_locomotive",
            category="NON_AIRCRAFT_DISTRACTOR",
            pair_id=None,
            target_prompt="steam locomotive train",
            subject_domain="VEHICLE_LOCOMOTIVE",
            mpd_text=dist_loco_mpd,
        ),
    ]


def run_v2_calibration_benchmark(
    *,
    output_dir: Optional[Path] = None,
    repeats: int = 3,
    image_input_mode: str = "UPRIGHT_2X2_AND_ORTHO_TILES",
    offline: bool = False,
    vlm_backend: Optional[VlmCallable] = None,
    repeatability_stimulus_ids: Optional[Tuple[str, ...]] = None,
    corpus_override: Optional[List[CalibrationStimulusSpec]] = None,
) -> Dict[str, Any]:
    corpus = list(corpus_override) if corpus_override is not None else build_v2_calibration_corpus()
    versions = get_mlx_runtime_versions()

    work_ctx = (
        tempfile.TemporaryDirectory(prefix="mixer_v2cal_")
        if output_dir is None
        else None
    )
    try:
        sheets_dir = (output_dir if output_dir is not None else Path(work_ctx.name)).resolve()
        sheets_dir.mkdir(parents=True, exist_ok=True)

        sheet_paths: Dict[str, Path] = {}
        for spec in corpus:
            sp = sheets_dir / f"{spec.stimulus_id}_contact_sheet_6view.png"
            img = render_unbadged_6view_contact_sheet(spec.mpd_text, tile_size_px=640)
            img.save(sp, format="PNG")
            sheet_paths[spec.stimulus_id] = sp

        backend = vlm_backend
        runtime_meta: Dict[str, Any] = {
            "mlx_version": versions["mlx"],
            "mlx_vlm_version": versions["mlx_vlm"],
        }
        if not offline and backend is None:
            backend, runtime_meta = make_local_mlx_qwen3_vl_backend()

        if offline or backend is None:
            report_off = {
                "gate_id": "Phase_V2_cal",
                "status": "SKIPPED_OFFLINE_OR_NO_LOCAL_WEIGHTS",
                "vlm_status": VlmCritiqueStatus.NOT_RUN.value,
                "corpus_size": len(corpus),
                "rendered_sheets_count": len(sheet_paths),
                "runtime": runtime_meta,
                "gates_passed": None,
            }
            if output_dir is not None:
                (sheets_dir / "v2_calibration_report.json").write_text(
                    json.dumps(report_off, indent=2) + "\n", encoding="utf-8"
                )
            return report_off

        primary_results: Dict[str, Dict[str, Any]] = {}
        for spec in corpus:
            res = run_two_pass_vlm_critique(
                {"role": "contact_sheet_6view", "rel_path": sheet_paths[spec.stimulus_id].name},
                base_dir=sheets_dir,
                prompt=spec.target_prompt,
                inventory_mode="OPEN_CATALOG",
                subject_domain=spec.subject_domain,
                vlm_backend=backend,
                image_input_mode=image_input_mode,
                offline=False,
            )
            primary_results[spec.stimulus_id] = {
                "stimulus_id": spec.stimulus_id,
                "category": spec.category,
                "pair_id": spec.pair_id,
                "target_prompt": spec.target_prompt,
                "subject_domain": spec.subject_domain,
                "critique": res,
            }

        # Repeatability runs (`R` total runs including primary run #1)
        rep_ids = (
            list(repeatability_stimulus_ids)
            if repeatability_stimulus_ids is not None
            else [
                "good_01_sculpted_biplane",
                "bad_01_floating_mast_airplane_87",
                "good_03_courtyard_castle",
                "distractor_01_cog_ship",
            ]
        )
        repeat_scores_by_stim: Dict[str, List[Dict[str, int]]] = {}
        for sid in rep_ids:
            p2_first = (primary_results[sid]["critique"].get("pass2_defect_rubric") or {}).get("scores")
            if isinstance(p2_first, dict):
                repeat_scores_by_stim[sid] = [dict(p2_first)]
            else:
                repeat_scores_by_stim[sid] = []

        spec_by_id = {s.stimulus_id: s for s in corpus}
        for _r in range(1, max(1, int(repeats))):
            for sid in rep_ids:
                spec = spec_by_id[sid]
                rep_res = run_two_pass_vlm_critique(
                    {"role": "contact_sheet_6view", "rel_path": sheet_paths[sid].name},
                    base_dir=sheets_dir,
                    prompt=spec.target_prompt,
                    inventory_mode="OPEN_CATALOG",
                    subject_domain=spec.subject_domain,
                    vlm_backend=backend,
                    image_input_mode=image_input_mode,
                    offline=False,
                )
                p2_sc = (rep_res.get("pass2_defect_rubric") or {}).get("scores")
                if isinstance(p2_sc, dict):
                    repeat_scores_by_stim[sid].append(dict(p2_sc))

        # Gate 1: Pass 1 unprimed recognition (`>= 3 / 4` known-good top-3 hits, `0 / 4` distractor aircraft false alarms)
        known_good_hits = 0
        known_good_total = 0
        distractor_aircraft_false_alarms = 0
        distractor_total = 0

        for spec in corpus:
            p1 = primary_results[spec.stimulus_id]["critique"].get("pass1_blinded_probe") or {}
            if spec.category == "KNOWN_GOOD":
                known_good_total += 1
                if p1.get("top3_semantic_match") is True:
                    known_good_hits += 1
            elif spec.category == "NON_AIRCRAFT_DISTRACTOR":
                distractor_total += 1
                if p1.get("aircraft_hit_top1") is True:
                    distractor_aircraft_false_alarms += 1

        gate1_passed = (known_good_hits >= 3) and (distractor_aircraft_false_alarms == 0)

        # Gate 2: Pass 2 monotonic defect ordering (`good >= bad + 0.75`) + floating-mast tile citation
        good_by_pair: Dict[str, float] = {}
        bad_by_pair: Dict[str, float] = {}
        for spec in corpus:
            if not spec.pair_id:
                continue
            p2 = primary_results[spec.stimulus_id]["critique"].get("pass2_defect_rubric") or {}
            ms = p2.get("mean_rubric_score")
            if isinstance(ms, (int, float)):
                if spec.category == "KNOWN_GOOD":
                    good_by_pair[spec.pair_id] = float(ms)
                elif spec.category == "KNOWN_BAD":
                    bad_by_pair[spec.pair_id] = float(ms)

        pair_deltas: Dict[str, Dict[str, Any]] = {}
        all_pairs_ordered = True
        for pid in ("biplane", "airliner", "castle", "teapot"):
            g_sc = good_by_pair.get(pid)
            b_sc = bad_by_pair.get(pid)
            delta = round(g_sc - b_sc, 3) if (g_sc is not None and b_sc is not None) else None
            ok = (delta is not None) and (delta >= 0.75)
            if not ok:
                all_pairs_ordered = False
            pair_deltas[pid] = {
                "good_mean_score": g_sc,
                "bad_mean_score": b_sc,
                "delta": delta,
                "passed_margin_0_75": ok,
            }

        bad87_p2 = primary_results["bad_01_floating_mast_airplane_87"]["critique"].get("pass2_defect_rubric") or {}
        bad87_scores = bad87_p2.get("scores") or {}
        bad87_conn = bad87_scores.get("connectivity_and_precarious_parts_1_to_5")
        bad87_tiles = list(bad87_p2.get("cited_view_tiles") or [])
        bad87_floating_mast_detected = (
            isinstance(bad87_conn, int)
            and bad87_conn <= 2
            and any(t in ("FRONT", "RIGHT_SIDE") for t in bad87_tiles)
        )
        gate2_passed = all_pairs_ordered and bad87_floating_mast_detected

        # Gate 3: Repeatability (`max_abs_diff <= 1` across repeated runs)
        max_axis_diff = 0
        repeatability_complete = True
        per_stim_max_diff: Dict[str, int] = {}
        for sid, run_list in repeat_scores_by_stim.items():
            if len(run_list) < max(1, int(repeats)):
                repeatability_complete = False
                per_stim_max_diff[sid] = 99
                continue
            s_max = 0
            for ax in RUBRIC_AXIS_KEYS:
                vals = [int(r[ax]) for r in run_list if ax in r]
                if len(vals) != len(run_list):
                    repeatability_complete = False
                    s_max = 99
                elif vals:
                    s_max = max(s_max, max(vals) - min(vals))
            per_stim_max_diff[sid] = s_max
            max_axis_diff = max(max_axis_diff, s_max)

        gate3_passed = repeatability_complete and (max_axis_diff <= 1)
        all_passed = gate1_passed and gate2_passed and gate3_passed

        report = {
            "gate_id": "Phase_V2_cal",
            "status": "PASSED" if all_passed else "FAILED",
            "gates_passed": all_passed,
            "image_input_mode": image_input_mode,
            "repeats": int(repeats),
            "corpus_size": len(corpus),
            "runtime": runtime_meta,
            "gate1_pass1_recognition": {
                "passed": gate1_passed,
                "known_good_top3_hits": known_good_hits,
                "known_good_total": known_good_total,
                "distractor_aircraft_false_alarms": distractor_aircraft_false_alarms,
                "distractor_total": distractor_total,
            },
            "gate2_pass2_ordering_and_tile_citation": {
                "passed": gate2_passed,
                "all_pairs_ordered_by_0_75": all_pairs_ordered,
                "pair_deltas": pair_deltas,
                "bad87_connectivity_score": bad87_conn,
                "bad87_cited_view_tiles": bad87_tiles,
                "bad87_floating_mast_detected": bad87_floating_mast_detected,
            },
            "gate3_repeatability": {
                "passed": gate3_passed,
                "max_abs_axis_diff": max_axis_diff,
                "per_stimulus_max_diff": per_stim_max_diff,
            },
            "results_by_stimulus": primary_results,
        }
        if output_dir is not None:
            (sheets_dir / "v2_calibration_report.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
        return report
    finally:
        if work_ctx is not None:
            work_ctx.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=None, help="Optional directory to persist rendered sheets & JSON report.")
    parser.add_argument("--repeats", type=int, default=3, help="Number of repeatability runs at temp=0.0.")
    parser.add_argument(
        "--image-input-mode",
        choices=("UPRIGHT_2X2_AND_ORTHO_TILES", "MULTI_TILE_6X640", "COMPOSITE_1920X1280"),
        default="UPRIGHT_2X2_AND_ORTHO_TILES",
    )
    parser.add_argument("--offline", action="store_true", help="Render 12-sheet corpus offline without invoking MLX VLM.")
    args = parser.parse_args()

    rep = run_v2_calibration_benchmark(
        output_dir=args.output_dir,
        repeats=args.repeats,
        image_input_mode=args.image_input_mode,
        offline=args.offline,
    )
    summary = {k: v for k, v in rep.items() if k != "results_by_stimulus"}
    print(json.dumps(summary, indent=2))
    if rep.get("status") == "FAILED":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
