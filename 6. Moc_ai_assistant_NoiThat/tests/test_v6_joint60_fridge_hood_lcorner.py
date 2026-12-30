"""Kiểm định 5 nhánh chốt xưởng (Khớp nối 60mm, Tủ lạnh Side-by-Side, Hút mùi tách khối, Góc L, Đồng bộ 2D/A3)."""

from __future__ import annotations

import pytest

from agents.auto_solver import solve_layout
from agents.bom_mep_exporter import export_mep_2d_sheet
from agents.universal_engine import check_aabb_overlaps, compile_universal


def test_joint_60mm_same_depth_kitchen_and_wardrobe_zero_overlap() -> None:
    """Khối trên cùng chiều sâu: KHÔNG đáy riêng, có thanh chặn khe trước 60mm (MDF_THUNG) + giằng sau 60mm."""
    # 1. Tủ bếp T1-T2 cùng sâu 350mm (mặc định xưởng)
    k_spec = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=3200.0,
        height=2700.0,
        upper_ceiling_depth=350.0,
        required_features=["SINK", "COOKTOP", "KNIFE_BOARD", "PULLOUT_SPICE"],
    )["PA1_BALANCED"]
    k_comp = compile_universal(k_spec)
    assert check_aabb_overlaps(k_comp.parts) == []

    ceil_bottoms = [p for p in k_comp.parts if p.group == "KITCHEN_CEILING" and p.role == "BOTTOM_PANEL"]
    assert ceil_bottoms == [], "T2 cùng sâu 350mm với T1 không được có tấm đáy riêng!"
    ceil_blockers = [p for p in k_comp.parts if p.group == "KITCHEN_CEILING" and p.role == "JOINT_BLOCKER_60"]
    assert len(ceil_blockers) >= 2
    for b in ceil_blockers:
        assert b.size.h == pytest.approx(60.0, abs=0.5)
        assert b.material_group == "MDF_THUNG"

    # 2. Tủ áo 2 tầng
    w_spec = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        height=2700.0,
    )["PA1_BALANCED"]
    w_comp = compile_universal(w_spec)
    assert check_aabb_overlaps(w_comp.parts) == []

    w_up_bottoms = [p for p in w_comp.parts if p.group == "WARDROBE_UPPER" and p.role == "BOTTOM_PANEL"]
    assert w_up_bottoms == [], "Tủ áo tầng trên không được có tấm đáy riêng!"
    w_blockers = [p for p in w_comp.parts if p.group == "WARDROBE_UPPER" and p.role == "JOINT_BLOCKER_60"]
    assert len(w_blockers) >= 2
    for b in w_blockers:
        assert b.size.h == pytest.approx(60.0, abs=0.5)
        assert b.material_group == "MDF_THUNG"


def test_joint_60mm_deeper_t2_keeps_bottom_panel_and_adds_blocker() -> None:
    """Tủ bếp T2 sâu 600mm nhô hơn T1 350mm: giữ đáy kín che gầm nhô, cánh phủ hết xuống bằng đáy (0 chặn khe 60mm), 0 va chạm."""
    k_spec = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=3000.0,
        height=2700.0,
        upper_ceiling_depth=600.0,
        required_features=["SINK", "COOKTOP"],
    )["PA1_BALANCED"]
    k_comp = compile_universal(k_spec)
    assert check_aabb_overlaps(k_comp.parts) == []

    ceil_bottoms = [p for p in k_comp.parts if p.group == "KITCHEN_CEILING" and p.role == "BOTTOM_PANEL"]
    assert len(ceil_bottoms) >= 1, "T2 sâu hơn T1 phải giữ đáy kín che gầm nhô!"
    ceil_blockers = [p for p in k_comp.parts if p.group == "KITCHEN_CEILING" and p.role == "JOINT_BLOCKER_60"]
    assert len(ceil_blockers) == 0, "T2 sâu 600mm cánh phủ bằng đáy không dùng thanh chặn khe 60mm!"
    ceil_doors = [p for p in k_comp.parts if p.group == "KITCHEN_CEILING" and p.role in ("DOOR_WOOD", "DOOR_BEVELED_45")]
    assert ceil_doors
    bot_z0 = ceil_bottoms[0].origin.z
    for d in ceil_doors:
        assert abs(d.origin.z - bot_z0) <= 2.0, f"Cánh T2 sâu 600mm phải phủ bằng đáy thùng ({bot_z0}), thực tế {d.origin.z}"


