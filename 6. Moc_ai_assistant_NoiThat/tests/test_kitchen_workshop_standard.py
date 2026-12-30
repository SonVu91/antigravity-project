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
        fridge_position="RIGHT",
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
        fridge_position="RIGHT",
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

    # Cánh tủ trên không tay nắm: vát 45° cạnh dưới, dừng đúng đáy thùng upper_z0 (= đỉnh kính ốp, không thò đáy)
    upper_bot_z0 = min(p.origin.z for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "BOTTOM_PANEL" and "HOOD" not in p.id)
    upper_doors = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "DOOR_BEVELED_45" and "HOOD" not in (p.module_id or "")]
    assert upper_doors
    for ud in upper_doors:
        assert ud.origin.z == pytest.approx(upper_bot_z0, abs=0.2)
        assert ud.geom_type == "EXTRUDED_POLY"
        assert ud.extrude_plane == "YZ"
        assert ud.outer_2d is not None and len(ud.outer_2d) == 5
        assert (0.0, 0.0) not in ud.outer_2d, "Mặt vát 45° tủ trên phải cắt ở cạnh dưới mặt trong (y=0, z=0)!"

    # Hồi phủ ngoài cùng tủ trên cũng dừng đúng đáy thùng upper_z0 (không thò dưới kính ốp)
    upper_flush_sides = [
        p for p in compiled.parts
        if p.group == "KITCHEN_UPPER" and p.role in ("SIDE_LEFT", "SIDE_RIGHT") and p.material_group == "MDF_CANH"
    ]
    for us in upper_flush_sides:
        assert us.origin.z == pytest.approx(upper_bot_z0, abs=0.2)

    # Đèn LED gầm tủ trên âm vào đáy thùng (z == upper_z0)
    upper_leds = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "LED_STRIP_UNDER"]
    for led in upper_leds:
        assert led.origin.z == pytest.approx(upper_bot_z0, abs=0.2)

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
        fridge_position="RIGHT",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # Khối tủ lạnh phải có đủ 2 hồi bao dưới (Z=0..joint_z) + 2 hồi bao trên (joint_z..2650mm) tách khối <= 2440mm
    fridge_sides_low = [p for p in compiled.parts if "ENCL_SIDE_" in p.id]
    fridge_sides_up = [p for p in compiled.parts if "UP_SIDE_" in p.id]
    assert len(fridge_sides_low) == 2
    assert len(fridge_sides_up) == 2
    for s in fridge_sides_low:
        assert s.origin.z == pytest.approx(0.0)
    for su in fridge_sides_up:
        assert su.origin.z + su.size.h >= 2600.0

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
        fridge_position="RIGHT",
    )
    spec = plans["PA1_BALANCED"]
    sink = next(m for m in spec.modules if m.role == "SINK")
    updated = rebalance_on_width_edit(spec, module_id=sink.id, new_width=900.0)

    # Tủ lạnh & nhánh 2 vẫn được bảo toàn nguyên vẹn (mặc định tủ lạnh đầu trái SEG_1 hoặc đổi sang SEG_2)
    assert any(m.role == "FRIDGE" for m in updated.modules)
    compiled = compile_universal(updated)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    assert validate_abf_payload(build_abf_export_payload(compiled, updated)) == []


