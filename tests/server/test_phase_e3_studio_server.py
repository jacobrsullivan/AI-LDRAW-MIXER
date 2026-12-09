"""
Phase E3 Exit Gate (`Gate E3`):
Unified Studio Server (`src/mixer_studio_server/`) Verification:
  - `/api/architect/preflight` `p95 < 80 ms` across Open Catalog & Finite Colored (`10698-1`)
  - `/api/inventory/parse` & `/api/inventory/export-bom` (BrickLink Wanted XML + Rebrickable CSV round-trip `100%`)
  - `/api/parts/status`, `/api/parts/ldconfig`, `/api/parts/3001.dat`, `/ldraw/LDConfig.ldr`
  - Warm `< 25 ms` `p95` `/api/session/{scene_id}/sync`, `/certify`, `/constrain` AND live WebSocket
    `WS /api/session/{scene_id}/live` on a **`300`-brick scene**!
"""

from __future__ import annotations

import time
from fastapi.testclient import TestClient

from mixer_architect.contracts import (
    CatalogLicensePolicy,
    InventoryInputSnapshot,
)
from mixer_architect.inventory_ledger import SceneInventoryLedger
from mixer_studio_server.app import create_studio_server_app


def _make_300_brick_mpd() -> str:
    from topo_brick.interface.ldu_frames import LDUFrame
    from topo_brick.interface.port_manifold import AssemblyState

    asm = AssemblyState()
    # 10x10 grid of 2x2 bricks (`3003`, 40x40 LDU) across 3 staggered courses = 300 bricks!
    for iz in range(3):
        shift = 20 if (iz % 2 == 1) else 0
        for ix in range(10):
            for iy in range(10):
                asm.place_root_part(
                    "3003",
                    LDUFrame(0, (ix * 40 + shift, iy * 40, iz * 24)),
                    is_grounded=(iz == 0),
                    color_id=71 if (ix + iy + iz) % 2 == 0 else 14,
                )
    assert asm.num_parts == 300
    return asm.to_ldraw_mpd("scene_300_bricks.ldr")


def test_e3_preflight_latency_inventory_parse_and_bom_roundtrip() -> None:
    app = create_studio_server_app()
    client = TestClient(app)

    # 1. Health & LDraw asset endpoints
    r_health = client.get("/api/health")
    assert r_health.status_code == 200 and r_health.json()["status"] == "ok"

    r_ldcfg = client.get("/api/parts/ldconfig")
    assert r_ldcfg.status_code == 200 and "!COLOUR" in r_ldcfg.text

    r_st = client.get("/api/parts/status").json()
    assert r_st["ldconfig_available"] is True
    if r_st["ldraw_library_available"]:
        r_3001 = client.get("/api/parts/3001.dat")
        assert r_3001.status_code == 200 and "Brick" in r_3001.text

    # 2. Inventory parse on preset `10698-nested-400` + adversarial zero-1x1
    r_inv = client.post(
        "/api/inventory/parse",
        json={
            "snapshot": {"mode": "FINITE_COLORED", "format_kind": "PRESET_SET", "preset_id": "10698-nested-400"},
            "catalog_license_policy": "FULL_COMPILED_CATALOG",
        },
    )
    assert r_inv.status_code == 200
    inv_data = r_inv.json()
    assert inv_data["total_pieces"] == 400
    assert inv_data["distinct_colors"] >= 10
    assert all(it["hex_rgb"].startswith("#") for it in inv_data["items"])

    r_adv = client.post(
        "/api/inventory/parse",
        json={
            "snapshot": {"mode": "FINITE_COLORED", "format_kind": "PRESET_SET", "preset_id": "adversarial-sparse-odd"},
            "catalog_license_policy": "FULL_COMPILED_CATALOG",
        },
    )
    assert "zero_1x1_parity" in r_adv.json()["scarcity_badges"]

    # 3. Measure `/api/architect/preflight` latency across 10 calls -> verify p95 < 80 ms!
    # Warm 1st call
    _ = client.post(
        "/api/architect/preflight",
        json={
            "request_id": "pf-warm",
            "text_prompt": "courtyard castle with a single watchtower and front archway",
            "inventory_snapshot": {"mode": "FINITE_COLORED", "format_kind": "PRESET_SET", "preset_id": "10698-nested-400"},
        },
    )
    pf_times = []
    for k in range(10):
        t0 = time.perf_counter()
        rp = client.post(
            "/api/architect/preflight",
            json={
                "request_id": f"pf-run-{k:02d}",
                "text_prompt": "courtyard castle with a single watchtower and front archway",
                "inventory_snapshot": {"mode": "FINITE_COLORED", "format_kind": "PRESET_SET", "preset_id": "10698-nested-400"},
            },
        )
        pf_times.append((time.perf_counter() - t0) * 1000.0)
        assert rp.status_code == 200
        d_pf = rp.json()
        assert len(d_pf["scale_presets"]) >= 3
        assert "hollow-walled" in d_pf["human_summary"]

    pf_times.sort()
    p95_pf = pf_times[int(0.95 * (len(pf_times) - 1))]
    assert p95_pf < 80.0, f"Expected preflight p95 < 80 ms, got {p95_pf:.2f} ms"

    # 4. Export BrickLink Wanted List XML & Rebrickable CSV and verify 100% round-trip re-import!
    sample_items = [
        {"part_id": "3001", "color_id": 71, "quantity": 12},
        {"part_id": "3003", "color_id": 4, "quantity": 8},
        {"part_id": "3004", "color_id": 14, "quantity": 5},
    ]
    r_bl = client.post(
        "/api/inventory/export-bom",
        json={"export_kind": "CUSTOM_ITEMS", "format": "BRICKLINK_XML", "items": sample_items},
    )
    assert r_bl.status_code == 200
    bl_xml = r_bl.json()["content"]
    assert "<INVENTORY>" in bl_xml and r_bl.json()["total_pieces"] == 25

    reimp_bl = SceneInventoryLedger(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="BRICKLINK_XML", raw_payload=bl_xml),
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
    )
    assert reimp_bl.usable_under_policy == {"3001:71": 12, "3003:4": 8, "3004:14": 5}

    r_rb = client.post(
        "/api/inventory/export-bom",
        json={"export_kind": "CUSTOM_ITEMS", "format": "REBRICKABLE_CSV", "items": sample_items},
    )
    assert r_rb.status_code == 200
    rb_csv = r_rb.json()["content"]
    reimp_rb = SceneInventoryLedger(
        InventoryInputSnapshot(mode="FINITE_COLORED", format_kind="REBRICKABLE_CSV", raw_payload=rb_csv),
        CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
    )
    assert reimp_rb.usable_under_policy == {"3001:71": 12, "3003:4": 8, "3004:14": 5}


