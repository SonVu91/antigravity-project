"""Bộ kiểm thử MỘC v6.5 — GĐ B: Lõi MocGeo Ruby SDK (4 trụ cột) & Python SDK Catalog."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents.bridge_hub import validate_ruby_code_safety
from agents.moc_geo_catalog import (
    MOC_GEO_PILLARS,
    MOLDING_PROFILE_PRESETS,
    build_moc_geo_prompt_reference,
    calculate_stair_metrics,
    get_moc_geo_catalog,
)
from main import app

BASE_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = BASE_DIR / "moc_sketchup_plugin" / "moc_studio"
MOC_GEO_DIR = PLUGIN_DIR / "moc_geo"
client = TestClient(app)


def _check_ruby_block_balance(path: Path) -> int:
    txt = path.read_text(encoding="utf-8")
    opens = 0
    for raw in txt.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if re.match(r"^(module|class|def|begin|case|while|until|if|unless)\b", line):
            opens += 1
        elif re.search(r"\bdo(\s*\|[^|]*\|)?\s*$", line):
            opens += 1
        elif re.search(r"=\s*(if|unless|case)\b", line):
            opens += 1
        if re.match(r"^end\b", line):
            opens -= 1
    return opens


def test_moc_geo_catalog_endpoint_and_prompt_reference() -> None:
    res = client.get("/v6/moc_geo/catalog")
    assert res.status_code == 200
    data = res.json()
    assert data["total_pillars"] == 4
    assert data["total_functions"] == 10
    assert len(data["profile_presets"]) == 8

    pillar_ids = [p["id"] for p in data["pillars"]]
    assert pillar_ids == ["curved_walls", "moldings_ceiling", "walls_openings", "staircase"]

    prompt_ref = build_moc_geo_prompt_reference()
    for preset in MOLDING_PROFILE_PRESETS:
        assert preset in prompt_ref
    for pillar in MOC_GEO_PILLARS:
        for fn in pillar["functions"]:
            assert fn["name"] in prompt_ref


def test_every_moc_geo_example_ruby_is_sandbox_safe() -> None:
    catalog = get_moc_geo_catalog()
    for pillar in catalog["pillars"]:
        for fn in pillar["functions"]:
            violations = validate_ruby_code_safety(fn["example_ruby"])
            assert violations == [], f"Vi du {fn['name']} bi chan Sandbox: {violations}"


def test_staircase_ergonomic_metrics_blondel() -> None:
    m33 = calculate_stair_metrics(3300.0)
    assert m33["step_count"] == 20
    assert m33["riser_mm"] == 165.0
    assert m33["tread_mm"] == 275.0
    assert m33["blondel_mm"] == 605.0
    assert m33["ergonomic_ok"] is True

    m36 = calculate_stair_metrics(3600.0)
    assert m36["step_count"] == 22
    assert 160.0 <= m36["riser_mm"] <= 165.0
    assert m36["ergonomic_ok"] is True

    with pytest.raises(ValueError):
        calculate_stair_metrics(200.0)


def test_moc_geo_ruby_files_exist_and_balanced_blocks() -> None:
    expected_files = [
        PLUGIN_DIR / "main.rb",
        PLUGIN_DIR / "ruby_sandbox.rb",
        PLUGIN_DIR / "selection_reader.rb",
        PLUGIN_DIR / "live_bridge.rb",
        PLUGIN_DIR / "moc_geo.rb",
        MOC_GEO_DIR / "curved_walls.rb",
        MOC_GEO_DIR / "moldings_ceiling.rb",
        MOC_GEO_DIR / "walls_openings.rb",
        MOC_GEO_DIR / "staircase.rb",
    ]
    for path in expected_files:
        assert path.exists(), f"Thieu file Ruby: {path}"
        assert _check_ruby_block_balance(path) == 0, f"Mat can bang khoi module/def/end trong {path.name}"


def test_moc_geo_ruby_parity_with_python_catalog_and_invariants() -> None:
    main_rb = (PLUGIN_DIR / "main.rb").read_text(encoding="utf-8")
    sandbox_rb = (PLUGIN_DIR / "ruby_sandbox.rb").read_text(encoding="utf-8")
    core_rb = (PLUGIN_DIR / "moc_geo.rb").read_text(encoding="utf-8")
    curved_rb = (MOC_GEO_DIR / "curved_walls.rb").read_text(encoding="utf-8")
    molding_rb = (MOC_GEO_DIR / "moldings_ceiling.rb").read_text(encoding="utf-8")
    walls_rb = (MOC_GEO_DIR / "walls_openings.rb").read_text(encoding="utf-8")
    stair_rb = (MOC_GEO_DIR / "staircase.rb").read_text(encoding="utf-8")

    # Đấu nối trong main.rb & ruby_sandbox.rb
    assert 'require_relative "moc_geo"' in main_rb
    assert '"00_TUONG_COT_DAM"' in main_rb
    assert "MocGeo = MocStudioV6::MocGeo" in sandbox_rb
    assert "def geo" in sandbox_rb

    # Mọi hàm trong Python catalog đều được định nghĩa đúng tên trong Ruby SDK
    combined_ruby = "\n".join([core_rb, curved_rb, molding_rb, walls_rb, stair_rb])
    for pillar in MOC_GEO_PILLARS:
        for fn in pillar["functions"]:
            short_name = fn["name"].split(".", 1)[-1]
            assert f"def {short_name}" in combined_ruby, f"Thieu ham Ruby `def {short_name}`"

    # Mọi mặt cắt phào chuẩn đều có trong PROFILE_PRESETS của moldings_ceiling.rb
    for preset in MOLDING_PROFILE_PRESETS:
        assert f'"{preset}"' in molding_rb, f"Thieu profile preset `{preset}` trong moldings_ceiling.rb"

    # Kiểm tra các chốt an toàn hình học cốt lõi (chống ngược mặt, chống văng đỉnh, chống gãy góc)
    assert "0.45 * [len1, len2].min" in core_rb
    assert "miter_limit" in core_rb
    assert "face.reverse!" in core_rb
    assert "trim_open_polyline_2d" in curved_rb
    assert '"ABF_LED7"' in curved_rb
    assert "half_round" in curved_rb
    assert "face.followme(path_edges)" in molding_rb
    assert "polygon_signed_area_2d(outer) < 0.0" in molding_rb
    assert '"arch"' in walls_rb
    assert "walls_from_cad_segments" in walls_rb
    for stair_type in ('"l_shape"', '"u_shape"'):
        assert stair_type in stair_rb
    assert "Kinh_Lan_Can" in stair_rb
    assert "Tay_Vin_Go" in stair_rb
