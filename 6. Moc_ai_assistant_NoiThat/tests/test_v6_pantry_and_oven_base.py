"""Kiểm thử toàn diện Tủ đồ khô (TALL_PANTRY) 2 khối cánh lọt & Lò nướng đặt tủ bếp dưới (OVEN_BASE)."""

from __future__ import annotations

from pathlib import Path

from agents.auto_solver import solve_layout
from agents.bom_mep_exporter import export_bom_report, export_mep_2d_sheet
from agents.universal_engine import compile_universal


def _bbox_y_max(part) -> float:
    return float(part.origin.y) + float(part.size.d)


def test_pantry_two_blocks_flush_inset_doors_and_shelves5(tmp_path: Path):
    plans = solve_layout(
        cabinet_type="kitchen",
        total_width=3800.0,
        height=2700.0,
        shape="I_SHAPE",
        required_features=["SINK", "COOKTOP", "FRIDGE", "TALL_PANTRY"],
        pantry_position="AUTO",
        pantry_width=450.0,
        pantry_depth=600.0,
        pantry_door_style="SOLID",
        pantry_interior="SHELVES_5",
    )
    spec = plans["PA1_BALANCED"]
    pantry_mod = next(m for m in spec.modules if m.role == "TALL_PANTRY")
    assert pantry_mod.width == 450.0
    assert pantry_mod.hardware_code is None  # SHELVES_5 không tự gắn giá rổ 6 tầng

    compiled = compile_universal(spec)
    assert compiled.audit_report.status != "BLOCK", [a.message for a in compiled.audit_report.items]

    p_parts = [p for p in compiled.parts if p.module_id in (pantry_mod.id, f"{pantry_mod.id}_OVER")]
    # 2 hồi dưới + 2 hồi trên đều sâu 600mm, vật liệu MDF_CANH
    low_sides = [p for p in p_parts if p.id.endswith(("_LOW_SIDE_L", "_LOW_SIDE_R"))]
    up_sides = [p for p in p_parts if p.id.endswith(("_UP_SIDE_L", "_UP_SIDE_R"))]
    assert len(low_sides) == 2
    assert len(up_sides) == 2
    for s in low_sides + up_sides:
        assert abs(s.size.d - 600.0) < 0.1
        assert s.material_group == "MDF_CANH"
    for s in low_sides:
        assert abs(s.origin.z - 0.0) < 0.1

    # Cánh lọt phẳng tuyệt đối 0.00mm với mặt hồi phủ (y + d == 600mm)
    low_doors = [p for p in p_parts if "_LOW_DOOR_" in p.id and p.role == "DOOR_WOOD"]
    up_doors = [p for p in p_parts if "_UP_DOOR_" in p.id and p.role == "DOOR_BEVELED_45"]
    assert len(low_doors) == 1
    assert len(up_doors) == 1
    assert abs(_bbox_y_max(low_doors[0]) - 600.0) < 0.1
    assert abs(_bbox_y_max(up_doors[0]) - 600.0) < 0.1

    # Khớp nối 60mm không đáy riêng & khe cánh trên nâng theo finger_gap (25–27mm)
    joint_z = low_sides[0].size.h
    assert 24.5 <= (up_doors[0].origin.z - joint_z) <= 28.0
    assert any(p.role == "JOINT_BLOCKER_60" for p in p_parts)

    # Chia đều 5 khoang = đúng 4 tấm đợt gỗ
    shelves = [p for p in p_parts if p.role == "SHELF"]
    assert len(shelves) == 4

    # BOM có Tip-on nhấn mở cho cánh không tay nắm
    bom = export_bom_report(compiled, spec, tmp_path)
    codes = {hw["code"] for hw in bom["hardware_items"]}
    assert "TIP_ON_LONG" in codes


