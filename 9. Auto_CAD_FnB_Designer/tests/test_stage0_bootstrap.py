"""Stage 0 tests: AutoCAD bridge detection & red-frame Layer 1 project splitter."""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf

from core.autocad_bridge import find_accoreconsole
from core.project_splitter import detect_project_frames, split_master_dxf


def test_find_accoreconsole_detected() -> None:
    console = find_accoreconsole()
    assert console is not None, "Expected AutoCAD accoreconsole.exe to be found"
    assert console.is_file()


def test_split_master_dxf_red_frames_layer_1(tmp_path: Path) -> None:
    """Verify red rectangles on Layer '1' are detected and split cleanly."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # mm
    doc.layers.add("1", color=1)  # Red layer
    doc.layers.add("FURNITURE", color=3)
    doc.layers.add("OTHER", color=5)

    # Define a sample block
    blk = doc.blocks.new(name="TABLE_4")
    blk.add_lwpolyline([(0, 0), (1200, 0), (1200, 800), (0, 800)], close=True)

    msp = doc.modelspace()

    # Frame 1 (explicit red LWPOLYLINE on Layer 1)
    msp.add_lwpolyline(
        [(0, 0), (10000, 0), (10000, 8000), (0, 8000)],
        close=True,
        dxfattribs={"layer": "1", "color": 1},
    )
    msp.add_blockref("TABLE_4", (2000, 2000), dxfattribs={"layer": "FURNITURE"})
    msp.add_text("QUAN PHO 01", dxfattribs={"layer": "FURNITURE", "insert": (1000, 7000)})

    # Inner red rectangle inside Frame 1 (should be ignored as nested frame)
    msp.add_lwpolyline(
        [(500, 500), (4000, 500), (4000, 3500), (500, 3500)],
        close=True,
        dxfattribs={"layer": "1", "color": 1},
    )

    # Frame 2 (BYLAYER red LWPOLYLINE on Layer 1, placed to the right)
    msp.add_lwpolyline(
        [(15000, 0), (27000, 0), (27000, 8000), (15000, 8000)],
        close=True,
        dxfattribs={"layer": "1", "color": 256},
    )
    msp.add_blockref("TABLE_4", (18000, 3000), dxfattribs={"layer": "FURNITURE"})

    # Non-red rectangle on Layer 1 (should be ignored)
    msp.add_lwpolyline(
        [(30000, 0), (40000, 0), (40000, 8000), (30000, 8000)],
        close=True,
        dxfattribs={"layer": "1", "color": 3},
    )

    # Red rectangle on wrong layer (should be ignored)
    msp.add_lwpolyline(
        [(0, -12000), (10000, -12000), (10000, -2000), (0, -2000)],
        close=True,
        dxfattribs={"layer": "OTHER", "color": 1},
    )

    master_dxf = tmp_path / "mock_LQS.dxf"
    doc.saveas(str(master_dxf))

    frames = detect_project_frames(doc, frame_layer="1", red_aci=1)
    assert len(frames) == 2

    out_dir = tmp_path / "split"
    exported = split_master_dxf(master_dxf, out_dir, frame_layer="1", red_aci=1)
    assert len(exported) == 2
    assert (out_dir / "split_manifest.json").is_file()

    manifest = json.loads((out_dir / "split_manifest.json").read_text(encoding="utf-8"))
    assert len(manifest) == 2

    # Verify both split DXF files open cleanly and retain their blocks/entities
    p1 = ezdxf.readfile(str(out_dir / "project_01.dxf"))
    p2 = ezdxf.readfile(str(out_dir / "project_02.dxf"))
    assert len(list(p1.modelspace().query("INSERT"))) == 1
    assert len(list(p2.modelspace().query("INSERT"))) == 1
    assert p1.header["$INSUNITS"] == 4


def test_real_split_projects_readable_if_present() -> None:
    """If LQS.dwg has been split into raw_dxf/, verify all generated DXFs load cleanly."""
    raw_dir = Path(__file__).resolve().parent.parent / "brands" / "pho_ly_quoc_su" / "raw_dxf"
    dxf_files = sorted(raw_dir.glob("project_*.dxf"))
    if not dxf_files:
        return
    for path in dxf_files:
        doc = ezdxf.readfile(str(path))
        assert doc.modelspace() is not None
