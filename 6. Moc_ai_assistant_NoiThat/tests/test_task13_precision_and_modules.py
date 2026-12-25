"""Kiểm thử Task 13: Sửa lệch Box xoay, Khóa kích thước AI, OPEN_SHELF & ROUNDED_END_SHELF, Thân kẹp 70mm, Chặn cánh ngăn kéo & Dynamic Block 1-click."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from shapely.geometry import Polygon

from agents.ai_planner import (
    AIPlanRequest,
    BoxInput,
    _build_planner_prompt,
    plan_cabinet_with_ai,
)
from agents.cabinet_compiler import compile_cabinet
from agents.schemas import CabinetSpec, WorldTransform
from max_plugin import panel_ui
from max_plugin.max_builder import (
    _compute_box_max_position,
    _transform_local_to_world,
    read_box_input,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
GOLDEN_WARDROBE_PATH = ROOT_DIR / "tests" / "fixtures" / "golden_ir_wardrobe.json"
PANEL_UI_PATH = ROOT_DIR / "max_plugin" / "panel_ui.py"


class _Pt3:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)


class _Units:
    SystemType = "#millimeters"
    SystemScale = 1.0


class _Quat:
    def __init__(self, z_deg: float) -> None:
        self.z = float(z_deg)


class _FakeRT:
    def __init__(self) -> None:
        self.units = _Units()

    def quatToEuler(self, q: Any) -> _Pt3:
        return _Pt3(0.0, 0.0, getattr(q, "z", 0.0))


class _FakeRotatedBox:
    """Mô phỏng Box 3ds Max với pivot ở tâm đáy (pos) và AABB (min) trong World Space."""

    def __init__(
        self,
        width: float,
        depth: float,
        height: float,
        pos_xyz: tuple[float, float, float],
        rotation_z: float,
    ) -> None:
        self.width = float(width)
        self.length = float(depth)
        self.height = float(height)
        self.scale = _Pt3(1.0, 1.0, 1.0)
        self.pos = _Pt3(*pos_xyz)
        self.rotation = _Quat(rotation_z)
        self.rotation_z = float(rotation_z)

        # Tính AABB min trong World Space từ 4 góc đáy xoay quanh pos
        rad = math.radians(rotation_z)
        ca, sa = math.cos(rad), math.sin(rad)
        corners = [
            (-width / 2.0, -depth / 2.0),
            (width / 2.0, -depth / 2.0),
            (width / 2.0, depth / 2.0),
            (-width / 2.0, depth / 2.0),
        ]
        xs = [pos_xyz[0] + lx * ca - ly * sa for lx, ly in corners]
        ys = [pos_xyz[1] + lx * sa + ly * ca for lx, ly in corners]
        self.min = _Pt3(min(xs), min(ys), pos_xyz[2])


# ---------------------------------------------------------------------------
# 1. read_box_input với Box xoay 90° & 180° khớp tâm 0.000mm
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("angle_deg", [90.0, 180.0])
def test_read_box_input_rotated_90_and_180_exact_min_corner(angle_deg: float) -> None:
    rt = _FakeRT()
    width, depth, height = 2400.0, 600.0, 2700.0
    pos_xyz = (1500.0, -800.0, 50.0)
    box_node = _FakeRotatedBox(width, depth, height, pos_xyz, angle_deg)

    info = read_box_input(rt, box_node)
    wt = info["world_transform"]
    assert wt["rotation_z"] == pytest.approx(angle_deg)
    assert wt["z"] == pytest.approx(pos_xyz[2])

    # Dựng ngược lại 1 khối bao toàn tủ (origin=(0,0,0), size=(W,D,H)) -> tâm đáy phải trùng khớp 0.000mm với node.pos
    local_center = _compute_box_max_position(
        origin={"x": 0.0, "y": 0.0, "z": 0.0},
        size={"w": width, "d": depth, "h": height},
        rotation_z_deg=0.0,
    )
    rebuilt_world = _transform_local_to_world(local_center, wt)
    assert rebuilt_world[0] == pytest.approx(pos_xyz[0], abs=1e-6)
    assert rebuilt_world[1] == pytest.approx(pos_xyz[1], abs=1e-6)
    assert rebuilt_world[2] == pytest.approx(pos_xyz[2], abs=1e-6)


# ---------------------------------------------------------------------------
# 2. AI Planner khóa cứng kích thước Box & hướng dẫn OPEN_SHELF / ROUNDED_END_SHELF
# ---------------------------------------------------------------------------
def test_ai_planner_locks_box_geometry_and_supports_open_rounded_roles() -> None:
    req = AIPlanRequest(
        prompt="Tủ áo 4 khoang gồm hộc tủ 400 bên trái, 2 khoang giữa gỗ/kính, hộc đợt bo cong 250 bên phải",
        box=BoxInput(
            width=2650.0,
            depth=600.0,
            height=2850.0,
            base_z=20.0,
            world_transform=WorldTransform(x=350.0, y=-420.0, z=20.0, rotation_z=90.0),
        ),
        room_name="PN_MASTER",
    )

    prompt_txt = _build_planner_prompt(req, last_error=None, attempt=0)
    assert "OPEN_SHELF" in prompt_txt
    assert "ROUNDED_END_SHELF" in prompt_txt
    assert "left_wall_filler" in prompt_txt and "right_wall_filler" in prompt_txt
    assert "TUYỆT ĐỐI KHÔNG" in prompt_txt

    # Giả lập AI trả về sai total_height (2400 thay vì 2850), sai base_z, sai world_transform & chiều sâu
    drifted_ai_payload: Dict[str, Any] = {
        "schema_version": "5.5.1",
        "moc_cabinet_id": "TA01_PN_MASTER_AI",
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": 2600.0,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
            "wall_polyline": [[0.0, 0.0], [2650.0, 0.0]],
            "segments": [
                {"id": "SEG_A", "length": 2650.0, "base_depth": 550.0, "upper_depth": 550.0}
            ],
        },
        "overrides": {
            "door_type": "HINGED",
            "total_height": 2400.0,
            "upper_cabinet_height": 500.0,
            "plinth_height": 80.0,
            "top_filler": 50.0,
            "left_wall_filler": 0.0,
            "right_wall_filler": 0.0,
        },
        "modules": [
            {"id": "M1", "segment_id": "SEG_A", "tier": "FULL", "role": "OPEN_SHELF", "width": 400.0, "door_count": 0},
            {"id": "M2", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_SHORT", "width": 1000.0, "door_count": 2, "door_material": "WOOD"},
            {"id": "M3", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_LONG", "width": 1000.0, "door_count": 2, "door_material": "GLASS", "inner_drawers": 2},
            {"id": "M4", "segment_id": "SEG_A", "tier": "FULL", "role": "ROUNDED_END_SHELF", "width": 250.0, "door_count": 0},
        ],
    }

    def fake_llm(_prompt: str, _img: Optional[str], _mime: str) -> str:
        return json.dumps(drifted_ai_payload, ensure_ascii=False)

    spec, compiled, retries = plan_cabinet_with_ai(req, llm_callable=fake_llm)
    assert retries == 0
    assert spec.placement.base_z == pytest.approx(20.0)
    assert spec.placement.world_transform.x == pytest.approx(350.0)
    assert spec.placement.world_transform.y == pytest.approx(-420.0)
    assert spec.placement.world_transform.z == pytest.approx(20.0)
    assert spec.placement.world_transform.rotation_z == pytest.approx(90.0)
    assert spec.placement.segments[0].length == pytest.approx(2650.0)
    assert spec.placement.segments[0].base_depth == pytest.approx(600.0)
    assert spec.placement.segments[0].upper_depth == pytest.approx(600.0)
    assert spec.overrides.total_height == pytest.approx(2850.0)
    assert spec.ceiling_height >= 2870.0
    assert compiled.audit_report.status != "BLOCK"


# ---------------------------------------------------------------------------
# 3. Thân kẹp giữa 70mm phẳng mặt trước & Thanh chặn cánh ngăn kéo DRAWER_FACE_STOP
# ---------------------------------------------------------------------------
def test_upper_clamp_70mm_and_drawer_face_stop() -> None:
    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    spec = CabinetSpec.model_validate(fixture["spec"])
    compiled = compile_cabinet(spec)
    by_id = {p.id: p for p in compiled.parts}

    t = 17.0
    gap = 2.0
    carcass_d = 600.0 - t - gap  # 581.0

    backing = by_id["P_M1_UPP_FINGER_BACKING"]
    low_top = by_id["P_M1_LOW_TOP"]
    upp_bottom = by_id["P_M1_UPP_BOTTOM"]

    assert backing.role == "UPPER_FINGER_BACKING"
    assert backing.size.d == pytest.approx(17.0)
    assert backing.size.h == pytest.approx(25.0)
    # Mặt trước cả 3 thân cùng nằm trên mặt phẳng y_front = carcass_d (không thụt vào)
    assert backing.origin.y + backing.size.d == pytest.approx(carcass_d)
    assert low_top.origin.y + low_top.size.d == pytest.approx(carcass_d)
    assert upp_bottom.origin.y + upp_bottom.size.d == pytest.approx(carcass_d)

    # Mỗi ngăn kéo trong của M2 (2 hộc) & M3 (3 hộc) đều có DRAWER_FACE_STOP che kín khe móc 25mm
    for mod_id, expected_cnt in (("M2", 2), ("M3", 3)):
        stops = [p for p in compiled.parts if p.module_id == mod_id and p.role == "DRAWER_FACE_STOP"]
        assert len(stops) == expected_cnt
        for i in range(1, expected_cnt + 1):
            drw = by_id[f"P_{mod_id}_DRW_{i}"]
            stop = by_id[f"P_{mod_id}_DRW_{i}_STOP"]
            assert stop.size.w == pytest.approx(drw.size.w)
            assert stop.size.d == pytest.approx(t)
            assert stop.size.h == pytest.approx(35.0)
            # Che phủ qua toàn bộ khoảng khe móc 25mm phía trên mặt cánh ngăn kéo
            assert stop.origin.z <= drw.origin.z + drw.size.h
            assert stop.origin.z + stop.size.h >= drw.origin.z + drw.size.h + 25.0


# ---------------------------------------------------------------------------
# 4. Biên dịch tủ showroom giống 90000.jpg: OPEN_SHELF + ROUNDED_END_SHELF
# ---------------------------------------------------------------------------
def test_open_shelf_and_rounded_end_shelf_compilation() -> None:
    tpl = panel_ui.build_preset_template_spec(
        template_key="SHOWROOM_4BAY",
        total_width=2650.0,
        depth=600.0,
        height=2700.0,
    )
    spec_dict = {
        "schema_version": "5.5.1",
        "moc_cabinet_id": "TA13_SHOWROOM_TEST",
        "cabinet_type": "wardrobe",
        "room_name": "PN_MASTER",
        "factory_profile": "xuong_mac_dinh",
        "ceiling_height": 2700.0,
        "placement": {
            "shape": "I_SHAPE",
            "base_z": 0.0,
            "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
            "wall_polyline": [[0.0, 0.0], [2650.0, 0.0]],
            "segments": [{"id": "SEG_A", "length": 2650.0, "base_depth": 600.0, "upper_depth": 600.0}],
        },
        "overrides": {
            "door_type": "HINGED",
            "total_height": 2700.0,
            "left_wall_filler": 0.0,
            "right_wall_filler": 0.0,
        },
        "modules": tpl["modules"],
    }
    spec = CabinetSpec.model_validate(spec_dict)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status != "BLOCK"

    # M1: OPEN_SHELF -> 4 đợt ngang hở, KHÔNG có cánh/tay nắm tầng dưới, tầng trên vẫn có cánh kín
    m1_parts = [p for p in compiled.parts if p.max_only and p.module_id == "M1"]
    m1_shelves = [p for p in m1_parts if p.role == "SHELF"]
    assert len(m1_shelves) == 4
    assert not any("_LOW_DOOR_" in p.id or "_LOWER_HANDLE_" in p.id for p in m1_parts)
    assert any("_UPP_DOOR_" in p.id for p in m1_parts)

    # M4: ROUNDED_END_SHELF -> EXTRUDED_POLY (extrude_plane="XY", outer_2d > 4 điểm, Polygon hợp lệ), không cánh, bỏ vách phải
    m4_parts = [p for p in compiled.parts if p.max_only and p.module_id == "M4"]
    m4_polys = [p for p in m4_parts if p.geom_type == "EXTRUDED_POLY"]
    assert len(m4_polys) == 7  # 1 đáy + 1 nóc + 5 đợt bo cong
    for poly_part in m4_polys:
        assert poly_part.extrude_plane == "XY"
        assert poly_part.thickness == pytest.approx(17.0)
        assert poly_part.outer_2d is not None and len(poly_part.outer_2d) > 4
        poly = Polygon(poly_part.outer_2d)
        assert poly.is_valid and poly.area > 0.0

    assert any(p.role == "SIDE_LEFT" for p in m4_parts)
    assert not any(p.role == "SIDE_RIGHT" for p in m4_parts)
    assert not any("DOOR" in p.role for p in m4_parts)


# ---------------------------------------------------------------------------
# 5. Dynamic Block SHOWROOM_4BAY, đồng bộ segment length, nhãn tiếng Việt & 1-click
# ---------------------------------------------------------------------------
def test_dynamic_block_showroom_preset_and_auto_sync_segment_length() -> None:
    keys = [k for k, _ in panel_ui.PRESET_TEMPLATES]
    assert "SHOWROOM_4BAY" in keys

    # Kiểm tra bảng ánh xạ nhãn tiếng Việt thuần Python
    assert dict(panel_ui.DOOR_TYPE_LABELS)["HINGED"] == "Cánh mở"
    assert dict(panel_ui.MODULE_ROLE_LABELS)["OPEN_SHELF"] == "Hộc trang trí hở"
    assert dict(panel_ui.MODULE_ROLE_LABELS)["ROUNDED_END_SHELF"] == "Kệ bo cong đầu hồi"
    assert dict(panel_ui.DOOR_MATERIAL_LABELS)["GLASS"] == "Cánh kính"

    # Kiểm tra SHOWROOM_4BAY khớp chính xác chiều rộng khả dụng
    tpl = panel_ui.build_preset_template_spec("SHOWROOM_4BAY", total_width=2800.0, left_filler=50.0, right_filler=50.0)
    assert [m["role"] for m in tpl["modules"]] == [
        "OPEN_SHELF",
        "HANGING_SHORT",
        "HANGING_LONG",
        "ROUNDED_END_SHELF",
    ]
    assert tpl["modules"][0]["width"] == pytest.approx(400.0)
    assert tpl["modules"][3]["width"] == pytest.approx(250.0)
    assert sum(m["width"] for m in tpl["modules"]) == pytest.approx(2700.0)

    # Kiểm tra apply_module_rows_to_spec tự động đồng bộ segments[0]["length"] & wall_polyline
    fixture = json.loads(GOLDEN_WARDROBE_PATH.read_text(encoding="utf-8"))
    base_spec = fixture["spec"]
    new_rows = [
        {"width": 400.0, "role": "OPEN_SHELF", "door_material": "WOOD", "door_count": 0, "inner_drawers": 0, "outer_drawers": 0},
        {"width": 1000.0, "role": "HANGING_SHORT", "door_material": "WOOD", "door_count": 2, "inner_drawers": 0, "outer_drawers": 0},
        {"width": 1000.0, "role": "HANGING_LONG", "door_material": "GLASS", "door_count": 2, "inner_drawers": 2, "outer_drawers": 0},
        {"width": 250.0, "role": "ROUNDED_END_SHELF", "door_material": "WOOD", "door_count": 0, "inner_drawers": 0, "outer_drawers": 0},
    ]
    updated = panel_ui.apply_module_rows_to_spec(
        spec=base_spec,
        rows=new_rows,
        door_type="HINGED",
        left_filler=0.0,
        right_filler=0.0,
        has_upper=True,
        upper_door_style="BEVELED_45",
    )
    assert updated["placement"]["segments"][0]["length"] == pytest.approx(2650.0)
    assert updated["placement"]["wall_polyline"] == [[0.0, 0.0], [2650.0, 0.0]]
    compiled = compile_cabinet(CabinetSpec.model_validate(updated))
    assert compiled.audit_report.status != "BLOCK"

    # Kiểm tra mã nguồn panel_ui.py gọi _on_apply_modules_to_2d ngay trong _on_apply_preset_template
    source = PANEL_UI_PATH.read_text(encoding="utf-8")
    assert "_ensure_base_spec_for_dynamic_block" in source
    apply_tpl_idx = source.index("def _on_apply_preset_template")
    next_def_idx = source.index("def _on_add_module_row", apply_tpl_idx)
    apply_tpl_body = source[apply_tpl_idx:next_def_idx]
    assert "self._on_apply_modules_to_2d()" in apply_tpl_body
