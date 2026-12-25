"""Kiểm thử Task 21: Tách tag 9. Phu kien, Inox Phu Kien, dán nẹp cạnh lộ & ABF Pre-Flight Validator."""

from __future__ import annotations

import copy
import subprocess

import pytest

import agents.skp_exporter as skp_exporter
from agents.cabinet_compiler import compile_cabinet
from agents.skp_exporter import (
    TEMPLATE_RB,
    build_abf_export_payload,
    export_skp_abf,
    validate_abf_payload,
)
from tests.test_task19_skp_abf_exporter import _build_showroom_spec


@pytest.mark.parametrize(
    "rounded_style,rounded_lower_mode",
    [
        ("SOLID_FULL", "HINGED_BEVELED"),
        ("CUTOUT_MID", "DRAWERS_3"),
    ],
)
def test_preflight_validator_passes_on_showroom_cabinets(
    rounded_style: str,
    rounded_lower_mode: str,
) -> None:
    """Test 1: Tủ showroom SOLID_FULL & CUTOUT_MID sạch 100% qua 3 cổng kiểm định."""
    spec = _build_showroom_spec(
        cabinet_id=f"CAB_SHOWROOM_{rounded_style}",
        rounded_style=rounded_style,
        rounded_lower_mode=rounded_lower_mode,
    )
    compiled = compile_cabinet(spec)
    payload = build_abf_export_payload(compiled, spec, back_thickness_mm=8.0)

    errors = validate_abf_payload(payload)
    assert errors == [], f"Pre-Flight Validator báo lỗi ngoài ý muốn: {errors}"

    parts = payload["parts"]
    accessories = [p for p in parts if p["role"] in ("DOOR_HANDLE", "HANGING_ROD")]
    assert len(accessories) >= 4
    assert all(p["layer_tag"] == "9. Phu kien" for p in accessories)
    assert not any(p["layer_tag"] == "Layer0" for p in accessories)

    rods = [p for p in parts if p["role"] == "HANGING_ROD"]
    assert len(rods) >= 2
    assert all(p["material_name"] == "Inox Phu Kien" for p in rods)
    assert not any(
        p["material_name"] in ("Mdf Thung 17mm", "Mdf Canh 17mm", "Mdf Hau 6mm")
        for p in rods
    )

    valid_t = (8.0, 17.0, 17.5, 18.0)
    bad_boxes = [
        p
        for p in parts
        if p["is_board"] is True
        and p["geom_type"] == "BOX"
        and not any(
            abs(min(p["size"]["w"], p["size"]["d"], p["size"]["h"]) - vt) <= 0.15
            for vt in valid_t
        )
    ]
    assert bad_boxes == [], f"Còn tấm BOX sai độ dày ván: {bad_boxes}"


def test_preflight_validator_catches_injected_errors_and_blocks_export(monkeypatch) -> None:
    """Test 2: Bơm lỗi cố tình -> validate_abf_payload trả đủ lỗi và export_skp_abf chặn sớm."""
    spec = _build_showroom_spec(cabinet_id="CAB_BAD_INJECT")
    compiled = compile_cabinet(spec)
    clean_payload = build_abf_export_payload(compiled, spec, back_thickness_mm=8.0)

    bad_payload = copy.deepcopy(clean_payload)
    # Lỗi 1 (Gate 1): khối TOP_FILLER dạng BOX dày 50mm với is_board=True
    bad_payload["parts"].append(
        {
            "id": "P_BAD_TOP_FILLER_50",
            "module_id": None,
            "role": "TOP_FILLER",
            "material_group": "MDF_CANH",
            "layer_tag": "phao",
            "material_name": "Mdf Canh 17mm",
            "is_board": True,
            "board_index": bad_payload["board_count"] + 1,
            "edge_band_profile": "ALL_4_EDGES",
            "geom_type": "BOX",
            "origin": {"x": 0.0, "y": 0.0, "z": 2650.0},
            "size": {"w": 1200.0, "d": 580.0, "h": 50.0},
            "rotation_z": 0.0,
            "extrude_plane": None,
            "outer_2d": None,
            "holes_2d": [],
            "thickness": None,
        }
    )
    bad_payload["board_count"] += 1

    # Lỗi 2 (Gate 2): DOOR_HANDLE lọt về Layer0
    handle_part = next(p for p in bad_payload["parts"] if p["role"] == "DOOR_HANDLE")
    handle_part["layer_tag"] = "Layer0"

    # Lỗi 3 (Gate 2): HANGING_ROD mang vật liệu gỗ Mdf Thung 17mm
    rod_part = next(p for p in bad_payload["parts"] if p["role"] == "HANGING_ROD")
    rod_part["material_name"] = "Mdf Thung 17mm"

    errors = validate_abf_payload(bad_payload)
    assert len(errors) >= 3
    joined = "\n".join(errors)
    assert "P_BAD_TOP_FILLER_50" in joined
    assert "9. Phu kien" in joined
    assert "Mdf Thung 17mm" in joined

    # Đảm bảo export_skp_abf raise ValueError TRƯỚC khi khởi chạy SketchUp
    popen_called = {"flag": False}

    def _forbid_popen(*args, **kwargs):
        popen_called["flag"] = True
        raise AssertionError("Không được gọi SketchUp khi Pre-Flight Validator đã chặn!")

    monkeypatch.setattr(skp_exporter, "build_abf_export_payload", lambda *a, **kw: bad_payload)
    monkeypatch.setattr(subprocess, "Popen", _forbid_popen)

    with pytest.raises(ValueError, match="Pre-Flight Validator"):
        export_skp_abf(compiled=compiled, spec=spec)

    assert popen_called["flag"] is False


def test_ruby_script_and_front_and_side_edge_banding() -> None:
    """Test 3: Kiểm tra Ruby contract mới và profile FRONT_AND_SIDE_EDGES trên kệ bo cong."""
    rb_source = TEMPLATE_RB.read_text(encoding="utf-8")
    assert '"9. Phu kien"' in rb_source
    assert '"Inox Phu Kien"' in rb_source
    assert '"FRONT_AND_SIDE_EDGES"' in rb_source
    assert "f.normal.y > 0.9 || f.normal.x.abs > 0.9" in rb_source

    spec = _build_showroom_spec(
        cabinet_id="CAB_EDGE_BAND_ROUNDED",
        rounded_style="CUTOUT_MID",
        rounded_lower_mode="DRAWERS_3",
    )
    compiled = compile_cabinet(spec)
    payload = build_abf_export_payload(compiled, spec, back_thickness_mm=8.0)

    rounded_mod_ids = {m.id for m in spec.modules if str(m.role).upper() == "ROUNDED_END_SHELF"}
    assert rounded_mod_ids, "Cấu hình showroom phải có ít nhất 1 khoang ROUNDED_END_SHELF"

    rounded_shelves = [
        p
        for p in payload["parts"]
        if p["module_id"] in rounded_mod_ids
        and p["role"] in ("SHELF", "BOTTOM_PANEL", "TOP_PANEL")
        and p["is_board"] is True
    ]
    assert len(rounded_shelves) >= 2
    for shelf in rounded_shelves:
        assert shelf["edge_band_profile"] == "FRONT_AND_SIDE_EDGES", (
            f"Đợt {shelf['id']} thuộc ROUNDED_END_SHELF phải dán FRONT_AND_SIDE_EDGES, "
            f"thực tế: {shelf['edge_band_profile']}"
        )