def test_kitchen_plinth_flush_with_door_and_sides_to_floor() -> None:
    plans = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=3450.0,
        height=2700.0,
        required_features=["SINK", "COOKTOP", "KNIFE_BOARD", "PULLOUT_SPICE", "RICE_BIN"],
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # 1. Hồi trái/phải tủ dưới cắm thẳng xuống đất Z=0
    base_sides = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.role in ("SIDE_LEFT", "SIDE_RIGHT")
    ]
    assert base_sides
    for s in base_sides:
        assert s.origin.z == pytest.approx(0.0, abs=0.1)

    # Mặt trước thùng (lấy theo hồi thùng MDF_THUNG, không tính hồi phủ ngoài MDF_CANH sâu bằng mặt cánh)
    carcass_front_y = min(s.origin.y + s.size.d for s in base_sides)

    # 2. Len chân trước ghép đôi 2 tấm, mặt ngoài bằng mặt trước thùng tủ
    plinth_fronts = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.id.endswith("PLINTH_FRONT")
    ]
    plinth_inners = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.id.endswith("PLINTH_FRONT_INNER")
    ]
    assert len(plinth_fronts) == len(plinth_inners) >= 2
    for pf in plinth_fronts:
        assert pf.origin.y + pf.size.d == pytest.approx(carcass_front_y, abs=0.1)

    # 3. Chặn khe trên cao 80mm ghép đôi 2 tấm, đỡ dưới mặt đá
    top_stops_outer = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.id.endswith("FINGER_STOP_TOP_OUTER")
    ]
    top_stops_inner = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.id.endswith("FINGER_STOP_TOP_INNER")
    ]
    assert len(top_stops_outer) == len(top_stops_inner) >= 2
    for ts in top_stops_outer:
        assert ts.size.h == pytest.approx(80.0, abs=0.1)
        assert ts.origin.y + ts.size.d == pytest.approx(carcass_front_y, abs=0.1)

    # 4. Chặn khe giữa 2 ngăn kéo cao 60mm
    mid_stops = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.role == "FINGER_STOP_MID"
    ]
    assert mid_stops
    for ms in mid_stops:
        assert ms.size.h == pytest.approx(60.0, abs=0.1)
        assert ms.origin.y + ms.size.d == pytest.approx(carcass_front_y, abs=0.1)

    # 5. Mọi thanh đáy/chân/giằng tủ dưới đều <= 2400mm (tự tách khối khi vượt khổ ván)
    for p in compiled.parts:
        if p.group in ("KITCHEN_BASE", "KITCHEN_UPPER", "KITCHEN_CEILING") and p.role in (
            "BOTTOM_PANEL", "TOP_PANEL", "PLINTH", "FINGER_STOP_TOP"
        ):
            assert p.size.w <= 2400.1, f"{p.id} vượt khổ ván 2400mm: w={p.size.w}"

    # 6. Tủ trên T1 & T2 có thanh giằng treo tường sau cao 60mm
    wall_cleats = [p for p in compiled.parts if p.role == "WALL_CLEAT"]
    assert wall_cleats
    for wc in wall_cleats:
        assert wc.size.h == pytest.approx(60.0, abs=0.1)

    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []


