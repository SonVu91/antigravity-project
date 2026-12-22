"""Kiểm thử Tháp kế thừa 4 tầng, Bộ biên dịch Tủ áo (`wardrobe`) & Kiểm toán 3 cấp (Task 01)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from agents.cabinet_compiler import compile_cabinet
from agents.config_loader import (
    load_boss_style_rules,
    load_factory_profile,
    load_standards,
    resolve_cabinet_params,
    resolve_module_params,
)
from agents.schemas import CabinetSpec, CompiledCabinet

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _make_wardrobe_spec(
    *,
    length: float = 1600.0,
    base_depth: float = 600.0,
    ceiling_height: float = 2700.0,
    door_type: str = "HINGED",
    modules: list[Dict[str, Any]] | None = None,
    overrides: Dict[str, Any] | None = None,
    confirmed_warnings: list[str] | None = None,
    factory_profile: str = "xuong_mac_dinh",
) -> CabinetSpec:
    if modules is None:
        modules = [
            {
                "id": "M1",
                "segment_id": "SEG_A",
                "tier": "FULL",
                "role": "HANGING_LONG",
                "width": 800.0,
                "door_count": 2,
                "door_material": "WOOD",
                "inner_drawers": 0,
            },
            {
                "id": "M2",
                "segment_id": "SEG_A",
                "tier": "FULL",
                "role": "SHELVES",
                "width": 800.0,
                "door_count": 2,
                "door_material": "WOOD",
                "inner_drawers": 2,
            },
        ]
    ov: Dict[str, Any] = {
        "door_type": door_type,
        "total_height": 2700.0,
        "upper_cabinet_height": 500.0,
        "plinth_height": 80.0,
        "top_filler": 50.0,
    }
    if overrides:
        ov.update(overrides)

    return CabinetSpec.model_validate(
        {
            "schema_version": "5.5.1",
            "moc_cabinet_id": "TA02_TEST_20261222",
            "cabinet_type": "wardrobe",
            "room_name": "PN_TEST",
            "factory_profile": factory_profile,
            "ceiling_height": ceiling_height,
            "placement": {
                "shape": "I_SHAPE",
                "base_z": 0.0,
                "world_transform": {"x": 0.0, "y": 0.0, "z": 0.0, "rotation_z": 0.0},
                "wall_polyline": [[0.0, 0.0], [length, 0.0]],
                "flip_wall_side": False,
                "segments": [
                    {
                        "id": "SEG_A",
                        "length": length,
                        "base_depth": base_depth,
                        "upper_depth": base_depth,
                    }
                ],
            },
            "overrides": ov,
            "modules": modules,
            "confirmed_warnings": confirmed_warnings or [],
        }
    )


# ---------------------------------------------------------------------------
# 1. Tháp kế thừa 4 tầng (+ module_overrides)
# ---------------------------------------------------------------------------

def test_four_tier_inheritance_and_module_overrides(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    profiles_dir = cfg_dir / "factory_profiles"
    profiles_dir.mkdir(parents=True)

    # Tầng 1: Standard
    (cfg_dir / "furniture_standards.json").write_text(
        json.dumps(
            {
                "global": {"board_thickness": 17.0, "top_filler": 50.0, "exposed_panel_mode": "REPLACE_SIDE"},
                "wardrobe": {
                    "total_height": 2600.0,
                    "upper_cabinet_height": 400.0,
                    "plinth_height": 80.0,
                    "hinged_depth_deduction": 38.0,
                },
            }
        ),
        encoding="utf-8",
    )

    # Tầng 2: Factory
    (cfg_dir / "factory_profiles" / "xuong_test.json").write_text(
        json.dumps(
            {
                "profile_id": "xuong_test",
                "display_name": "Xưởng Test",
                "board_thickness": 18.0,
                "default_top_filler": 60.0,
                "exposed_panel_mode": "ADD_CLAD_PANEL",
            }
        ),
        encoding="utf-8",
    )

    # Tầng 3: Boss
    (cfg_dir / "boss_style_rules.json").write_text(
        json.dumps(
            {
                "global": {"top_filler": 70.0},
                "wardrobe": {"total_height": 2650.0, "upper_cabinet_height": None},
            }
        ),
        encoding="utf-8",
    )

    # Kiểm tra các loader đọc đúng
    assert load_standards(base_dir=tmp_path)["wardrobe"]["plinth_height"] == 80.0
    assert load_factory_profile("xuong_test", base_dir=tmp_path).board_thickness == 18.0
    assert load_boss_style_rules(base_dir=tmp_path)["global"]["top_filler"] == 70.0

    # Tầng 4: CabinetOverrides chỉ ghi đè total_height (không đụng top_filler / exposed_panel_mode)
    spec = CabinetSpec.model_validate(
        {
            "moc_cabinet_id": "TA09_TIER_TEST",
            "cabinet_type": "wardrobe",
            "room_name": "PN",
            "factory_profile": "xuong_test",
            "ceiling_height": 2700.0,
            "placement": {
                "shape": "I_SHAPE",
                "wall_polyline": [[0.0, 0.0], [800.0, 0.0]],
                "segments": [{"id": "SEG_A", "length": 800.0, "base_depth": 600.0, "upper_depth": 600.0}],
            },
            "overrides": {"total_height": 2700.0},
            "modules": [
                {
                    "id": "M1",
                    "segment_id": "SEG_A",
                    "tier": "FULL",
                    "role": "HANGING_LONG",
                    "width": 800.0,
                    "door_count": 2,
                    "module_overrides": {"board_thickness": 25.0, "top_filler": None},
                }
            ],
        }
    )

    resolved = resolve_cabinet_params(spec, base_dir=tmp_path)
    assert resolved["plinth_height"] == 80.0            # Tầng 1 (Standard)
    assert resolved["upper_cabinet_height"] == 400.0    # Tầng 1 (Boss=None bị bỏ qua)
    assert resolved["board_thickness"] == 18.0          # Tầng 2 (Factory > Standard)
    assert resolved["exposed_panel_mode"] == "ADD_CLAD_PANEL"  # Tầng 2 (không bị default Overrides đè)
    assert resolved["top_filler"] == 70.0               # Tầng 3 (Boss > Factory)
    assert resolved["total_height"] == 2700.0           # Tầng 4 (Overrides > Boss)
    assert resolved["door_type"] == "HINGED"

    mod_params = resolve_module_params(resolved, spec.modules[0])
    assert mod_params["board_thickness"] == 25.0        # module_overrides > tất cả
    assert mod_params["top_filler"] == 70.0             # None trong module_overrides bị bỏ qua


# ---------------------------------------------------------------------------
# 2. Golden fixture golden_ir_wardrobe.json
# ---------------------------------------------------------------------------

def test_compile_golden_wardrobe_fixture() -> None:
    raw = json.loads((FIXTURES_DIR / "golden_ir_wardrobe.json").read_text(encoding="utf-8"))
    spec = CabinetSpec.model_validate(raw["spec"])

    compiled = compile_cabinet(spec)
    assert isinstance(compiled, CompiledCabinet)
    assert compiled.audit_report.status == "OK"
    assert compiled.pending_confirmations == []

    # Tổng chiều rộng (left filler + 3 modules + right filler) khớp 2400.0mm
    seg_parts = [
        p for p in compiled.parts
        if p.role in ("WALL_FILLER_LEFT", "WALL_FILLER_RIGHT", "AUTO_FILLER", "HANGING_LONG", "HANGING_SHORT", "SHELVES")
    ]
    assert abs(sum(p.size.w for p in seg_parts) - 2400.0) <= 0.5

    assert compiled.summary_2d.plan_2d["d_inner"] == pytest.approx(562.0)
    assert len(compiled.mep_points) == 1
    assert compiled.mep_points[0].ref_z == "FLOOR"

    elev = compiled.summary_2d.elevations[0]
    assert elev["segment_id"] == "SEG_A"
    assert len(elev["modules"]) == 3
    for mod_sum in elev["modules"]:
        assert "w_inner" in mod_sum
        assert mod_sum["anti_warp_required"] is True  # lower_h = 2070.0 > 2000.0


# ---------------------------------------------------------------------------
# 3. Audit mức WARN
# ---------------------------------------------------------------------------

def test_audit_warn_hinged_depth_tight() -> None:
    spec = _make_wardrobe_spec(base_depth=530.0, door_type="HINGED")  # D_inner = 492.0
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "WARN"
    codes = [item.code for item in compiled.audit_report.items]
    assert "WARDROBE_D_INNER_TIGHT:SEG_A" in codes


# ---------------------------------------------------------------------------
# 4. Audit mức CONFIRM_REQUIRED & confirmed_warnings
# ---------------------------------------------------------------------------

def test_audit_confirm_required_door_width_and_confirmed_warnings() -> None:
    modules = [
        {
            "id": "M1",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "HANGING_LONG",
            "width": 620.0,
            "door_count": 1,
        }
    ]
    spec = _make_wardrobe_spec(length=620.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "CONFIRM_REQUIRED"
    assert "DOOR_WIDTH_OVER_600:M1" in compiled.pending_confirmations

    spec_confirmed = _make_wardrobe_spec(
        length=620.0,
        modules=modules,
        confirmed_warnings=["DOOR_WIDTH_OVER_600:M1"],
    )
    compiled_confirmed = compile_cabinet(spec_confirmed)
    assert compiled_confirmed.audit_report.status == "CONFIRM_REQUIRED"
    assert "DOOR_WIDTH_OVER_600:M1" not in compiled_confirmed.pending_confirmations


def test_audit_confirm_required_sliding_depth_low() -> None:
    spec = _make_wardrobe_spec(base_depth=620.0, door_type="SLIDING")
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "CONFIRM_REQUIRED"
    codes = [item.code for item in compiled.audit_report.items]
    assert "SLIDING_DEPTH_LOW:SEG_A" in codes


# ---------------------------------------------------------------------------
# 5. Audit mức BLOCK & độ ưu tiên BLOCK > CONFIRM_REQUIRED > WARN > OK
# ---------------------------------------------------------------------------

def test_audit_block_door_width_over_650() -> None:
    modules = [
        {
            "id": "M1",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "HANGING_LONG",
            "width": 680.0,
            "door_count": 1,
        }
    ]
    spec = _make_wardrobe_spec(length=680.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "BLOCK"
    assert any(i.code == "DOOR_WIDTH_OVER_650:M1" and i.level == "BLOCK" for i in compiled.audit_report.items)


def test_audit_block_length_mismatch_overflow() -> None:
    modules = [
        {
            "id": "M1",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "HANGING_LONG",
            "width": 900.0,
            "door_count": 2,
        },
        {
            "id": "M2",
            "segment_id": "SEG_A",
            "tier": "FULL",
            "role": "SHELVES",
            "width": 800.0,
            "door_count": 2,
        },
    ]
    spec = _make_wardrobe_spec(length=1600.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "BLOCK"
    assert any(i.code == "LENGTH_MISMATCH:SEG_A" and i.level == "BLOCK" for i in compiled.audit_report.items)


def test_audit_block_ceiling_overflow() -> None:
    spec = _make_wardrobe_spec(ceiling_height=2600.0, overrides={"total_height": 2700.0})
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "BLOCK"
    assert any(i.code == "CEILING_OVERFLOW:CABINET" and i.level == "BLOCK" for i in compiled.audit_report.items)


def test_audit_priority_block_over_confirm_over_warn() -> None:
    modules = [
        # CONFIRM_REQUIRED: cánh mở 620mm
        {"id": "M1", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_LONG", "width": 620.0, "door_count": 1},
        # BLOCK: cánh mở 680mm
        {"id": "M2", "segment_id": "SEG_A", "tier": "FULL", "role": "SHELVES", "width": 680.0, "door_count": 1},
    ]
    # WARN: D_inner = 530 - 38 = 492mm
    spec = _make_wardrobe_spec(length=1300.0, base_depth=530.0, modules=modules)
    compiled = compile_cabinet(spec)
    assert compiled.audit_report.status == "BLOCK"
    levels = {item.level for item in compiled.audit_report.items}
    assert {"WARN", "CONFIRM_REQUIRED", "BLOCK"}.issubset(levels)


# ---------------------------------------------------------------------------
# 6. AUTO_FILLER & exposed_panel_mode
# ---------------------------------------------------------------------------

def test_auto_filler_inserted_when_short() -> None:
    modules = [
        {"id": "M1", "segment_id": "SEG_A", "tier": "FULL", "role": "HANGING_LONG", "width": 800.0, "door_count": 2},
        {"id": "M2", "segment_id": "SEG_A", "tier": "FULL", "role": "SHELVES", "width": 750.0, "door_count": 2},
    ]
    spec = _make_wardrobe_spec(length=1600.0, modules=modules)
    compiled = compile_cabinet(spec)
    auto_fillers = [p for p in compiled.parts if p.id == "P_AUTO_FILLER"]
    assert len(auto_fillers) == 1
    assert auto_fillers[0].size.w == pytest.approx(50.0)
    assert compiled.audit_report.status == "OK"


def test_exposed_panel_add_clad_panel() -> None:
    spec = _make_wardrobe_spec(
        overrides={"left_exposed": True, "exposed_panel_mode": "ADD_CLAD_PANEL"}
    )
    compiled = compile_cabinet(spec)
    clad_parts = [p for p in compiled.parts if p.id == "P_LEFT_CLAD"]
    assert len(clad_parts) == 1
    assert clad_parts[0].size.w == pytest.approx(17.0)
    assert clad_parts[0].origin.x == pytest.approx(0.0)