@pytest.mark.parametrize("pos", ["LEFT", "RIGHT"])
def test_standard_side_by_side_fridge_i_shape_and_l_shape(pos: str) -> None:
    """Mẫu tủ lạnh Side-by-Side (Khach bep aTruong): 1000x1800x700, 3 thanh giằng 80mm, khoang giữa cánh lật khóa đỉnh T1."""
    # Bếp chữ I có tủ lạnh
    spec_i = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=4000.0,
        height=2750.0,
        upper_ceiling_depth=350.0,
        required_features=["SINK", "COOKTOP", "FRIDGE"],
        fridge_position=pos,
    )["PA1_BALANCED"]
    comp_i = compile_universal(spec_i)
    assert check_aabb_overlaps(comp_i.parts) == []

    fr_mod = next(m for m in spec_i.modules if m.role == "FRIDGE")
    assert fr_mod.width == pytest.approx(1034.0, abs=1.0)  # 1000 lọt lòng + 2*17mm

    # 3 thanh giằng sau 80mm trong hốc tủ lạnh (không hậu sau lưng tủ lạnh)
    cleats_80 = [p for p in comp_i.parts if "BACK_CLEAT_80_" in p.id]
    assert len(cleats_80) == 3
    for c in cleats_80:
        assert c.size.h == pytest.approx(80.0, abs=0.5)

    # Khoang giữa có hậu 8mm + 1 cánh lật ngang (swing_dir="UP") + đỉnh khóa đúng bằng đỉnh T1
    mid_flap = [p for p in comp_i.parts if "MID_DOOR_FLAP" in p.id]
    assert len(mid_flap) == 1
    assert mid_flap[0].opening_symbol is not None and mid_flap[0].opening_symbol.swing_dir == "UP"

    # Khối trên tủ lạnh: không đáy riêng + có thanh chặn khe 60mm + 2 cánh vát 45° khe 25mm
    over_bottoms = [p for p in comp_i.parts if "OVER_BOTTOM" in p.id]
    assert over_bottoms == []
    over_blocker = [p for p in comp_i.parts if "OVER_JOINT_BLOCKER_60" in p.id]
    assert len(over_blocker) == 1 and over_blocker[0].size.h == pytest.approx(60.0, abs=0.5)

    # Hồi phủ sâu 700mm
    encl_sides = [p for p in comp_i.parts if "ENCL_SIDE_" in p.id]
    assert len(encl_sides) == 2
    for s in encl_sides:
        assert s.size.d == pytest.approx(700.0, abs=0.5)

    # Bếp chữ L có tủ lạnh
    spec_l = solve_layout(
        cabinet_type="kitchen",
        shape="L_SHAPE",
        total_width=3400.0,
        segment2_width=2400.0,
        height=2750.0,
        upper_ceiling_depth=350.0,
        required_features=["SINK", "COOKTOP", "DISHWASHER", "FRIDGE"],
        fridge_position=pos,
    )["PA1_BALANCED"]
    comp_l = compile_universal(spec_l)
    assert check_aabb_overlaps(comp_l.parts) == []


def test_custom_fridge_dimensions_machine_vs_cavity() -> None:
    """Nhập kích thước máy -> tự cộng +80W/+40H, Sâu = max(700, D); nhập lọt lòng -> giữ nguyên."""
    spec_machine = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=4000.0,
        height=2800.0,
        required_features=["SINK", "COOKTOP", "FRIDGE"],
        fridge_width=910.0,
        fridge_height=1780.0,
        fridge_depth=730.0,
        fridge_is_cavity=False,
    )["PA1_BALANCED"]
    fr_m = next(m for m in spec_machine.modules if m.role == "FRIDGE")
    assert fr_m.width == pytest.approx(910.0 + 80.0 + 34.0, abs=1.0)
    comp_m = compile_universal(spec_machine)
    assert check_aabb_overlaps(comp_m.parts) == []
    sides_m = [p for p in comp_m.parts if "ENCL_SIDE_" in p.id]
    assert sides_m[0].size.d == pytest.approx(730.0, abs=0.5)

    spec_cav = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=4000.0,
        height=2800.0,
        required_features=["SINK", "COOKTOP", "FRIDGE"],
        fridge_width=960.0,
        fridge_height=1820.0,
        fridge_depth=700.0,
        fridge_is_cavity=True,
    )["PA1_BALANCED"]
    fr_c = next(m for m in spec_cav.modules if m.role == "FRIDGE")
    assert fr_c.width == pytest.approx(960.0 + 34.0, abs=1.0)
    assert check_aabb_overlaps(compile_universal(spec_cav).parts) == []


