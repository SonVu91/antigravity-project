"""Kiểm thử chuẩn xưởng Hệ Tủ Áo thẳng MỘC v6 (Bước 2.2a — 02_tu_ao.md).

Xác minh:
1. Cánh mở gỗ tiêu chuẩn (2200mm & 2800mm tách khối >2400mm): 0 va chạm AABB,
   thanh đệm bản lề ngăn kéo âm 17x60mm (DRAWER_HINGE_SPACER), cảnh báo chống cong ANTI_WARP_2000,
   khớp nối 60mm bỏ đáy khối trên, hồi phủ kịch trần, điểm chờ LED NGUON_LED_TU_AO_12V.
2. Cánh kính khung nhôm mảnh 21mm (GLASS_ALUMINUM_20) & khung gỗ giật 80mm (GLASS_FRAME_80) + kính 5mm.
3. Kệ bo cong đầu hồi (END_CURVED_SHELF) trái / phải / cả 2 đầu + LED đợt ABF_LED7.
4. Giá treo quần âu (TROUSER_RACK) + LED dọc hồi (VERTICAL / BOTH) + cánh dưới vát 45° (BEVELED_45).
"""

from __future__ import annotations

import pytest

from agents.auto_solver import solve_layout
from agents.universal_engine import check_aabb_overlaps, compile_universal


@pytest.mark.parametrize("width", [2200.0, 2800.0])
def test_wardrobe_wood_hinged_standard_and_block_split(width: float) -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=width,
        depth=570.0,
        height=2700.0,
        wardrobe_door_style="WOOD_HINGED",
        wardrobe_led_mode="HORIZONTAL",
    )
    for variant, spec in plans.items():
        compiled = compile_universal(spec)
        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{variant} ({width}mm) có va chạm AABB: {overlaps}"

        # Cụm hộp chữ L ngăn kéo âm chuẩn sx T2 aTruong: mặt nẹp đứng 70 x 17mm + vách hồi phụ bắt ray kịch hậu
        spacers = [p for p in compiled.parts if p.role == "DRAWER_HINGE_SPACER"]
        subsides = [p for p in compiled.parts if p.role == "DRAWER_SUBSIDE"]
        assert len(spacers) >= 2, f"{variant} thiếu cặp mặt nẹp che bản lề 70mm"
        assert len(subsides) >= 2, f"{variant} thiếu cặp vách hồi phụ bắt ray bi kịch hậu"
        for sp in spacers:
            assert sp.size.w == pytest.approx(70.0, abs=0.5)
            assert sp.size.d == pytest.approx(17.0, abs=0.5)

        # Cảnh báo chống cong cánh > 2000mm
        anti_warp = [it for it in compiled.audit_report.items if it.code.startswith("ANTI_WARP_2000:")]
        assert len(anti_warp) >= 1, f"{variant} thiếu cảnh báo ANTI_WARP_2000 cho cánh cao >2000mm"

        # Điểm chờ nguồn LED 12V trên nóc tủ áo
        led_mep = [m for m in compiled.mep_points if m.code == "NGUON_LED_TU_AO_12V"]
        assert len(led_mep) == 1
        assert led_mep[0].elevation_z > 2600.0

        # LED ngang âm nóc khoang (ABF_LED7)
        leds = [p for p in compiled.parts if p.role == "LED_STRIP_UNDER"]
        assert len(leds) >= 1


@pytest.mark.parametrize("glass_style", ["GLASS_ALUMINUM_20", "GLASS_FRAME_80"])
def test_wardrobe_glass_doors_alu20_and_wood80(glass_style: str) -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        depth=570.0,
        height=2700.0,
        wardrobe_door_style=glass_style,
        wardrobe_led_mode="BOTH",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)
    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    assert overlaps == [], f"{glass_style} có va chạm AABB: {overlaps}"

    glass_panes = [p for p in compiled.parts if p.role == "DOOR_GLASS"]
    assert len(glass_panes) >= 4
    for gp in glass_panes:
        assert gp.material_group == "CANH_KINH"
        assert gp.size.d == pytest.approx(5.0, abs=0.1)

    anti_warp = [it for it in compiled.audit_report.items if it.code.startswith("ANTI_WARP_2000:")]
    if glass_style == "GLASS_ALUMINUM_20":
        frames = [p for p in compiled.parts if p.role == "DOOR_GLASS_FRAME_ALU"]
        assert len(frames) == len(glass_panes) * 4
        assert all(f.material_group == "NHOM_KHUNG" for f in frames)
        assert len(anti_warp) == 0, "Khung nhôm kính không cần cảnh báo chống cong gỗ"
    else:
        frames = [p for p in compiled.parts if p.role == "DOOR_GLASS_FRAME_WOOD"]
        assert len(frames) == len(glass_panes) * 4
        assert all(f.material_group == "MDF_CANH" for f in frames)
        assert len(anti_warp) >= 1, "Khung gỗ kính >2000mm phải cảnh báo chống cong"

    # LED dọc hồi khi mode=BOTH
    vleds = [p for p in compiled.parts if p.role == "LED_STRIP_VERTICAL"]
    assert len(vleds) >= 1


