"""Kiểm thử Mốc 1 — Nâng cấp lõi Hệ Tủ Áo v6 (Kế thừa 3ds Max + Chuẩn xưởng 02_tu_ao.md)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agents.auto_solver import (
    WARDROBE_PRESETS,
    build_wardrobe_quick_combo,
    flip_wardrobe_spec,
    solve_layout,
)
from agents.skp_exporter import build_abf_export_payload, validate_abf_payload
from agents.universal_engine import check_aabb_overlaps, compile_universal
from main import app


@pytest.mark.parametrize("rounded_style", ["OPEN_CURVED", "SOLID_FULL", "CUTOUT_MID"])
@pytest.mark.parametrize("end_side", ["LEFT", "RIGHT", "BOTH"])
def test_wardrobe_three_curved_styles_real_extruded_poly_zero_overlap_abf_pass(
    rounded_style: str,
    end_side: str,
) -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2600.0,
        depth=600.0,
        height=2700.0,
        wardrobe_end_shelf_side=end_side,
        wardrobe_end_shelf_width=350.0,
        wardrobe_rounded_style=rounded_style,
        wardrobe_rounded_radius=120.0,
        wardrobe_rounded_lower_height=850.0,
        wardrobe_rounded_lower_mode="HINGED_BEVELED",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    # 1. Phải có EXTRUDED_POLY bo cung tròn thật (outer_2d >= 24 đỉnh)
    curved_polys = [
        p
        for p in compiled.parts
        if p.geom_type == "EXTRUDED_POLY"
        and p.extrude_plane == "XY"
        and p.outer_2d is not None
        and len(p.outer_2d) >= 24
    ]
    assert len(curved_polys) >= 2, f"Thiếu hình học bo cong thật cho {rounded_style}/{end_side}"

    # 2. 0 va chạm AABB
    overlaps = check_aabb_overlaps(compiled.parts, eps=0.1)
    assert overlaps == [], f"Phát hiện va chạm AABB ({rounded_style}/{end_side}): {overlaps}"
    assert compiled.audit_report.status != "BLOCK"

    # 3. Đạt 100% cổng Pre-Flight ABF SketchUp
    payload = build_abf_export_payload(compiled, spec)
    abf_errors = validate_abf_payload(payload)
    assert abf_errors == [], f"Lỗi ABF ({rounded_style}/{end_side}): {abf_errors}"


def test_wardrobe_curved_cutout_mid_with_drawers_3() -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2600.0,
        depth=600.0,
        height=2700.0,
        wardrobe_end_shelf_side="RIGHT",
        wardrobe_rounded_style="CUTOUT_MID",
        wardrobe_rounded_lower_mode="DRAWERS_3",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)
    drw_parts = [p for p in compiled.parts if p.role == "ROUNDED_LOWER_DRAWER"]
    assert len(drw_parts) == 3
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    assert validate_abf_payload(build_abf_export_payload(compiled, spec)) == []


def test_wardrobe_sliding_door_system_tracks_and_overlapping_doors() -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        depth=650.0,
        height=2700.0,
        wardrobe_door_type="SLIDING",
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    tracks = [p for p in compiled.parts if p.role == "SLIDING_TRACK"]
    doors = [p for p in compiled.parts if p.role == "SLIDING_DOOR"]
    assert len(tracks) == 2
    assert len(doors) >= 2
    # Các cánh lùa so le trên 2 rãnh ray khác tọa độ Y
    ys = sorted({round(p.origin.y, 1) for p in doors})
    assert len(ys) == 2 and (ys[1] - ys[0]) >= 25.0
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    assert validate_abf_payload(build_abf_export_payload(compiled, spec)) == []


def test_wardrobe_wall_fillers_and_non_full_height_and_upper_handle() -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2600.0,
        depth=600.0,
        height=2200.0,
        wardrobe_full_height=False,
        left_wall_filler=50.0,
        right_wall_filler=40.0,
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)

    roles = {p.role for p in compiled.parts}
    assert "WALL_FILLER_LEFT" in roles
    assert "WALL_FILLER_RIGHT" in roles
    assert "TOP_FILLER" not in roles
    assert not any(p.group == "WARDROBE_UPPER" for p in compiled.parts)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []
    assert validate_abf_payload(build_abf_export_payload(compiled, spec)) == []


@pytest.mark.parametrize("preset_id,_label", WARDROBE_PRESETS)
def test_wardrobe_all_6_presets_compile_clean_zero_overlap_abf_pass(preset_id: str, _label: str) -> None:
    plans = solve_layout(
        cabinet_type="wardrobe",
        total_width=2600.0,
        depth=600.0,
        height=2700.0,
        wardrobe_preset=preset_id,
    )
    spec = plans["PA1_BALANCED"]
    compiled = compile_universal(spec)
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == [], f"AABB overlap on preset {preset_id}"
    assert validate_abf_payload(build_abf_export_payload(compiled, spec)) == [], f"ABF error on preset {preset_id}"


def test_wardrobe_quick_combo_mixed_wood_glass_and_flip() -> None:
    spec = build_wardrobe_quick_combo(
        total_width=2800.0,
        depth=600.0,
        height=2700.0,
        left_end_type="OPEN_SHELF",
        left_end_width=350.0,
        center_bays=3,
        glass_count=1,
        right_end_type="END_CURVED_SHELF",
        right_end_width=350.0,
        wardrobe_rounded_style="CUTOUT_MID",
        left_wall_filler=30.0,
        right_wall_filler=0.0,
    )
    compiled = compile_universal(spec)
    roles = {p.role for p in compiled.parts}
    assert "DOOR_WOOD" in roles
    assert "DOOR_GLASS" in roles
    assert "WALL_FILLER_LEFT" in roles
    assert check_aabb_overlaps(compiled.parts, eps=0.1) == []

    flipped = flip_wardrobe_spec(spec)
    assert flipped.overrides.right_wall_filler == 30.0
    assert flipped.overrides.left_wall_filler == 0.0
    assert flipped.overrides.wardrobe_end_shelf_side == "LEFT"
    compiled_flip = compile_universal(flipped)
    assert check_aabb_overlaps(compiled_flip.parts, eps=0.1) == []


def test_v6_wardrobe_api_endpoints_return_parts_and_presets() -> None:
    client = TestClient(app)

    r_presets = client.get("/v6/wardrobe/presets")
    assert r_presets.status_code == 200
    assert len(r_presets.json()["presets"]) == 6

    r_combo = client.post(
        "/v6/wardrobe/quick_combo",
        json={
            "total_width": 2600,
            "depth": 600,
            "height": 2700,
            "left_end_type": "END_CURVED_SHELF",
            "left_end_width": 350,
            "center_bays": 3,
            "glass_count": 1,
            "wardrobe_rounded_style": "CUTOUT_MID",
        },
    )
    assert r_combo.status_code == 200
    data = r_combo.json()
    assert data["audit_status"] != "BLOCK"
    assert len(data["parts"]) > 20
    assert any(p["geom_type"] == "EXTRUDED_POLY" and p["extrude_plane"] == "XY" for p in data["parts"])

    r_flip = client.post("/v6/wardrobe/flip", json={"spec": data["spec"]})
    assert r_flip.status_code == 200
    assert r_flip.json()["spec"]["overrides"]["wardrobe_end_shelf_side"] == "RIGHT"

    r_compile = client.post("/v6/wardrobe/compile", json={"spec": r_flip.json()["spec"]})
    assert r_compile.status_code == 200
    assert r_compile.json()["audit_status"] != "BLOCK"


def test_wardrobe_a3_sheet_curved_polygon_sliding_and_wall_fillers(tmp_path) -> None:
    from agents.bom_mep_exporter import export_mep_2d_sheet

    # 1. Tủ áo có bo cong CUTOUT_MID + nẹp tường -> SVG A3 phải có <polygon cung cong thật & R120
    spec_c = build_wardrobe_quick_combo(
        total_width=2700.0,
        depth=600.0,
        height=2700.0,
        left_end_type="END_CURVED_SHELF",
        left_end_width=350.0,
        center_bays=3,
        glass_count=1,
        wardrobe_rounded_style="CUTOUT_MID",
        wardrobe_rounded_radius=120.0,
        left_wall_filler=40.0,
    )
    res_c = export_mep_2d_sheet(compile_universal(spec_c), spec_c, out_dir=tmp_path)
    svg_c = (tmp_path / f"MEP_2D_{spec_c.moc_cabinet_id}.svg").read_text(encoding="utf-8")
    assert "<polygon points=" in svg_c
    assert "R120" in svg_c
    assert "nẹp tường T/P=40/0mm" in svg_c

    # 2. Tủ áo cánh lùa SLIDING -> SVG A3 phải có ký hiệu lùa ↔ & nhãn hệ cánh lùa 650mm
    spec_s = solve_layout(
        cabinet_type="wardrobe",
        total_width=2400.0,
        depth=650.0,
        height=2700.0,
        wardrobe_door_type="SLIDING",
    )["PA1_BALANCED"]
    res_s = export_mep_2d_sheet(compile_universal(spec_s), spec_s, out_dir=tmp_path)
    svg_s = (tmp_path / f"MEP_2D_{spec_s.moc_cabinet_id}.svg").read_text(encoding="utf-8")
    assert "↔" in svg_s
    assert "Hệ cánh lùa" in svg_s
    assert res_c["svg_path"] and res_s["svg_path"]

