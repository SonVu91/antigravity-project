"""Bộ kiểm thử Đợt 1 — Chuẩn Tủ Bếp Xưởng (3 khối kịch trần, vát 45° 3D, không tay nắm, hồi tủ lạnh/MRB, thiết bị 3D + ABF)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agents.auto_solver import rebalance_on_width_edit, solve_layout
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal
from main import app

client = TestClient(app)


@pytest.mark.parametrize(
    "case_name,kwargs",
    [
        (
            "L_RIGHT_3200x2100_CEIL600_HANDLELESS",
            dict(
                cabinet_type="kitchen",
                shape="L_SHAPE",
                total_width=3200.0,
                segment2_width=2100.0,
                height=2700.0,
                required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
                l_direction="RIGHT",
                upper_ceiling_depth=None,
                kitchen_handle_mode="HANDLELESS",
                include_3d_appliances=True,
            ),
        ),
        (
            "L_LEFT_3200x2100_CEIL600_HANDLELESS",
            dict(
                cabinet_type="kitchen",
                shape="L_SHAPE",
                total_width=3200.0,
                segment2_width=2100.0,
                height=2700.0,
                required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
                l_direction="LEFT",
                upper_ceiling_depth=None,
                kitchen_handle_mode="HANDLELESS",
                include_3d_appliances=True,
            ),
        ),
        (
            "L_RIGHT_3200x2600_CEIL350_OVEN_FRIDGE",
            dict(
                cabinet_type="kitchen",
                shape="L_SHAPE",
                total_width=3200.0,
                segment2_width=2600.0,
                height=2700.0,
                required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE", "OVEN_TOWER"],
                l_direction="RIGHT",
                upper_ceiling_depth=350.0,
                kitchen_handle_mode="HANDLELESS",
                include_3d_appliances=True,
            ),
        ),
        (
            "L_RIGHT_3200x2100_HANDLES_ON",
            dict(
                cabinet_type="kitchen",
                shape="L_SHAPE",
                total_width=3200.0,
                segment2_width=2100.0,
                height=2700.0,
                required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
                l_direction="RIGHT",
                upper_ceiling_depth=None,
                kitchen_handle_mode="HANDLES",
                include_3d_appliances=True,
            ),
        ),
        (
            "I_SHAPE_3450_3TIER_HANDLELESS",
            dict(
                cabinet_type="kitchen",
                shape="I_SHAPE",
                total_width=3450.0,
                height=2700.0,
                required_features=["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "PULLOUT_SPICE", "RICE_BIN"],
                upper_ceiling_depth=None,
                kitchen_handle_mode="HANDLELESS",
                include_3d_appliances=True,
            ),
        ),
        (
            "I_SHAPE_2800_NO_CEIL",
            dict(
                cabinet_type="kitchen",
                shape="I_SHAPE",
                total_width=2800.0,
                height=2200.0,
                required_features=["SINK", "COOKTOP"],
                upper_ceiling_depth=0.0,
                kitchen_handle_mode="HANDLELESS",
                include_3d_appliances=False,
            ),
        ),
    ],
)
def test_kitchen_workshop_zero_overlap_and_abf_clean(case_name: str, kwargs: dict) -> None:
    plans = solve_layout(**kwargs)
    for variant, spec in plans.items():
        compiled = compile_universal(spec)
        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{case_name}/{variant} có va chạm 3D: {overlaps[:5]}"

        payload = build_abf_export_payload(compiled, spec)
        abf_errors = validate_abf_payload(payload)
        assert abf_errors == [], f"{case_name}/{variant} lỗi ABF Pre-Flight: {abf_errors[:5]}"


def test_kitchen_2700_splits_into_3_tiers_and_ceiling_depth_matches_base() -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3200.0,
        segment2_width=2100.0,
        height=2700.0,
        required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    groups = {p.group for p in compiled.parts}
    assert {"KITCHEN_BASE", "KITCHEN_UPPER", "KITCHEN_CEILING", "KITCHEN_TALL"}.issubset(groups)

    # Tầng tủ trên (KITCHEN_UPPER) cao chuẩn ~800mm (không kéo liền lên 2650mm)
    upper_sides = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "SIDE_LEFT"]
    assert upper_sides
    assert all(740.0 <= p.size.h <= 820.0 for p in upper_sides)

    # Tầng kịch trần (KITCHEN_CEILING) mặc định sâu bằng tủ dưới (~581mm carcass cho phủ bì 600mm)
    ceil_sides = [p for p in compiled.parts if p.group == "KITCHEN_CEILING" and p.role == "SIDE_LEFT"]
    assert ceil_sides
    assert all(p.size.d >= 545.0 for p in ceil_sides)
    assert all(300.0 <= p.size.h <= 550.0 for p in ceil_sides)


def test_kitchen_default_handleless_beveled_45_and_upper_door_overhang() -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3200.0,
        segment2_width=2100.0,
        height=2700.0,
        required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # Mặc định KHÔNG có bất kỳ tay nắm lồi nào
    handles = [p for p in compiled.parts if p.role == "DOOR_HANDLE"]
    assert handles == []

    # Cánh tủ dưới & mặt ngăn kéo đều là EXTRUDED_POLY vát cạnh 45° 3D thật (mặt cắt YZ 5 đỉnh)
    # Mặt tiền (y = t) phải phẳng thẳng đứng từ 0 -> h; mặt vát 45° quay VÀO TRONG (y = 0)
    # và đỉnh cánh tủ dưới phải chừa khe móc 25mm dưới đỉnh thùng!
    base_side_z1 = max(p.origin.z + p.size.h for p in compiled.parts if p.group == "KITCHEN_BASE" and p.role == "SIDE_LEFT")
    beveled_base = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.role in ("DOOR_BEVELED_45", "OUTER_DRAWER_BOX")
    ]
    assert len(beveled_base) >= 4
    for p in beveled_base:
        assert p.geom_type == "EXTRUDED_POLY"
        assert p.extrude_plane == "YZ"
        assert p.outer_2d is not None and len(p.outer_2d) == 5
        t_val = round(p.size.d, 4)
        h_val = round(p.size.h, 4)
        assert (t_val, 0.0) in p.outer_2d and (t_val, h_val) in p.outer_2d, "Mặt tiền (y=t) phải phẳng 100%!"
        assert (0.0, h_val) not in p.outer_2d, "Mặt vát 45° phải cắt ở mặt trong (y=0), không được ngược ra ngoài!"
        if p.role == "DOOR_BEVELED_45":
            assert base_side_z1 - (p.origin.z + p.size.h) == pytest.approx(50.0, abs=0.5)

    # Cánh tủ trên thò đáy 20mm vượt dưới đáy thùng để móc tay & che LED
    upper_side_z0 = min(p.origin.z for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "SIDE_LEFT")
    upper_doors = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "DOOR_WOOD"]
    assert upper_doors
    for ud in upper_doors:
        assert ud.origin.z == pytest.approx(upper_side_z0 - 20.0, abs=0.2)

    # Payload ABF gắn đúng profile BEVELED_45 cho cánh & ngăn kéo vát cạnh
    payload = build_abf_export_payload(compiled, spec)
    beveled_payload = [
        p for p in payload["parts"]
        if p["role"] in ("DOOR_BEVELED_45", "OUTER_DRAWER_BOX") and p["geom_type"] == "EXTRUDED_POLY"
    ]
    assert beveled_payload
    assert all(p["edge_band_profile"] == "BEVELED_45" for p in beveled_payload)


def test_kitchen_fridge_enclosure_dishwasher_end_panel_and_3d_appliances() -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3200.0,
        segment2_width=2100.0,
        height=2700.0,
        required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # Khối tủ lạnh phải có đủ 2 hồi bao kịch trần (Z=0 -> 2650mm)
    fridge_sides = [p for p in compiled.parts if "ENCL_SIDE_" in p.id]
    assert len(fridge_sides) == 2
    for s in fridge_sides:
        assert s.origin.z == pytest.approx(0.0)
        assert s.size.h >= 2600.0

    # Đầu hồi máy rửa bát có tấm hồi đỡ đá 17mm từ sàn lên đáy đá
    dw_end = [p for p in compiled.parts if "END_SUPPORT_L" in p.id]
    assert len(dw_end) == 1
    assert dw_end[0].size.w == pytest.approx(17.0)
    assert dw_end[0].origin.z == pytest.approx(0.0)

    # Phào nóc đóng kín 4 mặt, không còn thanh TOP_FILLER_BRACE thô
    braces = [p for p in compiled.parts if "TOP_FILLER_BRACE" in p.id]
    assert braces == []

    # Có đủ thiết bị 3D & LED gầm tủ trên, tất cả is_board=False và đúng layer
    payload = build_abf_export_payload(compiled, spec)
    roles_in_payload = {p["role"] for p in payload["parts"]}
    assert {
        "APPLIANCE_SINK",
        "APPLIANCE_FAUCET",
        "APPLIANCE_COOKTOP",
        "APPLIANCE_HOOD",
        "APPLIANCE_DISHWASHER",
        "APPLIANCE_FRIDGE",
        "HARDWARE_DISH_RACK",
        "HARDWARE_POT_RACK",
        "HARDWARE_CORNER_RACK",
        "LED_STRIP_UNDER",
    }.issubset(roles_in_payload)

    for p in payload["parts"]:
        if p["role"].startswith(("APPLIANCE_", "HARDWARE_")):
            assert p["is_board"] is False
            assert p["layer_tag"] == "9. Phu kien"
        if p["role"] == "LED_STRIP_UNDER":
            assert p["is_board"] is False
            assert p["layer_tag"] == "ABF_LED7"


def test_v6_api_solve_and_build_payload_with_new_kitchen_options() -> None:
    res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "kitchen",
            "shape": "L_SHAPE",
            "total_width": 3200,
            "segment2_width": 2100,
            "depth": 600,
            "height": 2700,
            "brand": "Eurogold",
            "required_features": ["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
            "l_direction": "LEFT",
            "upper_ceiling_depth": None,
            "kitchen_handle_mode": "HANDLELESS",
            "include_3d_appliances": True,
        },
    )
    assert res.status_code == 200
    spec_dict = res.json()["plans"]["PA1_BALANCED"]["spec"]
    assert spec_dict["overrides"]["l_direction"] == "LEFT"
    assert spec_dict["overrides"]["kitchen_handle_mode"] == "HANDLELESS"

    build_res = client.post("/v6/build_payload", json={"spec": spec_dict})
    assert build_res.status_code == 200
    data = build_res.json()
    assert data["aabb_overlaps"] == []
    assert data["abf_errors"] == []
    assert data["board_count"] > 40


def test_l_shape_rebalance_preserves_tall_and_segments() -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3200.0,
        segment2_width=2100.0,
        height=2700.0,
        required_features=["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"],
    )
    spec = plans["PA1_BALANCED"]
    sink = next(m for m in spec.modules if m.role == "SINK")
    updated = rebalance_on_width_edit(spec, module_id=sink.id, new_width=900.0)

    # Tủ lạnh & nhánh 2 vẫn được bảo toàn nguyên vẹn
    assert any(m.role == "FRIDGE" and m.segment_id == "SEG_2" for m in updated.modules)
    compiled = compile_universal(updated)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    assert validate_abf_payload(build_abf_export_payload(compiled, updated)) == []
