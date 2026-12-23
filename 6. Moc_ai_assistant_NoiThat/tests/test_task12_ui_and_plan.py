"""Kiểm thử Task 12: Dark Theme QSS, Mặt bằng 2D (PLAN), Dynamic Block Preset & Smart Resize UX."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec
from max_plugin import elevation_view, panel_ui

ROOT_DIR = Path(__file__).resolve().parent.parent
GOLDEN_WARDROBE_PATH = ROOT_DIR / "tests" / "fixtures" / "golden_ir_wardrobe.json"
PANEL_UI_PATH = ROOT_DIR / "max_plugin" / "panel_ui.py"


def _make_spec_from_template(
    template_key: str,
    total_width: float,
    depth: float = 600.0,
    height: float = 2600.0,
    left_filler: float = 0.0,
    right_filler: float = 0.0,
    has_upper: bool = True,
    upper_door_style: str = "BEVELED_45",
) -> CabinetSpec:
    tpl = panel_ui.build_preset_template_spec(
        template_key=template_key,
        total_width=total_width,
        depth=depth,
        height=height,
        left_filler=left_filler,
        right_filler=right_filler,
        has_upper=has_upper,
        upper_door_style=upper_door_style,
    )
    overrides = {
        "door_type": tpl["door_type"],
        "total_height": height,
        "left_wall_filler": left_filler,
        "right_wall_filler": right_filler,
        "upper_door_style": tpl["upper_door_style"],
    }
    if not has_upper:
        overrides["upper_cabinet_height"] = 0.0
        overrides["top_filler"] = 0.0

    spec_dict = {
        "schema_version": "5.5.1",
        "moc_cabinet_id": f"TA12_{template_key}",
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": height,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
            "wall_polyline": [[0.0, 0.0], [total_width, 0.0]],
            "flip_wall_side": False,
            "segments": [
                {
                    "id": "SEG_A",
                    "length": total_width,
                    "base_depth": depth,
                    "upper_depth": depth,
                }
            ],
        },
        "overrides": overrides,
        "modules": tpl["modules"],
        "confirmed_warnings": [],
    }
    return CabinetSpec(**spec_dict)


# ---------------------------------------------------------------------------
# 1. Mặt bằng 2D (view_mode="PLAN") chiếu X-Y và ẩn tầng trên / tấm ngang
# ---------------------------------------------------------------------------
def test_elevation_plan_view_projects_xy_and_hides_upper_horizontal_panels() -> None:
    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    spec = CabinetSpec(**fixture["spec"])
    compiled = compile_cabinet(spec).model_dump(mode="json")
    parts_by_id = {p["id"]: p for p in compiled["parts"]}

    plan_rects = elevation_view.compute_elevation_rects(compiled, view_mode="PLAN")
    assert len(plan_rects) > 0

    roles = {r["role"] for r in plan_rects}
    for required_role in (
        "BACK_PANEL",
        "SIDE_LEFT",
        "INNER_DRAWER_BOX",
        "HANGING_ROD",
        "DOOR_WOOD",
        "WALL_FILLER_LEFT",
    ):
        assert required_role in roles, f"Mặt bằng PLAN thiếu role {required_role}"

    for forbidden_role in (
        "TOP_PANEL",
        "BOTTOM_PANEL",
        "SHELF",
        "PLINTH",
        "TOP_FILLER",
        "UPPER_CABINET",
        "UPPER_FINGER_BACKING",
    ):
        assert forbidden_role not in roles, f"Mặt bằng PLAN không được chứa {forbidden_role}"

    for rect in plan_rects:
        assert "_UPP_" not in rect["id"].upper(), f"Mặt bằng PLAN không được chứa tầng trên: {rect['id']}"
        src_part = parts_by_id[rect["id"]]
        assert rect["h"] == pytest.approx(float(src_part["size"]["d"]))
        assert rect["d"] == pytest.approx(float(src_part["size"]["d"]))
        assert rect["z"] == pytest.approx(float(src_part["origin"]["y"]))
        assert rect["y"] == pytest.approx(float(src_part["origin"]["y"]))

    # Thứ tự vẽ z_order: BACK_PANEL < SIDE_LEFT < DOOR_WOOD < DOOR_HANDLE
    z_by_role = {}
    for r in plan_rects:
        z_by_role.setdefault(r["role"], r["z_order"])
    assert z_by_role["BACK_PANEL"] < z_by_role["SIDE_LEFT"] < z_by_role["DOOR_WOOD"]
    if "DOOR_HANDLE" in z_by_role:
        assert z_by_role["DOOR_WOOD"] < z_by_role["DOOR_HANDLE"]


# ---------------------------------------------------------------------------
# 2. Bộ chọn Preset mẫu nhanh Dynamic Block khớp chính xác chiều rộng & compile OK
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("template_key,_label", panel_ui.PRESET_TEMPLATES)
@pytest.mark.parametrize(
    "total_width,left_filler,right_filler",
    [
        (2400.0, 0.0, 0.0),
        (3200.0, 50.0, 50.0),
    ],
)
def test_dynamic_block_preset_templates_sum_to_exact_width(
    template_key: str,
    _label: str,
    total_width: float,
    left_filler: float,
    right_filler: float,
) -> None:
    tpl = panel_ui.build_preset_template_spec(
        template_key=template_key,
        total_width=total_width,
        depth=600.0,
        height=2600.0,
        left_filler=left_filler,
        right_filler=right_filler,
    )
    expected_usable = total_width - left_filler - right_filler
    actual_sum = sum(float(m["width"]) for m in tpl["modules"])
    assert abs(actual_sum - expected_usable) < 1e-6

    spec = _make_spec_from_template(
        template_key=template_key,
        total_width=total_width,
        depth=600.0,
        height=2600.0,
        left_filler=left_filler,
        right_filler=right_filler,
    )
    compiled = compile_cabinet(spec)
    assert len(compiled.parts) > 0


# ---------------------------------------------------------------------------
# 3. apply_module_rows_to_spec cập nhật khoang, cánh kính, ngăn kéo & kịch trần
# ---------------------------------------------------------------------------
def test_apply_module_rows_to_spec_updates_modules_and_upper() -> None:
    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    base_spec = fixture["spec"]

    rows = [
        {
            "width": 780.0,
            "role": "HANGING_LONG",
            "door_material": "GLASS",
            "door_count": 2,
            "inner_drawers": 1,
            "outer_drawers": 0,
        },
        {
            "width": 780.0,
            "role": "SHELVES",
            "door_material": "WOOD",
            "door_count": 2,
            "inner_drawers": 0,
            "outer_drawers": 2,
        },
        {
            "width": 780.0,
            "role": "HANGING_SHORT",
            "door_material": "WOOD",
            "door_count": 2,
            "inner_drawers": 2,
            "outer_drawers": 0,
        },
    ]

    updated_no_upper = panel_ui.apply_module_rows_to_spec(
        spec=base_spec,
        rows=rows,
        door_type="HINGED",
        left_filler=30.0,
        right_filler=30.0,
        has_upper=False,
        upper_door_style="HANDLE",
    )
    assert len(updated_no_upper["modules"]) == 3
    assert updated_no_upper["modules"][0]["id"] == "M1"
    assert updated_no_upper["modules"][0]["door_material"] == "GLASS"
    assert updated_no_upper["modules"][0]["inner_drawers"] == 1
    assert updated_no_upper["modules"][1]["module_overrides"]["outer_drawers"] == 2
    assert updated_no_upper["overrides"]["upper_cabinet_height"] == 0.0
    assert updated_no_upper["overrides"]["upper_door_style"] == "HANDLE"

    compiled_no_upper = compile_cabinet(CabinetSpec(**updated_no_upper)).model_dump(mode="json")
    assert all("_UPP_" not in p["id"].upper() for p in compiled_no_upper["parts"])

    # Bật lại kịch trần
    updated_with_upper = panel_ui.apply_module_rows_to_spec(
        spec=updated_no_upper,
        rows=rows,
        door_type="HINGED",
        left_filler=30.0,
        right_filler=30.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
    )
    assert "upper_cabinet_height" not in updated_with_upper["overrides"]
    assert updated_with_upper["overrides"]["upper_door_style"] == "BEVELED_45"


# ---------------------------------------------------------------------------
# 4. Dark Theme QSS & format_resize_delta_text
# ---------------------------------------------------------------------------
def test_dark_qss_and_resize_delta_formatter() -> None:
    qss = panel_ui.DARK_PANEL_QSS
    assert "QPushButton" in qss
    assert "QPushButton#primaryButton" in qss
    assert "QPushButton#accentButton" in qss
    assert "#2b2d30" in qss
    assert "#f3f4f6" in qss
    assert "#2563eb" in qss

    source = PANEL_UI_PATH.read_text(encoding="utf-8")
    assert 'setStyleSheet("padding:' not in source

    assert "chưa đọc mẫu gốc" in panel_ui.format_resize_delta_text(None, (2400.0, 600.0, 2600.0))
    delta_txt = panel_ui.format_resize_delta_text((1805.0, 600.0, 2700.0), (2400.0, 600.0, 2600.0))
    assert "ΔW = +595.0 mm" in delta_txt
    assert "ΔD = +0.0 mm" in delta_txt
    assert "ΔH = -100.0 mm" in delta_txt


# ---------------------------------------------------------------------------
# 5. Kiểm tra panel_ui.py khai báo đủ widget Mặt bằng, Dynamic Block & Mặt cắt
# ---------------------------------------------------------------------------
def test_panel_source_exposes_plan_tab_dynamic_block_and_slice_preview() -> None:
    source = PANEL_UI_PATH.read_text(encoding="utf-8")
    for token in (
        "elevation_plan_view",
        "preset_template_combo",
        "module_table",
        "btn_resize_preview_slices",
        "btn_resize_clear_slices",
        "resize_delta_label",
        "skipped_no_change",
        "DARK_PANEL_QSS",
        'view_mode="PLAN"',
    ):
        assert token in source, f"panel_ui.py thiếu thành phần bắt buộc: {token}"
