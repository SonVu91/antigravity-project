"""Bộ kiểm thử toàn diện MỘC v6 — Giai đoạn 1:
- 5 file Catalog Hãng & Vật liệu xưởng (`config/catalogs/`) + `agents/catalog_loader.py`
- Lõi `Universal Shell + Cell Engine` + `Zero-Overlap AABB Gate` (`agents/universal_engine.py`)
- Bộ `Auto-Solver` cân tim & `rebalance_on_width_edit` (`agents/auto_solver.py`)
- Tương thích 100% cổng kiểm định `validate_abf_payload()` trong `agents/skp_exporter.py`
"""

from __future__ import annotations

import pytest

from agents.auto_solver import rebalance_on_width_edit, solve_layout
from agents.catalog_loader import (
    get_item_by_code,
    list_materials,
    load_catalogs,
    query_items,
    validate_item_fit,
)
from agents.schemas import PartIR, Point3D, Size3D
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal


def _module_centers(spec, tier: str) -> dict[str, float]:
    cursor = 0.0
    centers: dict[str, float] = {}
    for m in spec.modules:
        if m.tier != tier:
            continue
        centers[m.role] = cursor + 0.5 * m.width
        cursor += m.width
    return centers


def _assert_no_double_wall_34mm_in_mdf(parts: list[PartIR]) -> None:
    """Xác minh không tồn tại 2 tấm hồi/vách MDF_THUNG dày 17mm đặt sát nhau thành 34mm."""
    vertical_mdf = [
        p
        for p in parts
        if p.geom_type == "BOX"
        and p.material_group == "MDF_THUNG"
        and p.role in {"SIDE_LEFT", "SIDE_RIGHT", "DIVIDER"}
    ]
    for i in range(len(vertical_mdf)):
        a = vertical_mdf[i]
        ax0, ax1 = a.origin.x, a.origin.x + a.size.w
        az0, az1 = a.origin.z, a.origin.z + a.size.h
        for j in range(i + 1, len(vertical_mdf)):
            b = vertical_mdf[j]
            bx0, bx1 = b.origin.x, b.origin.x + b.size.w
            bz0, bz1 = b.origin.z, b.origin.z + b.size.h
            # Chỉ xét cùng tầng Z
            if min(az1, bz1) - max(az0, bz0) <= 10.0:
                continue
            # Cho phép hồi kép tại mối nối tách khối khi vượt khổ ván 2400mm (ví dụ UPPER_RUN_1_SIDE_R <-> UPPER_RUN_2_SIDE_L)
            if (
                a.role == "SIDE_RIGHT"
                and b.role == "SIDE_LEFT"
                and a.id.split("_SIDE_")[0] != b.id.split("_SIDE_")[0]
            ) or (
                a.role == "SIDE_LEFT"
                and b.role == "SIDE_RIGHT"
                and a.id.split("_SIDE_")[0] != b.id.split("_SIDE_")[0]
            ):
                continue
            gap_x = max(bx0 - ax1, ax0 - bx1)
            assert gap_x > 1.0, (
                f"Phát hiện vách đôi 34mm giữa {a.id} [{ax0:.1f}..{ax1:.1f}] "
                f"và {b.id} [{bx0:.1f}..{bx1:.1f}]"
            )


# ---------------------------------------------------------------------------
# 1. Kiểm thử Catalog Hãng & Validator
# ---------------------------------------------------------------------------

def test_load_all_five_catalog_files():
    bundle = load_catalogs()
    expected_categories = {
        "kitchen_hardware",
        "kitchen_appliances",
        "wardrobe_hardware",
        "living_and_bath",
        "workshop_materials",
    }
    assert expected_categories.issubset(set(bundle.categories))
    assert len(bundle.items) >= 45
    assert 10 <= len(bundle.materials) <= 20
    assert len(list_materials("WPB_THUNG")) >= 1
    assert len(list_materials("MDF_THUNG")) >= 1


