"""Tests for core/site_parser.py and standardized site_template.dxf."""

from __future__ import annotations

from pathlib import Path

import ezdxf

from core.site_parser import create_site_template_dxf, parse_site_dxf


def test_create_and_parse_site_template_roundtrip(tmp_path: Path) -> None:
    tpl = tmp_path / "site_template.dxf"
    create_site_template_dxf(tpl, width_mm=5500.0, depth_mm=12000.0)
    assert tpl.is_file()

    site = parse_site_dxf(tpl)
    assert site.frontage_w_mm == 5500.0
    assert site.depth_mm == 12000.0
    assert site.area_m2 == 66.0
    assert site.site_archetype == "MEDIUM_RECT"
    assert len(site.obstacles) == 1
    assert len(site.existing_mep) == 1
    assert len(site.openings) == 1


def test_parse_rotated_narrow_tube_site(tmp_path: Path) -> None:
    """Verify a 90-degree rotated narrow site is normalized so frontage lies on Y=0."""
    doc = ezdxf.new("R2018")
    doc.layers.add("SITE_BOUNDARY", color=1)
    doc.layers.add("SITE_FRONTAGE", color=3)
    msp = doc.modelspace()
    # 14m deep along X, 4.0m frontage along Y on the left edge (X=0)
    msp.add_lwpolyline([(0, 0), (14000, 0), (14000, 4000), (0, 4000)], close=True, dxfattribs={"layer": "SITE_BOUNDARY"})
    msp.add_line((0, 0), (0, 4000), dxfattribs={"layer": "SITE_FRONTAGE"})

    p = tmp_path / "rotated_tube.dxf"
    doc.saveas(str(p))

    site = parse_site_dxf(p, kitchen_counter_mode="COMBINED_KITCHEN_COUNTER")
    assert abs(site.frontage_w_mm - 4000.0) < 1.0
    assert abs(site.depth_mm - 14000.0) < 1.0
    assert site.site_archetype == "TUBE_NARROW"
    assert site.kitchen_counter_mode == "COMBINED_KITCHEN_COUNTER"