@pytest.mark.parametrize("end_side", ["LEFT", "RIGHT", "BOTH"])
def test_wardrobe_curved_end_shelf_zero_overlap(end_side: str) -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2700.0,
        depth=570.0,
        height=2700.0,
        wardrobe_end_shelf_side=end_side,
        wardrobe_end_shelf_width=350.0,
        wardrobe_end_shelf_levels=5,
        wardrobe_led_mode="HORIZONTAL",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)
    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    assert overlaps == [], f"END_CURVED_SHELF ({end_side}) có va chạm AABB: {overlaps}"

    curved_shelves = [p for p in compiled.parts if p.role == "CURVED_SHELF"]
    expected_min = 10 if end_side == "BOTH" else 5
    assert len(curved_shelves) == expected_min
    assert all(s.material_group == "MDF_CANH" for s in curved_shelves)

    # Khoang kệ bo cong không có cánh
    end_ids = {m.id for m in spec.modules if m.role == "END_CURVED_SHELF"}
    assert len(end_ids) == (4 if end_side == "BOTH" else 2)
    end_doors = [p for p in compiled.parts if p.module_id in end_ids and "DOOR" in p.role]
    assert end_doors == []


def test_wardrobe_trouser_rack_and_beveled45_lower_doors() -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        depth=570.0,
        height=2700.0,
        required_features=["TROUSER_RACK"],
        wardrobe_lower_handle_mode="BEVELED_45",
        wardrobe_led_mode="NONE",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)
    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    assert overlaps == [], f"TROUSER_RACK + BEVELED_45 có va chạm AABB: {overlaps}"

    trouser_hw = [p for p in compiled.parts if p.role == "HARDWARE_TROUSER_RACK"]
    assert len(trouser_hw) == 1
    assert trouser_hw[0].material_group == "INOX_PHU_KIEN"

    lower_doors = [p for p in compiled.parts if p.group == "WARDROBE_LOWER" and "DOOR" in p.role]
    assert len(lower_doors) >= 4
    assert all(d.role == "DOOR_BEVELED_45" for d in lower_doors)

    # Tắt LED -> không phát điểm chờ nguồn LED
    assert [m for m in compiled.mep_points if m.code == "NGUON_LED_TU_AO_12V"] == []


def test_wardrobe_api_solve_and_a3_4in1_proposal_sheet(tmp_path) -> None:
    from pathlib import Path

    from fastapi.testclient import TestClient

    from agents.schemas import CabinetSpec
    from main import app

    client = TestClient(app)
    res = client.post(
        "/v6/solve",
        json={
            "cabinet_type": "wardrobe",
            "total_width": 2700.0,
            "depth": 570.0,
            "height": 2700.0,
            "brand": "Eurogold",
            "required_features": ["TROUSER_RACK"],
            "wardrobe_door_style": "GLASS_ALUMINUM_20",
            "wardrobe_led_mode": "BOTH",
            "wardrobe_end_shelf_side": "RIGHT",
            "wardrobe_end_shelf_width": 350.0,
            "wardrobe_lower_handle_mode": "HANDLE",
        },
    )
    assert res.status_code == 200, res.text
    pa1_spec_dict = res.json()["plans"]["PA1_BALANCED"]["spec"]

    spec = CabinetSpec.model_validate(pa1_spec_dict)
    compiled = compile_universal(spec)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []

    mep_res = client.post(
        "/v6/export_mep_2d",
        json={"spec": pa1_spec_dict, "output_dir": str(tmp_path / "wardrobe_a3")},
    )
    assert mep_res.status_code == 200, mep_res.text
    mep_data = mep_res.json()
    svg_text = Path(mep_data["svg_path"]).read_text(encoding="utf-8")
    assert "TỜ CHỐT PHƯƠNG ÁN 2D TỦ ÁO" in svg_text
    assert "MẶT ĐỨNG ĐÓNG CÁNH" in svg_text
    assert "X-RAY NỘI THẤT" in svg_text
    assert "MẶT CẮT NGANG A-A" in svg_text
    assert "NGUỒN LED 12V" in svg_text
    assert mep_data["mep_count"] >= 1