def test_l_kitchen_front_view_dw_support_and_flush_upper_corner() -> None:
    """Xác minh 3 chuẩn mới (L-Phải 4000x2200, Tủ lạnh đầu trái + MRB + Tầng kịch trần 350mm):
    1. Payload SketchUp chuẩn Front View: mặt cánh quay về -Y, Tủ lạnh ở đầu trái (x=0), nhánh 2 bên phải (x=3400..4000, y<0).
    2. Tấm hồi đỡ đá cạnh máy rửa bát đặt sát hồi tủ lạnh (sâu 600mm, MDF_CANH), hồi giữa MRB & chậu rửa là hồi thùng bình thường.
    3. Tủ trên T1 & Tầng kịch trần T2 không có nẹp góc (CORNER_FILLER_UPPER), cánh SEG_1 cắt chừa khe mở 3mm trước cánh SEG_2.
    """
    opts = solve_layout(
        cabinet_type="kitchen",
        total_width=4000.0,
        segment2_width=2200.0,
        depth=600.0,
        height=2800.0,
        brand="Eurogold",
        required_features=["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "PULLOUT_SPICE", "RICE_BIN", "FRIDGE"],
        shape="L_SHAPE",
        l_direction="RIGHT",
        fridge_position="LEFT",
        upper_ceiling_depth=350.0,
        corner_filler_mm=20.0,
    )
    spec = opts["PA1_BALANCED"]
    assert spec.overrides.corner_filler_upper == pytest.approx(0.0, abs=0.01)

    compiled = compile_universal(spec)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []

    # 1. Hồi đỡ đá MRB đặt sát hồi tủ lạnh (x = fridge_w), sâu 600mm MDF_CANH
    fridge_mod = next(m for m in spec.modules if m.role == "FRIDGE")
    dw_supports = [p for p in compiled.parts if p.id.endswith("_END_SUPPORT_L")]
    assert len(dw_supports) == 1
    assert dw_supports[0].origin.x == pytest.approx(fridge_mod.width, abs=0.5)
    assert dw_supports[0].size.d == pytest.approx(600.0, abs=0.5)
    assert dw_supports[0].material_group == "MDF_CANH"

    # Hồi trái khoang Chậu rửa (giữa MRB & Chậu) giữ là hồi thùng (không bị biến thành hồi phủ 600mm)
    sink_mod = next(m for m in spec.modules if m.role == "SINK")
    sink_left_sides = [
        p for p in compiled.parts
        if p.group == "KITCHEN_BASE" and p.role == "SIDE_LEFT" and abs(p.origin.x - (fridge_mod.width + 620.0)) <= 2.0
    ]
    for sl in sink_left_sides:
        assert sl.size.d < 590.0, f"Hồi giữa MRB & Chậu không được lồi bằng mặt cánh: {sl.size.d}"

    # 2. Tủ trên T1 & Tầng kịch trần T2 bỏ nẹp góc và bỏ CORNER_SEAL, có thanh hông giả 100mm kịch đáy + bịt kín góc
    assert not any("CORNER_FILLER_UPPER" in p.id or "CORNER_FILLER_CEILING" in p.id or "CORNER_SEAL" in p.id for p in compiled.parts)
    assert any("KITCHEN_UPPER_CORNER_HINGE_STILE_100" in p.id for p in compiled.parts)
    ceil_stiles = [p for p in compiled.parts if "KITCHEN_CEILING_CORNER_HINGE_STILE_100" in p.id]
    assert len(ceil_stiles) == 1
    # Thanh hông giả tầng kịch trần kéo thẳng kịch xuống tấm nóc T1 (không bị hẫng 60mm)
    upper_tops = [p for p in compiled.parts if p.group == "KITCHEN_UPPER" and p.role == "TOP_PANEL"]
    assert ceil_stiles[0].origin.z == pytest.approx(max(p.origin.z + p.size.h for p in upper_tops), abs=0.5)
    assert any("KITCHEN_UPPER_CORNER_BLIND_FACE" in p.id for p in compiled.parts)
    assert not any("KITCHEN_UPPER_CORNER_GAP_FILLER_80" in p.id for p in compiled.parts)
    assert not any("KITCHEN_CEILING_CORNER_GAP_FILLER_80" in p.id for p in compiled.parts)
    assert any(p.id.endswith("CORNER_FILLER_BASE_FACE") and p.material_group == "MDF_CANH" for p in compiled.parts)
    assert any(p.group == "KITCHEN_BASE" and p.id.endswith("_CORNER_HINGE_STILE_100") for p in compiled.parts)

    # 2a. Khối tủ kho trên cùng (T2): cao <= 480mm tự động chuyển sang cánh lật ngang (swing_dir="UP", hinge_side="TOP")
    ceil_doors = [
        p for p in compiled.parts
        if p.group == "KITCHEN_CEILING" and p.role in ("DOOR_WOOD", "DOOR_BEVELED_45")
    ]
    assert ceil_doors
    assert all(
        p.opening_symbol is not None
        and p.opening_symbol.swing_dir == "UP"
        and p.opening_symbol.hinge_side == "TOP"
        for p in ceil_doors
    )

    # 2b. Tủ bếp dưới bỏ hoàn toàn thanh đỡ nằm ngang (TOP_RAIL_FRONT), thanh sau đứng 17mm x 80mm
    assert not any(p.group == "KITCHEN_BASE" and p.role == "TOP_RAIL_FRONT" for p in compiled.parts)
    back_rails = [p for p in compiled.parts if p.group == "KITCHEN_BASE" and p.role == "TOP_RAIL_BACK"]
    assert back_rails
    for br in back_rails:
        assert br.size.d == pytest.approx(17.0, abs=0.5)
        assert br.size.h == pytest.approx(80.0, abs=0.5)
    seg1_upper_doors = [
        p for p in compiled.parts
        if (p.module_id or "").startswith("S1_") and p.group == "KITCHEN_UPPER" and p.role in ("DOOR_WOOD", "DOOR_BEVELED_45")
    ]
    assert seg1_upper_doors
    max_door_x1 = max(p.origin.x + p.size.w for p in seg1_upper_doors)
    assert max_door_x1 == pytest.approx(4000.0 - 350.0 - 2.0, abs=0.5)

    # 3. Payload SketchUp chuẩn Front View (mặt cánh quay về -Y, Tủ lạnh đầu trái, Nhánh 2 bên phải hướng -Y)
    payload = build_abf_export_payload(compiled, spec)
    assert validate_abf_payload(payload) == []
    fridge_parts = [p for p in payload["parts"] if p["module_id"] == fridge_mod.id]
    seg2_parts = [p for p in payload["parts"] if p["id"].startswith("SEG_2_")]
    assert min(p["origin"]["x"] for p in fridge_parts) == pytest.approx(0.0, abs=0.5)
    assert min(p["origin"]["y"] for p in fridge_parts) == pytest.approx(-700.0, abs=0.5)
    assert min(p["origin"]["x"] for p in seg2_parts) >= 3399.0
    assert min(p["origin"]["y"] for p in seg2_parts) < -1500.0


