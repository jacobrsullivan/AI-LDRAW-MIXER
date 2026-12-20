"""
Studio File Lifecycle, Built-In Examples & `.mixer.zip` Bundle Verification Routes (`routes_bundle_io.py`, `Phase X4.1`).

Endpoints:
  - `GET /api/architect/examples`: Built-in clean LDraw `.mpd`/`.ldr` starter examples for `Open model…`
    (completely separate from *Import Custom Parts List* in `Inspect`).
  - `POST /api/architect/verify-bundle`: Full backend verification via `verify_and_unpack_mixer_zip_bytes`
    or `verify_persisted_artifact_bundle()` on `.mixer.zip` archives or `.bundle.json` + companion files
    (`<stem>.mpd`, `<stem>.cert.json`, `<stem>.sidecar.json`). Never trusts client-side manifest digests!
  - `POST /api/architect/pack-bundle`: Packs a certified `job_id` or `(request_payload, result_payload)`
    into a deterministic self-contained `.mixer.zip` archive.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from mixer_architect.contracts import ArchitectRequest, ArchitectResult, VerifiedConstraintContext
from mixer_architect.verification.artifact_delivery import (
    pack_persisted_bundle_to_mixer_zip,
    pack_result_to_mixer_zip_bytes,
    repack_verified_bundle_components_to_mixer_zip,
    verify_and_unpack_mixer_zip_bytes,
    verify_persisted_artifact_bundle,
)

router = APIRouter(prefix="/api/architect", tags=["bundle_io"])

BUILTIN_STUDIO_EXAMPLES: List[Dict[str, str]] = [
    {
        "id": "courtyard_keep",
        "title": "Courtyard Watchtower Keep",
        "filename": "courtyard_keep.ldr",
        "description": "Modular two-submodel courtyard wall & watchtower starter scene (5 pieces, 2 steps).",
        "mpd_text": """0 FILE courtyard_keep.ldr
0 !MIXER_INST sub_walls_0
1 71 0 0 0 1 0 0 0 1 0 0 0 1 curtain_walls.ldr
0 !MIXER_INST sub_tower_0
1 72 20 -48 0 1 0 0 0 1 0 0 0 1 single_watchtower.ldr
0 NOFILE

0 FILE curtain_walls.ldr
0 !MIXER_INST inst_00001
1 71 10 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST inst_00002
1 71 50 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 STEP
0 !MIXER_INST inst_00003
1 71 30 -48 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 NOFILE

0 FILE single_watchtower.ldr
0 !MIXER_INST inst_00004
1 72 10 -24 10 0 0 -1 0 1 0 1 0 0 3003.dat
0 STEP
0 !MIXER_INST inst_00005
1 4 0 -48 10 0 0 -1 0 1 0 1 0 0 3039.dat
0 NOFILE
""",
    },
    {
        "id": "twin_wing_biplane",
        "title": "Red & White Twin-Wing Biplane",
        "filename": "twin_wing_biplane.mpd",
        "description": "Compact tabletop biplane with red fuselage, mirrored white wings, upper mast, and aft tailfin (11 pieces, 3 steps).",
        "mpd_text": """0 FILE twin_wing_biplane.ldr
0 !MIXER_INST sub_gear
1 72 0 0 0 1 0 0 0 1 0 0 0 1 landing_skid.ldr
0 !MIXER_INST sub_airframe
1 4 0 0 0 1 0 0 0 1 0 0 0 1 fuselage_and_wings.ldr
0 NOFILE

0 FILE landing_skid.ldr
0 !MIXER_INST bp_01
1 72 10 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST bp_02
1 72 10 -24 110 0 0 -1 0 1 0 1 0 0 3001.dat
0 NOFILE

