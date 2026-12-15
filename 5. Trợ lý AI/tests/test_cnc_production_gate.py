"""Tests for Production-Grade CNC Tolerance Stack-up Auditor & 4 Mandatory Gates."""
from __future__ import annotations

from agents.cnc_auditor import (
    CabinetStackupInput,
    audit_cabinet_stackup,
    audit_production_document,
)
from agents.debate_engine import ReportSection


def test_cnc_stackup_passes_valid_wardrobe_and_computes_cut_size():
    res = audit_cabinet_stackup(
        CabinetStackupInput(
            overall_width_mm=960.0,
            overall_depth_mm=600.0,
            overall_height_mm=2600.0,
            board_thickness_mm=17.0,
            door_thickness_mm=18.0,
            back_thickness_mm=9.0,
            back_recess_mm=10.0,
            door_count=2,
            door_gap_mm=3.0,
            edge_band_mm=1.0,
            category="wardrobe",
        )
    )
    assert res["ok"] is True
    assert res["computed"]["internal_width_mm"] == 926.0
    assert res["computed"]["internal_depth_mm"] == 563.0
    assert res["computed"]["door_finished_width_mm"] == 475.5
    assert res["computed"]["door_cnc_cut_width_mm"] == 473.5


def test_cnc_stackup_catches_tolerance_error_and_shallow_wardrobe():
    # Bad door width (500*2 + 9 = 1009 != 960) & too shallow wardrobe (500 - 18 - 9 - 10 = 463 < 520)
    res = audit_cabinet_stackup(
        CabinetStackupInput(
            overall_width_mm=960.0,
            overall_depth_mm=500.0,
            overall_height_mm=2600.0,
            door_count=2,
            door_width_mm=500.0,
            category="wardrobe",
        )
    )
    assert res["ok"] is False
    assert len(res["errors"]) >= 2


def test_production_document_gate_blocks_missing_provenance_and_cnc_params():
    bad_sections = [
        ReportSection(heading="Giới thiệu chung", body="Đây là bản mô tả chung chung về nội thất không có kích thước hay thông số nào."),
        ReportSection(heading="Quy trình vẽ", body="Vẽ theo kinh nghiệm thực tế rồi gửi xưởng sản xuất theo yêu cầu khách hàng."),
    ]
    errors = audit_production_document("Quy chuẩn tủ bếp", "Tóm tắt", bad_sections, open_decisions=[])
    assert len(errors) >= 4  # <3 sections, no mm, no provenance tag, no CNC params, no open_decisions