def test_query_items_by_brand_role_and_width():
    euro_dish_800 = query_items(brand="Eurogold", role="DISH_RACK", cabinet_w=800.0)
    assert any(it.code == "EPV9080" for it in euro_dish_800)

    garis_pot_800 = query_items(brand="Garis", role="POT_DRAWER", cabinet_w=800.0)
    assert any(it.code == "GP02.80E" for it in garis_pot_800)

    tv_65 = get_item_by_code("TV-65")
    assert tv_65 is not None
    assert tv_65.carcass_rules["outer_w"] == 1450.0


def test_validate_item_fit_blocks_short_width_and_low_dishwasher_counter():
    dish_800 = get_item_by_code("EPV9080")
    assert dish_800 is not None
    # Thiếu lọt lòng (750 < 763 -> thiếu 13mm)
    issues_w = validate_item_fit(dish_800, inner_w=750.0, inner_d=310.0, inner_h=700.0, module_id="U_DISH")
    assert any(it.level == "BLOCK" and "13.0mm" in it.message for it in issues_w)

    # Đủ lọt lòng chuẩn (766mm) -> không BLOCK
    issues_ok = validate_item_fit(dish_800, inner_w=766.0, inner_d=310.0, inner_h=700.0, module_id="U_DISH")
    assert not any(it.level == "BLOCK" for it in issues_ok)

    # Máy rửa bát dưới mặt đá 820mm -> BLOCK cứng (thiếu 30mm so với 850mm)
    dw = get_item_by_code("SMS6ZCI49E")
    assert dw is not None
    issues_dw = validate_item_fit(
        dw, inner_w=600.0, inner_d=600.0, inner_h=800.0, counter_height=820.0, module_id="B_DW"
    )
    block_codes = [it.code for it in issues_dw if it.level == "BLOCK"]
    assert any("CATALOG_COUNTER_H_SHORT" in c for c in block_codes)
    assert any("CATALOG_INNER_H_SHORT" in c for c in block_codes)

    # Custom item vẫn kiểm định bình thường
    custom = {
        "code": "CUSTOM-RACK-750",
        "brand": "Custom",
        "role": "DISH_RACK",
        "name_vi": "Giá bát đặt riêng 750",
        "cabinet_w_nominal": 750.0,
        "inner_w_min": 714.0,
        "inner_d_min": 280.0,
        "inner_h_min": 550.0,
        "custom_override_allowed": True,
    }
    assert not any(
        it.level == "BLOCK"
        for it in validate_item_fit(custom, inner_w=716.0, inner_d=310.0, inner_h=650.0)
    )


