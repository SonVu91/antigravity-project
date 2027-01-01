"""Stage 4 end-to-end FastAPI & Web UI reverse-verification tests."""

from __future__ import annotations

import json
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
