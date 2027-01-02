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
        non_door_inserts = [i for i in inserts if i.dxf.layer != "AP_CUA"]
        door_inserts = [i for i in inserts if i.dxf.layer == "AP_CUA"]
        assert len(non_door_inserts) == len(plan.placed_blocks)
        if master_blocks.is_file():
            assert len(door_inserts) >= 1, "Expected real LQS sliding door / glass partition INSERTs on AP_CUA"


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


def test_three_dishwash_modes_priority_dxf_and_boq(tmp_path: Path) -> None:
    """Verify AUTO priority (POSEIDON >=50m2 vs FLOOR_WASH <50m2) and all 3 explicit dishwash modes + BOQ/MEP."""
    from core.brand_manager import load_brand_standards
    from core.dxf_exporter import export_layout_plan_dxf
    from core.site_parser import parse_site_json
    from core.space_planner import generate_layout_options
    from core.tech_drawing_generator import generate_technical_drawings
    import openpyxl

    std, master, ref_dir = load_brand_standards(Path("brands"), "pho_ly_quoc_su")

    # 1. AUTO on >=50m2 shop -> prioritizes POSEIDON_FAST
    big_site = parse_site_json({"site_id": "big_5x135", "width_mm": 5000, "depth_mm": 13500})
    big_plans = generate_layout_options(big_site, std)
    assert big_plans[0].dishwash_type == "POSEIDON_FAST"
    assert big_plans[0].collision_free is True

    # 2. AUTO on <50m2 shop -> prioritizes FLOOR_WASH
    small_site = parse_site_json({"site_id": "small_4x11", "width_mm": 4000, "depth_mm": 11000})
    small_plans = generate_layout_options(small_site, std)
    assert small_plans[0].dishwash_type == "FLOOR_WASH"
    assert small_plans[0].collision_free is True

    # 3. Verify all 3 explicit modes produce collision-free DXF + accurate BOQ rows
    expected_boq_keywords = {
        "POSEIDON_FAST": "POSEIDON",
        "FLOOR_WASH": "Rửa bệt",
        "ULTRASONIC_1M8_DRYER": "Tủ sấy bát Newsun 1m2",
    }
    for mode, kw in expected_boq_keywords.items():
        site = parse_site_json({"site_id": f"test_{mode}", "width_mm": 6000, "depth_mm": 13000})
        site = site.model_copy(update={"dishwash_type": mode})
        plans = generate_layout_options(site, std)
        assert plans[0].dishwash_type == mode
        assert plans[0].collision_free is True

        dxf_out = tmp_path / f"layout_{mode}.dxf"
        export_layout_plan_dxf(site, plans[0], std, dxf_out, master if master.is_file() else None)
        res, _ = generate_technical_drawings(
            approved_layout_dxf=dxf_out,
            standards=std,
            output_dir=tmp_path / f"deploy_{mode}",
            project_name=f"test_{mode}",
            master_blocks_dxf=master if master.is_file() else None,
            reference_brand_dir=ref_dir,
        )
        wb = openpyxl.load_workbook(res.boq_xlsx_path)
        ws = wb.active
        all_text = " ".join(str(cell.value or "") for row in ws.iter_rows() for cell in row)
        assert kw in all_text, f"Expected {kw!r} in BOQ for mode={mode}"
        assert "Kệ úp bát inox" in all_text


def test_counter_facing_side_aisle_and_front_with_logo_wall_and_boq(tmp_path: Path) -> None:
    """Verify Image 3 (FACING_SIDE_AISLE + LOGO_WALL) & Image 2 (FACING_FRONT) + BOQ sync."""
    from core.brand_manager import load_brand_standards
    from core.dxf_exporter import export_layout_plan_dxf
    from core.site_parser import parse_site_json
    from core.space_planner import generate_layout_options
    from core.tech_drawing_generator import generate_technical_drawings
    import openpyxl

    std, master, ref_dir = load_brand_standards(Path("brands"), "pho_ly_quoc_su")

    # 1. Front combined kitchen + AUTO facing -> FACING_SIDE_AISLE + LOGO_WALL on opposite wall (Image 3)
    site_front = parse_site_json(
        {"site_id": "side_aisle_test", "width_mm": 5000, "depth_mm": 13500},
        kitchen_counter_mode="COMBINED_KITCHEN_COUNTER",
    ).model_copy(update={"combined_zone_position": "FRONT", "counter_facing": "AUTO"})
    pl_side = generate_layout_options(site_front, std)[0]
    assert pl_side.counter_facing_used == "FACING_SIDE_AISLE"
    assert pl_side.collision_free is True
    assert any(b.role == "LOGO_WALL" for b in pl_side.placed_blocks)

    dxf_side = tmp_path / "side_aisle.dxf"
    export_layout_plan_dxf(site_front, pl_side, std, dxf_side, master if master.is_file() else None)
    res_side, _ = generate_technical_drawings(
        approved_layout_dxf=dxf_side,
        standards=std,
        output_dir=tmp_path / "deploy_side",
        project_name="side_aisle_test",
        master_blocks_dxf=master if master.is_file() else None,
        reference_brand_dir=ref_dir,
    )
    wb = openpyxl.load_workbook(res_side.boq_xlsx_path)
    all_text = " ".join(str(cell.value or "") for row in wb.active.iter_rows() for cell in row)
    assert "Vách Logo thương hiệu" in all_text
    assert "Hệ khung thép hộp 50x50 vách quây Quầy bếp" in all_text
    assert "Kính cường lực vách quây Quầy bếp" in all_text
    assert "Biển Menu tranh ảnh" in all_text
    assert any(seg.kind == "MAIN_FACE" for seg in pl_side.kitchen_enclosure)
    assert any(seg.kind == "SIDE_FACE" and seg.has_door for seg in pl_side.kitchen_enclosure)

    # 2. Rear combined kitchen + AUTO facing -> FACING_FRONT (Image 2)
    site_rear = parse_site_json(
        {"site_id": "rear_front_test", "width_mm": 5000, "depth_mm": 13500},
        kitchen_counter_mode="COMBINED_KITCHEN_COUNTER",
    ).model_copy(update={"combined_zone_position": "REAR", "counter_facing": "AUTO"})
    pl_front = generate_layout_options(site_rear, std)[0]
    assert pl_front.counter_facing_used == "FACING_FRONT"
    assert pl_front.collision_free is True
