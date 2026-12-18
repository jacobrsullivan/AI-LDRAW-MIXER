"""Instruction export routes: drawing jobs, picture uploads, the PDF and the stepped LDraw copy."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path
from typing import Any, Dict

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
import pytest
from typer.testing import CliRunner

from mixer_architect.cli import app as cli_app
from mixer_architect.coordinator import ArchitectJobCoordinator
from mixer_architect.identity_and_locks import parse_mpd_world_instances
from mixer_architect.instructions.contracts import InstructionPlan
from mixer_studio_server.app import create_studio_server_app

CORPUS = Path(__file__).resolve().parents[1] / "fixtures/instruction_corpus"
DESK = CORPUS / "38_mahogany_study_writing_desk.mixer.zip"
ROBOT = CORPUS / "19_crimson_bipedal_titan_mech.mixer.zip"


def _client(data_dir: Path, **kwargs: Any) -> TestClient:
    return TestClient(create_studio_server_app(coordinator=ArchitectJobCoordinator(data_dir / "jobs"), **kwargs))


def _request(bundle: Path = DESK, **extra: Any) -> Dict[str, Any]:
    return {"zip_base64": base64.b64encode(bundle.read_bytes()).decode("ascii"), "title": bundle.name, **extra}


def _pixels(job: Dict[str, Any]) -> tuple[int, int]:
    return round(job["width_mm"] / 25.4 * 300), round(job["height_mm"] / 25.4 * 300)


def _png(width: int, height: int, seed: int = 0) -> bytes:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle([seed % 50, 5, width - 9, height - 9], fill=(30 + seed % 200, 90, 160, 255))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _upload_all(client: TestClient, body: Dict[str, Any], **query: Any) -> None:
    for n, job in enumerate(body["drawing"]["images"]):
        width, height = (300, 200) if job["kind"] == "part" else _pixels(job)
        url = f"/api/instructions/{body['plan_id']}/images/{job['id']}"
        resp = client.put(url, content=_png(width, height, n), params=query)
        assert resp.status_code == 200, resp.text


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    return _client(tmp_path_factory.mktemp("instructions"))


@pytest.fixture(scope="module")
def desk(client: TestClient) -> Dict[str, Any]:
    resp = client.post("/api/instructions/plan", json=_request())
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_plan_comes_with_a_drawing_job_for_every_picture(desk: Dict[str, Any]) -> None:
    plan = InstructionPlan.model_validate(desk["plan"])
    assert plan.checks.passed and plan.title == "38 mahogany study writing desk"
    ids = [j["id"] for j in desk["drawing"]["images"]]
    assert len(ids) == len(set(ids))
    steps = sum(len(a.steps) for a in plan.assemblies)
    assert len(ids) == steps + len(plan.assemblies) + len(plan.parts_list)
    assert set(desk["drawing"]["bricks"]) == set(desk["drawing"]["orders"]["main"])


def test_cameras_never_mirror_the_model(desk: Dict[str, Any]) -> None:
    """LDraw coordinates are right-handed, so a true view needs right x up = toward the reader."""
    for job in desk["drawing"]["images"]:
        camera = job["camera"]
        right, up, toward = (np.array(camera[k]) for k in ("right", "up", "toward"))
        assert np.allclose(np.cross(right, up), toward, atol=1e-5)
    turned = {tuple(j["camera"]["up"]) for j in desk["drawing"]["images"] if j["kind"] == "step"}
    assert len(turned) == 2, "the desk is drawn both upright and turned over"


def test_one_scale_and_one_place_per_assembly_and_side(desk: Dict[str, Any]) -> None:
    steps = [j for j in desk["drawing"]["images"] if j["kind"] == "step"]
    assert len({j["mm_per_ldu"] for j in steps}) == 1
    assert len({(tuple(j["camera"]["up"]), tuple(j["camera"]["center"])) for j in steps}) == 2


def test_pdf_needs_every_picture_and_is_repeatable(client: TestClient) -> None:
    body = client.post("/api/instructions/plan", json=_request()).json()
    early = client.post(f"/api/instructions/{body['plan_id']}/pdf")
    assert early.status_code == 409 and early.json()["detail"]["code"] == "MISSING_PICTURE"

    _upload_all(client, body)
    first = client.post(f"/api/instructions/{body['plan_id']}/pdf")
    assert first.status_code == 200, first.text
    assert first.content.startswith(b"%PDF-") and first.headers["content-type"] == "application/pdf"
    assert 'filename="38-mahogany-study-writing-desk-instructions.pdf"' in first.headers["content-disposition"]
    assert first.content == client.post(f"/api/instructions/{body['plan_id']}/pdf").content


@pytest.mark.parametrize("page_size", ["a4", "letter"])
def test_sub_assemblies_paper_sizes_and_density_lay_out(client: TestClient, page_size: str) -> None:
    options = {"page_size": page_size, "theme": "print", "density": "expert"}
    body = client.post("/api/instructions/plan", json=_request(ROBOT, options=options)).json()
    assert len(body["plan"]["assemblies"]) > 1
    _upload_all(client, body)
    resp = client.post(f"/api/instructions/{body['plan_id']}/pdf")
    assert resp.status_code == 200, resp.text


def test_a_hidden_part_without_an_arrow_stops_the_booklet(client: TestClient) -> None:
    body = client.post("/api/instructions/plan", json=_request()).json()
    _upload_all(client, body)
    step = next(j for j in body["drawing"]["images"] if j["kind"] == "step" and j["arrow"] is None)
    url = f"/api/instructions/{body['plan_id']}/images/{step['id']}"
    client.put(url, content=_png(*_pixels(step)), params={"visible_share": 0.1})
    refused = client.post(f"/api/instructions/{body['plan_id']}/pdf")
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "HIDDEN_PART"

    client.put(url, content=_png(*_pixels(step)), params={"visible_share": 0.1, "arrow_added": True})
    assert client.post(f"/api/instructions/{body['plan_id']}/pdf").status_code == 200


def test_bad_pictures_are_refused(client: TestClient, desk: Dict[str, Any]) -> None:
    base = f"/api/instructions/{desk['plan_id']}/images"
    step = next(j for j in desk["drawing"]["images"] if j["kind"] == "step")
    assert client.put(f"{base}/not-in-the-plan", content=_png(64, 64)).status_code == 404
    assert client.put(f"{base}/..%2F..%2Fescape", content=_png(64, 64)).status_code == 404
    assert client.put(f"{base}/{step['id']}", content=b"not a picture").status_code == 400
    assert client.put(f"{base}/{step['id']}", content=_png(64, 64)).status_code == 400
    assert client.put("/api/instructions/ins_unknown/images/x", content=b"").status_code == 404


def test_only_verified_models_are_accepted(client: TestClient) -> None:
    junk = client.post("/api/instructions/plan", json={"zip_base64": base64.b64encode(b"junk").decode()})
    assert junk.status_code == 422 and junk.json()["detail"]["code"] == "NOT_VERIFIED"
    not_base64 = client.post("/api/instructions/plan", json={"zip_base64": "***"})
    assert not_base64.status_code == 422 and not_base64.json()["detail"]["code"] == "INVALID_BUNDLE"


def test_unpacked_bundles_are_verified_too(client: TestClient) -> None:
    with zipfile.ZipFile(DESK) as z:
        files = {n.split(".", 1)[1].replace(".", "_") + "_text": z.read(n).decode("utf-8") for n in z.namelist()}
    good = client.post("/api/instructions/plan", json={"verified_bundle_components": files, "title": DESK.name})
    assert good.status_code == 200, good.text
    files["mpd_text"] = files["mpd_text"].replace("1 70 ", "1 4 ", 1)
    changed = client.post("/api/instructions/plan", json={"verified_bundle_components": files})
    assert changed.status_code == 422 and changed.json()["detail"]["code"] == "NOT_VERIFIED"


def test_routes_need_a_session_and_the_right_origin(tmp_path: Path) -> None:
    locked = _client(tmp_path, auth_token="test-only-token")
    assert locked.post("/api/instructions/plan", json=_request()).status_code == 401
    assert locked.put("/api/instructions/x/images/y", content=b"").status_code == 401
    foreign = _client(tmp_path / "b").post(
        "/api/instructions/plan", json=_request(), headers={"Origin": "https://example.com"}
    )
    assert foreign.status_code == 403


def test_old_plans_are_dropped(tmp_path: Path) -> None:
    client = _client(tmp_path)
    store = client.app.state.instruction_store  # type: ignore[attr-defined]
    body = client.post("/api/instructions/plan", json=_request()).json()
    folder = store.root / body["plan_id"]
    assert folder.is_dir()
    store.ttl_s = -1.0
    assert client.post(f"/api/instructions/{body['plan_id']}/pdf").status_code == 404
    assert not folder.exists()


def test_stepped_copy_has_the_same_bricks(client: TestClient) -> None:
    body = client.post("/api/instructions/plan", json=_request(ROBOT)).json()
    text = client.get(f"/api/instructions/{body['plan_id']}/stepped.mpd").text
    assert "Not the certified model file" in text
    leaves, _ = parse_mpd_world_instances(text, default_parent_color=15)

    def key(part: str, color: int, at: Any, rot: Any) -> tuple:
        return part, color, tuple(np.round(at, 3) + 0.0), tuple(np.round(np.ravel(rot), 3) + 0.0)

    copied = sorted(key(x.part_id.lower(), x.resolved_color_id, x.world_t_rounded, x.world_R_rounded) for x in leaves)
    bricks = body["drawing"]["bricks"].values()
    assert copied == sorted(key(b["part_id"], b["color_id"], b["position"], b["rotation"]) for b in bricks)
    steps = [line for line in text.splitlines() if line == "0 STEP" or line.startswith("0 ROTSTEP")]
    assert len(steps) == sum(len(a["steps"]) for a in body["plan"]["assemblies"])
    assert all(line == "0 STEP" or line.endswith(" ABS") for line in steps)


def test_command_line_writes_a_checked_plan(tmp_path: Path) -> None:
    run = CliRunner().invoke
    out, stepped = tmp_path / "plan.json", tmp_path / "desk.instructions.mpd"
    done = run(cli_app, ["instructions", str(DESK), "--plan-only", "-o", str(out), "--stepped-mpd", str(stepped)])
    assert done.exit_code == 0, done.output
    assert InstructionPlan.model_validate(json.loads(out.read_text())).checks.passed
    assert "0 STEP" in stepped.read_text()

    assert run(cli_app, ["instructions", str(DESK)]).exit_code == 2
    broken = tmp_path / "broken.mixer.zip"
    broken.write_bytes(b"junk")
    assert run(cli_app, ["instructions", str(broken), "--plan-only"]).exit_code == 1


def test_nested_subassemblies_never_interrupt_outer_subassembly_and_20_colors_lay_out(tmp_path: Path) -> None:
    from mixer_architect.instructions.booklet import _Booklet, build_booklet_pdf
    from mixer_architect.instructions.contracts import (
        InstructionOptions,
        InstructionStep,
        PageSize,
        Side,
        StepKind,
    )
    from mixer_architect.instructions.drawing import build_drawing_spec, expected_pixels

    with zipfile.ZipFile(ROBOT) as z:
        mpd = z.read(next(n for n in z.namelist() if n.endswith(".mpd"))).decode("utf-8")
        cert = z.read(next(n for n in z.namelist() if n.endswith(".cert.json"))).decode("utf-8")
    from mixer_architect.instructions.service import create_instruction_plan

    base_plan = create_instruction_plan(mpd, cert, options=InstructionOptions(page_size=PageSize.LETTER), title="mech")
    # Synthesize a depth-2 nested layout check: parent sub-1 attaches child sub-2, so sub-2 must lay out first as Sub-assembly 1.
    sub1 = base_plan.assemblies[1].model_copy(deep=True)
    sub2 = base_plan.assemblies[2].model_copy(deep=True)
    sub1.copies[0] = [*sub1.copies[0], *sub2.copies[0]]
    sub1.steps.append(
        InstructionStep(
            number=len(sub1.steps) + 1,
            kind=StepKind.ATTACH_SUBASSEMBLY,
            instance_ids=list(sub2.copies[0]),
            lots=[],
            pressed_from=Side.ABOVE,
            subassembly_id=sub2.id,
        )
    )
    main = base_plan.main.model_copy(deep=True)
    main.steps = [s for s in main.steps if s.subassembly_id != sub2.id]
    for k, s in enumerate(main.steps, start=1):
        s.number = k
        if s.subassembly_id == sub1.id:
            s.instance_ids = list(sub1.copies[0])
    nested_plan = base_plan.model_copy(update={"assemblies": [main, sub1, sub2]})
    # Pad distinct display colors past 12 to exercise the 2-column 'What you need' table on US Letter.
    extra_rows = []
    for idx in range(16):
        r = nested_plan.parts_list[0].model_copy(
            update={"color_name": f"Palette {idx + 1}", "color_hex": f"#{idx * 10:02x}4466", "owned_quantity": 0}
        )
        extra_rows.append(r)
    spec = build_drawing_spec(nested_plan, mpd)
    images = {}
    for job in spec.images:
        p = tmp_path / f"{job.id}.png"
        p.write_bytes(_png(*expected_pixels(job)))
        images[job.id] = p
    data = _Booklet(nested_plan, spec, images).data()
    sub_sequence = [p["sub"]["title"] for p in data["pages"] if p["sub"] is not None]
    # Sub-assembly 1 pages must appear contiguously before Sub-assembly 2 pages, with zero interleaving.
    seen_titles: list[str] = []
    for title in sub_sequence:
        if not seen_titles or seen_titles[-1] != title:
            assert title not in seen_titles, f"Sub-assembly pages were split/interleaved: {sub_sequence}"
            seen_titles.append(title)
    assert seen_titles == ["Sub-assembly 1", "Sub-assembly 2"]

    many_color_plan = base_plan.model_copy(update={"parts_list": [*base_plan.parts_list, *extra_rows[:14]]})
    many_spec = build_drawing_spec(many_color_plan, mpd)
    for job in many_spec.images:
        if job.id not in images:
            p = tmp_path / f"{job.id}.png"
            p.write_bytes(_png(*expected_pixels(job)))
            images[job.id] = p
    pdf = build_booklet_pdf(many_color_plan, many_spec, images)
    assert pdf.startswith(b"%PDF-")
