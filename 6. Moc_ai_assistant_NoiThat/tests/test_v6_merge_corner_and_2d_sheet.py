"""Kiểm thử tính năng xóa/gộp khoang góc chữ L 2 cánh + Tờ bổ kỹ thuật 2D 4-trong-1."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agents.auto_solver import delete_or_merge_module, solve_layout
from agents.bom_mep_exporter import export_mep_2d_sheet
from agents.universal_engine import check_aabb_overlaps, compile_universal
from main import app

BASE_DIR = Path(__file__).resolve().parent.parent


def test_merge_base_storage_into_l_corner_creates_2_doors_and_zero_overlaps():
    """Gộp Khoang dưới vào Góc chữ L -> rộng >1200mm, tự chia 2 cánh mặt thoáng + tấm mù, 0 va chạm 3D."""
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3000.0,
        segment2_width=2200.0,
        depth=600.0,
        height=2700.0,
        brand="Eurogold",
        required_features=["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "PULLOUT_SPICE"],
        base_dir=BASE_DIR,
    )
    spec = plans["PA1_BALANCED"]
    seg1_id = spec.placement.segments[0].id
    seg1_base = [m for m in spec.modules if m.segment_id == seg1_id and m.tier == "BASE"]
    corner_idx = next(i for i, m in enumerate(seg1_base) if "CORNER" in str(m.role).upper())
    assert corner_idx > 0
    left_neighbor = seg1_base[corner_idx - 1]
    corner_mod = seg1_base[corner_idx]
    expected_w = round(float(left_neighbor.width) + float(corner_mod.width), 2)

    merged_spec, focus_id = delete_or_merge_module(
        spec=spec,
        module_id=left_neighbor.id,
        mode="merge_right",
        brand="Eurogold",
        base_dir=BASE_DIR,
    )
    assert focus_id == corner_mod.id
    updated_corner = next(m for m in merged_spec.modules if m.id == corner_mod.id)
    assert abs(float(updated_corner.width) - expected_w) < 0.05
    # Mặt thoáng = expected_w - (600 + 60) >= 550mm -> tự động 2 cánh
    if expected_w - 660.0 >= 550.0:
        assert updated_corner.door_count == 2

    # Compile 3D: phải có 1 tấm mù CORNER_BLIND_PANEL + 2 cánh DOOR_BEVELED_45/DOOR_WOOD, 0 va chạm AABB
    compiled = compile_universal(merged_spec, base_dir=BASE_DIR)
    corner_parts = [p for p in compiled.parts if p.module_id == corner_mod.id]
    blind_panels = [p for p in corner_parts if p.id.endswith("_CORNER_BLIND_PANEL")]
    doors = [p for p in corner_parts if p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    assert len(blind_panels) == 1
    assert len(doors) == updated_corner.door_count
    assert check_aabb_overlaps(compiled.parts) == []


def test_api_delete_module_endpoint_and_4in1_mep_sheet(tmp_path: Path):
    """Kiểm thử API POST /v6/delete_module và Tờ 2D bổ kỹ thuật 4-trong-1 (I-shape & L-shape)."""
    client = TestClient(app)
    solve_res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "kitchen",
            "shape": "L_SHAPE",
            "total_width": 3000,
            "segment2_width": 2200,
            "depth": 600,
            "height": 2700,
            "brand": "Eurogold",
            "required_features": ["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "PULLOUT_SPICE"],
        },
    )
    assert solve_res.status_code == 200
    spec_dict = solve_res.json()["plans"]["PA1_BALANCED"]["spec"]
    seg1_id = spec_dict["placement"]["segments"][0]["id"]
    seg1_base = [m for m in spec_dict["modules"] if m["segment_id"] == seg1_id and m["tier"] == "BASE"]
    target_mod = seg1_base[-2]  # Khoang ngay trước góc L

    del_res = client.post(
        "/v6/delete_module",
        json={
            "spec": spec_dict,
            "module_id": target_mod["id"],
            "mode": "merge_right",
            "brand": "Eurogold",
        },
    )
    assert del_res.status_code == 200
    payload = del_res.json()
    assert payload["focus_module_id"] == seg1_base[-1]["id"]

    # Xuất Tờ 2D 4-trong-1 cho L-shape
    plans_l = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3000.0,
        segment2_width=2200.0,
        depth=600.0,
        height=2700.0,
        brand="Eurogold",
        base_dir=BASE_DIR,
    )
    spec_l = plans_l["PA1_BALANCED"]
    compiled_l = compile_universal(spec_l, base_dir=BASE_DIR)
    sheet_l = export_mep_2d_sheet(compiled_l, spec_l, tmp_path / "l_shape")
    svg_text = Path(sheet_l["svg_path"]).read_text(encoding="utf-8")
    html_text = Path(sheet_l["html_path"]).read_text(encoding="utf-8")
    assert "1 · MẶT ĐỨNG" in svg_text
    assert "2 · MẶT CẮT A-A QUA CHẬU" in svg_text
    assert "3 · MẶT CẮT B-B QUA BẾP" in svg_text
    assert "4 · MẶT BẰNG" in svg_text
    assert "CHƯA KHÓA CẮT" in svg_text
    assert "downloadPng()" in html_text


def test_hood_2_doors_raised_70mm_and_top_filler_flush_with_doors():
    """Khoang hút mùi có 2 cánh nâng cao 70mm so với cánh trên xung quanh; phào trần phẳng mặt cánh (kể cả tủ kho 350mm)."""
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=3450.0,
        depth=600.0,
        height=2700.0,
        brand="Eurogold",
        upper_ceiling_depth=350.0,
        base_dir=BASE_DIR,
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec, base_dir=BASE_DIR)
    assert check_aabb_overlaps(compiled.parts) == []

    # 1. Kiểm tra 2 cánh khoang HOOD nâng cao đúng 70mm so với cánh UPPER thường
    hood_mod = next(m for m in spec.modules if str(m.role).upper() == "HOOD")
    other_upper = next(m for m in spec.modules if m.tier == "UPPER" and str(m.role).upper() != "HOOD")
    hood_doors = [p for p in compiled.parts if p.module_id == hood_mod.id and p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    other_doors = [p for p in compiled.parts if p.module_id == other_upper.id and p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    assert len(hood_doors) == 2
    assert len(other_doors) >= 1
    assert abs((hood_doors[0].origin.z - other_doors[0].origin.z) - 70.0) < 0.1

    # 2. Kiểm tra phào trần (TOP_FILLER_FRONT) phẳng bằng mặt cánh tủ kịch trần (sâu 350mm)
    filler_fronts = [p for p in compiled.parts if p.id.endswith("_TOP_FILLER_FRONT")]
    ceil_doors = [p for p in compiled.parts if p.group == "KITCHEN_CEILING" and p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    assert len(filler_fronts) >= 1 and len(ceil_doors) >= 1
    ff = filler_fronts[0]
    cd = ceil_doors[0]
    assert abs((ff.origin.y + ff.size.d) - (cd.origin.y + cd.size.d)) < 0.1

    # 3. Kiểm tra khe móc tay 25mm + vát cạnh 45° ở tầng kịch trần (T2)
    assert cd.role == "DOOR_BEVELED_45"
    upper_doors = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    upper_top_z = max(p.origin.z + p.size.h for p in upper_doors)
    assert (cd.origin.z - upper_top_z) >= 20.0

    # 4. Kiểm tra hồi phủ ngoài cùng nguyên tấm (MDF_CANH, sâu bằng mặt cánh, kéo kịch trần)
    left_outer_upper = [
        p for p in compiled.parts
        if p.group in {"KITCHEN_UPPER", "KITCHEN_CEILING"} and p.role == "SIDE_LEFT" and abs(p.origin.x) < 1.0
    ]
    assert len(left_outer_upper) == 1
    assert left_outer_upper[0].material_group == "MDF_CANH"
    assert abs(left_outer_upper[0].size.d - 350.0) < 0.5
    assert abs((left_outer_upper[0].origin.z + left_outer_upper[0].size.h) - 2700.0) < 0.5


def test_wardrobe_flush_outer_panels_and_25mm_bevel_gap():
    """Tủ áo: hồi phủ ngoài cùng nguyên tấm từ sàn Z=0 lên trần 2700 + khe móc 25mm vát 45° giữa khối dưới/trên."""
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        depth=600.0,
        height=2700.0,
        base_dir=BASE_DIR,
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec, base_dir=BASE_DIR)
    assert check_aabb_overlaps(compiled.parts) == []

    outer_left = [p for p in compiled.parts if p.role == "SIDE_LEFT" and abs(p.origin.x) < 1.0]
    assert len(outer_left) == 1
    assert outer_left[0].material_group == "MDF_CANH"
    assert abs(outer_left[0].origin.z - 0.0) < 0.1
    assert abs(outer_left[0].size.h - 2700.0) < 0.5

    upper_doors = [p for p in compiled.parts if p.group == "WARDROBE_UPPER" and p.role == "DOOR_BEVELED_45"]
    base_doors = [p for p in compiled.parts if p.group == "WARDROBE_LOWER" and p.role in {"DOOR_WOOD", "DOOR_BEVELED_45"}]
    assert len(upper_doors) >= 1 and len(base_doors) >= 1
    base_top_z = max(p.origin.z + p.size.h for p in base_doors)
    assert (upper_doors[0].origin.z - base_top_z) >= 20.0