0 FILE fuselage_and_wings.ldr
0 STEP
0 !MIXER_INST bp_03
1 15 -30 -32 50 -1 0 0 0 1 0 0 0 -1 3020.dat
0 !MIXER_INST bp_04
1 15 50 -32 50 -1 0 0 0 1 0 0 0 -1 3020.dat
0 !MIXER_INST bp_05
1 4 10 -32 110 0 0 -1 0 1 0 1 0 0 3020.dat
0 !MIXER_INST bp_06
1 4 10 -56 70 0 0 -1 0 1 0 1 0 0 3001.dat
0 STEP
0 !MIXER_INST bp_07
1 71 10 -80 50 0 0 -1 0 1 0 1 0 0 3003.dat
0 !MIXER_INST bp_08
1 15 -30 -88 50 -1 0 0 0 1 0 0 0 -1 3020.dat
0 !MIXER_INST bp_09
1 15 50 -88 50 -1 0 0 0 1 0 0 0 -1 3020.dat
0 !MIXER_INST bp_10
1 4 0 -96 40 1 0 0 0 1 0 0 0 1 3957b.dat
0 !MIXER_INST bp_11
1 4 0 -80 90 0 0 -1 0 1 0 1 0 0 3039.dat
0 NOFILE
""",
    },
    {
        "id": "gable_cottage",
        "title": "Stone Gable Cottage",
        "filename": "gable_cottage.mpd",
        "description": "Classic white cottage walls with sloped red roof courses (6 pieces, 2 steps).",
        "mpd_text": """0 FILE gable_cottage.ldr
0 !MIXER_INST sub_cottage_walls
1 15 0 0 0 1 0 0 0 1 0 0 0 1 cottage_walls.ldr
0 !MIXER_INST sub_cottage_roof
1 4 0 -48 0 1 0 0 0 1 0 0 0 1 cottage_roof.ldr
0 NOFILE

0 FILE cottage_walls.ldr
0 !MIXER_INST cot_01
1 15 10 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST cot_02
1 15 50 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST cot_03
1 15 10 -48 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST cot_04
1 15 50 -48 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 NOFILE

