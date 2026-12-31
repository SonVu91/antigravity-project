"""Tests for Module 5: core/reference_auditor.py (Benchmark Scorecard & Continuous Learning)."""

from __future__ import annotations

from pathlib import Path

from core.dxf_exporter import export_layout_plan_dxf
from core.reference_auditor import (
    audit_layout_against_references,
    load_reference_summaries,
    promote_project_to_reference,
)
from core.schemas import BrandStandards
from core.site_parser import create_site_template_dxf, parse_site_dxf
from core.space_planner import generate_layout_options

ROOT = Path(__file__).resolve().parent.parent
BRAND_DIR = ROOT / "brands" / "pho_ly_quoc_su"


def test_audit_layout_against_real_23_references(tmp_path: Path) -> None:
    if not (BRAND_DIR / "brand_standards.json").is_file():
        return

    standards = BrandStandards.model_validate_json(
        (BRAND_DIR / "brand_standards.json").read_text(encoding="utf-8")
    )
    tpl = tmp_path / "shop.dxf"
    create_site_template_dxf(tpl, width_mm=6000.0, depth_mm=13000.0)
    site = parse_site_dxf(tpl, floor_mode="GROUND_FULL", kitchen_counter_mode="AUTO")
    plans = generate_layout_options(site, standards)

    card = audit_layout_against_references(site, plans[0], BRAND_DIR)
    assert card.stage == "PHASE_2_LAYOUT"
    assert 0 <= card.score <= 100
    assert len(card.nearest_references) == 3
    assert card.overall_flag in ("GREEN", "YELLOW")
    assert all(c.flag != "RED" for c in card.checks)


def test_promote_project_to_reference_continuous_learning(tmp_path: Path) -> None:
    mock_brand = tmp_path / "brand_mock"
    tpl = tmp_path / "site.dxf"
    create_site_template_dxf(tpl, width_mm=5500.0, depth_mm=12000.0)
    site = parse_site_dxf(tpl)
    standards = BrandStandards(brand_id="brand_mock", brand_name="Mock")
    plan = generate_layout_options(site, standards)[0]

    final_dxf = tmp_path / "quan_moi_chot.dxf"
    export_layout_plan_dxf(site, plan, standards, final_dxf)

    before = load_reference_summaries(mock_brand)
    assert len(before) == 0

    archived = promote_project_to_reference(final_dxf, mock_brand, project_name="quan_moi_01")
    assert archived.is_file()
    after = load_reference_summaries(mock_brand)
    assert len(after) == 1
    assert after[0].project_file == "ref_quan_moi_01.dxf"