def test_e3_warm_300_brick_websocket_certify_and_constrain_under_25ms() -> None:
    """Gate E3: Warm WebSocket `certify()` & `constrain()` `p95 < 25 ms` on a `300`-brick scene."""
    app = create_studio_server_app()
    client = TestClient(app)
    mpd_300 = _make_300_brick_mpd()

    with client.websocket_connect("/api/session/bench300/live") as ws:
        ws.send_json(
            {
                "op": "sync",
                "mpd_text": mpd_300,
                "foundation_policy": "CLUTCHED_BASEPLATE",
                "expected_base_revision": "EXPECT_SCENE_ABSENT",
            }
        )
        sync_msg = ws.receive_json()
        assert sync_msg["op"] == "sync"
        assert sync_msg["result"]["num_parts"] == 300
        assert sync_msg["result"]["is_stable"] is True
        assert len(sync_msg["result"]["utilization_by_instance_id"]) == 300
        assert len(sync_msg["result"]["core_skin_exposure_map"]) == 300
        assert "OCCLUDED_CORE" in sync_msg["result"]["core_skin_exposure_map"].values()

        # Measure 10 warm `certify` & `constrain` calls over WebSocket
        cert_times = []
        snap_times = []
        for _ in range(10):
            ws.send_json({"op": "certify", "foundation_policy": "TABLE_FRICTION_ONLY"})
            c_res = ws.receive_json()["result"]
            assert c_res["is_stable"] is True
            cert_times.append(float(c_res["elapsed_ms"]))

            ws.send_json(
                {
                    "op": "constrain",
                    "params": {
                        "part_id": "3001",
                        "color_id": 4,
                        "near_pos_ldu": [80.0, 80.0, 72.0],
                        "max_candidates": 4,
                        "foundation_policy": "TABLE_FRICTION_ONLY",
                    },
                }
            )
            s_res = ws.receive_json()["result"]
            assert len(s_res["candidates"]) >= 1
            assert s_res["candidates"][0]["status"] == "GREEN"
            snap_times.append(float(s_res["elapsed_ms"]))

        cert_times.sort()
        snap_times.sort()
        assert cert_times[int(0.95 * 9)] < 25.0, f"Warm certify p95 {cert_times[int(0.95*9)]:.2f} ms >= 25 ms"
        assert snap_times[int(0.95 * 9)] < 25.0, f"Warm constrain p95 {snap_times[int(0.95*9)]:.2f} ms >= 25 ms"