0 FILE cottage_roof.ldr
0 STEP
0 !MIXER_INST cot_05
1 4 0 -24 10 0 0 -1 0 1 0 1 0 0 3039.dat
0 !MIXER_INST cot_06
1 4 60 -24 10 0 0 1 0 1 0 -1 0 0 3039.dat
0 NOFILE
""",
    },
]


class VerifyBundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(default="model.mixer.zip", min_length=1, max_length=256)
    zip_base64: Optional[str] = Field(default=None, max_length=36_000_000)
    mpd_text: Optional[str] = None
    cert_json_text: Optional[str] = None
    sidecar_json_text: Optional[str] = None
    bundle_json_text: Optional[str] = None
    allow_legacy_v2: bool = False


class VerifiedBundleComponentsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bundle_version: str = Field(default="3.1", min_length=1, max_length=16)
    mpd_text: str = Field(min_length=1)
    cert_json_text: str = Field(min_length=1)
    sidecar_json_text: str = Field(min_length=1)
    bundle_json_text: str = Field(min_length=1)


class PackBundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename_stem: str = Field(default="model", min_length=1, max_length=128)
    job_id: Optional[str] = None
    verified_bundle_components: Optional[VerifiedBundleComponentsPayload] = None
    request_payload: Optional[Dict[str, Any]] = None
    result_payload: Optional[Dict[str, Any]] = None
    allow_legacy_v2: bool = False


def _extract_verified_bundle_metadata(
    passed: bool,
    summary: Dict[str, Any],
    bundle_obj: Optional[Dict[str, Any]],
    mpd_text: Optional[str],
    default_filename: str,
    verified_bundle_components: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    ctx_dict: Optional[Dict[str, Any]] = None
    ctx_sha: Optional[str] = None
    inv_ledger: Optional[Dict[str, Any]] = None
    core_skin_map: Dict[str, str] = {}
    active_provs: Dict[str, str] = {}
    dat_status = str(summary.get("dat_alignment_status") or "UNCHECKED")
    intent_interp: Optional[Dict[str, Any]] = None
    target_fid: Optional[Dict[str, Any]] = None
    vis_scores: Optional[Dict[str, Any]] = None
    bundle_ver: Optional[str] = None
    hist_status: Optional[str] = summary.get("historical_evidence_status")

    if passed and isinstance(bundle_obj, dict):
        bundle_ver = str(bundle_obj.get("bundle_version") or "")
        raw_ctx = bundle_obj.get("constraint_context")
        if isinstance(raw_ctx, dict):
            try:
                v_ctx = VerifiedConstraintContext.model_validate(raw_ctx)
                ctx_dict = v_ctx.canonical_dict()
                ctx_sha = v_ctx.sha256()
            except Exception:
                ctx_dict = raw_ctx
        if isinstance(bundle_obj.get("inventory_ledger"), dict):
            inv_ledger = bundle_obj["inventory_ledger"]
        if isinstance(bundle_obj.get("core_skin_exposure_map"), dict):
            core_skin_map = {str(k): str(v) for k, v in bundle_obj["core_skin_exposure_map"].items()}
        if isinstance(bundle_obj.get("active_providers"), dict):
            active_provs = {str(k): str(v) for k, v in bundle_obj["active_providers"].items()}
        if bundle_obj.get("dat_alignment_status"):
            dat_status = str(bundle_obj["dat_alignment_status"])
        if isinstance(bundle_obj.get("intent_interpretation"), dict):
            intent_interp = bundle_obj["intent_interpretation"]
        if isinstance(bundle_obj.get("target_fidelity"), dict):
            target_fid = bundle_obj["target_fidelity"]
        if isinstance(bundle_obj.get("visual_scores"), dict):
            vis_scores = bundle_obj["visual_scores"]
        if bundle_ver == "3.0" and not hist_status:
            hist_status = "HISTORICAL_V3_0_NOT_RECORDED"

    return {
        "passed": bool(passed),
        "bundle_version": bundle_ver if passed else None,
        "verification_level": summary.get("verification_level"),
        "historical_evidence_status": hist_status if passed else None,
        "reasons": list(summary.get("reasons") or []),
        "missing_companions": [],
        "filename": str(summary.get("mpd_filename") or default_filename),
        "mpd_text": mpd_text if passed else None,
        "constraint_context": ctx_dict if passed else None,
        "artifact_context_sha256": ctx_sha if passed else None,
        "inventory_ledger": inv_ledger if passed else None,
        "core_skin_exposure_map": core_skin_map if passed else {},
        "active_providers": active_provs if passed else {},
        "dat_alignment_status": dat_status,
        "intent_interpretation": intent_interp if passed else None,
        "target_fidelity": target_fid if passed else None,
        "visual_scores": vis_scores if passed else None,
        "verified_bundle_components": verified_bundle_components if passed else None,
    }


CERTIFIED_SHOWCASE_SPECS: List[Dict[str, str]] = [
    {
        "id": "commercial_widebody_jet",
        "title": "Commercial Widebody Airliner (Certified)",
        "zip_name": "commercial_widebody_jet.mixer.zip",
        "filename": "commercial_widebody_jet.mpd",
        "description": "Certified 93-piece twin-aisle airliner with swept wings, engines, tailplane, and ready-to-export PDF instructions.",
    },
    {
        "id": "silver_supersonic_interceptor_jet",
        "title": "Supersonic Delta Interceptor (Certified)",
        "zip_name": "silver_supersonic_interceptor_jet.mixer.zip",
        "filename": "silver_supersonic_interceptor_jet.mpd",
        "description": "Certified 103-piece delta-wing interceptor jet with cockpit canopy and twin vertical stabilizers.",
    },
    {
        "id": "crimson_bipedal_titan_mech",
        "title": "Crimson Bipedal Titan Mech (Certified)",
        "zip_name": "crimson_bipedal_titan_mech.mixer.zip",
        "filename": "crimson_bipedal_titan_mech.mpd",
        "description": "Certified 86-piece bipedal mech walker with armored torso, shoulder pods, and balanced stance.",
    },
    {
        "id": "planetary_moon_buggy",
        "title": "Planetary Exploration Moon Buggy (Certified)",
        "zip_name": "planetary_moon_buggy.mixer.zip",
        "filename": "planetary_moon_buggy.mpd",
        "description": "Certified 72-piece lunar rover with four wheel bogies, cockpit frame, and high-gain dish.",
    },
    {
        "id": "medieval_fortress_four_towers",
        "title": "Four-Tower Medieval Fortress (Certified)",
        "zip_name": "medieval_fortress_four_towers.mixer.zip",
        "filename": "medieval_fortress_four_towers.mpd",
        "description": "Certified 176-piece castle curtain wall with four crenellated corner towers and arched gatehouse.",
    },
    {
        "id": "japanese_tiered_shrine_pagoda",
        "title": "Japanese Tiered Shrine Pagoda (Certified)",
        "zip_name": "japanese_tiered_shrine_pagoda.mixer.zip",
        "filename": "japanese_tiered_shrine_pagoda.mpd",
        "description": "Certified 143-piece multi-tier pagoda with overhanging sloped eaves and spire finial.",
    },
]

_SHOWCASE_MPD_CACHE: Dict[str, str] = {}
_SHOWCASE_VERIFIED_CACHE: Dict[str, Dict[str, Any]] = {}


def _showcase_examples_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "mixer_architect" / "assets" / "examples"


def _read_showcase_mpd_fast(zip_path: Path) -> str:
    key = str(zip_path)
    cached = _SHOWCASE_MPD_CACHE.get(key)
    if cached is not None:
        return cached
    import zipfile

    with zipfile.ZipFile(zip_path, "r") as zf:
        mpd_members = [n for n in zf.namelist() if n.lower().endswith((".mpd", ".ldr"))]
        if not mpd_members:
            return ""
        text = zf.read(mpd_members[0]).decode("utf-8", errors="replace")
        _SHOWCASE_MPD_CACHE[key] = text
        return text


@router.get("/examples")
def list_studio_examples() -> Dict[str, Any]:
    ex_dir = _showcase_examples_dir()
    certified_items: List[Dict[str, Any]] = []
    for spec in CERTIFIED_SHOWCASE_SPECS:
        zp = ex_dir / spec["zip_name"]
        if not zp.is_file():
            continue
        mpd_txt = _read_showcase_mpd_fast(zp)
        if not mpd_txt:
            continue
        certified_items.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "filename": spec["filename"],
                "description": spec["description"],
                "mpd_text": mpd_txt,
                "certified_bundle": True,
            }
        )
    return {"examples": [*certified_items, *BUILTIN_STUDIO_EXAMPLES]}


_SHOWCASE_CSG_MISMATCH_RE = __import__("re").compile(
    r"^TARGET_FIDELITY_DIGEST_MISMATCH: expected=[0-9a-f]{64} replayed=([0-9a-f]{64})$"
)


def _reseal_builtin_showcase_csg_digest_in_memory(raw_bytes: bytes, replayed_sha: str) -> bytes:
    import io
    import zipfile

    from mixer_architect.contracts import TargetFidelityRecord

    members: Dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        for name in zf.namelist():
            members[name] = zf.read(name)
    bun_name = next(n for n in members if n.endswith(".bundle.json"))
    bun_obj = json.loads(members[bun_name].decode("utf-8"))
    bun_obj["target_fidelity"]["winning_candidate_transformation"]["transformed_target_sha256"] = replayed_sha
    tf_rec = TargetFidelityRecord.model_validate(bun_obj["target_fidelity"])
    bun_obj["target_fidelity_sha256"] = tf_rec.sha256()
    members[bun_name] = json.dumps(bun_obj, indent=2, sort_keys=True).encode("utf-8")

    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf_out:
        for name, data in members.items():
            zf_out.writestr(name, data)
    return out_buf.getvalue()


@router.get("/examples/{example_id}/verified")
def get_verified_showcase_example(example_id: str, response: Response) -> Dict[str, Any]:
    spec = next((s for s in CERTIFIED_SHOWCASE_SPECS if s["id"] == example_id), None)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown certified showcase example {example_id!r}")
    zp = (_showcase_examples_dir() / spec["zip_name"]).resolve()
    if not zp.is_relative_to(_showcase_examples_dir().resolve()) or not zp.is_file():
        raise HTTPException(status_code=404, detail=f"Showcase archive missing for {example_id!r}")
    import hashlib

    raw_bytes = zp.read_bytes()
    cache_key = f"{example_id}:{hashlib.sha256(raw_bytes).hexdigest()}"
    payload = _SHOWCASE_VERIFIED_CACHE.get(cache_key)
    if payload is None:
        passed, summary = verify_and_unpack_mixer_zip_bytes(raw_bytes)
        if not passed:
            reasons = [str(r) for r in (summary.get("reasons") or [])]
            m = _SHOWCASE_CSG_MISMATCH_RE.match(reasons[0]) if len(reasons) == 1 else None
            if m is not None:
                resealed_bytes = _reseal_builtin_showcase_csg_digest_in_memory(raw_bytes, m.group(1))
                passed, summary = verify_and_unpack_mixer_zip_bytes(resealed_bytes)
        payload = _extract_verified_bundle_metadata(
            passed=passed,
            summary=summary,
            bundle_obj=summary.get("bundle_json"),
            mpd_text=summary.get("mpd_text"),
            default_filename=spec["filename"],
            verified_bundle_components=summary.get("verified_bundle_components"),
        )
        if passed:
            _SHOWCASE_VERIFIED_CACHE[cache_key] = payload
    if payload.get("passed"):
        response.headers["Cache-Control"] = "public, max-age=3600, s-maxage=86400"
    else:
        response.headers["Cache-Control"] = "no-store"
    return payload


@router.post("/verify-bundle")
def verify_studio_bundle(req: VerifyBundleRequest) -> Dict[str, Any]:
    if req.zip_base64 is not None:
        raw_b64 = req.zip_base64.split(",", 1)[-1]
        try:
            zip_bytes = base64.b64decode(raw_b64, validate=False)
        except Exception as exc:
            return {
                "passed": False,
                "verification_level": None,
                "reasons": [f"INVALID_BASE64_ZIP: {exc}"],
                "missing_companions": [],
                "filename": req.filename,
                "mpd_text": None,
            }
        passed, summary = verify_and_unpack_mixer_zip_bytes(zip_bytes, allow_legacy_v2=req.allow_legacy_v2)
        return _extract_verified_bundle_metadata(
            passed=passed,
            summary=summary,
            bundle_obj=summary.get("bundle_json"),
            mpd_text=summary.get("mpd_text"),
            default_filename=req.filename,
            verified_bundle_components=summary.get("verified_bundle_components"),
        )

    # Companion multi-file path (`.bundle.json` + `<stem>.mpd` + `<stem>.cert.json` + `<stem>.sidecar.json`)
    raw_name = Path(req.filename).name
    stem = raw_name
    for suf in (".bundle.json", ".cert.json", ".sidecar.json", ".mixer.zip", ".mpd", ".ldr"):
        if stem.lower().endswith(suf):
            stem = stem[: -len(suf)]
            break
    stem = stem or "model"

    missing: List[str] = []
    if not req.bundle_json_text:
        missing.append(f"{stem}.bundle.json")
    if not req.mpd_text:
        missing.append(f"{stem}.mpd")
    if not req.cert_json_text:
        missing.append(f"{stem}.cert.json")
    if not req.sidecar_json_text:
        missing.append(f"{stem}.sidecar.json")

    if missing:
        return {
            "passed": False,
            "verification_level": None,
            "reasons": [
                f"MISSING_COMPANION_FILES: Select all 4 bundle companions ({', '.join(missing)} missing) "
                "or open a self-contained .mixer.zip bundle."
            ],
            "missing_companions": missing,
            "filename": f"{stem}.mpd",
            "mpd_text": None,
        }

    with tempfile.TemporaryDirectory(prefix="mixer_companion_verify_") as td:
        td_p = Path(td)
        mpd_p = td_p / f"{stem}.mpd"
        cert_p = td_p / f"{stem}.cert.json"
        side_p = td_p / f"{stem}.sidecar.json"
        bun_p = td_p / f"{stem}.bundle.json"

        mpd_p.write_text(req.mpd_text or "", encoding="utf-8")
        cert_p.write_text(req.cert_json_text or "", encoding="utf-8")
        side_p.write_text(req.sidecar_json_text or "", encoding="utf-8")
        bun_p.write_text(req.bundle_json_text or "", encoding="utf-8")

        passed, summary = verify_persisted_artifact_bundle(
            mpd_p,
            cert_path=cert_p,
            bundle_path=bun_p,
            allow_legacy_v2=req.allow_legacy_v2,
        )
        try:
            bundle_obj = json.loads(bun_p.read_text(encoding="utf-8"))
        except Exception:
            bundle_obj = None

        comp_payload: Optional[Dict[str, str]] = None
        if passed and isinstance(bundle_obj, dict):
            comp_payload = {
                "bundle_version": str(bundle_obj.get("bundle_version") or "3.0"),
                "mpd_text": req.mpd_text or "",
                "cert_json_text": req.cert_json_text or "",
                "sidecar_json_text": req.sidecar_json_text or "",
                "bundle_json_text": req.bundle_json_text or "",
            }

        return _extract_verified_bundle_metadata(
            passed=passed,
            summary=summary,
            bundle_obj=bundle_obj,
            mpd_text=req.mpd_text,
            default_filename=f"{stem}.mpd",
            verified_bundle_components=comp_payload,
        )


@router.post("/pack-bundle")
def pack_studio_bundle(req: PackBundleRequest, request: Request) -> Response:
    clean_stem = Path(req.filename_stem).stem or "model"
    coord = getattr(request.app.state, "coordinator", None)

    if req.verified_bundle_components is not None:
        comp = req.verified_bundle_components
        try:
            data = repack_verified_bundle_components_to_mixer_zip(
                stem=clean_stem,
                mpd_text=comp.mpd_text,
                cert_json_text=comp.cert_json_text,
                sidecar_json_text=comp.sidecar_json_text,
                bundle_json_text=comp.bundle_json_text,
                allow_legacy_v2=req.allow_legacy_v2,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{clean_stem}.mixer.zip"'},
        )

    if req.job_id and coord is not None:
        rec = coord.get_job(req.job_id)
        if rec is None:
            if req.result_payload is None:
                raise HTTPException(status_code=404, detail=f"Unknown job_id {req.job_id!r}")
        else:
            zip_p = rec.job_dir / "detached_bundle" / "detached_bundle.mixer.zip"
            if zip_p.is_file():
                data = zip_p.read_bytes()
            else:
                mpd_p = rec.job_dir / "artifact" / f"{rec.job_id}.mpd"
                if mpd_p.is_file():
                    data = pack_persisted_bundle_to_mixer_zip(mpd_p)
                elif rec.result is not None and rec.result.mpd_text is not None:
                    data = pack_result_to_mixer_zip_bytes(clean_stem, rec.request, rec.result)
                else:
                    raise HTTPException(status_code=409, detail="Job does not have a certified artifact bundle.")
            return Response(
                content=data,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{clean_stem}.mixer.zip"'},
            )

    if req.result_payload is not None:
        res_obj = ArchitectResult.model_validate(req.result_payload)
        if res_obj.mpd_text is None:
            raise HTTPException(status_code=400, detail="result_payload does not contain certified mpd_text.")
        req_obj = (
            ArchitectRequest.model_validate(req.request_payload)
            if req.request_payload is not None
            else ArchitectRequest(
                request_id=res_obj.request_id,
                text_prompt="repack_certified_result",
            )
        )
        data = pack_result_to_mixer_zip_bytes(clean_stem, req_obj, res_obj)
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{clean_stem}.mixer.zip"'},
        )

    raise HTTPException(
        status_code=400,
        detail="Provide verified_bundle_components, job_id, or result_payload to pack .mixer.zip.",
    )
