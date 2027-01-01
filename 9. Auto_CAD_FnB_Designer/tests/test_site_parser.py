"""Tests for core/site_parser.py and standardized site_template.dxf."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import ezdxf
from shapely.geometry import Polygon

from core.site_parser import (
    create_site_template_dxf,
    parse_site_dxf,
    parse_site_json,
    parse_site_survey_zip,
)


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


def _sample_app8_project_v14() -> dict:
    """ProjectData v1.4 sample with 2 rooms; main room is rotated 90 deg (facade along X=0)."""
    return {
        "schemaVersion": "1.4",
        "projectId": "proj_app8_01",
        "meta": {"name": "PLQS Cầu Giấy"},
        "rooms": [
            {
                "roomId": "r_small",
                "name": "Kho phụ",
                "vertices": [
                    {"id": "s1", "x": 0, "y": 0},
                    {"id": "s2", "x": 2000, "y": 0},
                    {"id": "s3", "x": 2000, "y": 2000},
                    {"id": "s4", "x": 0, "y": 2000},
                ],
                "walls": [],
                "columns": [],
            },
            {
                "roomId": "r_main",
                "name": "Tầng 1 chính",
                # Depth 12000 along X, frontage 5600 along Y on left edge (X=0)
                "vertices": [
                    {"id": "v1", "x": 0, "y": 0},
                    {"id": "v2", "x": 12000, "y": 0},
                    {"id": "v3", "x": 12000, "y": 5600},
                    {"id": "v4", "x": 0, "y": 5600},
                ],
                "walls": [
                    {
                        "id": "w_facade",
                        "startVertexId": "v4",
                        "endVertexId": "v1",
                        "isFacade": True,
                        "openings": [
                            {"type": "door", "offsetFromStart": 1800, "width": 1600},
                            {"type": "window", "offsetFromStart": 3800, "width": 1200},
                        ],
                        "mepPoints": [
                            {"kind": "power_3p", "offsetFromStart": 600},
                        ],
                    },
                    {
                        "id": "w_rear",
                        "startVertexId": "v2",
                        "endVertexId": "v3",
                        "isFacade": False,
                        "openings": [
                            {"type": "door", "offsetFromStart": 500, "width": 900},
                        ],
                    },
                ],
                "columns": [
                    {
                        "kind": "column",
                        "shape": "rect",
                        "x": 6000,
                        "y": 200,
                        "width": 300,
                        "depth": 300,
                        "rotationDeg": 0,
                    },
                    {
                        "kind": "column",
                        "shape": "round",
                        "x": 6000,
                        "y": 5400,
                        "width": 400,
                        "depth": 400,
                        "rotationDeg": 15,
                    },
                    {
                        "kind": "shaft",
                        "shape": "rect",
                        "x": 11600,
                        "y": 5200,
                        "width": 400,
                        "depth": 400,
                        "rotationDeg": 0,
                    },
                ],
                "mepPoints": [
                    {"kind": "drain", "x": 11000, "y": 4800},
                ],
            },
        ],
    }


def test_parse_site_json_app8_project_v14_rotated_facade_and_obstacles() -> None:
    payload = _sample_app8_project_v14()
    site = parse_site_json(payload)

    assert site.site_id == "PLQS Cầu Giấy"
    assert abs(site.frontage_w_mm - 5600.0) < 1.0
    assert abs(site.depth_mm - 12000.0) < 1.0
    assert abs(site.area_m2 - 67.2) < 0.1
    assert site.site_archetype == "MEDIUM_RECT"

    # Frontage normalized to Y = 0 and interior in Y > 0
    assert abs(site.frontage_edge[0][1]) < 1.0
    assert abs(site.frontage_edge[1][1]) < 1.0
    assert Polygon(site.boundary_polygon).centroid.y > 0

    # Obstacles: 2 COLUMN (1 rect 4-pt, 1 round 12-pt) + 1 MEP_SHAFT
    col_obstacles = [o for o in site.obstacles if o.kind == "COLUMN"]
    shaft_obstacles = [o for o in site.obstacles if o.kind == "MEP_SHAFT"]
    assert len(col_obstacles) == 2
    assert sorted(len(o.polygon) for o in col_obstacles) == [4, 12]
    assert len(shaft_obstacles) == 1

    # Openings: MAIN_DOOR + WINDOW on facade + BACK_DOOR on rear wall
    op_kinds = [op.kind for op in site.openings]
    assert "MAIN_DOOR" in op_kinds
    assert "WINDOW" in op_kinds
    assert "BACK_DOOR" in op_kinds
    main_door = next(op for op in site.openings if op.kind == "MAIN_DOOR")
    assert abs(main_door.start[1]) < 1.0
    assert abs(main_door.end[1]) < 1.0

    # MEP points: 1 wall-level + 1 room-level + 1 from shaft center
    assert len(site.existing_mep) == 3


def test_parse_site_survey_zip_roundtrip() -> None:
    payload = _sample_app8_project_v14()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    site = parse_site_survey_zip(buf.getvalue())
    assert site.site_id == "PLQS Cầu Giấy"
    assert abs(site.frontage_w_mm - 5600.0) < 1.0
    assert abs(site.depth_mm - 12000.0) < 1.0
    assert len(site.obstacles) == 3
    assert len(site.existing_mep) == 3
