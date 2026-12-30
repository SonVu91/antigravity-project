"""Kiểm thử Tiêu chuẩn Điện – Nước (MEP) Khu Bếp v6 & Bản Vẽ Bổ Điện Nước CAD."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agents.auto_solver import solve_layout
from agents.bom_mep_exporter import compute_mep_points, export_mep_cad_sheet
from agents.universal_engine import compile_universal
from main import app


def test_kitchen_i_shape_mep_standard_all_four_tiers(tmp_path: Path):
    """Bếp chữ I 5400mm (FRIDGE + SINK + COOKTOP + OVEN_BASE + TALL_PANTRY): đủ 4 tầng MEP chuẩn xưởng."""
    spec = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=5400.0,
        height=2700.0,
        required_features=["FRIDGE", "SINK", "COOKTOP", "OVEN_BASE", "TALL_PANTRY"],
        oven_placement="BASE",
        oven_width=600.0,
        oven_height=380.0,
    )["PA1_BALANCED"]
    spec.overrides.counter_height = 860.0

    comp = compile_universal(spec)
    assert comp.audit_report.status != "BLOCK", [a.message for a in comp.audit_report.items]

    pts = compute_mep_points(spec, compiled=comp)
    by_code = {p["code"]: p for p in pts}

    # 1. Tầng nước: gộp tim khoang chậu (Cấp Ø21 Z=500, Thoát Ø48/60 Z=400)
    assert by_code["CAP_NUOC_NONG_LANH"]["elevation_z"] == 500.0
    assert by_code["THOAT_NUOC_CHAU"]["elevation_z"] == 400.0
    assert abs(by_code["CAP_NUOC_NONG_LANH"]["seg_x"] - by_code["THOAT_NUOC_CHAU"]["seg_x"]) < 0.1

    # 2. Tầng điện gầm tủ dưới: Z = 580mm
    assert by_code["O_CAM_TU_LANH"]["elevation_z"] == 580.0
    assert by_code["O_CAM_MAY_LOC_NUOC"]["elevation_z"] == 580.0
    assert by_code["O_CAM_BEP_TU"]["elevation_z"] == 580.0
    # Lò nướng/vi sóng: CẤM đặt sau lưng lò -> đẩy sang khoang kề bên
    oven_pt = by_code["CB_LO_NUONG_20A"]
    assert oven_pt["elevation_z"] == 580.0
    assert oven_pt["placed_in_module_id"] != oven_pt["module_id"]

    # 3. Tầng kính ốp: Z = 860 + 290 = 1150mm
    at_pt = by_code["CUM_AT_BEP_CONG_TAC_OCAM"]
    assert at_pt["elevation_z"] == 1150.0
    assert "Mặt 1" in at_pt["label"] and "Mặt 2" in at_pt["label"]
    splash_sockets = [p for p in pts if p["code"].startswith("O_CAM_KINH_OP_")]
    assert len(splash_sockets) >= 2
    for sp in splash_sockets:
        assert sp["elevation_z"] == 1150.0

    # 4. Tầng trên: Dây chờ hút mùi (đáy tủ trên 1460 + 400 = 1860), Ống D150 xuyên trần, Dây chờ LED
    assert by_code["O_CAM_HUT_MUI"]["elevation_z"] == 1860.0
    assert by_code["ONG_HUT_MUI_D150"]["type"] == "THONG_GIO"
    assert "DAY_CHO_LED_GAM" in by_code

    # 5. Xuất Bản vẽ Bổ Điện Nước CAD (SVG + HTML)
    cad = export_mep_cad_sheet(comp, spec, tmp_path)
    svg_text = Path(cad["svg_path"]).read_text(encoding="utf-8")
    html_text = Path(cad["html_path"]).read_text(encoding="utf-8")
    assert "Ống nhựa chờ hút mùi D150" in svg_text
    assert "AT bếp từ 32A" in svg_text
    assert "CẤP THOÁT NƯỚC" in svg_text
    assert "Ổ cắm đôi" in svg_text
    assert "dây chờ hút mùi" in svg_text
    assert "GHI CHÚ QUY CHUẨN THI CÔNG ĐIỆN – NƯỚC" in svg_text
    assert "BO_DIEN_NUOC_" in html_text

    # Bếp từ & Lò nướng cạnh nhau -> gộp chung đúng 1 tọa độ (shared_with = O_CAM_BEP_TU)
    assert by_code["CB_LO_NUONG_20A"]["shared_with"] == "O_CAM_BEP_TU"
    assert abs(by_code["CB_LO_NUONG_20A"]["wall_x"] - by_code["O_CAM_BEP_TU"]["wall_x"]) < 0.1


def test_kitchen_l_shape_mep_cad_and_api_endpoint(tmp_path: Path):
    """Bếp chữ L 4000x2500: gộp ổ Chậu+MRB & Bếp+Lò, Nhánh 2 có khối Góc L 625mm, API /v6/export_mep_cad trả 200."""
    spec = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=4000.0,
        segment2_width=2500.0,
        height=2700.0,
        required_features=["FRIDGE", "DISHWASHER", "SINK", "KNIFE_BOARD", "CORNER_LAZY_SUSAN", "COOKTOP", "OVEN_BASE"],
        oven_placement="BASE",
        oven_width=600.0,
        oven_height=450.0,
    )["PA1_BALANCED"]

    comp = compile_universal(spec)
    assert comp.audit_report.status != "BLOCK", [a.message for a in comp.audit_report.items]

    pts = compute_mep_points(spec, compiled=comp)
    by_code = {p["code"]: p for p in pts}
    # Chậu + MRB gộp chung 1 mặt ổ cắm đôi tại cùng tọa độ (tim cánh Chậu sát MRB)
    assert by_code["O_CAM_MAY_RUA_BAT"]["placed_in_module_id"] != by_code["O_CAM_MAY_RUA_BAT"]["module_id"]
    assert by_code["O_CAM_MAY_RUA_BAT"]["shared_with"] == "O_CAM_MAY_LOC_NUOC"
    assert abs(by_code["O_CAM_MAY_RUA_BAT"]["wall_x"] - by_code["O_CAM_MAY_LOC_NUOC"]["wall_x"]) < 0.1

    # Bếp từ + Lò nướng gộp chung 1 vị trí nguồn gầm tại cùng tọa độ (tim cánh Bếp sát Lò)
    assert by_code["CB_LO_NUONG_20A"]["placed_in_module_id"] != by_code["CB_LO_NUONG_20A"]["module_id"]
    assert by_code["CB_LO_NUONG_20A"]["shared_with"] == "O_CAM_BEP_TU"
    assert abs(by_code["CB_LO_NUONG_20A"]["wall_x"] - by_code["O_CAM_BEP_TU"]["wall_x"]) < 0.1
    # wall_x trên SEG_2 đã cộng trọn Góc L (625mm)
    assert by_code["O_CAM_BEP_TU"]["wall_x"] == round(by_code["O_CAM_BEP_TU"]["seg_x"] + 625.0, 1)

    cad = export_mep_cad_sheet(comp, spec, tmp_path)
    svg_text = Path(cad["svg_path"]).read_text(encoding="utf-8")
    assert "NHÁNH 1 (SEG_1)" in svg_text
    assert "NHÁNH 2 (SEG_2)" in svg_text
    assert "Góc L (625)" in svg_text
    assert "MRB + Lọc nước" in svg_text
    assert "Bếp từ + Lò" in svg_text

    client = TestClient(app)
    resp = client.post(
        "/v6/export_mep_cad",
        json={"spec": spec.model_dump(mode="json"), "output_dir": str(tmp_path / "api_out")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["mep_count"] >= 8
    assert "<svg" in data["svg_content"]
