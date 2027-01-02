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
    inspect_site_upload,
    parse_site_dxf,
    parse_site_json,
    parse_site_survey_zip,
    rotate_site_frontage,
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


def _sample_app8_minimal_dxf_bytes() -> bytes:
    """Exact minimal R2000 DXF emitted by App 8 SimpleDxfBuilder (missing AcDbPolyline, UTF-8 text, 09_MAT_DUNG)."""
    lines = [
        "0", "SECTION", "2", "HEADER",
        "9", "$ACADVER", "1", "AC1015",
        "9", "$DWGCODEPAGE", "3", "UTF-8",
        "9", "$INSUNITS", "70", "4",
        "0", "ENDSEC",
        "0", "SECTION", "2", "TABLES",
        "0", "TABLE", "2", "LAYER", "70", "6",
        "0", "LAYER", "2", "00_KHUNG_VUONG_90", "70", "0", "62", "3", "6", "DASHED",
        "0", "LAYER", "2", "01_TUONG", "70", "0", "62", "7", "6", "CONTINUOUS",
        "0", "LAYER", "2", "02_COT_HOPKT", "70", "0", "62", "8", "6", "CONTINUOUS",
        "0", "LAYER", "2", "03_CUA_DI", "70", "0", "62", "5", "6", "CONTINUOUS",
        "0", "LAYER", "2", "08_TEXT", "70", "0", "62", "2", "6", "CONTINUOUS",
        "0", "LAYER", "2", "09_MAT_DUNG", "70", "0", "62", "7", "6", "CONTINUOUS",
        "0", "ENDTAB",
        "0", "ENDSEC",
        "0", "SECTION", "2", "ENTITIES",
        # Safe 90° box
        "0", "LWPOLYLINE", "8", "00_KHUNG_VUONG_90", "90", "4", "70", "1",
        "10", "0.00", "20", "0.00", "10", "5000.00", "20", "0.00",
        "10", "5000.00", "20", "-13500.00", "10", "0.00", "20", "-13500.00",
        # Vietnamese title
        "0", "TEXT", "8", "08_TEXT", "10", "0.00", "20", "600.00", "30", "0.0", "40", "180.00",
        "1", "Mặt bằng Tầng 1 — S=67.50 m2 — Tran: 3500 mm",
        # 4 exterior wall quads forming inner hole (0,0)-(5000,-13500)
        "0", "LWPOLYLINE", "8", "01_TUONG", "90", "4", "70", "1",
        "10", "0.00", "20", "0.00", "10", "5000.00", "20", "0.00",
        "10", "5110.00", "20", "110.00", "10", "-110.00", "20", "110.00",
        "0", "LWPOLYLINE", "8", "01_TUONG", "90", "4", "70", "1",
        "10", "5000.00", "20", "0.00", "10", "5000.00", "20", "-13500.00",
        "10", "5110.00", "20", "-13610.00", "10", "5110.00", "20", "110.00",
        "0", "LWPOLYLINE", "8", "01_TUONG", "90", "4", "70", "1",
        "10", "5000.00", "20", "-13500.00", "10", "0.00", "20", "-13500.00",
        "10", "-110.00", "20", "-13610.00", "10", "5110.00", "20", "-13610.00",
        "0", "LWPOLYLINE", "8", "01_TUONG", "90", "4", "70", "1",
        "10", "0.00", "20", "-13500.00", "10", "0.00", "20", "0.00",
        "10", "-110.00", "20", "110.00", "10", "-110.00", "20", "-13610.00",
        # Real main door on wall C (y = -13500, x = 700..4200, width 3500)
        "0", "LWPOLYLINE", "8", "03_CUA_DI", "90", "4", "70", "1",
        "10", "4200.00", "20", "-13500.00", "10", "700.00", "20", "-13500.00",
        "10", "700.00", "20", "-13610.00", "10", "4200.00", "20", "-13610.00",
        # Column inside floor plan
        "0", "LWPOLYLINE", "8", "02_COT_HOPKT", "90", "4", "70", "1",
        "10", "0.00", "20", "-6000.00", "10", "300.00", "20", "-6000.00",
        "10", "300.00", "20", "-6300.00", "10", "0.00", "20", "-6300.00",
        # Unfolded elevation on the right (MUST be ignored!)
        "0", "LWPOLYLINE", "8", "09_MAT_DUNG", "90", "4", "70", "1",
        "10", "27900.00", "20", "-13500.00", "10", "32900.00", "20", "-13500.00",
        "10", "32900.00", "20", "-10000.00", "10", "27900.00", "20", "-10000.00",
        "0", "LWPOLYLINE", "8", "03_CUA_DI", "90", "4", "70", "1",
        "10", "28700.00", "20", "-13500.00", "10", "32200.00", "20", "-13500.00",
        "10", "32200.00", "20", "-10600.00", "10", "28700.00", "20", "-10600.00",
        "0", "ENDSEC",
        "0", "EOF",
    ]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def test_parse_app8_minimal_dxf_missing_acdbpolyline_and_utf8() -> None:
    res = inspect_site_upload("Cong_trinh_29_12_2026.dxf", _sample_app8_minimal_dxf_bytes())
    assert res.source_format == "DXF từ App Đo Hiện Trạng"
    assert res.site.site_id == "Mặt bằng Tầng 1"
    assert abs(res.site.frontage_w_mm - 5000.0) < 1.0
    assert abs(res.site.depth_mm - 13500.0) < 1.0
    assert abs(res.site.area_m2 - 67.5) < 0.1
    # Only the floor-plan door is extracted (elevation door is excluded)
    assert len(res.site.openings) == 1
    assert res.site.openings[0].kind == "MAIN_DOOR"
    assert abs(res.site.openings[0].width_mm - 3500.0) < 1.0
    assert len(res.site.obstacles) == 1

    # Rotating frontage 90 degrees swaps W and D cleanly
    rot90 = rotate_site_frontage(res.site, 90)
    assert abs(rot90.frontage_w_mm - 13500.0) < 1.0
    assert abs(rot90.depth_mm - 5000.0) < 1.0


def test_parse_freeform_line_dxf_in_meters_autoscales(tmp_path: Path) -> None:
    """Freeform CAD DXF drawn with LINE walls in meters (5.5m x 12.0m) auto-polygonizes and scales to mm."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6  # meters
    msp = doc.modelspace()
    msp.add_line((0, 0), (5.5, 0), dxfattribs={"layer": "0"})
    msp.add_line((5.5, 0), (5.5, 12.0), dxfattribs={"layer": "0"})
    msp.add_line((5.5, 12.0), (0, 12.0), dxfattribs={"layer": "0"})
    msp.add_line((0, 12.0), (0, 0), dxfattribs={"layer": "0"})
    p = tmp_path / "freeform_meters.dxf"
    doc.saveas(str(p))

    res = inspect_site_upload(p.name, p.read_bytes())
    assert abs(res.site.frontage_w_mm - 5500.0) < 1.0
    assert abs(res.site.depth_mm - 12000.0) < 1.0
    assert any("mét" in w for w in res.warnings)