# ---------------------------------------------------------------------------
# 2. Kiểm thử Auto-Solver cân tim (Bếp & Tủ Áo) + Rebalance khi sửa khoang
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("total_w", [3450.0, 3000.0, 2400.0])
def test_auto_solver_kitchen_alignment_and_no_slivers(total_w: float):
    features = (
        ["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "RICE_BIN"]
        if total_w >= 3000.0
        else ["SINK", "COOKTOP", "KNIFE_BOARD"]
    )
    variants = solve_layout(
        cabinet_type="kitchen",
        total_width=total_w,
        brand="Eurogold",
        required_features=features,
    )
    assert set(variants.keys()) == {"PA1_BALANCED", "PA2_WIDE_BAYS"}

    for name, spec in variants.items():
        base_mods = [m for m in spec.modules if m.tier == "BASE"]
        upper_mods = [m for m in spec.modules if m.tier == "UPPER"]

        assert abs(sum(m.width for m in base_mods) - total_w) <= 0.01, f"{name}: tổng BASE lệch"
        assert abs(sum(m.width for m in upper_mods) - total_w) <= 0.01, f"{name}: tổng UPPER lệch"
        assert all(m.width >= 200.0 for m in base_mods + upper_mods), f"{name}: sinh khoang vụn <200mm"

        base_c = _module_centers(spec, "BASE")
        upper_c = _module_centers(spec, "UPPER")
        assert abs(base_c["SINK"] - upper_c["DISH_RACK"]) <= 0.5, f"{name}: lệch tim SINK<->DISH_RACK"
        assert abs(base_c["COOKTOP"] - upper_c["HOOD"]) <= 0.5, f"{name}: lệch tim COOKTOP<->HOOD"

    # PA2 tối ưu ít khoang hơn hoặc bằng PA1
    pa1_base = [m for m in variants["PA1_BALANCED"].modules if m.tier == "BASE"]
    pa2_base = [m for m in variants["PA2_WIDE_BAYS"].modules if m.tier == "BASE"]
    assert len(pa2_base) <= len(pa1_base)


@pytest.mark.parametrize("total_w", [2400.0, 3200.0])
def test_auto_solver_wardrobe_balanced_doors_and_vertical_alignment(total_w: float):
    variants = solve_layout(
        cabinet_type="wardrobe",
        total_width=total_w,
        brand="Eurogold",
        required_features=["TROUSER_RACK"],
    )
    assert set(variants.keys()) == {"PA1_BALANCED", "PA2_WIDE_BAYS"}

    for name, spec in variants.items():
        base_mods = [m for m in spec.modules if m.tier == "BASE"]
        upper_mods = [m for m in spec.modules if m.tier == "UPPER"]
        assert abs(sum(m.width for m in base_mods) - total_w) <= 0.01
        assert abs(sum(m.width for m in upper_mods) - total_w) <= 0.01
        assert [m.width for m in base_mods] == [m.width for m in upper_mods]
        assert [m.door_count for m in base_mods] == [m.door_count for m in upper_mods]

        door_widths = [m.width / m.door_count for m in base_mods if m.door_count]
        assert all(400.0 - 0.5 <= dw <= 480.0 + 0.5 for dw in door_widths), f"{name}: {door_widths}"
        assert max(door_widths) - min(door_widths) <= 20.0


def test_rebalance_on_width_edit_keeps_locked_dishwasher_and_centerlines():
    variants = solve_layout(
        cabinet_type="kitchen",
        total_width=3450.0,
        brand="Eurogold",
        required_features=["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "RICE_BIN"],
        locked_widths={"DISHWASHER": 600.0},
    )
    spec = variants["PA1_BALANCED"]
    dw_mod = next(m for m in spec.modules if m.tier == "BASE" and m.role == "DISHWASHER")
    sink_mod = next(m for m in spec.modules if m.tier == "BASE" and m.role == "SINK")
    assert dw_mod.width == 600.0
    assert sink_mod.width == 800.0

    edited = rebalance_on_width_edit(
        spec=spec,
        module_id=sink_mod.id,
        new_width=900.0,
        locked_ids=[dw_mod.id],
        brand="Eurogold",
    )
    new_dw = next(m for m in edited.modules if m.id == dw_mod.id)
    new_sink = next(m for m in edited.modules if m.id == sink_mod.id)
    assert new_dw.width == 600.0
    assert new_sink.width == 900.0

    base_mods = [m for m in edited.modules if m.tier == "BASE"]
    upper_mods = [m for m in edited.modules if m.tier == "UPPER"]
    assert abs(sum(m.width for m in base_mods) - 3450.0) <= 0.01
    assert abs(sum(m.width for m in upper_mods) - 3450.0) <= 0.01
    assert all(m.width >= 200.0 for m in base_mods + upper_mods)

    base_c = _module_centers(edited, "BASE")
    upper_c = _module_centers(edited, "UPPER")
    assert abs(base_c["SINK"] - upper_c["DISH_RACK"]) <= 0.5
    assert abs(base_c["COOKTOP"] - upper_c["HOOD"]) <= 0.5

    # Biên dịch lại spec sau rebalance -> vẫn 0 va chạm 3D & 0 lỗi ABF
    compiled = compile_universal(edited)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    _assert_no_double_wall_34mm_in_mdf(compiled.parts)
    assert validate_abf_payload(build_abf_export_payload(compiled, edited)) == []

    # Khi khóa toàn bộ khoang khác -> báo lỗi rõ ràng thay vì phá vỡ tổng tường
    all_other_ids = [m.id for m in spec.modules if m.tier == "BASE" and m.id != sink_mod.id]
    with pytest.raises(ValueError, match="Không đủ không gian mở khóa"):
        rebalance_on_width_edit(
            spec=spec,
            module_id=sink_mod.id,
            new_width=950.0,
            locked_ids=all_other_ids,
        )


# ---------------------------------------------------------------------------
# 3. Kiểm thử Universal Shell + Cell Engine, Zero-Overlap AABB Gate & ABF
# ---------------------------------------------------------------------------

def test_aabb_gate_detects_intentional_overlap():
    p1 = PartIR(
        id="A", group="G", role="SIDE_LEFT", material_group="MDF_THUNG",
        geom_type="BOX", origin=Point3D(x=0, y=0, z=0), size=Size3D(w=17, d=580, h=700),
    )
    p2 = PartIR(
        id="B", group="G", role="BOTTOM_PANEL", material_group="MDF_THUNG",
        geom_type="BOX", origin=Point3D(x=10, y=0, z=0), size=Size3D(w=600, d=580, h=17),
    )
    overlaps = check_aabb_overlaps([p1, p2], eps=0.1)
    assert len(overlaps) == 1
    assert "A (SIDE_LEFT) <-> B (BOTTOM_PANEL)" in overlaps[0]


@pytest.mark.parametrize("total_w", [3450.0, 3000.0, 2400.0])
def test_compile_universal_kitchen_zero_overlap_and_abf_clean(total_w: float):
    features = (
        ["SINK", "COOKTOP", "DISHWASHER", "KNIFE_BOARD", "RICE_BIN"]
        if total_w >= 3000.0
        else ["SINK", "COOKTOP", "KNIFE_BOARD"]
    )
    variants = solve_layout(
        cabinet_type="kitchen",
        total_width=total_w,
        brand="Eurogold",
        required_features=features,
    )
    for name, spec in variants.items():
        compiled = compile_universal(spec)

        # 1. Cổng chống va chạm 3D Zero-Overlap AABB Gate
        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{name} ({total_w}mm) có va chạm 3D: {overlaps[:3]}"

        # 2. Không có vách đôi 34mm trong dải thùng MDF liên tục
        _assert_no_double_wall_34mm_in_mdf(compiled.parts)

        # 3. Không có lỗi BLOCK trong AuditReport
        blocks = [it for it in compiled.audit_report.items if it.level == "BLOCK"]
        assert blocks == [], f"{name} ({total_w}mm) có lỗi BLOCK: {blocks}"

        # 4. Có mặt đá EXTRUDED_POLY đục lỗ chậu & bếp từ + kính ốp bếp + thùng chậu WPB
        countertops = [p for p in compiled.parts if p.role == "COUNTERTOP"]
        assert len(countertops) == 1
        assert countertops[0].geom_type == "EXTRUDED_POLY"
        assert len(countertops[0].holes_2d) == 2
        assert any(p.role == "BACKSPLASH" for p in compiled.parts)
        assert any(p.material_group == "WPB_THUNG" for p in compiled.parts)

        # 5. Tương thích 100% cổng kiểm định ABF Pre-Flight Validator
        payload = build_abf_export_payload(compiled, spec)
        abf_errors = validate_abf_payload(payload)
        assert abf_errors == [], f"{name} ({total_w}mm) lỗi ABF: {abf_errors[:3]}"


@pytest.mark.parametrize("total_w", [2400.0, 3200.0])
def test_compile_universal_wardrobe_zero_overlap_and_abf_clean(total_w: float):
    variants = solve_layout(
        cabinet_type="wardrobe",
        total_width=total_w,
        brand="Eurogold",
        required_features=["TROUSER_RACK"],
    )
    for name, spec in variants.items():
        compiled = compile_universal(spec)

        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{name} ({total_w}mm) có va chạm 3D: {overlaps[:3]}"

        _assert_no_double_wall_34mm_in_mdf(compiled.parts)

        blocks = [it for it in compiled.audit_report.items if it.level == "BLOCK"]
        assert blocks == [], f"{name} ({total_w}mm) có lỗi BLOCK: {blocks}"

        payload = build_abf_export_payload(compiled, spec)
        abf_errors = validate_abf_payload(payload)
        assert abf_errors == [], f"{name} ({total_w}mm) lỗi ABF: {abf_errors[:3]}"

        # Kiểm tra phụ kiện treo & tay nắm nằm đúng tag '9. Phu kien' và is_board=False
        rod_parts = [p for p in payload["parts"] if p["role"] == "HANGING_ROD"]
        assert len(rod_parts) >= 1
        assert all(p["layer_tag"] == "9. Phu kien" and p["is_board"] is False for p in rod_parts)
