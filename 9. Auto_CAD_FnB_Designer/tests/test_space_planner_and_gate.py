"""Tests for space_planner.py, collision_gate.py, and reverse verification of exported DXFs."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from core.collision_gate import validate_layout
from core.dxf_exporter import export_layout_plan_dxf
from core.schemas import BrandStandards
from core.site_parser import create_site_template_dxf, parse_site_dxf
from core.space_planner import generate_layout_options

ROOT = Path(__file__).resolve().parent.parent
BRAND_DIR = ROOT / "brands" / "pho_ly_quoc_su"


def _load_real_or_default_standards() -> BrandStandards:
    p = BRAND_DIR / "brand_standards.json"
    if p.is_file():
        return BrandStandards.model_validate_json(p.read_text(encoding="utf-8"))
    return BrandStandards(brand_id="pho_ly_quoc_su", brand_name="Phở Lý Quốc Sư")


def test_generate_3_plans_medium_rect_split_and_combined(tmp_path: Path) -> None:
    tpl = tmp_path / "medium.dxf"
    create_site_template_dxf(tpl, width_mm=6000.0, depth_mm=14000.0)
    site = parse_site_dxf(tpl, floor_mode="GROUND_FULL", kitchen_counter_mode="AUTO")
    standards = _load_real_or_default_standards()

    plans = generate_layout_options(site, standards)
    assert len(plans) == 3

    # PA1 should be SPLIT (area=84m2 >= 45m2) and PA3 should flip to COMBINED
    assert plans[0].kitchen_counter_mode == "SPLIT_COUNTER_KITCHEN"
    assert plans[2].kitchen_counter_mode == "COMBINED_KITCHEN_COUNTER"

    master_blocks = BRAND_DIR / "blocks" / "master_blocks.dxf"
    for plan in plans:
        report = validate_layout(site, plan, min_aisle_mm=plan.min_aisle_mm)
        assert report.passed, f"{plan.plan_id} failed collision gate: {report}"
        assert plan.collision_free is True
        assert plan.total_seats >= 12

        # Reverse-verify exported DXF opens cleanly and keeps exact INSERT count
        out_dxf = tmp_path / f"{plan.plan_id}.dxf"
        export_layout_plan_dxf(
            site, plan, standards, out_dxf,
            master_blocks_dxf=master_blocks if master_blocks.is_file() else None,
        )
        reloaded = ezdxf.readfile(str(out_dxf))
        inserts = list(reloaded.modelspace().query("INSERT"))
        assert len(inserts) == len(plan.placed_blocks)


def test_narrow_tube_shop_and_upper_floor_mode(tmp_path: Path) -> None:
    standards = _load_real_or_default_standards()

    # 1. Narrow tube house (4.2m x 13m)
    tube_dxf = tmp_path / "tube.dxf"
    create_site_template_dxf(tube_dxf, width_mm=4200.0, depth_mm=13000.0)
    tube_site = parse_site_dxf(tube_dxf, floor_mode="GROUND_FULL", kitchen_counter_mode="COMBINED_KITCHEN_COUNTER")
    tube_plans = generate_layout_options(tube_site, standards)
    assert tube_plans[0].kitchen_counter_mode == "COMBINED_KITCHEN_COUNTER"
    for plan in tube_plans:
        report = validate_layout(tube_site, plan, min_aisle_mm=plan.min_aisle_mm)
        assert report.passed, f"Tube {plan.plan_id} failed: {report}"
        assert plan.total_seats >= 8

    # 2. Upper floor mode (UPPER_DINING_ONLY — no counter/kitchen placed)
    upper_site = parse_site_dxf(tube_dxf, floor_mode="UPPER_DINING_ONLY")
    upper_plans = generate_layout_options(upper_site, standards)
    for plan in upper_plans:
        assert plan.floor_mode == "UPPER_DINING_ONLY"
        roles = {b.role for b in plan.placed_blocks}
        assert "PHO_COUNTER" not in roles
        assert "BACK_KITCHEN" not in roles
        assert "COMBINED_KITCHEN_COUNTER" not in roles
        assert validate_layout(upper_site, plan, min_aisle_mm=plan.min_aisle_mm).passed
        assert plan.total_seats >= 12