def test_hood_split_block_no_low_bottom_and_led_cut_around_hood() -> None:
    """Khoang hút mùi tách khối (chuẩn mới): 0 đợt đáy ngang, 2 thanh nẹp đứng 80mm trước/sau ở +150mm, hậu từ +150mm, cánh phẳng nâng +70mm, cắt dừng LED."""
    spec = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=3200.0,
        height=2700.0,
        upper_ceiling_depth=350.0,
        required_features=["SINK", "COOKTOP", "KNIFE_BOARD", "PULLOUT_SPICE"],
    )["PA1_BALANCED"]
    comp = compile_universal(spec)
    assert check_aabb_overlaps(comp.parts) == []

    hood_mod = next(m for m in spec.modules if m.role == "HOOD")
    # Không còn tấm đáy ngang HOOD_BOTTOM_RAISED
    hood_raised_bot = [p for p in comp.parts if "HOOD_BOTTOM_RAISED" in p.id]
    assert hood_raised_bot == []

    # Có đúng 2 thanh nẹp đứng trước & sau cao 80mm đặt cách đáy tủ trên 150mm
    upper_low_bottoms = [
        p for p in comp.parts
        if p.group == "KITCHEN_UPPER" and p.role == "BOTTOM_PANEL"
    ]
    assert len(upper_low_bottoms) >= 1
    upper_z0 = min(p.origin.z for p in upper_low_bottoms)

    rail_f = [p for p in comp.parts if "HOOD_RAIL_FRONT" in p.id]
    rail_b = [p for p in comp.parts if "HOOD_RAIL_BACK" in p.id]
    assert len(rail_f) == 1 and len(rail_b) == 1
    for r in (rail_f[0], rail_b[0]):
        assert r.origin.z == pytest.approx(upper_z0 + 150.0, abs=0.2)
        assert r.size.h == pytest.approx(80.0, abs=0.2)
    # Thanh trước bằng mặt thùng, thanh sau sát trước hậu 8mm
    assert rail_f[0].origin.y > rail_b[0].origin.y + 150.0

    # Hậu 8mm khoang hút mùi bắt đầu từ z0 + 150mm
    hood_back = [p for p in comp.parts if p.module_id == hood_mod.id and p.role == "BACK_PANEL"]
    assert len(hood_back) == 1
    assert hood_back[0].origin.z == pytest.approx(upper_z0 + 150.0, abs=0.2)

    # 2 cánh hút mùi là cánh phẳng (DOOR_WOOD) nâng đáy +70mm so với đáy thùng upper_z0
    hood_doors = [p for p in comp.parts if p.module_id == hood_mod.id and p.role == "DOOR_WOOD"]
    assert len(hood_doors) == 2
    for hd in hood_doors:
        assert hd.origin.z == pytest.approx(upper_z0 + 70.0, abs=0.2)

    # Không có tấm đáy thấp nào ở upper_z0 chạy qua phạm vi X của khoang hút mùi
    hood_r = rail_f[0]
    for lb in upper_low_bottoms:
        assert (lb.origin.x + lb.size.w <= hood_r.origin.x + 1.0) or (lb.origin.x >= hood_r.origin.x + hood_r.size.w - 1.0)

    # LED gầm tủ trên âm vào đáy thùng (z == upper_z0) và cắt dừng hai bên khoang hút mùi
    leds = [p for p in comp.parts if p.group == "KITCHEN_UPPER" and p.role == "LED_STRIP_UNDER"]
    assert len(leds) >= 1
    for led in leds:
        assert led.origin.z == pytest.approx(upper_z0, abs=0.2)
        assert (led.origin.x + led.size.w <= hood_r.origin.x + 1.0) or (led.origin.x >= hood_r.origin.x + hood_r.size.w - 1.0)


def test_a3_proposal_sheet_syncs_fridge_and_flush_end_panels(tmp_path) -> None:
    """Tờ chốt A3 thể hiện khối Tủ lạnh Side-by-Side, cánh mở tầng KHO và hồi phủ ngoài 17mm."""
    spec = solve_layout(
        cabinet_type="kitchen",
        shape="I_SHAPE",
        total_width=4000.0,
        height=2750.0,
        upper_ceiling_depth=350.0,
        required_features=["SINK", "COOKTOP", "FRIDGE"],
        fridge_position="LEFT",
    )["PA1_BALANCED"]
    comp = compile_universal(spec)
    res = export_mep_2d_sheet(comp, spec, tmp_path)
    svg = open(res["svg_path"], encoding="utf-8").read()
    assert "#c8ad8d" in svg, "Tờ chốt A3 phải vẽ hồi phủ ngoài 17mm!"
    assert "KHO " in svg
