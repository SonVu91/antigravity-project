"""Unit tests cho bộ trích xuất quy cách sản xuất tủ bếp từ SketchUp ABF dump."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agents.kitchen_spec_extractor import (
    StoneConvention,
    aggregate_kitchen_specs,
    analyze_kitchen_dump,
    render_kitchen_spec_markdown,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "library" / "production_samples"
STANDARDS_JSON = PROJECT_ROOT / "config" / "furniture_standards.json"


def test_stone_convention_math():
    stone = StoneConvention(
        stone_thickness_mm=20.0,
        stone_apron_height_mm=40.0,
        door_drop_below_apron_mm=30.0,
    )
    assert stone.apron_overlap_carcass_mm == 20.0
    assert stone.expected_door_drop_below_carcass_mm == 50.0
    assert stone.expected_door_drop_below_stone_top_mm == 70.0


@pytest.mark.skipif(
    not (SAMPLES_DIR / "Bep aNhat sx_abf_dump.json").exists(),
    reason="Missing real ABF dump for Bep aNhat sx.skp",
)
def test_analyze_bep_anhat_real_dump():
    dump = json.loads((SAMPLES_DIR / "Bep aNhat sx_abf_dump.json").read_text(encoding="utf-8"))
    rep = analyze_kitchen_dump(dump, source_name="Bep aNhat sx.skp")
    ed = rep["elevations_and_dimensions"]
    cc = rep["carcass_and_compartments"]
    dd = rep["doors_drawers_and_gaps"]
    cf = rep["corners_fillers_and_appliances"]

    assert ed["base_carcass_height_mm"] == 840.0
    assert ed["finished_counter_height_mm"] == 860.0
    assert ed["apron_bottom_height_mm"] == 820.0
    assert ed["measured_base_door_top_mm"] == 789.0
    assert ed["actual_drop_below_apron_mm"] == 31.0
    assert ed["backsplash_height_mm"] == 600.0
    assert ed["upper_t1_height_mm"] == 780.0
    assert ed["upper_t1_depth_mm"] == 350.0
    assert cc["base_carcass_style"] == "SINGLE_DIVIDER_CONTINUOUS"
    assert cc["back_panel_construction"] == "GROOVED_ABF_SOI"
    assert dd["overall_door_gap_3d_mode_mm"] == 4.5
    assert cf["layout_shape"] == "L_OR_U_SHAPE"
    assert cf["filler_width_mode_mm"] == 60.0


@pytest.mark.skipif(
    not (
        (SAMPLES_DIR / "Bep aNhat sx_abf_dump.json").exists()
        and (SAMPLES_DIR / "SX Bep aNguyen_abf_dump.json").exists()
        and (SAMPLES_DIR / "Khach bep aTruong sx_abf_dump.json").exists()
    ),
    reason="Missing real kitchen ABF dumps",
)
def test_aggregate_three_kitchens_and_render_markdown():
    files = [
        "Bep aNhat sx_abf_dump.json",
        "Khach bep aTruong sx_abf_dump.json",
        "SX Bep aNguyen_abf_dump.json",
    ]
    per_file = [
        analyze_kitchen_dump(
            json.loads((SAMPLES_DIR / fn).read_text(encoding="utf-8")),
            source_name=fn.replace("_abf_dump.json", ".skp"),
        )
        for fn in files
    ]
    gd1 = json.loads(STANDARDS_JSON.read_text(encoding="utf-8"))
    agg = aggregate_kitchen_specs(per_file, gd1_standards=gd1)

    assert agg["file_count"] == 3
    assert agg["diff_need_approval_count"] == 3
    metrics_by_key = {m["key"]: m for m in agg["metrics"]}
    assert metrics_by_key["elevations_and_dimensions.backsplash_height_mm"]["proposed_mode_mm"] == 600.0
    assert metrics_by_key["elevations_and_dimensions.backsplash_height_mm"]["status"] == "MATCH"
    assert metrics_by_key["elevations_and_dimensions.upper_t1_height_mm"]["proposed_mode_mm"] == 800.0
    assert metrics_by_key["back_board_thickness_mm"]["proposed_mode_mm"] == 8.0
    assert metrics_by_key["back_board_thickness_mm"]["status"] == "MATCH"

    md = render_kitchen_spec_markdown(agg)
    assert "Bep aNhat sx.skp" in md
    assert "DIFF_NEED_APPROVAL" in md
    assert "600.0" in md
