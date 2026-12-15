"""Generate a clean sample Vietnamese living room DXF floor plan (mm) for quick testing."""
from __future__ import annotations

from pathlib import Path
import ezdxf

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_PATH = BASE_DIR / "samples" / "sample_living_room.dxf"


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # Millimeters
    msp = doc.modelspace()

    # 5400 x 4200 mm living room walls
    msp.add_line((0, 0), (5400, 0), dxfattribs={"layer": "A-WALL"})
    msp.add_line((5400, 0), (5400, 4200), dxfattribs={"layer": "A-WALL"})
    msp.add_line((5400, 4200), (0, 4200), dxfattribs={"layer": "A-WALL"})
    msp.add_line((0, 4200), (0, 0), dxfattribs={"layer": "A-WALL"})

    # Room label
    msp.add_text("PHONG KHACH", dxfattribs={"layer": "TEXT", "insert": (2200, 2100)})

    # TV Console (2400 x 400 mm) & Sofa (2600 x 900 mm)
    msp.add_lwpolyline([(1500, 100), (3900, 100), (3900, 500), (1500, 500)], close=True, dxfattribs={"layer": "FURN_TV"})
    msp.add_lwpolyline([(1300, 2900), (3900, 2900), (3900, 3800), (1300, 3800)], close=True, dxfattribs={"layer": "FURN_SOFA"})

    doc.saveas(str(OUT_PATH))
    print(f"CREATED: {OUT_PATH}")


if __name__ == "__main__":
    main()
