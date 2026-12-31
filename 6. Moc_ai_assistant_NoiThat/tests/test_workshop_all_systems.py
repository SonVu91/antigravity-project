"""Bộ kiểm thử Đợt 2 — Chuẩn mẫu xưởng cho đủ 3 hệ tủ còn lại: Tủ Áo, Kệ TV / Vách TV, Tủ Lavabo."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agents.auto_solver import solve_layout
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal
from main import app

client = TestClient(app)


@pytest.mark.parametrize(
    "name,kwargs",
    [
        ("WARDROBE_2400", dict(cabinet_type="wardrobe", total_width=2400.0, depth=600.0, height=2700.0)),
        ("WARDROBE_3000_TROUSER", dict(cabinet_type="wardrobe", total_width=3000.0, depth=600.0, height=2700.0, required_features=["TROUSER_RACK"])),
        ("TV_UNIT_3200_SOUNDBAR", dict(cabinet_type="tv_unit", total_width=3200.0, depth=380.0, height=2700.0, tv_code="TV-65", include_soundbar=True)),
        ("TV_UNIT_2400", dict(cabinet_type="tv_unit", total_width=2400.0, depth=380.0, height=2700.0, tv_code="TV-55", include_soundbar=False)),
        ("VANITY_1200_MIRROR", dict(cabinet_type="vanity", total_width=1200.0, depth=500.0, height=2700.0, basin_code="TOTO-LT548", include_mirror=True)),
        ("VANITY_900_COMPACT", dict(cabinet_type="vanity", total_width=900.0, depth=500.0, height=2700.0, basin_code="INAX-AL293V", include_mirror=True)),
    ],
)
def test_all_other_systems_zero_overlap_and_abf_clean(name: str, kwargs: dict) -> None:
    plans = solve_layout(**kwargs)
    for variant, spec in plans.items():
        compiled = compile_universal(spec)
        overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
        assert overlaps == [], f"{name}/{variant} có giao cắt 3D: {overlaps[:5]}"

        payload = build_abf_export_payload(compiled, spec)
        abf_errors = validate_abf_payload(payload)
        assert abf_errors == [], f"{name}/{variant} lỗi ABF Pre-Flight: {abf_errors[:5]}"


def test_wardrobe_upper_beveled_bottom_and_clean_top_filler() -> None:
    spec = solve_layout(cabinet_type="wardrobe", total_width=2400.0, depth=600.0, height=2700.0)["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # Cánh tầng kịch trần tủ áo là EXTRUDED_POLY vát cạnh 45° cạnh dưới (cao <= 650mm mặc định 1 cánh lật ngang/khoang chuẩn sx T2 aTruong)
    upper_doors = [p for p in compiled.parts if p.group == "WARDROBE_UPPER" and p.role == "DOOR_BEVELED_45"]
    assert len(upper_doors) >= 3
    assert all(d.opening_symbol is not None and d.opening_symbol.swing_dir == "UP" for d in upper_doors)
    for ud in upper_doors:
        assert ud.geom_type == "EXTRUDED_POLY"
        assert ud.extrude_plane == "YZ"
        assert ud.outer_2d is not None and len(ud.outer_2d) == 5
        # Đỉnh đầu ở z=0 phải là (bevel, 0) > 0 (vát mặt TRONG cạnh dưới), còn mặt tiền (17, 0) giữ phẳng 100%
        assert ud.outer_2d[0][1] == pytest.approx(0.0)
        assert 0.0 < ud.outer_2d[0][0] < 17.0
        assert ud.outer_2d[1] == (pytest.approx(17.0), pytest.approx(0.0))

    # Phào nóc đóng kín 4 mặt (không lộ lưới brace)
    assert [p for p in compiled.parts if "TOP_FILLER_BRACE" in p.id] == []


def test_tv_unit_handleless_beveled_drawers_and_under_led() -> None:
    spec = solve_layout(cabinet_type="tv_unit", total_width=3200.0, depth=380.0, height=2700.0, tv_code="TV-65", include_soundbar=True)["PA1_BALANCED"]
    compiled = compile_universal(spec)
    payload = build_abf_export_payload(compiled, spec)

    assert [p for p in compiled.parts if p.role == "DOOR_HANDLE"] == []
    drw_fronts = [p for p in compiled.parts if p.role == "OUTER_DRAWER_BOX"]
    assert drw_fronts
    assert all(p.geom_type == "EXTRUDED_POLY" for p in drw_fronts)

    led_parts = [p for p in payload["parts"] if p["role"] == "LED_STRIP_UNDER"]
    assert len(led_parts) == 1
    assert led_parts[0]["layer_tag"] == "ABF_LED7"
    assert led_parts[0]["is_board"] is False


def test_vanity_handleless_beveled_3d_basin_faucet_and_under_led() -> None:
    spec = solve_layout(cabinet_type="vanity", total_width=1200.0, depth=500.0, height=2700.0, basin_code="TOTO-LT548", include_mirror=True)["PA1_BALANCED"]
    compiled = compile_universal(spec)
    payload = build_abf_export_payload(compiled, spec)

    assert [p for p in compiled.parts if p.role == "DOOR_HANDLE"] == []
    roles = {p["role"] for p in payload["parts"]}
    assert {"APPLIANCE_SINK", "APPLIANCE_FAUCET", "LED_MIRROR", "LED_STRIP_UNDER"}.issubset(roles)

    for p in payload["parts"]:
        if p["role"] in ("APPLIANCE_SINK", "APPLIANCE_FAUCET", "LED_MIRROR"):
            assert p["is_board"] is False
            assert p["layer_tag"] == "9. Phu kien"
        if p["role"] == "LED_STRIP_UNDER":
            assert p["is_board"] is False
            assert p["layer_tag"] == "ABF_LED7"


def test_v6_build_payload_api_all_4_systems_200_ok() -> None:
    req_list = [
        {"cabinet_type": "kitchen", "shape": "L_SHAPE", "total_width": 3200, "segment2_width": 2100, "depth": 600, "height": 2700, "required_features": ["SINK", "COOKTOP", "DISHWASHER", "CORNER_LAZY_SUSAN", "FRIDGE"]},
        {"cabinet_type": "wardrobe", "total_width": 2400, "depth": 600, "height": 2700},
        {"cabinet_type": "tv_unit", "total_width": 3200, "depth": 380, "height": 2700, "tv_code": "TV-65", "include_soundbar": True},
        {"cabinet_type": "vanity", "total_width": 1200, "depth": 500, "height": 2700, "basin_code": "TOTO-LT548", "include_mirror": True},
    ]
    for req in req_list:
        r_solve = client.post("/v6/solve", json=req)
        assert r_solve.status_code == 200, f"Solve failed for {req['cabinet_type']}: {r_solve.text}"
        spec = r_solve.json()["plans"]["PA1_BALANCED"]["spec"]
        r_build = client.post("/v6/build_payload", json={"spec": spec})
        assert r_build.status_code == 200, f"Build failed for {req['cabinet_type']}: {r_build.text}"
        body = r_build.json()
        assert body["aabb_overlaps"] == []
        assert body["abf_errors"] == []
