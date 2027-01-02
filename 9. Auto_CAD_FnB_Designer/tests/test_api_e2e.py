"""Stage 4 end-to-end FastAPI & Web UI reverse-verification tests."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_ui_and_site_template_endpoints() -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "Auto CAD FnB Designer" in res.text

    tpl_res = client.get("/api/site-template")
    assert tpl_res.status_code == 200
    assert len(tpl_res.content) > 1000


def test_full_api_workflow_plan_and_deploy_json_and_download(tmp_path: Path) -> None:
    # 1. List brands
    b_res = client.get("/api/brands")
    assert b_res.status_code == 200
    brands = b_res.json()["brands"]
    assert any(b["brand_id"] == "pho_ly_quoc_su" for b in brands)

    # 2. Generate 3 plans from a JSON survey payload (simulating `8. Web app do hien trang`)
    site_payload = {
        "site_id": "test_api_shop",
        "width_mm": 6200,
        "depth_mm": 13500,
        "obstacles": [{"kind": "COLUMN", "polygon": [[0, 6000], [300, 6000], [300, 6300], [0, 6300]]}],
    }
    plan_res = client.post(
        "/api/plan",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "api_test_quan",
            "floor_mode": "GROUND_FULL",
            "kitchen_counter_mode": "AUTO",
        },
        files={"site_file": ("site.json", json.dumps(site_payload).encode("utf-8"), "application/json")},
    )
    assert plan_res.status_code == 200
    pdata = plan_res.json()
    assert len(pdata["plans"]) == 3
    pa1 = pdata["plans"][0]
    assert pa1["plan"]["collision_free"] is True
    assert pa1["scorecard"]["score"] >= 70

    # 3. Deploy technical drawings (MB-01..MB-04 + BOQ.xlsx) from PA1
    dep_res = client.post(
        "/api/deploy",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "api_test_quan",
            "session_id": pdata["session_id"],
            "dxf_filename": pa1["dxf_filename"],
        },
    )
    assert dep_res.status_code == 200
    ddata = dep_res.json()
    assert ddata["scorecard"]["overall_flag"] == "GREEN"

    # 4. Reverse-verify downloading generated DXF and BOQ.xlsx
    dl_dxf = client.get(ddata["dxf_download_url"])
    assert dl_dxf.status_code == 200
    saved_dxf = tmp_path / "downloaded_MB01_MB04.dxf"
    saved_dxf.write_bytes(dl_dxf.content)
    doc = ezdxf.readfile(str(saved_dxf))
    assert len(list(doc.modelspace())) > 20

    dl_boq = client.get(ddata["boq_download_url"])
    assert dl_boq.status_code == 200
    assert len(dl_boq.content) > 2000

    # 5. Verify PNG preview generated & downloadable for MB-01..MB-04
    assert ddata.get("preview_png_url") is not None
    dl_png = client.get(ddata["preview_png_url"])
    assert dl_png.status_code == 200
    assert "image/png" in dl_png.headers.get("content-type", "").lower()
    assert dl_png.content.startswith(b"\x89PNG")

    # 6. Verify 4-page A3 PDF generated & downloadable for MB-01..MB-04
    from pypdf import PdfReader

    assert ddata.get("pdf_download_url") is not None
    dl_pdf = client.get(ddata["pdf_download_url"])
    assert dl_pdf.status_code == 200
    assert "application/pdf" in dl_pdf.headers.get("content-type", "").lower()
    assert dl_pdf.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(dl_pdf.content))
    assert len(reader.pages) == 4


def test_api_plan_accepts_survey_zip() -> None:
    payload = {
        "schemaVersion": "1.4",
        "projectId": "zip_e2e_01",
        "meta": {"name": "PLQS Zip Test"},
        "rooms": [
            {
                "roomId": "r1",
                "name": "Mặt bằng trệt",
                "vertices": [
                    {"id": "v1", "x": 0, "y": 0},
                    {"id": "v2", "x": 6000, "y": 0},
                    {"id": "v3", "x": 6000, "y": 13000},
                    {"id": "v4", "x": 0, "y": 13000},
                ],
                "walls": [
                    {
                        "id": "w1",
                        "startVertexId": "v1",
                        "endVertexId": "v2",
                        "isFacade": True,
                        "openings": [{"type": "door", "offsetFromStart": 2200, "width": 1600}],
                    }
                ],
                "columns": [
                    {"kind": "column", "shape": "rect", "x": 150, "y": 6000, "width": 300, "depth": 300, "rotationDeg": 0}
                ],
            }
        ],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    res = client.post(
        "/api/plan",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "zip_test_quan",
            "floor_mode": "GROUND_FULL",
            "kitchen_counter_mode": "AUTO",
        },
        files={"site_file": ("hien_trang.survey.zip", buf.getvalue(), "application/zip")},
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["plans"]) >= 1
    assert abs(data["site"]["frontage_w_mm"] - 6000.0) < 1.0
    assert abs(data["site"]["depth_mm"] - 13000.0) < 1.0


def test_api_inspect_site_and_plan_with_app8_dxf_and_error_handling() -> None:
    from tests.test_site_parser import _sample_app8_minimal_dxf_bytes

    dxf_bytes = _sample_app8_minimal_dxf_bytes()
    # 1. Inspect App 8 DXF immediately (0 deg & 90 deg rotation)
    ins_res = client.post(
        "/api/inspect-site",
        data={"frontage_rotation_deg": "0"},
        files={"site_file": ("Cong_trinh_29_12_2026.dxf", dxf_bytes, "application/octet-stream")},
    )
    assert ins_res.status_code == 200
    ins_data = ins_res.json()
    assert ins_data["source_format"] == "DXF từ App Đo Hiện Trạng"
    assert abs(ins_data["site"]["frontage_w_mm"] - 5000.0) < 1.0
    assert abs(ins_data["site"]["depth_mm"] - 13500.0) < 1.0
    assert ins_data["summary"]["doors"] == 1
    assert ins_data["summary"]["obstacles"] == 1

    ins_rot = client.post(
        "/api/inspect-site",
        data={"frontage_rotation_deg": "90"},
        files={"site_file": ("Cong_trinh_29_12_2026.dxf", dxf_bytes, "application/octet-stream")},
    )
    assert ins_rot.status_code == 200
    assert abs(ins_rot.json()["site"]["frontage_w_mm"] - 13500.0) < 1.0

    # 2. Generate 3 plans from App 8 DXF -> all 3 collision-free!
    plan_res = client.post(
        "/api/plan",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "Cong_trinh_29_12_2026",
            "floor_mode": "GROUND_FULL",
            "kitchen_counter_mode": "SPLIT_COUNTER_KITCHEN",
        },
        files={"site_file": ("Cong_trinh_29_12_2026.dxf", dxf_bytes, "application/octet-stream")},
    )
    assert plan_res.status_code == 200
    pdata = plan_res.json()
    assert len(pdata["plans"]) == 3
    assert all(p["plan"]["collision_free"] is True for p in pdata["plans"])

    # 3. Corrupted / unsupported file returns clean 400 (NEVER 500 Internal Server Error!)
    bad_dxf = client.post(
        "/api/inspect-site",
        files={"site_file": ("broken.dxf", b"NOT A REAL DXF CONTENT", "application/octet-stream")},
    )
    assert bad_dxf.status_code == 400
    assert "detail" in bad_dxf.json()

    bad_ext = client.post(
        "/api/plan",
        files={"site_file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert "detail" in bad_ext.json()

    bad_deploy = client.post(
        "/api/deploy",
        files={"approved_file": ("bad.txt", b"hello", "text/plain")},
    )
    assert bad_deploy.status_code == 400
    assert "detail" in bad_deploy.json()


def test_api_plan_update_edited_blocks_recomputes_seats_collision_and_dxf(tmp_path: Path) -> None:
    # 1. Generate a valid session and pick the first layout option
    plan_res = client.post(
        "/api/plan",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "update_e2e_shop",
            "floor_mode": "GROUND_FULL",
            "kitchen_counter_mode": "SPLIT_COUNTER_KITCHEN",
            "width_mm": "6000",
            "depth_mm": "13000",
        },
    )
    assert plan_res.status_code == 200
    pdata = plan_res.json()
    session_id = pdata["session_id"]
    pa1 = pdata["plans"][0]["plan"]
    old_seats = pa1["total_seats"]

    edited_blocks = [dict(b) for b in pa1["placed_blocks"]]
    table_indices = [
        idx for idx, b in enumerate(edited_blocks)
        if str(b.get("role", "")).startswith("TABLE_") and int(b.get("seats", 0)) > 0
    ]
    assert len(table_indices) >= 2

    # 2. Move first table (+150 mm X, +90 deg) and remove second table
    move_idx = table_indices[0]
    remove_idx = table_indices[1]
    edited_blocks[move_idx]["x"] = float(edited_blocks[move_idx]["x"]) + 150.0
    edited_blocks[move_idx]["rotation_deg"] = (float(edited_blocks[move_idx]["rotation_deg"]) + 90.0) % 360.0
    removed_seats = int(edited_blocks[remove_idx]["seats"])
    edited_blocks.pop(remove_idx)

    # 3. POST /api/plan/update and verify recomputed seats, collision_report, scorecard & DXF
    upd_res = client.post(
        "/api/plan/update",
        json={
            "session_id": session_id,
            "plan_id": pa1["plan_id"],
            "placed_blocks": edited_blocks,
        },
    )
    assert upd_res.status_code == 200
    udata = upd_res.json()
    assert udata["session_id"] == session_id
    assert udata["plan"]["total_seats"] == old_seats - removed_seats

    rep = udata["collision_report"]
    for key in (
        "passed",
        "out_of_bounds_indices",
        "overlapping_pairs",
        "obstacle_collisions",
        "aisle_connected",
        "min_aisle_mm",
    ):
        assert key in rep

    sc = udata["scorecard"]
    assert isinstance(sc.get("score"), (int, float))
    assert sc.get("overall_flag") in ("GREEN", "YELLOW", "RED")

    dl_dxf = client.get(udata["download_url"])
    assert dl_dxf.status_code == 200
    saved_dxf = tmp_path / udata["dxf_filename"]
    saved_dxf.write_bytes(dl_dxf.content)
    doc = ezdxf.readfile(str(saved_dxf))
    assert len(list(doc.modelspace())) > 10

    # 4. Path-traversal session_id must be rejected with HTTP 400
    evil_res = client.post(
        "/api/plan/update",
        json={
            "session_id": "../evil",
            "plan_id": pa1["plan_id"],
            "placed_blocks": edited_blocks,
        },
    )
    assert evil_res.status_code == 400
