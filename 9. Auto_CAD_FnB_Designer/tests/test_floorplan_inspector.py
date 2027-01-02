"""Tests for v2.2 Architect CAD Floorplan Inspector, Template Generator & 100% Original-Base Passthrough."""

from __future__ import annotations

from pathlib import Path

import ezdxf
from fastapi.testclient import TestClient

from core.brand_manager import load_brand_standards
from core.floorplan_inspector import create_floorplan_template_dxf, inspect_architect_floorplan
from core.tech_drawing_generator import generate_technical_drawings
from main import app

client = TestClient(app)


def _create_freehand_trapezoid_floorplan_dxf(path: Path) -> Path:
    """Create a realistic architect-drawn trapezoid floorplan with slanted right wall & Vietnamese text labels."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    # Slanted trapezoid shop boundary (like user's reference PDF Page 1!)
    msp.add_lwpolyline([(0, 0), (9200, 300), (8400, 6200), (0, 6200)], close=True, dxfattribs={"layer": "Tuong"})

    def add_box_with_text(x1: float, y1: float, x2: float, y2: float, label: str) -> None:
        msp.add_lwpolyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], close=True, dxfattribs={"layer": "NOITHAT"})
        msp.add_text(label, dxfattribs={"layer": "TEXT", "height": 120.0, "insert": (0.5 * (x1 + x2), 0.5 * (y1 + y2))})

    # Freehand kitchen + counter + cashier + 2 dining tables (NO atomic blocks — pure TEXT + boxes!)
    add_box_with_text(4200, 400, 5100, 4220, "Ra đồ")
    add_box_with_text(6800, 1200, 7500, 2400, "Bếp ga công nghiệp")
    add_box_with_text(6800, 400, 7550, 1150, "Xương")
    add_box_with_text(5500, 1600, 6700, 2200, "Bàn chặt")
    add_box_with_text(5500, 400, 7100, 1000, "Kệ bát")
    add_box_with_text(5600, 3200, 6600, 3800, "Thu ngân")
    add_box_with_text(800, 1000, 2000, 2400, "Bàn 4")
    add_box_with_text(800, 3200, 2000, 4600, "Bàn 4")

    doc.saveas(str(path))
    return path


def test_template_floorplan_endpoint_and_generator(tmp_path: Path) -> None:
    res = client.get("/api/template-floorplan?brand_id=pho_ly_quoc_su")
    assert res.status_code == 200
    tpl = tmp_path / "TEMPLATE_MAT_BANG_PLQS.dxf"
    tpl.write_bytes(res.content)
    doc = ezdxf.readfile(str(tpl))
    inserts = {e.dxf.name for e in doc.modelspace().query("INSERT")}
    assert any(n.startswith("SERVE_COUNTER") for n in inserts)
    assert any(n.startswith("GAS_STOVE") for n in inserts)
    assert any(n.startswith("BONE_POT") for n in inserts)
    assert any(n.startswith("CASHIER") for n in inserts)


def test_inspect_freehand_trapezoid_and_deploy_with_passthrough_and_overrides(tmp_path: Path) -> None:
    src_dxf = _create_freehand_trapezoid_floorplan_dxf(tmp_path / "trapezoid_freehand.dxf")

    # 1. Inspect via /api/inspect-floorplan
    ins_res = client.post(
        "/api/inspect-floorplan",
        data={"brand_id": "pho_ly_quoc_su"},
        files={"floorplan_file": ("trapezoid_freehand.dxf", src_dxf.read_bytes(), "application/octet-stream")},
    )
    assert ins_res.status_code == 200
    idata = ins_res.json()
    assert idata["total_seats"] == 8
    assert idata["role_counts"]["TABLE_4"] == 2
    assert idata["role_counts"]["GAS_STOVE"] == 1
    assert idata["role_counts"]["BONE_POT"] == 1
    assert idata["role_counts"]["SERVE_COUNTER"] == 1
    assert idata["role_counts"]["CASHIER"] == 1
    assert idata["detection_breakdown"]["from_text"] >= 7
    assert abs(idata["measured_params"]["counter_len_mm"] - 3820.0) < 20.0

    # 2. Deploy with preserve_original_base=True & explicit user-confirmed overrides
    dep_res = client.post(
        "/api/deploy",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "trapezoid_test",
            "session_id": idata["session_id"],
            "dxf_filename": idata["dxf_filename"],
            "preserve_original_base": "true",
            "counter_len_mm": "3820",
            "side_len_mm": "4370",
            "kitchen_door_w_mm": "1200",
            "ceiling_height_mm": "3100",
        },
    )
    assert dep_res.status_code == 200
    ddata = dep_res.json()
    assert len(ddata["result"]["sheets"]) == 12

    # 3. Verify original trapezoid base block is preserved in output DXF & overrides applied to KT-07 / KT-08
    dl_dxf = client.get(ddata["dxf_download_url"])
    assert dl_dxf.status_code == 200
    out_dxf = tmp_path / "deployed_trapezoid.dxf"
    out_dxf.write_bytes(dl_dxf.content)
    doc = ezdxf.readfile(str(out_dxf))
    assert "ARCHITECT_BASE_ORIG" in doc.blocks
    assert "ARCHITECT_BASE_DIMMED" in doc.blocks
    all_mtext = "\n".join(e.text for e in doc.modelspace().query("MTEXT"))
    assert "L=3820 x H=3100mm" in all_mtext
    assert "L=4370 x H=3100mm" in all_mtext
    assert "BÀN THU NGÂN" in all_mtext
