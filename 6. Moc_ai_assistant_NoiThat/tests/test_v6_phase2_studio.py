"""Bộ kiểm thử toàn diện MỘC v6 — Giai đoạn 2: Plugin SketchUp Studio, API /v6/*, BOM & MEP 2D."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from main import app

BASE_DIR = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_v6_catalog_and_cors() -> None:
    res = client.get("/v6/catalog", headers={"Origin": "null"})
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "*"
    data = res.json()
    assert data["total_items"] >= 30
    assert len(data["materials"]) >= 10
    assert "Eurogold" in data["brands"]
    for cat_key in ("kitchen_hardware", "kitchen_appliances", "wardrobe_hardware", "living_and_bath"):
        assert cat_key in data["items_by_category"]
        assert len(data["items_by_category"][cat_key]) > 0


def test_v6_kitchen_full_flow_solve_rebalance_payload_bom_mep(tmp_path: Path) -> None:
    # 1. POST /v6/solve (Tủ bếp 3450mm có Máy rửa bát + Chậu + Bếp từ + phụ kiện)
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "kitchen",
            "total_width": 3450.0,
            "depth": 600.0,
            "height": 2700.0,
            "brand": "Eurogold",
            "required_features": [
                "SINK",
                "COOKTOP",
                "DISHWASHER",
                "KNIFE_BOARD",
                "PULLOUT_SPICE",
                "RICE_BIN",
            ],
        },
    )
    assert solve_res.status_code == 200
    solve_data = solve_res.json()
    assert "PA1_BALANCED" in solve_data["plans"]
    assert "PA2_WIDE_BAYS" in solve_data["plans"]

    pa1_spec = solve_data["plans"]["PA1_BALANCED"]["spec"]
    base_mods = [m for m in pa1_spec["modules"] if m["tier"] == "BASE"]
    assert abs(sum(m["width"] for m in base_mods) - 3450.0) <= 0.1

    # 2. POST /v6/rebalance — sửa rộng khoang SINK lên 900mm, khóa DISHWASHER & COOKTOP
    sink_mod = next(m for m in base_mods if m["role"] == "SINK")
    locked = [m["id"] for m in base_mods if m["role"] in ("DISHWASHER", "COOKTOP")]
    reb_res = client.post(
        "/v6/rebalance",
        json={
            "spec": pa1_spec,
            "module_id": sink_mod["id"],
            "new_width": 900.0,
            "locked_ids": locked,
            "brand": "Eurogold",
        },
    )
    assert reb_res.status_code == 200
    reb_data = reb_res.json()
    reb_spec = reb_data["spec"]
    reb_base = [m for m in reb_spec["modules"] if m["tier"] == "BASE"]
    assert abs(sum(m["width"] for m in reb_base) - 3450.0) <= 0.1
    assert next(m for m in reb_base if m["id"] == sink_mod["id"])["width"] == 900.0
    assert "validation" in reb_data
    assert sink_mod["id"] in reb_data["validation"]["by_module"]

    # 3. POST /v6/build_payload — kiểm tra 0 lỗi ABF, 0 va chạm AABB, ánh xạ RGB vật liệu xưởng
    build_res = client.post(
        "/v6/build_payload",
        json={
            "spec": reb_spec,
            "material_preset_id": "ac_melamine_388ev_oak",
        },
    )
    assert build_res.status_code == 200
    payload = build_res.json()
    assert payload["board_count"] > 0
    assert payload["aabb_overlaps"] == []
    assert payload["abf_errors"] == []
    assert payload["material_colors"]["Mdf Canh 17mm"]["rgb"] == [196, 162, 122]

    # 4. POST /v6/export_bom — xác nhận CSV (UTF-8-SIG) + JSON có diện tích m2 & mã phụ kiện
    bom_dir = tmp_path / "kitchen_bom"
    bom_res = client.post(
        "/v6/export_bom",
        json={"spec": reb_spec, "output_dir": str(bom_dir)},
    )
    assert bom_res.status_code == 200
    bom = bom_res.json()
    csv_file = Path(bom["csv_path"])
    json_file = Path(bom["json_path"])
    assert csv_file.is_file()
    assert json_file.is_file()
    assert bom["total_board_count"] == payload["board_count"]
    assert bom["total_board_area_m2"] > 0.0
    assert bom["countertop_linear_m"] > 3.0
    assert bom["backsplash_linear_m"] > 3.0
    assert len(bom["hardware_items"]) > 0
    # Xác nhận BOM UTF-8-SIG để mở tiếng Việt chuẩn trên Excel Windows
    assert csv_file.read_bytes().startswith(b"\xef\xbb\xbf")
    parsed_bom = json.loads(json_file.read_text(encoding="utf-8"))
    assert parsed_bom["total_board_count"] == bom["total_board_count"]

    # 5. POST /v6/export_mep_2d — xác nhận SVG + HTML và quy tắc đẩy điện/nước MRB sang khoang CHẬU
    mep_dir = tmp_path / "kitchen_mep"
    mep_res = client.post(
        "/v6/export_mep_2d",
        json={"spec": reb_spec, "output_dir": str(mep_dir)},
    )
    assert mep_res.status_code == 200
    mep = mep_res.json()
    svg_file = Path(mep["svg_path"])
    html_file = Path(mep["html_path"])
    assert svg_file.is_file()
    assert html_file.is_file()
    assert "<svg" in svg_file.read_text(encoding="utf-8")
    assert "MEP" in html_file.read_text(encoding="utf-8")

    # Tính vùng X của SINK và DISHWASHER để chứng minh điểm chờ MRB nằm trong SINK (không sau lưng MRB)
    cursor = 0.0
    sink_range = None
    dw_range = None
    for m in reb_base:
        x0, x1 = cursor, cursor + float(m["width"])
        cursor = x1
        if m["role"] == "SINK":
            sink_range = (x0, x1)
        elif m["role"] == "DISHWASHER":
            dw_range = (x0, x1)
    assert sink_range is not None and dw_range is not None

    dw_meps = [p for p in mep["mep_points"] if "MAY_RUA_BAT" in p["code"]]
    assert len(dw_meps) == 2
    for pt in dw_meps:
        assert sink_range[0] <= pt["x"] <= sink_range[1]
        assert not (dw_range[0] < pt["x"] < dw_range[1])

    codes = {p["code"] for p in mep["mep_points"]}
    assert "CAP_NUOC_NONG_LANH" in codes
    assert "THOAT_NUOC_CHAU" in codes
    assert "O_CAM_MAY_LOC_NUOC" in codes
    assert "O_CAM_BEP_TU" in codes
    assert "O_CAM_HUT_MUI" in codes


def test_v6_wardrobe_full_flow(tmp_path: Path) -> None:
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "wardrobe",
            "total_width": 2400.0,
            "depth": 600.0,
            "height": 2700.0,
            "brand": "Eurogold",
            "required_features": ["TROUSER_RACK"],
        },
    )
    assert solve_res.status_code == 200
    plans = solve_res.json()["plans"]
    assert "PA1_BALANCED" in plans and "PA2_WIDE_BAYS" in plans

    pa1_spec = plans["PA1_BALANCED"]["spec"]
    base_mods = [m for m in pa1_spec["modules"] if m["tier"] == "BASE"]
    assert abs(sum(m["width"] for m in base_mods) - 2400.0) <= 0.1

    # Rebalance khoang đầu của tủ áo
    reb_res = client.post(
        "/v6/rebalance",
        json={
            "spec": pa1_spec,
            "module_id": base_mods[0]["id"],
            "new_width": float(base_mods[0]["width"]) + 60.0,
            "locked_ids": [],
            "brand": "Eurogold",
        },
    )
    assert reb_res.status_code == 200
    reb_spec = reb_res.json()["spec"]

    # Build payload chuẩn ABF, 0 AABB overlap
    build_res = client.post(
        "/v6/build_payload",
        json={
            "spec": reb_spec,
            "material_preset_id": "ac_melamine_201sh_greige",
        },
    )
    assert build_res.status_code == 200
    payload = build_res.json()
    assert payload["board_count"] > 0
    assert payload["aabb_overlaps"] == []
    assert payload["abf_errors"] == []

    # BOM & MEP 2D cho tủ áo
    bom_res = client.post("/v6/export_bom", json={"spec": reb_spec, "output_dir": str(tmp_path / "w_bom")})
    assert bom_res.status_code == 200
    assert Path(bom_res.json()["csv_path"]).is_file()
    assert bom_res.json()["total_board_area_m2"] > 0.0

    mep_res = client.post("/v6/export_mep_2d", json={"spec": reb_spec, "output_dir": str(tmp_path / "w_mep")})
    assert mep_res.status_code == 200
    assert Path(mep_res.json()["svg_path"]).is_file()
    assert Path(mep_res.json()["html_path"]).is_file()


def test_sketchup_plugin_and_installer_files() -> None:
    entry_rb = BASE_DIR / "moc_sketchup_plugin" / "moc_studio.rb"
    main_rb = BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "main.rb"
    ui_html = BASE_DIR / "moc_sketchup_plugin" / "moc_studio" / "ui" / "index.html"
    installer = BASE_DIR / "install_moc_sketchup.bat"

    assert entry_rb.is_file()
    assert main_rb.is_file()
    assert ui_html.is_file()
    assert installer.is_file()

    entry_txt = entry_rb.read_text(encoding="utf-8")
    assert "SketchupExtension.new" in entry_txt
    assert "MOC Studio v6" in entry_txt

    main_txt = main_rb.read_text(encoding="utf-8")
    for token in (
        "UI::HtmlDialog",
        "start_operation",
        "commit_operation",
        "abort_operation",
        "get_selection_bounds",
        "build_in_sketchup",
        "open_folder",
        '"ABF"',
        "is-board",
        "is-user-nesting-obj",
        "board-index",
        "edge-band-types",
        "is-labeled-face",
        "is-cnced-face",
        "edge-band-id",
    ):
        assert token in main_txt, f"Thieu token '{token}' trong moc_studio/main.rb"

    html_txt = ui_html.read_text(encoding="utf-8")
    for token in (
        "MỘC STUDIO v6",
        "Tab 1: MỘC Builder",
        "Tab 2: MỘC Render",
        "/v6/catalog",
        "/v6/solve",
        "/v6/rebalance",
        "/v6/build_payload",
        "/v6/export_bom",
        "/v6/export_mep_2d",
        "get_selection_bounds",
        "build_in_sketchup",
    ):
        assert token in html_txt, f"Thieu token '{token}' trong ui/index.html"
    # Chạy offline hoàn toàn — không nhúng CDN ngoài
    assert "https://cdn." not in html_txt
    assert "unpkg.com" not in html_txt

    bat_txt = installer.read_text(encoding="utf-8")
    assert "moc_studio_loader.rb" in bat_txt
    assert "2023 2024 2025 2026" in bat_txt
    assert "moc_sketchup_plugin\\moc_studio.rb" in bat_txt
