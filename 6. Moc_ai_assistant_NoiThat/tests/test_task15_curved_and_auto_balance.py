"""Kiểm thử Task 15: Tự động cân khoang giữa & đều bản rộng cánh, khối bo cong 2 kiểu (SOLID_FULL / CUTOUT_MID) + đáy 800-900mm (Cánh vát 25mm / 3 ngăn kéo) & UI 2 cột QSplitter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pytest
from shapely.geometry import Polygon

from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec
from max_plugin import panel_ui

ROOT_DIR = Path(__file__).resolve().parent.parent
PANEL_UI_PATH = ROOT_DIR / "max_plugin" / "panel_ui.py"


def _make_wardrobe_spec_dict(
    total_width: float,
    modules: List[Dict[str, Any]],
    left_filler: float = 0.0,
    right_filler: float = 0.0,
    height: float = 2700.0,
    depth: float = 600.0,
) -> Dict[str, Any]:
    return {
        "schema_version": "5.5.1",
        "moc_cabinet_id": "TA15_TEST",
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": height,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
            "wall_polyline": [[0.0, 0.0], [total_width, 0.0]],
            "segments": [
                {
                    "id": "SEG_A",
                    "length": total_width,
                    "base_depth": depth,
                    "upper_depth": depth,
                }
            ],
        },
        "overrides": {
            "door_type": "HINGED",
            "total_height": height,
            "plinth_height": 80.0,
            "top_filler": 50.0,
            "upper_cabinet_height": 500.0,
            "left_wall_filler": left_filler,
            "right_wall_filler": right_filler,
        },
        "modules": modules,
    }


def _make_wardrobe_spec(
    total_width: float,
    modules: List[Dict[str, Any]],
    left_filler: float = 0.0,
    right_filler: float = 0.0,
    height: float = 2700.0,
    depth: float = 600.0,
) -> CabinetSpec:
    return CabinetSpec.model_validate(
        _make_wardrobe_spec_dict(
            total_width=total_width,
            modules=modules,
            left_filler=left_filler,
            right_filler=right_filler,
            height=height,
            depth=depth,
        )
    )


# ---------------------------------------------------------------------------
# 1. Tự động cân khoang giữa theo tỷ lệ số cánh -> mọi cánh bằng nhau 100%
# ---------------------------------------------------------------------------
def test_equal_door_width_auto_balance() -> None:
    rows = [
        {"id": "M1", "width": 400.0, "role": "OPEN_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
        {"id": "M2", "width": 700.0, "role": "HANGING_SHORT", "door_material": "WOOD", "door_count": 1, "locked": False},
        {"id": "M3", "width": 700.0, "role": "HANGING_LONG", "door_material": "GLASS", "door_count": 2, "locked": False},
        {"id": "M4", "width": 250.0, "role": "ROUNDED_END_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
    ]

    balanced = panel_ui.rebalance_module_widths(
        rows,
        total_width=2100.0,
        left_filler=50.0,
        right_filler=0.0,
        edited_index=None,
        equal_door_width=True,
    )
    assert balanced[0]["width"] == pytest.approx(400.0)
    assert balanced[3]["width"] == pytest.approx(250.0)
    assert balanced[1]["width"] == pytest.approx(466.7, abs=0.15)
    assert balanced[2]["width"] == pytest.approx(933.3, abs=0.15)
    assert sum(r["width"] for r in balanced) == pytest.approx(2050.0)

    door_w_m2 = balanced[1]["width"] / balanced[1]["door_count"]
    door_w_m3 = balanced[2]["width"] / balanced[2]["door_count"]
    assert abs(door_w_m2 - door_w_m3) < 0.2

    # Biên dịch thử -> không dính lỗi Đỏ DOOR_WIDTH_OVER_650
    base_spec = _make_wardrobe_spec_dict(total_width=2100.0, modules=[], left_filler=50.0)
    updated = panel_ui.apply_module_rows_to_spec(
        spec=base_spec,
        rows=balanced,
        door_type="HINGED",
        left_filler=50.0,
        right_filler=0.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
    )
    compiled = compile_cabinet(CabinetSpec.model_validate(updated))
    codes = {it.code for it in compiled.audit_report.items}
    assert "DOOR_WIDTH_OVER_650" not in codes
    assert compiled.audit_report.status != "BLOCK"


# ---------------------------------------------------------------------------
# 2. Sửa tay M3 -> M2 tự nhảy khớp 100% và tự điều chỉnh số cánh an toàn
# ---------------------------------------------------------------------------
def test_edit_m3_auto_adjusts_m2_and_fixes_door_count() -> None:
    rows = [
        {"id": "M1", "width": 400.0, "role": "OPEN_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
        {"id": "M2", "width": 466.7, "role": "HANGING_SHORT", "door_material": "WOOD", "door_count": 2, "locked": False},
        {"id": "M3", "width": 1000.0, "role": "HANGING_LONG", "door_material": "GLASS", "door_count": 1, "locked": False},
        {"id": "M4", "width": 250.0, "role": "ROUNDED_END_SHELF", "door_material": "WOOD", "door_count": 0, "locked": True},
    ]

    balanced = panel_ui.rebalance_module_widths(
        rows,
        total_width=2100.0,
        left_filler=50.0,
        right_filler=0.0,
        edited_index=2,
        equal_door_width=True,
    )
    assert balanced[0]["width"] == pytest.approx(400.0)
    assert balanced[3]["width"] == pytest.approx(250.0)
    assert balanced[2]["width"] == pytest.approx(1000.0)
    assert balanced[1]["width"] == pytest.approx(400.0)
    assert sum(r["width"] for r in balanced) == pytest.approx(2050.0)

    # M3 = 1000mm (> 650) tự nâng từ 1 -> 2 cánh; M2 = 400mm (< 520) tự hạ từ 2 -> 1 cánh
    assert balanced[2]["door_count"] == 2
    assert balanced[1]["door_count"] == 1


# ---------------------------------------------------------------------------
# 3. Khối bo cong SOLID_FULL (vỏ cong đặc nền->trần) + Đáy 850mm cánh mở vát 25mm
# ---------------------------------------------------------------------------
def test_rounded_solid_full_curved_shell_and_hinged_beveled_850() -> None:
    modules = [
        {
            "id": "M1",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "HANGING_LONG",
            "width": 1000.0,
            "door_count": 2,
            "door_material": "WOOD",
            "inner_drawers": 0,
            "module_overrides": {"door_type": "HINGED"},
        },
        {
            "id": "M2",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "ROUNDED_END_SHELF",
            "width": 250.0,
            "door_count": 0,
            "door_material": "WOOD",
            "inner_drawers": 0,
            "module_overrides": {
                "door_type": "HINGED",
                "rounded_style": "SOLID_FULL",
                "rounded_radius": 120.0,
                "rounded_lower_height": 850.0,
                "rounded_lower_mode": "HINGED_BEVELED",
            },
        },
    ]
    spec = _make_wardrobe_spec(total_width=1250.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status != "BLOCK"

    by_id = {p.id: p for p in compiled.parts}
    front_post = by_id["P_M2_ROUNDED_FRONT_POST"]
    assert front_post.geom_type == "EXTRUDED_POLY"
    assert front_post.extrude_plane == "XY"
    assert front_post.outer_2d is not None and len(front_post.outer_2d) > 12
    poly = Polygon(front_post.outer_2d)
    assert poly.is_valid and poly.area > 0.0

    # Đáy đặc 850mm dùng cánh mở vát khe móc 25mm + thanh chặn kín khe móc
    bot_cover = by_id["P_M2_ROUNDED_BOT_COVER"]
    assert bot_cover.role == "ROUNDED_LOWER_COVER"
    assert bot_cover.size.h == pytest.approx(850.0 - 25.0 - 2.0)

    bot_stop = by_id["P_M2_ROUNDED_BOT_STOP"]
    assert bot_stop.role == "DRAWER_FACE_STOP"
    assert bot_stop.size.h == pytest.approx(35.0)


# ---------------------------------------------------------------------------
# 4. Khối bo cong CUTOUT_MID (hở giữa khoét chữ C) + Đáy 900mm 3 ngăn kéo
# ---------------------------------------------------------------------------
def test_rounded_cutout_mid_and_three_drawers_900() -> None:
    modules = [
        {
            "id": "M1",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "HANGING_LONG",
            "width": 1000.0,
            "door_count": 2,
            "door_material": "WOOD",
            "inner_drawers": 0,
            "module_overrides": {"door_type": "HINGED"},
        },
        {
            "id": "M2",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "ROUNDED_END_SHELF",
            "width": 280.0,
            "door_count": 0,
            "door_material": "WOOD",
            "inner_drawers": 0,
            "module_overrides": {
                "door_type": "HINGED",
                "rounded_style": "CUTOUT_MID",
                "rounded_radius": 100.0,
                "rounded_lower_height": 900.0,
                "rounded_lower_mode": "DRAWERS_3",
            },
        },
    ]
    spec = _make_wardrobe_spec(total_width=1280.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status != "BLOCK"

    by_id = {p.id: p for p in compiled.parts}
    front_post = by_id["P_M2_ROUNDED_FRONT_POST"]
    assert front_post.geom_type == "EXTRUDED_POLY"
    assert front_post.extrude_plane == "XZ"
    assert front_post.outer_2d is not None and len(front_post.outer_2d) > 10
    poly = Polygon(front_post.outer_2d)
    assert poly.is_valid and poly.area > 0.0

    # Đủ 3 ngăn kéo ngoài + 3 thanh chặn khe móc 25mm
    drw_boxes = [p for p in compiled.parts if p.module_id == "M2" and p.role == "OUTER_DRAWER_BOX"]
    drw_stops = [p for p in compiled.parts if p.module_id == "M2" and p.role == "DRAWER_FACE_STOP"]
    assert len(drw_boxes) == 3
    assert len(drw_stops) == 3
    for i in (1, 2, 3):
        assert f"P_M2_ROUNDED_DRW_{i}" in by_id
        assert f"P_M2_ROUNDED_DRW_{i}_STOP" in by_id


# ---------------------------------------------------------------------------
# 5. Kiểm tra panel_ui.py có đủ điều khiển Bo Cong, QSplitter 2 cột & bỏ lỗi gạch chân
# ---------------------------------------------------------------------------
def test_panel_ui_exposes_rounded_controls_and_compat() -> None:
    source = PANEL_UI_PATH.read_text(encoding="utf-8")
    for token in (
        "rounded_radius_spin",
        "rounded_style_combo",
        "rounded_lower_h_spin",
        "rounded_lower_mode_combo",
        "main_splitter",
        "QSplitter",
        "Tạo tổ hợp / Xem 2D",
    ):
        assert token in source, f"Thiếu thành phần bắt buộc trong panel_ui.py: {token}"

    assert "Tạo tổ hợp & Xem 2D" not in source

    # Kiểm tra apply_module_rows_to_spec truyền đủ 4 tham số vào ROUNDED_END_SHELF
    base_spec = _make_wardrobe_spec_dict(total_width=1250.0, modules=[])
    updated = panel_ui.apply_module_rows_to_spec(
        spec=base_spec,
        rows=[
            {"width": 1000.0, "role": "HANGING_LONG", "door_material": "WOOD", "door_count": 2},
            {"width": 250.0, "role": "ROUNDED_END_SHELF", "door_material": "WOOD", "door_count": 0},
        ],
        door_type="HINGED",
        left_filler=0.0,
        right_filler=0.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
        rounded_radius=110.0,
        rounded_style="CUTOUT_MID",
        rounded_lower_height=880.0,
        rounded_lower_mode="DRAWERS_3",
    )
    m2_ov = updated["modules"][1]["module_overrides"]
    assert m2_ov["rounded_radius"] == pytest.approx(110.0)
    assert m2_ov["rounded_style"] == "CUTOUT_MID"
    assert m2_ov["rounded_lower_height"] == pytest.approx(880.0)
    assert m2_ov["rounded_lower_mode"] == "DRAWERS_3"
