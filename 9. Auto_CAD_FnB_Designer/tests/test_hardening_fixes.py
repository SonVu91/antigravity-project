"""Regression tests for collision_gate aisle enforcement, L-shaped sites, full MEP/BOQ, and API path safety."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from core.brand_manager import load_brand_standards
from core.collision_gate import validate_layout
from core.dxf_exporter import export_layout_plan_dxf
from core.schemas import LayoutPlan, PlacedBlock
from core.site_parser import parse_site_json
from core.space_planner import generate_layout_options
from core.tech_drawing_generator import generate_technical_drawings
from main import app

ROOT = Path(__file__).resolve().parent.parent
BRANDS_ROOT = ROOT / "brands"


def test_collision_gate_rejects_narrow_pinched_aisle() -> None:
    """A 400mm bottleneck across the shop must fail min_aisle_mm=1200mm."""
    site = parse_site_json({"site_id": "pinch", "width_mm": 5000, "depth_mm": 10000})
    # Two wide blocks leaving only a 400mm gap in the middle at y=3000
    b_left = PlacedBlock(role="PHO_COUNTER", block_name="PHO_COUNTER", x=1150, y=3000, w_mm=2200, d_mm=1200)
    b_right = PlacedBlock(role="CASHIER", block_name="CASHIER", x=3850, y=3000, w_mm=2200, d_mm=1200)
    plan = LayoutPlan(
        plan_id="PINCH_TEST",
        label="Pinched",
        kitchen_counter_mode="SPLIT_COUNTER_KITCHEN",
        placed_blocks=[b_left, b_right],
        total_seats=0,
        min_aisle_mm=1200.0,
    )
    report = validate_layout(site, plan, min_aisle_mm=1200.0)
    assert report.aisle_connected is False
    assert report.passed is False


def test_irregular_l_shape_site_and_full_mep_boq(tmp_path: Path) -> None:
    """L-shaped site places WC/dining cleanly; SPLIT ground floor deploys full 3P-32A/40A/60A & dishwash BOQ."""
    if not (BRANDS_ROOT / "pho_ly_quoc_su" / "brand_standards.json").is_file():
        return
    standards, master_blocks, ref_dir = load_brand_standards(BRANDS_ROOT, "pho_ly_quoc_su")

    # 1. L-shaped site
    l_site = parse_site_json(
        {
            "site_id": "l_shape_01",
            "boundary_polygon": [(0, 0), (7000, 0), (7000, 5500), (4000, 5500), (4000, 12500), (0, 12500)],
        },
        floor_mode="GROUND_FULL",
        kitchen_counter_mode="SPLIT_COUNTER_KITCHEN",
    )
    assert l_site.site_archetype == "IRREGULAR_L"
    l_plans = generate_layout_options(l_site, standards)
    assert l_plans[0].collision_free is True
    assert l_plans[0].total_seats > 0
    assert any(b.role == "WC_ZONE" for b in l_plans[0].placed_blocks)

    # 2. Standard 6x13.5m SPLIT with DISHWASH_ZONE (M18), DRINK_FRIDGE, THAN_TAI -> Phase 3 MEP + BOQ
    site = parse_site_json(
        {"site_id": "split_full", "width_mm": 6000, "depth_mm": 13500},
        floor_mode="GROUND_FULL",
        kitchen_counter_mode="SPLIT_COUNTER_KITCHEN",
    ).model_copy(
        update={
            "include_than_tai": True,
            "include_drink_fridge": True,
            "dishwash_type": "DISHWASHER_1M8",
        }
    )
    plan = generate_layout_options(site, standards)[0]
    assert plan.collision_free is True
    roles = {b.role for b in plan.placed_blocks}
    assert {"SERVE_COUNTER", "GAS_STOVE", "BONE_POT", "DISHWASHER_ULTRA18", "DRINK_FRIDGE", "THAN_TAI"} <= roles

    approved_dxf = tmp_path / "split_approved.dxf"
    export_layout_plan_dxf(site, plan, standards, approved_dxf, master_blocks_dxf=master_blocks)

    result, scorecard = generate_technical_drawings(
        approved_layout_dxf=approved_dxf,
        standards=standards,
        output_dir=tmp_path / "out",
        project_name="test_split_full",
        master_blocks_dxf=master_blocks,
        reference_brand_dir=ref_dir,
    )
    assert scorecard.score >= 85
    wb = load_workbook(result.boq_xlsx_path)
    ws = wb["THONG_KE_KHOI_LUONG"]
    boq = {str(r[2]): r[5] for r in ws.iter_rows(min_row=5, values_only=True) if r[2]}
    assert boq.get("Tủ điện tổng khu Bếp", 0) == 1
    assert boq.get("Điểm nguồn 3 pha Nồi Chan / Nồi Chần", 0) == 2
    assert boq.get("Điểm nguồn 3 pha Nồi Xương", 0) == 1
    assert boq.get("Máy rửa bát siêu âm 2 bồn 1m8 + Tủ sấy bát Newsun 1m2", 0) == 1
    assert boq.get("Kệ úp bát inox (gần khu rửa bát)", 0) == 1
    assert boq.get("Tủ Mát Bán Nước (khu khách)", 0) == 1
    assert boq.get("Bàn Thần Tài góc cửa", 0) == 1


def test_api_blocks_invalid_session_id_traversal() -> None:
    client = TestClient(app)
    res = client.get("/api/download/..%2F../AGENTS.md")
    assert res.status_code in (400, 404)
    res2 = client.post("/api/open-autocad", data={"session_id": "../..", "filename": "AGENTS.md"})
    assert res2.status_code == 400


def test_api_deploy_blocks_invalid_session_id_traversal() -> None:
    from main import SESSIONS_ROOT

    client = TestClient(app)
    evil_dir = (SESSIONS_ROOT.parent / "evil").resolve()
    existed_before = evil_dir.exists()
    res = client.post(
        "/api/deploy",
        data={
            "brand_id": "pho_ly_quoc_su",
            "project_name": "evil_test",
            "session_id": "../evil",
        },
        files={"approved_file": ("layout_chot.dxf", b"0\nEOF\n", "application/octet-stream")},
    )
    assert res.status_code == 400
    assert res.json().get("detail") == "Invalid session_id"
    if not existed_before:
        assert not evil_dir.exists()
