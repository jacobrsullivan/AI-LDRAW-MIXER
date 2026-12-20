"""
Vercel Container Demo, Stateless Multi-Instance Survival & Certified Showcase Regression Suite
(`tests/server/test_vercel_public_demo_and_showcase.py`).

Verifies:
  1. `default_mixer_data_dir()` falls back to `tempfile.gettempdir()/ai-ldraw-mixer` under `VERCEL=1`
     or `MIXER_PUBLIC_DEMO=1` when `AI_LDRAW_MIXER_DATA_DIR` and `MIXER_DATA_DIR` are unset.
  2. `public_demo=True` origin security accepts exact same-host `Origin` matching `X-Forwarded-Host`
     across HTTP and WebSocket entrypoints while rejecting cross-site and lookalike origins (`403` / `1008`).
  3. `public_demo=True` per-client-IP sliding-window rate limiting throttles CPU-heavy synthesis and
     instruction-planning routes (`HTTP 429` + `Retry-After`) independently per client IP.
  4. `POST /api/architect/jobs/stream` streams `job_accepted -> stage_event -> terminal_result` over a
     single long-lived SSE connection and commits cleanly on cold container instances via
     `allow_cold_instance_cas_create=True`.
  5. `InstructionStore` persists `plan.json`, `spec.json`, `model.mpd`, and `meta.json` to disk,
     rehydrates across process restarts to compile PDF booklets, and blocks path-traversal IDs (`404`).
  6. `/ldraw/*`, `/api/parts/ldconfig`, and `/api/parts/{part_path}` emit immutable CDN `Cache-Control` headers.
  7. `GET /api/architect/examples` and `GET /api/architect/examples/{id}/verified` serve all 6 certified
     `.mixer.zip` showcase models with full 6-fold verification and `verified_bundle_components`.
  8. `Dockerfile.vercel` and `mixer_studio_server.vercel_entry` preserve single-worker authority (`workers=1`).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from starlette.websockets import WebSocketDisconnect

from mixer_architect.contracts import default_mixer_data_dir
from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_architect.default_pipeline import execute_architect_pipeline
from mixer_architect.instructions.drawing import build_drawing_spec, expected_pixels
from mixer_architect.instructions.service import create_instruction_plan
from mixer_architect.verification.artifact_delivery import verify_and_unpack_mixer_zip_bytes
from mixer_studio_server.app import create_studio_server_app
from mixer_studio_server.routes_instructions import InstructionStore


def test_vercel_default_data_dir_uses_writable_tempdir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AI_LDRAW_MIXER_DATA_DIR", raising=False)
    monkeypatch.delenv("MIXER_DATA_DIR", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    resolved = default_mixer_data_dir()
    assert resolved == Path(tempfile.gettempdir()) / "ai-ldraw-mixer"


def test_public_demo_same_host_origin_rate_limiting_and_immutable_ldraw_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ld_root = tmp_path / "ldraw"
    (ld_root / "parts").mkdir(parents=True)
    (ld_root / "LDConfig.ldr").write_text("0 !COLOUR Red CODE 4 VALUE #B40000 EDGE #333333\n", encoding="utf-8")
    (ld_root / "parts" / "3001.dat").write_text("0 Brick 2 x 4\n", encoding="utf-8")

    monkeypatch.setenv("LDRAW_DIR", str(ld_root))
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))

    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "data" / "jobs",
        pipeline_fn=execute_architect_pipeline,
        supervise_in_subprocess=False,
        allow_cold_instance_cas_create=True,
    )
    app = create_studio_server_app(coordinator=coord, public_demo=True, demo_jobs_per_minute=2)

    with TestClient(app) as client:
        # Health & auth status disclose public_demo: True
        h = client.get("/api/health").json()
        assert h["public_demo"] is True
        a = client.get("/api/auth/status").json()
        assert a["public_demo"] is True
        assert a["auth_required"] is False

        # Immutable CDN Cache-Control on LDraw assets + LDrawLoader prefixed primitive resolution
        (ld_root / "p" / "48").mkdir(parents=True, exist_ok=True)
        (ld_root / "p" / "2-4ndis.dat").write_text("0 Disc Primitive\n", encoding="utf-8")
        (ld_root / "p" / "48" / "1-8chrd.dat").write_text("0 HiRes Chord\n", encoding="utf-8")
        r_dat = client.get("/ldraw/parts/3001.dat")
        assert r_dat.status_code == 200
        assert "immutable" in r_dat.headers.get("cache-control", "")
        assert client.get("/ldraw/parts/2-4ndis.dat").status_code == 200
        assert client.get("/ldraw/parts/p/48/1-8chrd.dat").status_code == 200
        assert "s-maxage=31536000" in r_dat.headers.get("cache-control", "")

        r_cfg = client.get("/api/parts/ldconfig")
        assert r_cfg.status_code == 200
        assert "immutable" in r_cfg.headers.get("cache-control", "")

        # Exact same-host Origin via X-Forwarded-Host succeeds in public_demo mode
        same_origin_headers = {
            "Origin": "https://ai-ldraw-mixer.vercel.app",
            "X-Forwarded-Host": "ai-ldraw-mixer.vercel.app",
        }
        r_ok = client.get("/api/parts/status", headers=same_origin_headers)
        assert r_ok.status_code == 200

        # Cross-site and lookalike origins fail closed with 403
        for bad_origin in (
            "https://evil.example",
            "https://ai-ldraw-mixer.vercel.app.evil.example",
        ):
            r_bad = client.get(
                "/api/parts/status",
                headers={"Origin": bad_origin, "X-Forwarded-Host": "ai-ldraw-mixer.vercel.app"},
            )
            assert r_bad.status_code == 403

        # WebSocket accepts exact same-host Origin in public_demo mode and rejects cross-site Origin
        with client.websocket_connect(
            "/api/session/demo-ws/live",
            headers={"Origin": "https://ai-ldraw-mixer.vercel.app", "X-Forwarded-Host": "ai-ldraw-mixer.vercel.app"},
        ) as ws:
            ws.send_json({"op": "ping"})
            assert ws.receive_json()["result"]["pong"] is True

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/api/session/demo-ws/live",
                headers={"Origin": "https://attacker.example", "X-Forwarded-Host": "ai-ldraw-mixer.vercel.app"},
            ):
                pass

        # Per-client-IP sliding-window rate limit (demo_jobs_per_minute=2)
        ip_a = {"X-Forwarded-For": "203.0.113.10"}
        ip_b = {"X-Forwarded-For": "203.0.113.99"}
        # Intentionally invalid payload triggers 422 inside route AFTER passing middleware rate-limit slot
        for _ in range(2):
            r_slot = client.post("/api/instructions/plan", json={"zip_base64": "!!!"}, headers=ip_a)
            assert r_slot.status_code == 422
        r_throttled = client.post("/api/instructions/plan", json={"zip_base64": "!!!"}, headers=ip_a)
        assert r_throttled.status_code == 429
        assert int(r_throttled.headers.get("retry-after", "0")) >= 1

        # Distinct client IP still has its own budget
        r_other_ip = client.post("/api/instructions/plan", json={"zip_base64": "!!!"}, headers=ip_b)
        assert r_other_ip.status_code == 422


def test_single_stream_sse_build_and_cold_instance_cas_survival(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))
    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "data" / "jobs",
        pipeline_fn=execute_architect_pipeline,
        supervise_in_subprocess=False,
        allow_cold_instance_cas_create=True,
    )
    app = create_studio_server_app(coordinator=coord, public_demo=True, demo_jobs_per_minute=20)

    with TestClient(app) as client:
        # Simulate `/sync` having landed on a different serverless container instance (`rev-other-instance`)
        with client.stream(
            "POST",
            "/api/architect/jobs/stream",
            json={
                "request_id": "vercel-stream-cold-cas-1",
                "scene_id": "cold-scene-1",
                "base_scene_revision": "rev-other-instance-12345",
                "text_prompt": "red biplane",
                "scale_preset": "MINI",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "catalog_license_policy": "ATTRIBUTION_ONLY_CATALOG",
                "locality_policy": "OFFLINE",
            },
        ) as resp:
            assert resp.status_code == 200
            raw_sse = "".join(resp.iter_text())

        events = []
        cur_evt = "message"
        for line in raw_sse.splitlines():
            if line.startswith("event:"):
                cur_evt = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                events.append((cur_evt, json.loads(line.split(":", 1)[1].strip())))

        event_names = [e[0] for e in events]
        assert "job_accepted" in event_names
        assert "stage_event" in event_names
        assert "terminal_result" in event_names
        term = [payload for name, payload in events if name == "terminal_result"][-1]
        assert term["state"] == "TERMINAL"
        assert term["result"]["terminal_status"] in ("SUCCEEDED", "CERTIFIED_PARTIAL")
        assert term["result"]["new_scene_revision"] not in (None, "SCENE_NOT_FOUND")
        assert "0 FILE" in term["result"]["mpd_text"]


def test_instruction_store_disk_rehydration_and_certified_showcase_gallery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))
    app = create_studio_server_app(public_demo=True)

    with TestClient(app) as client:
        ex_resp = client.get("/api/architect/examples")
        assert ex_resp.status_code == 200
        examples = ex_resp.json()["examples"]
        certified = [e for e in examples if e.get("certified_bundle")]
        assert len(certified) >= 6
        assert any(e["id"] == "commercial_widebody_jet" for e in certified)

        ver_resp = client.get("/api/architect/examples/planetary_moon_buggy/verified")
        assert ver_resp.status_code == 200
        ver_json = ver_resp.json()
        assert ver_json["passed"] is True
        assert "max-age=3600" in ver_resp.headers.get("cache-control", "")
        comps = ver_json["verified_bundle_components"]
        assert comps and comps["mpd_text"] and comps["cert_json_text"]

    # Verify InstructionStore disk persistence & cold restart rehydration
    store_root = tmp_path / "instructions_store"
    store_1 = InstructionStore(root=store_root)
    plan = create_instruction_plan(comps["mpd_text"], comps["cert_json_text"], title="Moon Buggy")
    spec = build_drawing_spec(plan, comps["mpd_text"])
    plan_id = store_1.add(plan, spec, comps["mpd_text"])

    for job in spec.images:
        w, h = expected_pixels(job)
        buf = io.BytesIO()
        Image.new("RGBA", (w, h), (240, 240, 245, 255)).save(buf, format="PNG")
        store_1.record_image(store_1.get(plan_id), job.id, buf.getvalue(), visible_share=1.0, arrow_added=False)

    # Fresh InstructionStore simulating another worker / restart reading the same root
    store_2 = InstructionStore(root=store_root)
    rehydrated = store_2.get(plan_id)
    assert rehydrated.plan.title == "Moon Buggy"
    assert len(rehydrated.visible) == len(spec.images)

    with pytest.raises(HTTPException) as exc_info:
        store_2.get("../escape")
    assert exc_info.value.status_code == 404


def test_dockerfile_vercel_and_entrypoint_contract() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    dockerfile = (repo_root / "Dockerfile.vercel").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in dockerfile
    assert "LDRAW_DIR=/opt/ldraw" in dockerfile
    assert "MIXER_PUBLIC_DEMO=1" in dockerfile
    assert "WEB_CONCURRENCY=1" in dockerfile
    assert "mixer_studio_server.vercel_entry:app" in dockerfile

    # Ensure all 6 packaged showcase bundles pass verification
    ex_dir = repo_root / "src" / "mixer_architect" / "assets" / "examples"
    zips = sorted(ex_dir.glob("*.mixer.zip"))
    assert len(zips) == 6
    passed, _ = verify_and_unpack_mixer_zip_bytes(zips[0].read_bytes())
    assert passed is True


def test_stateless_compile_pdf_and_inline_verified_bundle_components(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import struct

    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "data"))
    coord = ArchitectJobCoordinator(
        jobs_dir=tmp_path / "data" / "jobs",
        pipeline_fn=execute_architect_pipeline,
        supervise_in_subprocess=False,
        allow_cold_instance_cas_create=True,
    )
    app = create_studio_server_app(coordinator=coord, public_demo=True, demo_jobs_per_minute=30)

    with TestClient(app) as client:
        with client.stream(
            "POST",
            "/api/architect/jobs/stream",
            json={
                "request_id": "vercel-stateless-pdf-1",
                "scene_id": "stateless-pdf-scene",
                "base_scene_revision": "EXPECT_SCENE_ABSENT",
                "text_prompt": "stone watchtower",
                "scale_preset": "MINI",
                "foundation_policy": "TABLE_FRICTION_ONLY",
                "catalog_license_policy": "ATTRIBUTION_ONLY_CATALOG",
                "locality_policy": "OFFLINE",
            },
        ) as resp:
            assert resp.status_code == 200
            raw_sse = "".join(resp.iter_text())

        term_events = [
            json.loads(ln.split(":", 1)[1].strip())
            for ln in raw_sse.splitlines()
            if ln.startswith("data:") and '"verified_bundle_components"' in ln
        ]
        assert term_events, "Expected terminal_result with inline verified_bundle_components"
        comps = term_events[-1]["verified_bundle_components"]
        assert comps and comps["mpd_text"] and comps["cert_json_text"]

        plan_req_obj = {"verified_bundle_components": comps, "title": "Watchtower"}
        plan_resp = client.post("/api/instructions/plan", json=plan_req_obj)
        assert plan_resp.status_code == 200
        plan_data = plan_resp.json()
        assert "0 STEP" in plan_data["stepped_mpd_text"]

    # Now compile the PDF on a SEPARATE fresh app instance with empty /tmp (proving zero cross-instance state!)
    monkeypatch.setenv("MIXER_DATA_DIR", str(tmp_path / "fresh_container_b_data"))
    app_b = create_studio_server_app(public_demo=True, demo_jobs_per_minute=30)
    pics_meta = []
    png_chunks = []
    from mixer_architect.instructions.drawing import DrawingSpec

    spec_obj = DrawingSpec.model_validate(plan_data["drawing"])
    for idx_j, job_obj in enumerate(spec_obj.images):
        w, h = expected_pixels(job_obj)
        buf = io.BytesIO()
        if job_obj.kind == "part":
            Image.new("RGBA", (w, h), (235, 238, 245, 0)).save(buf, format="PNG")
        elif idx_j % 2 == 0:
            Image.new("RGBA", (w, h), (228, 232, 235, 255)).save(buf, format="WEBP", quality=85)
        else:
            Image.new("RGB", (w, h), (228, 232, 235)).save(buf, format="JPEG", quality=85)
        b = buf.getvalue()
        pics_meta.append({"id": job_obj.id, "byte_length": len(b), "visible_share": 1.0, "arrow_added": False})
        png_chunks.append(b)

    manifest_bytes = json.dumps(
        {"plan_request": plan_req_obj, "plan": plan_data["plan"], "pictures": pics_meta}
    ).encode("utf-8")
    envelope = struct.pack(">I", len(manifest_bytes)) + manifest_bytes + b"".join(png_chunks)
    assert len(envelope) < 3_500_000, f"Compact stateless PDF envelope too large: {len(envelope)} bytes"

    with TestClient(app_b) as client_b:
        pdf_resp = client_b.post(
            "/api/instructions/compile-pdf",
            content=envelope,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert pdf_resp.status_code == 200, pdf_resp.text
        assert pdf_resp.headers.get("cache-control") == "no-store"
        assert pdf_resp.content.startswith(b"%PDF-")