def test_pantry_glass_frame_80_and_pullout_6_tier_beside_fridge(tmp_path: Path):
    plans = solve_layout(
        cabinet_type="kitchen",
        total_width=4200.0,
        height=2700.0,
        shape="I_SHAPE",
        required_features=["SINK", "COOKTOP", "FRIDGE", "TALL_PANTRY"],
        fridge_position="LEFT",
        pantry_position="BESIDE_FRIDGE",
        pantry_width=750.0,  # >= 700mm -> tự chia 2 cánh mở
        pantry_depth=700.0,
        pantry_door_style="GLASS_FRAME_80",
        pantry_interior="PULLOUT_6_TIER",
    )
    spec = plans["PA1_BALANCED"]
    base_tall = [m for m in spec.modules if m.tier in ("BASE", "TALL")]
    # Thứ tự đầu trái: [FRIDGE ngoài cùng] -> [TALL_PANTRY kề trong]
    assert base_tall[0].role == "FRIDGE"
    assert base_tall[1].role == "TALL_PANTRY"
    assert base_tall[1].door_count == 2

    compiled = compile_universal(spec)
    assert compiled.audit_report.status != "BLOCK", [a.message for a in compiled.audit_report.items]

    p_mod = base_tall[1]
    p_parts = [p for p in compiled.parts if p.module_id in (p_mod.id, f"{p_mod.id}_OVER")]
    # 2 cánh khung kính = 8 thanh khung gỗ + 2 tấm kính 5mm (CANH_KINH)
    frame_parts = [p for p in p_parts if p.role == "DOOR_WOOD" and "_FRAME_" in p.id]
    glass_parts = [p for p in p_parts if p.role == "DOOR_GLASS"]
    assert len(frame_parts) == 8
    assert len(glass_parts) == 2
    for g in glass_parts:
        assert g.material_group == "CANH_KINH"
        assert abs(g.size.d - 5.0) < 0.1

    # Phụ kiện 6 tầng: 0 đợt gỗ, có 6 rổ + 2 thanh khung inox
    assert len([p for p in p_parts if p.role == "SHELF"]) == 0
    baskets = [p for p in p_parts if "_RACK_BASKET_" in p.id]
    assert len(baskets) == 6

    bom = export_bom_report(compiled, spec, tmp_path)
    codes = {hw["code"] for hw in bom["hardware_items"]}
    assert "CNC_KHUNG_KINH_80" in codes
    assert "TIP_ON_LONG" in codes


def test_oven_base_parametric_drawer_scaling_and_l_shape(tmp_path: Path):
    drawer_heights = []
    for ov_w, ov_h in ((600.0, 380.0), (550.0, 450.0), (600.0, 595.0)):
        plans = solve_layout(
            cabinet_type="kitchen",
            total_width=3200.0,
            segment2_width=2400.0,
            height=2700.0,
            shape="L_SHAPE",
            required_features=["SINK", "COOKTOP", "FRIDGE", "TALL_PANTRY", "OVEN_BASE", "CORNER_LAZY_SUSAN"],
            pantry_position="BESIDE_FRIDGE",
            pantry_width=450.0,
            pantry_depth=600.0,
            oven_placement="BASE",
            oven_width=ov_w,
            oven_height=ov_h,
        )
        spec = plans["PA1_BALANCED"]
        oven_mod = next(m for m in spec.modules if m.role == "OVEN_BASE")
        assert abs(oven_mod.width - ov_w) < 0.1
        assert oven_mod.tier == "BASE"

        compiled = compile_universal(spec)
        assert compiled.audit_report.status != "BLOCK", [a.message for a in compiled.audit_report.items]

        ov_parts = [p for p in compiled.parts if p.module_id == oven_mod.id]
        assert any(p.id.endswith("_OVEN_SHELF_BOT") for p in ov_parts)
        assert any(p.role == "APPLIANCE_OVEN" for p in ov_parts)
        drw_front = next(p for p in ov_parts if p.id.endswith("_OVEN_DRW_FRONT"))
        drawer_heights.append(drw_front.size.h)

        # Kiểm tra vát 45° cạnh trên khi còn đủ hộp ngăn kéo (380 & 450)
        if ov_h <= 450.0:
            assert drw_front.role == "DOOR_BEVELED_45"
            assert any(p.id.endswith("_OVEN_TOP_APRON") for p in ov_parts)

        # Kiểm tra có điểm MEP nguồn lò nướng 20A
        assert any(m.code == "CB_LO_NUONG_20A" for m in compiled.mep_points)

    # Tăng chiều cao hốc lò 380 -> 450 -> 595 thì chiều cao ngăn kéo bên dưới giảm dần
    assert drawer_heights[0] > drawer_heights[1] > drawer_heights[2]

    # Xuất tờ chốt 2D HTML/SVG không lỗi
    sheet = export_mep_2d_sheet(compiled, spec, tmp_path)
    svg_text = Path(sheet["svg_path"]).read_text(encoding="utf-8")
    assert "Tủ đồ khô" in svg_text
    assert "Lò nướng dưới" in svg_text
