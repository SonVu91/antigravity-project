"""Tests for Hybrid CAD (.dxf) Parser, Massing-to-Detail, and 2D Blueprint Renderer."""
from __future__ import annotations

from pathlib import Path

import ezdxf

from agents.cad_parser import parse_dxf_geometry, parse_sketchup_selection, render_blueprint_png
from config.schemas.models import BoundingBox3D, Point3DMM, SelectionItem


def test_parse_dxf_and_render_blueprint(tmp_path: Path):
    dxf_path = tmp_path / "living_room.dxf"
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # Millimeters
    msp = doc.modelspace()

    # 4 walls forming a 5000 x 4000 mm room
    msp.add_line((0, 0), (5000, 0), dxfattribs={"layer": "A-WALL"})
    msp.add_line((5000, 0), (5000, 4000), dxfattribs={"layer": "A-WALL"})
    msp.add_line((5000, 4000), (0, 4000), dxfattribs={"layer": "A-WALL"})
    msp.add_line((0, 4000), (0, 0), dxfattribs={"layer": "A-WALL"})

    # Room label
    msp.add_text("PHONG KHACH", dxfattribs={"layer": "TEXT", "insert": (2200, 2000)})

    # Furniture polyline (TV Console)
    msp.add_lwpolyline([(1200, 100), (3400, 100), (3400, 500), (1200, 500)], close=True, dxfattribs={"layer": "FURN_TV"})
    doc.saveas(str(dxf_path))

    layout = parse_dxf_geometry(dxf_path, project_id="PRJ_DXF_TEST", ceiling_height_mm=2750.0)
    assert len(layout.walls) == 4
    assert len(layout.rooms) == 1
    assert len(layout.items) == 1
    assert layout.items[0].category == "tv_console"
    assert layout.items[0].dimensions_mm.width == 2200.0
    assert layout.items[0].dimensions_mm.depth == 400.0

    bp_png = tmp_path / "blueprint.png"
    out = render_blueprint_png(layout, bp_png)
    assert out.exists()
    assert out.stat().st_size > 5000


def test_parse_sketchup_selection_massing():
    sel = [
        SelectionItem(
            name="Tu_Bep_Duoi",
            tag="02_Cabinetry",
            bbox=BoundingBox3D(min_pt=Point3DMM(x=0, y=0, z=0), max_pt=Point3DMM(x=2400, y=600, z=820)),
        ),
        SelectionItem(
            name="Sofa_Chinh",
            tag="04_Proxy",
            bbox=BoundingBox3D(min_pt=Point3DMM(x=1000, y=2000, z=0), max_pt=Point3DMM(x=3400, y=2900, z=800)),
        ),
    ]
    layout = parse_sketchup_selection(sel, project_id="PRJ_MASS")
    assert len(layout.items) == 2
    assert layout.items[0].category == "kitchen_cabinet"
    assert layout.items[0].build_type == "parametric_ruby"
    assert layout.items[1].category == "sofa"
    assert layout.items[1].build_type == "smart_proxy"
